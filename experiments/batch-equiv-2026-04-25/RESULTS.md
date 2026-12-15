# Correction to the batch equivalence study

**Equivalence remains unestablished.** We withdraw the equivalence conclusion and
κ pass in the [original report](https://github.com/hermes-labs-ai/hermes-rubric/blob/19706daf655f8b858bbfcb7844bcfe03dc4a35f9/experiments/batch-equiv-2026-04-25/RESULTS.md).
This does not establish that the modes differ either. Keep batching opt-in.

## What changed

The [plan](PLAN.md#h0-decomposition) requires a mixed-effects interval for the mode
coefficient, agreement on **hedge flags** and a fallback-rate gate. A small
difference between means cannot replace the interval. Two score vectors can
agree perfectly while every hedge flag differs. See the
[executable counterexample](../../tests/test_batch_audit.py).

Replaying the [historical analysis](https://github.com/hermes-labs-ai/hermes-rubric/blob/133fda957352e275abec4b6336597c4eb43e625a/experiments/batch-equiv-2026-04-25/compute_kappa.py)
on the [then-listed runs](https://github.com/hermes-labs-ai/hermes-rubric/blob/133fda957352e275abec4b6336597c4eb43e625a/experiments/batch-equiv-2026-04-25/RUNS-MANIFEST.csv)
reproduced a mean **score** κ of 0.632 over 94 pairs. In 37 pairs the two
matched vectors contained the same single category. Both observed and
chance agreement were one, so κ was undefined. The script assigned one.
It also selected the latest observation across phases, overwrote repeated
IDs and compared only the intersection. Dropping constant pairs alone
would leave those problems in place.

## Evidence available from a clone

The [runner](runner.py) reuses frozen evidence in both arms of main_a.
Compare the multiset of evidence IDs with the planned rubric IDs using
the following command from this directory.

```sh
python analyze.py --fixtures-only
```

The committed [fixtures](frozen/) disagree for Gemini T1, T3 and T4 and
Qwen T4. The [targets](runner.py) range from a Python repository (T1) to
a product blurb (T2), README (T3), report (T4) and placeholder (T5).
A matching file hash preserves the same erroneous mapping across modes.
[Repeatability](../../evals/repeatability/INTERPRETATION.md) also needs a
separate check for backend pooling.

## Archive-dependent observations

Raw JSON is excluded from Git. The historical recount above and the counts
below require retained files. The manifest binds metadata but lacks original
content hashes. We cannot establish that every byte is unchanged.

Run the [audit](analyze.py) against the directory containing `runs/`.
Both diagnostic commands exit 2 to prevent use as an acceptance gate.

```sh
python analyze.py --archive /path/to/experiment
```

The [current manifest](RUNS-MANIFEST.csv) includes later runs. Excluding the
pilot, 114 of 281 records had an incorrect score ID roster and fewer aggregate
summaries than planned. Of these, 49 repeated score IDs and 26 had no
contributing dimensions. Both Gemini T4 arms in main_a repeatedly produced
zero from empty aggregates. Zero cannot be interpreted as a measured score
there. Four more records lacked a model ID. These issue counts can overlap.

The [audit](analyze.py) also found 98 runs with evidence IDs that did not
match the rubric. It checks the frozen evidence for main_a and each run's
own collected evidence for main_b. This count overlaps the issues above.

The audit separates phases, checks the frozen inputs, rejects ambiguous
repetitions before selecting pairs and reports score and hedge diagnostics
separately. The 65 retained pairs are a selected subset. They cannot recover
the planned experiment. A new study needs validated inputs, an explicit
retry policy, complete planned cells and the analysis specified in advance.
