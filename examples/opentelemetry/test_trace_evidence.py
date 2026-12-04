"""Offline acceptance checks for the in-memory OpenTelemetry example."""

import json
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from demo import ABSENT_SPAN_ID, SELECTED_SPAN_ID, capture_demo, replay
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.trace import SpanContext, TraceFlags
from trace_evidence import collect_trace_evidence, render_rubric_target


class TraceEvidenceTest(unittest.TestCase):
    def test_public_rubric_preserves_checked_citations_and_native_receipt(self):
        output = json.loads(subprocess.check_output(
            [sys.executable, "-B", "demo.py", "complete"],
            cwd=Path(__file__).resolve().parent,
            timeout=20,
        ))
        self.assertEqual(output["state"], "scripted_assessment")
        selected, = output["evidence"]["observations"]
        self.assertEqual(selected["status_code"], "UNSET")
        self.assertEqual(selected["attributes"], {
            "example.operation": "lookup", "example.component": "catalog",
        })
        assessment = output["assessment"]
        self.assertEqual(assessment["schema_version"], "1.0")
        self.assertEqual(assessment["coverage"]["status"], "complete")
        receipt = assessment["receipt"]
        self.assertEqual(receipt["receipt_version"], "1.1")
        self.assertEqual(receipt["tool_version"], "hermes-rubric 1.2.3")
        self.assertEqual(receipt["backend"], "synthetic-opentelemetry-replay")
        self.assertEqual(datetime.fromisoformat(receipt["timestamp_utc"]).tzinfo, timezone.utc)
        target = render_rubric_target(output["evidence"])
        self.assertEqual(receipt["inputs"]["target_path"], "synthetic:otel-trace")
        self.assertEqual(receipt["inputs"]["target_length_chars"], len(target))
        self.assertEqual(receipt["inputs"]["target_hash_sha256"], sha256(target.encode()).hexdigest()[:16])
        pipeline = receipt["pipeline"]
        self.assertEqual(pipeline["result_schema_version"], assessment["schema_version"])
        self.assertEqual(pipeline["coverage"], assessment["coverage"])
        self.assertEqual(pipeline["stage_1_rubric_source"], "provided")
        self.assertRegex(pipeline["stage_1_rubric_hash_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(pipeline["stage_2_evidence_items"], 3)
        self.assertEqual(pipeline["stage_3_scores"], 3)
        quotes = [
            citation["quote"]
            for dimension in assessment["evidence_citations"]
            for citation in dimension["citations"]
        ]
        self.assertIn("Task outcome: unverified", quotes)
        rendered = json.dumps(output)
        for fragment in ("private_body", "fictional unapproved body", "unexported-span-name",
                         "unselected-parent"):
            self.assertNotIn(fragment, rendered)

    def test_missing_and_duplicate_spans_are_held_before_assessment(self):
        selected = f"{SELECTED_SPAN_ID:016x}"
        absent = f"{ABSENT_SPAN_ID:016x}"
        for scenario, expected in (
            ("missing", {selected: "recorded", absent: "missing"}),
            ("duplicate", {selected: "ambiguous"}),
        ):
            with self.subTest(scenario=scenario):
                output = replay(scenario)
                self.assertEqual(output["state"], "held_incomplete_trace")
                self.assertEqual(output["evidence"]["trace_coverage"], "partial")
                self.assertEqual(
                    {row["span_id"]: row["state"] for row in output["evidence"]["observations"]},
                    expected,
                )
                self.assertIsNone(output["assessment"])

    def test_unknown_python_api_scenario_is_rejected(self):
        for entrypoint in (capture_demo, replay):
            with self.subTest(entrypoint=entrypoint), self.assertRaisesRegex(ValueError, "Unknown scenario"):
                entrypoint("typo")

    def test_fixture_never_replaces_the_callers_backend(self):
        check = """
from demo import ScriptedTraceBackend, replay
from hermes_rubric.backends import get_backend, register

class HostBackend(ScriptedTraceBackend):
    def call(self, prompt, max_tokens=2048):
        raise AssertionError("the host backend must not be called")

host = HostBackend()
register(host)
packet = replay("complete")
assert packet["state"] == "ready_for_scripted_assessment"
assert packet["assessment"] is None
assert get_backend(host.name) is host
"""
        subprocess.run(
            [sys.executable, "-B", "-c", check],
            cwd=Path(__file__).resolve().parent,
            check=True,
            timeout=25,
        )

    def test_error_is_recorded_but_held_and_description_omitted(self):
        output = replay("failed")
        self.assertEqual(output["state"], "held_recorded_error")
        self.assertEqual(output["evidence"]["trace_coverage"], "complete")
        self.assertEqual(output["evidence"]["observations"][0]["status_code"], "ERROR")
        self.assertIsNone(output["assessment"])
        self.assertNotIn("fictional unapproved reason", json.dumps(output))

    def test_same_span_id_in_another_trace_is_excluded(self):
        unrelated = ReadableSpan(
            "unrelated",
            context=SpanContext(trace_id=2, span_id=1, is_remote=False, trace_flags=TraceFlags(1)),
        )
        evidence = collect_trace_evidence([unrelated], trace_id=1, span_ids=[1])
        self.assertEqual(evidence["observations"], [{"span_id": "0000000000000001", "state": "missing"}])

    def test_unfinished_record_and_duplicate_request(self):
        unfinished = ReadableSpan(
            "unfinished",
            context=SpanContext(trace_id=1, span_id=1, is_remote=False, trace_flags=TraceFlags(1)),
        )
        evidence = collect_trace_evidence([unfinished], trace_id=1, span_ids=[1])
        self.assertEqual(evidence["trace_coverage"], "partial")
        self.assertEqual(evidence["observations"][0]["state"], "unfinished")
        with self.assertRaisesRegex(ValueError, "select each ID once"):
            collect_trace_evidence([], trace_id=1, span_ids=[1, 1])

    def test_known_attribute_with_unapproved_value_is_omitted(self):
        record = ReadableSpan(
            "record",
            context=SpanContext(trace_id=1, span_id=1, is_remote=False, trace_flags=TraceFlags(1)),
            attributes={"example.operation": "arbitrary free text", "example.component": "catalog"},
            end_time=1,
        )
        evidence = collect_trace_evidence([record], trace_id=1, span_ids=[1])
        self.assertEqual(evidence["observations"][0]["attributes"], {"example.component": "catalog"})

    def test_invalid_ids_are_rejected(self):
        trace_id = int(capture_demo()["trace_id"], 16)
        for invalid in (True, 0, 1 << 64):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                collect_trace_evidence([], trace_id=trace_id, span_ids=[invalid])
