"""Verify the synthetic contract in a native Promptfoo JSON export."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def main(path: Path) -> None:
    export = json.loads(path.read_text(encoding="utf-8"))["results"]
    cases = {case["testCase"]["description"]: case for case in export["results"]}
    expected = {
        "Accepted handoff": (True, 0.9, "assessed", "complete"),
        "Handoff missing owner and next step": (False, 0.5, "assessed", "complete"),
        "Handoff outside the evidence window": (False, 0, "partial_coverage", "partial"),
        "Assessor unavailable": (False, 0, "assessment_error", None),
    }
    assert len(export["results"]) == len(expected) and cases.keys() == expected.keys()
    stats = export["stats"]
    assert (stats["successes"], stats["failures"], stats["errors"]) == (1, 3, 0)
    assert stats["tokenUsage"]["total"] == 0

    for name, (passed, score, status, coverage) in expected.items():
        case = cases[name]
        assert case["success"] == passed and case["score"] == score, name
        (grade,) = case["gradingResult"]["componentResults"]
        metadata = grade["metadata"]
        assert metadata["hermes_status"] == status, name
        if coverage is None:
            assert metadata["hermes_stage"] == "evidence", name
            assert "hermes_rubric" not in metadata, name
            continue

        assessment = metadata["hermes_rubric"]
        receipt = assessment["receipt"]
        assert assessment["schema_version"] == "1.0", name
        assert receipt["pipeline"]["result_schema_version"] == assessment["schema_version"], name
        assert assessment["coverage"]["status"] == coverage, name
        assert receipt["pipeline"]["coverage"] == assessment["coverage"], name
        assert receipt["backend"] == "promptfoo-handoff-replay", name
        output = case["testCase"]["vars"]["handoff"]
        digest = receipt["inputs"]["target_hash_sha256"]
        assert digest and hashlib.sha256(output.encode("utf-8")).hexdigest().startswith(digest), name

    grade = cases["Accepted handoff"]["gradingResult"]["componentResults"][0]
    accepted = grade["metadata"]["hermes_rubric"]
    assert [item["citations"][0]["quote"] for item in accepted["evidence_citations"]] == [
        "Ticket DEMO-41",
        "Owner: Support",
        "Next: confirm the replacement address",
    ]
    print("Promptfoo replay verified four cases, including Rubric coverage and receipt.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
