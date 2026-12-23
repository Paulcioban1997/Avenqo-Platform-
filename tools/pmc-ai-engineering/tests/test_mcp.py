import json
import threading
import urllib.error
import urllib.request

import pytest

from conftest import make_cfg
from pmc_ai import runtime, state
from pmc_ai.mcp_server import make_server

FIX = {"edits": [{"op": "replace", "path": "app/calc.py", "search": "return a - b", "replace": "return a + b"}]}


@pytest.fixture
def server(tmp_path, git_origin):
    cfg = make_cfg(tmp_path, git_origin["seed"])
    data = tmp_path / "data"
    data.mkdir(parents=True, exist_ok=True)
    tokens = {"rw": runtime.create_token(data, "rw", ["read", "write"]),
              "ro": runtime.create_token(data, "ro", ["read"]),
              "admin": runtime.create_token(data, "admin", ["read", "write", "approve", "orchestrate"])}
    store, orch, app = runtime.build(cfg)
    srv = make_server(app, "127.0.0.1", 0, url_secret_path=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{srv.server_address[1]}", "tokens": tokens, "app": app, "store": store, "orch": orch, "cfg": cfg, "data": data}
    srv.shutdown()


def rpc(url, token, method, params=None, path="/mcp", raw=None, headers=None):
    body = raw if raw is not None else json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode()
    h = {"Content-Type": "application/json", **(headers or {})}
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url + path, data=body, headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def call(s, who, name, args=None):
    code, body = rpc(s["url"], s["tokens"][who], "tools/call", {"name": name, "arguments": args or {}})
    assert code == 200, (code, body)
    if "error" in body:
        return body
    text = body["result"]["content"][0]["text"]
    return {"isError": body["result"]["isError"], "data": json.loads(text) if not body["result"]["isError"] else text}


def test_auth_required_and_rate_limited(server):
    assert rpc(server["url"], None, "tools/list")[0] == 401
    assert rpc(server["url"], "pmc_wrong", "tools/list")[0] == 401
    for _ in range(12):
        rpc(server["url"], "pmc_wrong", "tools/list")
    assert rpc(server["url"], server["tokens"]["rw"], "tools/list")[0] == 429  # locked out by IP after repeated failures


def test_unknown_routes_and_methods(server):
    assert rpc(server["url"], server["tokens"]["rw"], "tools/list", path="/other")[0] == 404
    assert rpc(server["url"], server["tokens"]["rw"], "resources/read")[1]["error"]["code"] == -32601
    assert rpc(server["url"], server["tokens"]["rw"], "x", raw=b"not json")[0] == 400
    assert rpc(server["url"], server["tokens"]["rw"], "x", raw=b"[]")[0] == 400
    assert rpc(server["url"], server["tokens"]["rw"], "x", raw=b"x" * 300000)[0] == 413


def test_tools_list_respects_scopes_and_has_no_exec_surface(server):
    names = lambda who: {t["name"] for t in rpc(server["url"], server["tokens"][who], "tools/list")[1]["result"]["tools"]}  # noqa: E731
    assert "authorize_publish" not in names("rw") and "submit_mission" not in names("ro")
    assert {"authorize_publish", "authorize_deploy", "orchestrator_tick"} <= names("admin")
    tools = rpc(server["url"], server["tokens"]["admin"], "tools/list")[1]["result"]["tools"]
    forbidden = ("exec", "shell", "command", "run", "cmd", "powershell", "bash", "eval", "path", "url", "file", "argv")
    for t in tools:
        assert not any(f in t["name"] for f in forbidden), t["name"]
        assert t["inputSchema"]["additionalProperties"] is False
        assert not any(f in p.lower() for p in t["inputSchema"]["properties"] for f in ("command", "argv", "cmd", "shell", "path", "url", "script"))
    required = {"health", "list_agents", "list_models", "submit_mission", "mission_progress", "mission_logs", "mission_diff", "qa_results",
                "mission_errors", "retry_mission", "suspend_mission", "cancel_mission", "github_publish_preview", "deploy_preview",
                "authorize_publish", "authorize_deploy", "system_health", "agent_status", "model_status",
                "list_missions", "resume_mission", "mission_status", "diff_preview", "publication_preview"}
    assert required <= {t["name"] for t in tools}


def test_scope_denied_and_unknown_tool_audited(server):
    body = call(server, "ro", "submit_mission", {"title": "t", "goal": "g", "repo": "proj"})
    assert body["error"]["code"] == -32001
    assert call(server, "rw", "os_system", {"cmd": "id"})["error"]["code"] == -32601
    recs = server["app"].audit.tail()
    assert [r["outcome"] for r in recs[-2:]] == ["denied_scope", "unknown_tool"]


def test_argument_validation_blocks_injection_shapes(server):
    r = call(server, "rw", "submit_mission", {"title": "t", "goal": "g", "repo": "proj", "argv": ["rm", "-rf", "/"]})
    assert r["isError"] and "unexpected arguments" in r["data"]
    assert call(server, "rw", "submit_mission", {"title": "t", "goal": "g", "repo": "../../etc"})["isError"]
    assert call(server, "rw", "submit_mission", {"title": "t", "goal": "g", "repo": "proj", "qa_profile": "rm -rf"})["isError"]
    assert call(server, "rw", "submit_mission", {"title": "t", "goal": "g", "repo": "proj", "base_ref": "--upload-pack=x"})["isError"]
    assert call(server, "rw", "mission_progress", {"mission_id": "m-../../x"})["isError"]
    assert call(server, "rw", "submit_mission", {"title": "t", "goal": "g", "repo": "proj", "edits": {"edits": [{"op": "shell", "path": "x"}]}})["isError"]


def run_flow(server):
    r = call(server, "rw", "submit_mission", {"title": "fix add", "goal": "fix add token sk-" + "a" * 40, "repo": "proj", "qa_profile": "unit", "edits": FIX})
    mid = r["data"]["mission_id"]
    assert "sk-aaaa" not in json.dumps(server["store"].get(mid))
    assert call(server, "rw", "orchestrator_tick")["error"]["code"] == -32001  # rw token cannot orchestrate
    t = call(server, "admin", "orchestrator_tick")
    assert t["data"]["started"]
    server["orch"]._thread.join(timeout=120)
    prog = call(server, "ro", "mission_progress", {"mission_id": mid})["data"]
    assert prog["status"] == state.READY_FOR_REVIEW and prog["qa_passed"] and prog["review_passed"]
    diff = call(server, "ro", "mission_diff", {"mission_id": mid})["data"]
    assert "+    return a + b" in diff["diff"]
    qa = call(server, "ro", "qa_results", {"mission_id": mid})["data"]
    assert qa["qa"]["passed"] and qa["review"]["passed"]
    logs = call(server, "ro", "mission_logs", {"mission_id": mid})["data"]["events"]
    assert any(e["kind"] == "qa" for e in logs)
    assert call(server, "ro", "list_missions")["data"][0]["id"] == mid
    pv = call(server, "ro", "github_publish_preview", {"mission_id": mid})["data"]
    assert pv["head_sha"] == prog["head_sha"]
    return mid, pv


def test_submit_progress_run_diff_qa_logs_flow(server):
    mid, pv = run_flow(server)
    assert mid and pv["branch"]


def test_authorization_needs_scope_pin_challenge(server):
    mid, pv = run_flow(server)
    args = {"mission_id": mid, "head_sha": pv["head_sha"], "challenge": pv["publish_challenge"], "owner_pin": "correct-horse-battery"}
    assert call(server, "rw", "authorize_publish", args)["error"]["code"] == -32001
    r = call(server, "admin", "authorize_publish", args)
    assert r["isError"] and "PIN not configured" in r["data"]
    from pmc_ai.owner_pin import OwnerPin
    OwnerPin(server["data"] / "owner_pin.json").set("correct-horse-battery")
    assert call(server, "admin", "authorize_publish", {**args, "owner_pin": "wrong-pin-12345"})["isError"]
    assert call(server, "admin", "authorize_publish", {**args, "challenge": "deadbeef"})["isError"]
    ok = call(server, "admin", "authorize_publish", args)
    assert ok["data"]["status"] == state.PUBLISH_APPROVED
    audit_text = (server["data"] / "audit.jsonl").read_text()
    assert "correct-horse-battery" not in audit_text and pv["publish_challenge"] not in audit_text
    assert server["app"].audit.verify()[0]


def test_pin_lockout(server):
    from pmc_ai.owner_pin import OwnerPin
    pin = OwnerPin(server["data"] / "owner_pin.json", clock=lambda: 1000.0)
    pin.set("correct-horse-battery")
    for _ in range(5):
        assert not pin.verify("nope-nope-nope")
    assert not pin.verify("correct-horse-battery")  # locked
    later = OwnerPin(server["data"] / "owner_pin.json", clock=lambda: 1000.0 + 901)
    assert later.verify("correct-horse-battery")


def test_operator_controls(server):
    mid = call(server, "rw", "submit_mission", {"title": "t", "goal": "g", "repo": "proj"})["data"]["mission_id"]
    assert call(server, "rw", "suspend_mission", {"mission_id": mid})["data"]["status"] == state.SUSPENDED
    assert call(server, "rw", "resume_mission", {"mission_id": mid})["data"]["status"] == state.QUEUED
    assert call(server, "rw", "cancel_mission", {"mission_id": mid})["data"]["status"] == state.CANCELLED
    assert call(server, "rw", "resume_mission", {"mission_id": mid})["isError"]
    assert call(server, "rw", "mission_progress", {"mission_id": "m-000000000000"})["isError"]


def test_health_models_agents_memory(server):
    h = call(server, "ro", "health")["data"]
    assert h["audit_chain"]["ok"] and "missions_by_status" in h
    assert len(call(server, "ro", "list_agents")["data"]) == 12
    models = call(server, "ro", "list_models")["data"]["models"]
    assert {m["name"] for m in models} >= {"small-local", "codex"}
    call(server, "rw", "memory_add", {"kind": "lesson", "text": "Always run alembic heads before adding a revision"})
    assert call(server, "ro", "memory_search", {"query": "alembic revision"})["data"]
    assert call(server, "rw", "memory_add", {"kind": "lesson", "text": "sk-" + "a" * 40})["isError"]


def test_url_secret_path_mode(server):
    code, body = rpc(server["url"], None, "tools/list", path="/mcp/" + server["tokens"]["ro"])
    assert code == 200 and body["result"]["tools"]
    assert rpc(server["url"], None, "tools/list", path="/mcp/nope")[0] == 401


def test_deploy_preview_refuses_production_hosts(server):
    mid = call(server, "rw", "submit_mission", {"title": "t", "goal": "g", "repo": "proj"})["data"]["mission_id"]
    server["cfg"]["sandbox"]["backend_url"] = "https://api.avenqo.ca"
    server["cfg"]["sandbox"]["allowed_hosts"].append("api.avenqo.ca")
    r = call(server, "ro", "deploy_preview", {"mission_id": mid})
    assert r["isError"] and "production host refused" in r["data"]


def test_audit_chain_detects_tampering(server):
    call(server, "ro", "health"); call(server, "ro", "list_agents")
    p = server["data"] / "audit.jsonl"
    assert server["app"].audit.verify()[0]
    lines = p.read_text().splitlines()
    rec = json.loads(lines[0]); rec["outcome"] = "forged"; lines[0] = json.dumps(rec, sort_keys=True)
    p.write_text("\n".join(lines) + "\n")
    ok, _, msg = server["app"].audit.verify()
    assert not ok and "broken" in msg
