#!/usr/bin/env python3
"""Translate supported Hermes Rubric assessment JSON to a JUnit policy report."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import stat
import sys
import tempfile
from collections import Counter
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

CASE_ID = re.compile(r"[A-Za-z0-9_.-]{1,80}")
ARTIFACT_LIMIT = 4 * 1024 * 1024
SUPPORTED_TOOL_VERSIONS = (
    "hermes-rubric 1.2.3",
    "hermes-rubric 1.3.0",
    "hermes-rubric 1.3.1",
    "hermes-rubric 1.3.2",
    "hermes-rubric 1.3.3",
)
SOURCE_CLASSES = ("code", "test", "config", "readme", "doc", "other")


def score_is_valid(value):
    return (
        type(value) in (int, float)
        and 0 <= value <= 10
        and math.isfinite(value)
    )


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_coverage(coverage, receipt_coverage):
    require(
        json.dumps(coverage, sort_keys=True) == json.dumps(receipt_coverage, sort_keys=True),
        "Coverage disagrees with receipt",
    )
    status = coverage["status"]
    require(status in {"complete", "partial"}, "Unknown coverage status")
    require(coverage["strategy"] == "utf8-prefix", "Unknown coverage strategy")
    limitations = coverage["limitations"]
    require(
        isinstance(limitations, list) and all(isinstance(item, str) and item for item in limitations),
        "Invalid coverage limitations",
    )
    require(bool(limitations) == (status == "partial"), "Coverage status contradicts limitations")
    considered, source_count = coverage["considered_sources"], coverage["total_sources"]
    require(
        type(considered) is int and type(source_count) is int and 0 <= considered <= source_count,
        "Invalid source coverage counters",
    )
    visible, total = coverage["visible_bytes"], coverage["total_bytes"]
    for counter in (visible, total):
        require(counter is None or (type(counter) is int and counter >= 0), "Invalid byte counter")
    require(visible is None or (total is not None and visible <= total), "Contradictory byte coverage")
    if status == "complete":
        require(considered == source_count and visible == total, "Incomplete counters for complete coverage")
    return status


def citation_is_valid(citation):
    return (
        isinstance(citation, dict)
        and citation.get("source_class") in SOURCE_CLASSES
        and all(
            isinstance(citation.get(field), str) and bool(citation[field].strip())
            for field in ("quote", "evidence_id", "location")
        )
    )


def native_aggregate(dimensions, scores, tool_version):
    score_by_id = {item["dim_id"]: item["score"] for item in scores}
    weights = [dimension.get("weight", 1) for dimension in dimensions]
    # Match compute_aggregate in src/hermes_rubric/score.py. Before 1.3.3,
    # zero weights were allowed and the producer did not rescale.
    if tool_version == "hermes-rubric 1.3.3":
        for weight in weights:
            require(type(weight) in (int, float) and 0 < weight < math.inf,
                    "Invalid dimension weight")
        maximum = max(weights)
        safe_weight = (sys.float_info.max / 2) / (10 * len(dimensions))
        if not sys.float_info.min <= maximum <= safe_weight:
            scale = Fraction(maximum)
            weights = [float(Fraction(weight) / scale) for weight in weights]
    else:
        for weight in weights:
            require(type(weight) in (int, float) and math.isfinite(weight) and weight >= 0,
                    "Invalid dimension weight")
    total_weight = 0
    weighted_sum = 0.0
    for dimension, weight in zip(dimensions, weights):
        total_weight += weight
        weighted_sum += score_by_id[dimension["id"]] * weight
    require(math.isfinite(total_weight) and math.isfinite(weighted_sum), "Invalid weighted score")
    return round(weighted_sum / total_weight, 1) if total_weight > 0 else 0.0


def validate_dimensions(rubric):
    dimensions = rubric["dimensions"]
    require(isinstance(dimensions, list) and len(dimensions) >= 3,
            "Expected at least three rubric dimensions")
    require(isinstance(rubric["rubric_intent"], str) and bool(rubric["rubric_intent"].strip()),
            "Invalid rubric intent")
    require(
        all(isinstance(dimension, dict) and all(
            isinstance(dimension.get(field), str) and bool(dimension[field].strip())
            for field in ("id", "name", "description", "evidence_instructions")
        ) for dimension in dimensions),
        "Invalid rubric dimension shape",
    )
    ids = [dimension["id"] for dimension in dimensions]
    require(len(ids) == len(set(ids)), "Duplicate rubric dimensions")
    return ids


def validate(result):
    require(result["schema_version"] == "1.0", "Unsupported assessment schema")
    require(score_is_valid(result["aggregate"]), "Invalid aggregate")
    require(result["max_possible"] == 10, "Unsupported aggregate scale")
    receipt = result["receipt"]
    require(receipt["receipt_version"] == "1.1", "Unsupported receipt schema")
    require(receipt["tool_version"] in SUPPORTED_TOOL_VERSIONS, "Unsupported tool version")
    pipeline = receipt["pipeline"]
    require(pipeline["result_schema_version"] == "1.0", "Result schema mismatch")

    rubric = result["rubric"]
    canonical_rubric = json.dumps(rubric, sort_keys=True, ensure_ascii=False).encode()
    require(
        pipeline["stage_1_rubric_hash_sha256"] == hashlib.sha256(canonical_rubric).hexdigest(),
        "Rubric hash mismatch",
    )
    dimensions = validate_dimensions(rubric)
    evidence = result["evidence_citations"]
    scores = result["per_dim_scores"]
    for stage, items in (
        ("stage_1_rubric_dimensions", dimensions),
        ("stage_2_evidence_items", evidence),
        ("stage_3_scores", scores),
    ):
        require(type(pipeline[stage]) is int and pipeline[stage] == len(items), "Stage count mismatch")
    require(
        Counter(item["dim_id"] for item in evidence) == Counter(dimensions)
        and Counter(item["dim_id"] for item in scores) == Counter(dimensions),
        "Dimension coverage mismatch",
    )
    require(all(score_is_valid(item["score"]) for item in scores), "Invalid dimension score")
    if receipt["tool_version"] == "hermes-rubric 1.3.3":
        require(all(type(item["score"]) is int for item in scores), "Expected integer dimension scores")
    require(result["aggregate"] == native_aggregate(rubric["dimensions"], scores, receipt["tool_version"]),
            "Aggregate disagrees with the dimension scores and rubric weights")
    require(
        all(type(item["evidence_found"]) is bool and isinstance(item["citations"], list)
            for item in evidence),
        "Invalid evidence shape",
    )

    require(
        all(citation_is_valid(citation) for item in evidence for citation in item["citations"]),
        "Invalid citation shape",
    )

    coverage_status = validate_coverage(result["coverage"], pipeline["coverage"])
    return coverage_status, any(
        not item["evidence_found"] or not item["citations"] for item in evidence
    )


def classify(result, minimum_score):
    coverage, evidence_gap = validate(result)
    if coverage == "partial":
        return "skipped", "Assessment held because source coverage was partial."
    if evidence_gap:
        return "skipped", "Assessment held because one or more dimensions lacked citations."
    score = result["aggregate"]
    if score < minimum_score:
        return "failure", f"Aggregate {score:g} fell below the caller's minimum {minimum_score:g}."
    return "pass", f"Aggregate {score:g} met the caller's minimum {minimum_score:g}."


def read_assessment(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise OSError("Assessment path is not a regular file")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise OSError("Assessment descriptor is not a regular file")
        return source.read(ARTIFACT_LIMIT + 1)


def evaluate_case(path, minimum_score):
    digest = None
    try:
        raw = read_assessment(path)
        require(len(raw) <= ARTIFACT_LIMIT, "Assessment exceeds the input size limit")
        digest = hashlib.sha256(raw).hexdigest()
        result = json.loads(raw, object_pairs_hook=unique_object)
        kind, message = classify(result, minimum_score)
    except OSError:
        kind, message = "error", "Assessment JSON could not be read."
    except (KeyError, TypeError, UnicodeError, ValueError, RecursionError, OverflowError):
        kind, message = "error", "Assessment JSON failed the pinned transport contract."
    return kind, message, digest


def write_xml_atomically(tree, output):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=output.parent, prefix=".junit-",
                                         suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            tree.write(stream, encoding="utf-8", xml_declaration=True)
        os.replace(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_report(cases, minimum_score, output):
    suites = ET.Element("testsuites")
    suite = ET.SubElement(suites, "testsuite", name="Hermes Rubric policy")
    counts = Counter()
    for case_id, path in cases:
        kind, message, digest = evaluate_case(path, minimum_score)
        counts[kind] += 1
        case = ET.SubElement(suite, "testcase", classname="Hermes Rubric policy", name=case_id)
        if kind != "pass":
            ET.SubElement(case, kind, message=message).text = message
        if digest is not None:
            ET.SubElement(case, "system-out").text = f"assessment_sha256={digest}"
    attrs = {"tests": str(len(cases)), "failures": str(counts["failure"]),
             "errors": str(counts["error"]), "skipped": str(counts["skipped"])}
    for parent in (suite, suites):
        parent.attrib.update(attrs)
    ET.indent(suites)
    write_xml_atomically(ET.ElementTree(suites), output)
    if counts["error"]:
        return 2
    return int(bool(counts["failure"] or counts["skipped"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimum-score", type=float, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("case", nargs="+", help="Stable case ID and assessment JSON path: case-id=path")
    args = parser.parse_args()
    if not score_is_valid(args.minimum_score):
        parser.error("--minimum-score must be a finite number between 0 and 10")
    try:
        output_stat = args.output.lstat()
    except FileNotFoundError:
        output_stat = None
    except OSError:
        parser.exit(2, "Could not inspect the JUnit output path.\n")
    if output_stat is not None and not stat.S_ISREG(output_stat.st_mode):
        parser.error("the report output must be a regular file or a new path")

    cases = []
    names = set()
    for spec in args.case:
        name, sep, path = spec.partition("=")
        if not sep or not path or not CASE_ID.fullmatch(name) or name in names:
            parser.error("case inputs must be unique safe IDs followed by =path")
        case_path = Path(path)
        try:
            source_stat = case_path.lstat()
        except OSError:
            source_stat = None  # Per-case input errors belong in the report.
        if os.path.abspath(case_path) == os.path.abspath(args.output) or (
            output_stat is not None and source_stat is not None
            and os.path.samestat(output_stat, source_stat)
        ):
            parser.error("the report output must be separate from every assessment input")
        names.add(name)
        cases.append((name, case_path))
    try:
        return write_report(cases, args.minimum_score, args.output)
    except OSError:
        parser.exit(2, "Could not write the JUnit report.\n")


if __name__ == "__main__":
    raise SystemExit(main())
