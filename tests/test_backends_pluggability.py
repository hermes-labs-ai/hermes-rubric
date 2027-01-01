"""Pluggability tests for the Backend Protocol + registry.

Covers Protocol enforcement, registry round-trip, lazy SDK imports,
mocked SDK call paths, backwards-compat, and entry-point discovery.
"""

import importlib
import json
import sys
import traceback
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _fresh_backends():
    """Reload backends module so registry state starts clean for the test."""
    if "hermes_rubric.backends" in sys.modules:
        del sys.modules["hermes_rubric.backends"]
    return importlib.import_module("hermes_rubric.backends")


# ---------------------------------------------------------------------------
# Protocol + registry
# ---------------------------------------------------------------------------


def test_register_rejects_class_missing_call():
    """A backend without callable `call` is rejected at register time."""
    from hermes_rubric import backends

    class Broken:
        name = "broken"
        def model_id(self): return "x"
        def availability(self): return True
        # no `call`

    with pytest.raises(TypeError, match="missing callable `call`"):
        backends.register(Broken())


def test_register_rejects_missing_name():
    from hermes_rubric import backends

    class Nameless:
        def call(self, p, m): return ""
        def model_id(self): return "x"
        def availability(self): return False

    with pytest.raises(TypeError, match="missing string `name`"):
        backends.register(Nameless())


def test_register_rejects_duplicate_unless_replace():
    from hermes_rubric import backends

    class Dummy:
        name = "dup-test-backend"
        def call(self, p, m): return "ok"
        def model_id(self): return "dummy"
        def availability(self): return True

    backends.register(Dummy())
    with pytest.raises(ValueError, match="already registered"):
        backends.register(Dummy())
    # replace=True allows override
    backends.register(Dummy(), replace=True)


def test_registry_round_trip_and_call():
    """register() -> get_backend() -> call() round-trip works."""
    from hermes_rubric import backends

    class Echo:
        name = "echo-test"
        def call(self, prompt, max_tokens): return f"echo:{prompt}"
        def model_id(self): return "echo-1"
        def availability(self): return True

    backends.register(Echo(), replace=True)
    assert "echo-test" in backends.list_backends()
    assert backends.get_backend("echo-test").model_id() == "echo-1"
    assert backends.call("hello", backend="echo-test") == "echo:hello"


def test_list_backends_includes_builtins():
    from hermes_rubric import backends

    names = backends.list_backends()
    for required in (
        "claude-cli", "ollama-local", "dashscope-qwen",
        "google-gemini", "openai", "openai-sdk", "google-genai",
    ):
        assert required in names


def test_get_backend_unknown_raises():
    from hermes_rubric import backends
    with pytest.raises(KeyError, match="not registered"):
        backends.get_backend("does-not-exist-xyz")


# ---------------------------------------------------------------------------
# Lazy SDK imports — critical invariant
# ---------------------------------------------------------------------------


def test_importing_backends_does_not_import_openai_sdk():
    """`import hermes_rubric.backends` must not transitively import openai."""
    # Drop any prior import so we test the cold-import case.
    for mod in list(sys.modules):
        if mod == "openai" or mod.startswith("openai."):
            del sys.modules[mod]
    if "hermes_rubric.backends" in sys.modules:
        del sys.modules["hermes_rubric.backends"]
    importlib.import_module("hermes_rubric.backends")
    assert "openai" not in sys.modules, "backends import leaked openai SDK"


def test_importing_backends_does_not_import_google_genai():
    for mod in list(sys.modules):
        if mod == "google.genai" or mod.startswith("google.genai."):
            del sys.modules[mod]
    if "hermes_rubric.backends" in sys.modules:
        del sys.modules["hermes_rubric.backends"]
    importlib.import_module("hermes_rubric.backends")
    assert "google.genai" not in sys.modules, (
        "backends import leaked google.genai SDK"
    )


def test_importing_top_level_package_does_not_import_sdks():
    """`import hermes_rubric` must also not transitively import either SDK."""
    for mod in list(sys.modules):
        if mod in ("openai", "google.genai") or \
           mod.startswith("openai.") or mod.startswith("google.genai."):
            del sys.modules[mod]
    for mod in list(sys.modules):
        if mod == "hermes_rubric" or mod.startswith("hermes_rubric."):
            del sys.modules[mod]
    importlib.import_module("hermes_rubric")
    assert "openai" not in sys.modules
    assert "google.genai" not in sys.modules


