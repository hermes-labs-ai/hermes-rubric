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
            "id": f"check_{index}",
            "name": f"Check {index}",
            "description": "Presence and clarity of the synthetic dispatch evidence.",
            "evidence_instructions": "Find the pickup confirmation in the note.",
            "weight": 1,
        }
        for index in range(1, 4)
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
    if __version__ != "1.2.3":
        parser.error("Install hermes-rubric==1.2.3 to generate the fixtures")
    args.directory.mkdir(parents=True, exist_ok=True)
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
        (args.directory / f"{name}.json").write_text(result.to_json() + "\n", encoding="utf-8")

    # Deliberately use the native default, a fraction and a non-unit weight.
    weighted_rubric = deepcopy(RUBRIC)
    del weighted_rubric["dimensions"][0]["weight"]
    weighted_rubric["dimensions"][1]["weight"] = 2.5
    weighted_rubric["dimensions"][2]["weight"] = 3
    with patch("hermes_rubric.backends.call", side_effect=scripted_transport((7, 8, 9))):
        weighted = assess(TARGET, target_name="synthetic-dispatch.txt", rubric=weighted_rubric,
                          backend="synthetic-junit-control")
    (args.directory / "weighted.json").write_text(weighted.to_json() + "\n", encoding="utf-8")

    # Directory file sizes can be unavailable even when all files are read.
    directory = LoadedInput(TARGET, "synthetic-dir", None, 1, 1, directory=True)
    with (
        patch("hermes_rubric.assessment.load_target_path", return_value=directory),
        patch("hermes_rubric.backends.call", side_effect=scripted_transport(9)),
    ):
        result = assess_path("synthetic-dir", rubric=RUBRIC, backend="synthetic-junit-control")
    (args.directory / "unknown-bytes.json").write_text(result.to_json() + "\n", encoding="utf-8")

    # A producer failure leaves no assessment artifact. Use a new directory so
    # an earlier successful assessment cannot satisfy the unavailable case.
    unavailable = args.directory / "unavailable.json"
    if unavailable.exists():
        parser.error("Use a fresh output directory for the unavailable control")
    with patch("hermes_rubric.backends.call", side_effect=TimeoutError("synthetic timeout")):
        try:
            assess(TARGET, rubric=RUBRIC, backend="synthetic-junit-control")
        except AssessmentError as exc:
            if exc.stage != "evidence":
                raise
        else:
            raise AssertionError("Expected an unavailable evidence-stage assessment")
    print("Unavailable control: evidence stage raised AssessmentError without an assessment file.")


if __name__ == "__main__":
    main()
