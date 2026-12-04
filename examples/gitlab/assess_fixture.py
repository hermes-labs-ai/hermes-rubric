"""Produce a native Hermes Rubric result for a scripted CI transport example."""

import argparse
import hashlib
import json
import os
import re
from copy import deepcopy
from pathlib import Path

from hermes_rubric import assess

QUOTES = {
    "readiness": "Inventory manifest is ready for review.",
    "owner": "Reviewer: Warehouse Ops",
    "reference": "Reference: SAMPLE-18",
}
TAXONOMY = (
    "https://github.com/hermes-labs-ai/hermes-rubric/blob/"
    "32c4f8edbcc1f912b07ea0f30f4d2a21db01b19b/calibration/failure-mode-taxonomy.md"
)
FAILURE_MODES = {
    "readiness": "#fm-17-missing-post-conditions",
    "owner": "#fm-15-silent-confidence-on-thin-evidence",
    "reference": "#fm-23-anchor-drift",
}
CONTEXT = "Report whether a fictional inventory manifest is ready for review."
RUBRIC = {
    "rubric_intent": CONTEXT,
    "target_type": "agent-output",
    "dimensions": [{
        "id": dimension,
        "name": dimension.capitalize(),
        "description": f"The fixture records {dimension}.",
        "evidence_instructions": f"Look for the exact {dimension} text in the target.",
        "failure_mode": TAXONOMY + FAILURE_MODES[dimension],
        "weight": 1,
        "hedge": False,
    } for dimension in QUOTES],
}


class FixtureBackend:
    name = "gitlab-receipt-fixture"

    def model_id(self):
        return "scripted-inventory-fixture"

    def availability(self):
        return True

    def call(self, prompt, max_tokens=2048):
        if prompt.startswith("You are an evidence collector."):
            section = re.search(r'<SECTION id="([^"]+)"[^>]*>\n(.*?)</SECTION>', prompt, re.DOTALL)
            dimension = re.search(r'"dim_id": "([^"]+)"', prompt)[1]
            quote = QUOTES[dimension]
            found = bool(section and quote in section[2])
            return json.dumps({
                "dim_id": dimension,
                "evidence_found": found,
                "confidence": "high" if found else "low",
                "hedge": not found,
                "citations": [
                    {"quote": quote, "evidence_id": section[1], "source_class": "other"}
                ] if found else [],
                "evidence_summary": "Checked the scripted sentence in the visible input.",
            })
        if prompt.startswith("You are a structured scorer."):
            return json.dumps({"score": 9, "score_rationale": "Scripted fixture score."})
        raise RuntimeError("Unexpected fixture prompt")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--target-window-bytes", type=int, default=8000)
    args = parser.parse_args()
    target = args.target.read_bytes()
    result = assess(
        target.decode("utf-8"),
        context=CONTEXT,
        target_name=args.target.name,
        context_name="synthetic-context.txt",
        target_type="agent-output",
        rubric=deepcopy(RUBRIC),
        backend=FixtureBackend.name,
        target_window_bytes=args.target_window_bytes,
    )
    artifact = {
        "transport_schema_version": "1",
        "pipeline_id": os.environ["CI_PIPELINE_ID"],
        "commit_sha": os.environ["CI_COMMIT_SHA"],
        "target_sha256": hashlib.sha256(target).hexdigest(),
        "assessment": result.to_dict(),
    }
    args.artifact.parent.mkdir(parents=True, exist_ok=True)
    args.artifact.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    from hermes_rubric.backends import register

    register(FixtureBackend())
    main()
