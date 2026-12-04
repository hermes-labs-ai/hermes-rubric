"""Admit only a well-formed receipt for this commit, pipeline and approved fixture."""

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

DIMENSIONS = ("readiness", "owner", "reference")
RUBRIC_SHA256 = "59a2a86a191a2c6d53c22f804a177bad6c3c4c14d786fd776f3b18f471534a54"
CONTEXT_HASH_PREFIX = "ab9fd81a7e9d299d"
ARTIFACT_LIMIT = 65_536
# The minimum is the fixture's caller policy. The maximum follows the Rubric scale.
MINIMUM_SCORE = 8
MAXIMUM_SCORE = 10
SECTION_ID = "S1:E1"
SECTION_LOCATION = f"{SECTION_ID} — Whole document"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique_keys(entries):
    result = {}
    for key, value in entries:
        require(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError(f"invalid JSON number: {value}")


def acceptable_score(value):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and MINIMUM_SCORE <= value <= MAXIMUM_SCORE
    )


def rubric_digest(rubric):
    # Mirror the pinned Rubric receipt encoding while keeping this job stdlib-only.
    encoded = json.dumps(rubric, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def check(artifact, expected_bytes, pipeline_id, commit_sha):
    digest = hashlib.sha256(expected_bytes).hexdigest()
    expected_text = expected_bytes.decode("utf-8")
    expected_quotes = dict(zip(DIMENSIONS, expected_text.splitlines(), strict=True))
    require(artifact["transport_schema_version"] == "1", "unknown transport schema")
    require(artifact["pipeline_id"] == pipeline_id, "different pipeline")
    require(artifact["commit_sha"] == commit_sha, "different commit")
    require(artifact["target_sha256"] == digest, "different approved target digest")
    result = artifact["assessment"]
    receipt = result["receipt"]
    require(result["schema_version"] == "1.0", "unknown assessment schema")
    require(
        receipt["receipt_version"] == "1.1"
        and receipt["tool_version"] == "hermes-rubric 1.2.3"
        and receipt["backend"] == "gitlab-receipt-fixture",
        "wrong receipt version, tool, or backend",
    )
    inputs = receipt["inputs"]
    require(
        inputs["target_hash_sha256"] == digest[:16]
        and type(inputs["target_length_chars"]) is int
        and inputs["target_length_chars"] == len(expected_text)
        and inputs["context_hash_sha256"] == CONTEXT_HASH_PREFIX,
        "receipt does not match approved fixture inputs",
    )
    pipeline = receipt["pipeline"]
    expected_coverage = {
        "status": "complete",
        "strategy": "utf8-prefix",
        "visible_bytes": len(expected_bytes),
        "total_bytes": len(expected_bytes),
        "considered_sources": 1,
        "total_sources": 1,
        "limitations": [],
    }
    require(
        all(
            actual == expected_coverage
            and all(type(actual[key]) is type(value) for key, value in expected_coverage.items())
            for actual in (result["coverage"], pipeline["coverage"])
        ),
        "assessment coverage is missing, inconsistent, or partial",
    )
    expected_count = len(DIMENSIONS)
    counts = ("stage_1_rubric_dimensions", "stage_2_evidence_items", "stage_3_scores")
    require(
        pipeline["result_schema_version"] == result["schema_version"]
        and pipeline["stage_1_rubric_source"] == "provided"
        and pipeline["hedge_dimensions"] == []
        and all(type(pipeline[key]) is int and pipeline[key] == expected_count for key in counts),
        "expected rubric receipt metadata is missing or different",
    )
    require(
        rubric_digest(result["rubric"]) == pipeline["stage_1_rubric_hash_sha256"] == RUBRIC_SHA256,
        "different frozen rubric or rubric receipt digest",
    )
    evidence = result["evidence_citations"]
    scores = result["per_dim_scores"]
    require(
        sorted(item["dim_id"] for item in evidence) == sorted(DIMENSIONS)
        and sorted(item["dim_id"] for item in scores) == sorted(DIMENSIONS),
        "assessment dimension missing or duplicated",
    )
    for item in evidence:
        expected_citation = {
            "quote": expected_quotes[item["dim_id"]],
            "evidence_id": SECTION_ID,
            "source_class": "other",
            "location": SECTION_LOCATION,
        }
        require(
            item["evidence_found"] is True
            and item["hedge"] is False
            and item["citations"] == [expected_citation],
            "dimension lacks the approved quote and canonical citation",
        )
    require(
        acceptable_score(result["aggregate"])
        and all(
            item["hedge_applied"] is False and acceptable_score(item["score"])
            for item in scores
        ),
        "score is missing, invalid, low, or hedged",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("approved_target", type=Path)
    args = parser.parse_args()
    try:
        with args.artifact.open("rb") as artifact_file:
            raw = artifact_file.read(ARTIFACT_LIMIT + 1)
        require(len(raw) <= ARTIFACT_LIMIT, "assessment artifact exceeds byte limit")
        pipeline_id = os.environ["CI_PIPELINE_ID"]
        commit_sha = os.environ["CI_COMMIT_SHA"]
        require(bool(pipeline_id and commit_sha), "pipeline or commit binding absent")
        check(
            json.loads(raw, object_pairs_hook=unique_keys, parse_constant=invalid_constant),
            args.approved_target.read_bytes(),
            pipeline_id,
            commit_sha,
        )
    except (ArithmeticError, KeyError, OSError, RecursionError, TypeError, ValueError) as exc:
        print(f"HOLD: {exc}", file=sys.stderr)
        return 1
    print("PASS: synthetic receipt matches approved inputs and complete assessment policy")
    return 0


if __name__ == "__main__":
    sys.exit(main())
