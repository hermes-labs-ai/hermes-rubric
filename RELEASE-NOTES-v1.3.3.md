# Hermes Rubric 1.3.3

A check can no longer score above 3 when the model gives no quote for it. Rubric
also decides from the file name whether a quote comes from documentation. In
1.3.2 the model's own label usually decided that.

```bash
python -m pip install --upgrade hermes-rubric==1.3.3
```

**Your scores can change with the same model and the same files.** If you use a
minimum score in CI, [compare first](#compare-before-you-change-a-threshold).

## What you get

- **No quote, no high score.** If the model says it found evidence but gives no
  quote, the check can't score above [3 out of 10](https://github.com/hermes-labs-ai/hermes-rubric/pull/107).
- **Quotes stay with their file.** In a folder, a quote has to be in the
  [file it cites](https://github.com/hermes-labs-ai/hermes-rubric/pull/112). You can also limit a check to certain kinds
  of files, such as tests.
- **Bad replies stop the run.** A malformed [score](https://github.com/hermes-labs-ai/hermes-rubric/pull/119) or
  [evidence reply](https://github.com/hermes-labs-ai/hermes-rubric/pull/120) now ends the assessment with an error
  and never turns into a score. In batch mode, Rubric first asks again, one check
  at a time.
- **Choose an installed backend by name.** Run `hermes-rubric backends` to list
  them, then pass one to [`--backend`](https://github.com/hermes-labs-ai/hermes-rubric/pull/118).
- **Check a saved MCP study.** The new [`verify` command](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/docs/mcp-behavior.md#verify-a-saved-experiment)
  rebuilds the study from its original files. New runs no longer overwrite old ones.
- **Compare Inspect runs by case.** Equal totals can hide a missing grade.
  [Match sample IDs and epochs](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/docs/ADAPTERS.md#did-the-same-cases-get-scored)
  to see which cases lost or regained a grade.

## What can change your scores

We gave 1.3.2 and 1.3.3 the same scripted replies, with no model. The model's
score was 9 each time.

| What the model returned | 1.3.2 | 1.3.3 |
| --- | --- | --- |
| A quote from `README.md`, not labeled as documentation | 9 | 6 |
| A quote from `docs/guide.md`, not labeled as documentation | 9 | 6 |
| Evidence claimed, but no quote | 9 | 3 |
| One quote from the file and one that isn't in it | 9 | 7 |
| A quote from `report.md`, labeled as documentation | 6 | 9 |

**Low confidence can turn a failure into a pass.** When only some quotes
survive validation, or the model omits confidence for accepted evidence,
Rubric now treats the evidence as low confidence. The existing rule first
[limits the score to 3–7](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/src/hermes_rubric/score.py#L103-L116).
A proposed 9 can fall to 7. A proposed 1 can rise to 3 and meet a minimum of 3.
If the model claims evidence but no quote survives, even a proposed 0, 1 or 2
becomes 3. Review the evidence before accepting a newly passing result.

**Renaming or moving a file can change its score even when the text stays the same.**
Rubric limits a check to 6 when it has quotes
from documentation and none from code, tests or configuration. Version 1.3.3
applies that limit by [file name](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/docs/ARCHITECTURE.md#evidence-stage),
so `README.md` gets it and `report.md` doesn't.

Two more things can move a score:

- The instructions sent to the model changed, so it may reply differently.
- When Rubric writes the checks, it now reads up to [8,000 bytes](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/docs/CLI.md)
  of your context. It used to stop at [4,000 characters](https://github.com/hermes-labs-ai/hermes-rubric/pull/110).
  This also sends more of your context to the backend. Use
  `--context-window-bytes` to set a smaller limit.

You may also see more [low-confidence warnings](https://github.com/hermes-labs-ai/hermes-rubric/pull/109), even
when the score stays the same.

## Compare before you change a threshold

1. Keep 1.3.2 in one environment and install 1.3.3 in another.
2. Pick previously scored files. Keep their names and paths the same.
3. Score each file in both environments with the same backend and model. Pass
   `--pin-rubric old-result.json` so both use the same checks.
4. Repeat each run a few times. Scores can move between runs of one version.
5. Review results that crossed the threshold in either direction. Check
   accepted quotes in `evidence_citations` and score limits in `per_dim_scores`.
   Change the threshold only if it better separates examples you would accept
   from those you would reject.

Don't mix saved 1.3.2 scores and new 1.3.3 scores in one trend. You can still
render old results with `hermes-rubric render`.

## What can stop a run that used to work

- Every check in a saved rubric needs a unique, nonblank [string ID](https://github.com/hermes-labs-ai/hermes-rubric/pull/105) and a
  [finite weight above zero](https://github.com/hermes-labs-ai/hermes-rubric/pull/114).
- Every backend, including Claude Code and Ollama, must return
  [one JSON value](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/src/hermes_rubric/_replies.py)
  for evidence and scoring replies. A Markdown code fence is fine. Extra prose
  such as “Here is the JSON” can now stop the run. The CLI exits with
  [3 for evidence errors or 4 for scoring errors](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/src/hermes_rubric/cli.py#L225-L236).
- [Scores](https://github.com/hermes-labs-ai/hermes-rubric/pull/119) must be JSON
  integers from 0 to 10. Rubric accepts `8` and rejects `8.0`, `"8"` and `11`.
- `mean_kappa` in an [agreement report](https://github.com/hermes-labs-ai/hermes-rubric/pull/114) can be `null`. Check
  for that before you compare it with a threshold.
- If you copied the [JUnit exporter](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/examples/junit/export_junit.py)
  or pinned its GitHub Action, update it first. Older copies reject 1.3.3 results.

A check restricted to certain source classes gets its own scoring call, even in batch mode.

## Limits

These changes make scores easier to trace. They don't make a score correct or
repeatable. We also [withdrew an earlier claim](https://github.com/hermes-labs-ai/hermes-rubric/pull/114) that
scoring checks in a batch gives the same results as scoring them one at a time.

Thanks to [CodeByPeace](https://github.com/CodeByPeace), who made Rubric report
[context files it couldn't read](https://github.com/hermes-labs-ai/hermes-rubric/pull/100), and
[ChinesePrince07](https://github.com/ChinesePrince07) for the check ID validation.
