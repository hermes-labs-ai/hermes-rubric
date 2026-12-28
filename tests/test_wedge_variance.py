"""Experiment accounting and transport controls; no provider calls in tests."""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


@pytest.fixture
def runner():
    path = Path(__file__).parents[1] / "evals/wedge-variance/runner.py"
    spec = importlib.util.spec_from_file_location("wedge_variance_test", path)
    module = importlib.util.module_from_spec(spec)
    # The plugin tests reload backends independently of assess. Model a fresh
    # runner process so both see the same registry, then undo its imports.
    with patch.dict(sys.modules), patch.object(sys, "path", sys.path.copy()):
        for name in list(sys.modules):
            if name == "hermes_rubric" or name.startswith("hermes_rubric."):
                del sys.modules[name]
        spec.loader.exec_module(module)
        yield module


def test_committed_targets_load_without_temp_inputs(runner):
    targets = runner.load_targets()
    assert [target["id"] for target in targets] == ["T1", "T2", "T4"]
    assert len({target["sha256"] for target in targets}) == 3
    assert all((runner.REPO / target["path"]).is_file() for target in targets)
    assert all(target["intent"] and target["target_type"] for target in targets)


def test_auth_requires_positive_subscription_facts_not_exit_alone(runner, monkeypatch):
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout='{"loggedIn":false,"authMethod":"none","apiProvider":"firstParty"}'))
    assert runner.subscription_status()[0] is False
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout='{"loggedIn":true,"authMethod":"apiKey","apiProvider":"firstParty"}'))
    assert runner.subscription_status()[0] is False


def test_subscription_environment_never_uses_provider_keys(runner, monkeypatch):
    for name in runner.CREDENTIAL_ENV:
        monkeypatch.setenv(name, "synthetic-value")
    env = runner.subscription_env()
    assert not set(runner.CREDENTIAL_ENV).intersection(env)


FIRST_PARTY = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"}


def test_valid_first_party_facts_allow_preflight(runner, monkeypatch):
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=json.dumps(FIRST_PARTY)))
    assert runner.subscription_status()[0] is True


@pytest.mark.parametrize("code,payload", [
    (1, FIRST_PARTY), (0, None), (0, []), (0, {**FIRST_PARTY, "loggedIn": "false"}),
    (0, {**FIRST_PARTY, "loggedIn": 1}), (0, {**FIRST_PARTY, "apiProvider": "other"}),
])
def test_invalid_status_preserves_unattempted_slots(runner, monkeypatch, tmp_path, code, payload):
    def status(command, **kwargs):
        assert command == ["claude", "auth", "status", "--json"]
        return SimpleNamespace(returncode=code, stdout=json.dumps(payload))

    monkeypatch.setattr(runner.subprocess, "run", status)
    monkeypatch.setattr(runner, "attempt", lambda *a: pytest.fail("invalid status allowed an attempt"))
    output = tmp_path / "blocked"
    assert runner.main(["--out", str(output), "--repetitions", "2"]) == 2
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["preflight_ready"] is False
    rows = [json.loads(line) for line in (output / "raw-data.jsonl").read_text().splitlines()]
    assert len(rows) == 12
    assert all(r["status"] == "not_run" and r["error"] == manifest["preflight_reason"] for r in rows)
    assert not list((output / "calls").iterdir())


def row(target="T1", arm="hermes-rubric", score=5, model="actual-model", status="ok"):
    return {"target_id": target, "arm": arm, "score": score,
            "actual_model": model, "status": status, "attempted": True,
            "latency_seconds": 2.0, "target_sha256": "fixed", "backend": "claude-cli"}


def test_failures_denominators_and_true_variance_ratio(runner):
    rows = [row(score=4), row(score=6), row(arm="raw-llm", score=2),
            row(arm="raw-llm", score=6), row(score=None, status="error")]
    summary = runner.summarize(rows, [{"id": "T1", "sha256": "fixed"}])
    target = summary["targets"][0]
    assert target["variance_ratio"] == 0.25
    assert target["arms"]["hermes-rubric"]["successful"] == 2
    assert target["arms"]["hermes-rubric"]["planned"] == 3
    assert target["arms"]["hermes-rubric"]["excluded"] == 1
    assert target["arms"]["hermes-rubric"]["latency_seconds"] == 6.0
    assert summary["mean_per_target_variance_ratio"] == 0.25


