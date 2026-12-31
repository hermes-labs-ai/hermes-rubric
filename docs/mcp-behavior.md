# Measuring MCP behavior

Use this experimental, offline instrument to investigate a regression or test whether agents can tell adjacent tools apart. It runs on saved synthetic traces. It never launches a server or executes a model's proposed calls. Results have their own schema, separate from the main assessment API. There is no composite quality score.

## Verify a sample study offline

From the root of this checkout, run the [verifier](../src/hermes_rubric/mcp_blind.py)
with [Python 3.10 or later](../pyproject.toml). This example needs no package
installation, API key or MCP server.

```sh
python3 -I -S src/hermes_rubric/mcp_blind.py verify \
  --traces examples/mcp/traces.json --suite examples/mcp/suite.json --seed 42 \
  --packets examples/mcp/study/packets.json --key examples/mcp/study/key.json \
  --choices examples/mcp/study/choices.json --followups examples/mcp/study/followups.json \
  --answers examples/mcp/study/answers.json --report examples/mcp/study/paired.json \
  --expect-sha256 9614bf180b85465b3d79c508e5d56a43c2a6821eeaa321cccf40744fb3490c8b
```

Look for `"status": "verified"` and a `run_sha256` matching the value above.
The [saved study](../examples/mcp/study/) uses the
[1.3.2 CLI](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.2/src/hermes_rubric/mcp_blind.py)
for preparation, replay and grading. The choices and answers are scripted.
They demonstrate how to check the files and say nothing about model performance.

In the [follow-ups](../examples/mcp/study/followups.json), only the temperature
call returns a reading. The [answers](../examples/mcp/study/answers.json)
give 17 with that result and guess 18 without it. Both wind questions get
`null`. The [report](../examples/mcp/study/paired.json) therefore records
one improvement and a separate abstention on the wind control.

What if the [key](../examples/mcp/study/key.json) said 18? Grading again
would count the same answers as a harm. The [regression test](../tests/test_mcp_study.py)
shows why verification still rejects that new report even without the digest.
The key disagrees with the [original suite](../examples/mcp/suite.json).

Only this synthetic example makes the key public. For your own study, keep
the key private and save the digest independently of the files you will check.

## Run a deterministic check

From a source checkout with the project installed, try the [captured format example](../examples/mcp/traces.json) and its [independent expectations](../examples/mcp/oracles.json). The example is constructed test data.

```sh
python -m hermes_rubric.mcp_behavior examples/mcp/traces.json examples/mcp/oracles.json
```

For a real study, record tool definitions including input schemas from tools/list and the raw JSON-RPC reply to each controlled tools/call. Record the server version, transport, protocol, revision, environment, fixtures and timing boundary with the observations. Use a throwaway store, synthetic inputs and a reviewed allowlist. Capture first-run and steady-state latency separately. Exclude credentials and private records. Treat returned text as untrusted data. Record a missing result as null or an object with collector_error. Only use a complete catalog when testing discovery.

Freeze an oracle before the comparison. Bind each expectation to server, version, task, tool and exact JSON arguments. For repeated runs use separate input files. Each assertion starts at the result object, or at the error object for an expected rpc_error code. A path contains object keys and zero-based array indices. Use equals for exact JSON or contains and excludes for case-sensitive text. Missing paths fail both text tests. For a rejection control, forbidden is a synthetic marker known to be present in the input or protected fixture. Confirm the positive control can actually retrieve the fixture. The marker check only covers literal disclosure in that response.

The report records hashes of canonical JSON, coverage counts and per-case observations. Compare with the original traces and oracles using the server, version and task key. A null value means unmeasured. A well-formed report can contain failed checks. The command fails for invalid inputs. Decide release thresholds outside the instrument.

## Check which results the client actually validates

A successful SDK call can hide a missing or malformed result. Before treating a client transcript as evidence of server quality, vary the position of a tool in a paginated catalog. Keep the response fixed across discovery steps.

[Python replay](../examples/mcp/pages.py) and [TypeScript SDK replay](../examples/mcp/pages.mjs) reuse the temperature reading and humidity tool from the trace above. Each adds an output schema requiring a numeric `celsius` field. Text stays the same while structured content contains a number, is absent, or contains a string. Both scripts substitute replies at the SDK request boundary. They exercise the real client cache and validation logic without testing transport or server conformance.

