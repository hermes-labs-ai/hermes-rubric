# Hermes Rubric results as JUnit XML

`export_junit.py` converts trusted assessment JSON from [Hermes Rubric 1.3.3](../../RELEASE-NOTES-v1.3.3.md), [1.3.2](../../RELEASE-NOTES-v1.3.2.md), [1.3.1](../../RELEASE-NOTES-v1.3.1.md), [1.3.0](https://pypi.org/project/hermes-rubric/1.3.0/), or [1.2.3](https://pypi.org/project/hermes-rubric/1.2.3/) to a JUnit report using [Python 3.10 or later](../../pyproject.toml#L12). Each case needs a caller-selected stable ID. The policy requires an explicit minimum score, complete coverage and citations for each dimension. The transport consists of two artifacts. Retain or publish the unchanged native assessment JSON alongside the XML in a restricted artifact location. Give authorized consumers access to both artifacts under the same CI run or another durable artifact key. XML alone cannot reconstruct the result schema, full coverage report, or receipt. The XML contains policy outcomes and source byte digests, with no quotes, draft text, source paths or backend diagnostics. Use the digest as a lookup key to join a test result to its original assessment. It does not authenticate the producer.

| Assessment under the example policy | JUnit representation | Job exit when present |
| --- | --- | --- |
| Complete, cited, and meets the minimum | Passing case | 0 if every case passes |
| Complete and cited, below the minimum | `failure` | 1 |
| Partial coverage or missing citations | `skipped` with the reason the result is held | 1 |
| Missing, malformed, or inconsistent transport input | `error` | 2 |

An error takes precedence when a batch contains several outcomes. Assessment inputs must be regular files. The exporter replaces the destination atomically after it writes the complete report. Have the CI job propagate the exporter exit code and upload the JUnit report even when the job fails. The JUnit reader displays the report. The exporter’s exit code controls the job decision. [GitLab unit test reports](https://docs.gitlab.com/ci/testing/unit_test_reports/)

## Use the GitHub Action

The composite action runs the same exporter on saved assessments. It requires
Bash and Python 3.10 or later. The [Linux smoke test](../../.github/workflows/ci.yml)
pairs assessments generated from the 1.3.0 PyPI wheel with a frozen 1.2.3 assessment.
The package job also checks an assessment generated from the wheel built in CI.
The exporter uses only the Python standard library. This step uses a path in a
checkout of this repository and sets the policy minimum explicitly.

```yaml
- name: Gate saved assessments
  uses: ./.github/actions/assessment-gate
  with:
    minimum-score: "8"
    report-path: ${{ runner.temp }}/rubric-junit.xml
    cases: |
      release=artifacts/release-assessment.json
      fallback=artifacts/fallback-assessment.json
```

In another repository, point `uses` to
`hermes-labs-ai/hermes-rubric/.github/actions/assessment-gate` at a reviewed full
commit SHA. Keep the assessment-producing steps in your own workflow and resolve
case paths from the checked-out workspace. Use a fresh report path so a failed
invocation cannot leave you with a report from an earlier run. Configure any
report upload to run even when the gate fails, and keep the native assessments
in the restricted artifact location described above.

## Replay

Run from this directory and use a writable scratch destination for the report.

```sh
python3 export_junit.py --minimum-score 8 --output "$HERMES_JUNIT_SCRATCH/junit.xml" \
  complete=fixtures/complete.json below=fixtures/below.json \
  partial=fixtures/partial.json citation-gap=fixtures/citation-gap.json \
  unavailable=fixtures/unavailable.json malformed=fixtures/malformed.json
```

This deliberately exits 2. The report shows one pass, one failure, two errors and two held cases. The unavailable control represents a producer exception that left no assessment file. The partial case has a native aggregate of 9 and visibility of 29 of 77 bytes. The malformed case is a hand-authored transport control. The other four input files come from the released 1.2.3 `assess` API, using a frozen rubric and scripted responses. The script tests report handling with controlled inputs and provides no evidence of model judgement or production release readiness. [Frozen assessment fixtures](fixtures/)

Run the standard-library tests with `PYTHONDONTWRITEBYTECODE=1 HERMES_JUNIT_SCRATCH=/path/to/scratch python3 -m unittest -v test_export_junit`. The tests exercise threshold equality, low score, high score with partial coverage, missing citations, malformed or missing input, altered coverage or rubric hash, nonfinite scores, duplicate case IDs and input/output aliases. The tests also verify that error reports omit assessment text and local input paths. Controls include conflicting counters in both copies of a supposedly complete receipt, plus a native complete directory report with unknown byte totals and matching source counts. Test Reporter’s pinned GitHub Actions JUnit parser read the [mixed report](examples/mixed.xml) as one pass, three failures and two skipped cases. This parser groups the two XML errors with failures. The exporter still exits 2 when an assessment is unavailable or invalid. [Test Reporter Java JUnit parser](https://github.com/dorny/test-reporter/blob/a43b3a5f7366b97d083190328d2c652e1a8b6aa2/src/parsers/java-junit/java-junit-parser.ts)

To generate native fixtures, install the [1.3.3 wheel built from this checkout](../../.github/workflows/ci.yml) in an isolated environment, then run `python3 make_fixtures.py "$HERMES_JUNIT_SCRATCH/fixtures"` with that environment’s Python. Use `hermes-rubric==1.2.3` to replay the frozen fixtures' producer version. The destination must be new or empty. The regular fixtures use the installed assessment stages with a scripted transport. Their three synthetic dimensions cover verifying the pickup outcome ([FM-17](../../calibration/failure-mode-taxonomy.md#fm-17-missing-post-conditions)), limiting claims to pickup ([FM-22](../../calibration/failure-mode-taxonomy.md#fm-22-evidence-scope-creep)), and citing a basis for confidence ([FM-15](../../calibration/failure-mode-taxonomy.md#fm-15-silent-confidence-on-thin-evidence)). The unknown-byte control also substitutes the directory loader to represent an unavailable file size. Receipts carry environment metadata and timestamps, so independently generated assessments can have different byte digests.

The adapter requires assessment schema `1.0`, receipt schema `1.1`, and a supported producer version. It also checks dimension completeness, citation structure, coverage agreement, the rubric hash, and aggregate consistency. [Transport validation](export_junit.py)

For [1.3.3](../../RELEASE-NOTES-v1.3.3.md), each dimension needs an integer score and a positive finite weight. The exporter rescales extreme weights to match the [native calculation](../../src/hermes_rubric/score.py). For earlier supported versions it retains the original arithmetic and accepts zero weights and fractional scores. An omitted weight defaults to 1. The weighted average is rounded to one decimal place.

Run the example on artifacts from a trusted producer. An unsigned receipt and its digest do not establish authenticity, and an evaluation score alone does not establish that an artifact is correct.
