# Get help with Hermes Rubric

## An Inspect run finished with a missing grade

Start with the [local coverage check](docs/ADAPTERS.md#check-coverage-after-scoring).
Use the scorer key in the saved log and the list of samples and epochs you
planned before the run. Keep the log and case IDs on your machine.

- **No sample record.** Check the dataset selection, epoch and whether the
  run stopped early.
- **Sample present, scorer missing.** Check which scorer ran and which
  output file you opened after rescoring.
- **Explicitly unscored.** Inspect the score metadata locally. With
  `fail_on_error=False`, the [Rubric adapter](src/hermes_rubric/integrations/inspect_ai.py)
  records `reason="grader_failed"` under `hermes_rubric` when grading fails.
  Check the stage if present. Leave the grade unknown.
- **Same totals after a rerun.** [Check which cases kept a score](docs/ADAPTERS.md#did-the-same-cases-get-scored).
  A new grade on one case can hide a lost grade on another.

## Report a bug for free

[Open an issue](https://github.com/hermes-labs-ai/hermes-rubric/issues/new)
with the package and backend versions, a small fictional example, the
expected result and what happened. Remove private inputs, credentials,
log excerpts and personal details. For a security concern, follow the
[private reporting instructions](SECURITY.md).

## A release decision depends on the missing grades

If you need a paid review, [request a written quote from Hermes Labs](https://hermes-labs.ai/#written-brief).
Describe the decision, the grading setup and any counts you can share.
For example, “Our rerun scored as many cases as before, but some of the
original cases lost their grades. Which cases should we rerun before
we decide whether to ship?” A fictional example is enough to start.
Keep the underlying records private.
