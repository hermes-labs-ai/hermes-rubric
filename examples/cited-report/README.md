# A short report, scored twice

These are the files behind the example at the top of the
[project README](https://github.com/hermes-labs-ai/hermes-rubric#hermes-rubric).
We made up `report.md`. There is no login code, and no test ran.

| File | What it is |
| --- | --- |
| [report.md](report.md) | The report that was scored |
| [task.md](task.md) | What the report was asked to say |
| [result-1.md](result-1.md), [result-1.json](result-1.json) | First run, 5.5 out of 10. The README shows this one |
| [result-2.md](result-2.md), [result-2.json](result-2.json) | Second run, 4.7 out of 10 |

We decided before scoring to show the first run, whatever it said. Both runs
used the released Hermes Rubric 1.3.2 with `qwen3.5:9b` in Ollama on a Mac, on
December 31, 2026. Your scores may differ, even with the same files.

## Why the two scores differ

Rubric asks the model to write the checks before it scores, and the model wrote
different ones each time. It also labels each quote. Both runs quoted "Sessions
now last 30 minutes instead of 5." The first run did not label it as
documentation, and that check got a 10. The second run did, and 1.3.2 limited
those checks to 6 because all of their quotes were labeled as documentation.

`--pin-rubric result-1.json` reuses the first run's checks, but not its labels or
scores, so the result can still move. The total is weighted, so it is not the
plain average of the scores.

## What 1.3.3 changes

Version 1.3.3 decides from the file name whether a quote is documentation. It
ignores the model's label, and `report.md` doesn't count as documentation. The
limit of 6 would not apply to this report.

We put the saved replies through 1.3.3 without calling a model. The saved files
don't show what the model gave before a score was cut to 6, only that it was
higher. So we tried 7 and 10:

| Run | Saved with 1.3.2 | Same replies in 1.3.3 |
| --- | --- | --- |
| First | 5.5 | 5.8 to 6.8 |
| Second | 4.7 | 5.2 to 6.7 |

A new run can fall outside these ranges, because the model may reply differently.

## Run it yourself

You need Python 3.10 or later, with Ollama installed and running on its default
port, 11434. Save [report.md](report.md) and [task.md](task.md) in the folder
where you'll run these commands. The model is a
[6.6 or 7.6 GB download](https://ollama.com/library/qwen3.5:9b), depending on the
build Ollama picks.

```bash
pip install hermes-rubric
ollama pull qwen3.5:9b
hermes-rubric --target report.md --context task.md \
  --intent "Check that each claim in the report is backed by evidence." \
  --backend ollama-local --out result.json
hermes-rubric render result.json --out result.md
```

This installs the latest version. To use the version behind the saved results,
install `hermes-rubric==1.3.2`.

We ran the same command with one difference. Version 1.3.2 always connects to
Ollama on port 11434, and we sent that connection to a separate Ollama server on
another port. The package itself was unchanged.

## Read the result with care

- "All tests passed" got a 6 for being clear. That says nothing about whether
  the tests ran.
- In the first run, two checks stop at 6 because the model labeled their quotes
  as documentation. Version 1.3.3 would not apply that limit here.
- "Exact Test Output Provided" lists a quote and still gets a 3. The model found
  the sentence and decided it was not test output.
