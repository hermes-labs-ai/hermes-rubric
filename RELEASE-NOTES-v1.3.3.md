# Hermes Rubric 1.3.3

These notes describe the [source build](pyproject.toml). Until 1.3.3 appears
on [PyPI](https://pypi.org/project/hermes-rubric/#history), treat it as
unreleased and use the [published install instructions](docs/install.md).

If your CI gate uses a score threshold, rerun a fixed sample before comparing
new assessments with saved results. Keep the same rubric and backend for
the comparison. Check the accepted citations and confidence warnings when
a result changes.

## What changes for existing assessments

- A positive evidence claim with an empty, missing, or null citation list
  now follows the same rule as a rejected quote. The score is capped at
  [3 out of 10](https://github.com/hermes-labs-ai/hermes-rubric/pull/107).
- [Low-confidence warnings](https://github.com/hermes-labs-ai/hermes-rubric/pull/109)
  now reach the summary even when the proposed score is already within
  the permitted range. A new warning can accompany an unchanged score.
- [Rubric validation](https://github.com/hermes-labs-ai/hermes-rubric/pull/105)
  rejects duplicate, blank, and non-string dimension IDs before evidence
  collection. Check saved rubrics for a unique ID on every dimension.
- [Citations](https://github.com/hermes-labs-ai/hermes-rubric/pull/112)
  must match the quoted file. If you restrict a dimension to certain source
  classes, each restricted dimension gets its own scoring call. This can
  increase the number of calls even in batch mode.
- If only some citations pass, Rubric keeps the accepted quotes and
  [lowers confidence](https://github.com/hermes-labs-ai/hermes-rubric/pull/120).
  A high score can drop to the [low-confidence limit of 7](src/hermes_rubric/score.py).
- Check saved rubrics for zero weights before running an assessment.
  [1.3.2](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.2/src/hermes_rubric/score.py)
  allowed them. Each dimension now needs a
  [positive finite weight](https://github.com/hermes-labs-ai/hermes-rubric/pull/114).
  The JUnit exporter uses the same scaling as the assessment when weights
  are very large or small.

## Check provider replies and agreement reports

If you use a [registered backend](https://github.com/hermes-labs-ai/hermes-rubric/pull/118),
you can now select it by name from the CLI. Check your adapter against the
[evidence](https://github.com/hermes-labs-ai/hermes-rubric/pull/120) and
[score](https://github.com/hermes-labs-ai/hermes-rubric/pull/119) contracts.
Return scores as JSON integers. For example, use `8` in place of `8.0` or
`"8"`. Rubric retries malformed batches one dimension at a time. An invalid
individual reply stops the assessment.

[Agreement reports](https://github.com/hermes-labs-ai/hermes-rubric/pull/114)
can return `null` for `mean_kappa`. Check which dimensions were comparable
before applying a threshold. The corrected batch study withdraws its
earlier equivalence claim.

## Check the context you send to the model

When Rubric generates dimensions, more of a long context can reach your
chosen backend. The previous prompt cut off context after
[4,000 characters](https://github.com/hermes-labs-ai/hermes-rubric/pull/110)
even when more text fit. Set `--context-window-bytes` or
`context_window_bytes` explicitly if you need a smaller limit. The
[default is 8,000 UTF-8 bytes](docs/CLI.md).
The target evidence window is separate.

The [context loader](https://github.com/hermes-labs-ai/hermes-rubric/pull/100)
also records how many matching files could not be read. Its coverage
limitations omit their paths.

## Examples and credits

Before switching assessment producers, update your copy of the
[JUnit exporter](examples/junit/export_junit.py) or pin the
[GitHub Action](examples/junit#use-the-github-action) to a reviewed
commit that accepts 1.3.3 receipts.

The [MCP examples](https://github.com/hermes-labs-ai/hermes-rubric/pull/106)
show how to validate outputs across catalog pages.

Thanks to [CodeByPeace](https://github.com/CodeByPeace) for the context
loader fix and [ChinesePrince07](https://github.com/ChinesePrince07) for
the dimension ID checks.
