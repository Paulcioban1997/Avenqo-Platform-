"""Supervisor: selection, failover, budgets, restart/resume, git conflict. REAL git and a REAL sqlite store; the engines are
SIMULATED in-process fakes (see test_engines_adapters_sim / test_engines_real_stub for the CLI side)."""
import pytest

from engine_fakes import FIX_CALC, Crash, FakeEngine
from pmc_ai import git_ops, state
from pmc_ai.engines import EngineSupervisor, EngineTask, workspace

pytestmark = [pytest.mark.simulated, pytest.mark.real_git]

CALC = "app/calc.py"


class World:
    def __init__(self, tmp_path, git_origin, clock):
        self.tmp, self.clock = tmp_path, clock
        self.store = state.Store(tmp_path / "q.sqlite3", clock=clock)
        self.data = tmp_path / "data"
        self.data.mkdir(exist_ok=True)
        self.mid = self.store.submit(title="t", goal="fix add", repo="proj", payload={})
        self.wt = tmp_path / "wt"
        git_ops.ensure_worktree(git_origin["seed"], self.wt, "pmc-ai/" + self.mid, "origin/integration/test")
        self.sleeps: list[float] = []

    def sup(self, engines, **cfg):
        return EngineSupervisor(engines, store=self.store, data_dir=self.data, cfg=cfg, sleep=self.sleeps.append, clock=self.clock)

    def task(self, **kw):
        return EngineTask(mission_id=self.mid, goal="fix add", workdir=self.wt, size=kw.pop("size", "M"), timeout_s=60, **kw)

    def content(self):
        return (self.wt / CALC).read_text(encoding="utf-8")

    def engine_state(self):
        return self.store.get(self.mid)["checkpoint"]["engine_state"]


@pytest.fixture
def w(tmp_path, git_origin, clock):
    return World(tmp_path, git_origin, clock)


def ok_engine(name, **kw):
    return FakeEngine(name, [("edit", FIX_CALC)], **kw)


def fail_engine(name, kind, **kw):
    return FakeEngine(name, [("fail", kind)], **kw)


def attempts(out):
    return [(a["engine"], a["kind"] or "ok") for a in out.attempts]


# ---- selection -----------------------------------------------------------------------------------
def test_small_task_prefers_structured_and_applies_change(w):
    structured, aider = ok_engine("structured"), ok_engine("aider")
    out = w.sup({"structured": structured, "aider": aider}).run(w.task(size="S"))
    assert out.status == "ok" and out.engine == "structured" and out.files == [CALC] and not aider.runs
    assert "a + b" in w.content()
    assert git_ops.git(w.wt, "status", "--porcelain").strip() == "M app/calc.py"                 # uncommitted: the pipeline commits
    assert not list(workspace.attempts_root(w.data).glob("*"))                                    # attempt worktree removed


def test_complex_task_prefers_codex_when_enabled_and_available(w):
    codex, opencode = ok_engine("codex", external=True), ok_engine("opencode")
    out = w.sup({"codex": codex, "opencode": opencode, "aider": ok_engine("aider")}).run(w.task(size="L"))
    assert out.engine == "codex" and not opencode.runs and w.engine_state()["external_runs"] == 1


def test_medium_task_never_spends_external_quota_and_uses_aider(w):
    codex, aider = ok_engine("codex", external=True), ok_engine("aider")
    sel = w.sup({"codex": codex, "aider": aider}).select(w.task(size="M"))
    assert sel.names() == ["aider"] and not codex.runs
    assert w.sup({"codex": codex}, preference={"M": ["codex"]}).select(w.task(size="M")).skipped[0]["reason"].startswith("external_engine_reserved")


def test_explicit_edits_always_go_to_the_deterministic_structured_engine(w):
    structured, codex = ok_engine("structured"), ok_engine("codex", external=True)
    assert w.sup({"structured": structured, "codex": codex}).select(w.task(size="XL", edits=[{"op": "replace"}])).names() == ["structured"]


def test_local_only_blocks_every_external_engine(w):
    sup = w.sup({"codex": ok_engine("codex", external=True), "opencode": ok_engine("opencode")}, local_only=True)
    sel = sup.select(w.task(size="XL"))
    assert sel.names() == ["opencode"] and {"engine": "codex", "reason": "local_only"} in sel.skipped


