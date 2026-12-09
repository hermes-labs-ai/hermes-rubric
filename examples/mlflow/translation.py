"""Replay synthetic translation feedback through the MLflow adapter."""

from __future__ import annotations

import json
import os
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from hermes_scorer import SCORER_NAME, make_scorer

from hermes_rubric.backends import register

CONDITION = "Expédiez le colis seulement après approbation."
FAITHFUL = "Ship the parcel only after approval."
OMISSION = "Ship the parcel."
_TRACKING_LOCK = Lock()
CASES = {
    "faithful": (CONDITION, FAITHFUL),
    "omitted-condition": (CONDITION, OMISSION),
    "missing-source": (None, OMISSION),
}

RUBRIC = {
    "rubric_intent": "Assess fluency and preservation of a required shipping condition.",
    "target_type": "agent-output",
    "dimensions": [
        {
            "id": "fluency",
            "name": "Fluency",
            "description": "The translation reads naturally in English.",
            "evidence_instructions": "Quote the English translation.",
            "failure_mode": "../../calibration/failure-mode-taxonomy.md#fm-15-silent-confidence-on-thin-evidence",
            "weight": 1,
            "hedge": False,
        },
        {
            "id": "action",
            "name": "Explicit action",
            "description": "The English text states an action the reader can take.",
            "evidence_instructions": "Quote the verb that states the action.",
            "failure_mode": "../../calibration/failure-mode-taxonomy.md#fm-17-missing-post-conditions",
            "weight": 1,
            "hedge": False,
        },
        {
            "id": "object",
            "name": "Explicit object",
            "description": "The English text identifies the object the action applies to.",
            "evidence_instructions": "Quote the noun phrase that identifies the object.",
            "failure_mode": "../../calibration/failure-mode-taxonomy.md#fm-15-silent-confidence-on-thin-evidence",
            "weight": 1,
            "hedge": False,
        },
        {
            "id": "condition",
            "name": "Condition preservation",
            "description": "The translation retains the prerequisite in the source.",
            "evidence_instructions": "Quote the source condition and check whether the translation retains it.",
            "failure_mode": "../../calibration/failure-mode-taxonomy.md#fm-17-missing-post-conditions",
            "weight": 1,
            "hedge": False,
        },
    ],
}


class TranslationFixtureBackend:
    name = "mlflow-translation-fixture"

    def model_id(self):
        return self.name

    def availability(self):
        return True

    def call(self, prompt, max_tokens=2048):
        if prompt.startswith("You are a structured scorer."):
            omitted = "The translation omits the approval condition." in prompt
            return json.dumps({"score": 0 if omitted else 8, "score_rationale": "Scripted fixture."})

        if not prompt.startswith("You are an evidence collector."):
            raise RuntimeError("Unexpected fixture prompt")
        dimension = re.search(r'"dim_id": "([^"]+)"', prompt)[1]
        sections = re.findall(r'<SECTION id="([^"]+)"[^>]*>\n(.*?)</SECTION>', prompt, re.S)
        faithful = any(FAITHFUL in text for _, text in sections)
        if dimension == "condition":
            quote = CONDITION
            summary = (
                "The translation retains the approval condition."
                if faithful else "The translation omits the approval condition."
            )
        else:
            quote, summary = {
                "fluency": (FAITHFUL if faithful else OMISSION, "The English translation is fluent."),
                "action": ("Ship", "The English text states a shipping action."),
                "object": ("the parcel", "The English text identifies the parcel."),
            }[dimension]
        section_id = next(section_id for section_id, text in sections if quote in text)
        return json.dumps({
            "dim_id": dimension,
            "evidence_found": True,
            "confidence": "high",
            "hedge": False,
            "evidence_summary": summary,
            "citations": [{"quote": quote, "evidence_id": section_id, "source_class": "other"}],
        })


def make_translation_scorer():
    from mlflow.entities import AssessmentError, Feedback
    from mlflow.genai.scorers import scorer

    register(TranslationFixtureBackend(), replace=True)
    full = make_scorer(rubric=RUBRIC, backend=TranslationFixtureBackend.name, output_field="text")
    source_independent = make_scorer(
        rubric={
            **RUBRIC,
            "dimensions": [dimension for dimension in RUBRIC["dimensions"] if dimension["id"] != "condition"],
        },
        backend=TranslationFixtureBackend.name,
        output_field="text",
    )

    @scorer(name="translation_fixture")
    def translation_fixture(outputs):
        source = outputs["source"]
        translation = outputs["translation"]
        if source is not None and source.strip():
            return full(outputs={"text": f"Source: {source}\nTranslation: {translation}"})

        available = source_independent(outputs={"text": f"Translation: {translation}"})
        if isinstance(available, Feedback):
            # The adapter returns a single Feedback on error.
            available = [available]
        visible = []
        subset_metadata = {}
        for item in available:
            if item.name.endswith("/aggregate") and item.error is None:
                subset_metadata = item.metadata or {}
            else:
                visible.append(item)
        for item in visible:
            if item.name.endswith("/dimension/fluency"):
                item.metadata = {**(item.metadata or {}), **subset_metadata}
        return visible + [
            Feedback(
                name=f"{SCORER_NAME}/dimension/condition",
                value=None,
                error=AssessmentError(
                    error_code="SOURCE_UNAVAILABLE",
                    error_message="Condition preservation requires the source text.",
                ),
            )
        ]

    return translation_fixture


def run():
    import mlflow

    with _TRACKING_LOCK, TemporaryDirectory(prefix="hermes-mlflow-translation-") as directory:
        previous_uri = mlflow.get_tracking_uri()
        root = Path(directory)
        try:
            mlflow.set_tracking_uri(f"sqlite:///{root / 'tracking.sqlite'}")
            experiment = mlflow.create_experiment(
                "Translation fixture", artifact_location=(root / "artifacts").as_uri()
            )
            with mlflow.start_run(experiment_id=experiment):
                result = mlflow.genai.evaluate(
                    data=[
                        {"inputs": {"case": name}, "outputs": {"source": source, "translation": text}}
                        for name, (source, text) in CASES.items()
                    ],
                    scorers=[make_translation_scorer()],
                )
            traces = mlflow.search_traces(
                locations=[experiment], run_id=result.run_id, return_type="list"
            )
            return {
                json.loads(trace.data.request)["case"]: {
                    item.name: item.to_dictionary() for item in trace.info.assessments
                }
                for trace in traces
            }
        finally:
            mlflow.set_tracking_uri(previous_uri)


if __name__ == "__main__":
    os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
    with redirect_stdout(sys.stderr):
        assessments = run()
    print(json.dumps(assessments, indent=2, sort_keys=True))
