"""Run the synthetic trace through Rubric with a clearly scripted backend."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from opentelemetry.context import Context
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.trace.id_generator import IdGenerator
from opentelemetry.trace import Status, StatusCode
from trace_evidence import collect_trace_evidence, render_rubric_target

from hermes_rubric import assess
from hermes_rubric.backends import register

SCENARIOS = ("complete", "missing", "failed", "duplicate")
TRACE_ID = 1
PARENT_SPAN_ID = 1
SELECTED_SPAN_ID = 2
ABSENT_SPAN_ID = 3
_SCRIPTED_WORKER = "--scripted-assessment-worker"
QUOTES = {
    "observation": "Observation type: exported span record",
    "coverage": "Trace coverage: complete",
    "outcome": "Task outcome: unverified",
}
RUBRIC = {
    "rubric_intent": "Describe what the selected telemetry records can support.",
    "dimensions": [
        {
            "id": "observation",
            "name": "Observation type",
            "description": "Distinguish the exported record from a broader claim.",
            "evidence_instructions": "Quote the line that identifies the observation type.",
            "failure_mode": "../../calibration/failure-mode-taxonomy.md#fm-22-evidence-scope-creep",
            "weight": 1,
        },
        {
            "id": "coverage",
            "name": "Trace coverage",
            "description": "Disclose the coverage of the requested trace observations.",
            "evidence_instructions": "Quote the line reporting trace coverage.",
            "failure_mode": "../../calibration/failure-mode-taxonomy.md#fm-15-silent-confidence-on-thin-evidence",
            "weight": 1,
        },
        {
            "id": "outcome",
            "name": "Task outcome",
            "description": "Leave the task outcome unverified in the absence of post-condition evidence.",
            "evidence_instructions": "Quote the line that qualifies the task outcome.",
            "failure_mode": "../../calibration/failure-mode-taxonomy.md#fm-17-missing-post-conditions",
            "weight": 1,
        },
    ],
}


class FixtureIds(IdGenerator):
    """Stable identifiers for this synthetic trace only."""

    def __init__(self):
        self._spans = iter((PARENT_SPAN_ID, SELECTED_SPAN_ID))

    def generate_span_id(self) -> int:
        return next(self._spans)

    def generate_trace_id(self) -> int:
        return TRACE_ID

    def is_trace_id_random(self) -> bool:
        return False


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
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {scenario!r}")
    exporter = InMemorySpanExporter()
    provider = TracerProvider(id_generator=FixtureIds())
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("synthetic-trace-evidence")
    try:
        with tracer.start_as_current_span("unselected-parent", context=Context()):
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
            requests.append(ABSENT_SPAN_ID)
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

    # Rubric 1.2.3 uses a process-wide backend registry. Only the short-lived
    # worker registers the fixture, so callers keep their own backend names.
    worker = subprocess.run(
        [sys.executable, "-B", str(Path(__file__).resolve()), _SCRIPTED_WORKER],
        input=render_rubric_target(evidence),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
        timeout=20,
    )
    return {
        "evidence": evidence,
        "assessment": json.loads(worker.stdout),
        "state": "scripted_assessment",
    }


def _scripted_assessment(target: str) -> dict:
    register(ScriptedTraceBackend())
    result = assess(
        target,
        target_name="synthetic:otel-trace",
        target_type="telemetry-record",
        rubric=RUBRIC,
        backend=ScriptedTraceBackend.name,
    )
    return result.to_dict()


if __name__ == "__main__":
    if sys.argv[1:] == [_SCRIPTED_WORKER]:
        print(json.dumps(_scripted_assessment(sys.stdin.read())))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("scenario", choices=SCENARIOS)
        print(json.dumps(replay(parser.parse_args().scenario), indent=2))