def test_codex_quota_exhausted_falls_back_to_local_engines_then_returns(w, clock):
    codex, opencode = ok_engine("codex", external=True, quota_key="codex"), ok_engine("opencode")
    w.store.mark_quota_exhausted("codex", clock() + 3600, "weekly limit")
    sup = w.sup({"codex": codex, "opencode": opencode})
    out = sup.run(w.task(size="L"))
    assert out.engine == "opencode" and not codex.runs                      # codex never even started: quota table says exhausted
    clock.advance(3601)
    assert sup.select(w.task(size="L")).names()[0] == "codex"               # quota window over: external engine is eligible again


def test_quota_hit_during_run_is_recorded_and_next_engine_is_local(w):
    codex = fail_engine("codex", "quota", external=True, quota_key="codex")
    out = w.sup({"codex": codex, "opencode": ok_engine("opencode")}).run(w.task(size="L"))
    assert out.status == "ok" and out.engine == "opencode" and attempts(out)[0] == ("codex", "quota")
    assert w.store.quota_exhausted("codex")
    # a different mission sees the quota table and does not even try codex
    mid2 = w.store.submit(title="t2", goal="g", repo="proj", payload={})
    assert w.sup({"codex": codex, "opencode": ok_engine("opencode")}).select(EngineTask(mission_id=mid2, goal="g", workdir=w.wt, size="L")).names() == ["opencode"]


def test_cursor_codex_claude_unavailable_chain_still_reaches_a_local_engine(w):
    engines = {"cursor": ok_engine("cursor", external=True, available=False, reason="binary_not_found"),
               "codex": ok_engine("codex", external=True, available=False, reason="disabled_in_config"),
               "claude": ok_engine("claude", external=True, available=False, reason="binary_not_found"),
               "opencode": ok_engine("opencode")}
    sup = w.sup(engines)
    sel = sup.select(w.task(size="XL"))
    assert sel.names() == ["opencode"] and {s["reason"] for s in sel.skipped if s["engine"] != "opencode"} >= {"unavailable: binary_not_found", "unavailable: disabled_in_config"}
    assert sup.run(w.task(size="XL")).engine == "opencode"


# ---- failover ------------------------------------------------------------------------------------
def test_opencode_ambiguous_edit_fails_over_to_structured_not_aider(w):
    oc, aider, st = fail_engine("opencode", "ambiguous_edit"), ok_engine("aider"), ok_engine("structured")
    out = w.sup({"opencode": oc, "aider": aider, "structured": st}).run(w.task(size="L"))
    assert out.status == "ok" and out.engine == "structured" and attempts(out) == [("opencode", "ambiguous_edit"), ("structured", "ok")]
    assert "opencode failed with ambiguous_edit" in st.runs[0].feedback                      # next engine gets the failure as a hint


def test_aider_search_replace_mismatch_fails_over_to_structured(w):
    out = w.sup({"aider": fail_engine("aider", "search_replace_mismatch"), "structured": ok_engine("structured")}).run(w.task(size="M"))
    assert out.engine == "structured" and attempts(out)[0] == ("aider", "search_replace_mismatch")


def test_json_error_and_timeout_and_crash_all_fail_over(w):
    engines = {"opencode": fail_engine("opencode", "json_error"), "aider": FakeEngine("aider", [("raise", RuntimeError("boom"))]),
               "structured": fail_engine("structured", "timeout"), "codex": ok_engine("codex", external=True)}
    out = w.sup(engines, local_only=True).run(w.task(size="L"))
    assert out.status == "failed" and [a["kind"] for a in out.attempts] == ["json_error", "timeout", "engine_error"]   # structured promoted after json_error; codex excluded: local_only


def test_ollama_model_unavailable_defers_instead_of_failing(w):
    engines = {n: ok_engine(n, available=False, reason="model_unavailable") for n in ("opencode", "aider", "structured")}
    out = w.sup(engines).run(w.task())
    assert out.status == "deferred" and out.defer_s >= 30 and w.sleeps == []


def test_nothing_installed_at_all_is_a_clear_failure(w):
    engines = {n: ok_engine(n, available=False, reason="binary_not_found") for n in ("opencode", "aider")}
    out = w.sup(engines).run(w.task())
    assert out.status == "failed" and out.kind == "unavailable" and "binary_not_found" in out.message


def test_validation_failure_is_rolled_back_and_next_engine_runs(w):
    bad = FakeEngine("aider", [("write", {CALC: b"\xef\xbb\xbfdef add(a, b):\n    return a + b\n"})])             # BOM introduced
    out = w.sup({"aider": bad, "structured": ok_engine("structured")}).run(w.task())
    assert out.engine == "structured" and attempts(out)[0] == ("aider", "validation")
    assert not w.content().startswith("\ufeff") and "a + b" in w.content()


