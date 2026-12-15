# Hermes Rubric 1.3.3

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

## Check the context you send to the model

When Rubric generates dimensions, more of a long context can reach your
chosen backend. The previous prompt cut off context after
[4,000 characters](https://github.com/hermes-labs-ai/hermes-rubric/pull/110)
even when more text fit. Set `--context-window-bytes` or
`context_window_bytes` explicitly if you need a smaller limit. The
[default is 8,000 UTF-8 bytes](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/docs/CLI.md).
The target evidence window is separate.

The [context loader](https://github.com/hermes-labs-ai/hermes-rubric/pull/100)
also records how many matching files could not be read. Its coverage
limitations omit their paths.

## Examples and credits

The [JUnit exporter](https://github.com/hermes-labs-ai/hermes-rubric/tree/v1.3.3/examples/junit)
accepts receipts from this release. The [MCP examples](https://github.com/hermes-labs-ai/hermes-rubric/pull/106)
show how to validate outputs across catalog pages.

Thanks to [CodeByPeace](https://github.com/CodeByPeace) for the context
loader fix and [ChinesePrince07](https://github.com/ChinesePrince07) for
the dimension ID checks.
