"""Tests for G1: Cohen's kappa cross-backend agreement."""

import io
import json
from pathlib import Path

import pytest

from hermes_rubric.agreement import (
    _bin_score,
    _pairwise_kappa,
    cohens_kappa,
    kappa_from_paths,
    main as kappa_main,
)


def _run(scores_by_name: dict[str, float]) -> dict:
    """Build a minimal hermes-rubric run-output dict from {name: score}."""
    return {
        "per_dim_scores": [
            {"dim_id": f"dim_{i}", "dim_name": name, "score": score}
            for i, (name, score) in enumerate(scores_by_name.items(), start=1)
        ]
    }


# ----- bin helpers -----

def test_bin_score_clamps_and_rounds():
    assert _bin_score(7) == 7
    assert _bin_score(7.4) == 7
    assert _bin_score(7.6) == 8
    assert _bin_score(-2) == 0
    assert _bin_score(15) == 10


def test_pairwise_kappa_identical_is_one():
    assert _pairwise_kappa([1, 5, 7, 9], [1, 5, 7, 9]) == 1.0


def test_pairwise_kappa_systematic_disagreement_is_negative():
    # Six dims, raters consistently flip between two categories.
    a = [3, 8, 3, 8, 3, 8]
    b = [8, 3, 8, 3, 8, 3]
    k = _pairwise_kappa(a, b)
    assert k < 0


# ----- end-to-end kappa -----

def test_identical_runs_kappa_is_one():
    """G1 acceptance: identical runs -> kappa = 1.0."""
    scores = {"Evidence Grounding": 8, "Claim Precision": 6, "Limitation Disclosure": 7}
    r1 = _run(scores)
    r2 = _run(scores)
    out = cohens_kappa(r1, r2)
    assert out["mean_kappa"] == 1.0
    assert out["matched_dims"] == 3
    assert out["unmatched_run1"] == []
    assert out["unmatched_run2"] == []


def test_fully_disagreeing_runs_kappa_negative():
    """G1 acceptance: fully disagreeing runs -> kappa < 0."""
    r1 = _run({"A": 2, "B": 9, "C": 2, "D": 9, "E": 2, "F": 9})
    r2 = _run({"A": 9, "B": 2, "C": 9, "D": 2, "E": 9, "F": 2})
    out = cohens_kappa(r1, r2)
    assert out["mean_kappa"] < 0
    assert out["matched_dims"] == 6


def test_partially_agreeing_runs_kappa_in_open_unit_interval():
    """G1 acceptance: realistic partial agreement -> kappa in (0, 1)."""
    # 6 dims; 4 match, 2 differ by a few categories. Expect noticeably > 0
    # but well below 1.0.
    r1 = _run({"A": 8, "B": 7, "C": 6, "D": 5, "E": 4, "F": 9})
    r2 = _run({"A": 8, "B": 7, "C": 6, "D": 5, "E": 7, "F": 3})
    out = cohens_kappa(r1, r2)
    assert 0.0 < out["mean_kappa"] < 1.0
    assert out["matched_dims"] == 6


@pytest.mark.parametrize("run_number", [1, 2])
@pytest.mark.parametrize("reverse_duplicates", [False, True])
def test_duplicate_scored_names_raise(run_number, reverse_duplicates):
    runs = [_run({"Evidence": 8, "Clarity": 6}), _run({"Evidence": 8, "Clarity": 6})]
    entries = runs[run_number - 1]["per_dim_scores"]
    entries.append({"dim_id": "other_id", "name": "Evidence", "score": 2})
    if reverse_duplicates:
        entries[0], entries[-1] = entries[-1], entries[0]

    with pytest.raises(ValueError, match=rf"Duplicate scored dimension name 'Evidence' in run{run_number}"):
        cohens_kappa(*runs)


def test_unique_scored_names_match_across_dimension_ids():
    r1 = _run({"Evidence": 8.2, "Clarity": 6})
    r2 = _run({"Clarity": 6, "Evidence": 7.8})
    r2["per_dim_scores"].append({"dim_id": "unscored", "dim_name": "Evidence"})

    out = cohens_kappa(r1, r2)

    assert out["mean_kappa"] is None
    assert out["matched_kappa"] == 1.0
    assert out["limitations"] == ["unscored_rows"]
    assert out["per_dimension"] == [
        {"dim_name": "Clarity", "score_run1": 6, "score_run2": 6},
        {"dim_name": "Evidence", "score_run1": 8, "score_run2": 8},
    ]


# ----- mismatched rubric handling -----

def test_mismatched_dims_warn_and_drop():
    r1 = _run({"A": 5, "B": 6, "Shared": 7})
    r2 = _run({"X": 5, "Y": 6, "Shared": 7})
    buf = io.StringIO()
    out = cohens_kappa(r1, r2, warn_stream=buf)
    assert out["matched_dims"] == 1
    assert out["unmatched_run1"] == ["A", "B"]
    assert out["unmatched_run2"] == ["X", "Y"]
    assert "WARNING" in buf.getvalue()
    assert "rubric dimensions differ" in buf.getvalue()


