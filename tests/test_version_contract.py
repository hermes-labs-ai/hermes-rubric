"""Tests for the coherent package, CLI, and receipt version contract."""

from __future__ import annotations

import importlib.metadata
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from hermes_rubric import __version__
from hermes_rubric.receipt import build_receipt

ROOT = Path(__file__).resolve().parents[1]


def _receipt() -> dict:
    return build_receipt(
        intent="test",
        context_path="context.txt",
        target_path="target.txt",
        backend="controlled-fake",
        rubric={
            "rubric_intent": "test",
            "target_type": "repo",
            "dimensions": [],
        },
        evidence_list=[],
        scores=[],
        target_content="public target",
        context_content="public context",
    )


def test_source_cli_and_receipt_versions_agree():
    env = os.environ.copy()
    src_path = str(ROOT / "src")
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (src_path, env.get("PYTHONPATH")) if part
    )
    cli = subprocess.run(
        [sys.executable, "-m", "hermes_rubric.cli", "--version"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    assert cli.stdout.strip() == f"hermes-rubric {__version__}"
    assert _receipt()["tool_version"] == f"hermes-rubric {__version__}"


def test_pyproject_version_matches_runtime():
    match = re.search(
        r'^version = "([^"]+)"$',
        (ROOT / "pyproject.toml").read_text(),
        flags=re.MULTILINE,
    )

    assert match is not None
    assert match.group(1) == __version__


def test_installed_distribution_metadata_matches_runtime():
    try:
        installed_version = importlib.metadata.version("hermes-rubric")
    except importlib.metadata.PackageNotFoundError:
        pytest.skip("distribution metadata is absent in a source-only checkout")

    assert installed_version == __version__


def test_citation_and_package_metadata_agree_with_runtime():
    citation = yaml.safe_load((ROOT / "CITATION.cff").read_text(encoding="utf-8"))
    assert citation["version"] == __version__
    assert citation["preferred-citation"]["version"] == __version__
    metadata = json.loads((ROOT / "codemeta.json").read_text(encoding="utf-8"))
    assert metadata["version"] == __version__


def test_sbom_identifies_the_current_distribution():
    sbom = json.loads((ROOT / "sbom.cdx.json").read_text(encoding="utf-8"))
    root = sbom["metadata"]["component"]
    purl = f"pkg:pypi/hermes-rubric@{__version__}"
    assert root["version"] == __version__
    assert root["purl"] == root["bom-ref"] == purl
    assert any(entry["ref"] == purl for entry in sbom["dependencies"])
