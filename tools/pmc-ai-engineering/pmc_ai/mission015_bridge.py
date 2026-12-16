"""Local bridge: POST /mission015 on :8772 → V4 MCP tools on :8773.

Keeps the existing ChatGPT → n8n MCP connector path. The active workflow
``PMCAutonomous015`` posts to ``http://host.docker.internal:8772/mission015``.
This process speaks that hop and forwards Command Center ops to V4 streamable HTTP
``POST /mcp`` with a **local** bearer (never expose that bearer to ChatGPT).

Sandbox only. Bind 127.0.0.1. No Production / FISQORA.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import __version__

# Ops the bridge accepts → V4 MCP tool name (Command Center vocabulary preferred).
# Phase 3 Command Center (#246) + short aliases for n8n / ChatGPT wording.
OP_TO_TOOL: dict[str, str] = {
    "health": "system_health",
    "system_health": "system_health",
    "agents": "agent_status",
    "agent_status": "agent_status",
    "models": "model_status",
    "model_status": "model_status",
    "validate": "validate_mission",
    "validate_mission": "validate_mission",
    "prevalidate": "validate_mission",
    "submit": "submit_mission",
    "submit_mission": "submit_mission",
    "status": "mission_status",
    "mission_status": "mission_status",
    "progress": "mission_status",
    "mission_progress": "mission_status",
    "list": "list_missions",
    "list_missions": "list_missions",
    "logs": "mission_logs",
    "mission_logs": "mission_logs",
    "errors": "mission_errors",
    "mission_errors": "mission_errors",
    "diff": "diff_preview",
    "diff_preview": "diff_preview",
    "mission_diff": "diff_preview",
    "qa": "qa_results",
    "qa_results": "qa_results",
    "resume": "resume_mission",
    "resume_mission": "resume_mission",
    "cancel": "cancel_mission",
    "cancel_mission": "cancel_mission",
    "report": "mission_report",
    "mission_report": "mission_report",
    "publication_preview": "publication_preview",
    "publish_preview": "publication_preview",
    "pr_preview": "publication_preview",
    "github_publish_preview": "publication_preview",
    "deployment_preview": "deployment_preview",
    "deploy_preview": "deployment_preview",
    "authorize_publish": "authorize_publish",
    "approve_publish": "authorize_publish",
}

MAX_BODY = 256 * 1024


class BridgeError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def _bearer(handler: BaseHTTPRequestHandler) -> str:
    """Extract shared secret from Authorization or X-PMC-Mission015-Token.

    n8n Header Auth may send ``Authorization: Bearer <token>`` or the raw token.
    """
    custom = (handler.headers.get("X-PMC-Mission015-Token") or "").strip()
    if custom:
        return custom
    h = (handler.headers.get("Authorization") or "").strip()
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return h


def _token_ok(presented: str, expected: str) -> bool:
    if not presented or not expected:
        return False
    a = hashlib.sha256(presented.encode()).digest()
    b = hashlib.sha256(expected.encode()).digest()
    return hmac.compare_digest(a, b)


def _unwrap_body(body: Any) -> dict[str, Any]:
    """Normalize n8n HTTP node wrappers to a flat op dict."""
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except json.JSONDecodeError as exc:
            raise BridgeError(400, "invalid JSON string body") from exc
    if not isinstance(body, dict):
        raise BridgeError(422, "body must be a JSON object")
    # Common n8n / webhook envelopes
    for key in ("body", "json", "data", "payload"):
        inner = body.get(key)
        if isinstance(inner, str):
            try:
                inner = json.loads(inner)
            except json.JSONDecodeError:
                continue
        if isinstance(inner, dict) and (
            "op" in inner or "operation" in inner or "tool" in inner or "args" in inner
        ):
            return inner
    return body


def parse_mission015(body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Map mission015 JSON to (tool_name, arguments).

    Accepted shapes (Sandbox):
    - ``{\"op\": \"health\"}``
    - ``{\"op\": \"submit_mission\", \"args\": {...}}``
    - ``{\"op\": \"submit\", \"title\": \"...\", \"goal\": \"...\", \"repo\": \"...\"}`` (flat args)
    - n8n wrappers: ``{\"body\": {...}}`` / ``{\"json\": {...}}``
    """
    body = _unwrap_body(body)
    op = body.get("op") or body.get("operation") or body.get("tool")
    if not isinstance(op, str) or not op.strip():
        raise BridgeError(422, "missing op (use health, submit_mission, mission_status, …)")
    tool = OP_TO_TOOL.get(op.strip().lower())
    if tool is None:
        raise BridgeError(422, f"unknown op {op!r}; allowed: {sorted(set(OP_TO_TOOL))}")
    if isinstance(body.get("args"), dict):
        args = dict(body["args"])
    else:
        args = {k: v for k, v in body.items() if k not in ("op", "operation", "tool", "args")}
    return tool, args


