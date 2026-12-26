"""Offline CLI coverage for the lazy backend registry."""

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from threading import Thread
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


SCORE_ARGS = ("--target", "sample.md", "--artifact-class", "repo-readme")


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["hermes-rubric", *args])
    cli.main()


def score(monkeypatch, name):
    run(monkeypatch, *SCORE_ARGS, "--backend", name)


def test_backends_lists_registered_names_without_target(plugins, monkeypatch, capsys):
    run(monkeypatch, "backends")
    names = [*get_args(backends.BackendName), "manual", Plugin.name]
    captured = capsys.readouterr()
    assert json.loads(captured.out) == sorted(names)
    plugins.assert_called_once_with(group="hermes_rubric.backends")
    cli.assess_path.assert_not_called()


def test_explicit_plugin_passes_registered_name_unchanged(plugins, monkeypatch):
    score(monkeypatch, Plugin.name)
    cli.assess_path.assert_called_once()
    assert cli.assess_path.call_args.kwargs["backend"] == Plugin.name


@pytest.mark.parametrize("listing", [True, False], ids=["backends", "score"])
def test_embedded_results_leave_host_stdout_alone(plugins, monkeypatch, capfd, listing):
    def noisy_call(*args, **kwargs):
        thread = Thread(target=print, args=("host thread",))
        thread.start()
        thread.join()
        os.write(1, b"native diagnostic\n")
        print("plugin diagnostic")
        return Plugin if listing else cli.assess_path.return_value

    if listing:
        plugins.return_value[0].load.side_effect = noisy_call
    else:
        cli.assess_path.side_effect = noisy_call
    args = ("backends",) if listing else SCORE_ARGS
    monkeypatch.setattr(sys, "argv", ["hermes-rubric", *args])
    stream = io.StringIO()
    cli.main(result_stream=stream)
    expected = sorted([*get_args(backends.BackendName), "manual", Plugin.name]) if listing else {}
    assert json.loads(stream.getvalue()) == expected
    captured = capfd.readouterr()
    assert set(captured.out.splitlines()) == {"host thread", "native diagnostic", "plugin diagnostic"}
    assert not captured.err


def console(script, *args, stdout=subprocess.PIPE, closed=False):
    cmd = [sys.executable, "-E", "-s", "-B", "-c", script, *args]
    if closed:
        cmd = ["sh", "-c", 'exec "$@" 1>&-', "sh", *cmd]
    return subprocess.run(
        cmd, cwd=Path(cli.__file__).resolve().parents[1],
        stdout=stdout, stderr=subprocess.PIPE, text=True, check=True, timeout=10,
    )


@pytest.mark.parametrize("name", ["backends", Plugin.name, "claude-cli", None])
def test_console_json_survives_provider_diagnostics(name):
    script = r"""
import atexit, ctypes, json, os, subprocess, sys
from types import SimpleNamespace
from hermes_rubric import cli

def noise():
    print("provider diagnostic")
    os.write(1, b"native diagnostic\n")
    subprocess.run([sys.executable, "-I", "-S", "-c", "print('child diagnostic')"], check=True)
    if os.name == "posix":
        ctypes.CDLL(None).puts(b"buffered diagnostic")
    atexit.register(print, "shutdown diagnostic")

def listing():
    noise()
    return ["MixedCase-plugin"]

def assess(*args, **kwargs):
    noise()
    return SimpleNamespace(to_json=lambda: json.dumps({"backend": kwargs["backend"]}))

cli.backends.list_backends = listing
cli.assess_path = assess
cli.console_main()
"""
    if name == "backends":
        result = console(script, "backends")
        assert json.loads(result.stdout) == [Plugin.name]
    else:
        backend = ("--backend", name) if name else ()
        result = console(script, *SCORE_ARGS, *backend)
        assert json.loads(result.stdout) == {"backend": name}
    diagnostics = {"provider", "native", "child", "shutdown"}
    if os.name == "posix":
        diagnostics.add("buffered")
    assert {f"{kind} diagnostic" for kind in diagnostics} <= set(result.stderr.splitlines())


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


OUT_SCRIPT = """
from types import SimpleNamespace
from hermes_rubric import cli

def assess(*args, **kwargs):
    print("provider diagnostic")
    return SimpleNamespace(to_json=lambda: '{"result":"private"}')

cli.assess_path = assess
cli.console_main()
"""


@pytest.mark.parametrize("target", ["/dev/stdout", "/dev/fd/1", "file", "link"])
def test_console_out_keeps_assessment_out_of_diagnostics(tmp_path, target):
    if target != "file" and not Path("/dev/stdout" if target == "link" else target).exists():
        pytest.skip("needs stdout device paths")
    path = tmp_path / target
    if target == "link":
        path.symlink_to("/dev/stdout")
    result = console(OUT_SCRIPT, *SCORE_ARGS, "--out", str(path))
    assert result.stderr.strip() == "provider diagnostic"
    if target == "file":
        assert not result.stdout
        assert path.read_text() == '{"result":"private"}'
    else:
        assert result.stdout == '{"result":"private"}'


@pytest.mark.skipif(os.name != "posix", reason="requires closed stdout at process startup")
@pytest.mark.parametrize("target", [None, "/dev/stdout", "file"])
def test_closed_stdout_never_sends_results_to_stderr(tmp_path, target):
    path = tmp_path / target if target else None
    args = ("--out", str(path)) if path else ()
    result = console(OUT_SCRIPT, *SCORE_ARGS, *args, closed=True)
    assert result.stderr.strip() == "provider diagnostic"
    if target == "file":
        assert path.read_text() == '{"result":"private"}'


def test_console_out_replaces_file_even_when_stdout_appends_to_it(tmp_path):
    path = tmp_path / "report.json"
    path.write_text("old report")
    with path.open("a") as output:
        result = console(OUT_SCRIPT, *SCORE_ARGS, "--out", str(path), stdout=output)
    assert result.stderr.strip() == "provider diagnostic"
    assert path.read_text() == '{"result":"private"}'


@pytest.mark.skipif(os.name != "posix", reason="POSIX paths")
def test_resolved_linux_task_stdout(monkeypatch):
    # Exercise Linux's resolved path shape on every platform.
    fd = Path(f"/proc/{os.getpid()}/task/123/fd/1")
    monkeypatch.setattr(Path, "resolve", lambda path: path)
    assert cli._stdout_alias(fd)
    assert not cli._stdout_alias(fd.with_name("2"))


@pytest.mark.skipif(not Path("/proc/thread-self/fd").is_dir(), reason="Linux per-thread descriptors")
@pytest.mark.parametrize("link", [False, True])
def test_console_thread_stdout_preserves_stderr(tmp_path, link):
    path = Path("/proc/thread-self/fd/1")
    if link:
        alias = tmp_path / "output"
        alias.symlink_to(path)
        path = alias
    result = console(OUT_SCRIPT, *SCORE_ARGS, "--out", str(path))
    assert result.stdout == '{"result":"private"}'
    assert result.stderr.strip() == "provider diagnostic"
