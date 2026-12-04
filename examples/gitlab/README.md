# Verify a Hermes Rubric receipt between GitLab jobs

The assessment job scores a synthetic inventory handoff with the published Hermes Rubric and a scripted backend. It uploads the native assessment with a small envelope containing its pipeline ID, commit SHA and full target SHA-256. The gate retrieves that artifact through `needs:artifacts` and compares it with the approved fixture in its own checkout. [GitLab job artifacts](https://docs.gitlab.com/ci/jobs/job_artifacts/) · [GitLab `needs:artifacts`](https://docs.gitlab.com/ci/yaml/#needsartifacts) · [Hermes Rubric 1.2.3](https://pypi.org/project/hermes-rubric/1.2.3/)

The gate checks complete coverage, the frozen rubric, cited fixture text, and the example's caller policy of at least 8 per dimension and in aggregate. The envelope carries the full target digest. The native receipt carries a SHA-256 prefix, which the gate checks alongside it. The gate reads the native assessment without rewriting it. The fixture's scripted scores exercise the transport, and the job prints only the policy outcome.

## Replay locally

From this directory with Python 3.12, set `work` to an existing writable scratch directory. Download a wheelhouse while connected, then install and replay with network access disabled.

```sh
python3 -m venv "$work/venv"
"$work/venv/bin/python" -m pip download --only-binary=:all: -r requirements.txt -d "$work/wheelhouse"
"$work/venv/bin/python" -m pip install --no-index --find-links "$work/wheelhouse" -r requirements.txt
"$work/venv/bin/python" test_replay.py --scratch "$work"
```

The replay runs the producer and gate in separate directories, blocks Python socket calls in their processes, and checks that the copied artifact is byte-identical. The approved complete receipt passes. A high-scoring changed target, a native partial receipt, stale pipeline or commit identifiers, and missing, malformed or duplicate-field artifacts produce a hold. The replay also checks that importing the producer preserves a host's registered backend and that verifying a receipt preserves the supplied data. Temporary assessment artifacts are removed when the replay exits.

## Use the example in a GitLab project

Copy `.gitlab-ci.yml`, `assess_fixture.py`, `gate_receipt.py`, `approved.txt` and `requirements.txt` into the project root. Supply `wheelhouse/` for the runner's Python and platform. The jobs use a Python 3.12 image and the producer installs from those local wheels. The runner needs access to the image and to GitLab's artifact service. Keep the example inputs synthetic because the uploaded assessment includes the fixture's citations. The gate prints PASS or HOLD and exits nonzero on HOLD. Verification covered the local YAML dependency and job replay. GitLab-hosted execution remains unverified.

The digest and pipeline bindings catch accidental mismatches. Digital signatures and authorization for release decisions are outside the example's scope.