@pytest.mark.parametrize("models", [("one", "two"), (None, None), ("", "")])
def test_mismatched_or_missing_actual_models_cannot_be_compared(runner, models):
    rows = [row(score=4, model=models[0]), row(score=6, model=models[0]),
            row(arm="raw-llm", score=2, model=models[1]), row(arm="raw-llm", score=6, model=models[1])]
    summary = runner.summarize(rows, [{"id": "T1", "sha256": "fixed"}])
    assert summary["targets"][0]["variance_ratio"] is None
    assert summary["comparable_targets"] == 0


def test_zero_raw_variance_has_no_ratio(runner):
    rows = [row(score=4), row(score=6), row(arm="raw-llm", score=5), row(arm="raw-llm", score=5)]
    assert runner.summarize(rows, [{"id": "T1", "sha256": "fixed"}])["comparable_targets"] == 0


@pytest.mark.parametrize("hermes,raw,reason", [
    (10, 1e-200, "overflow"),
    (10, 1e-320, "overflow"),
    (1e-200, 10, "underflow"),
    (5e-324, 10, "underflow"),
    (0, 10, None),
])
def test_ratio_range_preserves_observations_and_real_zero(runner, hermes, raw, reason):
    rows = [row(score=0), row(score=hermes), row(arm="raw-llm", score=0), row(arm="raw-llm", score=raw)]
    summary = runner.summarize(rows, [{"id": "T1", "sha256": "fixed"}])
    target, = json.loads(json.dumps(summary, allow_nan=False))["targets"]
    assert target["arms"]["hermes-rubric"]["max"] == hermes
    assert target["arms"]["raw-llm"]["max"] == raw
    assert summary["successful"] == 4
    if reason:
        assert target["variance_ratio"] is None
        assert reason in target["variance_ratio_reason"]
        assert reason in runner.report(summary, "fixture")
        assert summary["comparable_targets"] == 0
        assert summary["mean_per_target_variance_ratio"] is None
    else:
        assert target["variance_ratio"] == 0
        assert target["variance_ratio_reason"] is None
        assert summary["comparable_targets"] == 1
        assert summary["mean_per_target_variance_ratio"] == 0


@pytest.mark.parametrize("low,high", [
    (0, 3.2e-162), (0, 4e-162), (1e-150, math.nextafter(1e-150, math.inf)),
])
def test_sigma_avoids_rounding_subnormal_variance_before_square_root(runner, low, high):
    rows = [row(score=low), row(score=high)]
    assert runner.arm_stats(rows, [low, high])["sigma"] == (high - low) / 2


def test_tiny_nonzero_variances_can_have_a_representable_ratio(runner):
    rows = [row(score=0), row(score=1e-200), row(arm="raw-llm", score=0), row(arm="raw-llm", score=2e-200)]
    summary = runner.summarize(rows, [{"id": "T1", "sha256": "fixed"}])
    assert summary["targets"][0]["variance_ratio"] == 0.25
    assert summary["targets"][0]["arms"]["hermes-rubric"]["sigma"] == 5e-201
    assert summary["targets"][0]["arms"]["raw-llm"]["sigma"] == 1e-200
    assert summary["comparable_targets"] == 1


def test_mean_of_smallest_ratio_and_zero_is_not_reported_as_zero(runner):
    targets = [{"id": key, "sha256": "fixed"} for key in ("T1", "T2")]
    rows = []
    for key, score in [("T1", 2.0 ** -537), ("T2", 0)]:
        rows.extend([row(target=key, score=0), row(target=key, score=score),
                     row(target=key, arm="raw-llm", score=0), row(target=key, arm="raw-llm", score=1)])
    summary = runner.summarize(rows, targets)
    assert summary["comparable_targets"] == 2
    assert summary["mean_per_target_variance_ratio"] is None
    assert "mean variance ratio underflow" in runner.report(summary, "fixture")


def test_unavailable_auth_records_every_unattempted_slot_and_preserves_outputs(runner, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "subscription_status", lambda: (False, "expired subscription"))
    monkeypatch.setattr(runner.NativeClaude, "call", lambda *a: pytest.fail("blocked preflight called provider"))
    output = tmp_path / "run"
    assert runner.main(["--out", str(output), "--repetitions", "2"]) == 2
    rows = [json.loads(line) for line in (output / "raw-data.jsonl").read_text().splitlines()]
    assert len(rows) == 12
    assert all(row["status"] == "not_run" and row["attempted"] is False for row in rows)
    assert all(row["error"] == "expired subscription" for row in rows)
    assert "0 successful / 12 planned" in (output / "RESULTS.md").read_text()
    before = (output / "raw-data.jsonl").read_bytes()
    with pytest.raises(SystemExit) as failure:
        runner.main(["--out", str(output)])
    assert failure.value.code == 2
    assert (output / "raw-data.jsonl").read_bytes() == before


