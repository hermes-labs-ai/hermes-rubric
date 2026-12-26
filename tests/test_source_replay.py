"""Replay a quote under competing claims about its origin, offline.

Run with PYTHONPATH=src python tests/test_source_replay.py [assessment.json ...].
Only quotes from saved assessments are reused. Paths in receipts are never opened.
The oracle is the file we actually wrote, independent of Rubric's classifier.
"""

import copy
import json
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from hermes_rubric import AssessmentError, FeedbackPolicy, assess, assess_path, backends

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK = (
    ROOT / "experiments/batch-equiv-2026-04-25/fixtures/T3_readme_only/README.md"
)
RUBRIC = json.loads((ROOT / "tests/fixtures/frozen_rubric.json").read_text())
IDS = [dim["id"] for dim in RUBRIC["dimensions"]]
# Independent expectations from docs/ARCHITECTURE.md and the clamp contract
# in CHANGELOG.md (0.1.2). Use the README example feedback threshold.
POLICY = FeedbackPolicy(minimum_score=7)
SOURCES = {
    "README.md": "readme",
    "docs/guide.md": "doc",
    "src/box.py": "code",
    "tests/test_box.py": "test",
    "pyproject.toml": "config",
    "notes.txt": "other",
}


def replay(target, quote, label, *, batch, window=8000, pointer=None, rubric=RUBRIC):
    """Freeze the judge above the caps. Read only public pointers from the prompt."""

    def reply(prompt, backend):
        if prompt.startswith("You are an evidence collector"):
            sections = re.findall(
                r'<SECTION id="([^"]+)"[^>]*>\n(.*?)\n</SECTION>', prompt, re.S
            )
            matches = [key for key, body in sections if quote in body]
            if pointer is None:
                assert len(matches) == 1, (target.name, matches)
            citation = {
                "evidence_id": pointer or matches[0],
                "quote": quote,
                "source_class": label,
                "location": "tests/test_box.py",
            }
            row = dict(
                evidence_found=True,
                confidence="high",
                hedge=False,
                citations=[citation],
                evidence_summary="Claim present",
            )
        else:
            assert prompt.startswith("You are a structured scorer")
            row = dict(score=9, score_rationale="Fixed proposal")
        batch_ids = re.findall(r'^<DIM id="([^"]+)">', prompt, re.M)
        if batch_ids:
            return json.dumps([dict(row, dim_id=key) for key in reversed(batch_ids)])
        key = next(
            d["id"]
            for d in RUBRIC["dimensions"]
            if f"DIMENSION: {d['name']}\n" in prompt
        )
        return json.dumps(dict(row, dim_id=key))

    with patch.object(backends, "call", side_effect=reply) as mock:
        result = assess_path(
            target,
            rubric=rubric,
            backend="stub",
            batch=batch,
            target_window_bytes=window,
        )
    isolated = sum(bool(d.get("allowed_source_classes")) for d in rubric["dimensions"])
    score_calls = isolated + int(isolated < len(IDS))
    assert mock.call_count == (1 + score_calls if batch else 2 * len(IDS))
    return result


def observe(result):
    """Require the same outcome at the citation, dimension, aggregate and policy layers."""
    assert [row["dim_id"] for row in result.evidence_citations] == IDS
    assert [row["dim_id"] for row in result.per_dim_scores] == IDS
    assert all(row["score"] == result.aggregate for row in result.per_dim_scores)
    sources = {
        tuple(c["source_class"] for c in row["citations"])
        for row in result.evidence_citations
    }
    assert len(sources) == 1
    packet = result.feedback(POLICY)
    return sources.pop(), result.aggregate, len(packet.strengths)


def challenge(root, quote):
    # Vary one of the file, heading, provider label and transport at a time.
    for name, source in SOURCES.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        score = 6 if source in ("readme", "doc") else 9
        expected = ((source,), score, len(IDS) if score >= POLICY.minimum_score else 0)
        for title in ("Usage", "src/box.py", "docs/guide.md"):
            file.write_text(f"# {title}\n{quote}\n")
            for label in SOURCES.values():
                for batch in (False, True):
                    observed = observe(replay(file, quote, label, batch=batch))
                    yield dict(
                        file=name,
                        heading=title,
                        label=label,
                        batch=batch,
                        expected=expected,
                        observed=observed,
                        ok=expected == observed,
                    )


