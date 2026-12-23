"""Local mission015 bridge → V4 MCP (keeps existing n8n ChatGPT connector path)."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

from pmc_ai.mission015_bridge import OP_TO_TOOL, make_bridge_server, parse_mission015


def test_parse_ops_map_to_command_center_tools():
    assert parse_mission015({"op": "health"}) == ("system_health", {})
    assert parse_mission015({"op": "submit", "title": "t", "goal": "g", "repo": "proj"})[0] == "submit_mission"
    tool, args = parse_mission015({"op": "mission_status", "args": {"mission_id": "m-0123456789ab"}})
    assert tool == "mission_status" and args == {"mission_id": "m-0123456789ab"}
    assert parse_mission015({"body": {"op": "health"}}) == ("system_health", {})
    assert parse_mission015({"json": '{"op":"agents"}'})[0] == "agent_status"
    assert parse_mission015({"op": "progress"})[0] == "mission_status"
    assert parse_mission015({"op": "pr_preview"})[0] == "publication_preview"
    assert parse_mission015({"op": "approve_publish"})[0] == "authorize_publish"
    with pytest.raises(Exception):
        parse_mission015({})
    assert "system_health" in OP_TO_TOOL.values()


class _FakeV4(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        parent = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # noqa: ANN001
                return

            def do_POST(self):  # noqa: N802
                n = int(self.headers.get("Content-Length", "0") or "0")
                raw_in = self.rfile.read(n) if n > 0 else b"{}"
                body = json.loads(raw_in.decode() or "{}")
                parent.last = body
                auth = self.headers.get("Authorization", "")
                if auth != "Bearer v4-secret":
                    raw = b'{"error":"unauthorized"}'
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                name = body["params"]["name"]
                out = {"jsonrpc": "2.0", "id": 1,
                       "result": {"content": [{"type": "text", "text": json.dumps({"tool": name, "ok": True})}],
                                  "isError": False}}
                raw = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.last = None

    def run(self) -> None:
        self.srv.serve_forever()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.srv.server_address[1]}"


def _post(url: str, token: str, body: dict, *, header: str = "bearer") -> tuple[int, dict]:
    raw = json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if header == "bearer":
        headers["Authorization"] = f"Bearer {token}"
    elif header == "raw_auth":
        headers["Authorization"] = token
    elif header == "x_pmc":
        headers["X-PMC-Mission015-Token"] = token
    req = urllib.request.Request(url, data=raw, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def test_bridge_forwards_health_and_requires_bearer():
    fake = _FakeV4()
    fake.start()
    bridge = make_bridge_server(host="127.0.0.1", port=0, expected_token="local-secret",
                                upstream=fake.url, upstream_bearer="v4-secret")
    threading.Thread(target=bridge.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{bridge.server_address[1]}"
    # Unauth POST with body: must return 401 JSON (not WinError 10053 from unread body RST).
    unauth_code, unauth_body = _post(base + "/mission015", "wrong", {"op": "health"})
    assert unauth_code == 401 and unauth_body.get("error") == "unauthorized"
    code, body = _post(base + "/mission015", "local-secret", {"op": "health"})
    assert code == 200 and body["ok"] is True and body["tool"] == "system_health"
    assert body["data"]["tool"] == "system_health"
    assert fake.last["params"]["name"] == "system_health"
    assert _post(base + "/mission015", "local-secret", {"body": {"op": "health"}}, header="raw_auth")[0] == 200
    assert _post(base + "/mission015", "local-secret", {"op": "health"}, header="x_pmc")[0] == 200
    hz = urllib.request.urlopen(base + "/healthz", timeout=5)
    assert json.loads(hz.read())["service"] == "pmc-mission015-bridge"
    bridge.shutdown()
    fake.srv.shutdown()
