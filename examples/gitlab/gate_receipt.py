"""Admit only a well-formed receipt for this commit, pipeline and approved fixture."""

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

DIMENSIONS = ("readiness", "owner", "reference")
RUBRIC_SHA256 = "fec9284ffdd7a8027b3d58395c653da38c1236c41e39e9cd68daf9f98abe8749"
CONTEXT_HASH_PREFIX = "ab9fd81a7e9d299d"
ARTIFACT_LIMIT = 65_536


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
        type(value) in (int, float) and math.isfinite(value) and 8 <= value <= 10
    )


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
        result["coverage"] == pipeline["coverage"] == expected_coverage,
        "assessment coverage is missing, inconsistent, or partial",
    )
    expected_count = len(DIMENSIONS)
    require(
        pipeline["result_schema_version"] == result["schema_version"]
        and pipeline["stage_1_rubric_source"] == "provided"
        and pipeline["stage_1_rubric_hash_sha256"] == RUBRIC_SHA256
        and pipeline["stage_1_rubric_dimensions"] == expected_count
        and pipeline["stage_2_evidence_items"] == expected_count
        and pipeline["stage_3_scores"] == expected_count
        and pipeline["hedge_dimensions"] == [],
        "expected rubric receipt metadata is missing or different",
    )
    evidence = result["evidence_citations"]
    scores = result["per_dim_scores"]
    require(
        sorted(item["dim_id"] for item in evidence) == sorted(DIMENSIONS)
        and sorted(item["dim_id"] for item in scores) == sorted(DIMENSIONS),
        "assessment dimension missing or duplicated",
    )
    for item in evidence:
        require(
            item["evidence_found"] is True
            and item["hedge"] is False
            and any(
                citation["quote"] == expected_quotes[item["dim_id"]]
                and citation["evidence_id"]
                and citation["location"]
                for citation in item["citations"]
            ),
            "dimension lacks expected quoted evidence",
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
