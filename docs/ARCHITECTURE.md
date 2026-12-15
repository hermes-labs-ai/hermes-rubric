# Architecture

Hermes measures and explains. Adapters apply caller policy. Runtimes act.

```text
runtime output -> thin adapter -> Hermes core -> evidence + score + feedback
                         ^                         |
                         |------ caller policy ---|
```

This boundary lets the same measuring instrument, evidence semantics, coverage report, and receipt travel across runtimes without making a framework part of the core.

## Public transaction

`assess()` and `assess_path()` own the canonical pipeline:

```text
explicit input
    -> select or synthesize rubric
    -> collect and validate cited evidence
    -> score only against accepted evidence
    -> aggregate + coverage + receipt
    -> AssessmentResult
```

The CLI is a compatibility adapter over `assess_path()`. Runtime integrations should call public APIs only; they should not reproduce this orchestration.

## Rubric stage

One measuring-stick source is active for a transaction:

- synthesis from intent and context;
- a deterministic bundled artifact class; or
- a caller-provided frozen rubric.

Synthesized rubrics are LLM-driven and may differ across runs. A receipt hashes the effective rubric, but a hash makes change visible—it does not make different rubrics comparable.

## Evidence stage

For every dimension, Hermes asks the backend to cite observable material. The runtime validates citation IDs and exact quoted text before accepting them. Source classes distinguish code, tests, configuration, README prose, documentation, and other material.

The loader records where each file body starts and ends. Directory headers
and truncation notices stay outside citable sections. A directory citation
includes a relative path, and references in multi-file targets are scoped to
their file. Treat section IDs as opaque and local to an assessment.

The [source classifier](../src/hermes_rubric/evidence.py) uses a standalone
file’s resolved name and immediate parent. For directories it uses the
resolved root name and each relative member path. Assess the directory if
a higher-level folder distinguishes test fixtures from implementation files.
This excludes enclosing checkout paths from the source classification.
For `assess`, the caller supplies the logical name. Headings and model labels
cannot assign authority. Unrecognized names, including unnamed
text and standalone Markdown posts, receive `other`. A logical name is a
caller assertion. A source class describes a file role and cannot establish
that code executed or that a quote supports a particular claim.

Return one JSON object per dimension or an array for a batch. A Markdown
code fence is optional. Extra prose, duplicate fields and non-finite numbers
fail decoding. Each object requires a boolean `evidence_found`. When present,
`hedge` must be a boolean, `confidence` must be `low`, `medium` or `high`, and
`evidence_summary` must be text. Citations are objects in an array. Supply
`quote` and `evidence_id` as strings so the collector can verify them.

A malformed batch retries individually. An invalid individual reply stops
the assessment at the evidence stage (CLI exit 3). A valid positive claim
with absent, null, empty or entirely unsupported citations still receives
the no-evidence cap. A grounded claim without confidence receives a low
confidence rating. If only some citations pass, the scorer sees the
verified quotes with a low-confidence hedge and a neutral summary.

A single-dimension request owns its dimension ID. A batch must return each
requested ID exactly once. Duplicate or missing IDs trigger the existing
individual retry path for that stage, which can increase backend calls.

Version 1.1 retains the UTF-8-safe prefix strategy. It does not add chunked retrieval. `CoverageReport` prevents a hidden tail or directory exclusion from silently becoming negative evidence.

### When a dimension needs a particular kind of evidence

In a caller-provided or pinned rubric, add `"allowed_source_classes": ["test"]`
to a dimension that requires citations from test files. For example, the
[Tested behavior dimension](../tests/fixtures/frozen_rubric.json) asks for
test files. A README statement about type checking cannot satisfy that
requirement. Leave the documentation dimension unrestricted.

The field takes a nonempty list of any of `code`, `test`, `config`, `doc`,
`readme`, and `other`. The collector sees each file’s assigned class outside
the citable text. The scorer receives only matching citations and a neutral
summary. Each restricted dimension gets its own scoring call even in batch
mode, so another dimension’s citations cannot enter that prompt. Unrestricted
dimensions can still share a scoring call. This can increase provider calls.
When filtering removes some citations, the remaining evidence
receives low confidence and the scoring hedge applies. If none qualify,
the result reports an evidence gap. Partial coverage still calls for wider
inspection. This restriction changes the rubric hash. Synthesized rubrics
cannot introduce it, and omitting the field preserves ordinary scoring.

Use trusted file names. A source match alone cannot verify that a test ran
or asserted the behavior in question. See the [paired controls](../tests/test_source_replay.py).

## Score stage

The scorer receives the rubric and accepted evidence. Its
[response contract](../src/hermes_rubric/score.py) requires an integer
JSON token from 0 through 10. A proposal such as `8` is valid. The scorer
rejects `"8"`, `8.0`, fractions, booleans and out-of-range values before
applying any evidence limits. This check applies to provider replies.
It leaves weighted averages and historical reports unchanged.

Return a single JSON object or a batch array. A surrounding Markdown code
fence is allowed. Extra prose, duplicate JSON fields and non-finite numbers
are rejected. When present, `score_rationale` and `evidence_drove_score`
must be strings and `hedge_applied` must be a boolean.

A malformed batch triggers a fresh call for each affected dimension. If
an individual reply fails validation, the assessment fails at the score
stage. The [CLI regression](../tests/test_cli_score_response.py) checks
exit status 4 and preservation of an existing output file.

The following limits apply to valid proposals.

- low-confidence evidence clamps a dimension to the hedge range;
- no accepted evidence caps the score;
- README- or documentation-only support receives lower authority than code or test evidence;
- rubric dimension identity wins over provider output drift.

The aggregate is a weighted summary, not a default verdict.

## Result and receipt

`AssessmentResult` types the stable top-level surface while retaining the established nested dictionaries for backwards compatibility. It serializes to the same legacy JSON keys plus `schema_version` and `coverage`.

The receipt records input hashes, backend, rubric hash/source, schema version, and coverage facts. It makes a run inspectable. It does not prove provider determinism, full visibility, or correctness of the assessed artifact.

Alongside the existing text hash, `receipt.inputs.source_layout_sha256`
binds the effective source name, ordered file spans and loaded text. Recompute
it with `LoadedInput.source_layout_sha256()` on the same input and window.
Identical text can have different file boundaries when a file contains
literal separator lines. Older receipts lack this layout check.

## Feedback boundary

`result.feedback(policy)` classifies the next problem as:

- a quality gap supported by inspected evidence;
- an evidence gap caused by missing or hedged support; or
- a coverage gap caused by incomplete visibility.

Only caller policy supplies a minimum score. Hermes produces instructions but never decides to pass, retries an agent, or mutates runtime state.

## Adapter rules

An adapter:

1. passes runtime output and context to the public API;
2. chooses explicit policy, retry limits, timeouts, and fail-open/fail-closed behavior;
3. translates `AssessmentError.stage` without parsing raw provider text;
4. records runtime-specific attempt metadata outside the core result;
5. never duplicates evidence or scoring logic.

See [ADAPTERS.md](ADAPTERS.md).
