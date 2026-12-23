"""Real, non-destructive mission against a clone of the real AVENQO Sandbox repository.

Real: git objects of the Sandbox integration branch, worktree isolation, edit engine, QA subprocesses, review gate,
non-force publish (to a LOCAL bare remote, never to GitHub), and live read-only probes of the Sandbox URLs.
Not exercised: any LLM, GitHub itself, Railway/Render deploys, Windows, n8n, ChatGPT.

Enable with:  PMC_E2E_SOURCE_REPO=/path/to/Avenqo-Platform-  python -m pytest -m e2e
Optional:     PMC_E2E_PY_SITE=/path/with/backend/deps   (adds a real pytest QA step)
              PMC_E2E_EVIDENCE=/path/out.json           (writes the evidence JSON)
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from conftest import run_git
from pmc_ai import state
from pmc_ai.approvals import ApprovalKey
from pmc_ai.config import DEFAULTS, _merge, validate
from pmc_ai.deploy_check import check_sandbox
from pmc_ai.memory import Memory
from pmc_ai.pipeline import Orchestrator
from pmc_ai.router import Router

SOURCE = os.environ.get("PMC_E2E_SOURCE_REPO")
BRANCH = "integration/avenqo-sandbox-latest-20261113"
pytestmark = [pytest.mark.e2e, pytest.mark.skipif(not SOURCE, reason="set PMC_E2E_SOURCE_REPO to run")]


def test_real_sandbox_repo_mission(tmp_path):
    src = Path(SOURCE)
    probe = subprocess.run(["git", "-C", str(src), "rev-parse", "--verify", f"refs/remotes/origin/{BRANCH}"], capture_output=True, text=True)
    if probe.returncode != 0:
        pytest.skip(f"{BRANCH} not fetched in {src}")
    tip = probe.stdout.strip()
    bare, seed = tmp_path / "remote.git", tmp_path / "seed"
    run_git(tmp_path, "init", "-q", "--bare", "-b", BRANCH, str(bare))
    run_git(tmp_path, "--git-dir", str(bare), "fetch", "-q", str(src), f"+refs/remotes/origin/{BRANCH}:refs/heads/{BRANCH}")
    run_git(tmp_path, "clone", "-q", "-b", BRANCH, str(bare), str(seed))

    steps = [{"name": "diff-check", "argv": ["git", "diff", "--check", "HEAD~1", "HEAD"], "timeout_s": 60}]
    site = os.environ.get("PMC_E2E_PY_SITE")
    if site:
        steps.append({"name": "backend-pytest", "argv": ["{python}", "-m", "pytest", "tests/backend/test_cron_triggers.py", "-q", "-p", "no:cacheprovider"],
                      "timeout_s": 900, "env": {"PYTHONPATH": f".{os.pathsep}{site}", "ENVIRONMENT": "test", "DATABASE_URL": "sqlite:///:memory:"},
                      "env_random": ["AUTH_JWT_SECRET"]})
    cfg = validate(_merge(DEFAULTS, {
        "data_dir": str(tmp_path / "data"),
        "repos": {"avenqo-sandbox": {"path": str(seed), "base_ref": f"origin/{BRANCH}", "integration_branch": BRANCH,
                                      "github_repo": "Paulcioban1997/Avenqo-Platform-"}},
        "qa_profiles": {"real": steps},
    }))
    store = state.Store(tmp_path / "data" / "q.sqlite3")
    orch = Orchestrator(cfg, store, Router([], store), {}, Memory(tmp_path / "data" / "mem.jsonl"), ApprovalKey(tmp_path / "data" / "k"),
                        ci_provider=lambda repo, sha: {"state": "success"}, sandbox_checker=check_sandbox)

    note = "tools/pmc-ai-engineering/ e2e probe. Non-destructive documentation file; safe to delete.\n"
    mid = store.submit(title="e2e probe", goal="add a documentation probe", repo="avenqo-sandbox", payload={
        "qa_profile": "real", "commit_message": "docs: pmc-ai e2e probe",
        "edits": [{"op": "create", "path": "docs/pmc-ai-e2e-probe.md", "content": "# PMC AI e2e probe\n" + note}]})
    assert orch.drain() == [mid]
    m = store.get(mid)
    assert m["status"] == state.READY_FOR_REVIEW, m["last_error"]
    cp = m["checkpoint"]
    assert cp["base"] == tip
    assert cp["qa"]["passed"] and cp["review"]["passed"]
    assert [f["path"] for f in cp["preview"]["files"]] == ["docs/pmc-ai-e2e-probe.md"]
    assert run_git(seed, "status", "--porcelain").strip() == ""

    pv = orch.publish_preview(mid)
    orch.authorize(mid, "publish", pv["head_sha"], pv["publish_challenge"])
    assert orch.drain() == [mid] and store.get(mid)["status"] == state.PUBLISHED
    assert pv["branch"] in run_git(bare, "branch", "--list")
    assert run_git(bare, "rev-parse", BRANCH).strip() == tip

    live = check_sandbox(cfg, pv["head_sha"])
    evidence = {"integration_tip": tip, "mission_head": pv["head_sha"], "qa_steps": [(s["name"], s["passed"]) for s in cp["qa"]["steps"]],
                "review": cp["review"]["passed"], "published_to": "local bare remote (not GitHub)", "sandbox_live": {
                    "healthy": live["healthy"], "backend_git_sha": live["backend"].get("git_sha"),
                    "health_status": live["backend"]["/health"]["status"], "ready_status": live["backend"]["/ready"]["status"],
                    "frontend_status": live["frontend"]["/"]["status"], "not_checked": live["not_checked"]}}
    out = os.environ.get("PMC_E2E_EVIDENCE")
    if out:
        Path(out).write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(json.dumps(evidence, indent=2))
