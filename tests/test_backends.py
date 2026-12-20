"""Tests for backend detection and invocation."""

import pytest
from unittest.mock import patch, MagicMock


def test_detect_prefers_claude_cli():
    """claude-cli is preferred when both are available."""
    from hermes_rubric import backends

    with patch("shutil.which", side_effect=lambda x: "/usr/bin/" + x):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="pong", stderr="")
            result = backends.detect()
    assert result == "claude-cli"


def test_detect_falls_back_to_ollama():
    """Falls back to ollama when claude-cli fails."""
    from hermes_rubric import backends

    def which_side(x):
        return "/usr/bin/ollama" if x == "ollama" else None

    with patch("shutil.which", side_effect=which_side):
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        with patch("urllib.request.urlopen", return_value=mock_resp):
            result = backends.detect()
    assert result == "ollama-local"


def test_detect_raises_when_nothing_available():
    """RuntimeError raised when no backend is found."""
    from hermes_rubric import backends

    with patch("shutil.which", return_value=None):
        with pytest.raises(RuntimeError, match="No backend available"):
            backends.detect()


def test_call_routes_to_correct_backend():
    """call() routes to claude-cli when backend is specified."""
    from hermes_rubric import backends

    with patch.object(backends, "_call_claude_cli", return_value="response text") as mock_claude:
        result = backends.call("test prompt", backend="claude-cli")
    mock_claude.assert_called_once_with("test prompt", 2048)
    assert result == "response text"


@pytest.mark.parametrize("api_key", [None, "test-key"])
def test_claude_assessment_and_probe_use_same_restricted_command(monkeypatch, api_key):
    from hermes_rubric import backends

    if api_key:
        monkeypatch.setenv("ANTHROPIC_API_KEY", api_key)
    else:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("HERMES_RUBRIC_CLAUDE_MODEL", "test-model")

    with patch("shutil.which", return_value="/usr/bin/claude"):
        with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="pong")) as run:
            assert backends.detect() == "claude-cli"
            assert backends.get_backend("claude-cli").availability()
            assert backends.call("assessment input", backend="claude-cli") == "pong"

    for invocation, message in zip(run.call_args_list, ("ping", "ping", "assessment input"), strict=True):
        command = invocation.args[0]
        assert message not in command
        assert invocation.kwargs["input"] == message
        assert command[command.index("--tools") + 1] == ""
        assert command[command.index("--disallowed-tools") + 1] == "*"
        assert "--strict-mcp-config" in command
        assert "--no-session-persistence" in command
        assert ("--bare" in command) is bool(api_key)
        if message == "ping":
            assert "--model" not in command
        else:
            assert command[command.index("--model") + 1] == "test-model"


def test_claude_flag_rejection_keeps_explicit_assessment_on_its_selected_backend():
    from hermes_rubric import backends

    rejected = MagicMock(returncode=2, stderr="Unsupported option", stdout="")
    with patch("shutil.which", return_value="/usr/bin/cli"):
        with patch("subprocess.run", return_value=rejected) as run:
            with patch("urllib.request.urlopen", return_value=MagicMock(status=200)) as urlopen:
                assert backends.detect() == "ollama-local"
                with pytest.raises(RuntimeError, match=r"claude --print failed \(exit 2\)"):
                    backends.call("assessment input", backend="claude-cli")

    assert run.call_count == 2
    urlopen.assert_called_once_with("http://localhost:11434/api/tags", timeout=5)


@pytest.mark.parametrize(
    ("name", "key"),
    [("dashscope-qwen", "DASHSCOPE_API_KEY"), ("google-gemini", "GEMINI_API_KEY"), ("openai", "OPENAI_API_KEY")],
)
def test_rest_backend_authorization_is_bound_to_original_request(monkeypatch, name, key):
    from hermes_rubric import backends

    monkeypatch.setenv(key, "test-key")
    monkeypatch.setattr(backends, "_gemini_last_call_t", [0.0])
    with patch("urllib.request.urlopen") as urlopen:
        urlopen.return_value.__enter__.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":"result"}}]}'
        )
        assert backends.call("assessment input", backend=name) == "result"

    request = urlopen.call_args.args[0]
    assert request.get_header("Authorization") == "Bearer test-key"
    assert "Authorization" not in request.headers


def test_call_ollama_backend():
    """call() routes to ollama when specified."""
    from hermes_rubric import backends

    with patch.object(backends, "_call_ollama", return_value="ollama response") as mock_ollama:
        result = backends.call("test prompt", backend="ollama-local")
    mock_ollama.assert_called_once_with("test prompt", 2048)
    assert result == "ollama response"


