"""E2E: exercise published PMCAutonomous015 Code allowlist + bridge validate on TEMP repo."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4")
WORK = Path(__file__).resolve().parent
OUT = WORK / "e2e-published-result.json"


def load_token() -> str:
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
        raise RuntimeError("token load failed")
    return r.stdout.strip()


def extract_allowlist_from_active() -> list[str]:
    db = WORK / "database-live-after.sqlite"
    import sqlite3
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    vid = con.execute(
        "SELECT activeVersionId FROM workflow_entity WHERE id='PMCAutonomous015'"
    ).fetchone()[0]
    nodes = json.loads(
        con.execute(
            "SELECT nodes FROM workflow_history WHERE workflowId=? AND versionId=?",
            ("PMCAutonomous015", vid),
        ).fetchone()[0]
    )
    con.close()
    for n in nodes:
        if n.get("type") == "n8n-nodes-base.code":
            code = (n.get("parameters") or {}).get("jsCode") or ""
            start = code.find("allowed=[")
            end = code.find("];", start)
            return re.findall(r'["\']([a-z0-9_]+)["\']', code[start:end + 1])
    return []


def simulate_code_node(op: str, allowed: list[str]) -> dict:
    """Same gate as Valider enveloppe JSON — Operation interdite if missing."""
    op_n = (op or "").strip().lower()
    if not op_n or op_n not in allowed:
        return {"ok": False, "error": "Operation interdite", "op": op_n}
    return {"ok": True, "op": op_n}


def post_bridge(token: str, body: dict) -> tuple[int, dict]:
    raw = json.dumps(body).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:8772/mission015",
        data=raw,
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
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


def try_n8n_webhook(payload_obj: dict) -> dict:
    """Attempt form/webhook entry used by ChatGPT path (best-effort)."""
    body = json.dumps({"payload_json": json.dumps(payload_obj)}).encode()
    urls = [
        "http://127.0.0.1:5678/form/pmc-autonomous-015",
        "http://127.0.0.1:5678/webhook/pmc-autonomous-015",
        "http://127.0.0.1:5678/form-waiting/pmc-autonomous-015",
    ]
    results = []
    for url in urls:
        req = urllib.request.Request(
            url, data=body, method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                results.append({"url": url, "status": resp.status, "body": resp.read()[:300].decode("utf-8", "replace")})
        except urllib.error.HTTPError as e:
            results.append({"url": url, "status": e.code, "body": e.read()[:200].decode("utf-8", "replace")})
        except Exception as e:
            results.append({"url": url, "status": None, "error": type(e).__name__})
    return {"attempts": results}


def main() -> int:
    sys.path.insert(0, str(ROOT / "app"))
    from pmc_ai.state import Store

    store = Store(ROOT / "data" / "queue.sqlite3")
    before = len(store.list(limit=100))
    allowed = extract_allowlist_from_active()

    # 1) Old fail case must now pass allowlist
    gate_ok = simulate_code_node("validate_mission", allowed)
    gate_aliases = {
        "validate": simulate_code_node("validate", allowed),
        "prevalidate": simulate_code_node("prevalidate", allowed),
        "submit_mission": simulate_code_node("submit_mission", allowed),
        "bogus": simulate_code_node("delete_production", allowed),
    }

    token = load_token()
    # 2) Full path after allowlist: bridge validate on TEMP repo
    code, data = post_bridge(token, {
        "op": "validate_mission",
        "args": {
            "title": "018G hotfix E2E",
            "goal": "Read-only findings only. Do not modify. Do not commit.",
            "repo": "pmc-validation-scratch",
            "mode": "AUDIT_READ_ONLY",
            "no_modify": True,
        },
    })
    verdict = (data.get("data") or {}) if isinstance(data, dict) else {}
    after = len(store.list(limit=100))

    webhook = try_n8n_webhook({
        "op": "validate_mission",
        "args": {
            "title": "018G hotfix form probe",
            "goal": "Read-only findings only.",
            "repo": "pmc-validation-scratch",
            "mode": "AUDIT_READ_ONLY",
            "no_modify": True,
        },
    })

    out = {
        "allowed_contains": {
            "validate": "validate" in allowed,
            "validate_mission": "validate_mission" in allowed,
            "prevalidate": "prevalidate" in allowed,
        },
        "code_node_gate_validate_mission": gate_ok,
        "code_node_aliases": gate_aliases,
        "bridge_http": code,
        "bridge_ok": bool(data.get("ok")),
        "verdict": verdict.get("verdict"),
        "mission_created": verdict.get("mission_created"),
        "missions_before": before,
        "missions_after": after,
        "missions_unchanged": before == after == 11,
        "repo": "pmc-validation-scratch",
        "avenqo_not_used": True,
        "webhook_probe": webhook,
    }
    out["ok"] = (
        out["allowed_contains"]["validate"]
        and out["allowed_contains"]["validate_mission"]
        and out["allowed_contains"]["prevalidate"]
        and gate_ok.get("ok") is True
        and gate_aliases["bogus"].get("ok") is False
        and out["bridge_ok"]
        and out["verdict"] == "PASS"
        and out["mission_created"] is False
        and out["missions_unchanged"]
    )
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
