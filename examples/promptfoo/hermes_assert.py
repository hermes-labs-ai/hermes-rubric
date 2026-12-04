"""Promptfoo text assertion backed by the public Hermes Rubric transaction."""

from __future__ import annotations

from hermes_rubric import AssessmentError, assess


def get_assert(output, context):
    """Apply the suite's policy and retain the unmodified assessment payload."""
    config = context["config"]
    minimum = config["minimum_score"]
    if isinstance(minimum, bool) or not isinstance(minimum, (int, float)) or not 0 <= minimum <= 10:
        raise ValueError("minimum_score must be a number from 0 to 10")
    backend = config["backend"]
    if not isinstance(backend, str) or not backend.strip():
        raise ValueError("backend must be explicitly configured")
    if not isinstance(output, str):
        raise ValueError("this assertion expects a text output")

    try:
        result = assess(
            output,
            target_name="promptfoo:output",
            target_type=config["rubric"]["target_type"],
            rubric=config["rubric"],
            backend=backend,
            target_window_bytes=config.get("target_window_bytes", 8000),
        )
    except AssessmentError as error:
        return {
            "pass": False,
            "score": 0,
            "reason": f"Hermes Rubric could not assess the output (stage: {error.stage}).",
            "metadata": {"hermes_status": "assessment_error", "hermes_stage": error.stage},
        }

    metadata = {"hermes_rubric": result.to_dict()}
    if result.coverage.status != "complete":
        metadata["hermes_status"] = "partial_coverage"
        return {
            "pass": False,
            "score": 0,
            "reason": "Hermes Rubric inspected only part of the output. Review the coverage report.",
            "metadata": metadata,
        }

    metadata["hermes_status"] = "assessed"
    return {
        "pass": result.aggregate >= minimum,
        "score": result.aggregate / result.max_possible,
        "reason": f"Hermes aggregate {result.aggregate:g}/{result.max_possible:g}. "
        f"Suite minimum {minimum:g}/{result.max_possible:g}.",
        "metadata": metadata,
    }
