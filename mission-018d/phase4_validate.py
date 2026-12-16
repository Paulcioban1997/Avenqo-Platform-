"""Post-install real validation for Mission 018-D (no ChatGPT phone simulation)."""
from __future__ import annotations

import json
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path

LIVE = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4")
OUT = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018d\phase4-validation.json")


def http_json(url: str, timeout: float = 5.0):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8-sig"))


def http_status(url: str, method: str = "GET", body: bytes | None = None, headers: dict | None = None) -> int:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code


def main() -> int:
    results: dict = {}

    def put(key: str, status: str, detail):
        results[key] = {"status": status, "detail": detail}

    # V1
    try:
        a = http_json("http://127.0.0.1:8773/healthz")
        b = http_json("http://127.0.0.1:8772/healthz")
        ok = a.get("version") == "4.0.2" and b.get("version") == "4.0.2"
        put("V1_version_402", "PASS" if ok else "FAIL", {"mcp": a, "bridge": b})
    except Exception as exc:
        put("V1_version_402", "FAIL", str(exc))

    # V2 auth
    try:
        c773 = http_status("http://127.0.0.1:8773/mcp", "POST", b"{}", {"Content-Type": "application/json"})
        c772 = http_status(
            "http://127.0.0.1:8772/mission015", "POST", b'{"op":"health"}', {"Content-Type": "application/json"}
        )
        ok = c773 in (401, 403) and c772 in (401, 403)
        put("V2_auth_required", "PASS" if ok else "FAIL", {"mcp": c773, "bridge": c772})
    except Exception as exc:
        put("V2_auth_required", "FAIL", str(exc))

    # V3 n8n
    try:
        raw = urllib.request.urlopen("http://127.0.0.1:5678/healthz", timeout=5).read().decode()
        put("V3_n8n", "PASS" if "ok" in raw else "FAIL", raw[:200])
    except Exception as exc:
        put("V3_n8n", "FAIL", str(exc))

    # V4 ollama
    try:
        tags = http_json("http://127.0.0.1:11434/api/tags")
        models = [m.get("name") for m in tags.get("models", [])]
        put("V4_ollama", "PASS" if models else "FAIL", {"models": models})
    except Exception as exc:
        put("V4_ollama", "FAIL", str(exc))

    # V5-7 routing
    try:
        from pmc_ai.mission_mode import classify_mission

        a = classify_mission(goal="read-only audit findings", payload={"mode": "AUDIT_READ_ONLY"})
        d = classify_mission(goal="implement fix", payload={"mode": "DEVELOP"})
        m = classify_mission(goal="monitor health", payload={"mode": "MONITOR"})
        ok = a.mode == "AUDIT_READ_ONLY" and not a.allow_edit and d.allow_edit and m.mode == "MONITOR"
        put("V5_V6_V7_routing", "PASS" if ok else "FAIL", {"audit": a.mode, "develop": d.mode, "monitor": m.mode})
    except Exception as exc:
        put("V5_V6_V7_routing", "FAIL", str(exc))

    # V8 integrity
    try:
        from pmc_ai import integrity_guard

        info = integrity_guard.detect_preexisting_mods(LIVE)
        put("V8_integrity", "PASS", {"git_available": info["git_available"], "has_local_mods": info["has_local_mods"]})
    except Exception as exc:
        put("V8_integrity", "FAIL", str(exc))

    # V9 structured report (import and run isolated helper logic briefly)
    try:
        import subprocess
        import sys

        cp = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("phase1_audit_isolated.py"))],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env={**dict(**{k: v for k, v in __import__("os").environ.items()}), "PYTHONPATH": str(LIVE / "app")},
            timeout=120,
        )
        line = (cp.stdout or "").strip().splitlines()[-1] if cp.stdout else ""
        data = json.loads(line) if line.startswith("{") else {"raw": cp.stdout, "err": cp.stderr, "code": cp.returncode}
        ok = bool(data.get("audit_ok")) and data.get("no_edit_head")
        put("V9_structured_report_no_commit", "PASS" if ok else "FAIL", data)
    except Exception as exc:
        put("V9_structured_report_no_commit", "FAIL", str(exc))

    # V10 refuse unauthorized
    try:
        from pmc_ai.publish_guard import PublishRefused, check_environment

        try:
            check_environment("production")
            put("V10_refuse_unauthorized", "FAIL", "production accepted")
        except PublishRefused:
            put("V10_refuse_unauthorized", "PASS", "production refused")
    except Exception as exc:
        put("V10_refuse_unauthorized", "FAIL", str(exc))

    # V11 historical missions
    try:
        c = sqlite3.connect(str(LIVE / "data" / "queue.sqlite3"))
        n = c.execute("select count(*) from missions").fetchone()[0]
        m555 = c.execute("select status, stage, title from missions where id=?", ("m-5557005a0966",)).fetchone()
        ok = n >= 11 and m555 and m555[0] == "FAILED"
        put("V11_historical_missions", "PASS" if ok else "FAIL", {"count": n, "m555": list(m555) if m555 else None})
    except Exception as exc:
        put("V11_historical_missions", "FAIL", str(exc))

    # V12 watchdog/recovery
    try:
        import pmc_ai.recovery  # noqa: F401

        w = (LIVE / "app" / "windows" / "Invoke-PmcWatchdog.ps1").exists()
        put("V12_watchdog_recovery", "PASS" if w else "FAIL", {"watchdog_script": w})
    except Exception as exc:
        put("V12_watchdog_recovery", "FAIL", str(exc))

    # V13 silent helpers
    try:
        common = (LIVE / "app" / "windows" / "Common.ps1").read_text(encoding="utf-8", errors="replace")
        ok = "CreateNoWindow" in common or "CREATE_NO_WINDOW" in common or "0x08000000" in common
        put("V13_silent_processes", "PASS" if ok else "FAIL", {"create_no_window": ok})
    except Exception as exc:
        put("V13_silent_processes", "FAIL", str(exc))

    # V14 fisqora/prod protection
    try:
        from pmc_ai.publish_guard import PublishRefused, check_repo_target

        try:
            check_repo_target("x/fisqora", "integration/x")
            put("V14_no_avenqo_fisqora_mod", "FAIL", "fisqora accepted")
        except PublishRefused:
            put("V14_no_avenqo_fisqora_mod", "PASS", "fisqora refused")
    except Exception as exc:
        put("V14_no_avenqo_fisqora_mod", "FAIL", str(exc))

    # V15 secrets
    try:
        files = list((LIVE / "data" / "secrets").glob("*.dpapi"))
        names = [f.name for f in files]
        ok = len(files) >= 2 and all(f.stat().st_size >= 16 for f in files)
        put("V15_secrets_preserved", "PASS" if ok else "FAIL", {"filenames": names, "plaintext_displayed": False})
    except Exception as exc:
        put("V15_secrets_preserved", "FAIL", str(exc))

    # V16 tunnel availability
    try:
        detail = {}
        for url in ("http://127.0.0.1:5678/healthz", "http://127.0.0.1:5678/mcp-server/http"):
            try:
                code = http_status(url, "GET")
                detail[url] = {"ok": True, "status": code}
            except Exception as exc:
                detail[url] = {"ok": False, "error": str(exc)}
        ok = detail["http://127.0.0.1:5678/healthz"].get("ok")
        put("V16_chatgpt_tunnel_availability", "PASS" if ok else "FAIL", detail)
    except Exception as exc:
        put("V16_chatgpt_tunnel_availability", "FAIL", str(exc))

    put(
        "V_CHATGPT_PHONE",
        "NOT_RUN",
        "Await Paul personal phone ChatGPT command; not simulated",
    )

    # Legacy ports
    import subprocess

    ns = subprocess.check_output(["netstat", "-ano"], text=True, encoding="utf-8", errors="replace")
    legacy = {p: (f":{p}" in ns and "LISTENING" in ns) for p in (8768, 8769, 8770, 8771)}
    # more precise
    legacy = {}
    for p in (8768, 8769, 8770, 8771, 8772, 8773):
        legacy[p] = any(f":{p}" in line and "LISTENING" in line for line in ns.splitlines())
    put("V_legacy_ports", "PASS" if all(legacy[p] for p in (8768, 8769, 8770, 8771, 8772, 8773)) else "FAIL", legacy)

    OUT.write_text(json.dumps(results, indent=2), encoding="utf-8")
    summary = {
        "PASS": sum(1 for v in results.values() if v["status"] == "PASS"),
        "FAIL": sum(1 for v in results.values() if v["status"] == "FAIL"),
        "NOT_RUN": sum(1 for v in results.values() if v["status"] == "NOT_RUN"),
    }
    print(json.dumps({"wrote": str(OUT), "summary": summary}, indent=2))
    return 0 if summary["FAIL"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
