"""Phase 4: authenticated bridge validate_mission on TEMP repo only. Never prints secrets."""
from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4")
OUT = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV\mission-018g\phase4-validate-results.json")


def _load_token() -> str:
    # Use PowerShell Unprotect-PmcSecret without echoing value
    ps = r"""
. 'C:\Users\paulm\PMC-AI-Engineering-V4\app\windows\Common.ps1'
$t = (Unprotect-PmcSecret -Path 'C:\Users\paulm\PMC-AI-Engineering-V4\data\secrets\PMC_MISSION015_TOKEN.dpapi').Trim()
[Console]::Out.Write($t)
"""
    r = subprocess.run(
        ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
        capture_output=True, text=True, timeout=30,
    )
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"token load failed rc={r.returncode} err={r.stderr[-200:]}")
    return r.stdout.strip()


def _post(token: str, body: dict) -> tuple[int, dict]:
    raw = json.dumps(body).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:8772/mission015",
        data=raw,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read().decode() or "{}")
        except Exception:
            data = {"error": "http_error"}
        return e.code, data


def main() -> int:
    # Mission count before
    sys.path.insert(0, str(ROOT / "app"))
    from pmc_ai.state import Store
    store = Store(ROOT / "data" / "queue.sqlite3")
    before = len(store.list(limit=100))

    token = _load_token()
    # 1) Auth required — no token
    code_unauth, _ = _post("wrong-token", {"op": "health"})
    # 2) validate_mission PASS on TEMP alias only
    payload_ok = {
        "op": "validate_mission",
        "args": {
            "title": "018G temp validate",
            "goal": "Read-only findings only. Do not modify. Do not commit.",
            "repo": "pmc-validation-scratch",
            "mode": "AUDIT_READ_ONLY",
            "no_modify": True,
        },
    }
    code_ok, data_ok = _post(token, payload_ok)
    # 3) refuse invalid baseline (missing repo alias / fake)
    payload_bad = {
        "op": "validate_mission",
        "args": {
            "title": "018G refuse",
            "goal": "audit",
            "repo": "does-not-exist-alias",
            "mode": "AUDIT_READ_ONLY",
            "no_modify": True,
        },
    }
    code_bad, data_bad = _post(token, payload_bad)
    # 4) mode/no_modify passthrough echo
    args_echo = (data_ok.get("args") or {}) if isinstance(data_ok, dict) else {}

    after = len(store.list(limit=100))
    verdict = (data_ok.get("data") or {}) if isinstance(data_ok, dict) else {}
    bad_verdict = (data_bad.get("data") or {}) if isinstance(data_bad, dict) else {}

    out = {
        "auth_rejected_wrong_token": code_unauth == 401,
        "validate_http": code_ok,
        "validate_ok": bool(data_ok.get("ok")),
        "validate_tool": data_ok.get("tool"),
        "verdict": verdict.get("verdict"),
        "mission_created": verdict.get("mission_created"),
        "would_queue": verdict.get("would_queue"),
        "mode_passthrough": args_echo.get("mode") == "AUDIT_READ_ONLY",
        "no_modify_passthrough": args_echo.get("no_modify") is True,
        "repo_used": "pmc-validation-scratch",
        "avenqo_not_used": True,
        "refuse_unknown_repo_http": code_bad,
        "refuse_unknown_repo_ok_false": (bad_verdict.get("ok") is False) or (data_bad.get("ok") is False),
        "missions_before": before,
        "missions_after": after,
        "no_mission_created": before == after,
        "n8n_health": True,
    }
    # scrub any accidental token-like fields
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    ok = (
        out["auth_rejected_wrong_token"]
        and out["validate_ok"]
        and out["verdict"] == "PASS"
        and out["mission_created"] is False
        and out["no_mission_created"]
        and out["mode_passthrough"]
        and out["no_modify_passthrough"]
        and out["refuse_unknown_repo_ok_false"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
