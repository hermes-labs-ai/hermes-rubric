"""Exercise exporter behavior using native synthetic receipt files."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"


class ExportTests(unittest.TestCase):
    def setUp(self):
        scratch = os.environ.get("HERMES_JUNIT_SCRATCH")
        if scratch is None:
            self.fail("Set HERMES_JUNIT_SCRATCH to the assigned T9 scratch directory")
        directory = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.xml = self.folder / "junit.xml"

    def run_export(self, *cases, threshold="8", output=None):
        return subprocess.run(
            [sys.executable, str(ROOT / "export_junit.py"), "--minimum-score", threshold,
             "--output", str(output or self.xml), *cases],
            capture_output=True, text=True, check=False, timeout=6,
        )

    def test_accept_threshold_boundary_and_preserve_source(self):
        source = FIXTURES / 'complete.json'
        before = source.read_bytes()
        self.assertEqual(self.run_export(f"complete={source}", threshold="9").returncode, 0)
        self.assertEqual(source.read_bytes(), before)
        digest = hashlib.sha256(before).hexdigest()
        case = ET.parse(self.xml).find("./testsuite/testcase")
        self.assertIsNotNone(case)
        self.assertEqual(case.findtext("system-out"), f"assessment_sha256={digest}")
        self.assertEqual([child.tag for child in case], ["system-out"])
        self.assertNotIn("Pickup confirmation", self.xml.read_text())

    def test_fail_below_threshold(self):
        self.assertEqual(self.run_export(f"below={FIXTURES / 'below.json'}").returncode, 1)
        self.assertIsNotNone(ET.parse(self.xml).find(".//failure"))

    def test_skip_partial_high_score_and_citation_gap_then_hold_job(self):
        self.assertEqual(self.run_export(
            f"partial={FIXTURES / 'partial.json'}", f"gap={FIXTURES / 'citation-gap.json'}",
        ).returncode, 1)
        root = ET.parse(self.xml)
        self.assertEqual(root.getroot().attrib["skipped"], "2")
        self.assertIn("source coverage", root.findtext(".//testcase[@name='partial']/skipped"))
        self.assertIn("lacked citations", root.findtext(".//testcase[@name='gap']/skipped"))

    def test_mixed_report_and_error_precedence(self):
        broken = self.folder / "broken.json"
        broken.write_text('{"schema_version":"1.0","schema_version":"1.0"}')
        self.assertEqual(self.run_export(
            f"pass={FIXTURES / 'complete.json'}", f"below={FIXTURES / 'below.json'}",
            f"partial={FIXTURES / 'partial.json'}", f"broken={broken}",
            f"missing={self.folder / 'missing.json'}",
        ).returncode, 2)
        counts = ET.parse(self.xml).getroot().attrib
        self.assertEqual(counts, {"tests": "5", "failures": "1", "errors": "2", "skipped": "1"})

    def test_reject_inconsistent_coverage_rubric_and_nonfinite_aggregate(self):
        for field in ("coverage", "rubric", "aggregate"):
            result = json.loads((FIXTURES / "complete.json").read_bytes())
            if field == "coverage":
                result[field]["status"] = "partial"
            elif field == "rubric":
                result[field]["rubric_intent"] = "Undeclared change"
            else:
                result[field] = float("nan")
            source = self.folder / f"{field}.json"
            source.write_text(json.dumps(result))
            with self.subTest(field=field):
                self.assertEqual(self.run_export(f"invalid={source}").returncode, 2)
                self.assertIsNotNone(ET.parse(self.xml).find(".//error"))

    def test_reject_complete_with_contradictory_counters_in_both_copies(self):
        for field, altered in (
            ("visible_bytes", 1), ("visible_bytes", None), ("visible_bytes", True),
            ("considered_sources", 0), ("considered_sources", False), ("total_sources", None),
        ):
            result = json.loads((FIXTURES / "complete.json").read_bytes())
            result["coverage"][field] = altered
            result["receipt"]["pipeline"]["coverage"][field] = altered
            source = self.folder / "contradictory.json"
            source.write_text(json.dumps(result))
            with self.subTest(field=field, altered=altered):
                self.assertEqual(self.run_export(f"invalid={source}").returncode, 2)
                self.assertIsNotNone(ET.parse(self.xml).find(".//error"))

    def test_reject_inflated_aggregate_in_otherwise_valid_transport(self):
        result = json.loads((FIXTURES / "below.json").read_bytes())
        result["aggregate"] = 9
        source = self.folder / "inflated.json"
        source.write_text(json.dumps(result))
        self.assertEqual(self.run_export(f"inflated={source}").returncode, 2)
        self.assertIsNotNone(ET.parse(self.xml).find(".//error"))

    def test_accept_native_unequal_and_default_weights_with_rounding(self):
        source = FIXTURES / "weighted.json"
        result = json.loads(source.read_bytes())
        self.assertNotIn("weight", result["rubric"]["dimensions"][0])
        self.assertEqual(result["aggregate"], 8.3)
        self.assertEqual(self.run_export(f"weighted={source}", threshold="8.3").returncode, 0)
        self.assertEqual(self.run_export(f"weighted={source}", threshold="8.4").returncode, 1)

    def test_reject_malformed_citation_entries_in_complete_high_scores(self):
        invalid_sources = [{
            "quote": "Pickup confirmation recorded.", "evidence_id": "S1:E1",
            "location": "S1:E1 — Whole document", "source_class": "not-a-native-source-class",
        }]
        for entries in ([None], [{}], [{"quote": " ", "evidence_id": "S1:E1"}], invalid_sources):
            result = json.loads((FIXTURES / "complete.json").read_bytes())
            result["evidence_citations"][0]["citations"] = entries
            source = self.folder / "invalid-citation.json"
            source.write_text(json.dumps(result))
            with self.subTest(entries=entries):
                self.assertEqual(self.run_export(f"invalid={source}").returncode, 2)
                self.assertIsNotNone(ET.parse(self.xml).find(".//error"))

    def test_complete_unknown_directory_bytes_are_accepted(self):
        source = FIXTURES / "unknown-bytes.json"
        coverage = json.loads(source.read_bytes())["coverage"]
        self.assertIsNone(coverage["visible_bytes"])
        self.assertIsNone(coverage["total_bytes"])
        self.assertEqual(coverage["considered_sources"], coverage["total_sources"])
        self.assertEqual(self.run_export(f"unknown={source}").returncode, 0)

    def test_unavailable_and_malformed_inputs_keep_private_text_out_of_xml(self):
        missing = self.folder / "private-source-unavailable.json"
        malformed = self.folder / "invalid.json"
        secret_marker = "private fixture text never included in the report"
        malformed.write_text(f'{{"content":"{secret_marker}"')
        result = self.run_export(f"unavailable={missing}", f"malformed={malformed}")
        self.assertEqual(result.returncode, 2)
        xml = self.xml.read_text()
        self.assertNotIn(str(self.folder), xml)
        self.assertNotIn(missing.name, xml)
        self.assertNotIn(secret_marker, xml)
        errors = ET.parse(self.xml).findall(".//error")
        self.assertEqual(len(errors), 2)

    def test_reject_unsafe_cli_and_output_alias(self):
        source = self.folder / "receipt.json"
        source.write_bytes((FIXTURES / "complete.json").read_bytes())
        alias = self.folder / "alias.xml"
        os.link(source, alias)
        spec = f"complete={source}"
        for options in ({"threshold": "nan"}, {"output": alias}):
            self.assertEqual(self.run_export(spec, **options).returncode, 2)
        self.assertEqual(self.run_export(spec, spec).returncode, 2)
        self.assertEqual(source.read_bytes(), (FIXTURES / "complete.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
