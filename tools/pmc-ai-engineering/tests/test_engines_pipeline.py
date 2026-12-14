"""Engines wired into the real Orchestrator (real git, real pytest QA subprocess). Engines are SIMULATED in-process fakes."""
import pytest

from conftest import make_cfg
from engine_fakes import FIX_CALC, Crash, FakeEngine
from pmc_ai import git_ops, state
from pmc_ai.approvals import ApprovalKey
from pmc_ai.engines import EngineSupervisor
from pmc_ai.memory import Memory
from pmc_ai.pipeline import Orchestrator
from pmc_ai.router import ModelSpec, Router

pytestmark = [pytest.mark.simulated, pytest.mark.real_git]


class Boom:
    def chat(self, *a, **k):
        raise AssertionError("the legacy single-model path must not run when engines are enabled")


def build(tmp_path, git_origin, engines, clock=None, **sup_cfg):
    cfg = make_cfg(tmp_path, git_origin["seed"])
    store = state.Store(tmp_path / "data" / "q.sqlite3", **({"clock": clock} if clock else {}))
    router = Router([ModelSpec.from_dict(m) for m in cfg["models"]], store)
    sup = EngineSupervisor(engines, store=store, data_dir=cfg["data_dir"], cfg=sup_cfg, sleep=lambda s: None)
    orch = Orchestrator(cfg, store, router, {"ollama": Boom()}, Memory(tmp_path / "data" / "mem.jsonl"), ApprovalKey(tmp_path / "data" / "k"),
                        ci_provider=lambda repo, sha: {"state": "success"},
                        sandbox_checker=lambda c, sha: {"healthy": True, "backend": {"git_sha": sha, "matches_expected": True}}, engines=sup)
    return cfg, store, orch, sup


def submit(store, **payload):
    return store.submit(title="fix add", goal="make add() add", repo="proj", payload={"qa_profile": "unit", "size": "M", **payload})


def test_engine_edit_reaches_review_with_engine_recorded(tmp_path, git_origin):
    cfg, store, orch, _ = build(tmp_path, git_origin, {"aider": FakeEngine("aider", [("edit", FIX_CALC)])})
    mid = submit(store)
    assert orch.drain() == [mid]
    m = store.get(mid)
    assert m["status"] == state.READY_FOR_REVIEW, m["last_error"]
    assert m["checkpoint"]["engine"] == "aider" and m["checkpoint"]["qa"]["passed"] and "1 passed" in m["checkpoint"]["qa"]["steps"][0]["output_tail"]
    assert [c["subject"] for c in git_ops.commits(orch._workdir(m), m["checkpoint"]["base"], "HEAD")] == ["pmc-ai: fix add"]
    assert "a - b" in (git_origin["seed"] / "app" / "calc.py").read_text()                     # the user's clone is never touched
    assert any(e["kind"] == "engine_outcome" for e in store.events(mid))


def test_failover_inside_a_mission_opencode_then_aider_then_structured(tmp_path, git_origin):
    engines = {"opencode": FakeEngine("opencode", [("fail", "ambiguous_edit")]), "aider": FakeEngine("aider", [("fail", "search_replace_mismatch")]),
               "structured": FakeEngine("structured", [("edit", FIX_CALC)])}
    cfg, store, orch, _ = build(tmp_path, git_origin, engines)
    mid = submit(store, size="L")
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.READY_FOR_REVIEW and m["checkpoint"]["engine"] == "structured"
    assert [a["kind"] for a in next(e for e in store.events(mid) if e["kind"] == "engine_outcome")["data"]["attempts"]] == ["ambiguous_edit", ""]


def test_ci_failure_style_qa_failure_stops_the_mission_before_publish(tmp_path, git_origin):
    bad = {"app/calc.py": ("return a - b", "return 0")}
    cfg, store, orch, _ = build(tmp_path, git_origin, {"aider": FakeEngine("aider", [("edit", bad)])})
    mid = submit(store)
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.FAILED and "QA failed" in m["last_error"] and "review" not in m["checkpoint"] and "publish" not in m["checkpoint"]


def test_all_engines_failing_fails_the_mission_with_a_clear_reason(tmp_path, git_origin):
    engines = {n: FakeEngine(n, [("fail", "ambiguous_edit")]) for n in ("opencode", "aider")}
    cfg, store, orch, _ = build(tmp_path, git_origin, engines)
    mid = submit(store)
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.FAILED and "all engines failed" in m["last_error"] and "ambiguous_edit" in m["last_error"]
    assert Memory(tmp_path / "data" / "mem.jsonl").search("Engines failed", 3)


def test_retryable_engine_failures_go_through_mission_backoff_not_failure(tmp_path, git_origin):
    cfg, store, orch, _ = build(tmp_path, git_origin, {"aider": FakeEngine("aider", [("fail", "timeout"), ("edit", FIX_CALC)])})
    mid = submit(store)
    orch.drain()
    assert store.get(mid)["status"] == state.RETRY_WAIT


def test_no_engine_usable_defers_without_consuming_attempts(tmp_path, git_origin):
    eng = FakeEngine("aider", [("edit", FIX_CALC)], available=False, reason="ollama_unreachable")
    cfg, store, orch, _ = build(tmp_path, git_origin, {"aider": eng})
    mid = submit(store)
    orch.drain()
    m = store.get(mid)
    assert m["status"] == state.QUEUED and m["next_run_at"] > store.clock() and m["attempts"] <= 1 and not eng.runs


def test_service_restart_mid_engine_run_resumes_and_completes(tmp_path, git_origin, clock):
    crashing = FakeEngine("aider", [("crash",), ("edit", FIX_CALC)])
    engines = {"aider": crashing, "structured": FakeEngine("structured", [("edit", FIX_CALC)])}
    cfg, store, orch, _ = build(tmp_path, git_origin, engines, clock=clock)
    mid = submit(store)
    m = store.claim(orch.worker_id, lease_seconds=60)
    with pytest.raises(Crash):                                 # the worker process dies inside the engine run
        orch.run_claimed(m)
    assert store.get(mid)["status"] == state.RUNNING and store.get(mid)["checkpoint"]["engine_state"]["runs"] == 1
    clock.advance(10_000)                                      # lease expires
    store.recover_expired()
    clock.advance(10_000)
    # restart: brand-new store, supervisor and orchestrator over the same files
    cfg2, store2, orch2, sup2 = build(tmp_path, git_origin, engines, clock=clock)
    assert orch2.drain() == [mid]
    m2 = store2.get(mid)
    assert m2["status"] == state.READY_FOR_REVIEW, m2["last_error"]
    assert m2["checkpoint"]["engine_state"]["runs"] == 2 and m2["checkpoint"]["engine"] == "structured"
    assert len(git_ops.commits(orch2._workdir(m2), m2["checkpoint"]["base"], "HEAD")) == 1
    assert not list((tmp_path / "data" / "attempts").glob(f"{mid}-a*"))


def test_engines_disabled_by_default_keeps_legacy_behaviour(tmp_path, git_origin):
    from pmc_ai.config import DEFAULTS
    assert DEFAULTS["engines"] == {"enabled": False}
