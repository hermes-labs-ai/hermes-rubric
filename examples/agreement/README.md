# Every score changed. Why is agreement still perfect?

[Download the interactive report](demo.html) using **Download raw file** and open
it in a browser. The four synthetic cases work offline without JavaScript,
Python or a judge. Expand each case to see which checks counted.

Here's the first case from [the example inputs](report.py).

| Check | Run A | Run B | Rounded pair |
| --- | ---: | ---: | --- |
| File named | 2.6 | 3.4 | 3 → 3 |
| Test command | 9.6 | 10 | 10 → 10 |
| Test output | 2 | 2.4 | 2 → 2 |

Every pair lands in the same integer bin. [Rubric’s agreement calculation](../../src/hermes_rubric/agreement.py)
returns Cohen’s κ of **1.0** even though none of the original scores match.
What happens if the second judge skips the test output check? The two shared
checks still agree. The overall estimate disappears because the overlap
is incomplete. The demo also shows a score crossing a rounding boundary and
the case where identical constant scores make κ undefined.

## Compare your own saved assessments

Save [report.py](report.py) next to two trusted local assessment files.
Run this with [uv](https://docs.astral.sh/uv/). The first run may download
the dependencies pinned in the script.

```sh
uv run --script report.py run-a.json run-b.json --out comparison.html
```

Open the new file locally. It contains check names, scores, coverage and
identity status. Keep it private if they are sensitive. The script makes
no model calls and refuses to overwrite a file. To recreate the synthetic
demo, omit both inputs and choose a new output name.

Use two runs on the same task with the same checks. The report uses
[the same comparison as the CLI](../../docs/CLI.md#kappa). It matches
scored checks by name and rejects conflicting recorded identities.
An unknown identity means you still need to verify what was scored.
The report flags identical JSON records, including copies of the same file.
Different records can still come from the same judge. Check the model and
settings, limits and excluded rows before quoting a number.

These examples illustrate how rounding works on valid fractional inputs.
They make no claim about the frequency of fractional scores in judge outputs.
