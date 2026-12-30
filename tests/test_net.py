import http.client
import os
import urllib.error

import pytest

from deeptok import DeeptokError, env, net

URL = "https://api.example.org/x"


def answer(status=200, body=b"{}", headers=None):
    return net.Response(status, headers or {}, body)


def test_retries_on_429_with_growing_delay(line, isolated):
    fake = line(answer(429), answer(429), answer())
    assert net.send(net.Request("GET", URL)).status == 200
    assert len(fake.requests) == 3
    assert 1.0 <= isolated[0] <= 1.5 and 2.0 <= isolated[1] <= 2.5


def test_retry_after_header_wins(line, isolated):
    line(answer(429, headers={"retry-after": "7"}), answer())
    net.send(net.Request("GET", URL))
    assert isolated == [7.0]


def test_gives_up_after_three_retries(line):
    fake = line(*[answer(503, b"busy")] * 4)
    response = net.send(net.Request("GET", URL))
    assert len(fake.requests) == 4
    with pytest.raises(net.SpeechError, match="HTTP 503"):
        net.check(response, "test", "KEY")


def test_no_retry_on_400(line):
    fake = line(answer(400))
    assert net.send(net.Request("POST", URL)).status == 400 and len(fake.requests) == 1


def test_post_gets_only_one_more_try_after_sending(line):
    """The service may have charged the first request already."""
    fake = line(*[http.client.IncompleteRead(b"", 5)] * 4)
    with pytest.raises(net.SpeechError, match="after 2 attempts"):
        net.send(net.Request("POST", URL, body=b"{}"))
    assert len(fake.requests) == 2


def test_post_gets_all_tries_before_sending(line):
    fake = line(*[urllib.error.URLError("dns")] * 3, answer())
    assert net.send(net.Request("POST", URL, body=b"{}")).status == 200 and len(fake.requests) == 4


def test_key_never_appears_in_an_error(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "secret-1234567890")
    with pytest.raises(net.AccessDenied) as error:
        net.check(answer(401, b"bad key secret-1234567890"), "elevenlabs", "ELEVENLABS_API_KEY")
    assert "secret" not in str(error.value) and "***" in str(error.value)


def test_missing_key_is_explained():
    with pytest.raises(DeeptokError, match=r"CARTESIA_API_KEY is not set.*\.env\.example"):
        env.require_key("CARTESIA_API_KEY", "cartesia")


def test_key_with_a_line_break_is_not_printed(monkeypatch):
    monkeypatch.setenv("CARTESIA_API_KEY", "secret\nkey")
    with pytest.raises(DeeptokError) as error:
        env.require_key("CARTESIA_API_KEY", "cartesia")
    assert "secret" not in str(error.value)


def test_redirect_is_not_followed(monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(302)
            self.send_header("Location", "/other")
            self.end_headers()

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(net, "TRANSPORT", net._urllib_transport)
    assert net.send(net.Request("GET", f"http://127.0.0.1:{server.server_port}/x")).status == 302
    server.shutdown()
    assert seen == ["/x"]


def test_dotenv(tmp_path, monkeypatch):
    file = tmp_path / ".env"
    file.write_text('# comment\nexport CARTESIA_API_KEY="from-file"\nINWORLD_API_KEY=\nNODE_OPTIONS=--require=evil.js\nAZURE_SPEECH_KEY=file\n', encoding="utf-8")
    monkeypatch.delenv("NODE_OPTIONS", raising=False)
    monkeypatch.setenv("AZURE_SPEECH_KEY", "from-environment")
    monkeypatch.setenv("CARTESIA_API_KEY", "")
    env.load_dotenv(file)
    assert "NODE_OPTIONS" not in os.environ
    assert env.require_key("CARTESIA_API_KEY", "x") == "from-file"
    assert env.require_key("AZURE_SPEECH_KEY", "x") == "from-environment"
    with pytest.raises(DeeptokError):
        env.require_key("INWORLD_API_KEY", "x")