def test_failed_attempt_is_retained_without_retry(runner, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "subscription_status", lambda: (True, "authenticated"))
    calls = []

    def failed(target, arm, rep, backend, output):
        calls.append((target["id"], arm, rep))
        return {**row(target=target["id"], arm=arm, score=None, status="error"), "error": "timeout"}

    monkeypatch.setattr(runner, "attempt", failed)
    output = tmp_path / "run"
    assert runner.main(["--out", str(output), "--repetitions", "2"]) == 2
    assert len(calls) == 1
    rows = [json.loads(line) for line in (output / "raw-data.jsonl").read_text().splitlines()]
    assert rows[0]["error"] == "timeout"
    assert len(rows) == 12
    assert all(row["status"] == "not_run" for row in rows[1:])


def test_native_transport_records_actual_identity_and_rejects_unknown(runner, tmp_path, monkeypatch):
    (tmp_path / "calls").mkdir()
    backend = runner.NativeClaude(tmp_path, 5)
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=json.dumps({"modelUsage": {"observed-native-model": {}}, "result": "text"}), stderr=""))
    backend.begin()
    assert backend.call("frozen target", 2048) == "text"
    assert backend.models == {"observed-native-model"}
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=json.dumps({"result": "text"}), stderr=""))
    with pytest.raises(ValueError, match="actual model"):
        backend.call("same target", 2048)
    assert len(list((tmp_path / "calls").glob("*.json"))) == 2


@pytest.mark.parametrize("usage", [["observed"], "x", None, {" ": {}}])
def test_malformed_model_usage_is_not_an_identity(runner, tmp_path, monkeypatch, usage):
    (tmp_path / "calls").mkdir()
    backend = runner.NativeClaude(tmp_path, 5)
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=json.dumps({"modelUsage": usage, "result": "text"}), stderr=""))
    backend.begin()
    with pytest.raises(ValueError, match="actual model"):
        backend.call("fixture", 2048)
    assert not backend.models


@pytest.mark.parametrize("code,is_error", [(0, False), (1, False), (0, True)])
def test_malformed_assessment_or_failed_envelope_stops_without_repair(
    runner, tmp_path, monkeypatch, code, is_error
):
    calls = []

    def respond(command, **kwargs):
        calls.append(command[0])
        envelope = {"modelUsage": {"observed": {}}, "result": "invalid JSON", "is_error": is_error}
        return SimpleNamespace(returncode=code, stdout=json.dumps(envelope), stderr="")

    monkeypatch.setattr(runner, "subscription_status", lambda: (True, "fixture"))
    monkeypatch.setattr(runner.subprocess, "run", respond)
    output = tmp_path / "failed"
    assert runner.main(["--out", str(output), "--repetitions", "2"]) == 2
    rows = [json.loads(line) for line in (output / "raw-data.jsonl").read_text().splitlines()]
    assert calls == ["claude"]
    assert len(list((output / "calls").glob("*.json"))) == 1
    assert len(rows) == 12 and rows[0]["arm"] == "hermes-rubric"
    assert rows[0]["status"] == "error" and rows[0]["score"] is None
    assert rows[0]["observed_models"] == ["observed"]
    assert all(r["status"] == "not_run" for r in rows[1:])


