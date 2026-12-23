"""Scripted OpenAI-compatible HTTP stub used to drive REAL engine binaries (aider, opencode) without any model.

Everything an engine "answers" comes from the script, so a test using this is STUB-BACKED: it proves that the real
engine binary, our adapter, validation and failover work together, and says nothing about real-model quality.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class StubLlm:
    """steps: list of {"text": str} or {"tool_calls": [{"name": str, "arguments": dict}]}; the last step repeats.
    tools_only: only requests that carry a `tools` array consume script steps (agentic CLIs also send title requests)."""

    def __init__(self, steps: list[dict[str, Any]], *, delay_s: float = 0.0, status: int = 200, tools_only: bool = False) -> None:
        self.steps = steps
        self.tools_only = tools_only
        self._scripted = 0
        self.delay_s = delay_s
        self.status = status
        self.requests: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:  # silence
                return

            def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
                self.send_response(code)
                self.send_header("content-type", ctype)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                self._send(200, json.dumps({"object": "list", "data": [{"id": "stub-model", "object": "model"}]}).encode())

            def do_POST(self) -> None:  # noqa: N802
                n = int(self.headers.get("content-length", 0))
                body = json.loads(self.rfile.read(n) or b"{}")
                with stub._lock:
                    stub.requests.append(body)
                if stub.delay_s:
                    time.sleep(stub.delay_s)
                if stub.status != 200:
                    self._send(stub.status, json.dumps({"error": {"message": "stub error", "type": "stub"}}).encode())
                    return
                if stub.tools_only and not body.get("tools"):
                    step = {"text": "stub title"}
                else:
                    with stub._lock:
                        k = stub._scripted
                        stub._scripted += 1
                    step = stub.steps[min(k, len(stub.steps) - 1)]
                if body.get("stream"):
                    self._stream(step)
                else:
                    self._plain(step)

            def _message(self, step: dict[str, Any]) -> dict[str, Any]:
                if "tool_calls" in step:
                    return {"role": "assistant", "content": None, "tool_calls": [
                        {"id": f"call_{i}", "type": "function", "function": {"name": t["name"], "arguments": json.dumps(t["arguments"])}}
                        for i, t in enumerate(step["tool_calls"])]}
                return {"role": "assistant", "content": step.get("text", "")}

            def _plain(self, step: dict[str, Any]) -> None:
                finish = "tool_calls" if "tool_calls" in step else "stop"
                out = {"id": "stub", "object": "chat.completion", "model": "stub-model",
                       "choices": [{"index": 0, "message": self._message(step), "finish_reason": finish}],
                       "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
                self._send(200, json.dumps(out).encode())

            def _stream(self, step: dict[str, Any]) -> None:
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()

                def chunk(delta: dict[str, Any], finish: str | None = None) -> None:
                    data = {"id": "stub", "object": "chat.completion.chunk", "model": "stub-model",
                            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                    self.wfile.write(("data: " + json.dumps(data) + "\n\n").encode())

                if "tool_calls" in step:
                    for i, t in enumerate(step["tool_calls"]):
                        chunk({"role": "assistant", "tool_calls": [{"index": i, "id": f"call_{i}", "type": "function",
                                                                    "function": {"name": t["name"], "arguments": json.dumps(t["arguments"])}}]})
                    chunk({}, "tool_calls")
                else:
                    chunk({"role": "assistant", "content": step.get("text", "")})
                    chunk({}, "stop")
                usage = {"id": "stub", "object": "chat.completion.chunk", "model": "stub-model", "choices": [],
                         "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
                self.wfile.write(("data: " + json.dumps(usage) + "\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n")

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._httpd.server_address[1]}/v1"

    def __enter__(self) -> "StubLlm":
        self._thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
