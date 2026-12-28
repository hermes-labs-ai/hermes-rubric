"""Exercise the documented checkout command against a frozen 1.3.2 study."""

import json
import shlex
import subprocess
import sys
from pathlib import Path

from hermes_rubric.mcp_blind import grade

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "examples/mcp/study"


def sample_command():
    guide = (ROOT / "docs/mcp-behavior.md").read_text(encoding="utf-8")
    block = guide.split("## Verify a sample study offline\n", 1)[1].split("```sh\n", 1)[
        1
    ]
    command = shlex.split(block.split("```", 1)[0].replace("\\\n", ""))
    assert command[:5] == [
        "python3",
        "-I",
        "-S",
        "src/hermes_rubric/mcp_blind.py",
        "verify",
    ]
    return [sys.executable, *command[1:]]


def test_documented_study_verifies_without_site_packages():
    command = sample_command()
    result = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, timeout=15, check=True
    )
    assert json.loads(result.stdout) == {
        "schema_version": "mcp-blind-verification/1",
        "status": "verified",
        "run_sha256": command[command.index("--expect-sha256") + 1],
    }
    report = json.loads((STUDY / "paired.json").read_bytes())
    assert report["improved_pairs"] == report["negative_controls_abstained"] == 1
    assert report["harmed_pairs"] == 0


def test_regrading_sample_with_changed_key_reverses_result_but_fails_verification(
    tmp_path,
):
    key = json.loads((STUDY / "key.json").read_bytes())
    choices = json.loads((STUDY / "choices.json").read_bytes())
    answers = json.loads((STUDY / "answers.json").read_bytes())
    assert key[0]["case"] == "reading" and key[0]["answer"] == 17
    key[0]["answer"] = 18
    report = grade(key, choices, answers)
    assert report["harmed_pairs"] == 1 and report["improved_pairs"] == 0

    command = sample_command()
    pin = command.index("--expect-sha256")
    del command[pin : pin + 2]
    for flag, data in [("--key", key), ("--report", report)]:
        path = tmp_path / (flag[2:] + ".json")
        path.write_text(json.dumps(data), encoding="utf-8")
        command[command.index(flag) + 1] = str(path)

    result = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, timeout=15
    )
    assert result.returncode == 2
    assert result.stdout == ""
    assert "saved key file does not match the reconstructed run" in result.stderr
