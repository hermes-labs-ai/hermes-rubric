# Hermes Rubric with MLflow

Use Hermes Rubric as a code-based scorer in a local [MLflow GenAI evaluation](https://mlflow.org/docs/latest/genai/eval-monitor/scorers/custom/). The example reads a caller-selected output field and logs the aggregate and each dimension under distinct names. It stores citations, the coverage report and its limitations, the schema version, and the Hermes receipt as metadata on the aggregate feedback. Scores keep the native Hermes scale. The example applies no pass threshold.

Run from this directory in a Python 3.12 environment with the [pinned MLflow](https://pypi.org/project/mlflow/3.18.0/) and [Hermes Rubric](https://pypi.org/project/hermes-rubric/1.2.3/) releases.

```sh
python -m pip install -r requirements.txt
python demo.py
```

The demo uses fictional handoff text, a scripted backend, and a temporary SQLite tracking store. It reads back the recorded trace assessments and prints them as JSON. Inputs and model responses are synthetic. The demonstration needs no cloud backend, API key, or tracking server.

- `hermes_rubric/aggregate` and `hermes_rubric/dimension/…` carry scores for the complete coverage example.
- `hermes_rubric/partial/…` carries scores from a truncated input. MLflow computes their means separately from the complete coverage example. The stored coverage metadata explains what was visible.
- A missing text field or an assessment that raises a handled pipeline error produces a trace assessment with a null score and a stage code. Existing Hermes evidence hedging still applies when Hermes returns a valid score.

For your data, import `make_scorer` from `hermes_scorer.py`, pass your rubric, registered backend name and output key. Use unique dimension IDs with letters, numbers, underscores, or hyphens, then pass the returned scorer to `mlflow.genai.evaluate`. The backend and tracking store you select may see your output text. The trace can retain quoted evidence and the receipt. Use a storage and backend policy appropriate for that data.

This example lives in the Hermes Rubric source tree. Installing it does not add MLflow to the base Hermes Rubric package.

### Translation acceptance fixture

Run `python translation.py` in the same environment to compare a faithful
translation, a fluent translation that omits an approval condition, and a
translation with no source text. The fixture uses scripted scores and the
same adapter. It reads back the stored trace for each case.

The first two traces retain aggregate and dimension scores with a citation
to the required source condition. The missing-source trace retains fluency and the other
source-independent scores and stores their coverage and receipt with the
fluency feedback. It records `SOURCE_UNAVAILABLE` with a null condition score. It emits no
aggregate score because the full rubric could not be assessed.

Install pytest in the example environment to check those trace results:

```sh
python -m pip install pytest
python -m pytest test_translation.py
```
