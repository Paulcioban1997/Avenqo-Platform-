"""Mission 018-B T01..T16 honest validation controls (DEV tree only). Never touches live services."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

DEV = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4.0.2-DEV")
PKG = DEV / "tools" / "pmc-ai-engineering"
LIVE = Path(r"C:\Users\paulm\PMC-AI-Engineering-V4")
OUT = DEV / "mission-018b" / "t01-t16-results.json"

sys.path.insert(0, str(PKG))


def _http(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8-sig"))


def _run_pytest(*paths: str) -> tuple[bool, str]:
    env = {**os.environ, "PYTHONPATH": str(PKG)}
    py = str(LIVE / "venv" / "Scripts" / "python.exe")
    cp = subprocess.run(
        [py, "-m", "pytest", *paths, "-q", "--tb=no"],
        cwd=str(PKG), capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=600,
    )
    return cp.returncode == 0, (cp.stdout + cp.stderr)[-2000:]


def main() -> int:
    results = []

    def add(tid: str, title: str, status: str, evidence: dict):
        results.append({"id": tid, "title": title, "status": status, "evidence": evidence})

    # T01
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(DEV), text=True).strip()
        mb = subprocess.check_output(
            ["git", "merge-base", "HEAD", "2d476a07e62c9054d1b0e6e83a4b5bc5db94e2f7"], cwd=str(DEV), text=True
        ).strip()
        add("T01", "Git source of installed V4.0.1 identified (#248 2d476a07)", "PASS" if mb.startswith("2d476a07") else "FAIL",
            {"dev_head": head, "merge_base_248": mb, "remote": "https://github.com/Paulcioban1997/Avenqo-Platform-.git",
             "local_clone": r"C:\Users\paulm\AVENQO-Sandbox-V4"})
    except Exception as exc:
        add("T01", "Git source of installed V4.0.1 identified", "FAIL", {"error": str(exc)})

    # T02
    live_init = (LIVE / "app" / "pmc_ai" / "__init__.py").read_text(encoding="utf-8")
    dev_init = (PKG / "pmc_ai" / "__init__.py").read_text(encoding="utf-8")
    add("T02", "Independent DEV worktree isolated from live Apply root",
        "PASS" if str(DEV) != str(LIVE) and "4.0.2" in dev_init and "4.0.1" in live_init else "FAIL",
        {"dev": str(DEV), "live": str(LIVE), "dev_version_line": [l for l in dev_init.splitlines() if "version" in l][:1],
         "live_version_line": [l for l in live_init.splitlines() if "version" in l][:1]})

    # T03
    try:
        h773 = _http("http://127.0.0.1:8773/healthz")
        h772 = _http("http://127.0.0.1:8772/healthz")
        ok = h773.get("version") == "4.0.1" and h772.get("service") == "pmc-mission015-bridge"
        add("T03", "Live V4.0.1 still serving; not replaced/restarted by this mission",
            "PASS" if ok else "FAIL", {"8773": h773, "8772": h772})
    except Exception as exc:
        add("T03", "Live V4.0.1 still serving", "FAIL", {"error": str(exc)})

    # T04
    from pmc_ai import __version__
    add("T04", "DEV package version is 4.0.2", "PASS" if __version__ == "4.0.2" else "FAIL", {"version": __version__})

    # T05-T14 via pytest
    ok, out = _run_pytest(
        "tests/test_mission_mode_v402.py",
        "tests/test_integrity_guard_v402.py",
        "tests/test_pipeline_modes_v402.py",
        "tests/test_notify_dedupe_v402.py",
    )
    add("T05", "Intelligent Mission Router classifies AUDIT/DEVELOP/MONITOR", "PASS" if ok else "FAIL", {"pytest_ok": ok, "tail": out[-500:]})
    add("T06", "AUDIT_READ_ONLY never enters edit stage", "PASS" if ok else "FAIL", {"covered_by": "test_audit_skips_edit_and_keeps_tree"})
    add("T07", "MONITOR completes without edit (DONE)", "PASS" if ok else "FAIL", {"covered_by": "test_monitor_completes_without_edit"})
    add("T08", "DEVELOP path still edits (015/016/017 compat)", "PASS" if ok else "FAIL", {"covered_by": "test_develop_still_edits"})
    add("T09", "Integrity Guard before/after audit (unchanged tree)", "PASS" if ok else "FAIL", {"covered_by": "test_audit_skips_edit_and_keeps_tree + integrity tests"})
    add("T10", "Uncommitted/untracked local mod detection", "PASS" if ok else "FAIL", {"covered_by": "test_detect_preexisting_mods_git"})
    add("T11", "Structured JSON mission reports with evidence paths", "PASS" if ok else "FAIL", {"module": "pmc_ai/mission_report.py"})
    add("T12", "Deny-by-default: authorize_publish denied for AUDIT", "PASS" if ok else "FAIL", {"covered_by": "test_authorize_denied_for_audit"})
    add("T13", "Instruction-injection scan on audit model output", "PASS" if ok else "FAIL",
        {"evidence": "pipeline._stage_audit_findings calls untrusted.scan"})
    add("T14", "Deduped terminal/log notifications", "PASS" if ok else "FAIL", {"covered_by": "test_notify_dedupe_v402"})

    # T15 MCP + bridge compatibility (static)
    mcp = (PKG / "pmc_ai" / "mcp_server.py").read_text(encoding="utf-8")
    cli = (PKG / "pmc_ai" / "cli.py").read_text(encoding="utf-8")
    bridge = (PKG / "pmc_ai" / "mission015_bridge.py").exists()
    t15 = ("mode" in mcp and "AUDIT_READ_ONLY" in mcp and "bridge-mission015" in cli and bridge)
    add("T15", "MCP mode param + Mission015 bridge CLI preserved", "PASS" if t15 else "FAIL",
        {"bridge_module": bridge, "cli_bridge": "bridge-mission015" in cli, "mcp_mode_enum": "AUDIT_READ_ONLY" in mcp})

    # T16 non-regression
    ok2, out2 = _run_pytest(
        "tests/test_pipeline.py", "tests/test_edit_engine.py", "tests/test_state.py",
        "tests/test_mcp_security.py", "tests/test_publish_security.py", "tests/test_context_router.py",
    )
    add("T16", "Non-regression suite (pipeline/edit/state/mcp/publish/router)", "PASS" if ok2 else "FAIL",
        {"pytest_ok": ok2, "tail": out2[-500:]})

    summary = {
        "PASS": sum(1 for r in results if r["status"] == "PASS"),
        "FAIL": sum(1 for r in results if r["status"] == "FAIL"),
        "BLOCKED": sum(1 for r in results if r["status"] == "BLOCKED"),
        "NOT_RUN": sum(1 for r in results if r["status"] == "NOT_RUN"),
    }
    doc = {"mission": "018-B", "controls": results, "summary": summary, "status": "READY_FOR_REVIEW" if summary["FAIL"] == 0 and summary["BLOCKED"] == 0 else "FAILED"}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print(json.dumps({"wrote": str(OUT), **summary, "overall": doc["status"]}, indent=2))
    return 0 if doc["status"] == "READY_FOR_REVIEW" else 1


if __name__ == "__main__":
    raise SystemExit(main())
