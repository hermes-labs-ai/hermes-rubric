"""Check source attribution in the batch experiment with offline T3 replies."""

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


@pytest.fixture
def runner(tmp_path):
    spec = importlib.util.spec_from_file_location("batch_runner", RUNNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.FROZEN_ROOT = tmp_path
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
