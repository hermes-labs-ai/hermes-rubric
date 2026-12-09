"""Verify what the MLflow trace retains for each synthetic translation."""

import json

import translation
from mlflow.entities import Feedback

from translation import CONDITION, OMISSION, TranslationFixtureBackend, make_translation_scorer, run

PREFIX = "hermes_rubric"
SOURCE_INDEPENDENT = {f"{PREFIX}/dimension/{name}" for name in ("fluency", "action", "object")}
PRESERVATION = f"{PREFIX}/dimension/condition"
AGGREGATE = f"{PREFIX}/aggregate"


def test_translation_trace_preserves_available_and_unavailable_evidence(monkeypatch):
    monkeypatch.setenv("MLFLOW_DISABLE_TELEMETRY", "true")
    cases = run()
    assert set(cases) == {"faithful", "omitted-condition", "missing-source"}
    for case, condition_score, aggregate in (("faithful", 8, 8), ("omitted-condition", 0, 6)):
        assessments = cases[case]
        assert set(assessments) == {AGGREGATE, PRESERVATION} | SOURCE_INDEPENDENT
        assert assessments[AGGREGATE]["feedback"] == {"value": aggregate}
        for name in SOURCE_INDEPENDENT:
            assert assessments[name]["feedback"] == {"value": 8}
        assert assessments[PRESERVATION]["feedback"] == {"value": condition_score}
        citations = json.loads(assessments[AGGREGATE]["metadata"]["evidence_citations"])
        condition = next(item for item in citations if item["dim_id"] == "condition")
        assert [citation["quote"] for citation in condition["citations"]] == [CONDITION]

    missing = cases["missing-source"]
    assert set(missing) == {PRESERVATION} | SOURCE_INDEPENDENT
    for name in SOURCE_INDEPENDENT:
        assert missing[name]["feedback"] == {"value": 8}
    fluency = missing[f"{PREFIX}/dimension/fluency"]["metadata"]
    assert fluency["schema_version"] == "1.0"
    assert json.loads(fluency["coverage"])["status"] == "complete"
    assert json.loads(fluency["receipt"])["inputs"]["target_hash_sha256"]
    assert missing[PRESERVATION]["feedback"]["value"] is None
    assert missing[PRESERVATION]["feedback"]["error"]["error_code"] == "SOURCE_UNAVAILABLE"


def test_missing_source_preserves_an_adapter_failure(monkeypatch):
    original_call = TranslationFixtureBackend.call

    def malformed_score(self, prompt, max_tokens=2048):
        if prompt.startswith("You are a structured scorer."):
            return "not JSON"
        return original_call(self, prompt, max_tokens)

    monkeypatch.setattr(TranslationFixtureBackend, "call", malformed_score)
    feedback = make_translation_scorer()(outputs={"source": None, "translation": OMISSION})
    assert {item.name: (item.value, item.error.error_code) for item in feedback} == {
        AGGREGATE: (None, "HERMES_SCORE"),
        PRESERVATION: (None, "SOURCE_UNAVAILABLE"),
    }


def test_blank_source_keeps_partial_dimension_and_receipt(monkeypatch):
    metadata = {"schema_version": "1.0", "coverage": '{"status":"partial"}', "receipt": "{}"}

    def stub_adapter(**kwargs):
        def partial(outputs):
            assert outputs["text"] == f"Translation: {OMISSION}"
            return [
                Feedback(name=f"{PREFIX}/partial/aggregate", value=8, metadata=metadata),
                Feedback(name=f"{PREFIX}/partial/dimension/fluency", value=8),
            ]
        return partial

    monkeypatch.setattr(translation, "make_scorer", stub_adapter)
    for source in ("", "  "):
        feedback = make_translation_scorer()(outputs={"source": source, "translation": OMISSION})
        assert {item.name: item.value for item in feedback} == {
            f"{PREFIX}/partial/dimension/fluency": 8,
            PRESERVATION: None,
        }
        assert feedback[0].metadata == metadata
        assert feedback[1].error.error_code == "SOURCE_UNAVAILABLE"