# ---------------------------------------------------------------------------
# Mocked SDK call paths
# ---------------------------------------------------------------------------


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
def test_openai_sdk_backend_invokes_sdk(
    monkeypatch, model_override, expected_model, expected_options,
):
    """The SDK forwards the model's request options with the same token limit."""
    from hermes_rubric import backends

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    if model_override is None:
        monkeypatch.delenv("HERMES_RUBRIC_OPENAI_SDK_MODEL", raising=False)
    else:
        monkeypatch.setenv("HERMES_RUBRIC_OPENAI_SDK_MODEL", model_override)

    captured = {}

    class FakeMessage:
        content = "sdk-response"

    class FakeChoice:
        message = FakeMessage()

    class FakeResp:
        choices = [FakeChoice()]

    class FakeCompletions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return FakeResp()

    class FakeChat:
        def __init__(self): self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self, api_key=None):
            captured["api_key"] = api_key
            self.chat = FakeChat()

    fake_openai = MagicMock()
    fake_openai.OpenAI = FakeClient
    monkeypatch.setitem(sys.modules, "openai", fake_openai)

    out = backends.call("hi sdk", backend="openai-sdk", max_tokens=400)
    assert out == "sdk-response"
    assert captured == {
        "api_key": "test-key",
        "model": expected_model,
        "messages": [{"role": "user", "content": "hi sdk"}],
        "extra_body": expected_options,
    }
    assert backends.openai_sdk_model() == expected_model


@pytest.mark.parametrize(
    ("base_url", "override", "endpoint", "model", "options"),
    [
        (
            None,
            None,
            "https://api.openai.com/v1",
            "gpt-6-luna",
            {"reasoning_effort": "none", "max_completion_tokens": 400},
        ),
        (
            "https://eu.api.openai.com/v1",
            None,
            "https://eu.api.openai.com/v1",
            "gpt-6-luna",
            {"reasoning_effort": "none", "max_completion_tokens": 400},
        ),
        (
            "https://gb.api.openai.com/v1",
            None,
            "https://gb.api.openai.com/v1",
            "gpt-6-luna",
            {"reasoning_effort": "none", "max_completion_tokens": 400},
        ),
        (
            "https://api.openai.com/v1",
            "gpt-4o",
            "https://api.openai.com/v1",
            "gpt-4o",
            {"seed": 42, "max_tokens": 400},
        ),
        (
            "https://ae.api.openai.com/v1",
            None,
            "https://ae.api.openai.com/v1",
            "gpt-5.6-luna",
            {"reasoning_effort": "none", "max_completion_tokens": 400},
        ),
        (
            "https://ae.api.openai.com/v1",
            "gpt-6-luna",
            "https://ae.api.openai.com/v1",
            "gpt-6-luna",
            {"reasoning_effort": "none", "max_completion_tokens": 400},
        ),
        (
            "https://api.openai.com.compatible.example/v1",
            None,
            "https://api.openai.com.compatible.example/v1",
            "gpt-4o-mini",
            {"seed": 42, "max_tokens": 400},
        ),
        (
            "https://compatible.example/llm/v1",
            None,
            "https://compatible.example/llm/v1",
            "gpt-4o-mini",
            {"seed": 42, "max_tokens": 400},
        ),
        (
            "https://compatible.example/llm/v1",
            "gpt-6-luna",
            "https://compatible.example/llm/v1",
            "gpt-6-luna",
            {"reasoning_effort": "none", "max_completion_tokens": 400},
        ),
        (
            "https://compatible.example/llm/v1",
            "gpt-5.6-luna",
            "https://compatible.example/llm/v1",
            "gpt-5.6-luna",
            {"reasoning_effort": "none", "max_completion_tokens": 400},
        ),
        (
            "https://compatible.example/llm/v1",
            "openai/gpt-6-luna",
            "https://compatible.example/llm/v1",
            "openai/gpt-6-luna",
            {"seed": 42, "max_tokens": 400},
        ),
        (
            "https://southcentralus.privatelink.api.openai.com/v1",
            None,
            "https://southcentralus.privatelink.api.openai.com/v1",
            "gpt-6-luna",
            {"reasoning_effort": "none", "max_completion_tokens": 400},
        ),
        (
            "https://southcentralus.privatelink.api.openai.com/v1",
            "gpt-6-luna",
            "https://southcentralus.privatelink.api.openai.com/v1",
            "gpt-6-luna",
            {"reasoning_effort": "none", "max_completion_tokens": 400},
        ),
        (
            "https://southcentralus.privatelink.api.openai.com/v1",
            "gpt-4o",
            "https://southcentralus.privatelink.api.openai.com/v1",
            "gpt-4o",
            {"seed": 42, "max_tokens": 400},
        ),
    ],
)
def test_openai_sdk_chat_completions_wire(
    monkeypatch, base_url, override, endpoint, model, options,
):
    """Exercise SDK serialization and base-URL handling without network access."""
    openai = pytest.importorskip("openai")
    try:
        import httpx
    except ModuleNotFoundError as exc:
        # Newer OpenAI SDKs can install httpx2 alone.
        if exc.name != "httpx":
            raise
        import httpx2 as httpx

    from hermes_rubric import backends

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    for name, value in (
        ("OPENAI_BASE_URL", base_url),
        ("HERMES_RUBRIC_OPENAI_SDK_MODEL", override),
    ):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": " result "}}]},
        )

    real_openai = openai.OpenAI
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(
            openai, "OpenAI", lambda **kwargs: real_openai(http_client=client, **kwargs),
        )
        assert backends.call("ping", backend="openai-sdk", max_tokens=400) == "result"

    assert backends.openai_sdk_model() == model
    request, = requests
    assert request.method == "POST"
    assert str(request.url) == f"{endpoint}/chat/completions"
    assert json.loads(request.content) == {
        "messages": [{"role": "user", "content": "ping"}],
        "model": model,
        "temperature": 0,
        **options,
    }