@pytest.mark.parametrize(
    ("installed", "selected", "thinking"),
    [
        (["gemma3:12b", "qwen3.5:9b"], "qwen3.5:9b", {"think": False}),
        (["qwen3.5:4b"], "qwen3.5:4b", {"think": False}),
        (["qwen3.5:4b", "gemma3:4b"], "gemma3:4b", {}),
    ],
)
def test_call_ollama_uses_installed_model_options(installed, selected, thinking):
    import io
    import json
    from hermes_rubric import backends

    tags = io.BytesIO(json.dumps({"models": [{"name": name} for name in installed]}).encode())
    response = io.BytesIO(b'{"response":" result "}')
    with patch("urllib.request.urlopen", side_effect=[tags, response]) as urlopen:
        assert backends.call("rubric prompt", backend="ollama-local", max_tokens=64) == "result"

    assert urlopen.call_args_list[0].args[0] == "http://localhost:11434/api/tags"
    request = urlopen.call_args_list[1].args[0]
    assert request.full_url == "http://localhost:11434/api/generate"
    assert json.loads(request.data) == {
        "model": selected,
        "prompt": "rubric prompt",
        "stream": False,
        "options": {"num_predict": 64},
        **thinking,
    }


@pytest.mark.parametrize(
    ("model_override", "model", "sampling"),
    [
        (None, "gemini-3.5-flash-lite", {}),
        ("gemini-2.5-flash-lite", "gemini-2.5-flash-lite", {"temperature": 0}),
        ("gemini-4-neon", "gemini-4-neon", {}),
    ],
)
def test_call_gemini_posts_model_options(monkeypatch, model_override, model, sampling):
    import json
    from hermes_rubric import backends

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("HERMES_RUBRIC_GEMINI_MODEL", raising=False)
    if model_override is not None:
        monkeypatch.setenv("HERMES_RUBRIC_GEMINI_MODEL", model_override)
    monkeypatch.setattr(backends, "_gemini_last_call_t", [0.0])

    with patch("urllib.request.urlopen") as urlopen:
        urlopen.return_value.__enter__.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":" result "}}]}'
        )
        assert backends.call("rubric prompt", backend="google-gemini", max_tokens=64) == "result"

    req = urlopen.call_args.args[0]
    assert req.full_url == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert req.get_header("Authorization") == "Bearer test-key"
    assert json.loads(req.data) == {
        "model": model,
        "messages": [{"role": "user", "content": "rubric prompt"}],
        "max_tokens": 64,
        **sampling,
    }
    assert backends.gemini_model() == model


@pytest.mark.parametrize(
    "model_override, expected_model, expected_options",
    [
        (
            None,
            "gpt-6-luna",
            {"temperature": 0, "reasoning_effort": "none", "max_completion_tokens": 400},
        ),
        (
            "gpt-4o-mini",
            "gpt-4o-mini",
            {"temperature": 0, "seed": 42, "max_tokens": 400},
        ),
    ],
)
def test_call_openai_basic(monkeypatch, model_override, expected_model, expected_options):
    """The REST backend sends the model's request options and returns content."""
    import json as _json
    from hermes_rubric import backends

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://compatible.example/v1")
    if model_override is None:
        monkeypatch.delenv("HERMES_RUBRIC_OPENAI_MODEL", raising=False)
    else:
        monkeypatch.setenv("HERMES_RUBRIC_OPENAI_MODEL", model_override)
    captured = {}

    class _Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self):
            return _json.dumps({
                "choices": [{"message": {"content": '{"ok": true}'}}]
            }).encode()

    def fake_urlopen(req, timeout=300):
        captured["url"] = req.full_url
        captured["body"] = _json.loads(req.data)
        captured["auth"] = req.get_header("Authorization")
        return _Resp()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    out = backends.call("ping", backend="openai", max_tokens=400)

    assert out == '{"ok": true}'
    assert captured["url"] == "https://api.openai.com/v1/chat/completions"
    assert captured["body"] == {
        "model": expected_model,
        "messages": [{"role": "user", "content": "ping"}],
        **expected_options,
    }
    assert captured["auth"].startswith("Bearer ")


def test_call_openai_missing_key(monkeypatch):
    """OpenAI backend errors clearly when OPENAI_API_KEY is unset."""
    from hermes_rubric import backends

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY not set"):
        backends.call("ping", backend="openai")


def test_openai_model_default_and_override(monkeypatch):
    """openai_model() respects HERMES_RUBRIC_OPENAI_MODEL env var."""
    from hermes_rubric import backends

    monkeypatch.delenv("HERMES_RUBRIC_OPENAI_MODEL", raising=False)
    assert backends.openai_model() == "gpt-6-luna"

    monkeypatch.setenv("HERMES_RUBRIC_OPENAI_MODEL", "gpt-4o")
    assert backends.openai_model() == "gpt-4o"
