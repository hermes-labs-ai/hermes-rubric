"""Build a narrow Rubric evidence input from selected in-memory OTel spans."""

from __future__ import annotations

import json
from collections.abc import Iterable

from opentelemetry.sdk.trace import ReadableSpan

# A fixed, low-cardinality vocabulary for the example. Names and allowed
# values both matter: an approved key can still receive arbitrary text.
ATTRIBUTE_VALUES = {
    "example.operation": ("lookup", "format"),
    "example.component": ("catalog", "renderer"),
}


def _check_id(value: int, bits: int) -> None:
    if type(value) is not int or not 0 < value < 1 << bits:
        raise ValueError(f"Expected a nonzero {bits}-bit OpenTelemetry identifier")


def collect_trace_evidence(
    spans: Iterable[ReadableSpan], *, trace_id: int, span_ids: Iterable[int]
) -> dict:
    """Render only caller-selected observations from one trace.

    An ambiguous identity is withheld even if its copies look identical.
    Missing or unfinished observations make trace coverage partial. An
    exported ERROR is a present record and is counted independently.
    """
    _check_id(trace_id, 128)
    requested = tuple(span_ids)
    for span_id in requested:
        _check_id(span_id, 64)
    if not requested or len(set(requested)) != len(requested):
        raise ValueError("Select at least one span ID and select each ID once")

    matches: dict[int, list[ReadableSpan]] = {span_id: [] for span_id in requested}
    for span in spans:
        context = span.get_span_context()
        if context is not None and context.trace_id == trace_id and context.span_id in matches:
            matches[context.span_id].append(span)

    observations = []
    for span_id, records in matches.items():
        observation = {"span_id": f"{span_id:016x}"}
        if not records:
            observation["state"] = "missing"
        elif len(records) > 1:
            observation["state"] = "ambiguous"
        elif records[0].end_time is None:
            observation["state"] = "unfinished"
        else:
            span = records[0]
            attributes = span.attributes or {}
            observation.update(
                state="recorded",
                status_code=span.status.status_code.name,
                attributes={
                    key: attributes[key]
                    for key, values in ATTRIBUTE_VALUES.items()
                    if attributes.get(key) in values
                },
            )
        observations.append(observation)

    return {
        "trace_id": f"{trace_id:032x}",
        "trace_coverage": (
            "complete" if all(row["state"] == "recorded" for row in observations) else "partial"
        ),
        "observations": observations,
    }


def render_rubric_target(report: dict) -> str:
    """Render the selected observations as literal text for Rubric's public API."""
    return (
        "# Selected OpenTelemetry observations\n"
        "Observation type: exported span record\n"
        f"Trace coverage: {report['trace_coverage']}\n"
        "Task outcome: unverified\n\n"
        + json.dumps(report, indent=2, sort_keys=True)
        + "\n"
    )
