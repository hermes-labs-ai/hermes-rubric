"""Tests for scoring stage, including hedge enforcement."""

import json
import pytest
from unittest.mock import patch


def _make_rubric():
    return {
        "rubric_intent": "rate paper quality",
        "target_type": "paper",
        "dimensions": [
            {"id": "dim_1", "name": "Evidence Grounding", "description": "Claims cite sources.",
             "evidence_instructions": "Look for pointers.", "weight": 3, "hedge": False},
            {"id": "dim_2", "name": "Precision", "description": "Numbers are specific.",
             "evidence_instructions": "Find numbers.", "weight": 2, "hedge": False},
            {"id": "dim_3", "name": "Limitations", "description": "Limitations named.",
             "evidence_instructions": "Limitations section.", "weight": 1, "hedge": True},
        ]
    }


def _make_evidence(dim_id, confidence="high", hedge=False, found=True):
    return {
        "dim_id": dim_id,
        "dim_name": dim_id,
        "evidence_found": found,
        "confidence": confidence,
        "hedge": hedge,
        "citations": [{"quote": "results show 96.4%", "location": "file:line 42"}],
        "evidence_summary": "Clear evidence found in results section.",
    }


def _make_score_response(dim_id, score):
    return json.dumps({
        "dim_id": dim_id,
        "dim_name": dim_id,
        "score": score,
        "score_rationale": "Based on evidence.",
        "evidence_drove_score": "quote from results",
        "hedge_applied": False,
    })


def test_hedge_clamps_score_to_midrange():
    """Hedged dimensions cannot score 0-2 or 8-10."""
    from hermes_rubric import score as score_mod

    rubric = _make_rubric()
    evidence_list = [
        _make_evidence("dim_1", confidence="high", hedge=False),
        _make_evidence("dim_2", confidence="high", hedge=False),
        _make_evidence("dim_3", confidence="low", hedge=True),
    ]

    score_responses = [
        _make_score_response("dim_1", 9),
        _make_score_response("dim_2", 7),
        _make_score_response("dim_3", 9),  # should be clamped to 7
    ]

    with patch.object(score_mod.backends, "call", side_effect=score_responses):
        scores = score_mod.score_dimensions(rubric=rubric, evidence_list=evidence_list, backend="claude-cli")

    dim3_score = next(s for s in scores if s["dim_id"] == "dim_3")
    assert dim3_score["score"] <= 7, f"Hedge not applied: score={dim3_score['score']}"
    assert dim3_score["score"] >= 3


def test_no_evidence_caps_score():
    """evidence_found=false caps score at 3."""
    from hermes_rubric import score as score_mod

    rubric = _make_rubric()
    evidence_list = [
        _make_evidence("dim_1", found=False, confidence="low", hedge=True),
        _make_evidence("dim_2", found=True, confidence="high", hedge=False),
        _make_evidence("dim_3", found=True, confidence="medium", hedge=True),
    ]

    score_responses = [
        _make_score_response("dim_1", 8),  # should be capped at 3
        _make_score_response("dim_2", 8),
        _make_score_response("dim_3", 5),
    ]

    with patch.object(score_mod.backends, "call", side_effect=score_responses):
        scores = score_mod.score_dimensions(rubric=rubric, evidence_list=evidence_list, backend="claude-cli")

    dim1_score = next(s for s in scores if s["dim_id"] == "dim_1")
    assert dim1_score["score"] <= 3, f"No-evidence cap not applied: score={dim1_score['score']}"