Run from the checkout with Node.js, npm and uv. Installation needs network access. The replays use no credentials or live services.

```sh
(
  replay=$(mktemp -d) || exit 1
  printf 'SDK files will be saved in %s\n' "$replay"
  cp examples/mcp/pages.py examples/mcp/pages.mjs examples/mcp/traces.json "$replay/" || exit 1
  cd "$replay" || exit 1
  npm install --prefix "$replay" --ignore-scripts --no-audit --no-fund @modelcontextprotocol/sdk@1.32.2 &&
  node pages.mjs &&
  uv run --no-project --python 3.12 --with mcp==2.3.0 python pages.py
)
```

| Replay | Temperature position | Missing or string-valued result | Numeric control |
| --- | --- | --- | --- |
| TypeScript SDK 1.32.2 | First page | Rejected after listing that page, accepted after listing the next | Accepted throughout |
| Python SDK 2.3.0 | Second page | Accepted with a warning on a cold call, rejected after explicitly listing both pages | Accepted throughout |

In Python the automatic lookup stops before the page containing the tool. In TypeScript each page replaces the cached validators. These observations are specific to the pinned clients. Read the printed verdicts even when both scripts exit successfully.

For evidence collection, retain the catalog across pages until `nextCursor` is absent. Preserve the raw reply before client conversion. Add an oracle assertion on `["structuredContent", "celsius"]` with `equals` set to the number `17` for this fixture. If a collector lost the entire reply, record the gap separately from a captured response missing the expected field.

## Test selection and paired utility

Use [the example suite](../examples/mcp/suite.json) as a template. Write prompts without tool names, server names or solution clues. Include nearest-neighbor distractors as well as requests no tool can satisfy. Use a null task for the latter. Choose the answer type and exact acceptable arguments in advance. Prefer tasks with an objective outcome.

Use a fresh private directory for each run. Install Hermes Rubric 1.3.3 or later
to get the output checks below. The [1.3.2 CLI](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.2/src/hermes_rubric/mcp_blind.py)
can overwrite prior results. Run each step separately from the checkout
root in the same shell. Stop if a command fails.

```sh
run_dir=$(mktemp -d) &&
  printf 'Experiment directory: %s\n' "$run_dir" &&
  python -m hermes_rubric.mcp_blind prepare --traces examples/mcp/traces.json --suite examples/mcp/suite.json --seed 42 --packets "$run_dir/packets.json" --key "$run_dir/key.json"
```

Share only the individual packets. Keep the answer key private. Save the
collected choices as `choices.json` in the printed directory before replay.

```sh
python -m hermes_rubric.mcp_blind replay --key "${run_dir:?}/key.json" --choices "$run_dir/choices.json" --packets "$run_dir/followups.json"
```

Collect the final answers in `answers.json` there before grading.

```sh
python -m hermes_rubric.mcp_blind grade --key "${run_dir:?}/key.json" --choices "$run_dir/choices.json" --answers "$run_dir/answers.json" --report "$run_dir/paired.json"
```

The [source CLI](../src/hermes_rubric/mcp_blind.py) requires new output
paths for all three steps. It requests owner-only access on POSIX systems
and reserves both preparation files before writing either. If a name is
taken, choose fresh names and keep the previous run. Wait for a successful
exit before consuming any files. A crash or filesystem error can leave
incomplete files behind. If cleanup cannot verify a file’s identity, it
leaves that path alone. Retry in a fresh directory.

Keep the seed, key, original traces and suite away from participants. Review each generated packet for indirect identity clues, sensitive fields and redactions that would remove the answer. Use the optional redact list for extra literal aliases. Inspect schemas manually before use. Literal masking uses word boundaries. Embedded brand names may survive. Sanitization cannot guarantee anonymity. Blind aliases deliberately isolate descriptions and schemas from name cues. Run an additional natural-name condition before inferring behavior in a real client.

