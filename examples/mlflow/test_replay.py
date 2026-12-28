"""Check what MLflow persists after a native offline evaluation."""

import hashlib
import json

from demo import QUOTES, run


def test_read_back_native_assessments(tmp_path, monkeypatch):
    monkeypatch.setenv("MLFLOW_DISABLE_TELEMETRY", "true")
    result = run(tmp_path)
    rows = result["assessments"]
    assert set(rows) == {"complete", "partial", "missing-target", "malformed-score"}
    assert result["metrics"]["hermes_rubric/aggregate/mean"] == 8.0
    assert result["metrics"]["hermes_rubric/partial/aggregate/mean"] == 8.0

    for case, prefix in (("complete", "hermes_rubric"), ("partial", "hermes_rubric/partial")):
        assess = rows[case]
        assert set(assess) == {f"{prefix}/aggregate", *(f"{prefix}/dimension/{dim}" for dim in QUOTES)}
        for feedback in assess.values():
            assert feedback["feedback"] == {"value": 8.0}

        metadata = assess[f"{prefix}/aggregate"]["metadata"]
        coverage = json.loads(metadata["coverage"])
        assert coverage["status"] == case
        assert bool(coverage["limitations"]) == (case == "partial")
        assert metadata["schema_version"] == "1.0"
        assert json.loads(metadata["max_possible"]) == 10.0
        citations = json.loads(metadata["evidence_citations"])
        assert {entry["quote"] for dimension in citations for entry in dimension["citations"]} == set(QUOTES.values())

        target = "\n".join(QUOTES.values())
        if case == "partial":
            target += "\n" + ("Fictional overflow. " * 24)
        receipt = json.loads(metadata["receipt"])
        assert receipt["inputs"]["target_hash_sha256"] == hashlib.sha256(target.encode()).hexdigest()[:16]
        assert coverage["total_bytes"] == len(target.encode())

    for case, code in (("missing-target", "HERMES_INPUT"), ("malformed-score", "HERMES_SCORE")):
        assert set(rows[case]) == {"hermes_rubric/aggregate"}
        feedback = rows[case]["hermes_rubric/aggregate"]["feedback"]
        assert feedback["value"] is None
        assert feedback["error"]["error_code"] == code


def test_reject_duplicate_or_invalid_metric_names():
    import pytest

    from hermes_scorer import make_scorer

    for ids in (["duplicate", "duplicate"], ["안전"], ["parent/child"]):
        with pytest.raises(ValueError, match="dimension IDs"):
            make_scorer(
                rubric={"dimensions": [{"id": dimension_id} for dimension_id in ids]},
                backend="fixture",
                output_field="handoff",
            )
