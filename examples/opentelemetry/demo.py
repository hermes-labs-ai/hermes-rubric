"""Run the synthetic trace through Rubric with a clearly scripted backend."""

from __future__ import annotations

import argparse
import json
import re

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Status, StatusCode
from trace_evidence import collect_trace_evidence, render_rubric_target

from hermes_rubric import assess
from hermes_rubric.backends import register

# FM-22 (observation and scope) and FM-15 (weak evidence) in
# ../../calibration/failure-mode-taxonomy.md. The rubric grades disclosure.
QUOTES = {
    "observation": "Observation type: exported span record",
    "coverage": "Trace coverage: complete",
    "outcome": "Task outcome: unverified",
}
RUBRIC = {
    "rubric_intent": "Describe what the selected telemetry records can support.",
    "dimensions": [
        {
            "id": key,
            "name": key.capitalize(),
            "description": f"State the scope of {key} evidence explicitly.",
            "evidence_instructions": f"Quote the line that reports {key}.",
            "weight": 1,
        }
        for key in QUOTES
    ],
}


class ScriptedTraceBackend:
    name = "synthetic-opentelemetry-replay"

    def model_id(self):
        return self.name

    def availability(self):
        return True

    def call(self, prompt, max_tokens=2048):
        if prompt.startswith("You are an evidence collector."):
            dim_id = re.search(r'"dim_id": "([^"]+)"', prompt)[1]
            quote = QUOTES[dim_id]
            sections = re.findall(r'<SECTION id="([^"]+)"[^>]*>\n(.*?)</SECTION>', prompt, re.S)
            citation = next((section for section, body in sections if quote in body), None)
            return json.dumps({
                "dim_id": dim_id,
                "evidence_found": citation is not None,
                "confidence": "high" if citation else "low",
                "hedge": citation is None,
                "citations": [
                    {"quote": quote, "evidence_id": citation, "source_class": "other"}
                ] if citation else [],
                "evidence_summary": "Scripted replay of the visible disclosure.",
            })
        if prompt.startswith("You are a structured scorer."):
            return json.dumps({"score": 8, "score_rationale": "Scripted fixture score."})
        raise RuntimeError("The fixture backend received an unexpected prompt")


def capture_demo(scenario: str = "complete") -> dict:
    """Use the native SDK and an in-memory exporter with no global provider."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("synthetic-trace-evidence")
    try:
        with tracer.start_as_current_span("unselected-parent") as parent:
            with tracer.start_as_current_span("unexported-span-name") as selected:
                selected.set_attribute("example.operation", "lookup")
                selected.set_attribute("example.component", "catalog")
                selected.set_attribute("example.private_body", "fictional unapproved body")
                if scenario == "failed":
                    selected.set_status(Status(StatusCode.ERROR, "fictional unapproved reason"))
                context = selected.get_span_context()
        spans = exporter.get_finished_spans()
        requests = [context.span_id]
        if scenario == "missing":
            used = {parent.get_span_context().span_id, context.span_id}
            requests.append(next(span_id for span_id in (1, 2, 3) if span_id not in used))
        if scenario == "duplicate":
            spans = (*spans, spans[0])
        return collect_trace_evidence(spans, trace_id=context.trace_id, span_ids=requests)
    finally:
        provider.shutdown()


def replay(scenario: str) -> dict:
    evidence = capture_demo(scenario)
    if evidence["trace_coverage"] != "complete":
        return {"evidence": evidence, "assessment": None, "state": "held_incomplete_trace"}
    if any(row["status_code"] == "ERROR" for row in evidence["observations"]):
        return {"evidence": evidence, "assessment": None, "state": "held_recorded_error"}

    register(ScriptedTraceBackend(), replace=True)
    result = assess(
        render_rubric_target(evidence),
        target_name="synthetic:otel-trace",
        target_type="telemetry-record",
        rubric=RUBRIC,
        backend=ScriptedTraceBackend.name,
    )
    return {"evidence": evidence, "assessment": result.to_dict(), "state": "scripted_assessment"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=("complete", "missing", "failed", "duplicate"))
    print(json.dumps(replay(parser.parse_args().scenario), indent=2))