@pytest.mark.parametrize(
    ("raw", "expected_score"),
    [
        (json.dumps({"score": 8}), 8),
        (json.dumps({"dim_id": "wrong", "dim_name": "Drifted", "score": 8}), 8),
    ],
    ids=["identity-omitted", "identity-drifted"],
)
def test_per_dimension_scores_pin_canonical_dimension_identity(raw, expected_score):
    """The synthesized rubric, not Stage 3 output, owns dimension identity."""
    from hermes_rubric import score as score_mod

    rubric = _make_rubric()
    evidence_list = [_make_evidence("dim_1")]

    with patch.object(score_mod.backends, "call", return_value=raw):
        scores = score_mod.score_dimensions(
            rubric=rubric,
            evidence_list=evidence_list,
            backend="stub",
        )

    assert scores[0]["dim_id"] == "dim_1"
    assert scores[0]["dim_name"] == "Evidence Grounding"
    assert scores[0]["score"] == expected_score
    assert "score_rationale" in scores[0]
    assert "evidence_drove_score" in scores[0]
    assert "hedge_applied" in scores[0]


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        json.dumps({"score_rationale": "score omitted"}),
        json.dumps({"score": "not numeric"}),
    ],
    ids=["malformed-json", "missing-score", "invalid-score"],
)
def test_per_dimension_invalid_response_does_not_become_score_three(raw):
    """A Stage-3 response failure must not look like an ordinary score."""
    from hermes_rubric import score as score_mod

    with patch.object(score_mod.backends, "call", return_value=raw):
        with pytest.raises(ValueError):
            score_mod.score_dimensions(
                rubric=_make_rubric(),
                evidence_list=[_make_evidence("dim_1")],
                backend="stub",
            )


def test_per_dimension_omitted_fields_still_apply_hedge_clamp():
    """An incomplete Stage-3 response remains safe to clamp."""
    from hermes_rubric import score as score_mod

    rubric = _make_rubric()
    evidence_list = [_make_evidence("dim_1", hedge=True)]

    with patch.object(score_mod.backends, "call", return_value=json.dumps({"score": 10})):
        scores = score_mod.score_dimensions(
            rubric=rubric,
            evidence_list=evidence_list,
            backend="stub",
        )

    assert scores[0]["score"] == 7
    assert scores[0]["hedge_applied"] is True
    assert "clamped" in scores[0]["score_rationale"]


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("found, expected", [(True, 5), (False, 3)])
def test_in_range_score_preserves_evidence_hedge(batch, found, expected):
    """An evidence hedge still applies when the model proposes an in-range score."""
    from hermes_rubric import score as score_mod

    rubric = _make_rubric()
    rubric["dimensions"] = rubric["dimensions"][:2]
    thin = _make_evidence("dim_1", confidence="low", hedge=True, found=found)
    if not found:
        thin["citations"] = []
    responses = [_make_score_response("dim_1", 5), _make_score_response("dim_2", 5)]
    if batch:
        responses = [json.dumps([json.loads(raw) for raw in reversed(responses)])]

    with patch.object(score_mod.backends, "call", side_effect=responses) as call:
        scores = score_mod.score_dimensions(
            rubric, [thin, _make_evidence("dim_2")], backend="stub", batch=batch,
        )

    assert call.call_count == (1 if batch else 2)
    assert [s["score"] for s in scores] == [expected, 5]
    assert [s["hedge_applied"] for s in scores] == [True, False]
    assert "clamped" not in scores[0]["score_rationale"]
    aggregate = score_mod.compute_aggregate(rubric, scores)
    assert aggregate["hedge_dims"] == ["Evidence Grounding"]
    assert "Evidence Grounding" in aggregate["hedge_note"]
    assert [d["hedge"] for d in aggregate["dim_summaries"]] == [True, False]


def test_aggregate_weighted():
    """Aggregate respects dimension weights."""
    from hermes_rubric import score as score_mod

    rubric = _make_rubric()
    # dim_1 weight=3, dim_2 weight=2, dim_3 weight=1
    scores = [
        {"dim_id": "dim_1", "score": 10, "hedge_applied": False},
        {"dim_id": "dim_2", "score": 0, "hedge_applied": False},
        {"dim_id": "dim_3", "score": 5, "hedge_applied": True},
    ]
    result = score_mod.compute_aggregate(rubric=rubric, scores=scores)
    # (10*3 + 0*2 + 5*1) / 6 = 35/6 ≈ 5.8
    assert result["aggregate"] == pytest.approx(35 / 6, abs=0.2)


