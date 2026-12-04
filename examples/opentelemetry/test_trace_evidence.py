"""Offline acceptance checks for the in-memory OpenTelemetry example."""

import json
import unittest

from demo import capture_demo, replay
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.trace import SpanContext, TraceFlags
from trace_evidence import collect_trace_evidence


class TraceEvidenceTest(unittest.TestCase):
    def test_public_rubric_preserves_checked_citations_and_native_receipt(self):
        output = replay("complete")
        self.assertEqual(output["state"], "scripted_assessment")
        selected, = output["evidence"]["observations"]
        self.assertEqual(selected["status_code"], "UNSET")
        self.assertEqual(selected["attributes"], {
            "example.operation": "lookup", "example.component": "catalog",
        })
        assessment = output["assessment"]
        self.assertEqual(assessment["schema_version"], "1.0")
        self.assertEqual(assessment["coverage"]["status"], "complete")
        self.assertTrue(assessment["receipt"])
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
        for scenario, state in (("missing", "missing"), ("duplicate", "ambiguous")):
            with self.subTest(scenario=scenario):
                output = replay(scenario)
                self.assertEqual(output["state"], "held_incomplete_trace")
                self.assertEqual(output["evidence"]["trace_coverage"], "partial")
                self.assertIn(state, [row["state"] for row in output["evidence"]["observations"]])
                self.assertIsNone(output["assessment"])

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
