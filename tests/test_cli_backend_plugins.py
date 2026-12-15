"""Offline CLI coverage for the lazy backend registry."""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import get_args
from unittest.mock import Mock

import pytest

from hermes_rubric import backends, cli


class Plugin:
    name = "MixedCase-plugin"

    def availability(self):
        pytest.fail("listing or selecting a backend must not probe it")

    def model_id(self):
        return "synthetic"

    def call(self, prompt, max_tokens):
        pytest.fail("unexpected provider call")


@pytest.fixture
def plugins(monkeypatch):
    # Keep both the registry and its lazy-load state local to each invocation.
    monkeypatch.setattr(backends, "_REGISTRY", {})
    monkeypatch.setattr(backends, "_ENTRY_POINTS_LOADED", False)
    for name in (*get_args(backends.BackendName), "manual"):
        backend = Plugin()
        backend.name = name
        backends.register(backend)
    entry = SimpleNamespace(name="package-alias", load=Mock(return_value=Plugin))
    discover = Mock(return_value=[entry])
    monkeypatch.setattr("importlib.metadata.entry_points", discover)
    monkeypatch.setattr(backends, "detect", Mock(side_effect=AssertionError))
    monkeypatch.setattr(cli, "assess_path", Mock())
    cli.assess_path.return_value.to_json.return_value = "{}"
    return discover


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["hermes-rubric", *args])
    cli.main()


def score(monkeypatch, name):
    backend = ("--backend", name) if name is not None else ()
    run(monkeypatch, "--target", "sample.md", "--artifact-class", "repo-readme", *backend)


def test_backends_lists_registered_names_without_target(plugins, monkeypatch, capsys):
    def load():
        print("fixture startup")
        return Plugin

    plugins.return_value[0].load.side_effect = load
    run(monkeypatch, "backends")
    names = [*get_args(backends.BackendName), "manual", Plugin.name]
    captured = capsys.readouterr()
    assert json.loads(captured.out) == sorted(names)
    assert "fixture startup" in captured.err
    plugins.assert_called_once_with(group="hermes_rubric.backends")
    cli.assess_path.assert_not_called()


def test_explicit_plugin_passes_registered_name_unchanged(plugins, monkeypatch):
    score(monkeypatch, Plugin.name)
    cli.assess_path.assert_called_once()
    assert cli.assess_path.call_args.kwargs["backend"] == Plugin.name


@pytest.mark.parametrize("name", [Plugin.name, "claude-cli", None])
def test_noisy_assessment_preserves_score_json(plugins, monkeypatch, capsys, name):
    def assess(*args, **kwargs):
        print("provider diagnostic")
        return cli.assess_path.return_value

    cli.assess_path.side_effect = assess
    score(monkeypatch, name)
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {}
    assert "provider diagnostic" in captured.err
    assert cli.assess_path.call_args.kwargs["backend"] == name


@pytest.mark.parametrize("command", ["backends", "score"])
def test_inherited_stdout_keeps_cli_json_clean(plugins, monkeypatch, capfd, command):
    def noisy_call(*args, **kwargs):
        os.write(1, b"native diagnostic\n")
        subprocess.run(
            [sys.executable, "-I", "-S", "-c", "print('child diagnostic')"],
            check=True, timeout=10,
        )
        return Plugin if command == "backends" else cli.assess_path.return_value

    if command == "backends":
        plugins.return_value[0].load.side_effect = noisy_call
        run(monkeypatch, "backends")
        expected = sorted([*get_args(backends.BackendName), "manual", Plugin.name])
    else:
        cli.assess_path.side_effect = noisy_call
        score(monkeypatch, Plugin.name)
        expected = {}

    captured = capfd.readouterr()
    assert json.loads(captured.out) == expected
    assert "native diagnostic" in captured.err
    assert "child diagnostic" in captured.err


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX libc stdout")
def test_console_json_survives_buffered_and_shutdown_diagnostics():
    script = """
import atexit
import ctypes
from hermes_rubric import cli

def noisy_listing():
    ctypes.CDLL(None).puts(b"buffered diagnostic")
    atexit.register(print, "shutdown diagnostic")
    return ["synthetic"]

cli.backends.list_backends = noisy_listing
getattr(cli, "console_main", cli.main)()
"""
    result = subprocess.run(
        [sys.executable, "-E", "-s", "-B", "-c", script, "backends"],
        cwd=Path(cli.__file__).resolve().parents[1],
        capture_output=True, text=True, check=True, timeout=10,
    )
    assert json.loads(result.stdout) == ["synthetic"]
    assert "buffered diagnostic" in result.stderr.splitlines()
    assert "shutdown diagnostic" in result.stderr.splitlines()


