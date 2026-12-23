from __future__ import annotations

import argparse
import getpass
import json
import sys
import threading
import time
from pathlib import Path

from .config import load_config
from .mcp_server import make_server
from .owner_pin import OwnerPin
from .runtime import build, create_token, watch_specs
from .recovery import LockHeld, Watchdog


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pmc-ai")
    ap.add_argument("--config", help="config JSON (or env PMC_AI_CONFIG)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the MCP server (binds 127.0.0.1 unless --host given)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int)
    s.add_argument("--embedded-worker", action="store_true", help="also tick the queue every 5s (no n8n needed)")
    s.add_argument("--url-secret-path", action="store_true", help="accept token as /mcp/<token> for clients that cannot send headers "
                   "(the URL is a bearer token, NOT sufficient protection by itself; refused with --oauth-only)")
    s.add_argument("--oauth-only", action="store_true", help="accept only OAuth access tokens (overrides mcp.auth_mode; needs mcp.oauth.enabled)")
    sub.add_parser("drain", help="run queued missions until none are runnable")
    sub.add_parser("tick", help="run at most one mission (blocking)")
    w = sub.add_parser("watchdog", help="probe services once and restart per config")
    w.add_argument("--dry-run", action="store_true")
    t = sub.add_parser("token-create", help="create an API token (printed once)")
    t.add_argument("--name", required=True)
    t.add_argument("--scopes", default="read,write", help="comma list of read,write,approve,orchestrate")
    sub.add_parser("oauth-grants", help="list OAuth grants (ChatGPT connections) with status; no secrets are shown")
    r = sub.add_parser("oauth-revoke", help="revoke OAuth grants immediately (all their access and refresh tokens)")
    r.add_argument("--grant", help="grant id from oauth-grants")
    r.add_argument("--all", action="store_true", help="revoke every active grant")
    sub.add_parser("set-owner-pin", help="set the owner PIN used by authorize_* tools")
    sub.add_parser("audit-verify", help="verify the audit hash chain")
    sub.add_parser("selftest", help="offline self-check used by the updater (no network, no config needed)")
    b = sub.add_parser("bridge-mission015", help="local :8772/mission015 → V4 :8773/mcp bridge (keeps n8n ChatGPT connector)")
    b.add_argument("--host", default="127.0.0.1")
    b.add_argument("--port", type=int, default=8772, help="listen port (workflow uses host.docker.internal:8772)")
    b.add_argument("--upstream", default=None, help="V4 base URL (default PMC_V4_MCP_URL or http://127.0.0.1:8773)")
    b.add_argument("--token-env", default="PMC_MISSION015_TOKEN", help="env var holding the shared bearer for /mission015")
    b.add_argument("--upstream-bearer-env", default="PMC_V4_MCP_BEARER",
                   help="env var for V4 MCP bearer (falls back to --token-env if unset)")
    d = sub.add_parser(
        "doctor-chatgpt-gateway",
        help="probe local n8n(:5678) + bridge(:8772) + V4(:8773); no secrets; Sandbox ChatGPT path",
    )
    d.add_argument("--n8n", default="http://127.0.0.1:5678")
    d.add_argument("--bridge", default="http://127.0.0.1:8772")
    d.add_argument("--v4", default="http://127.0.0.1:8773")
    sub.add_parser("version")
    q = sub.add_parser("quota-mark", help="mark an external provider as quota-exhausted (forces local failover)")
    q.add_argument("--provider", required=True)
    q.add_argument("--hours", type=float, default=5.0)
    q.add_argument("--clear", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "version":
        from . import __version__
        print(__version__)
        return 0
    if a.cmd == "selftest":
        from .selftest import run
        return run()
    if a.cmd == "bridge-mission015":
        import os
        from .mission015_bridge import make_bridge_server
        token = os.environ.get(a.token_env, "").strip()
        up_bearer = os.environ.get(a.upstream_bearer_env, "").strip() or token
        upstream = (a.upstream or os.environ.get("PMC_V4_MCP_URL") or "http://127.0.0.1:8773").strip()
        if not token or not up_bearer:
            print(f"error: set {a.token_env} (and optionally {a.upstream_bearer_env}) to local bearers; never paste into ChatGPT",
                  file=sys.stderr)
            return 2
        if a.host not in ("127.0.0.1", "localhost", "::1"):
            print("error: bridge-mission015 must bind loopback only", file=sys.stderr)
            return 2
        try:
            srv = make_bridge_server(host=a.host, port=a.port, expected_token=token, upstream=upstream, upstream_bearer=up_bearer)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps({"service": "pmc-mission015-bridge", "listen": f"{a.host}:{a.port}", "path": "/mission015",
                          "upstream": upstream.rstrip("/") + "/mcp"}, ensure_ascii=False))
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            return 0
        return 0
    if a.cmd == "doctor-chatgpt-gateway":
        from .gateway_doctor import run_doctor
        report = run_doctor(n8n=a.n8n, bridge=a.bridge, v4=a.v4)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report.get("ok") else 1
    cfg = load_config(a.config)
    if a.cmd == "serve" and a.oauth_only:
        from .config import ConfigError, validate
        cfg.setdefault("mcp", {})["auth_mode"] = "oauth_only"
        try:
            validate(cfg)
        except ConfigError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    data = Path(cfg["data_dir"])

    if a.cmd == "token-create":
        print(create_token(data, a.name, [x for x in a.scopes.split(",") if x]))
        return 0
    if a.cmd == "set-owner-pin":
        p1, p2 = getpass.getpass("Owner PIN (min 8): "), getpass.getpass("Repeat: ")
        if p1 != p2:
            print("PINs differ", file=sys.stderr)
            return 1
        OwnerPin(data / "owner_pin.json").set(p1)
        print("owner PIN set")
        return 0
    if a.cmd in ("oauth-grants", "oauth-revoke"):
        from .audit import AuditLog
        from .oauth import OAuthServer
        srv = OAuthServer(cfg, data, AuditLog(data / "audit.jsonl"), OwnerPin(data / "owner_pin.json"))
        if a.cmd == "oauth-grants":
            print(json.dumps(srv.list_grants(), indent=1))
            return 0
        if bool(a.grant) == bool(a.all):
            print("give exactly one of --grant <id> or --all", file=sys.stderr)
            return 2
        if a.all:
            print(json.dumps({"revoked": srv.revoke_all()}))
            return 0
        ok = srv.revoke_grant(a.grant)
        print(json.dumps({"revoked": ok}))
        return 0 if ok else 1
    if a.cmd == "watchdog":
        try:
            rep = Watchdog(watch_specs(cfg), data / "watchdog.json").run_once(dry_run=a.dry_run)
        except LockHeld:
            print(json.dumps({"error": "another watchdog run is active"}))
            return 2
        print(json.dumps(rep, indent=1))
        return 0 if all(r["ok"] for r in rep) else 3

    store, orch, app = build(cfg)
    if a.cmd == "audit-verify":
        ok, n, msg = app.audit.verify()
        print(json.dumps({"ok": ok, "records": n, "message": msg}))
        return 0 if ok else 1
    if a.cmd == "quota-mark":
        import time as _t
        store.mark_quota_exhausted(a.provider, 0 if a.clear else _t.time() + a.hours * 3600, "marked by owner via CLI")
        print(json.dumps(store.quota_snapshot()))
        return 0
    if a.cmd == "tick":
        print(json.dumps(orch.tick(blocking=True)))
        return 0
    if a.cmd == "drain":
        print(json.dumps({"ran": orch.drain()}))
        return 0
    if a.cmd == "serve":
        if a.host not in ("127.0.0.1", "localhost", "::1"):
            print(f"WARNING: binding to {a.host}; put TLS and an authenticating tunnel in front.", file=sys.stderr)
        if a.url_secret_path:
            print("WARNING: --url-secret-path puts a bearer token in the URL (tunnel logs, history, Referer). It is an extra layer, "
                  "never sufficient protection; prefer mcp.oauth.", file=sys.stderr)
        if app.oauth_on is False and app.auth_mode == "oauth_only":
            print("error: oauth_only without OAuth", file=sys.stderr)
            return 2
        try:
            srv = make_server(app, a.host, a.port or cfg["ports"]["mcp"], url_secret_path=a.url_secret_path)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if a.embedded_worker:
            def loop() -> None:
                while True:
                    try:
                        orch.tick(blocking=True)
                    except Exception:  # noqa: BLE001
                        pass
                    time.sleep(5)
            threading.Thread(target=loop, daemon=True).start()
        print(f"pmc-ai MCP listening on {a.host}:{srv.server_address[1]}", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
