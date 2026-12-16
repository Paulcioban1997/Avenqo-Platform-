"""Isolated AUDIT_READ_ONLY proof against drill/temp repo (no live touch)."""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from pmc_ai import state
from pmc_ai.approvals import ApprovalKey
from pmc_ai.memory import Memory
from pmc_ai.mission_mode import classify_mission
from pmc_ai.pipeline import Orchestrator
from pmc_ai.router import ModelSpec, Router


class P:
    def chat(self, *a, **k):
        return json.dumps({
            "findings": [{"level": "info", "rule": "ok", "path": "-", "detail": "n"}],
            "summary": "ok", "blockers": [], "timeouts": [],
        })


def main() -> int:
    root = Path(tempfile.mkdtemp())
    repo = root / "repo"
    repo.mkdir()
    subprocess.check_call(["git", "init", "-q"], cwd=repo)
    subprocess.check_call(["git", "config", "user.email", "t@t"], cwd=repo)
    subprocess.check_call(["git", "config", "user.name", "t"], cwd=repo)
    (repo / "a.txt").write_text("hello\n", encoding="utf-8")
    subprocess.check_call(["git", "add", "-A"], cwd=repo)
    subprocess.check_call(["git", "commit", "-q", "-m", "i"], cwd=repo)
    subprocess.check_call(["git", "checkout", "-q", "-b", "integration/test"], cwd=repo)
    data = root / "data"
    data.mkdir()
    cfg = {
        "data_dir": str(data),
        "repos": {
            "proj": {
                "path": str(repo),
                "base_ref": "integration/test",
                "integration_branch": "integration/test",
                "github_repo": "acme/avenqo-sandbox",
            }
        },
        "models": [{"name": "m", "provider": "ollama", "tier": "XL"}],
        "providers": {"ollama": {"base_url": "http://127.0.0.1:11434"}},
        "limits": {
            "lease_seconds": 60, "max_attempts": 2, "context_tokens": 2000,
            "context_time_s": 5, "edit_repair_rounds": 0, "qa_output_chars": 2000,
            "max_diff_lines": 500,
        },
        "protected_paths": [".env*"],
        "qa_profiles": {},
        "publish": {
            "branch_prefix": "pmc-ai/", "environment": "sandbox",
            "deploy_mode": "pr_merge", "allow_direct_integration_push": False,
        },
        "ci": {"ignore_check_patterns": []},
    }
    store = state.Store(data / "q.sqlite3")
    orch = Orchestrator(
        cfg, store, Router([ModelSpec.from_dict(m) for m in cfg["models"]], store),
        {"ollama": P()}, Memory(data / "m.jsonl"), ApprovalKey(data / "k"),
        ci_provider=lambda r, s: {"state": "success"},
        sandbox_checker=lambda c, s: {"healthy": True, "backend": {"git_sha": s, "matches_expected": True}},
    )
    plan = classify_mission(title="Audit", goal="read-only audit", payload={"mode": "AUDIT_READ_ONLY"})
    assert plan.mode == "AUDIT_READ_ONLY"
    mid = store.submit(title="Audit", goal="read-only audit", repo="proj", payload={"mode": "AUDIT_READ_ONLY"})
    assert orch.drain() == [mid]
    m = store.get(mid)
    assert m["status"] == "READY_FOR_REVIEW" and "edit_head" not in m["checkpoint"]
    stages = [e["data"].get("stage") for e in store.events(mid, limit=200) if e["kind"] == "stage"]
    assert "edit" not in stages
    print(json.dumps({
        "audit_ok": True, "status": m["status"], "stages": stages,
        "report": m["checkpoint"].get("report_path"), "no_edit_head": True,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
