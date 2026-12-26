---
name: hermes-rubric
description: Use when asked to assess a paper, pull request, prompt or agent output with evidence and coverage limits, or to render an existing Hermes Rubric report.
license: MIT
compatibility: Install hermes-rubric with Python 3.10+ (see requires-python in pyproject.toml). New assessments need a configured backend. Rendering saved results works offline.
---

# hermes-rubric

hermes-rubric is evidence-first LLM-as-judge scoring for AI artifacts —
papers, PRs, prompts, cold emails. It synthesizes a rubric (or loads a
deterministic class template), collects quoted-evidence citations, scores
only against that collected evidence, and hedges dimensions where evidence
is thin. Check each dimension against its citations and inspect the coverage
report before interpreting the aggregate.

## Independent native review

For an independent native Codex assessment, read and follow the canonical
[independent evaluator guidance](../../../skills/hermes-rubric/SKILL.md#independent-evaluator-selection).
That manual route does not require a configured Rubric backend or emit package
receipts. The commands below describe package scoring.

## Use it for

- Scoring a single artifact against a synthesized or pinned rubric with
  citation-backed evidence per dimension
- Using a deterministic class template (`--artifact-class`, e.g.
  `outreach-email`, `social-post`, `repo-readme`) instead of LLM-synthesized rubric
  criteria
- Comparing artifact quality across model families with a reproducible,
  evidence-anchored scoring receipt
- Rendering a saved assessment offline with `hermes-rubric render result.json`

## Do not use it for

- A zero-LLM check — package scoring always calls an LLM backend; use lintlang or
  hermeneutic instead for deterministic, LLM-free gates
- Ground-truth fact verification — it scores whether evidence was cited and
  quoted correctly, not whether the underlying claim is objectively true
- Real-time/low-latency gating — rubric synthesis plus evidence collection
  plus scoring is a multi-call pipeline, not a sub-second check

## Quickstart

```bash
pip install hermes-rubric
hermes-rubric --version
```

Or without installing, via [uv](https://docs.astral.sh/uv/):

```bash
uvx hermes-rubric --help
```

Before scoring, review the inputs and the provider's data handling. For a
local assessment with a trusted Ollama service and local model, run

```bash
hermes-rubric --artifact-class outreach-email --target draft.txt --backend ollama-local
```

If `hermes-rubric --help` includes the `backends` command, use
`hermes-rubric backends` to list registered backend names as JSON. This
imports installed plugins, so use a trusted environment. The list shows
registration only. Select a plugin by passing its exact name to `--backend`.
Check [the backend guide](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/docs/BACKENDS.md#choose-an-installed-backend-from-the-cli)
for version support.

## Commands

```
hermes-rubric --target <path> --artifact-class <name>   [--backend <backend>]
hermes-rubric --target <path> --intent "<goal>" --context <path>  [--backend <backend>]
hermes-rubric --target <path> --pin-rubric <path>        [--backend <backend>]
```

## Output shape

- Per-dimension score with quoted evidence and a `file:line` or exact-quote
  anchor for each citation
- Thin-evidence dimensions are hedged rather than scored with false
  confidence
- `--out` writes the structured result to a file for downstream tooling
- `--batch` groups work across dimensions of a single assessment. A directory
  is one target. Run separate assessments for separate results.

## Common gotchas

- `--context` is required unless `--artifact-class` or `--pin-rubric` is set
  — the CLI fails closed rather than guessing a rubric with no grounding.
- Review target and context inputs before choosing a backend. Auto-selection
  tries Claude Code first, which may send excerpts to its configured provider.
  For local-only assessments, explicitly choose `--backend ollama-local` with
  a trusted local service and local model. See the
  [security policy](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/SECURITY.md).
- Package scoring requires a working backend. `claude-cli` needs the Claude CLI
  authenticated in the environment, `ollama-local` needs a local Ollama
  server with a pulled model — an unconfigured backend will hang or fail
  rather than silently degrade.
- `--artifact-class` uses a deterministic template instead of LLM rubric
  synthesis — pick this when you want reproducible criteria across runs.

## More

Full docs, backend list, and artifact-class reference:
https://github.com/hermes-labs-ai/hermes-rubric
