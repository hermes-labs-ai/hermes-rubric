# Backends

Automatic selection checks Claude Code, then local Ollama. Claude Code may
process assessment data through its configured remote provider. To choose a
backend yourself, use `--backend <name>` or the Python API's `backend` argument.
See the [security policy](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/SECURITY.md)
for the data and plugin trust boundaries.

## Built-in matrix

| Backend | Requires | Notes |
|---|---|---|
| `claude-cli` | Authenticated Claude Code with the flags below | First automatic candidate. Uses the configured Claude Code provider. |
| `ollama-local` | Ollama running locally (default `qwen3.5:9b`) | Offline with a local model and offline Ollama configuration. Fallback chain: `gemma3:12b` → `gemma3:4b` → `mistral:7b` → `qwen3.5:4b`. |
| `dashscope-qwen` | `DASHSCOPE_API_KEY` | Alibaba Cloud Qwen. |
| `google-gemini` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | REST. |
| `openai` | `OPENAI_API_KEY` | REST, no SDK dep. |
| `openai-sdk` | `OPENAI_API_KEY` + `pip install hermes-rubric[openai]` | Uses official SDK. |
| `google-genai` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` + `pip install hermes-rubric[google]` | Uses google-genai SDK. |

## Selection

If `--backend` is not specified, hermes-rubric auto-detects in priority order:

1. `claude-cli` when its authenticated `claude --print` probe succeeds
2. `ollama-local` when `http://localhost:11434/api/tags` is reachable

Force one with `--backend claude-cli` (or any other name from the matrix above).

Claude Code receives prompts on standard input and uses its configured provider
and authentication. Both availability and assessment calls pass `--tools ""`,
`--disallowed-tools "*"`, `--strict-mcp-config`, `--disable-slash-commands`, and
`--no-session-persistence`. With `ANTHROPIC_API_KEY` set, Rubric also requests
`--bare`. Contextual runs can still inherit configuration and hooks. Managed
MCP follows the organization's policy.

