# Hermes Rubric assessment

## Coverage

**Status:** complete
**Strategy:** utf8\-prefix
**Bytes inspected:** 122 / 122
**Sources considered:** 1 / 1

## Scores

**Aggregate:** 5.5 / 10.0

The aggregate is a measurement, not a pass/fail verdict.

### Specificity of File Reference (dim\_1)

**Score:** 6
**Hedged:** no
**Evidence found:** yes
**Rationale:** The text explicitly names 'auth/session\.py' as the location of the change, fully satisfying the requirement for an exact filename rather than a vague description\. \[Score capped at 6: all citations are README/doc \(self\-marketing\); no code/test evidence\.\]
**Evidence driving score:** "The text explicitly names 'auth/session\.py' as the location of the change"
**Evidence summary:** The text explicitly names 'auth/session\.py' as the location of the change, satisfying the specificity requirement\.
- S1:E1 — Whole document: The change is in auth/session\.py\.

### Evidence of Behavioral Change (dim\_2)

**Score:** 10
**Hedged:** no
**Evidence found:** yes
**Rationale:** The report explicitly confirms a behavioral change using precise quantitative data \(30 minutes vs\. 5 minutes\) rather than vague qualifiers, meeting the criteria for an exemplary score\.
**Evidence driving score:** "Sessions now last 30 minutes instead of 5\.", \[S1:E1 — Whole document\]
**Evidence summary:** The report explicitly states the behavioral change in session duration, providing precise numbers \(30 minutes vs 5 minutes\) rather than qualitative terms\.
- S1:E1 — Whole document: Sessions now last 30 minutes instead of 5\.

### Exact Test Command Provided (dim\_3)

**Score:** 3
**Hedged:** yes
**Evidence found:** no
**Rationale:** The score is 3 because the evidence explicitly states that no verbatim terminal commands are included in the target content, despite mentions of tests passing\. The hedge 'True' confirms low\-confidence evidence regarding the absence of these commands, restricting the score to the \[3, 7\] range\.
**Evidence driving score:** The target content describes a fix and mentions that tests passed, but no verbatim terminal commands \(e\.g\., 'curl', shell login\) are included to reproduce or verify the change\.
**Evidence summary:** The target content describes a fix and mentions that tests passed, but no verbatim terminal commands \(e\.g\., 'curl', shell login\) are included to reproduce or verify the change\.

### Exact Test Output Provided (dim\_4)

**Score:** 3
**Hedged:** yes
**Evidence found:** no
**Rationale:** Evidence confirms only the generic claim 'All tests passed' exists without observable terminal logs or specific output text to verify success, preventing an exemplary score\. The low confidence in this evidence and the explicit hedge regarding its reliability further constrain the score within the mid\-range\. \[Score capped at 3: no evidence found\.\]
**Evidence driving score:** "The statement 'All tests passed' is a generic claim without observable terminal logs or specific test output text to prove success\.", \[S1:E1 — Whole document\]
**Evidence summary:** The statement 'All tests passed' is a generic claim without observable terminal logs or specific test output text to prove success\.
- S1:E1 — Whole document: All tests passed\.

### Claim\-Evidence Mapping (dim\_5)

**Score:** 3
**Hedged:** yes
**Evidence found:** no
**Rationale:** The evidence explicitly states that 'no actual code blocks, test assertions, or observable output details are present to support the claims,' which means there is a complete lack of supporting data for any distinct claim\. Consequently, no mapping exists between claims and evidence\. \[Score clamped to \[3,7\] due to low\-confidence evidence\.\]
**Evidence driving score:** no actual code blocks, test assertions, or observable output details are present
**Evidence summary:** The text contains a claim about file changes and test results, but no actual code blocks, test assertions, or observable output details are present to support the claims; only self\-described references exist\.

### Test Status Clarity (dim\_6)

**Score:** 6
**Hedged:** no
**Evidence found:** yes
**Rationale:** The text explicitly states 'All tests passed', which unambiguously confirms the test result as passing without any hedging\. \[Score capped at 6: all citations are README/doc \(self\-marketing\); no code/test evidence\.\]
**Evidence driving score:** 'All tests passed\.' \[S1:E1 — Whole document\]
**Evidence summary:** The text explicitly states 'All tests passed', unambiguously confirming the test result\.
- S1:E1 — Whole document: All tests passed\.

**Hedge note:** 3 dimension\(s\) had thin evidence — scores for these are less reliable: Exact Test Command Provided, Exact Test Output Provided, Claim\-Evidence Mapping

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
      "dim_3",
      "dim_4",
      "dim_5"
    ],
    "result_schema_version": "1.0",
    "stage_1_rubric_dimensions": 6,
    "stage_1_rubric_hash_sha256": "f12096dcdb7a71b23611e0613534f29cea8c7d820c0b58953e12b3bbc0d31ec1",
    "stage_1_rubric_source": "synthesized",
    "stage_2_evidence_items": 6,
    "stage_3_scores": 6
  },
  "platform": "macOS-27.2.1-arm64-arm-64bit",
  "python_version": "3.12.13",
  "receipt_version": "1.1",
  "reproducibility_note": "Records inputs, backend, and rubric_hash. The demonstrated agreement is batch-versus-per-dimension scoring on five fixtures; Stage-1 rubric synthesis is not deterministic. A rubric_hash diff between runs means the measuring stick itself changed — scores are not directly comparable.",
  "timestamp_utc": "2026-12-31T18:58:48.866339+00:00",
  "tool_version": "hermes-rubric 1.3.2"
}
```