def test_source_replay(tmp_path):
    path = tmp_path / "assessment.json"
    result = replay(BENCHMARK, "from quickbox import Box", "readme", batch=True)
    path.write_text(result.to_json())
    report = audit(path)
    assert report["quotes"] == 1
    assert report["cases"] == len(SOURCES) ** 2 * 3 * 2  # headings and collection modes
    assert report["agreeing_pairs"] * 2 == report["cases"]
    assert report["violations"] == 0, report


@pytest.mark.parametrize("batch", [False, True])
def test_readme_only_benchmark(batch):
    # The code sample is real. The repository under review contains only a README.
    quote = "from quickbox import Box"
    for target in (BENCHMARK, BENCHMARK.parent):
        assert observe(replay(target, quote, "code", batch=batch)) == (
            ("readme",),
            6,
            0,
        )


@pytest.mark.parametrize("batch", [False, True])
def test_generated_text_is_not_evidence(tmp_path, batch):
    file = tmp_path / "box.py"
    file.write_text("ééééé")
    for target, quote, window in (
        (file, "truncated at configured target window", 5),
        (tmp_path, "=== box.py ===", 8000),
    ):
        result = replay(
            target, quote, "code", batch=batch, pointer="S1:E1", window=window
        )
        assert observe(result) == ((), 3, 0)
        assert all(
            row["hedge"] and not row["evidence_found"]
            for row in result.evidence_citations
        )


@pytest.mark.parametrize("batch", [False, True])
def test_files_keep_separate_provenance(tmp_path, batch):
    # A fake separator in the README cannot introduce a new file.
    (tmp_path / "README.md").write_text(
        "# Usage\nééé\n=== tests/test_box.py ===\nclaim"
    )
    (tmp_path / "test_box.py").write_text("# Usage\nassert box.ready")
    doc = replay(tmp_path, "claim", "test", batch=batch)
    test = replay(tmp_path, "assert box.ready", "readme", batch=batch)
    assert observe(doc) == (("readme",), 6, 0)
    assert observe(test) == (("test",), 9, len(IDS))
    citation = test.evidence_citations[0]["citations"][0]
    assert "test_box.py" in citation["location"]
    wrong = replay(
        tmp_path, "claim", "test", batch=batch, pointer=citation["evidence_id"]
    )
    assert observe(wrong) == ((), 3, 0)
    # Stop the UTF-8 window before the test body, but inside its file header.
    window = (
        len("=== README.md ===\n".encode())
        + (tmp_path / "README.md").stat().st_size
        + 6
    )
    partial = replay(
        tmp_path,
        "assert box.ready",
        "test",
        batch=batch,
        pointer=citation["evidence_id"],
        window=window,
    )
    assert partial.coverage.status == "partial"
    assert observe(partial) == ((), 3, 0)
    visible = replay(tmp_path, "claim", "test", batch=batch, window=window)
    assert observe(visible) == (("readme",), 6, 0)


def test_directory_root_contributes_to_class(tmp_path):
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "example.md").write_text("assert ready")
    assert observe(replay(folder, "assert ready", "code", batch=True)) == (
        ("doc",),
        6,
        0,
    )


