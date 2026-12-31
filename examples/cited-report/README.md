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
December 31, 2026. Your scores will differ, even with the same files.

## Why the two scores differ

Rubric asks the model to write the checks before it scores, and the model wrote
different ones each time. The first run gave a precise change a 10. The second
gave its closest check a 6. `--pin-rubric result-1.json` reuses the first run's
checks. The scores can still move.

## Run it yourself

```bash
hermes-rubric --target report.md --context task.md \
  --intent "Check that each claim in the report is backed by evidence." \
  --backend ollama-local --out result.json
hermes-rubric render result.json --out result.md
```

We ran the same command with one difference. Version 1.3.2 always connects to
Ollama on port 11434, and we sent that connection to a separate Ollama server on
another port. The package itself was unchanged.

## Read the result with care

- "All tests passed" got a 6 for being clear. That says nothing about whether
  the tests ran.
- Two checks stop at 6 because the model labeled their quotes as documentation.
  Rubric limits a check to 6 when all of its quotes come from documentation.
- "Exact Test Output Provided" lists a quote and still gets a 3. The model found
  the sentence and decided it was not test output.
