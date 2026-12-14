"""MCP server (JSON-RPC 2.0 over HTTP) exposing a STRICT allowlist of operations.

There is deliberately no tool that runs a command, reads an arbitrary file or accepts a path/URL.
Missions can only pick: a configured repo alias, a configured QA profile name, hints and structured edits.
Every call is authenticated (bearer token hash), scoped, rate-limited on failure, schema-validated and audited.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from . import __version__, git_ops, state
from .agents import ROLES
from .audit import AuditLog
from .deploy_check import HostNotAllowed, check_sandbox
from .edit_engine import EditError, validate_edits
from .memory import Memory
from .owner_pin import OwnerPin
from .pipeline import Orchestrator
from .recovery import Watchdog
from .scrub import scrub_secrets
from .state import Store

MAX_BODY = 256 * 1024
REF = r"^[A-Za-z0-9][A-Za-z0-9._/\-]{0,119}$"
MID = r"^m-[0-9a-f]{12}$"


class ToolError(Exception):
    pass


def _validate(schema: dict[str, Any], args: Any) -> dict[str, Any]:
    if not isinstance(args, dict):
        raise ToolError("arguments must be an object")
    props = schema.get("properties", {})
    extra = set(args) - set(props)
    if extra:
        raise ToolError(f"unexpected arguments: {sorted(extra)}")
    for r in schema.get("required", []):
        if r not in args:
            raise ToolError(f"missing argument: {r}")
    for k, v in args.items():
        p = props[k]
        t = p.get("type")
        if t == "string":
            if not isinstance(v, str):
                raise ToolError(f"{k} must be a string")
            if len(v) > p.get("maxLength", 4000):
                raise ToolError(f"{k} too long")
            if "pattern" in p and not re.match(p["pattern"], v):
                raise ToolError(f"{k} has invalid format")
            if "enum" in p and v not in p["enum"]:
                raise ToolError(f"{k} must be one of {p['enum']}")
        elif t == "integer":
            if not isinstance(v, int) or isinstance(v, bool) or not (p.get("minimum", -10**9) <= v <= p.get("maximum", 10**9)):
                raise ToolError(f"{k} must be an integer in range")
        elif t == "array":
            if not isinstance(v, list) or len(v) > p.get("maxItems", 100):
                raise ToolError(f"{k} must be a short array")
            if p.get("items", {}).get("type") == "string" and not all(isinstance(i, str) and len(i) <= 300 for i in v):
                raise ToolError(f"{k} items must be short strings")
        elif t == "object" or t == "array_of_objects":
            if not isinstance(v, (dict, list)):
                raise ToolError(f"{k} has invalid type")
    return args


def _s(**props: Any) -> dict[str, Any]:
    req = [k for k, v in props.items() if v.pop("_req", False)]
    return {"type": "object", "properties": props, "required": req, "additionalProperties": False}


MISSION_ID = {"type": "string", "pattern": MID, "maxLength": 20, "_req": True}


class Tool:
    def __init__(self, name: str, scope: str, desc: str, schema: dict[str, Any], fn: Callable[..., Any]) -> None:
        self.name, self.scope, self.desc, self.schema, self.fn = name, scope, desc, schema, fn


class McpApp:
    def __init__(self, cfg: dict[str, Any], store: Store, orch: Orchestrator, memory: Memory, audit: AuditLog,
                 owner_pin: OwnerPin, tokens: list[dict[str, Any]], watchdog: Watchdog | None = None,
                 installed_models: Callable[[], set[str] | None] | None = None) -> None:
        self.cfg, self.store, self.orch, self.memory, self.audit = cfg, store, orch, memory, audit
        self.owner_pin, self.tokens, self.watchdog = owner_pin, tokens, watchdog
        self.installed_models = installed_models or (lambda: None)
        self.started = time.time()
        self._fails: dict[str, list[float]] = {}
        self.tools = {t.name: t for t in self._build_tools()}

    # ---- auth ----------------------------------------------------------------------
    def authenticate(self, token: str) -> dict[str, Any] | None:
        digest = hashlib.sha256(token.encode()).hexdigest()
        found = None
        for t in self.tokens:
            if hmac.compare_digest(t["sha256"], digest):
                found = t
        return found

    def rate_limited(self, ip: str) -> bool:
        now_t = time.time()
        recent = [x for x in self._fails.get(ip, []) if now_t - x < 300]
        self._fails[ip] = recent
        return len(recent) >= 10

    def note_failure(self, ip: str) -> None:
        self._fails.setdefault(ip, []).append(time.time())

    # ---- tool implementations ------------------------------------------------------
    def _mission_summary(self, m: dict[str, Any]) -> dict[str, Any]:
        cp = m["checkpoint"]
        return {"id": m["id"], "title": m["title"], "repo": m["repo"], "status": m["status"], "stage": m["stage"],
                "attempts": m["attempts"], "max_attempts": m["max_attempts"], "last_error": m["last_error"],
                "next_run_at": m["next_run_at"], "head_sha": cp.get("edit_head"), "model": cp.get("model"),
                "qa_passed": cp.get("qa", {}).get("passed"), "review_passed": cp.get("review", {}).get("passed")}

    def _t_health(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for m in self.store.list(limit=500):
            counts[m["status"]] = counts.get(m["status"], 0) + 1
        ok, n, msg = self.audit.verify()
        return {"version": __version__, "uptime_s": round(time.time() - self.started), "missions_by_status": counts,
                "heavy_model_holder": self.store.lock_holder("heavy-model"), "quota": self.store.quota_snapshot(),
                "audit_chain": {"ok": ok, "records": n, "message": msg}, "memory_entries": self.memory.count(),
                "services": self.watchdog.status() if self.watchdog else {}}

    def _t_list_agents(self) -> list[dict[str, Any]]:
        return [{"name": r.name, "mission": r.mission, "can_write": r.can_write, "paths": list(r.path_prefixes)} for r in ROLES.values()]

    def _t_list_models(self) -> dict[str, Any]:
        inst = self.installed_models()
        q = self.store.quota_snapshot()
        return {"installed_known": inst is not None, "models": [
            {"name": m.name, "provider": m.provider, "tier": m.tier, "heavy": m.heavy, "external": m.external,
             "installed": (None if inst is None or m.external else m.name in inst),
             "quota_exhausted": bool(m.external and q.get(m.provider, {}).get("active"))} for m in self.orch.router.models]}

    def _t_submit(self, a: dict[str, Any]) -> dict[str, Any]:
        if a["repo"] not in self.cfg["repos"]:
            raise ToolError(f"unknown repo alias; configured: {sorted(self.cfg['repos'])}")
        payload: dict[str, Any] = {}
        if "qa_profile" in a:
            if a["qa_profile"] not in self.cfg["qa_profiles"]:
                raise ToolError(f"unknown qa_profile; configured: {sorted(self.cfg['qa_profiles'])}")
            payload["qa_profile"] = a["qa_profile"]
        for k in ("base_ref", "size", "role", "commit_message"):
            if k in a:
                payload[k] = a[k]
        if "files_hint" in a:
            payload["files_hint"] = a["files_hint"]
        if "est_lines" in a:
            payload["est_lines"] = a["est_lines"]
        if "edits" in a:
            try:
                payload["edits"] = validate_edits(a["edits"])
            except EditError as exc:
                raise ToolError(f"invalid edits: {exc}") from exc
        title = scrub_secrets(a["title"])[:200]
        goal = scrub_secrets(a["goal"])[:8000]
        mid = self.store.submit(title=title, goal=goal, repo=a["repo"], payload=payload, priority=a.get("priority", 5),
                                max_attempts=self.cfg["limits"]["max_attempts"])
        return {"mission_id": mid, "status": state.QUEUED}

    def _get(self, mid: str) -> dict[str, Any]:
        try:
            return self.store.get(mid)
        except state.NotFound as exc:
            raise ToolError("mission not found") from exc

    def _t_progress(self, a: dict[str, Any]) -> dict[str, Any]:
        m = self._get(a["mission_id"])
        return {**self._mission_summary(m), "recent_events": self.store.events(m["id"], limit=10)[-10:]}

    def _t_list(self, a: dict[str, Any]) -> list[dict[str, Any]]:
        return [self._mission_summary(m) for m in self.store.list(a.get("status"), a.get("limit", 20))]

    def _t_logs(self, a: dict[str, Any]) -> dict[str, Any]:
        self._get(a["mission_id"])
        ev = self.store.events(a["mission_id"], a.get("after_id", 0), a.get("limit", 100))
        return {"events": [{**e, "data": json.loads(scrub_secrets(json.dumps(e["data"])))} for e in ev]}

    def _t_diff(self, a: dict[str, Any]) -> dict[str, Any]:
        m = self._get(a["mission_id"])
        cp = m["checkpoint"]
        if "edit_head" not in cp:
            raise ToolError("mission has no committed change yet")
        wd = self.orch._workdir(m)
        return {"head_sha": cp["edit_head"], "files": git_ops.diff_stat(wd, cp["base"], cp["edit_head"]),
                "diff": git_ops.diff_text(wd, cp["base"], cp["edit_head"], max_chars=a.get("max_chars", 20000))}

    def _t_qa(self, a: dict[str, Any]) -> dict[str, Any]:
        cp = self._get(a["mission_id"])["checkpoint"]
        return {"qa": cp.get("qa"), "review": cp.get("review")}

    def _t_errors(self, a: dict[str, Any]) -> dict[str, Any]:
        m = self._get(a["mission_id"])
        ev = [e for e in self.store.events(m["id"], limit=1000) if e["kind"] in ("edit_rejected", "interrupted", "transition_conflict", "ci_gate")
              or (e["kind"] == "transition" and e["data"].get("to") in (state.FAILED, state.RETRY_WAIT))]
        return {"status": m["status"], "last_error": m["last_error"], "attempts": m["attempts"], "events": ev[-30:]}

    def _t_retry(self, a: dict[str, Any]) -> dict[str, Any]:
        self._get(a["mission_id"])
        try:
            self.store.retry(a["mission_id"])
        except state.InvalidTransition as exc:
            raise ToolError(str(exc)) from exc
        return {"status": state.QUEUED}

    def _t_suspend(self, a: dict[str, Any]) -> dict[str, Any]:
        self._guard(lambda: self.store.suspend(a["mission_id"]))
        return {"status": state.SUSPENDED}

    def _t_resume(self, a: dict[str, Any]) -> dict[str, Any]:
        self._guard(lambda: self.store.resume(a["mission_id"]))
        return {"status": state.QUEUED}

    def _t_cancel(self, a: dict[str, Any]) -> dict[str, Any]:
        self._guard(lambda: self.store.cancel(a["mission_id"]))
        return {"status": state.CANCELLED}

    def _guard(self, fn: Callable[[], None]) -> None:
        try:
            fn()
        except state.NotFound as exc:
            raise ToolError("mission not found") from exc
        except state.InvalidTransition as exc:
            raise ToolError(f"not allowed in current state: {exc}") from exc

    def _t_publish_preview(self, a: dict[str, Any]) -> dict[str, Any]:
        m = self._get(a["mission_id"])
        if m["status"] not in (state.READY_FOR_REVIEW, state.PUBLISH_APPROVED, state.PUBLISHED):
            raise ToolError(f"mission is {m['status']}; preview is available once it is READY_FOR_REVIEW")
        return self.orch.publish_preview(a["mission_id"])

    def _t_deploy_preview(self, a: dict[str, Any]) -> dict[str, Any]:
        m = self._get(a["mission_id"])
        head = m["checkpoint"].get("edit_head")
        try:
            live = check_sandbox(self.cfg, head)
        except HostNotAllowed as exc:
            raise ToolError(str(exc)) from exc
        repo = self.cfg["repos"][m["repo"]]
        return {"mission_status": m["status"], "head_sha": head, "target_branch": repo["integration_branch"],
                "sandbox_now": live, "preconditions": [
                    "mission must be PUBLISHED", "GitHub CI green (Vercel checks ignored)",
                    "change must fast-forward the integration branch", "owner PIN + deploy_challenge required"],
                "deploy_challenge": self.orch.approvals.challenge(m["id"], head, "deploy") if head else None}

    def _approve(self, a: dict[str, Any], action: str) -> dict[str, Any]:
        if not self.owner_pin.configured():
            raise ToolError("owner PIN not configured on the host; run: pmc-ai set-owner-pin")
        if not self.owner_pin.verify(a["owner_pin"]):
            raise ToolError("owner PIN rejected (or temporarily locked)")
        try:
            return self.orch.authorize(a["mission_id"], action, a["head_sha"], a["challenge"])
        except (PermissionError, state.InvalidTransition, state.NotFound) as exc:
            raise ToolError(str(exc)) from exc

    def _t_tick(self) -> dict[str, Any]:
        return self.orch.tick(blocking=False)

    def _t_memory_add(self, a: dict[str, Any]) -> dict[str, Any]:
        from .memory import MemoryRejected
        try:
            e = self.memory.add(a["kind"], a["text"], a.get("tags"), source="mcp")
        except MemoryRejected as exc:
            raise ToolError(f"memory rejected: {exc}") from exc
        return {"id": e["id"]}

    def _t_memory_search(self, a: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"id": e["id"], "kind": e["kind"], "text": e["text"]} for e in self.memory.search(a["query"], a.get("limit", 5))]

    def _build_tools(self) -> list[Tool]:
        T = Tool
        mid = {"mission_id": dict(MISSION_ID)}
        return [
            T("health", "read", "System health: queue counts, quota, heavy-model holder, services, audit chain.", _s(), lambda a: self._t_health()),
            T("list_agents", "read", "List the 12 agent roles.", _s(), lambda a: self._t_list_agents()),
            T("list_models", "read", "List configured models, installation and quota state.", _s(), lambda a: self._t_list_models()),
            T("submit_mission", "write", "Queue a mission (repo alias + goal; optional structured edits, qa_profile, hints).", _s(
                title={"type": "string", "maxLength": 200, "_req": True}, goal={"type": "string", "maxLength": 8000, "_req": True},
                repo={"type": "string", "maxLength": 60, "_req": True}, qa_profile={"type": "string", "maxLength": 60},
                files_hint={"type": "array", "items": {"type": "string"}, "maxItems": 30}, size={"type": "string", "enum": ["S", "M", "L", "XL"]},
                role={"type": "string", "enum": sorted(ROLES)}, base_ref={"type": "string", "pattern": REF, "maxLength": 120},
                est_lines={"type": "integer", "minimum": 0, "maximum": 100000}, priority={"type": "integer", "minimum": 1, "maximum": 9},
                commit_message={"type": "string", "maxLength": 200}, edits={"type": "object"}), self._t_submit),
            T("mission_progress", "read", "Status, stage, attempts and latest events of a mission.", _s(**mid), self._t_progress),
            T("list_missions", "read", "List recent missions.", _s(status={"type": "string", "enum": sorted(state.ALL_STATES)},
                                                                       limit={"type": "integer", "minimum": 1, "maximum": 100}), self._t_list),
            T("mission_logs", "read", "Filtered (secret-scrubbed) event log of a mission.", _s(
                **mid, after_id={"type": "integer", "minimum": 0}, limit={"type": "integer", "minimum": 1, "maximum": 500}), self._t_logs),
            T("mission_diff", "read", "Scrubbed git diff of the mission branch.", _s(**mid, max_chars={"type": "integer", "minimum": 1000, "maximum": 60000}), self._t_diff),
            T("qa_results", "read", "QA and review-gate results.", _s(**mid), self._t_qa),
            T("mission_errors", "read", "Errors, rejected edits, retries.", _s(**mid), self._t_errors),
            T("retry_mission", "write", "Re-queue a FAILED/SUSPENDED/READY mission (resumes from checkpoints).", _s(**mid), self._t_retry),
            T("suspend_mission", "write", "Suspend a mission.", _s(**mid), self._t_suspend),
            T("resume_mission", "write", "Resume a suspended mission.", _s(**mid), self._t_resume),
            T("cancel_mission", "write", "Cancel a mission.", _s(**mid), self._t_cancel),
            T("github_publish_preview", "read", "What would be pushed to GitHub (branch, commits, files) + approval challenge. Pushes nothing.", _s(**mid), self._t_publish_preview),
            T("deploy_preview", "read", "Read-only Sandbox /health,/ready check and deploy preconditions. Deploys nothing.", _s(**mid), self._t_deploy_preview),
            T("authorize_publish", "approve", "Owner authorization to push the mission branch (non-force). Needs challenge + owner PIN.", _s(
                **mid, head_sha={"type": "string", "pattern": r"^[0-9a-f]{40}$", "maxLength": 40, "_req": True},
                challenge={"type": "string", "maxLength": 40, "_req": True}, owner_pin={"type": "string", "maxLength": 100, "_req": True}),
              lambda a: self._approve(a, "publish")),
            T("authorize_deploy", "approve", "Owner authorization to fast-forward the Sandbox integration branch. Needs challenge + owner PIN.", _s(
                **mid, head_sha={"type": "string", "pattern": r"^[0-9a-f]{40}$", "maxLength": 40, "_req": True},
                challenge={"type": "string", "maxLength": 40, "_req": True}, owner_pin={"type": "string", "maxLength": 100, "_req": True}),
              lambda a: self._approve(a, "deploy")),
            T("memory_add", "write", "Store a technical lesson (secrets and tenant data are stripped).", _s(
                kind={"type": "string", "enum": ["lesson", "decision", "error_pattern", "command_hint", "architecture"], "_req": True},
                text={"type": "string", "maxLength": 1500, "_req": True}, tags={"type": "array", "items": {"type": "string"}, "maxItems": 8}), self._t_memory_add),
            T("memory_search", "read", "Search technical memory.", _s(query={"type": "string", "maxLength": 200, "_req": True},
                                                                       limit={"type": "integer", "minimum": 1, "maximum": 20}), self._t_memory_search),
            T("orchestrator_tick", "orchestrate", "Run the next runnable mission in the background (used by n8n).", _s(), lambda a: self._t_tick()),
        ]

    # ---- JSON-RPC ------------------------------------------------------------------
    def handle(self, tok: dict[str, Any], req: Any) -> dict[str, Any] | None:
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or "method" not in req:
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
        rid, method, params = req.get("id"), req["method"], req.get("params") or {}
        if rid is None and method.startswith("notifications/"):
            return None

        def ok(result: Any) -> dict[str, Any]:
            return {"jsonrpc": "2.0", "id": rid, "result": result}

        if method == "initialize":
            return ok({"protocolVersion": "2025-03-26", "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": "pmc-ai-engineering", "version": __version__}})
        if method == "ping":
            return ok({})
        if method == "tools/list":
            visible = [t for t in self.tools.values() if t.scope in tok["scopes"]]
            return ok({"tools": [{"name": t.name, "description": t.desc, "inputSchema": t.schema} for t in visible]})
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            tool = self.tools.get(name) if isinstance(name, str) else None
            if tool is None:
                self.audit.record(tok["name"], str(name)[:60], "unknown_tool")
                return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "unknown tool"}}
            if tool.scope not in tok["scopes"]:
                self.audit.record(tok["name"], name, "denied_scope", {"needs": tool.scope})
                return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32001, "message": f"token lacks scope '{tool.scope}'"}}
            safe_args = {k: ("[hidden]" if k in ("owner_pin", "challenge") else v) for k, v in (args.items() if isinstance(args, dict) else [])}
            try:
                _validate(tool.schema, args)
                result = tool.fn(args)
                self.audit.record(tok["name"], name, "ok", safe_args)
                return ok({"content": [{"type": "text", "text": scrub_secrets(json.dumps(result, default=str, ensure_ascii=False))}], "isError": False})
            except ToolError as exc:
                self.audit.record(tok["name"], name, "rejected", {**safe_args, "reason": str(exc)})
                return ok({"content": [{"type": "text", "text": scrub_secrets(str(exc))}], "isError": True})
            except Exception as exc:  # noqa: BLE001
                self.audit.record(tok["name"], name, "error", {**safe_args, "error": type(exc).__name__})
                return ok({"content": [{"type": "text", "text": f"internal error: {type(exc).__name__}"}], "isError": True})
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "method not found"}}


def make_server(app: McpApp, host: str, port: int, url_secret_path: bool = False) -> ThreadingHTTPServer:
    class H(BaseHTTPRequestHandler):
        server_version = "pmc-ai/4"

        def log_message(self, *a: Any) -> None:  # silence default access log (may contain URL secrets)
            return

        def _send(self, code: int, body: dict[str, Any] | None = None) -> None:
            raw = json.dumps(body or {}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/healthz":
                self._send(200, {"ok": True, "service": "pmc-ai-engineering", "version": __version__})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            ip = self.client_address[0]
            if app.rate_limited(ip):
                app.audit.record("-", "auth", "rate_limited", {"ip": ip})
                return self._send(429, {"error": "too many failed attempts"})
            token = ""
            path = self.path.split("?")[0]
            if path == "/mcp":
                h = self.headers.get("Authorization", "")
                token = h[7:].strip() if h.lower().startswith("bearer ") else ""
            elif url_secret_path and path.startswith("/mcp/"):
                token = path[5:]
            else:
                return self._send(404, {"error": "not found"})
            tok = app.authenticate(token) if token else None
            if tok is None:
                app.note_failure(ip)
                app.audit.record("-", "auth", "denied", {"ip": ip})
                return self._send(401, {"error": "unauthorized"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self._send(400, {"error": "bad length"})
            if n <= 0 or n > MAX_BODY:
                return self._send(413, {"error": "body size not allowed"})
            try:
                req = json.loads(self.rfile.read(n).decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return self._send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            if isinstance(req, list):
                return self._send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "batch not supported"}})
            resp = app.handle(tok, req)
            if resp is None:
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self._send(200, resp)

    return ThreadingHTTPServer((host, port), H)
