"""Map native Hermes Rubric results to an offline MLflow custom scorer."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from hermes_rubric import AssessmentError, assess

SCORER_NAME = "hermes_rubric"


def make_scorer(
    *,
    rubric: Mapping[str, Any],
    backend: str,
    output_field: str,
    target_window_bytes: int = 8000,
):
    """Build an MLflow scorer for one explicit text field in each output row."""
    if not backend or not backend.strip():
        raise ValueError("Choose an explicit Hermes Rubric backend.")
    if not output_field or not output_field.strip():
        raise ValueError("Choose the text field to assess.")

    rubric = deepcopy(dict(rubric))
    dimension_ids = [dimension.get("id") for dimension in rubric.get("dimensions", ())]
    if any(not isinstance(dim, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", dim) for dim in dimension_ids):
        raise ValueError("Use short dimension IDs made of letters, numbers, underscores, or hyphens.")
    if len(set(dimension_ids)) != len(dimension_ids):
        raise ValueError("Use unique dimension IDs for MLflow feedback names.")

    try:
        from mlflow.entities import AssessmentError as FeedbackError
        from mlflow.entities import Feedback
        from mlflow.genai.scorers import scorer
    except ModuleNotFoundError as error:
        if error.name != "mlflow":
            raise
        raise RuntimeError("Install the example's requirements.txt to use MLflow.") from error

    def failed(stage: str):
        return Feedback(
            name=f"{SCORER_NAME}/aggregate",
            value=None,
            error=FeedbackError(
                error_code=f"HERMES_{stage.upper()}",
                error_message=f"Hermes assessment could not complete the {stage} stage.",
            ),
        )

    @scorer(name=SCORER_NAME)
    def hermes_rubric(outputs):
        target = outputs.get(output_field) if isinstance(outputs, Mapping) else None
        if not isinstance(target, str) or not target.strip():
            return failed("input")
        try:
            result = assess(
                target,
                target_name=output_field,
                target_type="agent-output",
                rubric=rubric,
                backend=backend,
                target_window_bytes=target_window_bytes,
            )
        except AssessmentError as error:
            return failed(error.stage)

        coverage = result.coverage.to_dict()
        prefix = SCORER_NAME if coverage["status"] == "complete" else f"{SCORER_NAME}/partial"
        metadata = {
            "schema_version": result.schema_version,
            "coverage": json.dumps(coverage, sort_keys=True),
            "evidence_citations": json.dumps(result.evidence_citations, sort_keys=True),
            "receipt": json.dumps(result.receipt, sort_keys=True),
            "max_possible": json.dumps(result.max_possible),
        }
        feedback = [
            Feedback(
                name=f"{prefix}/aggregate",
                value=result.aggregate,
                rationale=result.hedge_note or None,
                metadata=metadata,
            )
        ]
        feedback.extend(
            Feedback(
                name=f"{prefix}/dimension/{dimension['dim_id']}",
                value=dimension["score"],
                rationale=dimension.get("score_rationale") or None,
                metadata={"coverage_status": coverage["status"]},
            )
            for dimension in result.per_dim_scores
        )
        return feedback

    return hermes_rubric