def test_hedge_dims_reported_in_aggregate():
    """Hedged dimensions are reported in the aggregate output."""
    from hermes_rubric import score as score_mod

    rubric = _make_rubric()
    scores = [
        {"dim_id": "dim_1", "score": 8, "hedge_applied": False},
        {"dim_id": "dim_2", "score": 7, "hedge_applied": False},
        {"dim_id": "dim_3", "score": 5, "hedge_applied": True},
    ]
    result = score_mod.compute_aggregate(rubric=rubric, scores=scores)
    assert len(result["hedge_dims"]) > 0


@pytest.mark.parametrize("fields", [
    '"score":true', '"score":false', '"score":"8"', '"score":8.0', '"score":8.75',
    '"score":1e999', '"score":-1', '"score":11', '"score":NaN', '"score":Infinity',
    '"score":1,"score":10', r'"score":1,"scor\u0065":10',
    '"score":9,"hedge_applied":"false"', '"score":9,"score_rationale":null',
    '"score":9,"evidence_drove_score":{}', '"score":9,"extra":[1e999]',
    '"score":9,"extra":NaN',
])
def test_invalid_score_fields_fail_singly_and_retry_the_entire_batch(fields):
    from hermes_rubric import score as score_mod

    rubric = _make_rubric()
    evidence = [_make_evidence("dim_1"), _make_evidence("dim_2", hedge=True)]
    bad = '{"dim_id":"dim_2",' + fields + '}'
    with patch.object(score_mod.backends, "call", return_value=bad):
        with pytest.raises(ValueError):
            score_mod.score_dimensions(rubric, evidence[1:], backend="stub")
    batch = '[{"dim_id":"dim_1","score":9},' + bad + ']'
    replies = [batch, '{"score":0}', '{"score":10}']
    with patch.object(score_mod.backends, "call", side_effect=replies) as call:
        scores = score_mod.score_dimensions(rubric, evidence, backend="stub", batch=True)
    assert call.call_count == 3
    assert [s["score"] for s in scores] == [0, 7]
    assert scores[1]["hedge_applied"] is True


@pytest.mark.parametrize("batch", [False, True])
def test_fenced_score_json_uses_the_same_validation(batch):
    from hermes_rubric import score as score_mod

    evidence = [_make_evidence("dim_1"), _make_evidence("dim_2")]
    rows = [dict(dim_id="dim_1", score=0), dict(dim_id="dim_2", score=10)]
    replies = [rows[::-1]] if batch else rows
    fenced = ["```json\n" + json.dumps(row) + "\n```" for row in replies]
    with patch.object(score_mod.backends, "call", side_effect=fenced):
        valid = score_mod.score_dimensions(_make_rubric(), evidence, backend="stub", batch=batch)
    assert [s["score"] for s in valid] == [0, 10]
    bad = '~~~json\n{"score":1,"score":10}\n~~~'
    with patch.object(score_mod.backends, "call", return_value=bad):
        with pytest.raises(ValueError):
            score_mod.score_dimensions(_make_rubric(), evidence, backend="stub", batch=batch)


@pytest.mark.parametrize("raw", [
    'Earlier proposal {"score":3} was withdrawn.',
    '{"score":3} {"score":9}',
    '[{"score":3}]',
    '{"score":3,"hedge_applied":1}',
    '{"score":3,"extra":-Infinity}',
])
def test_ambiguous_or_invalid_replies_never_produce_a_score(raw):
    from hermes_rubric import score as score_mod

    with patch.object(score_mod.backends, "call", return_value=raw):
        with pytest.raises(ValueError):
            score_mod.score_dimensions(_make_rubric(), [_make_evidence("dim_1")], backend="stub")