@pytest.mark.parametrize("failure_call,mode", [
    (2, "nonzero"), (6, "nonzero"), (2, "recover"), (6, "recover"),
    *((index, "invalid-json") for index in range(2, 8)),
])
def test_later_native_failure_blocks_recovery_and_aggregate(
    runner, tmp_path, monkeypatch, failure_call, mode
):
    # Exercise real synthesis, then fail during evidence or scoring. The recovery
    # variant simulates an assessment that catches the error and returns a score.
    # Non-batch assess propagates JSON failures from each evidence call
    # (2-4) and score call (5-7). Do not replace either stage with a mock.
    recover = mode == "recover"
    rubric = {"rubric_intent": "offline", "dimensions": [
        {"id": name, "name": name, "description": name, "evidence_instructions": "Inspect text"}
        for name in ("coverage", "accuracy", "scope")
    ]}
    calls = []

    def respond(command, **kwargs):
        calls.append(command[0])
        evidence = {"evidence_found": False, "citations": [], "evidence_summary": "absent"}
        result = rubric if len(calls) == 1 else evidence if len(calls) <= 4 else {"score": 4}
        fail = len(calls) == failure_call
        text = "invalid JSON" if fail and mode == "invalid-json" else json.dumps(result)
        envelope = {"modelUsage": {"observed": {}}, "result": text, "is_error": False}
        code = int(fail and mode != "invalid-json")
        return SimpleNamespace(returncode=code, stdout=json.dumps(envelope), stderr="")

    assess = runner.assess

    def recover_aggregate(*args, **kwargs):
        try:
            return assess(*args, **kwargs)
        except Exception:
            backend = runner.backends.get_backend(kwargs["backend"])
            with pytest.raises(RuntimeError, match="previous native call failed"):
                backend.call("retry", 128)
            return SimpleNamespace(aggregate=9, to_json=lambda: '{"aggregate":9}')

    monkeypatch.setattr(runner, "subscription_status", lambda: (True, "fixture"))
    monkeypatch.setattr(runner.subprocess, "run", respond)
    if recover:
        monkeypatch.setattr(runner, "assess", recover_aggregate)
    output = tmp_path / "later-failure"
    assert runner.main(["--out", str(output), "--repetitions", "2"]) == 2
    rows = [json.loads(line) for line in (output / "raw-data.jsonl").read_text().splitlines()]
    assert calls == ["claude"] * failure_call
    assert len(list((output / "calls").glob("*.json"))) == failure_call
    assert not list(output.glob("T*-hermes-rubric-*.json"))
    assert rows[0]["status"] == "error" and rows[0]["score"] is None
    assert rows[0]["observed_models"] == ["observed"]
    if recover:
        assert "previous native call failed" in rows[0]["error"]
    assert len(rows) == 12 and all(r["status"] == "not_run" for r in rows[1:])
    assert json.loads((output / "summary.json").read_text())["successful"] == 0


@pytest.mark.parametrize("text,expected", [
    ('{"score": 4.125}', 4.125), ('{"score": 0}', 0), ('{"score": 1e1}', 10),
    ('{"score": 1e-400}', None), ('{"score": -1e-400}', None),
    ('{"score": 10.000000000000000000001}', None),
    ('{"score": 7, "score": 8}', None), ('{"score": true}', None),
    ('{"score": "8"}', None), ('{"score": NaN}', None), ('{"score": Infinity}', None),
])
def test_raw_score_validation_preserves_original_response(runner, tmp_path, monkeypatch, text, expected):
    (tmp_path / "calls").mkdir()
    backend = runner.NativeClaude(tmp_path, 5)
    envelope = json.dumps({"modelUsage": {"observed": {}}, "result": text})
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=envelope, stderr=""))
    result = runner.attempt(runner.load_targets()[0], "raw-llm", 1, backend, tmp_path)
    assert result["status"] == ("error" if expected is None else "ok")
    assert result["score"] == expected and result["raw_text"] == text
    receipt, = (tmp_path / "calls").glob("*.json")
    assert json.loads(receipt.read_text())["stdout"] == envelope


def test_both_arms_use_full_identical_frozen_target_and_configured_backend(runner, tmp_path, monkeypatch):
    target = runner.load_targets()[2]  # Longer than the historical 8KB default.
    (tmp_path / "calls").mkdir()
    backend = runner.NativeClaude(tmp_path, 5)
    captured = {}

    def assess(text, **kwargs):
        captured.update(text=text, **kwargs)
        backend.models.add("observed-model")
        return SimpleNamespace(aggregate=5, to_json=lambda: '{"aggregate":5}')

    def raw(prompt, max_tokens):
        captured["raw_prompt"] = prompt
        backend.models.add("observed-model")
        return '{"score":5,"rationale":"fixture"}'

    monkeypatch.setattr(runner, "assess", assess)
    monkeypatch.setattr(backend, "call", raw)
    assert runner.attempt(target, "hermes-rubric", 1, backend, tmp_path)["status"] == "ok"
    assert runner.attempt(target, "raw-llm", 1, backend, tmp_path)["status"] == "ok"
    assert captured["text"] == captured["context"] == target["text"]
    assert target["text"] in captured["raw_prompt"]
    assert captured["target_window_bytes"] > len(target["text"].encode())


def test_changed_target_or_backend_invalidates_comparison(runner):
    rows = [row(score=4), row(score=6), row(arm="raw-llm", score=2), row(arm="raw-llm", score=6)]
    rows[-1]["target_sha256"] = "changed"
    assert runner.summarize(rows, [{"id": "T1", "sha256": "fixed"}])["comparable_targets"] == 0
    rows[-1]["target_sha256"] = "fixed"
    rows[-1]["backend"] = "other"
    assert runner.summarize(rows, [{"id": "T1", "sha256": "fixed"}])["comparable_targets"] == 0
