"""Verify the synthetic contract in a native Promptfoo JSON export."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def require(condition: bool, explanation: str) -> None:
    if not condition:
        raise ValueError(explanation)


def main(path: Path) -> None:
    export = json.loads(path.read_text(encoding="utf-8"))["results"]
    cases = {case["testCase"]["description"]: case for case in export["results"]}
    expected = {
        "Accepted handoff": (True, 0.9, "assessed", "complete"),
        "Handoff missing owner and next step": (False, 0.5, "assessed", "complete"),
        "Handoff outside the evidence window": (False, 0, "partial_coverage", "partial"),
        "High score outside the approved fixture": (False, 0, "admission_blocked", "complete"),
        "Evidence claim without a citation": (False, 0, "unsupported_evidence", "complete"),
        "Assessor unavailable": (False, 0, "assessment_error", None),
    }
    require(
        len(export["results"]) == len(expected) and cases.keys() == expected.keys(),
        "Unexpected replay cases",
    )
    stats = export["stats"]
    require((stats["successes"], stats["failures"], stats["errors"]) == (1, 5, 0), "Unexpected totals")
    require(stats["tokenUsage"]["total"] == 0, "Replay used model tokens")

    for name, (passed, score, status, coverage) in expected.items():
        case = cases[name]
        require(case["success"] == passed and case["score"] == score, f"{name}: score or result")
        (grade,) = case["gradingResult"]["componentResults"]
        metadata = grade["metadata"]
        require(metadata["hermes_status"] == status, f"{name}: status")
        if coverage is None:
            require(metadata["hermes_stage"] == "evidence", f"{name}: failure stage")
            require(metadata["hermes_failure_kind"] == "timeout", f"{name}: failure kind")
            require("hermes_rubric" not in metadata, f"{name}: assessment unexpectedly present")
            continue

        assessment = metadata["hermes_rubric"]
        receipt = assessment["receipt"]
        require(assessment["schema_version"] == "1.0", f"{name}: schema")
        require(
            receipt["pipeline"]["result_schema_version"] == assessment["schema_version"],
            f"{name}: receipt schema",
        )
        require(assessment["coverage"]["status"] == coverage, f"{name}: coverage")
        require(receipt["pipeline"]["coverage"] == assessment["coverage"], f"{name}: receipt coverage")
        require(receipt["backend"] == "promptfoo-handoff-replay", f"{name}: backend")
        output = case["testCase"]["vars"]["handoff"]
        digest = hashlib.sha256(output.encode("utf-8")).hexdigest()[:16]
        require(receipt["inputs"]["target_hash_sha256"] == digest, f"{name}: target digest")
        if status == "admission_blocked":
            config = case["testCase"]["assert"][0]["config"]
            require(assessment["aggregate"] >= config["minimum_score"], f"{name}: score not high")
            require(output != config["approved_output"], f"{name}: fixture unexpectedly approved")
        if status == "unsupported_evidence":
            require(assessment["aggregate"] >= 7, f"{name}: fixture did not reach the suite minimum")
            require(
                any(item["evidence_found"] and not item["citations"] for item in assessment["evidence_citations"]),
                f"{name}: the Rubric result did not contain an unsupported evidence claim",
            )

    grade = cases["Accepted handoff"]["gradingResult"]["componentResults"][0]
    accepted = grade["metadata"]["hermes_rubric"]
    quoted = [item["citations"][0]["quote"] for item in accepted["evidence_citations"]]
    require(
        quoted == ["Ticket DEMO-41", "Owner: Support", "Next: confirm the replacement address"],
        "Accepted handoff quotes do not match the fixture",
    )
    print("Promptfoo replay verified six cases, including Rubric coverage and receipt.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
