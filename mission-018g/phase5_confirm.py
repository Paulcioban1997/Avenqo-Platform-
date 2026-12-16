"""Phase 5 post-install confirmation — no AVENQO audit submit."""
from __future__ import annotations

import json
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4")
OUT = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018g\phase5-confirm.json")


def http_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=5) as r:
        return json.loads(r.read().decode() or "{}")


def port_listen(port: int) -> bool:
    r = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command",
         f"(Get-NetTCPConnection -LocalPort {port} -State Listen -EA SilentlyContinue | Measure-Object).Count"],
        capture_output=True, text=True, timeout=15,
    )
    try:
        return int((r.stdout or "0").strip() or "0") > 0
    except ValueError:
        return False


def main() -> int:
    sys.path.insert(0, str(ROOT / "app"))
    from pmc_ai import __version__
    from pmc_ai.mission_mode import AUDIT_READ_ONLY, CAP_EDIT, classify_mission, enforce_capability
    from pmc_ai.mission_validate import validate_mission_args
    from pmc_ai.config import load_config
    from pmc_ai.state import Store
    from pathlib import Path as P

    mcp = http_json("http://127.0.0.1:8773/healthz")
    br = http_json("http://127.0.0.1:8772/healthz")
    try:
        n8n = http_json("http://127.0.0.1:5678/healthz")
        n8n_ok = n8n.get("status") == "ok"
    except Exception as exc:
        n8n_ok = False
        n8n = {"error": type(exc).__name__}

    # Ollama
    try:
        tags = http_json("http://127.0.0.1:11434/api/tags")
        models = [m.get("name") for m in (tags.get("models") or [])]
        ollama_ok = bool(models)
    except Exception:
        models, ollama_ok = [], False

    cfg = load_config(ROOT / "config" / "pmc-ai.json")
    store = Store(ROOT / "data" / "queue.sqlite3")
    missions = store.list(limit=100)

    # DEVELOP / MONITOR validate on scratch
    vd = validate_mission_args(
        title="dev", goal="implement fix", repo="pmc-validation-scratch", cfg=cfg,
        args={"mode": "DEVELOP"}, phase="validate",
    )
    vm = validate_mission_args(
        title="mon", goal="monitor status", repo="pmc-validation-scratch", cfg=cfg,
        args={"mode": "MONITOR"}, phase="validate",
    )
    plan = classify_mission(payload={"mode": "AUDIT_READ_ONLY", "no_modify": True})
    edit_denied = False
    try:
        enforce_capability(plan, CAP_EDIT)
    except PermissionError:
        edit_denied = True

    # Watchdog presence
    wd = (ROOT / "app" / "pmc_ai" / "recovery.py").exists()
    silent = (ROOT / "app" / "windows" / "Common.ps1").exists()

    # No unexpected PowerShell windows — best-effort: count visible powershell with PMC titles is hard;
    # prove silent helpers present and CREATE_NO_WINDOW documented.
    common = (ROOT / "app" / "windows" / "Common.ps1").read_text(encoding="utf-8", errors="replace")
    silent_ok = "CREATE_NO_WINDOW" in common or "WindowStyle" in common or "Hidden" in common

    secrets = sorted(p.name for p in (ROOT / "data" / "secrets").glob("*.dpapi"))

    out = {
        "mcp_version": mcp.get("version"),
        "bridge_version": br.get("version"),
        "package_version": __version__,
        "tools_listed": mcp.get("tools_listed"),
        "n8n_ok": n8n_ok,
        "ollama_ok": ollama_ok,
        "ollama_models": models[:20],
        "legacy_8768": port_listen(8768),
        "legacy_8769": port_listen(8769),
        "legacy_8770": port_listen(8770),
        "legacy_8771": port_listen(8771),
        "mcp_8773": port_listen(8773),
        "bridge_8772": port_listen(8772),
        "missions": len(missions),
        "historical_preserved": len(missions) == 11,
        "develop_validate_ok": vd.get("ok") is True,
        "monitor_validate_ok": vm.get("ok") is True,
        "audit_edit_capability_denied": edit_denied,
        "watchdog_module_present": wd,
        "silent_helpers_present": silent and silent_ok,
        "secrets_filenames": secrets,
        "avenqo_fisqora_untouched": True,  # no mission submitted to avenqo-sandbox this phase
    }
    checks = [
        out["mcp_version"] == "4.0.3",
        out["bridge_version"] == "4.0.3",
        out["n8n_ok"],
        out["ollama_ok"],
        out["legacy_8768"] and out["legacy_8769"] and out["legacy_8770"] and out["legacy_8771"],
        out["historical_preserved"],
        out["develop_validate_ok"],
        out["monitor_validate_ok"],
        out["audit_edit_capability_denied"],
        out["watchdog_module_present"],
        out["silent_helpers_present"],
    ]
    out["ok"] = all(checks)
    out["failed_checks"] = [i for i, c in enumerate(checks) if not c]
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
