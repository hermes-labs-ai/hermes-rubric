"""Carry Hermes assessment evidence through Agent Framework's Evaluator protocol."""

from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from typing import Any

from agent_framework import EvalItem, EvalItemResult, EvalResults, EvalScoreResult, RubricScore

from hermes_rubric import AssessmentError, AssessmentResult, assess_async


class HermesEvaluator:
    """Map text responses and an explicit pass predicate to native EvalResults."""

    name = "hermes-rubric"

    def __init__(
        self,
        *,
        rubric: Mapping[str, Any],
        backend: str,
        pass_when: Callable[[AssessmentResult], bool],
        target_window_bytes: int = 8000,
    ) -> None:
        if not backend or not backend.strip():
            raise ValueError("Choose an explicit Hermes Rubric backend.")
        if not callable(pass_when):
            raise TypeError("Supply a pass_when predicate for native pass/fail results.")
        self.rubric = deepcopy(dict(rubric))
        self.backend = backend
        self.pass_when = pass_when
        self.target_window_bytes = target_window_bytes

    async def evaluate(self, items: Sequence[EvalItem], *, eval_name: str) -> EvalResults:
        counts = {"passed": 0, "failed": 0, "errored": 0}
        outcomes = []
        for index, item in enumerate(items, start=1):
            item_id = str(index)
            try:
                text = item.response
                if not text:
                    raise AssessmentError("input", "No assistant text to assess.")
                assessment = await assess_async(
                    text,
                    target_name=f"response-{item_id}",
                    target_type="agent-output",
                    context=item.context,
                    rubric=self.rubric,
                    backend=self.backend,
                    target_window_bytes=self.target_window_bytes,
                )
            except AssessmentError as error:
                counts["errored"] += 1
                outcomes.append(EvalItemResult(
                    item_id=item_id,
                    status="error",
                    error_code=f"HERMES_{error.stage.upper()}",
                    error_message=f"Hermes assessment could not complete the {error.stage} stage.",
                ))
                continue

            passed = self.pass_when(assessment)
            if type(passed) is not bool:
                raise TypeError("The pass_when predicate must return a bool.")
            counts["passed" if passed else "failed"] += 1
            outcomes.append(EvalItemResult(
                item_id=item_id,
                status="pass" if passed else "fail",
                scores=[EvalScoreResult(
                    name=self.name,
                    score=assessment.aggregate,
                    passed=passed,
                    sample={"hermes_assessment": assessment.to_dict()},
                    dimensions=_typed_dimensions(assessment),
                )],
            ))

        return EvalResults(provider=self.name, run_id=eval_name, result_counts=counts, items=outcomes)


def _typed_dimensions(assessment: AssessmentResult) -> list[RubricScore] | None:
    summaries = assessment.dim_summaries
    # The native Hermes result remains intact in sample even when a typed view
    # would require coercing an authored rubric weight.
    if any(type(item["weight"]) is not int or type(item["score"]) is not int for item in summaries):
        return None
    rationales = {entry["dim_id"]: entry.get("score_rationale", "") for entry in assessment.per_dim_scores}
    return [
        RubricScore(
            id=item["dim_id"],
            score=item["score"],
            applicable=True,
            weight=item["weight"],
            reason=rationales.get(item["dim_id"], ""),
        )
        for item in summaries
    ]
