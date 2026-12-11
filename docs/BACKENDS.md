# Backends

Seven built-in backends are available. Automatic selection checks only Claude Code, then local Ollama; cloud backends are explicit opt-ins through `--backend <name>`.

## Built-in matrix

| Backend | Requires | Notes |
|---|---|---|
| `claude-cli` | Claude Code installed (`claude --print`) | First automatic candidate. |
| `ollama-local` | Ollama running locally (default `qwen3.5:9b`) | Zero cost, offline. Fallback chain: `gemma3:12b` → `gemma3:4b` → `mistral:7b` → `qwen3.5:4b`. |
| `dashscope-qwen` | `DASHSCOPE_API_KEY` | Alibaba Cloud Qwen. |
| `google-gemini` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | REST. |
| `openai` | `OPENAI_API_KEY` | REST, no SDK dep. |
| `openai-sdk` | `OPENAI_API_KEY` + `pip install hermes-rubric[openai]` | Uses official SDK. |
| `google-genai` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` + `pip install hermes-rubric[google]` | Uses google-genai SDK. |

## Selection

If `--backend` is not specified, hermes-rubric auto-detects in priority order:

1. `claude-cli` when authenticated `claude --print ping` succeeds
2. `ollama-local` when `http://localhost:11434/api/tags` is reachable

Force one with `--backend claude-cli` (or any other name from the matrix above).

Ollama requests set `think: false` for Qwen 3.5 models to leave the output
budget available for assessment JSON. [Ollama generate API](https://docs.ollama.com/api/generate)
· [Qwen 3.5 tags](https://ollama.com/library/qwen3.5)

## OpenAI model selection

The `openai` and `openai-sdk` backends default to `gpt-6-luna`. OpenAI lists it
as the replacement for GPT-4o mini, which shuts down on January 14, 2027.
Both backends use Chat Completions with `reasoning_effort: "none"`,
`temperature: 0` and `max_completion_tokens` for GPT-6 Luna.
See the [OpenAI deprecation schedule](https://developers.openai.com/api/docs/deprecations)
and [deployment checklist](https://developers.openai.com/api/docs/guides/deployment-checklist).

Set `HERMES_RUBRIC_OPENAI_MODEL` for the REST backend or
`HERMES_RUBRIC_OPENAI_SDK_MODEL` for the SDK backend to pin a model. Existing
overrides other than `gpt-6-luna` keep the legacy Chat Completions request
settings. An override pointing to a retired model needs to be removed or
updated. To keep scores comparable, record the evaluator model and check the
replacement against representative cases before relying on existing thresholds.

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

Runtime-registered names do not extend the CLI's fixed `--backend` choices.

## Distributing as a plugin package

Ship a third-party package via the `hermes_rubric.backends` entry-point group:

```toml
# pyproject.toml of your plugin package
[project.entry-points."hermes_rubric.backends"]
my-backend = "my_pkg.backend:MyBackend"
```

Users `pip install` your package, and hermes-rubric discovers it on first call.

## Reference implementation

See `src/hermes_rubric/backends.py` for the source-of-truth implementations of all seven built-in backends. Each is ~30-60 lines.

## Choosing for your use case

- **CI / local development:** use an explicitly configured backend available in that environment
- **Cross-backend agreement check:** run with two backends, use `hermes-rubric kappa` to measure
- **Production:** choose explicitly based on your own latency, privacy, availability, and provider-cost requirements
- **Historical comparison context:** see the bounded report linked from [`BENCHMARKS.md`](BENCHMARKS.md)
