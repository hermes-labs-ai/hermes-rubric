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

From this directory, activate a virtual environment with a supported Python
release and install the pinned Rubric wheel. Use a Node.js version declared by
the pinned Promptfoo package. [Rubric release metadata](https://pypi.org/project/hermes-rubric/1.2.3/) ·
[Promptfoo package metadata](https://registry.npmjs.org/promptfoo/0.127.0)

```sh
python -m pip install hermes-rubric==1.2.3
export PROMPTFOO_PYTHON="$(command -v python)"
export PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_DISABLE_UPDATE=1

(
  replay_dir="$(mktemp -d)" || exit
  replay_file="$replay_dir/results.json"
  export PROMPTFOO_CONFIG_DIR="$replay_dir/promptfoo"
  export PROMPTFOO_LOG_DIR="$replay_dir/logs" PROMPTFOO_FAILED_TEST_EXIT_CODE=100
  replay_exit_code=0
  npx --yes promptfoo@0.127.0 eval --config promptfooconfig.yaml \
    --no-cache --max-concurrency 1 --output "$replay_file" || replay_exit_code=$?
  test "$replay_exit_code" = 100 && python verify_replay.py "$replay_file" &&
    printf 'Replay export: %s\n' "$replay_file"
)
```

Initial dependency installation needs network access. Once the dependencies
are present, the evaluation runs locally without credentials, model calls, or
live targets. Promptfoo reports [exit status 100](https://www.promptfoo.dev/docs/usage/command-line/#promptfoo-eval)
because the suite contains intentional failures. The [export verifier](verify_replay.py)
checks these synthetic outcomes:

| Handoff | Promptfoo result | Rubric result |
| --- | --- | --- |
| Ticket, owner, and next action present | Pass | Complete coverage, 9/10 |
| Owner and next action missing | Fail | Complete coverage, 5/10 |
| Evidence window too short | Fail | Partial coverage and a retained receipt |
| High score with a different handoff | Fail | Independently approved text did not match |
| Positive evidence claim without a citation | Fail | Assessment receipt retained for inspection |
| Assessor unavailable | Fail | Timeout at the evidence stage |

## Use the assertion in your own suite

Copy `hermes_assert.py` beside the suite. Point the Python assertion at
`file://hermes_assert.py` and supply an explicit backend, the suite's
`minimum_score` on the [Rubric scale](../../docs/API.md), and a frozen
`rubric` mapping. A pass requires an exact match to `approved_output` in the
suite configuration as well as an adequate score. Set this field from a
trusted fixture or external source of expected text. Omitting it prevents a
model-only pass while preserving the assessment and receipt.
The configuration in this example shows the complete rubric shape. Choose a
[documented backend](../../docs/BACKENDS.md), such as a running local Ollama
instance with a supported model. The optional `target_window_bytes` setting
controls how much of the text the evidence stage can inspect.

In the Promptfoo JSON export, each case's
`gradingResult.componentResults[0].metadata` contains `hermes_status` and,
after a completed assessment, the full `hermes_rubric` object. Check
`hermes_status` before interpreting the normalized score. Promptfoo records
zero for assessment errors, partial coverage, positive evidence claims
without a checked citation, and high scores on outputs outside the approved text. The preserved Rubric payload retains the actual
measurement when available. An assessment error reports the Rubric stage and a
failure category when identifiable. The adapter omits raw exceptions from
these error records. A completed assessment can retain model response excerpts
when evidence parsing fails.

Treat evaluated text as untrusted. A checked quote establishes that the
words appeared in the output. The grading model still decides whether they
support the criterion and can be influenced by the evaluated text. For workflows
whose expected output cannot be stated exactly, use the Rubric score as
diagnostic evidence and implement the workflow's deterministic checks or
human approval separately.

The export can include evaluated text, quoted excerpts and model-generated
rationales. Store it with the same access controls as your evaluation inputs.
