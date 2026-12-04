"""Promptfoo text assertion backed by the public Hermes Rubric transaction."""

from __future__ import annotations

from json import JSONDecodeError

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

    rubric = config["rubric"]
    approved_output = config.get("approved_output")
    if approved_output is not None and not isinstance(approved_output, str):
        raise ValueError("approved_output must be text when supplied")
    try:
        result = assess(
            output,
            target_name="promptfoo:output",
            target_type=rubric.get("target_type", "document"),
            rubric=rubric,
            backend=backend,
            target_window_bytes=config.get("target_window_bytes", 8000),
        )
    except AssessmentError as error:
        return {
            "pass": False,
            "score": 0,
            "reason": f"Hermes Rubric could not assess the output (stage: {error.stage}).",
            "metadata": {
                "hermes_status": "assessment_error",
                "hermes_stage": error.stage,
                "hermes_failure_kind": _failure_kind(error),
            },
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

    if any(
        evidence.get("evidence_found") and not evidence.get("citations")
        for evidence in result.evidence_citations
    ):
        metadata["hermes_status"] = "unsupported_evidence"
        return {
            "pass": False,
            "score": 0,
            "reason": "Hermes Rubric reported evidence for a dimension without a checked citation.",
            "metadata": metadata,
        }

    meets_score = result.aggregate >= minimum
    if meets_score and output != approved_output:
        metadata["hermes_status"] = "admission_blocked"
        return {
            "pass": False,
            "score": 0,
            "reason": "The output did not match independently approved text.",
            "metadata": metadata,
        }

    metadata["hermes_status"] = "assessed"
    return {
        "pass": meets_score,
        "score": result.aggregate / result.max_possible,
        "reason": f"Hermes aggregate {result.aggregate:g}/{result.max_possible:g}. "
        f"Suite minimum {minimum:g}/{result.max_possible:g}.",
        "metadata": metadata,
    }


def _failure_kind(error):
    """Expose stable failure categories without raw provider messages."""
    cause = error.__cause__
    provider_error = getattr(cause, "__cause__", None) or cause
    status = getattr(provider_error, "status_code", getattr(provider_error, "code", None))
    if status in (401, 403) or isinstance(provider_error, PermissionError):
        return "authorization"
    if status == 429:
        return "rate_limit"
    if status in (408, 504) or isinstance(provider_error, TimeoutError):
        return "timeout"
    if isinstance(provider_error, ConnectionError):
        return "connection"
    if isinstance(provider_error, JSONDecodeError):
        return "invalid_response"
    return "assessment_failed"
