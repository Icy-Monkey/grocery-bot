"""Tests for ai/ollama.py with a tiny fake Ollama server (no model, no internet)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ai.ollama import OllamaReader


class FakeOllama(BaseHTTPRequestHandler):
    reply = {"action": "add", "items": ["eggs"], "price": None, "split": None}
    requests: list = []

    def do_GET(self):
        self._send({"models": [{"name": "qwen2.5:3b", "model": "qwen2.5:3b"}]})

    def do_POST(self):
        FakeOllama.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self._send({"message": {"role": "assistant", "content": json.dumps(FakeOllama.reply)}})

    def _send(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep test output quiet
        pass


@pytest.fixture
def fake_url():
    server = HTTPServer(("127.0.0.1", 0), FakeOllama)  # port 0: any free port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    FakeOllama.requests = []
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_reads_the_models_answer(fake_url):
    reader = OllamaReader("qwen2.5:3b", fake_url)
    assert reader.read("we're out of eggs") == FakeOllama.reply
    sent = FakeOllama.requests[0]
    assert sent["model"] == "qwen2.5:3b" and sent["format"]["required"] == ["action", "items", "price", "split"]
    assert sent["messages"][-1] == {"role": "user", "content": "we're out of eggs"}


def test_check_finds_the_model(fake_url):
    assert OllamaReader("qwen2.5:3b", fake_url).check() is None
    assert "ollama pull llama3.2" in OllamaReader("llama3.2", fake_url).check()


def test_not_running_means_none_not_a_crash():
    reader = OllamaReader("qwen2.5:3b", "http://127.0.0.1:9", timeout_seconds=1)  # nothing listens on port 9
    assert reader.read("add milk") is None
    assert "isn't running" in reader.check()
