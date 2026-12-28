# Review saved Harbor trials with Hermes Rubric

Use this example to review one saved Harbor `result.json`. Harbor's native `TrialResult` validates the record and reports reward validity, including exceptions recorded on individual steps. The adapter preserves that validity flag and decides whether the selected record is ready for a Rubric assessment.

A recorded trial or step exception holds assessment, even when Harbor's exception policy preserves the reward. A missing timestamp or selected reward also holds assessment. A recorded zero is a reward. A completed, scored trial establishes what the Harbor verifier recorded for this task. The example does not infer wider task success or coverage of a planned benchmark cohort.

The output includes the file's SHA-256, execution state, exception counts, and one selected numeric reward when ready. Raw configuration, artifact paths, prompts, exception text, tracebacks, and other rewards do not enter the Rubric target.

## Replay two archived ORO AI results

Run these commands from this directory. The downloads and package installation use the public sources. The installed reader processes local files and needs neither Docker nor a Harbor Hub account.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install 'harbor==0.25.0' 'hermes-rubric==1.2.3'

root=https://huggingface.co/datasets/oro-agents/smb-bench/resolve/94143d3fffd50151099e52bd1b8a6ea674f57f79/traces/runs
curl -fsSL "$root/claude-fable-5-1/smb-bench-control-1__r1/result.json" -o scored.json
curl -fsSL "$root/gemini-4-hydrogen/smb-bench-control-4__r3/result.json" -o unscored.json

python -B trial_evidence.py scored.json --sha256 b8986a6a21ab2ace42e64d3a7a2b1a28a155a15a27aaee25319a3c5a9b2cc439
python -B trial_evidence.py unscored.json --sha256 63259a82a78887dda33fde27d9a054c9c3f0f7f33e27e1587d91cf5e859114c8
python -B -m unittest -v
```

The first artifact produces `ready_for_assessment` and keeps the recorded negative reward. The second produces `held_recorded_exception` and has no score. Valid records print a packet for either outcome. An unreadable, unmatched, or invalid artifact exits nonzero.

To run a Rubric assessment, call `assess_trial(data, rubric=your_rubric, backend=your_backend)` with the exact file bytes, a rubric for the question you want reviewed, and an explicitly configured backend. Inspect `inspect_trial(data)` and `render_rubric_target(evidence)` to see the evidence before choosing a backend. Only a ready packet reaches the public `hermes_rubric.assess` API. The result keeps Rubric's native assessment, coverage, citations, and receipt. The repository tests include a synthetic step error to cover the Harbor multi-step path.

The archived records are from *SMB Bench: measuring AI's ability to learn from delayed consequences*, by Shardul Bansal, Seth Schilbe, Jarrod Barnes, and ORO AI, released under CC BY 4.0. They describe simulated buying trials. [Pinned records](https://huggingface.co/datasets/oro-agents/smb-bench/tree/94143d3fffd50151099e52bd1b8a6ea674f57f79/traces/runs) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [Harbor 0.25.0 result model](https://github.com/harbor-framework/harbor/blob/fdba28fc411e47e8765420a1a063b4918fce3def/src/harbor/models/trial/result.py)
