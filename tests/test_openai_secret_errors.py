"""OpenAI errors must not repeat a malformed address, proxy or key.

Each case runs the real HTTP code of one backend offline and looks for a marker
in the message, the traceback and the command-line output. Ordinary errors must
keep their text.
"""
import ssl
import sys
import threading
import traceback
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from hermes_rubric import backends, cli

MARKER = "private-marker"
# Port 1 on this machine. No case may reach another host.
CLOSED = "127.0.0.1:1"

ADDRESSES = [
    # One slash missing, or no host at all.
    f"https:/user:{MARKER}@gateway.invalid/v1",
    f"http:/user:{MARKER}@gateway.invalid/v1",
    f"https:user:{MARKER}@gateway.invalid/v1",
    f"https:///user:{MARKER}@gateway.invalid/v1",
    f"user:{MARKER}@gateway.invalid/v1",
    f"//user:{MARKER}@gateway.invalid/v1",
    f"htps://user:{MARKER}@gateway.invalid/v1",
    f"https//user:{MARKER}@gateway.invalid/v1",
    f"https://user:{MARKER}@/v1",
    # Characters that end the password early or make it look like a port.
    f"https://user:{MARKER}/x@{CLOSED}/v1",
    f"https://user:12{MARKER}",
    f"https://user:{MARKER}\n@{CLOSED}/v1",
    f"https://user:{MARKER}\u2100@{CLOSED}/v1",
    # A bad host or port beside a good password.
    f"https://user:{MARKER}@evil\uff0f.api.openai.com/v1",
    f"https://user:{MARKER}@127.0.0.1:notaport/v1",
    f"https://user:{MARKER}@127.0.0.1:99999/v1",
    f"https://user:{MARKER}@[::1/v1",
    f"https://user:{MARKER}@[zz]/v1",
    f"https://user:{MARKER}@a..b.invalid/v1",
    MARKER,
]
PROXIES = [
    f"http:/user:{MARKER}@{CLOSED}",
    f"user:{MARKER}@{CLOSED}",
    f"http://user:{MARKER}",
    f"ftp://user:{MARKER}@{CLOSED}",
    f"{MARKER}:/x@{CLOSED}",
    f"{MARKER}://{CLOSED}",
    f"http://user:{MARKER}/x@{CLOSED}",
    f"http://user:{MARKER}@127.0.0.1:port",
    f"http://user:{MARKER}\uff0f@{CLOSED}",
    f"http://user:{MARKER}\n@{CLOSED}",
    f"http://user:{MARKER}@[::1",
    f"http://user:{MARKER}@{CLOSED}",
]
KEYS = [
    f"{MARKER} ", f"{MARKER}\t", f"{MARKER}\n", f"{MARKER}\r\nX-Other: y",
    f" {MARKER}", f"{MARKER}\x01", f"{MARKER}\u2019",
]
# The `openai` backend has a fixed address, so only the SDK reads OPENAI_BASE_URL.
CASES = (
    [("openai-sdk", "OPENAI_BASE_URL", value) for value in ADDRESSES]
    + [(name, "https_proxy", v) for name in ("openai", "openai-sdk") for v in PROXIES]
    + [(name, "OPENAI_API_KEY", v) for name in ("openai", "openai-sdk") for v in KEYS]
)


