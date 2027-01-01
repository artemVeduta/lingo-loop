"""A model server that gives each request the same reply and keeps the request."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

REPLY = "Nice. What phone did you buy?"
MODEL = "test-model"
KEY = "sk-invented"
_USAGE = {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}


def _chat(request: dict[str, Any]) -> list[dict[str, Any]]:
    """Give the answer of the Chat Completions API, in parts for a stream."""
    head = {"id": "c1", "created": 0, "model": MODEL}
    if not request.get("stream"):
        message = {"role": "assistant", "content": REPLY}
        choice = {"index": 0, "message": message, "finish_reason": "stop"}
        return [head | {"object": "chat.completion", "choices": [choice], "usage": _USAGE}]
    head["object"] = "chat.completion.chunk"
    text = {"index": 0, "delta": {"role": "assistant", "content": REPLY}, "finish_reason": None}
    end = {"index": 0, "delta": {}, "finish_reason": "stop"}
    return [head | {"choices": [text]}, head | {"choices": [end], "usage": _USAGE}]


def _responses() -> list[dict[str, Any]]:
    """Give the events of the Responses API, which Codex uses."""
    content = [{"type": "output_text", "text": REPLY, "annotations": []}]
    item = {"type": "message", "id": "m1", "role": "assistant", "content": content}
    usage = {"input_tokens": 10, "output_tokens": 10, "total_tokens": 20}
    return [
        {"type": "response.created", "response": {"id": "r1"}},
        {"type": "response.output_item.done", "output_index": 0, "item": item},
        {"type": "response.completed", "response": {"id": "r1", "usage": usage}},
    ]


class StubModel:
    """The server on a free port of this computer."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                """Print nothing."""

            def do_GET(self) -> None:
                model = {"id": MODEL, "object": "model", "context_length": 200000}
                self._send("application/json", json.dumps({"object": "list", "data": [model]}))

            def do_POST(self) -> None:
                size = int(self.headers.get("content-length", 0))
                request = json.loads(self.rfile.read(size) or b"{}")
                stub.requests.append(request)
                codex = self.path.endswith("/responses")
                parts = _responses() if codex else _chat(request)
                if not request.get("stream"):
                    self._send("application/json", json.dumps(parts[-1]))
                    return
                lines = [
                    (f"event: {part['type']}\n" if codex else "") + f"data: {json.dumps(part)}\n\n"
                    for part in parts
                ]
                self._send("text/event-stream", "".join(lines) + "data: [DONE]\n\n")

            def _send(self, kind: str, text: str) -> None:
                body = text.encode()
                self.send_response(200)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self._server.server_port}/v1"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