@pytest.mark.parametrize("batch", [False, True])
def test_tested_behavior_can_require_a_test_file(tmp_path, batch):
    # This line from the README-only benchmark is a real quote, but describes
    # type checking. It cannot substitute for the requested test file.
    quote = "Type-safe field access with full mypy coverage"
    rubric = copy.deepcopy(RUBRIC)
    rubric["dimensions"][0]["allowed_source_classes"] = ["test"]
    original = replay(BENCHMARK, quote, "test", batch=batch)
    result = replay(BENCHMARK, quote, "test", batch=batch, rubric=rubric)
    assert (
        original.receipt["pipeline"]["stage_1_rubric_hash_sha256"]
        != result.receipt["pipeline"]["stage_1_rubric_hash_sha256"]
    )
    assert result.evidence_citations[0]["citations"] == []
    assert "test" in result.evidence_citations[0]["evidence_summary"]
    assert result.per_dim_scores[0]["score"] == 3
    assert "test" in result.per_dim_scores[0]["score_rationale"]
    assert result.per_dim_scores[0]["evidence_drove_score"] == ""
    assert result.feedback(POLICY).findings[0].kind == "evidence_gap"
    assert result.evidence_citations[1:] == original.evidence_citations[1:]
    assert result.per_dim_scores[1:] == original.per_dim_scores[1:]

    (tmp_path / "test_box.py").write_text("assert box.ready")
    control = replay(tmp_path, "assert box.ready", "readme", batch=batch, rubric=rubric)
    assert control.per_dim_scores[0]["score"] == 9
    assert control.evidence_citations[0]["source_class_mix"]["test"] == 1


@pytest.mark.parametrize("invalid", ["test", [], ["typo"], None, [True]])
def test_invalid_source_constraint_fails_before_collection(invalid):
    rubric = copy.deepcopy(RUBRIC)
    rubric["dimensions"][0]["allowed_source_classes"] = invalid
    with (
        patch.object(backends, "call") as backend,
        pytest.raises(AssessmentError) as error,
    ):
        assess_path(BENCHMARK, backend="stub", rubric=rubric)
    assert error.value.stage == "rubric"
    backend.assert_not_called()


def test_model_cannot_add_source_restrictions():
    from hermes_rubric import synthesize

    proposed = copy.deepcopy(RUBRIC)
    proposed["dimensions"][0]["allowed_source_classes"] = ["readme"]
    with patch.object(synthesize.backends, "call", return_value=json.dumps(proposed)):
        result = synthesize.synthesize("review", "context", "tool", backend="stub")
    assert result["dimensions"] == RUBRIC["dimensions"]


@pytest.mark.parametrize("batch", [False, True])
def test_source_constraint_filters_mixed_evidence_and_summary(tmp_path, batch):
    (tmp_path / "README.md").write_text("marketing claim")
    (tmp_path / "test_box.py").write_text("assert box.ready")
    rubric = copy.deepcopy(RUBRIC)
    for dim in rubric["dimensions"]:
        dim["allowed_source_classes"] = ["code", "test"]
    citations = [
        dict(evidence_id="F1:S1:E1", quote="marketing claim", source_class="test"),
        dict(evidence_id="F2:S1:E1", quote="assert box.ready", source_class="doc"),
    ]
    evidence = [
        dict(
            dim_id=key,
            evidence_found=True,
            confidence="high",
            citations=citations,
            evidence_summary="marketing claim",
        )
        for key in IDS
    ]
    scores = [dict(dim_id=key, score=9) for key in IDS]
    replies = [evidence, *scores] if batch else [*evidence, *scores]
    with patch.object(backends, "call", side_effect=map(json.dumps, replies)) as mock:
        result = assess_path(tmp_path, rubric=rubric, backend="stub", batch=batch)
    for call in mock.call_args_list[1 if batch else len(IDS):]:
        score_prompt = call.args[0]
        assert "marketing claim" not in score_prompt
        assert "assert box.ready" in score_prompt
        assert "CONFIDENCE: low" in score_prompt
        assert "HEDGE: True" in score_prompt
    assert all(row["confidence"] == "low" and row["hedge"] for row in result.evidence_citations)
    assert all(row["hedge_applied"] for row in result.per_dim_scores)
    # Stage 3 caps low-confidence proposals at the hedge ceiling.
    assert observe(result) == (("test",), 7, 0)