@pytest.mark.parametrize(
    "base_url, model",
    [
        # https://developers.openai.com/api/docs/guides/data-residency
        ("https://api.openai.com/v1", "gpt-6-luna"),
        ("https://us.api.openai.com/v1", "gpt-6-luna"),
        ("https://eu.api.openai.com/v1", "gpt-6-luna"),
        ("https://au.api.openai.com/v1", "gpt-6-luna"),
        ("https://ca.api.openai.com/v1", "gpt-6-luna"),
        ("https://jp.api.openai.com/v1", "gpt-6-luna"),
        ("https://in.api.openai.com/v1", "gpt-6-luna"),
        ("https://sg.api.openai.com/v1", "gpt-6-luna"),
        ("https://kr.api.openai.com/v1", "gpt-6-luna"),
        ("https://gb.api.openai.com/v1", "gpt-6-luna"),
        ("https://ae.api.openai.com/v1", "gpt-5.6-luna"),
        # https://developers.openai.com/api/docs/guides/private-link
        ("https://southcentralus.privatelink.api.openai.com/v1", "gpt-6-luna"),
        ("https://westus.privatelink.api.openai.com/v1", "gpt-6-luna"),
        ("https://eastus2.privatelink.api.openai.com/v1", "gpt-6-luna"),
        ("https://spaincentral.privatelink.api.openai.com/v1", "gpt-6-luna"),
        ("https://privatelink.enterprise.unified-1.api.openai.com/v1", "gpt-6-luna"),
        # One trailing dot names the same host.
        ("https://api.openai.com./v1", "gpt-6-luna"),
        ("https://ae.api.openai.com./v1", "gpt-5.6-luna"),
        ("https://southcentralus.privatelink.api.openai.com./v1", "gpt-6-luna"),
        # Hosts that only look like OpenAI's.
        ("https://api.openai.com.evil.example./v1", "gpt-4o-mini"),
        ("https://privatelink.api.openai.com.evil.example/v1", "gpt-4o-mini"),
        ("https://evil-api.openai.com.example/v1", "gpt-4o-mini"),
        ("https://fakeapi.openai.com/v1", "gpt-4o-mini"),
        ("https://api-openai.com/v1", "gpt-4o-mini"),
        ("https://api.openai.com@evil.example/v1", "gpt-4o-mini"),
        # urlsplit rejects this one and would repeat the password.
        ("https://user:password\uff0f@gateway.invalid/v1", "gpt-4o-mini"),
        ("https://evil.example/api.openai.com/v1", "gpt-4o-mini"),
    ],
)
def test_openai_sdk_default_model_by_host(monkeypatch, base_url, model):
    from hermes_rubric import backends

    monkeypatch.setenv("OPENAI_BASE_URL", base_url)
    monkeypatch.delenv("HERMES_RUBRIC_OPENAI_SDK_MODEL", raising=False)
    assert backends.openai_sdk_model() == model