def test_no_overlap_raises():
    r1 = _run({"A": 5})
    r2 = _run({"B": 5})
    with pytest.raises(ValueError, match="No matching dimensions"):
        cohens_kappa(r1, r2, warn_stream=io.StringIO())


# ----- file + CLI wrapper -----

def test_kappa_from_paths_roundtrip(tmp_path):
    scores = {"A": 7, "B": 8, "C": 5}
    p1 = tmp_path / "r1.json"
    p2 = tmp_path / "r2.json"
    p1.write_text(json.dumps(_run(scores)))
    p2.write_text(json.dumps(_run(scores)))
    out = kappa_from_paths(str(p1), str(p2))
    assert out["mean_kappa"] == 1.0


def test_kappa_from_paths_reads_utf8_dimension_names(tmp_path, monkeypatch):
    """A non-ASCII dimension name compares the same whatever the host's locale encoding is."""
    scores = {"café": 7, "評価": 3}
    p1 = tmp_path / "r1.json"
    p2 = tmp_path / "r2.json"
    # ensure_ascii=False writes the names themselves, so a non-UTF-8 read fails on them.
    p1.write_text(json.dumps(_run(scores), ensure_ascii=False), encoding="utf-8")
    p2.write_text(json.dumps(_run(scores), ensure_ascii=False), encoding="utf-8")

    encodings: list = []
    read_text = Path.read_text

    def spy(self, *args, **kwargs):
        encodings.append(kwargs.get("encoding", args[0] if args else None))
        return read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", spy)
    out = kappa_from_paths(str(p1), str(p2))

    assert encodings == ["utf-8", "utf-8"]
    assert [d["dim_name"] for d in out["per_dimension"]] == ["café", "評価"]
    assert out["matched_dims"] == 2
    assert out["mean_kappa"] == 1.0


def test_kappa_cli_writes_report(tmp_path, capsys):
    scores = {"A": 7, "B": 8, "C": 5}
    p1 = tmp_path / "r1.json"
    p2 = tmp_path / "r2.json"
    out_path = tmp_path / "kappa.json"
    p1.write_text(json.dumps(_run(scores)))
    p2.write_text(json.dumps(_run(scores)))

    rc = kappa_main(["--run1", str(p1), "--run2", str(p2), "--out", str(out_path)])
    assert rc == 0
    report = json.loads(out_path.read_text())
    assert report["mean_kappa"] == 1.0
    assert report["matched_dims"] == 3


def test_kappa_cli_missing_file_returns_nonzero(tmp_path):
    rc = kappa_main(["--run1", str(tmp_path / "nope.json"), "--run2", str(tmp_path / "nope.json")])
    assert rc == 1


def test_kappa_cli_rejects_duplicate_names_without_writing_report(tmp_path, capsys):
    p1 = tmp_path / "r1.json"
    p2 = tmp_path / "r2.json"
    out_path = tmp_path / "kappa.json"
    p1.write_text(json.dumps(_run({"Evidence": 8})))
    run = _run({"Evidence": 8})
    run["per_dim_scores"].append({"dim_id": "other_id", "dim_name": "Evidence", "score": 8})
    p2.write_text(json.dumps(run))

    rc = kappa_main(["--run1", str(p1), "--run2", str(p2), "--out", str(out_path)])

    assert rc == 1
    output = capsys.readouterr()
    assert output.err == "ERROR: Duplicate scored dimension name 'Evidence' in run2.\n"
    assert output.out == ""
    assert not out_path.exists()


def test_kappa_against_all_cross_pairings():
    from itertools import product

    for n in range(1, 5):
        for a, b in product(product(range(3), repeat=n), repeat=2):
            chance = sum(x == y for x in a for y in b)
            observed = n * sum(x == y for x, y in zip(a, b))
            expected = None if chance == n*n else (observed - chance) / (n*n - chance)
            assert _pairwise_kappa(list(a), list(b)) == expected


def test_perfect_observed_can_have_undefined_kappa():
    run = _run({"A": 3, "B": 3})
    report = cohens_kappa(run, run)
    assert report["mean_kappa"] is report["matched_kappa"] is None
    assert report["observed_agreement"] == 1
    assert report["limitations"] == ["undefined_constant_marginals"]
    assert report["identity"] == {
        "target": "unknown", "rubric": "unknown", "context": "unknown", "source_layout": "unknown"
    }


@pytest.mark.parametrize("bad", [-1, 11, True, float("nan"), None, "5"])
def test_invalid_score_is_not_an_agreement(bad):
    run = _run({"A": bad, "B": 2})
    with pytest.raises(ValueError, match="Invalid score"):
        cohens_kappa(run, run)


