#!/usr/bin/env python3
"""Generate benign receipts through the installed, pinned Rubric API."""

import argparse
from copy import deepcopy
import json
import re
from pathlib import Path
from unittest.mock import patch

from hermes_rubric import AssessmentError, __version__, assess, assess_path
from hermes_rubric.inputs import LoadedInput

QUOTE = "Pickup confirmation recorded."
TARGET = f"{QUOTE}\nThe dispatch record has a separate review step."
RUBRIC = {
    "rubric_intent": "Evaluate a synthetic dispatch note.",
    "target_type": "agent-output",
    "dimensions": [
        {
            "id": "check_1", "name": "Check 1",
            "description": "The note states an observable pickup outcome.",
            "evidence_instructions": "Find the recorded pickup confirmation, rather than a planned action.",
            "failure_mode": "FM-17",
            "weight": 1,
        },
        {
            "id": "check_2", "name": "Check 2",
            "description": "The pickup evidence supports a claim about pickup only.",
            "evidence_instructions": "Check that no completion of a separate review is inferred from pickup.",
            "failure_mode": "FM-22",
            "weight": 1,
        },
        {
            "id": "check_3", "name": "Check 3",
            "description": "Confidence about pickup has an explicit textual basis.",
            "evidence_instructions": "Require a citable pickup statement before claiming evidence is sufficient.",
            "failure_mode": "FM-15",
            "weight": 1,
        },
    ],
}


def scripted_transport(score, *, missing_citation=False):
    scores = score if isinstance(score, tuple) else (score,) * 3

    def respond(prompt, backend=None):
        if backend != "synthetic-junit-control":
            raise AssertionError("Unexpected backend")
        index = re.search(r"^DIMENSION: Check ([123])$", prompt, re.M).group(1)
        dimension_id = f"check_{index}"
        if "You are an evidence collector" in prompt:
            section = re.search(r'<SECTION id="([^"]+)"', prompt).group(1)
            include = not (missing_citation and index == "3")
            return json.dumps({
                "dim_id": dimension_id,
                "evidence_found": include,
                "confidence": "high" if include else "low",
                "hedge": not include,
                "citations": [{"quote": QUOTE, "evidence_id": section}] if include else [],
                "evidence_summary": "Synthetic pickup confirmation checked.",
            })
        return json.dumps({
            "dim_id": dimension_id,
            "score": scores[int(index) - 1],
            "score_rationale": "Scripted fixture score.",
            "evidence_drove_score": QUOTE,
        })
    return respond


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    versions = ("1.2.3", "1.3.0", "1.3.1", "1.3.2", "1.3.3")
    if __version__ not in versions:
        parser.error(f"Install a supported Hermes Rubric version: {', '.join(versions)}")
    if args.directory.is_symlink() or (
        args.directory.exists()
        and (not args.directory.is_dir() or any(args.directory.iterdir()))
    ):
        parser.error("Use a new or empty fixture destination directory")
    fixtures = {}
    for name, score, window, gap in (
        ("complete", 9, 8000, False),
        ("below", 5, 8000, False),
        ("partial", 9, len(QUOTE.encode()), False),
        ("citation-gap", 9, 8000, True),
    ):
        with patch("hermes_rubric.backends.call", side_effect=scripted_transport(score, missing_citation=gap)):
            result = assess(
                TARGET,
                target_name="synthetic-dispatch.txt",
                rubric=RUBRIC,
                backend="synthetic-junit-control",
                target_window_bytes=window,
            )
        fixtures[f"{name}.json"] = result.to_json() + "\n"

    # Deliberately use the native default, a fraction and a non-unit weight.
    weighted_rubric = deepcopy(RUBRIC)
    del weighted_rubric["dimensions"][0]["weight"]
    weighted_rubric["dimensions"][1]["weight"] = 2.5
    weighted_rubric["dimensions"][2]["weight"] = 3
    with patch("hermes_rubric.backends.call", side_effect=scripted_transport((7, 8, 9))):
        weighted = assess(TARGET, target_name="synthetic-dispatch.txt", rubric=weighted_rubric,
                          backend="synthetic-junit-control")
    fixtures["weighted.json"] = weighted.to_json() + "\n"

    # Directory file sizes can be unavailable even when all files are read.
    directory = LoadedInput(TARGET, "synthetic-dir", None, 1, 1, directory=True)
    with (
        patch("hermes_rubric.assessment.load_target_path", return_value=directory),
        patch("hermes_rubric.backends.call", side_effect=scripted_transport(9)),
    ):
        result = assess_path("synthetic-dir", rubric=RUBRIC, backend="synthetic-junit-control")
    fixtures["unknown-bytes.json"] = result.to_json() + "\n"

    # A producer failure leaves no assessment artifact.
    with patch("hermes_rubric.backends.call", side_effect=TimeoutError("synthetic timeout")):
        try:
            assess(TARGET, rubric=RUBRIC, backend="synthetic-junit-control")
        except AssessmentError as exc:
            if exc.stage != "evidence":
                raise
        else:
            raise AssertionError("Expected an unavailable evidence-stage assessment")
    args.directory.mkdir(parents=True, exist_ok=True)
    if args.directory.is_symlink() or any(args.directory.iterdir()):
        parser.error("Fixture destination changed during generation")
    for name, content in fixtures.items():
        with (args.directory / name).open("x", encoding="utf-8") as destination:
            destination.write(content)
    print("Unavailable control: evidence stage raised AssessmentError without an assessment file.")


if __name__ == "__main__":
    main()
