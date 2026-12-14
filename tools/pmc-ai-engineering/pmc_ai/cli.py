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
    s.add_argument("--url-secret-path", action="store_true", help="accept token as /mcp/<token> for clients that cannot send headers")
    sub.add_parser("drain", help="run queued missions until none are runnable")
    sub.add_parser("tick", help="run at most one mission (blocking)")
    w = sub.add_parser("watchdog", help="probe services once and restart per config")
    w.add_argument("--dry-run", action="store_true")
    t = sub.add_parser("token-create", help="create an API token (printed once)")
    t.add_argument("--name", required=True)
    t.add_argument("--scopes", default="read,write", help="comma list of read,write,approve,orchestrate")
    sub.add_parser("set-owner-pin", help="set the owner PIN used by authorize_* tools")
    sub.add_parser("audit-verify", help="verify the audit hash chain")
    sub.add_parser("selftest", help="offline self-check used by the updater (no network, no config needed)")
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
    cfg = load_config(a.config)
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
        srv = make_server(app, a.host, a.port or cfg["ports"]["mcp"], url_secret_path=a.url_secret_path)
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
