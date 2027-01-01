"""Run the OpenAI backends against a local server that has retired GPT-4o mini."""

import json
import threading
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from hermes_rubric import backends

RETIRED = "gpt-4o-mini"
PRIVATE_MARKER = "private-marker-7f3a"


@pytest.fixture
def openai_server(monkeypatch):
    """Serve Chat Completions on a free local port and record each request."""
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(request)
            if request["model"] == RETIRED:
                status = 404
                reply = {"error": {
                    "message": f"The model `{RETIRED}` has been deprecated. {PRIVATE_MARKER}",
                    "type": "invalid_request_error",
                    "param": None,
                    "code": "model_not_found",
                }}
            elif request["model"] == "wrong-path":
                status, reply = 404, {"error": {"message": "Unknown URL", "code": None}}
            else:
                status = 200
                reply = {"choices": [{"message": {"content": "scored"}}]}
            body = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}/v1"
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", base_url)
    # urllib prefers the lowercase name when both are set.
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.delenv("HERMES_RUBRIC_OPENAI_MODEL", raising=False)
    monkeypatch.delenv("HERMES_RUBRIC_OPENAI_SDK_MODEL", raising=False)
    monkeypatch.setattr(backends, "_OPENAI_URL", f"{base_url}/chat/completions")
    yield requests
    server.shutdown()
    thread.join()
    server.server_close()


def test_rest_default_works_after_retirement(openai_server):
    assert backends.call("ping", backend="openai") == "scored"
    assert [request["model"] for request in openai_server] == ["gpt-6-luna"]


@pytest.mark.parametrize(
    "backend, env_var",
    [
        ("openai", "HERMES_RUBRIC_OPENAI_MODEL"),
        ("openai-sdk", "HERMES_RUBRIC_OPENAI_SDK_MODEL"),
    ],
)
def test_retired_model_error_says_what_to_change(openai_server, monkeypatch, backend, env_var):
    if backend == "openai-sdk":
        pytest.importorskip("openai")
    monkeypatch.setenv(env_var, RETIRED)

    with pytest.raises(RuntimeError) as caught:
        backends.call("ping", backend=backend)

    message = str(caught.value)
    assert f"model '{RETIRED}' is not available" in message
    assert f"Set {env_var} " in message
    assert "Scores can differ between models" in message
    assert "developers.openai.com/api/docs/deprecations" in message
    # The provider's reply can contain private text. Keep it out of the error.
    assert PRIVATE_MARKER not in message
    assert PRIVATE_MARKER not in "".join(traceback.format_exception(caught.value))
    # No retry and no silent switch to another model.
    assert [request["model"] for request in openai_server] == [RETIRED]


def test_other_404_keeps_the_provider_error(openai_server, monkeypatch):
    monkeypatch.setenv("HERMES_RUBRIC_OPENAI_MODEL", "wrong-path")

    with pytest.raises(RuntimeError, match=r"HTTP 404.*Unknown URL") as caught:
        backends.call("ping", backend="openai")

    assert "not available" not in str(caught.value)
