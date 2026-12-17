# Hermes Rubric 1.3.1

- Ollama defaults to the published `qwen3.5:9b` tag. Rubric disables thinking
  for Qwen 3.5 so the response budget is available for assessment JSON.
  [Ollama backend fix](https://github.com/hermes-labs-ai/hermes-rubric/pull/94)
- The two opt-in Gemini backends default to `gemini-3.5-flash-lite` following
  the Gemini 2.0 Flash shutdown. The `google` extra installs Google's maintained
  `google-genai` SDK.
  [Gemini backend fix](https://github.com/hermes-labs-ai/hermes-rubric/pull/93)

See the [backend guide](docs/BACKENDS.md) for model overrides, dependencies,
and automatic selection.
