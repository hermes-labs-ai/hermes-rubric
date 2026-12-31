"""Exercise the native CI shell contract without installing or calling providers."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
PROVIDER_KEYS = (
    "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DASHSCOPE_API_KEY",
    "GEMINI_API_KEY", "GOOGLE_GEMINI_API_KEY", "GOOGLE_API_KEY",
)


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Gate requires Python 3.11+")
def test_gate_keeps_independent_review_local():
    import tomllib

    with (ROOT / ".hermes" / "gate.toml").open("rb") as stream:
        profile = tomllib.load(stream)
    review = profile["review"]
    assert review["provider"] == "jsonl"
    assert review["argv"] == ["hermes-gate-review"]
    assert not review.get("fallback_argv")
    assert profile["gate"]["full_required_local"]


def test_package_check_removes_external_imports_and_keys(tmp_path):
    stub = tmp_path / "python3"
    stub.write_text("""#!/bin/bash
for name in $FORBIDDEN; do
    if printenv "$name" >/dev/null; then exit 91; fi
done
[[ "$1 $2" == "-m build" ]] || exit 92
exit 73
""")
    stub.chmod(0o755)
    forbidden = (*PROVIDER_KEYS, "PYTHONPATH")
    env = dict.fromkeys(forbidden, "test-placeholder")
    env.update(PATH=f"{tmp_path}:/usr/bin:/bin", TMPDIR=str(tmp_path), FORBIDDEN=" ".join(forbidden))
    result = subprocess.run(
        ["/bin/bash", str(ROOT / ".hermes/check-package.sh")], env=env, check=False,
    )
    # The stub stops at the first build command before any packaging or downloads.
    assert result.returncode == 73


@pytest.fixture
def native_ci(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy2(ROOT / "scripts/local-ci.sh", scripts / "local-ci.sh")
    tools = tmp_path / "bin"
    tools.mkdir()
    # Handle both the historical standalone pip/ruff and interpreter-bound tools.
    stub = tools / "python3"
    stub.write_text("""#!/bin/bash
if [[ "${PYTHONPATH-}" != "$PWD/src" ]]; then echo "unexpected import path"; exit 90; fi
for key in $FORBIDDEN; do
  if printenv "$key" >/dev/null; then echo "provider key present"; exit 91; fi
done
case "$*" in
  *pip*|*--dry-run*)
    echo "resolver $*" >> "$CALL_LOG"
    if [[ -n "${RESOLVER_OUTPUT-}" ]]; then echo "$RESOLVER_OUTPUT" >&2; fi
    exit "${RESOLVER_STATUS:-0}" ;;
  *ruff*|check*)
    echo ruff >> "$CALL_LOG"
    if [[ ${RUFF_STATUS:-0} != 0 ]]; then echo 'No module named ruff'; fi
    exit "${RUFF_STATUS:-0}" ;;
  '-m pytest'*)
    echo pytest >> "$CALL_LOG"
    exit "${PYTEST_STATUS:-0}" ;;
  *"import agents.testing"*"import inspect_ai"*)
    echo preflight >> "$CALL_LOG"
    if [[ ${SDK_STATUS:-0} != 0 ]]; then echo 'Missing required SDK'; fi
    exit "${SDK_STATUS:-0}" ;;
  *) echo "unexpected invocation" >&2; exit 92 ;;
esac
""")
    stub.chmod(0o755)
    for name in ("pip", "ruff"):
        (tools / name).symlink_to(stub)
    log = tmp_path / "calls"

    def invoke(**overrides):
        env = dict(PATH=f"{tools}:/usr/bin:/bin", CALL_LOG=str(log),
                   FORBIDDEN=" ".join(PROVIDER_KEYS), **overrides)
        result = subprocess.run(
            ["/bin/bash", str(scripts / "local-ci.sh")],
            env=env, capture_output=True, text=True, check=False,
        )
        return result, log.read_text().splitlines() if log.exists() else []

    return invoke


@pytest.mark.parametrize(
    "status, output",
    [("7", ""), ("1", "ERROR: unsatisfiable dependency"), ("1", "resolver unavailable")],
)
def test_resolver_failure_stops_before_sdk_lint_or_suite(native_ci, status, output):
    result, calls = native_ci(RESOLVER_STATUS=status, RESOLVER_OUTPUT=output)
    assert result.returncode != 0, result.stdout
    assert result.stderr == (f"{output}\n" if output else "")
    assert len(calls) == 1
    assert calls[0].startswith("resolver ")


def test_success_uses_required_extras_and_one_keyless_suite(native_ci):
    result, calls = native_ci(
        PYTHONPATH="/other-checkout/src", **dict.fromkeys(PROVIDER_KEYS, "test-placeholder")
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls[0].startswith("resolver -m pip install --dry-run -e .[dev,inspect,openai-agents]")
    assert len(calls) == 4
    assert calls.count("preflight") == 1
    assert calls.count("ruff") == 1
    assert calls.count("pytest") == 1


def test_success_does_not_parse_error_words(native_ci):
    result, calls = native_ci(RESOLVER_OUTPUT="ERROR is a package's descriptive text")
    assert result.returncode == 0, result.stdout
    assert sum(call.startswith("resolver ") for call in calls) == 1
    assert calls.count("pytest") == 1


@pytest.mark.parametrize(
    "overrides, diagnostic",
    [({"SDK_STATUS": "1"}, "Missing required SDK"),
     ({"RUFF_STATUS": "1"}, "No module named ruff"),
     ({"PYTEST_STATUS": "1"}, "FAIL")],
)
def test_required_checks_cannot_be_skipped(native_ci, overrides, diagnostic):
    result, calls = native_ci(**overrides)
    assert result.returncode != 0, result.stdout
    assert diagnostic in result.stdout
    if "SDK_STATUS" in overrides:
        assert "Install test dependencies:" in result.stdout
        assert calls[1:] == ["preflight"]
