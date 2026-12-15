"""Regression test for stage-3 LLM dim_id drift in compute_aggregate.

Stage-3 LLMs sometimes return the dim NAME in the `dim_id` field instead of
the synthesized `dim_N` id. Without name-fallback in compute_aggregate,
this silently zeroes the aggregate when all dims drift (or biases it
upward when only some drift, by dropping the drifted-and-typically-lower
dims from the weighted average).

Caught 2026-04-26: eval-coverage rubric showed aggregate=0.0 despite per-dim
scores in [2,6]. id_mismatch_count was 7-of-7. The fallback chain
(by-id → by-name → by-normalized-name) recovered the correct aggregate (5.6).
"""

from __future__ import annotations

import pytest

from hermes_rubric.score import compute_aggregate


def _rubric():
    return {
        "rubric_intent": "test",
        "target_type": "test",
        "dimensions": [
            {"id": "dim_1", "name": "Audience Mapping", "weight": 3,
             "description": "x", "evidence_instructions": "y", "hedge": False},
            {"id": "dim_2", "name": "Mechanism Isolation", "weight": 2,
             "description": "x", "evidence_instructions": "y", "hedge": False},
            {"id": "dim_3", "name": "Cross-Audience Consolidation", "weight": 1,
             "description": "x", "evidence_instructions": "y", "hedge": False},
        ],
    }


def test_aggregate_with_id_drift_recovers():
    """All 3 dims have LLM-drifted dim_ids (returning name-as-id). Without
    fallback, aggregate would be 0.0. With fallback, it's the real
    weighted average."""
    scores = [
        {"dim_id": "Audience Mapping", "dim_name": "Audience Mapping",
         "score": 6, "hedge_applied": False},
        {"dim_id": "Mechanism Isolation", "dim_name": "Mechanism Isolation",
         "score": 6, "hedge_applied": False},
        {"dim_id": "Cross-Audience Consolidation", "dim_name": "Cross-Audience Consolidation",
         "score": 2, "hedge_applied": False},
    ]
    result = compute_aggregate(_rubric(), scores)
    # weighted avg = (6*3 + 6*2 + 2*1) / (3+2+1) = 32/6 = 5.333... → rounded to 5.3
    assert result["aggregate"] == 5.3, f"expected 5.3, got {result['aggregate']}"
    assert result["id_mismatch_count"] == 3
    assert len(result["dim_summaries"]) == 3


def test_aggregate_with_no_drift_unchanged():
    """No drift: synthesized dim_ids match scoring dim_ids exactly. Aggregate
    is computed normally, no mismatches."""
    scores = [
        {"dim_id": "dim_1", "dim_name": "Audience Mapping",
         "score": 6, "hedge_applied": False},
        {"dim_id": "dim_2", "dim_name": "Mechanism Isolation",
         "score": 6, "hedge_applied": False},
        {"dim_id": "dim_3", "dim_name": "Cross-Audience Consolidation",
         "score": 2, "hedge_applied": False},
    ]
    result = compute_aggregate(_rubric(), scores)
    assert result["aggregate"] == 5.3
    assert result["id_mismatch_count"] == 0


def test_aggregate_with_partial_drift_does_not_drop_dims():
    """Only some dim_ids drift. Without fallback, those dims are silently
    dropped from the aggregate. With fallback, they contribute correctly."""
    scores = [
        {"dim_id": "dim_1", "dim_name": "Audience Mapping",
         "score": 6, "hedge_applied": False},
        # This one drifted: weight 2, score 6, would be dropped without fallback
        {"dim_id": "Mechanism Isolation", "dim_name": "Mechanism Isolation",
         "score": 6, "hedge_applied": False},
        # And this one: weight 1, score 2, would also be dropped
        {"dim_id": "Cross-Audience Consolidation", "dim_name": "Cross-Audience Consolidation",
         "score": 2, "hedge_applied": False},
    ]
    result = compute_aggregate(_rubric(), scores)
    # With dropping: only dim_1 (weight 3, score 6) contributes → aggregate = 6.0
    # With fallback: all 3 contribute → aggregate = 5.3
    assert result["aggregate"] == 5.3, (
        f"partial drift produced {result['aggregate']} — fallback didn't fire "
        "for the drifted dims; aggregate was biased upward by dropping them"
    )
    assert result["id_mismatch_count"] == 2


