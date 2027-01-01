# Changelog

## [Unreleased]

### Changed

- The `openai` and `openai-sdk` backends now default to `gpt-6-luna` on OpenAI
  endpoints, including regional and Private Link hosts (`gpt-5.6-luna` in the
  UAE region). OpenAI
  [retires `gpt-4o-mini`](https://developers.openai.com/api/docs/deprecations)
  on January 14, 2027. Scores can differ between models, so recheck any
  threshold before relying on it.
- On any other `OPENAI_BASE_URL`, `openai-sdk` keeps `gpt-4o-mini`. If that
  gateway forwards to OpenAI, set `HERMES_RUBRIC_OPENAI_SDK_MODEL=gpt-6-luna`
  before that date and test it through the gateway.
- Requests for `gpt-6-luna` and `gpt-5.6-luna` now send
  `reasoning_effort: "none"` and `max_completion_tokens` on every endpoint,
  instead of `seed` and `max_tokens`. A gateway that does not accept those
  settings can fail. Other models keep their request settings. See
  [OpenAI model selection](docs/BACKENDS.md#openai-model-selection).

### Fixed

- When OpenAI reports that a model is not available, the error names the model
  and the environment variable that selects another one.
- When a malformed `OPENAI_BASE_URL`, proxy address or API key stops an OpenAI
  request, the error names the settings to check instead of repeating the HTTP
  package's message, which could contain a password or the key.

## [1.3.3] - 2026-12-31

### Added

- Select a registered backend by name from the
  [CLI](https://github.com/hermes-labs-ai/hermes-rubric/pull/118).
  Automatic selection still checks Claude Code and local Ollama.
- Verify a saved [MCP study](docs/mcp-behavior.md#verify-a-saved-experiment)
  against its original files. New runs no longer overwrite existing files.

### Changed

- Decide the source class of a quote from the file name. Headings and the
  model's own label no longer count. This can raise or lower a score, because
  documentation alone is limited to 6.

### Fixed

- Apply the no-evidence score cap to unsupported positive claims and
  preserve low-confidence warnings for scores already within range.
- Reject duplicate, blank, and non-string rubric dimension IDs before
  evidence collection.
- Honor the configured UTF-8 context window in the synthesis prompt.
  More of a long context may now reach the selected backend.
- Record unreadable matches in context loader coverage and fix README
  links for readers on PyPI.

- [File-scoped citations](https://github.com/hermes-labs-ai/hermes-rubric/pull/112)
  keep quotes within their source file. A rubric can restrict the source
  classes that a dimension accepts.

- [Evidence collection](docs/ARCHITECTURE.md#evidence-stage) retries malformed
  batches individually. An invalid individual reply stops assessment before
  scoring (CLI exit 3). Partly supported claims and grounded claims with
  missing confidence now receive a low-confidence hedge. The
  [3–7 range](src/hermes_rubric/score.py#L103-L116) can raise a 1 to 3 or lower
  a 9 to 7. If a model claims evidence without an accepted quote, the check
  gets 3 even if the proposed
  score was 0, 1 or 2. Review results that cross a CI threshold in either direction.

- [Scoring](docs/ARCHITECTURE.md#score-stage) now requires integer JSON
  scores from providers. Invalid batches retry per dimension. Invalid
  individual replies fail scoring instead of entering the aggregate.

- [Correct the batch study](experiments/batch-equiv-2026-04-25/RESULTS.md) and
  [repeatability interpretation](evals/repeatability/INTERPRETATION.md).
- [Agreement reports](docs/CLI.md#kappa) can return null for `mean_kappa`.
  Callers should inspect coverage and identity before using the estimate.
- [Aggregation](src/hermes_rubric/score.py) raises `ValueError` for empty,
  ambiguous or incomplete score assignments. An observed zero remains valid.

See the [release notes](RELEASE-NOTES-v1.3.3.md) for what can change a score
and how to compare results before changing a threshold.

## [1.3.2]

### Security

- Use a restricted Claude Code invocation for assessment and availability
  calls. Pass assessment prompts through standard input.
- Bind OpenAI, Gemini, and DashScope REST authorization to the original
  request.
- Build release artifacts in a fresh environment from hash-locked wheels
  and document provider data handling.

## [1.3.1]

### Fixed

- Restore both opt-in Gemini backends with Gemini 3.5 Flash-Lite after Google
  retired their previous default. The `google` extra now installs the maintained
  Google GenAI SDK. [Gemini deprecations](https://ai.google.dev/gemini-api/docs/deprecations)
- Use the published `qwen3.5:9b` Ollama tag by default and reserve the output
  budget for assessment JSON by disabling thinking for Qwen 3.5.
  [Qwen 3.5 tags](https://ollama.com/library/qwen3.5) · [Ollama generate API](https://docs.ollama.com/api/generate)

## [1.3.0] — 2026-12-11

### Added

- Render saved assessment JSON as a local Markdown report with
  `hermes-rubric render`. The report includes coverage, cited scores,
  hedged dimensions, and receipt details ([#59](https://github.com/hermes-labs-ai/hermes-rubric/pull/59)).
- Try the renderer with the saved complete, low-score, and partial-coverage
  controls in the [offline quickstart](docs/quickstart.md#create-a-markdown-report-offline).

### Fixed

- Reject oversized numeric scores as invalid report input
  ([#84](https://github.com/hermes-labs-ai/hermes-rubric/pull/84)).
- Validate stored hedge dimension IDs before using them in the report
  ([#88](https://github.com/hermes-labs-ai/hermes-rubric/pull/88)).

## [copilot-plugin-v1] — 2026-10-20

### Agent plugin

- Release the merged Copilot CLI plugin manifest and on-demand `hermes-rubric`
  skill (#47), including the independent evaluator and coverage guidance (#56).
- The plugin supplies guidance; Python installation and a supported assessment
  backend remain separate. Python package version 1.2.3, scoring, public APIs
  and runtime dependencies are unchanged.
- Refresh the existing SBOM to identify package 1.2.3 and its declared PyYAML
  runtime dependency without asserting a resolved environment.
- Skip PyPI publication for plugin-only release tags. Package releases continue
  to use `v<package-version>` and the existing trusted-publishing workflow.

## [1.2.3] — 2026-09-15

### Fixed

- Stop the published quickstart recipe when `mktemp -d` fails, instead of
  continuing with an empty `$workdir` that made every quoted path expand to
  `/post.md` and `/result.json` (#32). `_documented_argv()` also now screens
  the published shell tokens for leftover variables before substitution, so
  a `--basetemp` containing `$` is not misread as undocumented.

## [1.2.2] — 2026-09-12

### Added

- Add a native OpenAI Agents SDK adapter (`hermes-rubric[openai-agents]`) that
  renders a completed `RunResult` into cited Hermes evidence and grades it
  without re-running the agent or calling a model itself. Tool guardrail
  rejections, SDK-resolved names for hosted tool calls, and reasoning text
  emitted without a summary all reach the rendered run.

### Fixed

- Prevent malformed or incomplete scoring responses from being converted into
  fallback scores that could enter an aggregate. Batch mode retains its
  per-dimension retry before surfacing a score-stage failure.

## [1.2.1] — 2026-09-02

### Added

- Add a native Inspect AI scorer that preserves Hermes evidence, coverage,
  and receipts in Inspect score metadata and supports post-hoc log re-scoring.

## [1.2.0] — 2026-09-02

### Added

- Add `--pin-rubric <path>` for comparable re-grades against an unchanged
  rubric from a prior JSON result, with pin provenance recorded in the receipt.

## [1.1.1] — 2026-08-17 — Apache-2.0 successor release

- Release the portable assessment core under Apache-2.0.

## [1.1.0] — 2026-08-14 — portable assessment core

- Add one-call in-memory and path APIs: `assess`, `assess_path`, and async wrappers.
- Add typed top-level results with stable serialization and result schema `1.0`.
- Support caller-provided frozen rubrics alongside synthesis and artifact classes.
- Report complete/partial evidence coverage, byte/source facts, and limitations.
- Normalize public errors by pipeline stage while preserving exception causes.
- Add caller-policy feedback with quality, evidence, and coverage gap kinds.
- Delegate the CLI to the shared public orchestrator while preserving existing flags,
  exit behavior, and output keys.
- Lead documentation with the agent/application integration path and state the
  current prefix-window limitation explicitly.
- Add release notes, an adapter contract, and a portable agent-output example.

## [1.0.2] — 2026-08-04 — scoring identity and integration clarity

- Pin Stage-3 dimension IDs and names to the synthesized rubric across
  per-dimension, batched, missing-result, and parse-fallback paths.
- Publish dedicated Documentation and Changelog links in package metadata.
- State the backend requirement before the first README command.
- Align quickstart commands and Python imports with the current CLI and API.
- Clarify which paths are local, which cloud backends are optional, and which
  stages remain non-deterministic.
- Remove unsupported recomputation and retired research claims from current
  public documentation.
- Add an OIDC Trusted Publishing workflow for PyPI releases.

## 1.0.1 — 2026-07-26 — correctness patch

- Honor the configured target window throughout both Stage-2 evidence paths
  instead of silently applying a second 6,000-character cap.
- Preserve the caller-bound rubric `target_type` rather than allowing backend
  output to reclassify it.
- Implement `hermes-rubric --version` and derive receipt `tool_version` from
  the same runtime version surface.

## 1.0.0 — 2026-04-28 — first official release

The repo has been public since 2026-04-24 as a 0.9-era preview. v1.0.0 is the first tagged release on PyPI + GitHub Releases, headlined by class-aware rubric templates.

The 0.1.x and 0.2.0 entries below were internal-only iterations toward v1.0.

### What v1.0 includes (vs the 0.9-era preview)

Added `--artifact-class <name>` flag. When set, Stage-1 LLM rubric synthesis is bypassed and a deterministic dim set is loaded from a YAML template. The same input + same class produces the same dim set across runs — addressing the non-determinism observed in v0.1.x where Stage-1 synthesized different dims on every run.

### New classes (4)

- `social-post` — X / Twitter / Bluesky. Voice + platform-fit dominate.
- `show-hn-post` — Hacker News launch posts. Substance + fab-block dominate.
- `linkedin-post` — LinkedIn announcements. Procurement-voice + defensibility dominate.
- `outreach-email` — Cold sales emails. Quote-first opener + voice-match dominate.

Each class template includes 7-9 fixed dimensions with weights and evidence instructions, a class-specific slop-signature list (injected into `llm_fool` dim), and voice priors (injected into `voice_match` dim). `outreach-email` adds `banned_subject_patterns` for the `subject_neutrality` dim.

### CLI

- `--artifact-class` flag added; back-compat preserved (omitted = v0.1 behavior)
- `--intent` and `--context` optional when `--artifact-class` is set

### Internal

- New `hermes_rubric.classes` module
- 9 new tests in `tests/test_classes.py`; full suite 109 passed, 2 skipped
- pyyaml added as runtime dependency

### Why

Observed in v0.1.x: scoring the same artifact 3 times produced 3 different rubric hashes because the LLM invented dims fresh each run. Aggregate scores varied 5.4–6.2 across runs, with no way to compare them dim-by-dim. Class-aware preloading determinizes Stage-1: the dim set comes from YAML, not from the LLM.

### Back-compat

All existing CLI calls work unchanged. Receipts include a new `rubric.rubric_source` field (`"class-template"` when applicable; absent otherwise).

## 0.1.3 — 2026-04-25

- **Refactor:** Bias-compensation preambles (intent-debias, scope-class)
  moved out of `hermes_rubric.preambles` and into the upstream
  `hermes-blind` package (which is the bias-compensation domain).
- New runtime dependency: `hermes-blind>=0.1.1`.
- `hermes_rubric.preambles` is now a thin re-export shim for the
  `hermes_blind.preambles` module. External callers importing from the
  old path keep working for one migration cycle. Will be removed in
  v0.2.0.
- CLI surface is unchanged: `hermes-rubric --scope-class
  {gate-plan,sweep-plan,results-bundle} --intent-debias` parses and
  behaves identically to v0.1.2.
- Behavior byte-identical to v0.1.2 — verified by 6-combo
  frozen-prompt regression test in `tests/test_preambles_shim.py`.
- 73 tests green (was 62 + 11 new shim/byte-identity tests).

## 0.1.2 — 2026-04-25

- `--batch` flag: one LLM call per stage (evidence + score), reducing 2N+1 calls per run to 3
- Prompt-layer isolation via per-`<DIM>` blocks with explicit "score only within your block" invariant
- dim_id-keyed reassembly; rubric dim order re-imposed in `compute_aggregate` regardless of LLM return order
- Auto-fallback to per-dim mode on JSON parse failure or oversize prompt; mode logged in receipt
- All clamps preserved byte-for-byte (hedge [3,7], no-evidence cap 3, self-marketing cap 6); consolidated in `_apply_clamps`
- 8 new tests in `tests/test_batch.py` covering reassembly, missing-dim fallback, parse-failure fallback, clamp suffix preservation, and per-dim-vs-batched golden equivalence on a frozen rubric fixture
- Default behavior byte-identical to 0.1.x; `--batch` is opt-in

## 0.1.0 — 2026-04-23

Initial release.

- Three-stage pipeline: rubric synthesis, evidence collection, scoring
- Auto-backend detection: claude-cli (preferred), ollama-local (fallback)
- Hedge enforcement: low-confidence dimensions clamped to [3,7]; no-evidence dimensions capped at ≤3
- Reproducibility receipt in every output
- 14 tests (5 backends, 3 synthesize, 4 score, 2 adversarial)
- Adversarial tests confirm fluency-vs-substance resistance and no-evidence cap
- Calibration dataset: 15 cases, 5 domains
- META-RUBRIC: 7 dimensions from 24 corpus-derived failure modes
- Applied: 4-paper scoring (langquant, cogito-ergo, 2 Zenodo papers)
- Handbook entry: `evidence-first-rubric-synthesis.md`
