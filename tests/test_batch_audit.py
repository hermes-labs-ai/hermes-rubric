"""Small independent rosters exercise the historical analysis without private data."""

import csv
import importlib.util
import json
from pathlib import Path

import pytest

EXPERIMENT = (
    Path(__file__).resolve().parents[1] / "experiments" / "batch-equiv-2026-04-25"
)
spec = importlib.util.spec_from_file_location("batch_audit", EXPERIMENT / "analyze.py")
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)


def test_committed_inputs_expose_shared_failure():
    assert analysis.fixtures(EXPERIMENT)["evidence_roster_mismatches"] == [
        "gemini/T1",
        "gemini/T3",
        "gemini/T4",
        "qwen/T4",
    ]


def make(root, *changes):
    dims = [dict(id=k, name=k, weight=1) for k in "ab"]
    rubric = dict(dimensions=dims)
    evidence = [dict(dim_id=d["id"]) for d in dims]
    fixture = root / "frozen" / "qwen" / "T1"
    fixture.mkdir(parents=True)
    (fixture / "rubric.json").write_text(json.dumps(rubric))
    (fixture / "evidence.json").write_text(json.dumps(evidence))
    with (root / "RUNS-MANIFEST.csv").open("w") as f:
        writer = csv.DictWriter(
            f, fieldnames=[*analysis.FIELDS, "path"], extrasaction="ignore"
        )
        writer.writeheader()
        for i, change in enumerate(changes):
            batch = change.get("batch", bool(i))
            flags = change.get("flags", [batch, not batch])
            scores = [
                dict(dim_id=k, dim_name=k, score=s, hedge_applied=h)
                for k, s, h in zip("ab", [3, 7], flags)
            ]
            summaries = [
                dict(
                    dim_id=s["dim_id"],
                    name=s["dim_name"],
                    weight=1,
                    score=s["score"],
                    hedge=s["hedge_applied"],
                )
                for s in scores
            ]
            record = dict(
                backend="dashscope-qwen",
                model_id="model",
                tool_version="test",
                backend_label="model+batch" if batch else "model",
                rep=0,
                target_id="T1",
                mode="batched" if batch else "per_dim",
                sub_exp="main_a",
                started_at=str(i),
                aggregate=5.0,
                n_backend_calls=1,
                fallback_used=False,
                prompt_template_hashes={"a": "hash"},
                rubric_hash=analysis.digest(rubric),
                evidence_hash=analysis.digest(evidence),
                scores=scores,
                dim_summaries=summaries,
            )
            record.update(change)
            path = f"runs/{record['sub_exp']}/{i}.json"
            (root / path).parent.mkdir(exist_ok=True, parents=True)
            (root / path).write_text(json.dumps(record))
            writer.writerow(dict(record, path=path))
    return analysis.audit(root, root)


def test_perfect_score_agreement_can_reverse_every_hedge(tmp_path):
    report = make(tmp_path, {}, {})
    assert report["equivalence"] == "not established"
    (pair,) = report["pairs"]
    assert pair["score_kappa"] == 1
    assert pair["hedge_applied_kappa"] == -1


def test_constant_flags(tmp_path):
    (pair,) = make(tmp_path, *[{"flags": [False, False]}] * 2)["pairs"]
    assert pair["hedge_applied_kappa"] is None
    assert pair["hedge_applied_matches"] == 2


@pytest.mark.parametrize(
    "change",
    [
        dict(evidence_hash="wrong"),
        dict(model_id="other"),
        dict(fallback_used=True),
        dict(scores=[]),
        dict(dim_summaries=[]),
        dict(aggregate=4),
        dict(sub_exp="main_b"),
        dict(prompt_template_hashes={"a": "other"}),
        dict(rubric_hash="other"),
    ],
)
def test_inadmissible_pairs(tmp_path, change):
    assert not make(tmp_path, {}, change)["pairs"]


def test_no_latest_retry_selection_or_silent_file_loss(tmp_path):
    assert make(tmp_path, {}, {}, {})["counts"]["ambiguous_groups"] == 1
    (tmp_path / "runs/main_a/0.json").unlink()
    with pytest.raises(FileNotFoundError):
        analysis.audit(tmp_path, tmp_path)


def test_apparent_repeatability_noise_is_between_backends():
    from statistics import stdev

    cells = {}
    with (EXPERIMENT / "RUNS-MANIFEST.csv").open() as f:
        for r in csv.DictReader(f):
            if (r["sub_exp"], r["mode"], r["target_id"]) == ("main_a", "batched", "T2"):
                cells.setdefault(r["backend_label"], []).append(float(r["aggregate"]))
    assert sorted(cells.values()) == [[3.0]*10, [5.9]*10]
    assert all(stdev(v) == 0 for v in cells.values())
    assert round(stdev(sum(cells.values(), [])), 3) == 1.488


@pytest.mark.parametrize("bad", [None, [], [{"dim_id": "a"}] * 2, [{"dim_id": "b"}]])
def test_end_to_end_checks_each_collected_roster(tmp_path, bad):
    first = dict(sub_exp="main_b", evidence=[dict(dim_id=k) for k in "ab"])
    second = dict(sub_exp="main_b", evidence=[dict(dim_id=k) for k in "ba"])
    assert len(make(tmp_path / "valid", first, second)["pairs"]) == 1
    second["evidence"] = bad
    report = make(tmp_path / "invalid", first, second)
    assert not report["pairs"]
    assert report["run_issues"]["wrong_evidence_roster"] == 1
