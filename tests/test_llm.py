import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from acagent.errors import LLMError
from acagent.llm import ANTHROPIC_VERSION, AnthropicClient


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("content-length", "0"))
        raw = self.rfile.read(length)
        state = self.server.state
        state["captured"] = {
            "headers": {key.lower(): value for key, value in self.headers.items()},
            "body": json.loads(raw.decode("utf-8")),
        }
        payload = json.dumps(state["body"]).encode("utf-8")
        self.send_response(state["status"])
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):  # keep test output quiet
        return None


def _no_proxy(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")


@pytest.fixture
def api(monkeypatch):
    _no_proxy(monkeypatch)
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    server.state = {"status": 200, "body": {}, "captured": None}
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _url(server):
    return f"http://127.0.0.1:{server.server_address[1]}/v1/messages"


def test_sends_the_expected_request(api):
    api.state["body"] = {"stop_reason": "tool_use", "content": [{"type": "text", "text": "ok"}]}
    client = AnthropicClient(api_key="test-key", model="claude-test", max_tokens=123, url=_url(api), timeout=5)
    tools = [{"name": "t", "description": "d", "input_schema": {"type": "object", "properties": {}}}]
    reply = client.complete(system="be brief", messages=[{"role": "user", "content": "hi"}], tools=tools)

    sent = api.state["captured"]
    assert sent["headers"]["x-api-key"] == "test-key"
    assert sent["headers"]["anthropic-version"] == ANTHROPIC_VERSION
    assert sent["body"]["model"] == "claude-test"
    assert sent["body"]["max_tokens"] == 123
    assert sent["body"]["system"] == "be brief"
    assert sent["body"]["tools"][0]["name"] == "t"
    assert reply.stop_reason == "tool_use"
    assert reply.text() == "ok"


def test_http_errors_become_llm_errors(api):
    api.state["status"] = 401
    api.state["body"] = {"error": {"message": "invalid x-api-key"}}
    client = AnthropicClient(api_key="bad", url=_url(api), timeout=5)
    with pytest.raises(LLMError, match="HTTP 401"):
        client.complete(system="s", messages=[], tools=[])


def test_unreachable_host_becomes_llm_error(monkeypatch):
    _no_proxy(monkeypatch)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    client = AnthropicClient(api_key="k", url=f"http://127.0.0.1:{port}/v1/messages", timeout=2)
    with pytest.raises(LLMError, match="could not reach"):
        client.complete(system="s", messages=[], tools=[])


def test_missing_key_is_rejected(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY"):
        AnthropicClient()
