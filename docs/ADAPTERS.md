# Adapter contract

Hermes is framework-neutral. An adapter should be thin enough that the same assessment transaction can be used from any runtime.

## Responsibilities

The adapter owns:

- extracting the runtime output and relevant task context;
- choosing a frozen rubric, artifact class, or synthesis inputs;
- setting backend, byte budgets, timeouts, and cancellation behavior;
- applying caller policy such as advisory feedback, bounded revision, human review, or a tripwire;
- choosing fail-open or fail-closed behavior;
- enforcing attempt limits and recording runtime/attempt metadata.

Hermes owns:

- rubric selection and validation;
- cited evidence collection and citation validation;
- scoring clamps and aggregation;
- coverage, normalized stage errors, and the core receipt;
- deterministic feedback classification and prompt rendering.

## Minimal shape

```python
from hermes_rubric import AssessmentError, FeedbackPolicy, assess


def evaluate_runtime_output(output: str, task_context: str):
    try:
        result = assess(
            output,
            intent="Evaluate accuracy and support for material claims.",
            context=task_context,
            target_type="agent-output",
        )
    except AssessmentError as error:
        return {"status": "needs_runtime_policy", "stage": error.stage}

    feedback = result.feedback(FeedbackPolicy(minimum_score=7))
    return {"assessment": result.to_dict(), "feedback": feedback.to_dict()}
```

This function deliberately does not retry or mutate an agent. A runtime-specific layer may do so with an explicit attempt limit.

## Invariants

- Import only documented public names from `hermes_rubric`.
- Do not convert `coverage_gap` into an artifact defect.
- Do not add a hidden global pass threshold.
- Preserve `schema_version`, coverage, and the receipt when transporting results.
- Do not promise cancellation of a synchronous provider already running in `assess_async()`.

Framework integrations remain optional extras over this stable contract. The
Inspect AI scorer and the OpenAI Agents SDK adapter below are the bundled
adapters; Hermes does not claim bundled LangChain, Semantic Kernel, or
PydanticAI adapters.

## Inspect AI scorer

Install the optional scorer integration:

```bash
pip install "hermes-rubric[inspect]"
```

