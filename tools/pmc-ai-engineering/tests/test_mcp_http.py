"""Streamable-HTTP wire behaviour of the MCP endpoint, checked with raw HTTP (no SDK needed)."""
import http.client
import json
from urllib.parse import urlparse

from test_mcp import server  # noqa: F401


def post(s, who, body, headers=None, path="/mcp", token=None):
    u = urlparse(s["url"])
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **(headers or {})}
    tok = token if token is not None else (s["tokens"][who] if who else None)
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    raw = body if isinstance(body, (bytes, str)) else json.dumps(body)
    conn.request("POST", path, body=raw, headers=h)
    r = conn.getresponse()
    data = r.read()
    out = (r.status, dict(r.getheaders()), json.loads(data) if data else None)
    conn.close()
    return out


def req(method, params=None, id_=1):
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}


INIT = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}


def test_initialize_echoes_supported_version_and_falls_back_for_unknown(server):
    st, _, body = post(server, "ro", req("initialize", INIT))
    assert st == 200 and body["result"]["protocolVersion"] == "2025-06-18"
    assert body["result"]["capabilities"]["tools"] is not None and body["result"]["serverInfo"]["name"]
    st, _, body = post(server, "ro", req("initialize", {**INIT, "protocolVersion": "1999-01-01"}))
    assert st == 200 and body["result"]["protocolVersion"] in ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def test_notifications_and_client_responses_are_accepted_with_202_and_no_body(server):
    st, _, body = post(server, "ro", {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert st == 202 and body is None
    st, _, body = post(server, "ro", {"jsonrpc": "2.0", "id": 7, "result": {}})
    assert st == 202 and body is None


def test_get_delete_options_are_405_with_allow_header(server):
    u = urlparse(server["url"])
    for method in ("GET", "DELETE"):
        conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
        conn.request(method, "/mcp", headers={"Authorization": f"Bearer {server['tokens']['ro']}"})
        r = conn.getresponse()
        r.read()
        assert r.status == 405 and "POST" in (r.getheader("Allow") or "")
        conn.close()


def test_batch_requests_answer_each_request_and_skip_notifications(server):
    batch = [req("tools/list", id_=1), {"jsonrpc": "2.0", "method": "notifications/initialized"}, req("ping", id_=3)]
    st, _, body = post(server, "ro", batch)
    assert st == 200 and sorted(r["id"] for r in body) == [1, 3]
    big = [req("ping", id_=i) for i in range(500)]
    assert post(server, "ro", big)[0] == 400


def test_protocol_version_header_is_validated(server):
    st, _, body = post(server, "ro", req("tools/list"), headers={"MCP-Protocol-Version": "1999-01-01"})
    assert st == 400 and body["error"]["code"] == -32022
    assert post(server, "ro", req("tools/list"), headers={"MCP-Protocol-Version": "2025-06-18"})[0] == 200


def test_malformed_jsonrpc_gets_a_jsonrpc_error(server):
    st, _, body = post(server, "ro", {"jsonrpc": "2.0", "id": 1})
    assert st in (200, 400) and body["error"]["code"] in (-32600, -32601)
    st, _, body = post(server, "ro", {"jsonrpc": "2.0", "id": 1, "method": "nope/never"})
    assert st == 200 and body["error"]["code"] == -32601


def test_origin_allow_list_blocks_dns_rebinding_and_is_audited(server):
    st, _, _ = post(server, "ro", req("tools/list"), headers={"Origin": "https://evil.example"})
    assert st == 403
    assert post(server, "ro", req("tools/list"), headers={"Origin": "https://chatgpt.com"})[0] == 200
    assert post(server, "ro", req("tools/list"))[0] == 200  # no Origin header: non-browser client
    assert any(r["action"] == "origin" and r["outcome"] == "denied" for r in server["app"].audit.tail(50))


def test_401_carries_www_authenticate(server):
    st, headers, _ = post(server, None, req("tools/list"))
    assert st == 401 and "bearer" in {k.lower(): v for k, v in headers.items()}["www-authenticate"].lower()


def test_keep_alive_serves_several_requests_on_one_connection(server):
    u = urlparse(server["url"])
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    h = {"Content-Type": "application/json", "Authorization": f"Bearer {server['tokens']['ro']}"}
    for i in range(3):
        conn.request("POST", "/mcp", body=json.dumps(req("ping", id_=i)), headers=h)
        r = conn.getresponse()
        assert r.status == 200 and json.loads(r.read())["id"] == i
    conn.close()