def test_same_scores_different_inputs():
    from copy import deepcopy
    from hermes_rubric.receipt import rubric_hash

    a = _run({"A": 8, "B": 2})
    a["rubric"] = {"dimensions": [{"id": "dim_1", "name": "A"}, {"id": "dim_2", "name": "B"}]}
    a["receipt"] = {"inputs": {"target_hash_sha256": "a" * 16},
                    "pipeline": {"stage_1_rubric_hash_sha256": rubric_hash(a["rubric"])}}
    b = deepcopy(a)
    b["rubric"]["dimensions"][0]["weight"] = 3
    with pytest.raises(ValueError, match="receipt"):
        cohens_kappa(a, b)
    b["receipt"]["pipeline"].clear()
    with pytest.raises(ValueError, match="Different rubric"):
        cohens_kappa(a, b)
    b = deepcopy(a)
    b["receipt"]["inputs"]["target_hash_sha256"] = "b" * 16
    with pytest.raises(ValueError, match="Different target"):
        cohens_kappa(a, b)
    b = deepcopy(a)
    b["evidence_citations"] = [{"dim_id": "dim_1"}] * 2
    with pytest.raises(ValueError, match="Evidence dimensions"):
        cohens_kappa(b, b)
    a["coverage"] = {"status": "partial"}
    assert cohens_kappa(a, a)["mean_kappa"] is None
    a["per_dim_scores"].pop()
    with pytest.raises(ValueError, match="Scored dimensions"):
        cohens_kappa(a, a)


def test_compare_source_layouts_and_preserve_legacy_overlap():
    from copy import deepcopy

    a = _run({"Tested": 9, "Documented": 6})
    a["receipt"] = {"inputs": {"target_hash_sha256": "a" * 16}}
    b = deepcopy(a)
    b["receipt"]["inputs"]["source_layout_sha256"] = "b" * 64
    assert cohens_kappa(b, b)["identity"]["source_layout"] == "matching"
    assert cohens_kappa(a, a)["identity"]["source_layout"] == "unknown"
    for left, right in ((a, b), (b, a)):
        report = cohens_kappa(left, right)
        assert report["mean_kappa"] is None
        assert report["matched_kappa"] == 1
        assert report["identity"]["source_layout"] == "unknown"
        assert "missing_source_layout" in report["limitations"]
    a["receipt"]["inputs"]["source_layout_sha256"] = "c" * 64
    with pytest.raises(ValueError, match="Different source_layout"):
        cohens_kappa(a, b)


def test_duplicate_json_keys_cannot_replace_a_score(tmp_path):
    path = tmp_path / "run.json"
    path.write_text('{"per_dim_scores":[{"name":"A","score":1,"score":7},{"name":"B","score":2}]}')
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        kappa_from_paths(str(path), str(path))


def test_evidence_count_must_match_receipt():
    run = _run({"A": 7, "B": 2})
    run["receipt"] = {"pipeline": {"stage_2_evidence_items": 1}}
    with pytest.raises(ValueError, match="count"):
        cohens_kappa(run, run)


def test_generated_then_reused_rubric_checks_each_receipt_before_comparison():
    from copy import deepcopy
    from unittest.mock import patch

    from hermes_rubric import assess, backends
    from hermes_rubric.receipt import rubric_hash

    fixture = Path(__file__).parent / "fixtures/frozen_rubric.json"
    rubric = json.loads(fixture.read_text())
    ids = [d["id"] for d in rubric["dimensions"]]
    evidence = [dict(dim_id=k, evidence_found=False, citations=[]) for k in ids]
    scores = [dict(dim_id=k, score=i % 3 + 1) for i, k in enumerate(ids)]
    args = dict(context="task", batch=True, backend="stub")
    replies = [rubric, evidence, scores, evidence, scores]
    with patch.object(backends, "call", side_effect=[json.dumps(r) for r in replies]):
        first = assess("target", intent="Check behavior", **args)
        second = assess("target", rubric=first.rubric, **args)
    a, b = first.to_dict(), second.to_dict()
    assert rubric_hash(a["rubric"]) != rubric_hash(b["rubric"])
    for left, right in ((a, b), (b, a)):
        result = cohens_kappa(left, right)
        assert result["identity"]["rubric"] == "matching"
        assert result["mean_kappa"] == 1

    altered = deepcopy(b)
    altered["rubric"]["rubric_source"] = "other"
    with pytest.raises(ValueError, match="differs from its receipt"):
        cohens_kappa(a, altered)
    altered["rubric"]["dimensions"][0]["allowed_source_classes"] = ["test"]
    altered["receipt"]["pipeline"]["stage_1_rubric_hash_sha256"] = rubric_hash(altered["rubric"])
    with pytest.raises(ValueError, match="Different rubric"):
        cohens_kappa(a, altered)

    # Without both payloads only the original hashes can be checked.
    del b["rubric"]
    with pytest.raises(ValueError, match="Different rubric"):
        cohens_kappa(a, b)


def test_repeated_score_id_cannot_hide_behind_distinct_names():
    run = _run({"A": 1, "B": 9})
    for row in run["per_dim_scores"]:
        row["dim_id"] = "missing"
    with pytest.raises(ValueError, match="Duplicate scored dimension ID"):
        cohens_kappa(run, run)
    for row in run["per_dim_scores"]:
        del row["dim_id"]
    assert cohens_kappa(run, run)["mean_kappa"] == 1
