"""Scripted responses for the synthetic support-handoff replay only."""

from __future__ import annotations

import json
import re

from hermes_rubric.backends import register

from hermes_assert import get_assert as assess_output

QUOTES = {
    "reference": "Ticket DEMO-41",
    "owner": "Owner: Support",
    "next_step": "Next: confirm the replacement address",
}


class ReplayBackend:
    name = "promptfoo-handoff-replay"

    def model_id(self):
        return "synthetic-support-handoff"

    def availability(self):
        return True

    def call(self, prompt, max_tokens=2048):
        if prompt.startswith("You are an evidence collector."):
            if "Fixture deliberately unavailable." in prompt:
                raise TimeoutError("fixture assessment timed out")
            dim_id = re.search(r'"dim_id": "([^"]+)"', prompt)[1]
            section = re.search(r'<SECTION id="([^"]+)"[^>]*>\n(.*?)</SECTION>', prompt, re.S)
            quote = QUOTES[dim_id]
            found = bool(section and quote in section[2])
            omit_citation = "Fixture omits citations." in prompt
            citations = (
                [{"quote": quote, "evidence_id": section[1], "source_class": "other"}]
                if found and not omit_citation
                else []
            )
            return json.dumps(
                {
                    "dim_id": dim_id,
                    "evidence_found": found,
                    "confidence": "high" if found else "low",
                    "hedge": not found,
                    "citations": citations,
                    "evidence_summary": "Checked the scripted quote in the visible input.",
                }
            )
        if prompt.startswith("You are a structured scorer."):
            # The real Rubric scoring stage applies its no-evidence and hedge clamps.
            return json.dumps({"score": 9, "score_rationale": "Scripted replay response."})
        raise RuntimeError("unexpected prompt shape for the fixture")


def get_assert(output, context):
    register(ReplayBackend(), replace=True)
    return assess_output(output, context)
