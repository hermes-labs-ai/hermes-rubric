# What evidence-first scoring can establish

A polished README can describe excellent tests even when the repository contains
only that README. A model can quote the promise exactly and still get the
assessment wrong. The [README-only fixture](../experiments/batch-equiv-2026-04-25/fixtures/T3_readme_only/README.md)
includes both test coverage claims and working-looking Python examples.

## How the stages divide responsibility

1. Choose a rubric and fix the identity and weight of each dimension.
2. Ask for short quotes. Check each quote against the visible text of its
   referenced section and determine the source class from the input name.
3. Score the accepted evidence. Apply the [scoring constraints](../src/hermes_rubric/score.py)
   for hedging, missing evidence and documentation-only support.

A citation establishes that the words occur in a source. A reviewer still has
to decide whether they support the conclusion. A test file can contain a
comment or a disabled test. To establish that an implementation works, run
the relevant test and inspect its result.

## What our evaluation measures

The [adversarial tests](../tests/test_adversarial.py) use scripted evidence
and proposed scores. They exercise the resulting aggregate and the
no-evidence limit. The fluency example also varies sample-size information.
It cannot establish resistance to style bias. Measuring that requires paired
rewrites with identical facts and fresh, independently evaluated model outputs.

Agreement between batch and individual scores is useful for comparing modes.
Both modes share the same citation validator, so they can agree on the same
wrong answer. The [source replay](BENCHMARKS.md#offline-source-replay)
adds a check against the file that supplied each quote. The [batch tests](../tests/test_batch.py)
separately vary response identities and check that each requested dimension
contributes its original weight.

## Further reading

- [`BENCHMARKS.md`](BENCHMARKS.md) - the corrected batch study and offline replay
- [`ARCHITECTURE.md`](ARCHITECTURE.md) - the three-stage scaffold internals
- [Failure-mode taxonomy](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/calibration/failure-mode-taxonomy.md) - the committed failure modes and source pointers
- [About Hermes Labs](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/ABOUT.md) - project context and the wider thesis