def call_v4_mcp(upstream: str, bearer: str, tool: str, args: dict[str, Any], timeout_s: float = 60.0) -> dict[str, Any]:
    url = upstream.rstrip("/") + "/mcp"
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": tool, "arguments": args}}).encode()
    req = urllib.request.Request(url, data=payload, method="POST",
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {bearer}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            detail = json.loads(raw)
        except json.JSONDecodeError:
            detail = {"error": raw[:500]}
        raise BridgeError(e.code, f"upstream MCP HTTP {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        raise BridgeError(502, f"upstream MCP unreachable: {e.reason}") from e


def make_bridge_server(*, host: str, port: int, expected_token: str, upstream: str, upstream_bearer: str) -> ThreadingHTTPServer:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("mission015 bridge must bind loopback only")

    class H(BaseHTTPRequestHandler):
        server_version = "pmc-mission015-bridge/1"
        protocol_version = "HTTP/1.1"

        def log_message(self, *a: Any) -> None:
            return

        def _drain_body(self) -> None:
            """Consume unread POST bytes before error responses.

            On Windows, closing with unread request body RSTs the socket (WinError 10053/10054)
            before the client can read the 401 status — Bearer check must still fail, but the
            body must be drained so urllib sees the JSON unauthorized response.
            """
            if getattr(self, "_body_consumed", False):
                return
            try:
                n = int(self.headers.get("Content-Length", "0") or "0")
            except ValueError:
                n = 0
            remaining = min(max(n, 0), max(MAX_BODY * 4, 1_048_576))
            try:
                while remaining > 0:
                    chunk = self.rfile.read(min(remaining, 65_536))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            except (ConnectionError, TimeoutError, OSError):
                pass
            self._body_consumed = True

        def _read_body(self) -> bytes:
            try:
                n = int(self.headers.get("Content-Length", "0") or "0")
            except ValueError:
                raise BridgeError(400, "bad length") from None
            if n <= 0 or n > MAX_BODY:
                raise BridgeError(413, "body size not allowed")
            try:
                raw = self.rfile.read(n)
            except (ConnectionError, TimeoutError, OSError) as exc:
                raise BridgeError(400, "body read failed") from exc
            self._body_consumed = True
            if len(raw) != n:
                raise BridgeError(400, "incomplete body")
            return raw

        def _send(self, code: int, body: dict[str, Any]) -> None:
            if code >= 400:
                self._drain_body()
            raw = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if code >= 400:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (ConnectionError, BrokenPipeError, TimeoutError, OSError):
                self.close_connection = True

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?")[0]
            if path in ("/healthz", "/mission015/healthz"):
                return self._send(200, {"ok": True, "service": "pmc-mission015-bridge", "version": __version__,
                                        "upstream": upstream.rstrip("/"), "path": "/mission015"})
            return self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?")[0]
            if path != "/mission015":
                return self._send(404, {"error": "not found; POST /mission015"})
            # Auth first (Bearer still required) — drain happens inside _send(401) on Windows.
            if not _token_ok(_bearer(self), expected_token):
                return self._send(401, {"error": "unauthorized"})
            try:
                raw = self._read_body()
                body = json.loads(raw.decode("utf-8-sig"))
            except BridgeError as exc:
                return self._send(exc.code, {"error": exc.message})
            except (UnicodeDecodeError, json.JSONDecodeError):
                return self._send(400, {"error": "invalid JSON"})
            try:
                tool, args = parse_mission015(body)
                rpc = call_v4_mcp(upstream, upstream_bearer, tool, args)
            except BridgeError as exc:
                return self._send(exc.code if 400 <= exc.code < 600 else 422,
                                  {"error": exc.message, "op": body.get("op") if isinstance(body, dict) else None})
            # Surface MCP tool result in a stable envelope for n8n / 015.
            result = rpc.get("result") if isinstance(rpc, dict) else None
            err = rpc.get("error") if isinstance(rpc, dict) else None
            if err is not None:
                return self._send(422, {"ok": False, "tool": tool, "mcp_error": err})
            content = (result or {}).get("content") if isinstance(result, dict) else None
            text = ""
            if isinstance(content, list) and content and isinstance(content[0], dict):
                text = str(content[0].get("text") or "")
            try:
                data = json.loads(text) if text else result
            except json.JSONDecodeError:
                data = {"text": text}
            is_err = bool(isinstance(result, dict) and result.get("isError"))
            return self._send(200 if not is_err else 422, {
                "ok": not is_err, "tool": tool, "args": args, "data": data,
                "bridge": {"service": "pmc-mission015-bridge", "version": __version__},
            })

    return ThreadingHTTPServer((host, port), H)


def env_defaults() -> dict[str, str]:
    return {
        "token": os.environ.get("PMC_MISSION015_TOKEN", "").strip(),
        "upstream": os.environ.get("PMC_V4_MCP_URL", "http://127.0.0.1:8773").strip(),
        "upstream_bearer": os.environ.get("PMC_V4_MCP_BEARER", "").strip() or os.environ.get("PMC_MISSION015_TOKEN", "").strip(),
    }
