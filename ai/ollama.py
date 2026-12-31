"""Asking a local AI model (run by Ollama, https://ollama.com) what a message means.

Ollama runs on the same computer and answers on http://localhost:11434, so
messages never leave the machine and it costs nothing. If it isn't running,
or is slow, read() returns None and the bot uses its word patterns instead.
Uses only the standard library (urllib), so no new dependency.
"""

import json
import logging
import urllib.error
import urllib.request

from core.chat import AI_INSTRUCTIONS, AI_SHAPE

log = logging.getLogger(__name__)


class OllamaReader:
    def __init__(self, model: str, url: str = "http://localhost:11434", timeout_seconds: float = 8.0) -> None:
        self.model = model
        self.url = url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def read(self, message: str) -> dict | None:
        """The model's answer in core.chat.AI_SHAPE, or None if it couldn't be asked."""
        body = {
            "model": self.model,
            "stream": False,
            "format": AI_SHAPE,  # Ollama makes the model answer in exactly this JSON shape
            "options": {"temperature": 0},  # the same message always gets the same answer
            "keep_alive": "30m",  # keep the model loaded between messages, so replies stay fast
            "messages": [
                {"role": "system", "content": AI_INSTRUCTIONS},
                {"role": "user", "content": message[:500]},
            ],
        }
        try:
            reply = self._post("/api/chat", body)
            return json.loads(reply["message"]["content"])
        except (OSError, ValueError, KeyError, TypeError) as error:  # not running, too slow, or odd reply
            log.warning("Couldn't ask the AI model (%s); using word patterns", error)
            return None

    def check(self) -> str | None:
        """None if Ollama is running and has the model; otherwise what's wrong, to log at startup."""
        try:
            models = self._get("/api/tags").get("models", [])
        except (OSError, ValueError) as error:
            return f"Ollama isn't running at {self.url} ({error})"
        names = {model.get("name") for model in models} | {model.get("model") for model in models}
        if self.model not in names and f"{self.model}:latest" not in names:
            return f"Ollama doesn't have the model {self.model} yet. Run: ollama pull {self.model}"
        return None

    def _post(self, path: str, body: dict) -> dict:
        request = urllib.request.Request(
            self.url + path, json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
            return json.load(response)

    def _get(self, path: str) -> dict:
        with urllib.request.urlopen(self.url + path, timeout=3) as response:
            return json.load(response)