Scoring also needs a model backend. The install above provides the Inspect
adapter. Before running the example, start Ollama and install a supported
model from the [backend setup guide](quickstart.md#pick-a-backend-explicitly),
or choose another configured backend explicitly.

Inspect registers it as `hermes_rubric/hermes_rubric_scorer`, so it can score
new tasks or re-score an existing eval log without changing the evaluated
agent:

```bash
inspect score run.eval --output-file graded.eval --action overwrite \
  --scorer hermes_rubric/hermes_rubric_scorer \
  -S backend=ollama-local \
  -S intent="Assess whether the answer is accurate and evidence-supported."
```

Use a fresh output path. This replaces the scores in the new copy and leaves
`run.eval` intact. Re-score only logs you trust. `-S backend=ollama-local` selects the Hermes
grader. Inspect separately loads the model and model roles recorded in the log,
which may require provider packages or credentials. To change those settings,
see `--model` and `--model-role` in the
[Inspect score reference](https://inspect.aisi.org.uk/reference/inspect_score.html).

The Hermes grader needs structured JSON from its model. If the grader reports
`Could not extract valid JSON` while using Ollama, choose another configured
grader with `-S backend=...`. See the
[built-in backend matrix](BACKENDS.md#built-in-matrix) for alternatives and
their prerequisites.

From Python, use the same scorer in a task:

```python
from hermes_rubric.integrations.inspect_ai import hermes_rubric_scorer

scorer = hermes_rubric_scorer(
    rubric=frozen_rubric,
    backend="openai-sdk",
)
```

The numeric `Score.value` uses [Rubric’s 0–10 aggregate scale](../src/hermes_rubric/integrations/inspect_ai.py). The full
assessment—including citations, coverage facts, and receipt—is stored under
`Score.metadata["hermes_rubric"]`. The adapter does not define a pass
threshold or retry the evaluated agent. Assessment errors fail scoring by
default; `fail_on_error=False` records a visible unscored sample instead.

### Check coverage after scoring

Rubric’s evidence coverage describes how much of an answer the grader saw.
To check which samples received scores, freeze a separate `planned.json` from
the intended dataset selection and epochs **before evaluation**. Keep each
ID’s original type. For example, this plan includes a text ID and an integer ID.

```json
[{"id": "case-a", "epoch": 1}, {"id": 7, "epoch": 1}]
```

Install [Eval Coverage Check](https://github.com/hermes-labs-ai/eval-coverage-check)
with its `inspect` extra in a separate environment. Check the
[supported Inspect versions](https://github.com/hermes-labs-ai/eval-coverage-check#readme)
before running the evaluation. The checker supports a narrower range of logs
than Rubric can score. Use the exact scorer key from the output file above.

```bash
eval-coverage-check inspect graded.eval planned.json hermes_rubric_scorer
```

| Receipt state | What happened |
| --- | --- |
| `scored` | Rubric returned a numeric score without a sample error. |
| `explicit_unscored` | The scorer explicitly abstained, for example after a grader failure with `fail_on_error=False`. |
| `no_scorer_result` | The record exists but lacks this scorer’s result. |
| `missing_record` | No record matched the planned ID and epoch. |

Sample errors are counted separately. Read the mean and standard error from
Inspect. A low score still counts toward coverage. The checker’s paired
comparison requires C/I labels and cannot compare Rubric’s numeric aggregates.

For the original `audit.py` reader and its separate report format, see the
[Inspect AI log coverage guide](https://hermes-labs.ai/research/inspect-ai-score-missing-samples).

### Did the same cases get scored?

In the [offline Inspect demo](https://github.com/hermes-labs-ai/eval-coverage-check/blob/f34fcb9407cff2ea24daa9a2ce8b355ca28d2d4b/examples/inspect.md#reproduce-locally),
both runs score one of two cases with Rubric. Can you compare those grades?
Run this from the demo repository root after creating the logs. The
[example](https://github.com/hermes-labs-ai/eval-coverage-check/blob/f34fcb9407cff2ea24daa9a2ce8b355ca28d2d4b/examples/inspect_demo.py)
uses a scripted grader that fails on one answer.

```python
from collections import Counter

from eval_coverage_check import check_pair

report = check_pair(
    "demo/before.eval", "demo/after.eval", "demo/planned.json", "hermes_rubric_scorer"
)
counts = Counter((row["before"], row["after"]) for row in report["details"])
for (before, after), count in sorted(counts.items()):
    print(f"{before} -> {after} = {count}")
```

```text
explicit_unscored -> scored = 1
scored -> explicit_unscored = 1
```

No case has a grade in both runs. Each row in `details` matches a planned
sample ID and epoch. Keep those rows private. The code prints only counts
by state. The pair receipt still withholds both cases from the C/I comparison.
Even a `scored -> scored` row tells you only that both grades exist.

For a missing grade, [check the scorer metadata and file selection](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/SUPPORT.md#an-inspect-run-finished-with-a-missing-grade).

## OpenAI Agents SDK adapter

Install the optional adapter:

```bash
pip install "hermes-rubric[openai-agents]"
```

The adapter grades a completed `RunResult` (or a finished
`RunResultStreaming`) from `Runner.run`, `Runner.run_sync`, or
`Runner.run_streamed`. It reads the run only: it never re-runs the agent,
never calls a model itself, and the module imports without the SDK, so
recorded runs and test stand-ins that expose the same attributes grade
through the same path.

```python
from agents import Agent, Runner
from hermes_rubric.integrations.openai_agents import assess_run_async

run = await Runner.run(agent, "What is the weather in Lisbon?")
result = await assess_run_async(
    run,
    intent="Answer accurately and ground every claim in the tool results.",
    backend="ollama-local",
)
print(result.aggregate, result.coverage.status)
```

`assess_run(run, ...)` is the synchronous form. Both accept exactly one of
`intent`, `rubric`, or `artifact_class`, plus `backend`, `target_type`
(default `agent-output`), `include_trace`, `extra_context`, and any further
`assess()` keyword such as `target_window_bytes` or `batch`.

`render_run(run)` returns the exact text Hermes will see, as a `RunEvidence`
with `target`, `context`, and `metadata`:

- **target** opens with the final output (structured outputs are rendered as
  sorted compact JSON), then a numbered chronological trace of messages, tool
  calls with arguments, tool results, handoffs, and reasoning (the summary
  when the model emitted one, otherwise the reasoning text).
  Putting the final output first keeps it inside the inspected window when a
  long trace follows; check `coverage.status` before treating an uncited
  trace line as absent.
- **context** carries the task input, each participating agent with its
  instructions, a run summary, guardrail tripwires, and `extra_context`.
  Tripwires cover input and output guardrails plus tool guardrails that
  rejected content or raised.
- **metadata** records the final agent, agents in order, item and model
  response counts, tool-call and handoff counts, guardrail tripwires, and
  token usage when the SDK reports it. Transport it beside `result.to_dict()`;
  it is not part of the Hermes receipt.

The receipt names the target `openai-agents:run` and the context
`openai-agents:task`. The adapter defines no pass threshold and does not
retry or mutate the agent; assessment errors propagate with their stage.

The bundled tests drive a real `Runner.run` through the SDK's
`agents.testing.ScriptedModel`, so the adapter is exercised against genuine
run items without a model or API key.

## Promptfoo assertion example

The [Promptfoo example](../examples/promptfoo/) scores text outputs against a
frozen rubric and puts the complete Hermes assessment in the native JSON
export. Run the synthetic replay to see how a below-threshold result, partial
coverage, and an assessment error appear in the host.
