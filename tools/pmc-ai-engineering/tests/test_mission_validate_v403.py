"""V4.0.3 fail-closed validate_mission + AUDIT gates — TEMP repos only (never AVENQO)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import make_cfg, run_git
from pmc_ai import integrity_guard, state
from pmc_ai.approvals import ApprovalKey
from pmc_ai.memory import Memory
from pmc_ai.mission015_bridge import parse_mission015
from pmc_ai.mission_mode import AUDIT_READ_ONLY, CAP_COMMIT, CAP_EDIT, classify_mission, enforce_capability
from pmc_ai.mission_validate import ValidationRefused, assert_audit_exec_gate, probe_repo_baseline, validate_mission_args
from pmc_ai.pipeline import Orchestrator
from pmc_ai.router import ModelSpec, Router


class ScriptedProvider:
    def __init__(self, answers):
        self.answers = list(answers)

    def chat(self, model, messages, *, json_mode=False, timeout_s=None):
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


AUDIT_FINDINGS = json.dumps({"findings": [{"level": "info", "rule": "ok", "path": "-", "detail": "n/a"}],
                             "summary": "clean", "blockers": [], "timeouts": []})


# ---- T01 validate_mission PASS does not queue ------------------------------------
def test_T01_validate_pass_no_queue(tmp_path, git_origin):
    cfg, store, orch = build(tmp_path, git_origin)
    before = len(store.list(limit=100))
    v = validate_mission_args(
        title="Preflight audit",
        goal="Findings only; do not modify; do not commit",
        repo="proj",
        cfg=cfg,
        args={"mode": "AUDIT_READ_ONLY", "no_modify": True},
        phase="validate",
    )
    assert v["ok"] is True and v["verdict"] == "PASS"
    assert v["mission_created"] is False and v["would_queue"] is False
    assert v["worker_launched"] is False and v["target_repo_modified"] is False
    assert len(store.list(limit=100)) == before
    assert orch.drain() == []


# ---- T02 validate refuses missing no_modify --------------------------------------
def test_T02_refuse_audit_without_no_modify(tmp_path, git_origin):
    cfg, _, _ = build(tmp_path, git_origin)
    v = validate_mission_args(
        title="Audit", goal="read-only audit", repo="proj", cfg=cfg,
        args={"mode": "AUDIT_READ_ONLY"}, phase="validate",
    )
    assert v["ok"] is False and "audit_no_modify_required" in v["blockers"]


# ---- T03 validate refuses missing mode for audit heuristic -----------------------
def test_T03_refuse_audit_without_explicit_mode(tmp_path, git_origin):
    cfg, _, _ = build(tmp_path, git_origin)
    v = validate_mission_args(
        title="Security audit", goal="read-only audit findings only", repo="proj", cfg=cfg,
        args={"no_modify": True}, phase="validate",
    )
    assert v["ok"] is False
    assert "audit_mode_required" in v["blockers"]


# ---- T04 refuse edits with AUDIT -------------------------------------------------
def test_T04_refuse_edits_with_audit(tmp_path, git_origin):
    cfg, _, _ = build(tmp_path, git_origin)
    v = validate_mission_args(
        title="Audit", goal="audit", repo="proj", cfg=cfg,
        args={"mode": "AUDIT_READ_ONLY", "no_modify": True,
              "edits": [{"op": "create", "path": "x.py", "content": "1"}]},
        phase="validate",
    )
    assert v["ok"] is False
    assert any(b.startswith("forbidden_arg") for b in v["blockers"])


# ---- T05 refuse unknown repo alias -----------------------------------------------
def test_T05_refuse_unknown_repo(tmp_path, git_origin):
    cfg, _, _ = build(tmp_path, git_origin)
    v = validate_mission_args(
        title="Audit", goal="audit", repo="avenqo-sandbox", cfg=cfg,
        args={"mode": "AUDIT_READ_ONLY", "no_modify": True}, phase="validate",
    )
    assert v["ok"] is False and "unknown_repo_alias" in v["blockers"]
    # Never use AVENQO path even if aliased elsewhere
    assert "AVENQO" not in str(cfg["repos"]["proj"]["path"]).upper()


# ---- T06 refuse missing repo path ------------------------------------------------
def test_T06_refuse_missing_repo_path(tmp_path, git_origin):
    cfg, _, _ = build(tmp_path, git_origin)
    cfg["repos"]["proj"]["path"] = str(tmp_path / "does-not-exist-repo")
    v = validate_mission_args(
        title="Audit", goal="audit", repo="proj", cfg=cfg,
        args={"mode": "AUDIT_READ_ONLY", "no_modify": True}, phase="validate",
    )
    assert v["ok"] is False and "repo_missing" in v["blockers"]


# ---- T07 refuse non-git / integrity unavailable ----------------------------------
def test_T07_refuse_nongit_integrity(tmp_path, git_origin):
    bare = tmp_path / "nongit"
    bare.mkdir()
    (bare / "a.txt").write_text("x", encoding="utf-8")
    cfg, _, _ = build(tmp_path, git_origin)
    cfg["repos"]["proj"]["path"] = str(bare)
    v = validate_mission_args(
        title="Audit", goal="audit", repo="proj", cfg=cfg,
        args={"mode": "AUDIT_READ_ONLY", "no_modify": True}, phase="validate",
    )
    assert v["ok"] is False
    assert "git_unavailable" in v["blockers"] or "integrity_git_required" in v["blockers"]


# ---- T08 probe baseline incomplete without HEAD ----------------------------------
def test_T08_probe_missing_root_kind():
    p = probe_repo_baseline(Path("C:/Users/paulm/__pmc_v403_missing_baseline__"))
    assert p["ok"] is False
    assert "repo_missing" in p["blockers"]


# ---- T09 files_hint path escape refused ------------------------------------------
def test_T09_files_hint_escape(tmp_path, git_origin):
    cfg, _, _ = build(tmp_path, git_origin)
    v = validate_mission_args(
        title="Audit", goal="audit", repo="proj", cfg=cfg,
        args={"mode": "AUDIT_READ_ONLY", "no_modify": True, "files_hint": ["../outside.py"]},
        phase="validate",
    )
    assert v["ok"] is False and "files_hint_path_escape" in v["blockers"]


# ---- T10 reports outside audited repo --------------------------------------------
def test_T10_reports_outside_repo(tmp_path, git_origin):
    cfg, _, _ = build(tmp_path, git_origin)
    v = validate_mission_args(
        title="Audit", goal="audit", repo="proj", cfg=cfg,
        args={"mode": "AUDIT_READ_ONLY", "no_modify": True}, phase="validate",
    )
    assert v["ok"] is True
    assert any(c["name"] == "reports_outside_repo" and c["ok"] for c in v["checks"])
    # Poison: put data_dir inside repo → refuse
    cfg2 = dict(cfg)
    cfg2["data_dir"] = str(Path(cfg["repos"]["proj"]["path"]) / "nested-data")
    v2 = validate_mission_args(
        title="Audit", goal="audit", repo="proj", cfg=cfg2,
        args={"mode": "AUDIT_READ_ONLY", "no_modify": True}, phase="validate",
    )
    assert v2["ok"] is False and "reports_inside_audited_repo" in v2["blockers"]


# ---- T11 bridge forwards validate_mission ----------------------------------------
def test_T11_bridge_forwards_validate():
    tool, args = parse_mission015({
        "op": "validate_mission",
        "args": {"title": "t", "goal": "g", "repo": "proj", "mode": "AUDIT_READ_ONLY", "no_modify": True},
    })
    assert tool == "validate_mission"
    assert args["mode"] == "AUDIT_READ_ONLY" and args["no_modify"] is True
    tool2, _ = parse_mission015({"op": "prevalidate", "title": "t", "goal": "g", "repo": "proj"})
    assert tool2 == "validate_mission"


# ---- T12 submit-time refuse without queue ----------------------------------------
def test_T12_submit_gate_refuses_incomplete_audit(tmp_path, git_origin):
    cfg, store, orch = build(tmp_path, git_origin)
    v = validate_mission_args(
        title="Audit", goal="audit", repo="proj", cfg=cfg,
        args={"mode": "AUDIT_READ_ONLY"}, phase="submit",
    )
    assert v["ok"] is False
    assert len(store.list(limit=10)) == 0
    assert orch.drain() == []


# ---- T13 pre-exec gate + successful audit with dual flags ------------------------
def test_T13_pre_exec_and_audit_ok(tmp_path, git_origin):
    cfg, store, orch = build(tmp_path, git_origin, ScriptedProvider([AUDIT_FINDINGS]))
    mid = store.submit(
        title="Audit", goal="findings only", repo="proj",
        payload={"mode": "AUDIT_READ_ONLY", "no_modify": True},
    )
    assert orch.drain() == [mid]
    m = store.get(mid)
    assert m["status"] == state.READY_FOR_REVIEW
    assert "edit_head" not in m["checkpoint"]
    assert Path(cfg["data_dir"], "reports", f"{mid}.json").exists()
    stages = [e["data"].get("stage") for e in store.events(mid, limit=1000) if e["kind"] == "stage"]
    assert "edit" not in stages
    assert "validation-refused" not in stages


# ---- T14 pre-exec refuses when Git baseline disappears ---------------------------
def test_T14_pre_exec_refuses_broken_baseline(tmp_path, git_origin):
    cfg, store, orch = build(tmp_path, git_origin)
    mid = store.submit(
        title="Audit", goal="audit", repo="proj",
        payload={"mode": "AUDIT_READ_ONLY", "no_modify": True},
    )
    m = store.get(mid)
    from pmc_ai.mission_mode import classify_mission
    plan = classify_mission(title=m["title"], goal=m["goal"], payload=m["payload"])
    # Point repo at nongit path before exec gate
    broken = tmp_path / "broken"
    broken.mkdir()
    cfg["repos"]["proj"]["path"] = str(broken)
    with pytest.raises(ValidationRefused) as ei:
        assert_audit_exec_gate(m, plan, cfg)
    assert ei.value.code in ("integrity_unavailable", "git_unavailable") or "integrity" in ei.value.code


# ---- T15 DEVELOP / MONITOR still validate ----------------------------------------
def test_T15_develop_monitor_compat(tmp_path, git_origin):
    cfg, store, orch = build(tmp_path, git_origin)
    vd = validate_mission_args(
        title="Fix add", goal="implement add()", repo="proj", cfg=cfg,
        args={"mode": "DEVELOP", "edits": [{"op": "replace", "path": "app/calc.py",
                                            "search": "return a - b", "replace": "return a + b"}]},
        phase="validate",
    )
    assert vd["ok"] is True and vd["mode"] == "DEVELOP"
    vm = validate_mission_args(
        title="Health", goal="monitor status", repo="proj", cfg=cfg,
        args={"mode": "MONITOR"}, phase="validate",
    )
    assert vm["ok"] is True and vm["mode"] == "MONITOR"
    # MONITOR still runs without dual audit flags
    mid = store.submit(title="Health", goal="monitor", repo="proj", payload={"mode": "MONITOR"})
    assert orch.drain() == [mid]
    assert store.get(mid)["status"] == state.DONE


# ---- T16 never auto-switch AUDIT to DEVELOP + no AVENQO target -------------------
def test_T16_no_auto_develop_and_temp_repo_only(tmp_path, git_origin):
    cfg, store, orch = build(tmp_path, git_origin, ScriptedProvider([AUDIT_FINDINGS]))
    seed = Path(cfg["repos"]["proj"]["path"]).resolve()
    assert "AVENQO" not in str(seed).upper()
    assert "Avenqo-Platform" not in str(seed)
    v = validate_mission_args(
        title="Fix then audit", goal="implement patch then audit", repo="proj", cfg=cfg,
        args={"mode": "AUDIT_READ_ONLY", "no_modify": True}, phase="validate",
    )
    # Explicit AUDIT wins classify, but affirmative mutate language is refused fail-closed
    assert v["mode"] == "AUDIT_READ_ONLY"
    assert v["ok"] is False and "audit_goal_contradiction" in v["blockers"]
    # Clean AUDIT still succeeds end-to-end on temp repo
    mid = store.submit(
        title="Clean audit", goal="read-only findings only", repo="proj",
        payload={"mode": "AUDIT_READ_ONLY", "no_modify": True},
    )
    orch.drain()
    assert store.get(mid)["checkpoint"].get("mission_mode") == "AUDIT_READ_ONLY"
    assert integrity_guard.detect_preexisting_mods(orch._workdir(store.get(mid)))["has_local_mods"] is False


# ---- Hard proof: write/edit tools inaccessible during AUDIT (not prompt-only) -----
def test_audit_write_tools_inaccessible_code_gate(tmp_path, git_origin, monkeypatch):
    """CAP_EDIT/COMMIT denied; _stage_edit unreachable; apply_edits never called on AUDIT path."""
    from pmc_ai import edit_engine

    calls: list[str] = []

    def boom_apply(*a, **k):
        calls.append("apply_edits")
        raise AssertionError("apply_edits must not run during AUDIT_READ_ONLY")

    monkeypatch.setattr(edit_engine, "apply_edits", boom_apply)
    plan = classify_mission(
        title="Audit", goal="findings only",
        payload={"mode": "AUDIT_READ_ONLY", "no_modify": True},
    )
    assert plan.mode == AUDIT_READ_ONLY and not plan.allow_edit and not plan.allow_commit
    with pytest.raises(PermissionError):
        enforce_capability(plan, CAP_EDIT)
    with pytest.raises(PermissionError):
        enforce_capability(plan, CAP_COMMIT)

    cfg, store, orch = build(tmp_path, git_origin, ScriptedProvider([AUDIT_FINDINGS]))
    mid = store.submit(
        title="Audit", goal="findings only", repo="proj",
        payload={"mode": "AUDIT_READ_ONLY", "no_modify": True},
    )
    # Direct call to develop edit stage must refuse via capability gate
    m = store.get(mid)
    with pytest.raises(PermissionError):
        orch._stage_edit(m, tmp_path / "unused")
    assert orch.drain() == [mid]
    m2 = store.get(mid)
    assert m2["status"] == state.READY_FOR_REVIEW
    assert "edit_head" not in m2["checkpoint"]
    assert calls == []  # apply_edits never invoked
