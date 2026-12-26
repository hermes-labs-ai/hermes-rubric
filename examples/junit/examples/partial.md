# Hermes Rubric assessment

**Why hold a 9/10?** Compare the citation with the
[synthetic dispatch note](../make_fixtures.py#L14-L15).

> **Cited** — Pickup confirmation recorded.
>
> **Outside the inspected text** — The dispatch record has a separate review step.

The [scripted score](../fixtures/partial.json) meets the minimum.
The [example policy](../README.md) also requires complete coverage.
Inspect the whole note before relying on the result.

## Coverage

**Status:** partial
**Strategy:** utf8\-prefix
**Bytes inspected:** 29 / 77
**Sources considered:** 1 / 1
- Evidence inspected only the first 29 UTF\-8 bytes of the loaded target representation \(77 bytes\)\.

Uninspected material is not evidence of an absent feature or defect.

With the [CLI installed](../../../docs/quickstart.md#install), run this in
`examples/junit/fixtures/` to see **29 / 77** in the offline report.

```bash
hermes-rubric render partial.json
```

[Compare with a complete assessment at the same score](../../../docs/quickstart.md#create-a-markdown-report-offline).

## Scores

**Aggregate:** 9.0 / 10.0

The aggregate is a measurement, not a pass/fail verdict.

> The original “Whole document” citation label describes only the excerpt
> supplied to the evidence collector. [Coverage](#coverage) shows how much
> of the dispatch note was inspected.

### Check 1 (check\_1)

**Score:** 9
**Hedged:** no
**Evidence found:** yes
**Rationale:** Scripted fixture score\.
**Evidence driving score:** Pickup confirmation recorded\.
**Evidence summary:** Synthetic pickup confirmation checked\.
- S1:E1 — Whole document: Pickup confirmation recorded\.

### Check 2 (check\_2)

**Score:** 9
**Hedged:** no
**Evidence found:** yes
**Rationale:** Scripted fixture score\.
**Evidence driving score:** Pickup confirmation recorded\.
**Evidence summary:** Synthetic pickup confirmation checked\.
- S1:E1 — Whole document: Pickup confirmation recorded\.

### Check 3 (check\_3)

**Score:** 9
**Hedged:** no
**Evidence found:** yes
**Rationale:** Scripted fixture score\.
**Evidence driving score:** Pickup confirmation recorded\.
**Evidence summary:** Synthetic pickup confirmation checked\.
- S1:E1 — Whole document: Pickup confirmation recorded\.

**Hedge note:** All dimensions had sufficient evidence\.

## Receipt

```json
{
  "backend": "synthetic-junit-control",
  "inputs": {
    "context_hash_sha256": "e3b0c44298fc1c14",
    "context_length_chars": 0,
    "context_path": "<memory>",
    "intent": "Evaluate a synthetic dispatch note.",
    "target_hash_sha256": "74bf100bfe940615",
    "target_length_chars": 77,
    "target_path": "synthetic-dispatch.txt"
  },
  "pipeline": {
    "coverage": {
      "considered_sources": 1,
      "limitations": [
        "Evidence inspected only the first 29 UTF-8 bytes of the loaded target representation (77 bytes)."
      ],
      "status": "partial",
      "strategy": "utf8-prefix",
      "total_bytes": 77,
      "total_sources": 1,
      "visible_bytes": 29
    },
    "hedge_dimensions": [],
    "result_schema_version": "1.0",
    "stage_1_rubric_dimensions": 3,
    "stage_1_rubric_hash_sha256": "3d53049d6e0d35e9335821d4e9d3f2e0a6e3506479505ba2e9f33a523b3a87e5",
    "stage_1_rubric_source": "provided",
    "stage_2_evidence_items": 3,
    "stage_3_scores": 3
  },
  "platform": "macOS-27.2-arm64-arm-64bit-Mach-O",
  "python_version": "3.14.3",
  "receipt_version": "1.1",
  "reproducibility_note": "Records inputs, backend, and rubric_hash. The demonstrated agreement is batch-versus-per-dimension scoring on five fixtures; Stage-1 rubric synthesis is not deterministic. A rubric_hash diff between runs means the measuring stick itself changed — scores are not directly comparable.",
  "timestamp_utc": "2026-12-04T08:25:00.647273+00:00",
  "tool_version": "hermes-rubric 1.2.3"
}
```