def test_engine_that_changes_nothing_is_no_change_and_fails_over(w):
    out = w.sup({"aider": FakeEngine("aider", [("write", {})]), "structured": ok_engine("structured")}).run(w.task())
    assert attempts(out) == [("aider", "no_change"), ("structured", "ok")]


def test_secret_in_engine_diff_is_rejected(w):
    from engine_fakes import fake_secret
    leak = FakeEngine("aider", [("write", {"app/cfg.py": f"KEY = '{fake_secret()}'\n"})])
    out = w.sup({"aider": leak, "structured": ok_engine("structured")}).run(w.task())
    assert attempts(out)[0] == ("aider", "validation") and not (w.wt / "app" / "cfg.py").exists()


# ---- bounded loops ---------------------------------------------------------------------------------
def test_all_engines_failing_terminates_within_max_runs(w):
    engines = {n: fail_engine(n, "engine_error") for n in ("opencode", "aider", "structured")}
    out = w.sup(engines).run(w.task())
    assert out.status == "failed" and sum(len(e.runs) for e in engines.values()) == 3 and out.retryable    # each engine tried once, then stop
    assert w.sleeps == []


def test_transient_endpoint_error_is_retried_once_with_backoff_then_fails_over(w):
    flaky = fail_engine("aider", "endpoint_unreachable")
    out = w.sup({"aider": flaky, "structured": ok_engine("structured")}).run(w.task())
    assert out.engine == "structured" and len(flaky.runs) == 2 and w.sleeps == [5.0]
    assert attempts(out) == [("aider", "endpoint_unreachable")] * 2 + [("structured", "ok")]


def test_transient_error_recovering_on_retry_stays_on_same_engine(w):
    flaky = FakeEngine("aider", [("fail", "endpoint_unreachable"), ("edit", FIX_CALC)])
    out = w.sup({"aider": flaky, "structured": ok_engine("structured")}).run(w.task())
    assert out.engine == "aider" and len(flaky.runs) == 2 and len(w.sleeps) == 1


def test_max_runs_budget_is_a_hard_stop_and_survives_restart_and_mission_retry(w):
    engines = {n: fail_engine(n, "engine_error") for n in ("opencode", "aider", "structured")}
    sup = w.sup(engines, limits={"max_runs": 2})
    out = sup.run(w.task())
    assert out.status == "failed" and out.kind == "budget_exceeded" and w.engine_state()["runs"] == 2
    again = w.sup(engines, limits={"max_runs": 2}).run(w.task())                  # "service restart": fresh supervisor, same store
    assert again.kind == "budget_exceeded" and sum(len(e.runs) for e in engines.values()) == 2


def test_operator_retry_resets_the_budget_epoch(w):
    engines = {"aider": fail_engine("aider", "engine_error")}
    sup = w.sup(engines, limits={"max_runs": 1})
    first = sup.run(w.task())
    assert first.kind == "budget_exceeded" and attempts(first) == [("aider", "engine_error")]
    assert sup.run(w.task()).attempts == [] and len(engines["aider"].runs) == 1               # exhausted: nothing runs
    st = w.engine_state()
    st["marker"] = 5                                    # the mission's attempt counter is now lower than the marker: operator retry
    w.store.set_stage(w.mid, "edit", {"engine_state": st})
    assert attempts(sup.run(w.task())) == [("aider", "engine_error")] and w.engine_state()["runs"] == 1


def test_time_budget_is_enforced_with_reported_durations(w):
    engines = {"aider": FakeEngine("aider", [("fail", "engine_error")], duration_s=100.0), "opencode": fail_engine("opencode", "engine_error", duration_s=100.0),
               "structured": ok_engine("structured")}
    out = w.sup(engines, limits={"max_seconds": 150}).run(w.task())
    assert out.status == "failed" and out.kind == "budget_exceeded" and not engines["structured"].runs


def test_per_mission_external_run_budget(w):
    codex = fail_engine("codex", "engine_error", external=True)
    out = w.sup({"codex": codex, "opencode": fail_engine("opencode", "engine_error")}, limits={"max_external_runs": 1}).run(w.task(size="XL"))
    assert len(codex.runs) == 1 and out.status == "failed"
    sel = w.sup({"codex": codex}, limits={"max_external_runs": 1}).select(w.task(size="XL"), w.engine_state())
    assert {"engine": "codex", "reason": "already_tried_this_mission"} in sel.skipped