@pytest.mark.parametrize("batch", [False, True])
def test_collector_sees_assigned_role_without_citing_the_label(tmp_path, batch):
    rubric = copy.deepcopy(RUBRIC)
    for dim in rubric["dimensions"]:
        dim["allowed_source_classes"] = ["test"]
    for name, role in [("README.md", "readme"), ("test_box.py", "test")]:
        file = tmp_path / name
        file.write_text("assert ready")
        for fn, arg, opts in [(assess_path, file, {}), (assess, "assert ready", {"target_name": name})]:
            label = f"SOURCE CLASS: {role}"
            evidence = [
                dict(dim_id=key, evidence_found=True, confidence="high", citations=[
                    dict(quote=label, evidence_id="S1:E1")
                ])
                for key in IDS
            ]
            scores = [dict(dim_id=key, score=9) for key in IDS]
            replies = [evidence, *scores] if batch else [*evidence, *scores]
            with patch.object(backends, "call", side_effect=map(json.dumps, replies)) as mock:
                result = fn(arg, rubric=rubric, backend="stub", batch=batch, **opts)
            for call in mock.call_args_list[:1 if batch else len(IDS)]:
                assert f'{label}\n<SECTION id="S1:E1"' in call.args[0]
            assert observe(result) == ((), 3, 0)


def seeds(path):
    """Take one non-heading line from each distinct accepted quote."""
    if path == BENCHMARK:
        return [
            next(
                line
                for line in path.read_text().splitlines()
                if line.startswith("from ")
            )
        ]
    result = json.loads(path.read_text(encoding="utf-8"))
    quotes = set()
    for row in result["evidence_citations"]:
        for citation in row["citations"]:
            for line in citation["quote"].splitlines():
                if line.strip() and not line.lstrip().startswith("#"):
                    quotes.add(line.strip())
                    break
    if not quotes:
        raise ValueError("No non-heading citation text to replay")
    return sorted(quotes)


def audit(path):
    examples = []
    cases = violations = flips = agree = shared_errors = 0
    quotes = seeds(path)
    with tempfile.TemporaryDirectory() as folder:
        for quote in quotes:
            rows = iter(challenge(Path(folder), quote))
            for single in rows:
                batch = next(rows)
                same = single["observed"] == batch["observed"]
                agree += same
                shared_errors += same and not single["ok"]
                for row in (single, batch):
                    cases += 1
                    violations += not row["ok"]
                    changed = row["expected"][2] != row["observed"][2]
                    flips += changed
                    if not row["ok"] and len(examples) < 2:
                        examples.append(row)
    return dict(
        seed=path.name,
        quotes=len(quotes),
        cases=cases,
        violations=violations,
        feedback_changes=flips,
        agreeing_pairs=agree,
        wrong_agreeing_pairs=shared_errors,
        examples=examples,
    )


if __name__ == "__main__":
    failed = False
    for seed in map(Path, sys.argv[1:] or [BENCHMARK]):
        report = audit(seed)
        print(json.dumps(report))
        failed |= bool(report["violations"])
    sys.exit(int(failed))


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("parent", ["tests", "docs"])
def test_source_role_ignores_unrelated_and_cancelled_ancestors(tmp_path, monkeypatch, parent, batch):
    checkout = tmp_path / parent / "checkout"
    folder = checkout / "src"
    folder.mkdir(parents=True)
    (checkout / parent).mkdir()
    file = folder / "box.py"
    file.write_text("assert ready")
    monkeypatch.chdir(checkout)
    restricted = copy.deepcopy(RUBRIC)
    for dim in restricted["dimensions"]:
        dim["allowed_source_classes"] = ["test"]
    for target in (file, folder):
        relative = target.relative_to(checkout)
        for spelling in (target, relative, Path(parent) / ".." / relative):
            result = replay(spelling, "assert ready", "test", batch=batch)
            assert observe(result) == (("code",), 9, len(IDS))
            result = replay(spelling, "assert ready", "test", batch=batch, rubric=restricted)
            assert observe(result) == ((), 3, 0)


@pytest.mark.parametrize("batch", [False, True])
def test_preamble_and_repeated_zero_headings_have_distinct_pointers(tmp_path, batch):
    file = tmp_path / "README.md"
    file.write_text("intro text\n# 0. Overview\nfirst claim\n# 0. Scope\nsecond claim\n")
    ids = set()
    for quote in ("intro text", "first claim", "second claim"):
        result = replay(file, quote, "test", batch=batch)
        assert observe(result) == (("readme",), 6, 0)
        ids.add(result.evidence_citations[0]["citations"][0]["evidence_id"])
    assert len(ids) == 3
