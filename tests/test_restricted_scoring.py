"""A source restriction isolates the scoring prompt even when batching is requested."""

import json
from unittest.mock import patch

import pytest

from hermes_rubric import score


@pytest.mark.parametrize("missing", [False, True])
def test_restricted_scores_do_not_share_evidence_in_batch_mode(missing):
    ids = ["first", "tested", "last", "verified"]
    dimensions = [dict(id=key, name=key) for key in ids]
    evidence = []
    for dim in dimensions:
        key = dim["id"]
        restricted = key in {"tested", "verified"}
        if restricted:
            dim["allowed_source_classes"] = ["test"]
        found = not (missing and key == "tested")
        citation = dict(quote=f"quote-{key}", source_class="test" if restricted else "code")
        hedge = not found or key == "verified"
        evidence.append(
            dict(
                dim_id=key,
                evidence_found=found,
                evidence_summary=f"summary-{key}",
                citations=[citation] if found else [],
                hedge=hedge,
                confidence="low" if hedge else "high",
            )
        )

    prompts = []

    def reply(prompt, backend):
        visible = tuple(key for key in ids if f"summary-{key}" in prompt)
        prompts.append(visible)
        for row in evidence:
            key = row["dim_id"]
            assert (f"quote-{key}" in prompt) == (key in visible and row["evidence_found"])
        proposals = {"first": 5, "tested": 9, "last": 8, "verified": 10}
        rows = [
            dict(dim_id=k, score=proposals[k], evidence_drove_score="proposal") for k in visible
        ]
        return json.dumps(rows[::-1] if len(rows) > 1 else rows[0])

    with patch.object(score.backends, "call", side_effect=reply):
        scores = score.score_dimensions(
            {"dimensions": dimensions}, evidence, backend="stub", batch=True
        )

    assert sorted(prompts) == [("first", "last"), ("tested",), ("verified",)]
    assert [row["dim_id"] for row in scores] == ids
    assert [row["score"] for row in scores] == [5, 3 if missing else 9, 8, 7]
    assert scores[3]["hedge_applied"] is True
    if missing:
        assert scores[1]["hedge_applied"] is True
        assert scores[1]["evidence_drove_score"] == ""
        assert "summary-tested" in scores[1]["score_rationale"]
