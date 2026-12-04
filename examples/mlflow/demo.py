"""Run a native MLflow evaluation with a fictional input and a scripted backend."""

from __future__ import annotations

import json
import os
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from hermes_scorer import make_scorer

from hermes_rubric.backends import register

QUOTES = {
    "disposition": "Shipment held for review.",
    "owner": "Reviewer: Warehouse Ops.",
    "reference": "Reference: EXAMPLE-24.",
}
RUBRIC = {
    "rubric_intent": "Assess whether a fictional handoff records its disposition, owner, and reference.",
    "target_type": "agent-output",
    "dimensions": [
        {
            "id": dimension,
            "name": dimension.capitalize(),
            "description": f"The handoff records the {dimension}.",
            "evidence_instructions": f"Quote the line that records the {dimension}.",
            "failure_mode": (
                "../../calibration/failure-mode-taxonomy.md#fm-17-missing-post-conditions"
                if dimension == "disposition"
                else "../../calibration/failure-mode-taxonomy.md#fm-15-silent-confidence-on-thin-evidence"
            ),
            "weight": 1,
            "hedge": False,
        }
        for dimension in QUOTES
    ],
}


class ScriptedBackend:
    name = "mlflow-fixture"

    def model_id(self):
        return self.name

    def availability(self):
        return True

    def call(self, prompt, max_tokens=2048):
        if prompt.startswith("You are an evidence collector."):
            dimension = re.search(r'"dim_id": "([^"]+)"', prompt)[1]
            malformed_score = "Malformed fixture." in prompt
            sections = re.findall(r'<SECTION id="([^"]+)"[^>]*>\n(.*?)</SECTION>', prompt, re.S)
            quote = QUOTES[dimension]
            evidence_id = next((section for section, body in sections if quote in body), None)
            return json.dumps({
                "dim_id": dimension,
                "evidence_found": evidence_id is not None,
                "confidence": "high" if evidence_id else "low",
                "hedge": evidence_id is None,
                "evidence_summary": (
                    "Malformed scoring fixture." if malformed_score
                    else "Checked the visible synthetic handoff."
                ),
                "citations": [
                    {"quote": quote, "evidence_id": evidence_id, "source_class": "other"}
                ] if evidence_id else [],
            })
        if prompt.startswith("You are a structured scorer."):
            if "Malformed scoring fixture." in prompt:
                return "not JSON"
            return json.dumps({"score": 8, "score_rationale": "Scripted demonstration value."})
        raise RuntimeError("Unexpected fixture prompt")


def run(tracking_dir: Path) -> dict:
    import mlflow

    tracking_dir.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{tracking_dir / 'tracking.sqlite'}")
    experiment = mlflow.create_experiment(
        "Hermes Rubric offline evaluation", artifact_location=(tracking_dir / "artifacts").as_uri()
    )
    mlflow.set_experiment(experiment_id=experiment)
    register(ScriptedBackend())

    text = "\n".join(QUOTES.values())
    cases = [
        ("complete", text),
        ("partial", text + "\n" + ("Fictional overflow. " * 24)),
        ("missing-target", None),
        ("malformed-score", "Malformed fixture.\n" + text),
    ]
    result = mlflow.genai.evaluate(
        data=[{"inputs": {"case": name}, "outputs": {"handoff": output}} for name, output in cases],
        scorers=[
            make_scorer(
                rubric=RUBRIC, backend=ScriptedBackend.name, output_field="handoff",
                target_window_bytes=128,
            )
        ],
    )
    traces = mlflow.search_traces(run_id=result.run_id, return_type="list")
    return {
        "metrics": result.metrics,
        "assessments": {
            json.loads(trace.data.request)["case"]: {
                assessment.name: assessment.to_dictionary()
                for assessment in trace.info.assessments
            }
            for trace in traces
        },
    }


if __name__ == "__main__":
    os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
    with TemporaryDirectory(prefix="hermes-mlflow-") as directory:
        with redirect_stdout(sys.stderr):
            receipt = run(Path(directory))
        print(json.dumps(receipt, indent=2, sort_keys=True))
