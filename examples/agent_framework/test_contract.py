"""Exercise the public orchestration path and the native result contract."""

import asyncio
import hashlib
from copy import deepcopy

import pytest
from agent_framework import (
    AgentResponse, EvalItemResult, EvalNotPassedError, EvalResults, EvalScoreResult,
    Message, evaluate_agent,
)

from examples.agent_framework.demo import APPROVED, QUERY, RUBRIC, ContractBackend, run_demo
from examples.agent_framework.hermes_evaluator import HermesEvaluator
from examples.gitlab.assess_fixture import QUOTES
from hermes_rubric.backends import register


def assess_one(text, pass_when, rubric=RUBRIC, target_window_bytes=128):
    register(ContractBackend(), replace=True)
    (result,) = asyncio.run(evaluate_agent(
        responses=AgentResponse(messages=[Message("assistant", [text])]),
        queries=QUERY,
        evaluators=HermesEvaluator(
            rubric=rubric, backend=ContractBackend.name, pass_when=pass_when,
            target_window_bytes=target_window_bytes,
        ),
        tools=[],
    ))
    return result


def test_native_mixed_results_and_evidence():
    result = asyncio.run(run_demo())
    complete, partial, error = result.items
    assert (complete.is_passed, partial.is_failed, error.is_error) == (True, True, True)
    assert (result.passed, result.failed, result.total, len(result.items)) == (1, 1, 2, 3)
    assert result.result_counts["errored"] == 1 and not result.all_passed
    with pytest.raises(EvalNotPassedError):
        result.raise_for_status()
    for item, scope, expected_pass in ((complete, "complete", True), (partial, "partial", False)):
        score, = item.scores
        evidence = score.sample["hermes_assessment"]
        assert score.passed is expected_pass
        assert score.score == evidence["aggregate"] == 9
        assert evidence["coverage"]["status"] == scope
        assert bool(evidence["coverage"]["limitations"]) == (scope == "partial")
        assert evidence["schema_version"] == "1.0"
        assert {entry["quote"] for dim in evidence["evidence_citations"] for entry in dim["citations"]} == set(QUOTES.values())
        assert {dimension.id for dimension in score.dimensions} == set(QUOTES)
    assert complete.scores[0].sample["hermes_assessment"]["receipt"]["inputs"]["target_hash_sha256"] == (
        hashlib.sha256(APPROVED.encode()).hexdigest()[:16]
    )
    assert error.error_code == "HERMES_EVIDENCE"
    assert error.scores == []


def test_partial_result_uses_the_callers_policy():
    result = assess_one(APPROVED + "\n" + "Extra note. " * 15, lambda _: True)
    score, = result.items[0].scores
    assert score.sample["hermes_assessment"]["coverage"]["status"] == "partial"
    assert score.passed is True and result.all_passed


def test_missing_text_counts_as_an_unscored_error():
    result = assess_one("", lambda _: True)
    assert result.items[0].error_code == "HERMES_INPUT"
    assert result.items[0].scores == []
    assert result.result_counts == {"passed": 0, "failed": 0, "errored": 1}
    assert result.total == 0 and len(result.items) == 1 and not result.all_passed


def test_non_boolean_gate_is_a_caller_error():
    with pytest.raises(TypeError, match="must return a bool"):
        assess_one(APPROVED, lambda _: 1)


def test_fractional_weight_remains_in_native_evidence():
    rubric = deepcopy(RUBRIC)
    rubric["dimensions"][0]["weight"] = 1.5
    result = assess_one(APPROVED, lambda _: True, rubric)
    score, = result.items[0].scores
    assert score.dimensions is None
    assert score.sample["hermes_assessment"]["dim_summaries"][0]["weight"] == 1.5


def test_ungated_score_is_distinct_from_a_native_pass():
    score = EvalScoreResult(name="advisory-probe", score=8.5)
    # Control only. The example never creates an undocumented item status.
    item = EvalItemResult(item_id="probe", status="scored", scores=[score])
    result = EvalResults(provider="probe", items=[item])
    assert score.passed is None
    assert not item.is_passed and not item.is_failed and not item.is_error
    assert result.total == 0 and not result.all_passed
    with pytest.raises(EvalNotPassedError):
        result.raise_for_status()