def test_aggregate_with_normalized_name_drift():
    """LLM returned dim_id with case + dash drift (e.g., 'mechanism_isolation'
    when the rubric named it 'Mechanism Isolation'). The normalized-name
    fallback should still match."""
    scores = [
        {"dim_id": "dim_1", "dim_name": "Audience Mapping",
         "score": 6, "hedge_applied": False},
        {"dim_id": "mechanism_isolation", "dim_name": "Mechanism Isolation",
         "score": 6, "hedge_applied": False},
        {"dim_id": "cross-audience-consolidation", "dim_name": "Cross-Audience Consolidation",
         "score": 2, "hedge_applied": False},
    ]
    result = compute_aggregate(_rubric(), scores)
    assert result["aggregate"] == 5.3
    assert result["id_mismatch_count"] == 2


def test_empty_is_distinct_from_zero():
    with pytest.raises(ValueError):
        compute_aggregate(_rubric(), [])
    rows = [{"dim_id": d["id"], "score": 0} for d in _rubric()["dimensions"]]
    assert compute_aggregate(_rubric(), rows)["aggregate"] == 0


def test_no_reusing_one_score_for_two_dimensions():
    rows = [{"dim_id": d["id"], "score": 7} for d in _rubric()["dimensions"]]
    for replacement in [rows[0], dict(rows[0], dim_name="Mechanism Isolation"),
                        {"dim_id": "absent", "score": 8}]:
        with pytest.raises(ValueError):
            compute_aggregate(_rubric(), [rows[0], replacement, rows[2]])
    with pytest.raises(ValueError):
        compute_aggregate(_rubric(), rows[1:])
    ambiguous = _rubric()
    ambiguous["dimensions"][0]["name"] = "mechanism-isolation"
    with pytest.raises(ValueError):
        compute_aggregate(ambiguous, [rows[0], {"dim_id": "mechanism_isolation", "score": 3}, rows[2]])


def _rows():
    return [{"dim_id": d["id"], "score": s} for d, s in zip(_rubric()["dimensions"], (9, 3, 6))]


@pytest.mark.parametrize("replacement", [
    None, {}, {"dim_id": "dim_1"}, {"dim_id": [], "score": 9},
    {"dim_id": 1, "dim_name": "Audience Mapping", "score": 9},
    {"dim_id": "dim_1", "dim_name": [], "score": 9},
    {"dim_id": "Audience Mapping", "dim_name": "Mechanism Isolation", "score": 9},
])
def test_malformed_score_assignment_raises_value_error(replacement):
    with pytest.raises(ValueError):
        compute_aggregate(_rubric(), [replacement, *_rows()[1:]])


@pytest.mark.parametrize("field,bad", [("id", []), ("name", None), ("id", ""), ("name", " ")])
def test_malformed_rubric_identity_raises_value_error(field, bad):
    rubric = _rubric()
    rubric["dimensions"][0][field] = bad
    with pytest.raises(ValueError):
        compute_aggregate(rubric, _rows())


@pytest.mark.parametrize("bad", [True, "2", None, -1, float("nan"), float("inf")])
def test_invalid_numbers_cannot_enter_the_weighted_mean(bad):
    rubric, rows = _rubric(), _rows()
    rubric["dimensions"][0]["weight"] = bad
    with pytest.raises(ValueError, match="weight"):
        compute_aggregate(rubric, rows)
    rows[0]["score"] = bad
    with pytest.raises(ValueError, match="score"):
        compute_aggregate(_rubric(), rows)


@pytest.mark.parametrize("weight", [1e308, 10**400], ids=["float", "integer"])
def test_large_finite_weights_keep_relative_influence_and_reported_values(weight):
    rubric = _rubric()
    for dim, value in zip(rubric["dimensions"], [weight, weight // 2, 1.0]):
        dim["weight"] = value
    result = compute_aggregate(rubric, _rows())
    assert result["aggregate"] == 7.0
    assert result["dim_summaries"][0]["weight"] == weight


def test_name_only_alias_retains_original_rounding():
    rows = _rows()
    rows[0] = {"dim_name": "audience-mapping", "score": 2.5}
    result = compute_aggregate(_rubric(), rows)
    assert result["aggregate"] == 3.2  # round(19.5 / 6, 1)
    assert result["id_mismatch_count"] == 1


def test_large_weight_sum_has_headroom_for_rounding():
    # Each product fits, but repeated addition can round up to infinity.
    dims = [{"id": str(i), "name": str(i), "weight": 1.057466549919009e306} for i in range(17)]
    rows = [{"dim_id": d["id"], "score": 10} for d in dims]
    assert compute_aggregate({"dimensions": dims}, rows)["aggregate"] == 10.0


def test_repeated_unknown_id_cannot_be_split_by_name():
    rows = [dict(dim_id="missing", dim_name=d["name"], score=7) for d in _rubric()["dimensions"]]
    with pytest.raises(ValueError, match="Duplicate score dimension ID"):
        compute_aggregate(_rubric(), rows)
    for row in rows:
        del row["dim_id"]
    assert compute_aggregate(_rubric(), rows)["aggregate"] == 7
