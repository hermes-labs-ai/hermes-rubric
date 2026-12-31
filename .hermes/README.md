# Local quality gate

Use a **Python 3.12** environment for Gate commands, matching
`.github/workflows/hermes-quality.yml`. The canonical Hermes Gate tool and its
copied runner require Python 3.11 or newer (`tomllib`); this tooling requirement
does not change the package's Python 3.10 minimum, which the existing CI matrix
continues to test.

Install the project and full gate dependencies into that environment:

```sh
python3 -m pip install -e '.[dev,inspect,openai-agents]' pytest-mock build twine
hermes-gate fast
hermes-gate full
```

## Independent review

The maintainer running `hermes-gate review` needs the local
`hermes-gate-review` adapter on PATH. It starts a fresh read-only session
using the invoking tool. For a Codex change, have Claude assess the full
comparison. For a Claude change, have Codex assess it. If Gate ran on the
author's model family, keep the Gate receipt and obtain that technical
review separately. For other authors, assign an independent maintainer.
Contributors can hand the comparison to a maintainer without setting up
a hosted review service.

For a PR, use a clean branch tracking the current target. Confirm that
`git merge-base HEAD '@{upstream}'` equals the live target SHA before
running `hermes-gate full`. Use that SHA with `--base` for fast and review.
Check that all three receipts cover the same comparison.
Before integration, verify the reviewer session against the author, the
head and target, the diff digest, the reviewed files and the findings.
Reuse that review while the comparison remains valid. If the reviewer
is unavailable, keep the change with engineering and hand it to another
eligible independent reviewer. Preserve required checks and human reviews.
Sourcery is opt-in for substantive changes. A skipped or declined review
carries no approval. Resolve findings from every source.

## Checks

Keep that environment's `bin` directory on `PATH` when running `hermes-gate`.
CI uses `python3 .hermes/hermes_gate_runner.py full` directly. The full contract
uses `scripts/local-ci.sh` for dependency resolution with both integration extras,
required SDK imports, Ruff, and one full suite without provider API keys. The CI
Python matrix uses that same script. Full also runs `.hermes/check-package.sh`
to check fresh wheel and source distributions in isolated install environments.
The CI package job also checks a wheel assessment with the composite action.
Run `bash scripts/local-ci.sh` alone for the test contract when package validation
is not needed.

Fast whitespace validation checks complete selected files, including staged,
untracked, and committed paths. Its Ruff rule set explicitly preserves the
project's existing E4/E7/E9/F contract across Ruff default-rule changes.
