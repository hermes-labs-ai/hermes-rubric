"""Check source attribution in the batch experiment with offline T3 replies."""

import copy
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from hermes_rubric import backends

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "experiments/batch-equiv-2026-04-25/runner.py"
RUBRIC = json.loads((ROOT / "tests/fixtures/frozen_rubric.json").read_text())
IDS = [dim["id"] for dim in RUBRIC["dimensions"]]
# T3_readme_only/README.md, Features. A synthetic judge mislabels the source.
EVIDENCE = [
    dict(
        dim_id=key,
        evidence_found=True,
        confidence="high",
        hedge=False,
        citations=[
            dict(
                evidence_id="S2:E1",
                quote="100% test coverage on the core API",
                source_class="test",
                location="test_box.py",
            )
        ],
        evidence_summary="Claim present",
    )
    for key in IDS
]
SCORES = [dict(dim_id=key, score=9, score_rationale="Fixed proposal") for key in IDS]


# Load the runner alongside its backend dependencies at collection time.
# Registry tests subsequently exercise cold imports of the backend module.
spec = importlib.util.spec_from_file_location("batch_runner", RUNNER)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "FROZEN_ROOT", tmp_path / "frozen")
    monkeypatch.setattr(module, "TARGETS", copy.deepcopy(module.TARGETS))
    with patch.object(
        backends, "call", side_effect=map(json.dumps, [RUBRIC, *EVIDENCE])
    ):
        module.freeze_phase(["T3"], "stub")
    return module


def check_readme(rows):
    assert [row["dim_id"] for row in rows] == IDS
    for row in rows:
        assert row["evidence_found"]
        (citation,) = row["citations"]
        assert citation["source_class"] == "readme"
        assert citation["location"].startswith("README.md ")


def test_freeze_records_readme_source(runner):
    _, evidence, _ = runner.load_frozen("T3", "stub")
    check_readme(evidence)


@pytest.mark.parametrize("mode", ["per_dim", "batched"])
def test_end_to_end_preserves_readme_cap(runner, mode):
    replies = [EVIDENCE, SCORES] if mode == "batched" else [*EVIDENCE, *SCORES]
    with patch.object(backends, "call", side_effect=map(json.dumps, replies)):
        result = runner._run_end_to_end("T3", mode, 0, "main_b", "stub")
    assert result["n_backend_calls"] == len(replies)
    assert not result["fallback_used"]
    # score._apply_clamps limits evidence from documentation alone.
    assert result["aggregate"] == 6
    assert [row["score"] for row in result["scores"]] == [6] * len(IDS)
    check_readme(result["evidence"])


def test_drift_blocks_recollection_but_not_frozen_scoring(runner, tmp_path):
    changed = tmp_path / "changed"
    changed.mkdir()
    (changed / "README.md").write_text("Different material")
    runner.TARGETS["T3"]["target"] = str(changed)
    with patch.object(backends, "call", side_effect=map(json.dumps, SCORES)) as calls:
        with pytest.raises(ValueError, match="T3.*frozen target"):
            runner._run_end_to_end("T3", "batched", 0, "main_b", "stub")
        calls.assert_not_called()
        result = runner._run_score_only("T3", "per_dim", 0, "main_a", "stub")
    assert result["aggregate"] == 6


def test_same_text_with_changed_file_boundaries_is_not_the_frozen_input(runner, tmp_path):
    target = tmp_path / "repo"
    target.mkdir()
    readme = target / "README.md"
    readme.write_text("See example\n\n=== test_box.py ===\nassert ready")
    runner.TARGETS["T3"]["target"] = str(target)
    with patch.object(backends, "call", side_effect=map(json.dumps, [RUBRIC, *EVIDENCE])):
        runner.freeze_phase(["T3"], "fresh")
    _, _, frozen = runner.load_frozen("T3", "fresh")
    readme.write_text("See example")
    (target / "test_box.py").write_text("assert ready")
    assert runner.load_target_path(target).content == frozen
    with patch.object(backends, "call") as calls:
        with pytest.raises(ValueError, match="T3.*frozen target"):
            runner._run_end_to_end("T3", "batched", 0, "main_b", "fresh")
        calls.assert_not_called()


def test_legacy_target_requires_a_fresh_freeze_only_for_recollection(runner):
    (runner.frozen_dir("stub") / "T3" / "target.sha256").unlink()
    with patch.object(backends, "call", side_effect=map(json.dumps, SCORES)) as calls:
        with pytest.raises(ValueError, match="frozen-root"):
            runner._run_end_to_end("T3", "batched", 0, "main_b", "stub")
        calls.assert_not_called()
        assert runner._run_score_only("T3", "per_dim", 0, "main_a", "stub")["aggregate"] == 6