@pytest.mark.parametrize(
    "base_url",
    [
        "https://user:private-marker@evil\uff0f.api.openai.com/v1",
        "https://user:private-marker@\u2100.invalid/v1",
        "https://user:private-marker@127.0.0.1:notaport/v1",
        "https://user:private-marker@[::1/v1",
        "https://user:private-marker@[zz]/v1",
        # An unescaped slash makes the parser read the password as a port.
        "https://user:private-marker/v1@gateway.invalid/",
        "https://user:12private-marker",
    ],
)
def test_malformed_openai_address_never_shows_its_password(
    monkeypatch, capsys, tmp_path, base_url,
):
    pytest.importorskip("openai")
    from hermes_rubric import backends, cli

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", base_url)
    monkeypatch.delenv("HERMES_RUBRIC_OPENAI_SDK_MODEL", raising=False)
    assert backends.openai_sdk_model() == "gpt-4o-mini"

    with pytest.raises(RuntimeError, match="Check OPENAI_BASE_URL") as caught:
        backends.call("ping", backend="openai-sdk")
    assert "private-marker" not in "".join(traceback.format_exception(caught.value))

    note = tmp_path / "note.md"
    note.write_text("Hello.")
    monkeypatch.setattr(sys, "argv", [
        "hermes-rubric", "--target", str(note), "--context", str(note),
        "--intent", "check", "--backend", "openai-sdk", "--verbose",
    ])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 2
    output = capsys.readouterr()
    assert "Check OPENAI_BASE_URL" in output.err
    assert "private-marker" not in output.out + output.err


@pytest.mark.parametrize(
    "proxy, key",
    [
        ("http:/user:private-marker@proxy.invalid:1", "test-key"),
        ("http://user:private-marker", "test-key"),
        ("", "private-marker\n"),
    ],
)
def test_malformed_proxy_or_key_is_never_shown(monkeypatch, proxy, key):
    from hermes_rubric import backends

    monkeypatch.setenv("OPENAI_API_KEY", key)
    # Port 9 on this machine. The request must fail before it connects.
    monkeypatch.setattr(backends, "_OPENAI_URL", "https://127.0.0.1:9/v1/chat/completions")
    for name in ("https_proxy", "HTTPS_PROXY"):
        monkeypatch.setenv(name, proxy)
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    # urllib keeps the proxy settings of its first request.
    monkeypatch.setattr("urllib.request._opener", None)

    with pytest.raises(RuntimeError, match="could not start") as caught:
        backends.call("ping", backend="openai")
    assert "private-marker" not in "".join(traceback.format_exception(caught.value))


def test_openai_sdk_start_keeps_package_errors(monkeypatch):
    from hermes_rubric import backends

    def broken(**kwargs):
        raise TypeError("unexpected keyword argument 'proxies'")

    fake_openai = MagicMock()
    fake_openai.OpenAI = broken
    monkeypatch.setitem(sys.modules, "openai", fake_openai)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    with pytest.raises(TypeError, match="proxies"):
        backends.call("ping", backend="openai-sdk")


def test_openai_sdk_backend_missing_sdk(monkeypatch):
    """When the openai SDK is not installed, raise an informative RuntimeError."""
    from hermes_rubric import backends

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    # Block the import: ensure `import openai` fails inside the call path.
    monkeypatch.setitem(sys.modules, "openai", None)
    with pytest.raises(RuntimeError, match="openai SDK not installed"):
        backends.call("hi", backend="openai-sdk")


def test_openai_sdk_backend_missing_key(monkeypatch):
    from hermes_rubric import backends

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    # Stub openai so we get past the import guard and into the key check.
    fake_openai = MagicMock()
    fake_openai.OpenAI = MagicMock()
    monkeypatch.setitem(sys.modules, "openai", fake_openai)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY not set"):
        backends.call("hi", backend="openai-sdk")


@pytest.mark.parametrize(
    ("model_override", "model", "sampling"),
    [
        (None, "gemini-3.5-flash-lite", {}),
        ("models/gemini-2.5-flash-lite", "models/gemini-2.5-flash-lite", {"temperature": 0}),
    ],
)
def test_google_genai_backend_invokes_sdk(monkeypatch, model_override, model, sampling):
    from hermes_rubric import backends

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.delenv("HERMES_RUBRIC_GOOGLE_GENAI_MODEL", raising=False)
    if model_override is not None:
        monkeypatch.setenv("HERMES_RUBRIC_GOOGLE_GENAI_MODEL", model_override)

    fake_genai = MagicMock()
    client_context = fake_genai.Client.return_value
    generate_content = client_context.__enter__.return_value.models.generate_content
    generate_content.return_value.text = " gemini-sdk-response "
    fake_google = MagicMock()
    fake_google.genai = fake_genai
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)

    out = backends.call("hi gemini", backend="google-genai", max_tokens=64)
    assert out == "gemini-sdk-response"
    fake_genai.Client.assert_called_once_with(api_key="test-key", vertexai=False)
    generate_content.assert_called_once_with(
        model=model, contents="hi gemini", config={"max_output_tokens": 64, **sampling},
    )
    client_context.__exit__.assert_called_once()
    assert backends.google_genai_model() == model


