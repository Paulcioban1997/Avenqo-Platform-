"""V4.0.2 pipeline modes — audits skip edit; monitor is no-modify; develop still edits."""
import json
from pathlib import Path

import pytest

from conftest import make_cfg
from pmc_ai import integrity_guard, state
from pmc_ai.approvals import ApprovalKey
from pmc_ai.memory import Memory
from pmc_ai.pipeline import Orchestrator
from pmc_ai.providers import ProviderUnavailable
from pmc_ai.router import ModelSpec, Router

FIX = [{"op": "replace", "path": "app/calc.py", "search": "return a - b", "replace": "return a + b"}]


class ScriptedProvider:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def chat(self, model, messages, *, json_mode=False, timeout_s=None):
        self.calls.append(messages[0]["content"][:40])
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def build(tmp_path, git_origin, provider=None):
    cfg = make_cfg(tmp_path, git_origin["seed"])
    store = state.Store(tmp_path / "data" / "q.sqlite3")
    models = [ModelSpec.from_dict(m) for m in cfg["models"]]
    router = Router(models, store)
    providers = {"ollama": provider or ScriptedProvider([])}
    orch = Orchestrator(
        cfg, store, router, providers, Memory(tmp_path / "data" / "mem.jsonl"), ApprovalKey(tmp_path / "data" / "k"),
        ci_provider=lambda repo, sha: {"state": "success"},
        sandbox_checker=lambda c, sha: {"healthy": True, "backend": {"git_sha": sha, "matches_expected": True}},
    )
    return cfg, store, orch


def test_audit_skips_edit_and_keeps_tree(tmp_path, git_origin):
    answers = [json.dumps({
        "findings": [{"level": "info", "rule": "ok", "path": "app/calc.py", "detail": "looks fine"}],
        "summary": "clean", "blockers": [], "timeouts": [],
    })]
    cfg, store, orch = build(tmp_path, git_origin, ScriptedProvider(answers))
    mid = store.submit(
        title="Security audit",
        goal="Read-only audit of calc; findings only",
        repo="proj",
        payload={"mode": "AUDIT_READ_ONLY", "no_modify": True},
    )
    assert orch.drain() == [mid]
    m = store.get(mid)
    assert m["status"] == state.READY_FOR_REVIEW
    cp = m["checkpoint"]
    assert cp["mission_mode"] == "AUDIT_READ_ONLY"
    assert "edit_head" not in cp
    assert cp.get("findings")
    assert cp.get("integrity", {}).get("unchanged") is True or (cp.get("integrity") or {}).get("unchanged") is True
    # stages must never have been 'edit'
    stages = [e["data"].get("stage") for e in store.events(mid, limit=1000) if e["kind"] == "stage"]
    assert "edit" not in stages
    assert "audit" in stages
    # worktree clean
    wd = orch._workdir(m)
    info = integrity_guard.detect_preexisting_mods(wd)
    assert info["has_local_mods"] is False
    assert Path(cfg["data_dir"], "reports", f"{mid}.json").exists()


class AlwaysDownProvider:
    def chat(self, model, messages, *, json_mode=False, timeout_s=None):
        raise ProviderUnavailable("down")


def test_audit_provider_unavailable_still_no_edit(tmp_path, git_origin):
    cfg, store, orch = build(tmp_path, git_origin, AlwaysDownProvider())
    mid = store.submit(title="Audit", goal="audit module", repo="proj", payload={"mode": "AUDIT_READ_ONLY", "no_modify": True})
    assert orch.drain() == [mid]
    m = store.get(mid)
    assert m["status"] == state.READY_FOR_REVIEW, m["last_error"]
    assert "edit_head" not in m["checkpoint"]
    assert "provider_unavailable" in (m["checkpoint"].get("blockers") or [])


def test_monitor_completes_without_edit(tmp_path, git_origin):
    cfg, store, orch = build(tmp_path, git_origin)
    mid = store.submit(title="Health", goal="Monitor status and integrity check", repo="proj", payload={"mode": "MONITOR"})
    assert orch.drain() == [mid]
    m = store.get(mid)
    assert m["status"] == state.DONE
    assert m["checkpoint"]["mission_mode"] == "MONITOR"
    assert "edit_head" not in m["checkpoint"]
    stages = [e["data"].get("stage") for e in store.events(mid, limit=1000) if e["kind"] == "stage"]
    assert "edit" not in stages


def test_develop_still_edits(tmp_path, git_origin):
    cfg, store, orch = build(tmp_path, git_origin)
    mid = store.submit(title="fix add", goal="make add() add", repo="proj", payload={"qa_profile": "unit", "edits": FIX, "mode": "DEVELOP"})
    assert orch.drain() == [mid]
    m = store.get(mid)
    assert m["status"] == state.READY_FOR_REVIEW
    assert m["checkpoint"].get("edit_head")
    assert m["checkpoint"]["mission_mode"] == "DEVELOP"


def test_authorize_denied_for_audit(tmp_path, git_origin):
    answers = [json.dumps({"findings": [], "summary": "ok", "blockers": [], "timeouts": []})]
    cfg, store, orch = build(tmp_path, git_origin, ScriptedProvider(answers))
    mid = store.submit(title="Audit", goal="audit", repo="proj", payload={"mode": "AUDIT_READ_ONLY", "no_modify": True})
    orch.drain()
    with pytest.raises(PermissionError):
        orch.authorize(mid, "publish", "0" * 40, "x")