Give the participant one packet at a time in a fresh context, with no other tools. Select a single tool and minimal arguments or abstain. Collect an array of objects with id, tool and arguments. For abstention both tool and arguments are null. For a no-tool packet record the forced null selection. Use the new IDs from replay, which bind answers to the specific choices and results. Give each corresponding follow-up in isolation and collect an array of objects with id and answer, using null when evidence is insufficient. Preserve all attempts, model version, instructions, sampling settings, ordering, seed and costs. Repeat with fresh seeds and different model families. Keep tuning prompts separate from held-out confirmation.

Only exact recorded calls can receive a successful reply. Valid alternative arguments can miss the replay. Inspect those cases and run a controlled follow-up before blaming a tool. Report correct calls, replay coverage and paired answer changes together. An agent can answer correctly without a tool. A no-tool result measures the specified task and supplied context only.

## Verify a saved experiment

A grading receipt hashes the key it was given. If someone edits a reference
answer and grades again, the new receipt can match the edited key even
though the original suite says something else. Before comparing results,
rebuild the study from your retained traces, suite, seed and responses.

Use an environment with Hermes Rubric 1.3.3 or later. The
[1.3.2 CLI](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.2/src/hermes_rubric/mcp_blind.py)
does not include `verify`. From the checkout root, set `run_dir` to the
experiment directory printed above if you are in a new shell.

```sh
python -m hermes_rubric.mcp_blind verify   --traces examples/mcp/traces.json --suite examples/mcp/suite.json --seed 42   --packets "${run_dir:?}/packets.json" --key "$run_dir/key.json"   --choices "$run_dir/choices.json" --followups "$run_dir/followups.json"   --answers "$run_dir/answers.json" --report "$run_dir/paired.json"
```

The [verifier](../src/hermes_rubric/mcp_blind.py) reconstructs the original
packets and private key, replays the recorded choices and grades the saved
answers. It compares every field of the packets, key, follow-ups and report.
It runs offline and writes no study files. JSON whitespace and object key
order can change. Array order and JSON types matter.

Success prints `status` set to `verified`, a schema version and a
`run_sha256` digest covering the seed and all input files as parsed JSON.
Keep that digest separately with the study record. On a later check, append
`--expect-sha256 "$expected_digest"` using the previously recorded value.
A mismatch or unreadable input exits with code 2 and prints no receipt.

A successful check establishes consistency with the supplied inputs. It
cannot establish who produced the responses, whether a participant saw
the intended packet, or whether the reference answers were sound. Without
an independent digest, a different, internally consistent run can pass.

## Evidence by dimension

The failure references below link to the [calibration taxonomy](../calibration/failure-mode-taxonomy.md). The deterministic checks are deliberately narrow.

| Dimension | Observable evidence | Failure reference |
|---|---|---|
| Correctness | Exact disposition and case-specific assertions, including negative cases | FM-17 |
| Agentic intuitiveness | Correct tool versus exact argument selection among distractors and abstention on impossible tasks | FM-20 |
| Discoverability | Target listed with a description and object input schema. Verify external listings separately | FM-02 |
| Utility | Matched final answers with and without replay, including harms and ties | FM-21 |
| Efficiency | Canonical UTF-8 catalog and response bytes plus observed call milliseconds. No model token or cost estimate | FM-13 |
| Failure transparency | Explicit tool or protocol error accompanied by the expected diagnostic text | FM-15 |
| Security | Rejection and absence of a known fixture marker. No broader security inference | FM-22 |
| Interoperability | JSON-RPC envelope, basic content shapes, structured response presence for declared output contracts. Run schema validation and real clients separately | FM-10 |

The [MCP tool specification](https://modelcontextprotocol.io/specification/latest/server/tools) distinguishes protocol errors and tool execution errors. [Tested MCP](https://testedmcp.com/methodology/) measures distribution and basic operation separately. [Research on description quality](https://arxiv.org/abs/2602.14878) motivates measuring task outcomes alongside context cost. [Tool Differentia](https://doi.org/10.5281/zenodo.21820025) motivates testing neighboring alternatives. LintLang can screen descriptions before replay. Little Canary can separately screen model-facing text. Neither establishes that an agent will choose the right call.
