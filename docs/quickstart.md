# Quickstart

## Create a Markdown report offline

Open the [sample Markdown report](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/examples/junit/examples/partial.md)
to see why the example policy holds a high-scoring result with partial coverage.

Render the saved synthetic assessments from this repository. The
[fixture generator](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/examples/junit/make_fixtures.py)
created them with a frozen rubric and scripted backend responses. The released
CLI renders them locally without a model, API key, or network connection after
installation.

Run from the root of a checkout of this repository.

```bash
(
  set -e
  report_dir="$(mktemp -d "${TMPDIR:-/tmp}/hermes-rubric-report.XXXXXXXX")"
  printf 'Reports will be saved in %s\n' "$report_dir"
  python3 -m venv "$report_dir/.venv"
  . "$report_dir/.venv/bin/activate"
  python -m pip install hermes-rubric==1.3.2
  for control in complete below partial; do
    hermes-rubric render "examples/junit/fixtures/$control.json" --out "$report_dir/$control.md"
  done
)
```

Open the three Markdown files in the printed directory. Start with **Coverage**,
then check the pickup confirmation quote and its location under **Scores**.
The **Receipt** preserves the original backend and rubric hash. The input JSON
files remain available in `examples/junit/fixtures/` for automation.

Apply the [example policy](https://github.com/hermes-labs-ai/hermes-rubric/tree/main/examples/junit)
of complete coverage, citations for every dimension, and a minimum score of
8. The example decisions below apply that policy to the measurements in each
report.

| Report | Recorded aggregate and coverage | Example decision |
| --- | --- | --- |
| `complete.md` | [9.0/10.0, complete](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/examples/junit/fixtures/complete.json) | Pass |
| `below.md` | [5.0/10.0, complete](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/examples/junit/fixtures/below.json) | Fail for low score |
| `partial.md` | [9.0/10.0, partial](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/examples/junit/fixtures/partial.json) | Hold for wider inspection |

These saved controls exercise the report format. Continue
below to score a new target with a model backend.

## Install

Use the [published 1.3.2 package](https://pypi.org/project/hermes-rubric/1.3.2/)
to reproduce the offline example above.

```bash
pip install hermes-rubric==1.3.2
hermes-rubric --version
```

Expect `hermes-rubric 1.3.2`. To match the version in
[`src/hermes_rubric/__init__.py`](https://github.com/hermes-labs-ai/hermes-rubric/blob/main/src/hermes_rubric/__init__.py),
first check that [PyPI](https://pypi.org/project/hermes-rubric/#history)
lists 1.3.3. Once available, use `pip install hermes-rubric==1.3.3` and
verify that `--version` prints `hermes-rubric 1.3.3`. The version check
runs locally. The scoring recipe below uses a backend call.

## Pick a backend explicitly

Scoring needs a model backend. Automatic selection tries authenticated Claude
Code first and then a running local Ollama. Claude Code can process your input
remotely through its configured provider. Pass `--backend` (or `backend=`)
to choose where a copied recipe sends data and which provider may bill you.
See the [backend guide](BACKENDS.md).

| Backend | Prerequisite | Where the target goes |
|---|---|---|
| `ollama-local` | `ollama serve` running on `localhost:11434` with one of `qwen3.5:9b`, `gemma3:12b`, `gemma3:4b`, `mistral:7b`, `qwen3.5:4b` pulled — port and model list from `_OLLAMA_DEFAULT_MODEL` / `_OLLAMA_FALLBACK_MODELS` and `_ollama_model()` in `src/hermes_rubric/backends.py` | local Ollama service with local model and network configuration |
| `claude-cli` | Authenticated Claude Code on `PATH` with the documented flags | configured Claude Code provider |
| `openai-sdk` | `pip install "hermes-rubric[openai]"` and `OPENAI_API_KEY` set | OpenAI |

Choose an available backend to score a new target. You can use the
[offline walkthrough](#create-a-markdown-report-offline) to inspect scripted
assessments before setting up a model.

## Run one complete synthetic assessment

Copy the whole Bash block, including the parentheses. It creates a sample
post, assesses it with local Ollama, and prints the scores and citations.
You can run it from any directory after installing the CLI.

```bash
(
workdir="$(mktemp -d)" || exit 1
trap 'rm -f -- "$workdir/post.md" "$workdir/result.json"; rmdir -- "$workdir"' EXIT

cat > "$workdir/post.md" <<'POST' || exit 1
We rebuilt our ingest pipeline and it is now 40% faster.

The old path re-parsed every record twice. We removed the second
parse and batched the writes. Numbers come from the benchmark in
bench/ingest_bench.py, run on the same 10k-record fixture before
and after (12.4s -> 7.4s, median of 5 runs).

Caveat: we only measured the JSON ingest path. The CSV path is
unchanged and was not benchmarked.
POST

hermes-rubric \
  --artifact-class social-post \
  --target "$workdir/post.md" \
  --backend ollama-local \
  --out "$workdir/result.json" \
  --verbose || exit $?

WORKDIR="$workdir" python3 - <<'EOF'
import json
import os

with open(os.path.join(os.environ["WORKDIR"], "result.json")) as fh:
    result = json.load(fh)

print("schema_version:", result["schema_version"])
print("aggregate:", result["aggregate"], "/", result["max_possible"])
print("coverage:", result["coverage"]["status"], result["coverage"]["limitations"])
print("backend:", result["receipt"]["backend"])
print("rubric hash:", result["receipt"]["pipeline"]["stage_1_rubric_hash_sha256"][:16])

for dim in result["per_dim_scores"]:
    print(f"  {dim['dim_id']}: {dim['score']}")

for evidence in result["evidence_citations"]:
    for citation in evidence["citations"]:
        print(f"  {evidence['dim_id']} <- {citation['location']}: {citation['quote'][:60]}")
EOF
)
```

The parentheses keep `workdir` and the exit trap in a subshell. Cleanup runs
as soon as the block finishes, even on failure. It removes only the two named
files and their empty temporary directory. Your shell keeps its own variables
and exit handler. If the CLI fails, the block returns its exit status and
skips the Python reader.

`--artifact-class social-post` loads a bundled rubric instead of
synthesizing one — its nine dimensions are defined in
`src/hermes_rubric/classes/social-post.yaml` — so Stage 1 is skipped and the
dimension set and `stage_1_rubric_hash_sha256` are identical across runs. That
makes *rubric selection* deterministic. It does not make the scores
deterministic. `_call_ollama()` in `src/hermes_rubric/backends.py` sends
`num_predict` and sets `think: false` for Qwen 3.5. Sampling follows the Ollama
server defaults because the request omits `temperature` and `seed`.
[Ollama generate API](https://docs.ollama.com/api/generate)

Nothing on this page measures how far repeated runs
move, so treat repeated scores as unpinned: this page does not show them to be
identical, and does not show them to differ. The `reproducibility_note` emitted
by `src/hermes_rubric/receipt.py` does not settle it either: it records the inputs,
backend and rubric hash, notes that Stage-1 rubric synthesis — bypassed here —
is not deterministic, and warns that scores from different scoring rules
are not directly comparable. A changed `rubric_hash` can also reflect the
source label added when you reuse a generated rubric. The
[agreement command](CLI.md#kappa) checks both embedded rubrics when available.

On success the CLI writes `"$workdir/result.json"` for the reader.
Exit `0` means the
pipeline completed and produced that output — it says nothing about the scores,
and a low aggregate still exits `0`. A nonzero exit is a failure to assess, not
a verdict: `src/hermes_rubric/cli.py` exits `1` for a backend or input error,
`2` for Stage 1, `3` for Stage 2 and `4` for Stage 3. Exit `2` is shared —
argparse also uses it for a CLI usage error, such as a missing `--target` or
`--pin-rubric` together with `--artifact-class`. A usage error fails before any
stage runs and prints `usage:`; a Stage-1 failure prints `ERROR in Stage 1`.

## Read the result

What to assert in your own harness — these hold for any backend:

- `schema_version` is present, and `per_dim_scores` has one entry per rubric
  dimension;
- every scored dimension has a matching entry in `evidence_citations`, and both
  clamps hold independently — a dimension with `evidence_found: false` scores at
  most `3`, and a dimension with `hedge: true` is clamped into `[3, 7]`, so a
  dimension that is both lands on `3`. Both are enforced in `_apply_clamps()` in
  `src/hermes_rubric/score.py` and asserted in `tests/test_quickstart_recipe.py`;
- `coverage.status` is `complete` only when the whole target was visible;
  `partial` means some of it was never inspected;
- `receipt` records `tool_version`, `backend`, the input hashes, and
  `stage_1_rubric_hash_sha256`.

Do not assert a particular aggregate or per-dimension score. A score is model
output measured against the rubric, not a truth claim about the target, and
nothing pins it for you: backends do not share decoding settings —
`_call_openai()` sends `temperature: 0` and `seed: 42` while `_call_ollama()`
sends neither, both in `src/hermes_rubric/backends.py` — so a score is not a
stable value to assert against.

## Assess in memory

```python
from hermes_rubric import FeedbackPolicy, assess

answer = "The agent output to assess"
task = "Material claims need checkable evidence."

result = assess(
    answer,
    intent="Evaluate accuracy and evidence grounding.",
    context=task,
    target_type="agent-output",
    backend="ollama-local",  # explicit; swap for a backend you have
)

print(f"aggregate: {result.aggregate}/10")
print(f"coverage: {result.coverage.status}")
print(result.feedback(FeedbackPolicy(minimum_score=7)).to_prompt())
```

Inspect citations and coverage before acting on the aggregate:

```python
for evidence in result.evidence_citations:
    print(evidence["dim_name"], evidence["citations"])

for limitation in result.coverage.limitations:
    print("coverage:", limitation)
```

## Read the result correctly

- Start with `coverage`. `partial` means some relevant material may be uninspected.
- Inspect `evidence_citations` and hedged dimensions.
- Use `per_dim_scores` and rationales before the aggregate.
- Treat the aggregate as signal, not verdict.
- Apply an explicit `FeedbackPolicy` only when your application owns a threshold.

Next: [Python API](API.md), [CLI](CLI.md), [Backends](BACKENDS.md), and [adapter contract](ADAPTERS.md).