def test_circuit_breaker_puts_a_repeatedly_failing_engine_in_cooldown(w, clock):
    flaky = fail_engine("aider", "engine_error")
    sup = w.sup({"aider": flaky}, limits={"cooldown_after": 2, "cooldown_s": 600})
    for _ in range(2):
        mid = w.store.submit(title="x", goal="g", repo="proj", payload={})
        sup.run(EngineTask(mission_id=mid, goal="g", workdir=w.wt))
    sel = sup.select(w.task())
    assert sel.names() == [] and sel.skipped[0]["reason"] == "cooldown" and sel.blocked_for_s > 0
    out = sup.run(w.task())
    assert out.status == "deferred" and len(flaky.runs) == 2                      # waits instead of hammering the broken engine
    clock.advance(601)
    assert sup.select(w.task()).names() == ["aider"]
    import json
    assert json.loads((w.data / "engine-health.json").read_text())["aider"]["consecutive_failures"] == 2   # persisted across restarts


def test_defer_budget_is_bounded(w):
    engines = {"aider": ok_engine("aider", available=False, reason="ollama_unreachable")}
    sup = w.sup(engines, limits={"max_defers": 2})
    kinds = [sup.run(w.task()).status for _ in range(3)]
    assert kinds == ["deferred", "deferred", "failed"]


# ---- restart / resume / git conflict -----------------------------------------------------------------
def test_interrupted_mission_resume_cleans_orphan_attempt_and_keeps_budget(w):
    crashing = FakeEngine("aider", [("crash",)])
    with pytest.raises(Crash):
        w.sup({"aider": crashing, "structured": ok_engine("structured")}).run(w.task())
    root = workspace.attempts_root(w.data)
    assert w.engine_state()["runs"] == 1                                               # budget was consumed BEFORE the engine ran
    workspace.create_attempt(w.wt, root, w.mid, 7)                                      # leftover of a killed process
    resumed = w.sup({"aider": ok_engine("aider"), "structured": ok_engine("structured")})
    out = resumed.run(w.task())
    assert out.status == "ok" and out.engine == "structured"          # the engine that died is not retried blindly: next engine takes over
    assert w.engine_state()["runs"] == 2 and not list(root.glob(f"{w.mid}-a*"))
    assert any(e["kind"] == "engine_orphans_removed" for e in w.store.events(w.mid))


def test_git_conflict_is_retried_on_fresh_base_then_succeeds(w):
    eng = FakeEngine("aider", [("concurrent", w.wt, CALC, "def add(a, b):\n    return 0\n", FIX_CALC),
                               ("edit", {CALC: ("return 0", "return a + b")})])
    out = w.sup({"aider": eng, "structured": ok_engine("structured")}).run(w.task())
    assert out.engine == "aider" and attempts(out) == [("aider", "git_conflict"), ("aider", "ok")] and "a + b" in w.content()
    assert len(w.sleeps) == 1


def test_persistent_git_conflict_fails_over_and_leaves_worktree_consistent(w):
    eng = FakeEngine("aider", [("concurrent", w.wt, CALC, "def add(a, b):\n    return 0\n", FIX_CALC),
                               ("concurrent", w.wt, CALC, "def add(a, b):\n    return 1\n", {CALC: ("return 0", "return 2")})])
    sup = w.sup({"aider": eng, "structured": FakeEngine("structured", [("edit", {CALC: ("return 1", "return a + b")})])})
    out = sup.run(w.task())
    assert out.engine == "structured" and [a["kind"] for a in out.attempts] == ["git_conflict", "git_conflict", ""]
    assert "a + b" in w.content() and "<<<<" not in w.content() and not git_ops.git(w.wt, "ls-files", "-u").strip()


def test_secrets_in_failure_messages_are_scrubbed_from_events(w):
    from engine_fakes import fake_secret
    eng = FakeEngine("aider", [("raise", RuntimeError("auth failed with " + fake_secret()))])
    out = w.sup({"aider": eng}).run(w.task())
    blob = repr(out.attempts) + repr(w.store.events(w.mid)) + repr(w.engine_state())
    assert fake_secret() not in blob


def test_status_reports_plan_without_side_effects(w):
    sup = w.sup({"aider": ok_engine("aider"), "codex": ok_engine("codex", external=True, available=False, reason="disabled_in_config")})
    st = sup.status("L")
    assert st["plan"]["L"] == ["aider"] and st["engines"]["codex"]["available"] is False and not w.store.get(w.mid)["checkpoint"].get("engine_state")
