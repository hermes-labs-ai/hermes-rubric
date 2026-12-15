# Correction to the repeatability analysis

We withdraw the [earlier reliability and mode-equivalence claims](https://github.com/hermes-labs-ai/hermes-rubric/blob/19706daf655f8b858bbfcb7844bcfe03dc4a35f9/evals/repeatability/INTERPRETATION.md).
The [table](REPEATABILITY-TABLE.md) pools different backends with different
frozen rubrics within each phase. Its dispersion mixes between-system
differences with within-system variation.

For example, filter the [manifest](../../experiments/batch-equiv-2026-04-25/RUNS-MANIFEST.csv)
to T2, main_a, batched. All ten Qwen aggregates are 3.0 and all ten Gemini
aggregates are 5.9. The sample standard deviation within each backend is
zero. Pooling them reproduces the table's 1.488. The
[regression test](../../tests/test_batch_audit.py) runs without private data.

A constant aggregate can also hide missing dimensions, different underlying
scores or a shared clamp. See the [input audit](../../experiments/batch-equiv-2026-04-25/RESULTS.md).
For a repeatability estimate, hold model, rubric, prompts, phase and scoring
policy fixed, account for retries and verify the contributing dimensions.
Accuracy requires a separate reference for what the scores should mean.
