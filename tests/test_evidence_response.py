"""Provider errors must not become assessment findings."""

import json
from unittest.mock import patch

import pytest

from hermes_rubric import AssessmentError, assess, backends

DIMS = [
    dict(id=key, name=key, description="Ready", evidence_instructions="Look for assertions")
    for key in ("first", "second", "third")
]
RUBRIC = {"rubric_intent": "Inspect readiness", "dimensions": DIMS}
QUOTE = {"evidence_id": "S1:E1", "quote": "assert ready"}
VALID = dict(evidence_found=True, confidence="high", citations=[QUOTE])
ROWS = [dict(VALID, dim_id=d["id"]) for d in DIMS]


@pytest.mark.parametrize("fields", [
    '"evidence_found":"false"', '"evidence_found":1', '"evidence_found":null',
    '"confidence":"high"', '"evidence_found":true,"confidence":"LOW"',
    '"evidence_found":true,"hedge":0', '"evidence_found":true,"evidence_summary":[]',
    '"evidence_found":true,"citations":{}', '"evidence_found":true,"citations":[false]',
    '"evidence_found":true,"citations":[{"quote":9}]',
    '"evidence_found":true,"citations":[{"evidence_id":["S1:E1"]}]',
    '"evidence_found":false,"evidence_found":true',
    r'"evidence_found":true,"confidence":"low","confid\u0065nce":"high"',
    '"evidence_found":true,"extra":NaN', '"evidence_found":true,"extra":[1e999]',
])
def test_malformed_row_stops_singles_and_retries_batch(fields):
    bad = '{"dim_id":"second",' + fields + '}'
    with patch.object(backends, "call", return_value=bad) as calls:
        with pytest.raises(AssessmentError) as error:
            assess("assert ready", rubric=RUBRIC, backend="stub")
        assert error.value.stage == "evidence"
        assert isinstance(error.value.__cause__, ValueError)
        assert calls.call_count == 1

    batch = '[' + ','.join([json.dumps(ROWS[0]), bad, json.dumps(ROWS[-1])]) + ']'
    scores = [dict(dim_id=d["id"], score=9) for d in DIMS]
    replies = [batch, *map(json.dumps, ROWS), json.dumps(scores)]
    with patch.object(backends, "call", side_effect=replies) as calls:
        result = assess("assert ready", rubric=RUBRIC, backend="stub", batch=True)
    assert calls.call_count == len(replies)
    assert result.aggregate == 9
    assert [r["dim_id"] for r in result.evidence_citations] == [d["id"] for d in DIMS]


@pytest.mark.parametrize("batch", [False, True])
def test_grounded_but_uncertain_evidence_preserves_quotes_with_hedge(batch):
    rows = [dict(row) for row in ROWS]
    del rows[0]["confidence"]
    rows[1].update(citations=[QUOTE, dict(QUOTE, quote="invented")], evidence_summary="invented")
    rows[2].update(citations=[dict(QUOTE, quote="invented")], evidence_summary="invented")
    scores = [dict(dim_id=d["id"], score=9) for d in DIMS]
    replies = [rows, scores] if batch else [*rows, *scores]
    raw = ["```json\n" + json.dumps(r) + "\n```" for r in replies]
    with patch.object(backends, "call", side_effect=raw) as calls:
        result = assess("assert ready", rubric=RUBRIC, backend="stub", batch=batch)
    for call in calls.call_args_list[1 if batch else len(rows):]:
        assert "invented" not in call.args[0]
    assert [len(r["citations"]) for r in result.evidence_citations] == [1, 1, 0]
    assert all(r["confidence"] == "low" and r["hedge"] for r in result.evidence_citations)
    assert [s["score"] for s in result.per_dim_scores] == [7, 7, 3]
