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

## Variance comparison

[`evals/wedge-variance/`](https://github.com/hermes-labs-ai/hermes-rubric/tree/main/evals/wedge-variance) contains a runner and historical outputs comparing Hermes aggregate scores with raw 0–10 LLM ratings on the same target and backend. Interpret only the observations and limitations recorded with that run.

The current runner uses the committed Claude T1, T2 and T4 frozen targets
(evidence-rich code, a thin product blurb and a research report) and the existing
native Claude subscription configuration. It does not select a new model, use
provider keys or reset historical results. From a checkout with the package
installed, run:

```bash
python evals/wedge-variance/runner.py --out /tmp/wedge-variance-new-run
```

The output directory must be new. The default is ten repetitions per arm per
target, interleaved by repetition, with a whole-attempt deadline; `--repetitions`
and `--timeout` record explicit bounded alternatives. Both arms inspect the same
complete target and use the same native transport. `manifest.json` records the
frozen hashes, configured model and prerequisites; `raw-data.jsonl` retains every
planned slot, failures, observed model identities and latency. Native call
envelopes and completed assessment JSON are retained alongside `summary.json`
and generated `RESULTS.md`.

Only matching, explicitly observed actual-model identities are compared;
configured aliases alone are insufficient. Failed and unattempted runs have
explicit denominators. There are no automatic retries: a failed attempt stops
further calls and marks remaining slots unattempted. Missing login or capacity
produces a blocked receipt and exit 2, not synthetic observations. A missing or
zero raw variance yields no ratio. The report separates per-target population
standard deviations from the actual variance ratio and gives a descriptive
summary without pooling unrelated target scores. Native contextual CLI settings
can influence both arms. A repaired runner or blocked receipt is not new
empirical evidence of variance reduction.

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

## Known limitations

- **κ measured on 5 fixture targets only.** Evidence for batch-vs-per-dim equivalence on this set, not yet a generalization claim across all domains.
- **Stage-1 rubric synthesis is not deterministic.** Same intent + context can produce slightly different dim sets. Use `--artifact-class <name>` to keep the dimension set fixed across runs.
- **Raw paired-run JSON is not committed.** Treat the report as a historical result, not a from-clone rerun guarantee.