@pytest.mark.parametrize("name", ["unknown", "", "package-alias"])
def test_invalid_backend_never_falls_back(plugins, monkeypatch, name):
    with pytest.raises(SystemExit) as exc:
        score(monkeypatch, name)
    assert exc.value.code == 2
    cli.assess_path.assert_not_called()
    backends.detect.assert_not_called()


def test_broken_plugin_never_falls_back(plugins, monkeypatch):
    plugins.return_value[0].load.side_effect = ImportError("broken plugin")
    with pytest.warns(UserWarning, match="broken plugin"), pytest.raises(SystemExit) as exc:
        score(monkeypatch, "package-alias")
    assert exc.value.code == 2
    cli.assess_path.assert_not_called()
    backends.detect.assert_not_called()


@pytest.mark.parametrize("args", [("--help",), ("--version",), ("backends", "--help")])
def test_help_and_version_skip_discovery(plugins, monkeypatch, args):
    with pytest.raises(SystemExit) as exc:
        run(monkeypatch, *args)
    assert exc.value.code == 0
    plugins.assert_not_called()
    cli.assess_path.assert_not_called()


@pytest.mark.parametrize("target", ["/dev/stdout", "/dev/fd/1", "file", "link"])
def test_console_out_keeps_assessment_out_of_diagnostics(tmp_path, target):
    if target != "file" and not Path("/dev/stdout" if target == "link" else target).exists():
        pytest.skip("needs stdout device paths")
    path = tmp_path / target
    if target == "link":
        path.symlink_to("/dev/stdout")
    script = """
from types import SimpleNamespace
from hermes_rubric import cli

def assess(*args, **kwargs):
    print("provider diagnostic")
    return SimpleNamespace(to_json=lambda: '{"result":"private"}')

cli.assess_path = assess
cli.console_main()
"""
    result = subprocess.run(
        [sys.executable, "-E", "-s", "-B", "-c", script, "--target", "sample.md",
         "--artifact-class", "repo-readme", "--out", str(path)],
        cwd=Path(cli.__file__).resolve().parents[1],
        capture_output=True, text=True, check=True, timeout=10,
    )
    assert result.stderr.strip() == "provider diagnostic"
    if target == "file":
        assert not result.stdout
        assert path.read_text() == '{"result":"private"}'
    else:
        assert result.stdout == '{"result":"private"}'


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX libc stdout")
def test_embedded_json_follows_restoration():
    script = """
import ctypes
from hermes_rubric import cli

def noisy_listing():
    ctypes.CDLL(None).puts(b"buffered diagnostic")
    return ["synthetic"]

cli.backends.list_backends = noisy_listing
cli.main()
ctypes.CDLL(None).fflush(None)
print("caller")
"""
    result = subprocess.run(
        [sys.executable, "-E", "-s", "-B", "-c", script, "backends"],
        cwd=Path(cli.__file__).resolve().parents[1],
        capture_output=True, text=True, check=True, timeout=10,
    )
    assert result.stdout.splitlines() == ['["synthetic"]', "caller"]
    assert result.stderr.splitlines() == ["buffered diagnostic"]