def test_google_genai_backend_missing_sdk(monkeypatch):
    from hermes_rubric import backends
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setitem(sys.modules, "google.genai", None)
    with pytest.raises(RuntimeError, match="google-genai SDK not installed"):
        backends.call("hi", backend="google-genai")


# ---------------------------------------------------------------------------
# Backwards-compat sentinel
# ---------------------------------------------------------------------------


def test_backwards_compat_claude_cli_call_routes_through_underscore_helper():
    """`call(..., backend="claude-cli")` still delegates to `_call_claude_cli`."""
    from hermes_rubric import backends

    with patch.object(backends, "_call_claude_cli", return_value="legacy-ok") as mock_claude:
        result = backends.call("test prompt", backend="claude-cli")
    mock_claude.assert_called_once_with("test prompt", 2048)
    assert result == "legacy-ok"


def test_backwards_compat_call_signature_unchanged():
    """`call(prompt, backend, max_tokens)` keyword/positional invocations still work."""
    from hermes_rubric import backends
    with patch.object(backends, "_call_ollama", return_value="positional"):
        # Positional max_tokens still accepted (3rd positional arg).
        out = backends.call("p", "ollama-local", 1024)
    assert out == "positional"


def test_backwards_compat_backend_alias_still_exported():
    """The pre-pluggability `Backend` Literal alias is still importable."""
    from hermes_rubric import backends
    # Both names should exist; Backend is an alias of BackendName.
    assert hasattr(backends, "Backend")
    assert hasattr(backends, "BackendName")


# ---------------------------------------------------------------------------
# Entry-point discovery
# ---------------------------------------------------------------------------


def test_entry_point_discovery_registers_third_party_backend(monkeypatch):
    """A fake entry-point becomes a callable backend after lazy load."""
    backends = _fresh_backends()

    class FakePluginBackend:
        name = "fake-plugin"
        def call(self, prompt, max_tokens): return f"plugin:{prompt}"
        def model_id(self): return "fake-1"
        def availability(self): return True

    class FakeEP:
        name = "fake-plugin"
        def load(self): return FakePluginBackend  # class; registry will instantiate

    def fake_entry_points(*, group=None):
        if group == "hermes_rubric.backends":
            return [FakeEP()]
        return []

    monkeypatch.setattr("importlib.metadata.entry_points", fake_entry_points)
    # Force a fresh entry-point scan.
    backends._ENTRY_POINTS_LOADED = False

    assert "fake-plugin" in backends.list_backends()
    assert backends.call("hi", backend="fake-plugin") == "plugin:hi"


def test_entry_point_load_failure_warns_not_crashes(monkeypatch):
    """A broken third-party plugin must surface as a warning, not a crash."""
    backends = _fresh_backends()

    class BrokenEP:
        name = "broken-plugin"
        def load(self): raise ImportError("simulated broken plugin")

    def fake_entry_points(*, group=None):
        if group == "hermes_rubric.backends":
            return [BrokenEP()]
        return []

    monkeypatch.setattr("importlib.metadata.entry_points", fake_entry_points)
    backends._ENTRY_POINTS_LOADED = False

    with pytest.warns(UserWarning, match="failed to load backend entry-point"):
        names = backends.list_backends()

    # Built-ins still registered; broken plugin not present.
    assert "claude-cli" in names
    assert "broken-plugin" not in names


# ---------------------------------------------------------------------------
# Live SkipIf tests (only run when SDK installed AND opt-in env set)
# ---------------------------------------------------------------------------


def _has_openai_sdk() -> bool:
    try:
        import openai  # noqa: F401
        return True
    except ModuleNotFoundError:
        return False


def _has_google_genai() -> bool:
    try:
        import google.genai  # noqa: F401
        return True
    except ModuleNotFoundError:
        return False


@pytest.mark.skipif(
    not _has_openai_sdk() or not __import__("os").environ.get("HERMES_RUBRIC_OPENAI_LIVE"),
    reason="openai SDK + HERMES_RUBRIC_OPENAI_LIVE=1 required",
)
def test_openai_sdk_live():  # pragma: no cover
    from hermes_rubric import backends
    out = backends.call("ping", backend="openai-sdk", max_tokens=8)
    assert isinstance(out, str) and out


@pytest.mark.skipif(
    not _has_google_genai() or not __import__("os").environ.get("HERMES_RUBRIC_GEMINI_LIVE"),
    reason="google-genai SDK + HERMES_RUBRIC_GEMINI_LIVE=1 required",
)
def test_google_genai_live():  # pragma: no cover
    from hermes_rubric import backends
    out = backends.call("Reply with the word pong.", backend="google-genai", max_tokens=128)
    assert isinstance(out, str) and out
