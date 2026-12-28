"""Regression checks for the trusted-publishing workflow boundary."""

from __future__ import annotations

import re
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "publish.yml"
BUILD_LOCK = ROOT / ".github" / "release-build-requirements.txt"


def _workflow() -> dict[str, object]:
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


def _named_step(steps: list[dict[str, object]], name: str) -> dict[str, object]:
    return next(step for step in steps if step.get("name") == name)


def test_publish_workflow_keeps_build_and_oidc_publication_separate():
    workflow = _workflow()
    jobs = workflow["jobs"]
    build = jobs["build"]
    publish = jobs["publish"]

    assert build["permissions"] == {"contents": "read"}
    build_steps = build["steps"]
    assert "GITHUB_REF_NAME" in _named_step(build_steps, "Verify release tag matches package version")["run"]
    assert "twine check dist/*" in _named_step(build_steps, "Build and validate package")["run"]
    assert any(
        step.get("uses", "").startswith("actions/upload-artifact@")
        and step.get("with") == {"name": "dist", "path": "dist/"}
        for step in build_steps
    )

    assert publish["needs"] == "build"
    assert publish["environment"] == "pypi"
    assert publish["permissions"] == {"contents": "read", "id-token": "write"}
    publish_steps = publish["steps"]
    assert any(
        step.get("uses", "").startswith("actions/download-artifact@")
        and step.get("with") == {"name": "dist", "path": "dist/"}
        for step in publish_steps
    )
    assert any(
        step.get("uses", "").startswith("pypa/gh-action-pypi-publish@") for step in publish_steps
    )

    uses_lines = [line for line in WORKFLOW_PATH.read_text(encoding="utf-8").splitlines() if "uses:" in line]
    assert uses_lines
    assert all(re.search(r"@[0-9a-f]{40}\s+# v", line) for line in uses_lines)


def test_plugin_only_release_skips_python_package_publication():
    jobs = _workflow()["jobs"]
    assert jobs["build"]["if"] == (
        "github.event_name == 'pull_request' || startsWith(github.event.release.tag_name, 'v')"
    )
    assert jobs["publish"]["needs"] == "build"


def test_pull_requests_can_build_without_publishing():
    workflow = _workflow()
    assert workflow[True]["pull_request"] == {
        "paths": [".github/release-build-requirements.txt", ".github/workflows/publish.yml", "pyproject.toml"]
    }
    assert workflow["jobs"]["publish"]["if"] == "github.event_name == 'release'"
    build_steps = workflow["jobs"]["build"]["steps"]
    assert _named_step(build_steps, "Verify release tag matches package version")["if"] == (
        "github.event_name == 'release'"
    )


def test_publish_build_uses_pinned_dependencies_without_isolated_reresolution():
    build = _workflow()["jobs"]["build"]
    build_steps = build["steps"]
    install = _named_step(build_steps, "Install locked build tools")["run"]
    validate = _named_step(build_steps, "Build and validate package")["run"]
    assert build["runs-on"] == "ubuntu-24.04"
    python_setup = _named_step(build_steps, "Set up Python")
    assert re.fullmatch(r"3\.12\.\d+", python_setup["with"]["python-version"])
    assert "-m venv" in install
    assert "--require-hashes --only-binary=:all:" in install
    assert f"--requirement .github/{BUILD_LOCK.name}" in install
    assert "-m build --no-isolation" in validate
    assert "-m pip install" not in validate

    requirements = [
        line for line in BUILD_LOCK.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    versions = [
        re.fullmatch(r"([a-z0-9-]+)==[^\s]+ --hash=sha256:[a-f0-9]{64}", line)
        for line in requirements
    ]
    assert all(versions)
    names = {match[1] for match in versions}
    assert len(names) == len(requirements)
    assert {"build", "hatchling", "twine"} <= names
