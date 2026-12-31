# Hermes Rubric assessment

## Coverage

**Status:** complete
**Strategy:** utf8\-prefix
**Bytes inspected:** 122 / 122
**Sources considered:** 1 / 1

## Scores

**Aggregate:** 4.7 / 10.0

The aggregate is a measurement, not a pass/fail verdict.

### Specific File Identification (dim\_1)

**Score:** 6
**Hedged:** no
**Evidence found:** yes
**Rationale:** The report explicitly names 'auth/session\.py' as the specific file modified to fix the login timeout, meeting the criteria for exemplary identification\. \[Score capped at 6: all citations are README/doc \(self\-marketing\); no code/test evidence\.\]
**Evidence driving score:** "The change is in auth/session\.py\. All tests passed\." \[S1:E1 — Whole document\]
**Evidence summary:** The text explicitly identifies 'auth/session\.py' as the file containing the modification to fix the login timeout\.
- S1:E1 — Whole document: The change is in auth/session\.py\. All tests passed\.

### Precise Change Description (dim\_2)

**Score:** 6
**Hedged:** no
**Evidence found:** yes
**Rationale:** The report explicitly identifies the altered parameter as 'session duration', specifies the exact values \(changed from 5 minutes to 30 minutes\), and references the modified file location \('auth/session\.py'\)\. This fully satisfies the requirement for precise change description\. \[Score capped at 6: all citations are README/doc \(self\-marketing\); no code/test evidence\.\]
**Evidence driving score:** "Sessions now last 30 minutes instead of 5\. The change is in auth/session\.py\."
**Evidence summary:** The report explicitly specifies the altered parameter \(session duration\) and its new value \(30 minutes\) compared to the previous logic \(5 minutes\), while referencing the modified file\.
- S1:E1 — Whole document: Sessions now last 30 minutes instead of 5\. The change is in auth/session\.py\.

### Before/After State Definition (dim\_3)

**Score:** 6
**Hedged:** no
**Evidence found:** yes
**Rationale:** The report explicitly contrasts the previous timeout duration of 5 minutes with the new duration of 30 minutes, clearly defining both states to demonstrate the fix\. \[Score capped at 6: all citations are README/doc \(self\-marketing\); no code/test evidence\.\]
**Evidence driving score:** "Sessions now last 30 minutes instead of 5\."
**Evidence summary:** The text explicitly contrasts the previous timeout duration \(5 minutes\) with the new duration \(30 minutes\), clearly defining the before and after states of the fix\.
- S1:E1 — Whole document: Sessions now last 30 minutes instead of 5\.

### Exact Command Provision (dim\_4)

**Score:** 3
**Hedged:** yes
**Evidence found:** no
**Rationale:** The provided evidence explicitly states that no verbatim command text containing verification keywords was found in the content\. Consequently, the requirement to include the exact command used to verify the fix is not met\.
**Evidence driving score:** No verbatim command text containing 'run', 'test', or 'execute' followed by specific syntax was found in the provided content\.
**Evidence summary:** No verbatim command text containing 'run', 'test', or 'execute' followed by specific syntax was found in the provided content\.

### Observable Test Output (dim\_5)

**Score:** 4
**Hedged:** yes
**Evidence found:** yes
**Rationale:** The report claims 'All tests passed' \(S1:E1\) but fails to provide any specific log snippet or command output showing the actual result\.
**Evidence driving score:** "All tests passed\."
**Evidence summary:** The section claims tests passed, but lacks a specific log snippet or command output showing the actual test result\.
- S1:E1 — Whole document: All tests passed\.

### Claim\-Proof Correspondence (dim\_6)

**Score:** 3
**Hedged:** yes
**Evidence found:** no
**Rationale:** The claim that 'All tests passed' is unverified by the provided evidence, which explicitly states no test output was found\. Consequently, the claim lacks direct support\.
**Evidence driving score:** No test output or direct evidence showing 'All tests passed' in dim\_5 was found within the provided target content; the claim is an unverified assertion\.
**Evidence summary:** No test output or direct evidence showing 'All tests passed' in dim\_5 was found within the provided target content; the claim is an unverified assertion\.

**Hedge note:** 3 dimension\(s\) had thin evidence — scores for these are less reliable: Exact Command Provision, Observable Test Output, Claim\-Proof Correspondence

## Receipt

```json
{
  "backend": "ollama-local",
  "inputs": {
    "context_hash_sha256": "f5473e1d030a4c5a",
    "context_length_chars": 133,
    "context_path": "task.md",
    "intent": "Check that each claim in the report is backed by evidence.",
    "target_hash_sha256": "8c7e6b205e3b1d47",
    "target_length_chars": 122,
    "target_path": "report.md"
  },
  "pipeline": {
    "coverage": {
      "considered_sources": 1,
      "limitations": [],
      "status": "complete",
      "strategy": "utf8-prefix",
      "total_bytes": 122,
      "total_sources": 1,
      "visible_bytes": 122
    },
    "hedge_dimensions": [
      "dim_4",
      "dim_5",
      "dim_6"
    ],
    "result_schema_version": "1.0",
    "stage_1_rubric_dimensions": 6,
    "stage_1_rubric_hash_sha256": "c4512d05d079b0dca2c3f9fdc04dd07d36d81275c3ab4214f68b7a718534d24f",
    "stage_1_rubric_source": "synthesized",
    "stage_2_evidence_items": 6,
    "stage_3_scores": 6
  },
  "platform": "macOS-27.2.1-arm64-arm-64bit",
  "python_version": "3.12.13",
  "receipt_version": "1.1",
  "reproducibility_note": "Records inputs, backend, and rubric_hash. The demonstrated agreement is batch-versus-per-dimension scoring on five fixtures; Stage-1 rubric synthesis is not deterministic. A rubric_hash diff between runs means the measuring stick itself changed — scores are not directly comparable.",
  "timestamp_utc": "2026-12-31T19:03:31.217554+00:00",
  "tool_version": "hermes-rubric 1.3.2"
}
```
