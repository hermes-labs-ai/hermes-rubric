# Install

## Requirements

- Python 3.10+
- For automatic backend selection, use authenticated Claude Code (`claude` CLI)
  or Ollama with a capable model.

## Install from PyPI

These commands use the [published 1.3.3 wheel](https://pypi.org/project/hermes-rubric/1.3.3/#files).

```bash
pip install hermes-rubric==1.3.3
```

## Verify the install

```bash
hermes-rubric --version
# hermes-rubric 1.3.3
```

Verify the origin of the exact release file before installing it. For example,
to check the 1.3.3 wheel:

```bash
uvx --from pypi-attestations==0.0.32 pypi-attestations verify pypi \
  --repository https://github.com/hermes-labs-ai/hermes-rubric \
  pypi:hermes_rubric-1.3.3-py3-none-any.whl
```

The verifier checks the exact file against its PyPI Trusted Publisher
attestation. The repository's CycloneDX SBOM describes its declared
base dependency. Resolve and audit the dependencies in your own environment,
including any extras you install.
[PyPI files](https://pypi.org/project/hermes-rubric/#files) ·
[PyPI attestation verification](https://docs.pypi.org/attestations/consuming-attestations/) ·
[Declared dependency SBOM for 1.3.3](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/sbom.cdx.json)

## Backends

hermes-rubric auto-detects a backend in priority order:

| Priority | Backend | Requirement |
|---|---|---|
| 1 | `claude-cli` | `claude` CLI installed + authenticated |
| 2 | `ollama-local` | Ollama running at `localhost:11434` with a model pulled |

Force a specific backend:

```bash
hermes-rubric --backend ollama-local ...
```

The local backend chooses from its configured fallback list. Pin a backend/model in controlled workflows rather than relying on environmental auto-detection.

## Optional extras

| Extra | Installs | Use |
|---|---|---|
| `openai` | `openai` | `openai-sdk` grading backend |
| `google` | `google-genai` | `google-genai` grading backend |
| `inspect` | `inspect-ai` | Inspect AI scorer (`hermes_rubric.integrations.inspect_ai`) |
| `openai-agents` | `openai-agents` | OpenAI Agents SDK run assessor (`hermes_rubric.integrations.openai_agents`) |

```bash
pip install "hermes-rubric[openai-agents]"
```

The core package imports without any extra installed; see [Adapters](ADAPTERS.md).

## Install from source

```bash
git clone https://github.com/hermes-labs-ai/hermes-rubric
cd hermes-rubric
pip install -e ".[dev]"
pytest
```

## Upgrade

```bash
pip install --upgrade hermes-rubric
```

Version 1.3.3 can score the same files differently from 1.3.2. If you use a
minimum score in CI, [compare first](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.3/RELEASE-NOTES-v1.3.3.md#compare-before-you-change-a-threshold).

## What gets installed

The package installs the `hermes-rubric` CLI and the `hermes_rubric` Python library.
Claude Code uses its configured authentication and can process data remotely.
Explicitly select `ollama-local` with a local model when processing must stay
local. Read the [backend guide](BACKENDS.md) before passing sensitive input.
