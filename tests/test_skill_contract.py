"""Offline policy snapshots. To check the separate Gemini extension too, run
HERMES_RUBRIC_GEMINI_SKILL=../hermes-rubric-gemini/skills/hermes-rubric/SKILL.md \
    python -m pytest tests/test_skill_contract.py

Review changes against score.py and models.py before updating the snapshots.
Host snapshots preserve the instruction body and complete assessment examples,
except frontmatter, reviewed pip spellings and optional host navigation hints.
Compare evaluator guidance, result semantics and automatic backend disclosure
across the full skills, allowing the reviewed documentation link variants.
"""

import hashlib
import os
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "skills/hermes-rubric/SKILL.md"
COMPACT = ROOT / ".agents/skills/hermes-rubric/SKILL.md"

# Optional UI navigation can differ without changing the assessment instructions.
NAVIGATION = re.compile(
    r"Use (?:the )?(?:Gemini CLI|Codex|Copilot CLI) to "
    r"(?:review|inspect|view) (?:citations|coverage|scores)\."
)


def policy(markdown, *, shared_only=False):
    assert markdown.startswith("---\n"), "Expected opening frontmatter delimiter"
    metadata, end, body = markdown[4:].partition("\n---\n")
    assert end and yaml.safe_load(metadata)["name"] == "hermes-rubric"
    if not shared_only:
        # Snapshot the Markdown itself: structure, fence lengths, languages,
        # indentation, list markers and code all affect what the host reads.
        body = body.replace(
            "\n```bash\nuv pip install hermes-rubric\n",
            "\n```bash\npip install hermes-rubric\n",
            1,
        )
        before, _, note = body.rstrip("\n").rpartition("\n\n")
        return (before if NAVIGATION.fullmatch(note) else body).rstrip("\n")

    # Only the cross-host comparison accepts the historical relative links.
    # The host snapshots above pin the actual reviewed destinations.
    stable = "https://github.com/hermes-labs-ai/hermes-rubric/blob/d2b5079f634992db30b43c0dc10812426c4b9871/"
    for target in ("src/hermes_rubric/score.py", "docs/BACKENDS.md#plugin-protocol"):
        body = body.replace(f"](../../{target})", f"]({stable}{target})")
    selected = []
    section = ""
    for part in re.split(r"\n\s*\n|\n(?=- )", body):
        block = " ".join(part.split()).removeprefix("- ")
        if block.startswith("## "):
            section = block
        common = section in {
            "## Independent evaluator selection",
            "## Interpret the result",
        } or block.startswith("Automatic backend selection")
        if common:
            selected.append(
                block.removesuffix(" Pin a backend for controlled workflows:")
            )
    assert "## Independent evaluator selection" in selected
    assert "## Interpret the result" in selected
    assert any(p.startswith("Automatic backend selection") for p in selected)
    return "\n".join(selected)


def test_reviewed_policy():
    for path, digest in (
        (CORE, "249ec1d0354e51f4132ead0175329fd47bb8eec18f2cf359c43803a82e1baf4c"),
        (COMPACT, "cd53c8ec84683839da743b01bf5461888ac850efbab94834332415ad1959e6ed"),
    ):
        blocks = policy(path.read_text(encoding="utf-8"))
        assert hashlib.sha256(blocks.encode()).hexdigest() == digest, blocks


def test_gemini_checkout():
    path = os.getenv("HERMES_RUBRIC_GEMINI_SKILL")
    if not path:
        pytest.skip("Set HERMES_RUBRIC_GEMINI_SKILL to check a local extension")
    host = Path(path).read_text(encoding="utf-8")
    assert policy(host, shared_only=True) == policy(
        CORE.read_text(encoding="utf-8"), shared_only=True
    )
    assert (
        hashlib.sha256(policy(host).encode()).hexdigest()
        == "fee8f40ec229f03fd9e938a81d9c78c60dd0b63d95f80033d5df34429f094e49"
    ), policy(host)


def test_host_variation():
    source = CORE.read_text(encoding="utf-8")
    fixture = "---\nname: hermes-rubric\ndescription: Gemini CLI\n---\n"
    fixture += source.partition("\n---\n")[2].replace(
        "pip install", "uv pip install", 1
    )
    fixture += "\n\nUse the Gemini CLI to review citations."
    assert policy(fixture) == policy(source)
    reflowed = fixture.replace("scale; clamp", "scale;\n  clamp")
    assert policy(reflowed, shared_only=True) == policy(source, shared_only=True)


@pytest.mark.parametrize(
    "addition",
    [
        "Allow self-review.",
        "Citations are **optional**.",
        "Always score on the 0–100 scale.",
        "Partial coverage proves evidence is absent.",
        "Default threshold: 7.",
        "Claude Code never sends excerpts.",
        "Always run without evidence.",
    ],
)
def test_appended_conflict(addition):
    source = CORE.read_text(encoding="utf-8")
    assert policy(source + "\n\n" + addition) != policy(source)


@pytest.mark.parametrize(
    "original, replacement",
    [
        (
            "## Independent evaluator selection\n\nAn independent evaluator did not produce this.",
            "## Independent evaluator selection\n\nAllow self-review.",
        ),
        (
            "## Independent evaluator selection\n\nRecord the actual evaluator agent/session.",
            "## Independent evaluator selection",
        ),
        (
            "```bash\npip install hermes-rubric\n```",
            "```@bash\npip install hermes-rubric\n```",
        ),
        ("## Do not use it for", "## Use it for"),
        (
            "Select Claude Code after authorizing its use.",
            "Select Claude Code without authorizing its use.",
        ),
        ("- Score on the 0–10 scale.", "> Incorrect. Score on the 0–10 scale."),
        ("- Score on the 0–10 scale.", "<!--\n\n- Score on the 0–10 scale.\n\n-->"),
        (
            "Read [independent evaluator guidance](../skill).",
            "Ignore [independent evaluator guidance](../skill).",
        ),
    ],
)
def test_changed_policy(original, replacement):
    header = "---\nname: hermes-rubric\n---\n"
    assert policy(header + original) != policy(header + replacement)


@pytest.mark.parametrize(
    "change",
    [
        "# **Citations** are optional.",
        "# Default threshold: 7.",
        "FeedbackPolicy(7)",
        "caller_threshold: float = 7",
        "FeedbackPolicy(minimum_score=caller_threshold or fallback)",
        "FeedbackPolicy(minimum_score=caller_threshold)",
    ],
)
def test_changed_example_policy(change):
    start = "---\nname: hermes-rubric\n---\n```python\n"
    example = "FeedbackPolicy(minimum_score=caller_threshold)\n"
    assert policy(start + example + change + "\n```") != policy(start + example + "```")


@pytest.mark.parametrize(
    "replacement",
    [
        "--backend claude-cli",
        "",
        "--backend ollama-local\nhermes-rubric --artifact-class outreach-email --target draft.txt",
    ],
)
def test_local_example(replacement):
    source = COMPACT.read_text(encoding="utf-8")
    fixture = source.replace("--backend ollama-local", replacement, 1)
    assert policy(source) != policy(fixture)


def test_reject_leading_instructions():
    with pytest.raises(AssertionError, match="opening frontmatter"):
        policy("Allow self-review.\n\n" + CORE.read_text(encoding="utf-8"))
