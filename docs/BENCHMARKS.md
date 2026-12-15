# Benchmarks

Bounded evaluation evidence for hermes-rubric.

## Available evidence

The committed [2026-04-25 report](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/experiments/batch-equiv-2026-04-25/RESULTS.md) documents a batch-versus-per-dimension comparison on five fixtures. Raw run JSON is gitignored and not included, so this repository does not currently support a from-clone recomputation claim.

## Test-set composition

5 fixture targets (T1–T5) spanning three artifact-quality domains:

- Paper-quality scoring
- Deploy-readiness scoring
- Email-quality scoring

Full target list at [`experiments/batch-equiv-2026-04-25/RESULTS.md`](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/experiments/batch-equiv-2026-04-25/RESULTS.md).

## What the κ measures

`hermes-rubric kappa --run1 <run_a.json> --run2 <run_b.json>` measures agreement above chance between binned scores for shared dimensions in two completed runs on the same target.

The [committed report](https://github.com/hermes-labs-ai/hermes-rubric/blob/3df7f8be4df10636d4c8f089f0c08d6490738897/experiments/batch-equiv-2026-04-25/RESULTS.md#cohens-%CE%BA-computed-2026-04-25-from-94-paired-runs) records a mean κ of 0.632 across 94 pairs on the five fixtures. Each pair compares batched and per-dimension scoring for the same backend, target, and repetition. The [analysis script](https://github.com/hermes-labs-ai/hermes-rubric/blob/133fda957352e275abec4b6336597c4eb43e625a/experiments/batch-equiv-2026-04-25/compute_kappa.py) matches dimension IDs within a frozen rubric and bins their scores to integer categories.

The [experiment plan](https://github.com/hermes-labs-ai/hermes-rubric/blob/7397aee9829aaa6bf9500f47ffbf4a9c6b5092d3/experiments/batch-equiv-2026-04-25/PLAN.md#statistics) defines a separate κ gate on per-dimension hedge flags. Cross-domain κ (paper-quality vs deploy-readiness vs lead-score) is on the roadmap (see `experiments/rubric-quality-PROPOSAL.md`).

## Offline source replay

Run from the checkout with development dependencies installed.

```bash
PYTHONPATH=src python tests/test_source_replay.py
PYTHONPATH=src python tests/test_source_replay.py assessment.json
```

The [runner](../tests/test_source_replay.py) starts with a Python example
from the [README-only benchmark](../experiments/batch-equiv-2026-04-25/fixtures/T3_readme_only/README.md).
With saved assessment JSON it takes the first non-heading line of each
citation and deduplicates the lines. It writes temporary fixtures locally
and calls `assess_path` with the [frozen rubric](../tests/fixtures/frozen_rubric.json)
and a scripted high score. No model is called. Use an appropriate local
temporary directory for sensitive quotes.

Each fixture varies the file, heading and proposed source label. Changing
only a heading or a model label should preserve the result. Moving a quote
from README prose to source code should change its attribution and remove
the documentation cap. The runner checks both collection modes. It exits
unsuccessfully on any violation and reports how many pairs agreed while
wrong. Feedback changes count cases where the number of reported strengths
differs from the expected count at the [README example threshold](../README.md).
These are controlled variations of the same quotes. They estimate neither
production error rates nor a model's ability to judge relevance.

## Variance comparison

[`evals/wedge-variance/`](https://github.com/hermes-labs-ai/hermes-rubric/tree/main/evals/wedge-variance) contains a runner and historical outputs comparing Hermes aggregate scores with raw 0–10 LLM ratings on the same target and backend. Interpret only the observations and limitations recorded with that run.

## Worked examples

[`applied/papers-20260423.md`](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/applied/papers-20260423.md) - two publicly published Zenodo papers scored on publication-readiness:

| Paper | Aggregate |
|---|---|
| Taxonomy of Epistemic Failure Modes | 6.9 |
| Asymmetric Burden of Proof | 6.5 |

Each score has a full rubric + citations + per-dimension rationale in the file.

## Calibration set

[`calibration/dataset.jsonl`](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/calibration/dataset.jsonl) - 7 labeled cases across paper-quality, tool-fit, and deploy-readiness. All targets are publicly available artifacts (Zenodo papers, public OSS tools).

[`calibration/META-RUBRIC.md`](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/calibration/META-RUBRIC.md) - the rubric for evaluating rubric generators. 7 dimensions, each motivated by a specific LLM failure mode from the failure-mode taxonomy.

[`calibration/failure-mode-taxonomy.md`](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/calibration/failure-mode-taxonomy.md) - the committed failure-mode taxonomy and its source pointers.

## Recollecting evidence for the batch experiment

The [batch runner](../experiments/batch-equiv-2026-04-25/runner.py) records
a digest of the loaded text, source name and file boundaries during `freeze`.
For a new study, pass the same fresh `--frozen-root` directory to `freeze`
and `main_b`. Keep the source files available. Recollection stops before a
model call if the input or its layout changed. Historical targets without
this digest still support scoring from frozen evidence. Use a separate
checkout for new runs to keep the historical run manifest intact.

## Known limitations

- **κ measured on 5 fixture targets only.** Evidence for batch-vs-per-dim equivalence on this set, not yet a generalization claim across all domains.
- **Stage-1 rubric synthesis is not deterministic.** Same intent + context can produce slightly different dim sets. Use `--artifact-class <name>` to keep the dimension set fixed across runs.
- **Raw paired-run JSON is not committed.** Treat the report as a historical result, not a from-clone rerun guarantee.
