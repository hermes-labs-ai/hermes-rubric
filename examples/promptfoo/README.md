# Grade support handoffs in Promptfoo

Use a [Promptfoo Python assertion](https://www.promptfoo.dev/docs/configuration/expected-outputs/python/)
to grade text with Hermes Rubric. The assertion calls the same public
`assess()` transaction as the CLI and carries the versioned assessment,
evidence citations, coverage report, and receipt into the evaluation export.

## Replay the example

The replay uses Promptfoo's [echo provider](https://www.promptfoo.dev/docs/providers/echo/)
and scripted Rubric backend responses. It exercises the installed Rubric
pipeline and native Promptfoo assertion transport with synthetic support
handoffs. The fixture verifies integration behavior. Inference quality
requires a separate evaluation with a real backend.

From this directory, create and activate a Python 3.10+ virtual environment,
install the released wheel, and use Node.js 24.15.0 or later in the 24.x line:

```sh
python -m pip install hermes-rubric==1.2.3
export PROMPTFOO_PYTHON="$(command -v python)"
export PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_DISABLE_UPDATE=1

replay_exit_code=0
npx --yes promptfoo@0.127.0 eval --config promptfooconfig.yaml \
  --no-cache --max-concurrency 1 --output results.json || replay_exit_code=$?
test "$replay_exit_code" = 100 && python verify_replay.py results.json
```

Initial dependency installation needs network access. Once the dependencies
are present, the evaluation runs locally without credentials, model calls, or
live targets. Promptfoo exits with status 100 because the suite contains
intentional failures. The suite asserts the following synthetic outcomes:

| Handoff | Promptfoo result | Rubric result |
| --- | --- | --- |
| Ticket, owner, and next action present | Pass | Complete coverage, 9/10 |
| Owner and next action missing | Fail | Complete coverage, 5/10 |
| Evidence window too short | Fail | Partial coverage and a retained receipt |
| Assessor unavailable | Fail | Assessment error at the evidence stage |

## Use the assertion in your own suite

Copy `hermes_assert.py` beside the suite. Point the Python assertion at
`file://hermes_assert.py` and supply an explicit backend, the suite's
`minimum_score` on the Rubric 0–10 scale, and a frozen `rubric` mapping.
The configuration in this example shows the complete rubric shape. Choose a
[documented backend](../../docs/BACKENDS.md), such as a running local Ollama
instance with a supported model. The optional `target_window_bytes` setting
controls how much of the text the evidence stage can inspect.

In the Promptfoo JSON export, each case's
`gradingResult.componentResults[0].metadata` contains `hermes_status` and,
after a completed assessment, the full `hermes_rubric` object. Check
`hermes_status` before interpreting the normalized score. Promptfoo records
zero for an assessment error or partial coverage as a fail-closed assertion
result. The preserved Rubric payload reports the actual measurements for
partial coverage. Treat both conditions as requests to investigate.

The export can include evaluated text, quoted excerpts and model-generated
rationales. Store it with the same access controls as your evaluation inputs.