The availability probe uses Claude Code's default model. Assessment calls use
the Rubric model, configurable via `HERMES_RUBRIC_CLAUDE_MODEL`. If your Claude
Code version lacks these flags, upgrade it or explicitly choose another backend.
[Claude Code CLI reference](https://code.claude.com/docs/en/cli-reference)

Ollama requests set `think: false` for Qwen 3.5 models to leave the output
budget available for assessment JSON. [Ollama generate API](https://docs.ollama.com/api/generate)
· [Qwen 3.5 tags](https://ollama.com/library/qwen3.5)

## OpenAI model selection

The `openai` and `openai-sdk` backends default to `gpt-6-luna` on OpenAI
endpoints. OpenAI lists it as the replacement for GPT-4o mini, which shuts down
on January 14, 2027. See the
[OpenAI deprecation schedule](https://developers.openai.com/api/docs/deprecations)
and [deployment checklist](https://developers.openai.com/api/docs/guides/deployment-checklist).

Set `HERMES_RUBRIC_OPENAI_MODEL` for the REST backend or
`HERMES_RUBRIC_OPENAI_SDK_MODEL` for the SDK backend to pin a model.

Both backends use Chat Completions. The request settings follow the model, on
every endpoint. `gpt-6-luna` and `gpt-5.6-luna` get `reasoning_effort: "none"`,
`temperature: 0` and `max_completion_tokens`. Every other model name gets
`temperature: 0`, `seed: 42` and `max_tokens`. That includes prefixed names such
as `openai/gpt-6-luna`.

The REST backend always calls `api.openai.com`. The SDK backend honors
`OPENAI_BASE_URL` and picks its default from the host:

| HTTPS host | Default model |
| --- | --- |
| `api.openai.com` and hosts ending in `.api.openai.com`, including [regional](https://developers.openai.com/api/docs/guides/data-residency#api-endpoint-tool-and-model-support) and [Private Link](https://developers.openai.com/api/docs/guides/private-link) hosts | `gpt-6-luna` |
| `ae.api.openai.com`, where OpenAI lists GPT-5.6 Luna for UAE regional processing | `gpt-5.6-luna` |
| Any other host | `gpt-4o-mini` |

If another host forwards to OpenAI, set
`HERMES_RUBRIC_OPENAI_SDK_MODEL=gpt-6-luna` before January 14, 2027 and test it
through that gateway. The gateway must accept the settings above. If it does
not, use the `openai` backend, which calls OpenAI directly.

If the provider answers `model_not_found`, the assessment stops with an error
that names the model and the variable to set. Hermes Rubric does not switch to
another model on its own.

Scores can differ between models. To keep them comparable, record the evaluator
model and check the replacement against representative cases before relying on
existing thresholds.

## Gemini backend defaults

Both Gemini backends default to `gemini-3.5-flash-lite`. Google shut down
`gemini-2.0-flash` and documents Flash-Lite for document extraction and
structured JSON. [Gemini deprecations](https://ai.google.dev/gemini-api/docs/deprecations)
· [Flash-Lite migration guide](https://ai.google.dev/gemini-api/docs/whats-new-gemini-3.6#migrate-to-gemini-3-5-flash-lite)

Set `HERMES_RUBRIC_GEMINI_MODEL` for `google-gemini` or
`HERMES_RUBRIC_GOOGLE_GENAI_MODEL` for `google-genai` to select a different
model. Flash-Lite uses its provider-default sampling and minimal thinking.
Record the selected model alongside the backend when comparing assessments.
[Gemini thinking levels](https://ai.google.dev/gemini-api/docs/thinking#thinking-levels)

For the SDK backend, install or upgrade the Google extra with
`pip install --upgrade 'hermes-rubric[google]'`. It now installs the
maintained `google-genai` SDK.
[Google SDK migration guide](https://ai.google.dev/gemini-api/docs/migrate)

## Independent review and native Codex

Evaluator independence is a workflow property: the evaluator must not have
produced the assessed work. It does not require a particular provider. A fresh
Codex agent can perform an independent rubric-structured assessment using
explicit criteria, cited evidence, and scores, as described in the
[Hermes Rubric skill](../skills/hermes-rubric/SKILL.md#independent-evaluator-selection).

Native Codex is not a built-in backend or a `--backend codex` option. A manual
assessment does not emit a package result or receipt. For package-generated
results, use a supported backend or register an adapter through the protocol
below. Always report the actual evaluator/backend identity; external ceremony
attestations keep their own verification requirements.

## Plugin protocol

Backends conform to a single `BackendProtocol`:

```python
from typing import Protocol

class BackendProtocol(Protocol):
    name: str
    def call(self, prompt: str, max_tokens: int = 2048) -> str: ...
    def model_id(self) -> str: ...
    def availability(self) -> bool: ...
```

## Registering a backend at runtime

```python
from hermes_rubric.backends import register

class MyBackend:
    name = "my-backend"
    def call(self, prompt, max_tokens=2048):
        # invoke your model, return string
        ...
    def model_id(self):
        return "my-provider/my-model"
    def availability(self):
        # return True if your backend is configured
        ...

register(MyBackend())
```

After `register()`, call it through the Python API:

```python
from hermes_rubric import backends

result = backends.call("Score this artifact", backend="my-backend")
```

Registration lasts for the current Python process. A separate CLI process
needs the adapter installed as a plugin in its own environment.

## Distributing as a plugin package

Ship a third-party package via the `hermes_rubric.backends` entry-point group:

```toml
# pyproject.toml of your plugin package
[project.entry-points."hermes_rubric.backends"]
my-backend = "my_pkg.backend:MyBackend"
```

Users `pip install` your package, and Hermes Rubric imports the entry point when
it first looks up or lists backends, including built-in backends. Install backend
plugins only from sources you trust.

### Choose an installed backend from the CLI

Use Hermes Rubric 1.3.3 or later. The [1.3.2 CLI](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.2/src/hermes_rubric/cli.py)
restricts `--backend` to built-ins. To check which interface you have, look for
`backends` under **Other commands** in `hermes-rubric --help`.

Install only trusted plugins. Listing names imports the installed entry
points and can run their initialization code. Use the same Python environment
for the CLI and your plugin. To list names without an assessment, run

```bash
hermes-rubric backends
```

The JSON array contains registered names in sorted order. Check stderr for
plugin loading warnings. A name means the backend registered successfully.
The command does not probe credentials, model availability or connectivity.

After reviewing the inputs and the plugin's data handling, select its
registered `name` exactly as listed. For example, with the adapter above
installed as a plugin and `my-backend` in the array, run

```bash
hermes-rubric --backend my-backend --target README.md --artifact-class repo-readme
```

The command writes one assessment to stdout. Check `receipt.backend` in the
result. An unknown name stops scoring before the target is read. Omitting
`--backend` preserves the automatic selection order. Installing a plugin
does not add it to that order.

The installed command and `python -m hermes_rubric.cli` reserve stdout for
JSON and route backend diagnostics to stderr. Reinstall after updating an
editable checkout to refresh the console entry point. For Python integrations,
prefer `assess` or `assess_path`. An embedded `cli.main()` leaves process
streams alone. Pass `result_stream=io.StringIO()` to capture listing or
assessment JSON separately from plugin output.

## Reference implementation

See `src/hermes_rubric/backends.py` for the source-of-truth implementations of all seven built-in backends. Each is ~30-60 lines.

## Choosing for your use case

- **CI / local development:** use an explicitly configured backend available in that environment
- **Cross-backend agreement check:** run with two backends, use `hermes-rubric kappa` to measure
- **Production:** choose explicitly based on your own latency, privacy, availability, and provider-cost requirements
- **Historical comparison context:** see the bounded report linked from [`BENCHMARKS.md`](BENCHMARKS.md)