@pytest.fixture
def offline(monkeypatch):
    for name in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)
    for name in ("HERMES_RUBRIC_OPENAI_MODEL", "HERMES_RUBRIC_OPENAI_SDK_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    # urllib keeps the proxy settings of its first request.
    monkeypatch.setattr("urllib.request._opener", None)

    def use(url):
        monkeypatch.setattr(backends, "_OPENAI_URL", url)
        monkeypatch.setenv("OPENAI_BASE_URL", url)

    use(f"https://{CLOSED}/v1")
    return use


class _Reply(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        body = b'{"error": {"message": "ordinary reply text", "code": "some_code"}}'
        self.send_response(int(self.path.split("/")[1]))
        if "damaged-gzip" in self.path:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = HTTPServer(("127.0.0.1", 0), _Reply)
    thread = threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    yield f"127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    thread.join()
    httpd.server_close()


def _command_line(monkeypatch, capsys, tmp_path, backend):
    note = tmp_path / "note.md"
    note.write_text("Hello.")
    monkeypatch.setattr(sys, "argv", [
        "hermes-rubric", "--target", str(note), "--context", str(note),
        "--intent", "check", "--backend", backend, "--verbose",
    ])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 2
    output = capsys.readouterr()
    return output.out + output.err


@pytest.mark.parametrize("backend, setting, value", CASES)
def test_malformed_setting_is_not_shown(
    monkeypatch, capsys, tmp_path, offline, server, backend, setting, value,
):
    if backend == "openai-sdk":
        pytest.importorskip("openai")
    if setting == "OPENAI_API_KEY":
        # The SDK checks the key only after it has connected.
        offline(f"http://{server}/401")
    monkeypatch.setenv(setting, value)

    with pytest.raises(Exception) as caught:
        backends.call("ping", backend=backend)
    shown = str(caught.value) + "".join(traceback.format_exception(caught.value))
    shown += _command_line(monkeypatch, capsys, tmp_path, backend)
    # Some parsers change the case.
    assert MARKER not in shown.lower()


@pytest.mark.parametrize("backend", ["openai", "openai-sdk"])
def test_hidden_error_names_the_settings(
    monkeypatch, capsys, tmp_path, offline, server, backend,
):
    if backend == "openai-sdk":
        pytest.importorskip("openai")
    offline(f"http://{server}/401")
    monkeypatch.setenv("OPENAI_API_KEY", f"{MARKER}\n")
    with pytest.raises(RuntimeError, match="could not be made") as caught:
        backends.call("ping", backend=backend)
    assert caught.value.__cause__ is None and caught.value.__context__ is None
    output = _command_line(monkeypatch, capsys, tmp_path, backend)
    assert "OPENAI_API_KEY" in output and "proxy settings" in output
    assert ("OPENAI_BASE_URL" in output) == (backend == "openai-sdk")


@pytest.mark.parametrize("link", ["direct", "cause", "context", "reason"])
def test_unknown_error_is_hidden_wherever_it_is_chained(link):
    class NewError(Exception):
        pass

    def send():
        if link == "direct":
            raise NewError(MARKER)
        if link == "reason":
            raise urllib.error.URLError(MARKER)
        try:
            raise NewError(MARKER)
        except NewError as e:
            if link == "cause":
                raise ConnectionError("refused") from e
            raise ConnectionError("refused")

    with pytest.raises(RuntimeError, match="could not be made") as caught:
        backends._without_secrets(send, "the settings")
    assert MARKER not in "".join(traceback.format_exception(caught.value))


@pytest.mark.parametrize("backend", ["openai", "openai-sdk"])
@pytest.mark.parametrize("status", [401, 429, 500, 503])
def test_http_errors_keep_their_text(offline, server, backend, status):
    if backend == "openai-sdk":
        pytest.importorskip("openai")
    offline(f"http://{server}/{status}")
    with pytest.raises(Exception, match=f"{status}.*ordinary reply text"):
        backends.call("ping", backend=backend)


@pytest.mark.parametrize("backend", ["openai", "openai-sdk"])
def test_error_that_the_caller_is_handling_changes_nothing(
    monkeypatch, offline, server, backend,
):
    if backend == "openai-sdk":
        pytest.importorskip("openai")
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    offline(f"http://{server}/503")
    # A caller can fall back to OpenAI while it handles another backend's error.
    try:
        raise RuntimeError("another backend failed")
    except RuntimeError:
        with pytest.raises(Exception, match="503.*ordinary reply text"):
            backends.call("ping", backend=backend)
    if backend == "openai":
        assert waits == [5, 15, 30]


def test_damaged_compressed_reply_is_not_blamed_on_the_settings(offline, server):
    openai = pytest.importorskip("openai")
    offline(f"http://{server}/200/damaged-gzip")
    with pytest.raises(openai.APIConnectionError) as caught:
        backends.call("ping", backend="openai-sdk")
    assert "DecodingError" in "".join(traceback.format_exception(caught.value))


@pytest.mark.parametrize("backend", ["openai", "openai-sdk"])
@pytest.mark.parametrize("fault", ["network", "tls"])
def test_connection_errors_keep_their_cause(offline, server, backend, fault):
    if backend == "openai-sdk":
        openai = pytest.importorskip("openai")
        expected = openai.APIConnectionError
    else:
        expected = RuntimeError
    if fault == "tls":
        # This server does not speak TLS.
        offline(f"https://{server}/v1")
    with pytest.raises(expected) as caught:
        backends.call("ping", backend=backend)
    assert "could not be made" not in str(caught.value)
    causes, error = [], caught.value
    while error is not None:
        causes.append(type(error))
        error = error.__cause__ or error.__context__
    wanted = ssl.SSLError if fault == "tls" else ConnectionRefusedError
    assert any(issubclass(cause, wanted) for cause in causes)


def test_missing_certificate_file_is_not_blamed_on_the_address(monkeypatch, offline, tmp_path):
    openai = pytest.importorskip("openai")
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing.pem"))
    # Older HTTP packages ignore a missing file and fail to connect instead.
    with pytest.raises((FileNotFoundError, openai.APIConnectionError)):
        backends.call("ping", backend="openai-sdk")

    def missing_file():
        raise FileNotFoundError(2, "No such file or directory")

    with pytest.raises(FileNotFoundError, match="No such file"):
        backends._without_secrets(missing_file, "the settings")
