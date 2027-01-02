# Hermes Rubric

**See what evidence your LLM judge found for each score.**

Hermes Rubric scores an answer or a file against a list of checks. For each check, the judge first looks for a quote in the text, and Rubric drops any quote that isn't there. If no quote is left for a check, that check can't score above 3 out of 10.

## One report, scored

> I fixed the login timeout. Sessions now last 30 minutes instead of 5.
> The change is in auth/session.py. All tests passed.

The task also asked for the exact test command and what it printed. With Rubric 1.3.2, a local model wrote six checks and scored the report **5.5 out of 10**:

| Check | Score | Quote from the report |
| --- | --- | --- |
| Evidence of Behavioral Change | 10 | "Sessions now last 30 minutes instead of 5." |
| Specificity of File Reference | 6 | "The change is in auth/session.py." |
| Test Status Clarity | 6 | "All tests passed." |
| Exact Test Command Provided | 3 | None |
| Exact Test Output Provided | 3 | "All tests passed." Not accepted as test output |
| Claim-Evidence Mapping | 3 | None |

We made up this report, and no test ran. **Rubric shows what a report contains, not whether it is true.** [See the full result and the files](https://github.com/hermes-labs-ai/hermes-rubric/tree/main/examples/cited-report/).

## Try it without a model

You need Python 3.10 or later, but no Ollama, model download or API key. 

```bash
python -m venv .venv
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install hermes-rubric==1.3.3
```

Copy the [First Python Assessment](#first-python-assessment) script into `first-assessment.py`, then run `python first-assessment.py` .

The model replies in this script are written in advance, so its scores show how Rubric works. They are not a model's judgment.

## Try it with an Ollama model

You need Python 3.10 or later. For this example:

1. Install and start [Ollama](https://ollama.com/download). Leave it running on its default port, 11434.
2. Run `ollama pull qwen3.5:9b`. The [download](https://ollama.com/library/qwen3.5:9b) is 6.6 or 7.6 GB, depending on the build Ollama picks.
3. Save [report.md](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/examples/cited-report/report.md) and [task.md](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/examples/cited-report/task.md) in the folder where you'll run the commands.

```bash
pip install hermes-rubric
hermes-rubric --target report.md --context task.md \
  --intent "Check that each claim in the report is backed by evidence." \
  --backend ollama-local --out result.json
hermes-rubric render result.json --out result.md
```

`report.md` is the text to score. `task.md` says what was asked for. To see how it works without a model, [run the scripted example](#first-python-assessment).

**Scores can change between runs.** We scored this report twice and got 5.5, then 4.7. The model wrote different checks each time. In the second run only, it also labeled "Sessions now last 30 minutes instead of 5." as documentation, which 1.3.2 limits to 6. Version 1.3.3 goes by the file name instead, so [the same replies would score higher](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/examples/cited-report/README.md#what-133-changes). `--pin-rubric result.json` reuses the earlier checks, but the scores can still move.

[![PyPI](https://img.shields.io/pypi/v/hermes-rubric)](https://pypi.org/project/hermes-rubric/)
[![Python](https://img.shields.io/pypi/pyversions/hermes-rubric)](https://pypi.org/project/hermes-rubric/)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/LICENSE)
[![CI](https://github.com/hermes-labs-ai/hermes-rubric/actions/workflows/ci.yml/badge.svg)](https://github.com/hermes-labs-ai/hermes-rubric/actions/workflows/ci.yml)

[Product page](https://hermes-labs.ai/hermes-rubric) · [Sponsor on GitHub](https://github.com/sponsors/hermes-labs-ai?metadata_source=hermes-rubric-readme) · [CI with JUnit](https://github.com/hermes-labs-ai/hermes-rubric/tree/main/examples/junit/)

## Score or rescore with Inspect AI

[Inspect AI’s extensions gallery](https://inspect.aisi.org.uk/extensions/) lists
Hermes Rubric under Analysis for [scoring](https://github.com/UKGovernmentBEIS/inspect_ai/pull/5265)
and [rescoring](https://github.com/UKGovernmentBEIS/inspect_ai/pull/7217).
Add the [native scorer](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/ADAPTERS.md#inspect-ai-scorer) to a task or grade
saved answers without rerunning the agent.

For a trusted log and a [configured Ollama grader](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/quickstart.md#pick-a-backend-explicitly),
write the new scores to a fresh file. Inspect can also load provider settings
and model roles from the log.

```bash
pip install "hermes-rubric[inspect]"
inspect score run.eval --output-file graded.eval --action overwrite \
  --scorer hermes_rubric/hermes_rubric_scorer \
  -S backend=ollama-local -S intent="Check each claim against the evidence."
```

Each successful score records citations and how much of the answer Rubric
inspected in `Score.metadata["hermes_rubric"]`. Did every planned sample
receive a score? [Eval Coverage Check](https://github.com/hermes-labs-ai/eval-coverage-check)
can [audit the scored log locally](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/ADAPTERS.md#check-coverage-after-scoring)
against a roster frozen before the evaluation. It runs independently of Rubric.

## Agent skills and backends

Install the `hermes-rubric` skill for GitHub Copilot CLI from the
[Hermes Labs marketplace](https://github.com/hermes-labs-ai/plugins):

```bash
copilot plugin marketplace add hermes-labs-ai/plugins
copilot plugin install hermes-rubric@hermes-labs-copilot
copilot skill list
```

If you previously installed Rubric directly from this repository, check
`copilot plugin list --json`. A Rubric row with an empty `marketplace` is
the direct install. Remove that copy with `copilot plugin uninstall hermes-rubric`
so Copilot loads the marketplace skill. See the [current skill guidance](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/skills/hermes-rubric/SKILL.md)
in this repository.

The plugin supplies guidance, not the Python package or a scoring backend.
Install the CLI package above and configure one of the documented backends
before asking Copilot to run an assessment. Copilot's own model is not used as
an implicit Hermes Rubric backend.

For completed OpenAI Agents SDK runs, use the optional [OpenAI Agents adapter](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/ADAPTERS.md#openai-agents-sdk-adapter).

Automatic selection tries Claude Code first, then local Ollama. Claude Code can
send evaluation data to its configured provider. Select `ollama-local` explicitly
to use your local Ollama service. DashScope, Gemini, OpenAI and plugin backends
require explicit selection. See [Backends](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/BACKENDS.md) and
the [security policy](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/SECURITY.md).

## First Python assessment

An agent says all tests passed but leaves out the command it ran. Save this
block as a Python file and run it to see how Rubric reports the gap. It needs
only the base package, with no API key or model. The replies a model would
normally give are scripted, so the scores are not a model's judgment.

```python
import json

from hermes_rubric import FeedbackPolicy, assess
from hermes_rubric.backends import register

agent_output = "I fixed the login timeout. All tests passed."
task_context = "Report the fix, the test result and the exact test command."

# Three checks, each with the quote the scripted backend will return.
quotes = {
    "Names the fix": "I fixed the login timeout.",
    "Reports the test result": "All tests passed.",
    "Shows the test command": None,
}
rubric = {
    "rubric_intent": task_context,
    "dimensions": [
        {"id": check, "name": check, "description": check,
         "evidence_instructions": "Quote the agent output."}
        for check in quotes
    ],
}

# Scripted replies in call order: evidence for each check, then a 9 for each.
evidence = [
    {"dim_id": check, "evidence_found": bool(quote),
     "confidence": "high" if quote else "low",
     "citations": [{"evidence_id": "S1:E1", "quote": quote}] if quote else []}
    for check, quote in quotes.items()
]
replies = iter(evidence + [{"score": 9}] * len(quotes))

class Replay:
    name = "readme-replay"
    def call(self, prompt, max_tokens):
        return json.dumps(next(replies))
    def model_id(self):
        return "scripted"
    def availability(self):
        return True

register(Replay(), replace=True)

result = assess(
    target=agent_output,
    intent="Answer accurately and support material claims with checkable evidence.",
    context=task_context,
    target_type="agent-output",
    rubric=rubric,
    backend="readme-replay",
)

coverage = result.coverage
print("aggregate:", result.aggregate)
print(f"coverage: {coverage.status} ({coverage.visible_bytes}/{coverage.total_bytes} bytes)")
print(result.feedback(FeedbackPolicy(minimum_score=7)).to_prompt())
```

Expected output:

```text
aggregate: 7.0
coverage: complete (44/44 bytes)
Revise or re-check the artifact using this Hermes assessment feedback.
Preserve claims and sections that are already supported.
Supported strengths to preserve:
- Names the fix (9/10)
- Reports the test result (9/10)
Findings:
- [evidence_gap] Shows the test command: Accepted evidence is missing for this dimension. Next action: Provide checkable evidence or inspect this dimension manually.
Treat coverage gaps as requests to inspect more material, not as proof that the artifact is defective.
```

The script gives every check a 9. Rubric lowers the test command check to 3
because it has no accepted quote, which brings the average to 7.0.

`complete` means the whole report was available for inspection, so the command
was not lost to a size limit. It does not mean the claims are true. Rubric did
not run any tests. If you see `partial`, read `result.coverage.limitations` and
inspect the rest before treating evidence as missing.

The replay cannot judge new text. To assess your own output, change
`agent_output` and `task_context`, remove `rubric=rubric` and set `backend` to
one you have [configured](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/BACKENDS.md).
Rubric then writes the checks from `intent` and `context`. See the
[local Ollama version](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/quickstart.md#assess-in-memory).
To use `backend="openai-sdk"`, which sends your text to OpenAI, set
`OPENAI_API_KEY` and install the extra:

```bash
pip install "hermes-rubric[openai]"
```

The same `assess()` call can sit inside LangChain, the OpenAI Agents SDK, Semantic Kernel, PydanticAI, a bespoke loop, a notebook, CI, or a plain Python service. Those frameworks are not core dependencies, and Hermes does not run an agent loop for you.

## One transaction, three evidence-first stages

Hermes keeps the measuring process separate from runtime policy:

1. Synthesize a task-specific rubric, load a bundled deterministic template, or accept a caller-provided frozen rubric.
2. Collect and validate citations for each dimension.
3. Score only against accepted evidence, applying the existing hedge, no-evidence, and source-authority clamps.

Provider failures and malformed scoring responses do not become fallback scores
or enter an aggregate. Batch mode retries a malformed or incomplete score
response per dimension; if a retry still fails, `assess` raises
`AssessmentError` with `stage == "score"`.

The returned `AssessmentResult` has attribute access plus `to_dict()` and `to_json()`. Its JSON preserves the established CLI keys and adds a versioned schema and coverage report.

```python
payload = result.to_dict()

assert payload["schema_version"] == "1.0"
print(payload["evidence_citations"])
print(payload["per_dim_scores"])
print(payload["receipt"])
```

The aggregate is a signal, not a verdict.

Use Hermes Rubric 1.3.0 or later to render a saved result for human review.
Rendering uses the saved assessment and runs without a backend:

```bash
hermes-rubric render assessment.json --out assessment.md
# Or read JSON from stdin:
cat assessment.json | hermes-rubric render -
```

The Markdown report preserves coverage limitations, scores, hedges, evidence
citations and the original receipt. Missing legacy coverage is labeled unknown.
Python callers can use `from hermes_rubric.report import render_markdown` with an
`AssessmentResult` or its dictionary. JSON remains the machine-readable source.

## Choose the measuring stick

Synthesize from intent and context when the criteria should be task-specific:

```python
result = assess(
    target=answer,
    intent="Evaluate whether this answer is accurate and well-supported.",
    context="The answer must distinguish observation from inference.",
    target_type="agent-output",
)
```

Reuse a frozen rubric when runs must share the same dimensions:

```python
import json
from hermes_rubric import assess

with open("rubric.json") as handle:
    frozen_rubric = json.load(handle)

result = assess(target=answer, rubric=frozen_rubric)
```

Use a bundled deterministic artifact class for common publishing surfaces:

```python
result = assess(target=readme_text, artifact_class="repo-readme")
```

Bundled classes are `social-post`, `show-hn-post`, `linkedin-post`, `outreach-email`, and `repo-readme`.

## Coverage is part of the result

Version 1.1 uses the existing UTF-8-safe prefix strategy for evidence collection. The default target window is 8,000 bytes. Hermes reports `coverage.status` as `complete` or `partial`, includes visible and total byte facts when they are knowable, discloses directory source limits, and lists plain-language limitations.

```python
if result.coverage.status == "partial":
    for limitation in result.coverage.limitations:
        print(limitation)
```

A high score can still need a second look. In the scripted
[9/10 report](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/examples/junit/examples/partial.md),
all the evidence collector saw was "Pickup confirmation recorded." The next line
of the synthetic note mentions a separate review. The score meets the example's
minimum, but the example also requires full coverage, so it is on hold. You set
the policy. [Compare coverage offline](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/quickstart.md#create-a-markdown-report-offline)
without a model or API key.

`partial` means relevant material may not have been inspected. It must not be translated into “the evidence is absent.” Full chunked retrieval is a later engine capability, not a v1.1 claim.

## Feedback without hidden policy

Hermes distinguishes three next-step types:

- `quality_gap`: inspected evidence supports a score below a threshold you supplied.
- `evidence_gap`: accepted evidence is absent or hedged.
- `coverage_gap`: the relevant material may not have been inspected.

No pass/fail threshold is built in. `FeedbackPolicy(minimum_score=...)` is caller policy, and `to_prompt()` only creates deterministic instructions—it never mutates a runtime or retries an agent. A coverage-only gap asks for wider inspection, not an automatic rewrite.

## File and CLI workflows

Use `assess_path()` for a file or directory:

```python
from hermes_rubric import assess_path

result = assess_path(
    "paper.md",
    intent="Evaluate publication readiness.",
    context_path="STYLE-GUIDE.md",
    target_type="paper",
)
```

The CLI is the equivalent file and automation surface:

```bash
hermes-rubric \
  --intent "Evaluate publication readiness" \
  --context STYLE-GUIDE.md \
  --target paper.md \
  --out result.json
```

Existing flags, output keys, and stage exit codes remain available. See the full [CLI reference](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/CLI.md).

Async wrappers keep synchronous providers off the event loop:

```python
from hermes_rubric import assess_async

result = await assess_async(answer, rubric=frozen_rubric)
```

They use `asyncio.to_thread`; cancellation cannot interrupt a provider call already running in its worker thread.

## When to use Hermes

Use it when:

- an agent or application needs cited, inspectable assessment rather than a raw judge score;
- weak or missing evidence must remain visible;
- the same assessment contract should work across different runtimes;
- receipts and frozen rubrics matter for reviewing repeated runs.

Use a deterministic validator instead when the rule can be expressed exactly. Do not use Hermes as proof of factual truth, as a compliance certification, or as an automatic release decision. If the artifact is longer than the inspected window, review coverage before acting on missing evidence.

To grade again with the same checks, pass `--pin-rubric prior-result.json`.
Compare scores only when the Rubric version, backend and model are the same.

## Evaluation and deployment engineering

For evaluation or deployment engineering around a specific application, contact [roli@hermes-labs.ai](mailto:roli@hermes-labs.ai).

## Documentation

- [Quickstart](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/quickstart.md)
- [Python API](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/API.md)
- [Architecture and product boundary](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/ARCHITECTURE.md)
- [Adapter contract](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/ADAPTERS.md)
- [Backends](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/BACKENDS.md)
- [CLI](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/CLI.md)
- [Benchmarks and evidence limits](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/BENCHMARKS.md)
- [v1.3.3 release notes](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/RELEASE-NOTES-v1.3.3.md)
- [v1.3.2 release notes](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.2/RELEASE-NOTES-v1.3.2.md)
- [v1.3.1 release notes](https://github.com/hermes-labs-ai/hermes-rubric/releases/tag/v1.3.1)
- [v1.3.0 release notes](https://github.com/hermes-labs-ai/hermes-rubric/releases/tag/v1.3.0)
- [v1.2.3 release notes](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.2.3/RELEASE-NOTES-v1.2.3.md)
- [v1.2.2 release notes](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.2.2/RELEASE-NOTES-v1.2.2.md)
- [v1.2.1 release notes](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.2.1/RELEASE-NOTES-v1.2.1.md)
- [v1.1.1 release notes](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.1.1/RELEASE-NOTES-v1.1.1.md)
- [v1.1.0 release notes](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.1.0/RELEASE-NOTES-v1.1.0.md)

## Integration examples

[Measure MCP behavior](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/mcp-behavior.md) with captured calls, blind tool choices and paired no-tool controls. [Verify a sample study offline](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/mcp-behavior.md#verify-a-sample-study-offline) with just Python.

- [Grade support handoffs in Promptfoo](https://github.com/hermes-labs-ai/hermes-rubric/tree/bb130a817304ada582088273c96e926a5080468c/examples/promptfoo/)
- [Export assessment results as JUnit XML for CI](https://github.com/hermes-labs-ai/hermes-rubric/tree/main/examples/junit/)
- [Collect assessment evidence from selected OpenTelemetry spans](https://github.com/hermes-labs-ai/hermes-rubric/tree/bb130a817304ada582088273c96e926a5080468c/examples/opentelemetry/)
- [Verify assessment receipts between GitLab jobs](https://github.com/hermes-labs-ai/hermes-rubric/tree/9ddf7afa5fb2b706c42ffb21c2558d7e2856a8ed/examples/gitlab/)
- [Review saved Harbor benchmark trials](https://github.com/hermes-labs-ai/hermes-rubric/tree/main/examples/harbor/)
- [Keep Hermes assessment evidence in MLflow traces](https://github.com/hermes-labs-ai/hermes-rubric/tree/main/examples/mlflow/)
- [Replay saved responses with Microsoft Agent Framework](https://github.com/hermes-labs-ai/hermes-rubric/tree/main/examples/agent_framework/) ([run in Colab](https://colab.research.google.com/github/hermes-labs-ai/hermes-rubric/blob/main/examples/agent_framework/agent_framework_replay.ipynb))

## Contributing

```bash
git clone https://github.com/hermes-labs-ai/hermes-rubric
cd hermes-rubric
pip install -e ".[dev]"
pytest
```

The adversarial tests in `tests/test_adversarial.py` are release gates. See [CONTRIBUTING.md](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/CONTRIBUTING.md).

## About

Hermes Rubric is developed by [Hermes Labs](https://hermes-labs.ai), an
independent AI research and agentic infrastructure company building the
reliability layer for autonomous systems.

## License

Copyright 2026 Hermes Labs. Licensed under Apache-2.0. See [LICENSE](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/LICENSE).
