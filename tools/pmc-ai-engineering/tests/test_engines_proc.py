"""PROCESS-LEVEL engine failover, budget and crash-recovery proof.

Labels
  real_process + stub_backed : a real `python -m pmc_ai drain` worker process runs the REAL aider / opencode binaries, which talk to
                               a scripted local OpenAI-compatible stub (tests/stub_llm.py). No real model: this proves routing,
                               failover, validation and recovery, never model quality.
  simulated                  : the `codex` executable is a shim that prints a quota error (no Codex account exists here) and the
                               V4 structured engine talks to FakeOllama (a local HTTP double of Ollama).
Skipped when aider / opencode are not installed (PMC_AIDER_BIN / PMC_OPENCODE_BIN or PATH).
"""
import json
import os
import signal
import stat
import sys
import time

import pytest

from conftest import run_git
from pmc_ai import state
from pmc_ai.engines.common import resolve_binary
from pmc_ai.runtime import create_token
from proc_harness import FakeOllama, Rig, mcp_call, wait_for
from stub_llm import StubLlm

AIDER = resolve_binary(None, "PMC_AIDER_BIN", ("aider",))
OPENCODE = resolve_binary(None, "PMC_OPENCODE_BIN", ("opencode",))
pytestmark = [pytest.mark.real_process, pytest.mark.stub_backed, pytest.mark.simulated, pytest.mark.real_git,
              pytest.mark.skipif(not (AIDER and OPENCODE), reason="aider and opencode are not both installed")]

GOOD_AIDER = {"text": "app/calc.py\n```python\n<<<<<<< SEARCH\n    return a - b\n=======\n    return a + b\n>>>>>>> REPLACE\n```\n"}
BAD_AIDER = {"text": "app/calc.py\n```python\n<<<<<<< SEARCH\n    return a * b\n=======\n    return a + b\n>>>>>>> REPLACE\n```\n"}
# OpenCode 2.4.x edit tool schema uses path (not legacy filePath).
GOOD_OC = {"tool_calls": [{"name": "edit", "arguments": {"path": "app/calc.py", "oldString": "return a - b", "newString": "return a + b"}}]}
AMBIGUOUS_OC = {"tool_calls": [{"name": "edit", "arguments": {"path": "app/calc.py", "oldString": "a", "newString": "b"}}]}
GIVE_UP = {"text": "I could not apply the edit."}

CODEX_SHIM = """#!{py}
import sys
if "--version" in sys.argv:
    print("codex-cli 0.9.0")
    sys.exit(0)
sys.stdin.read()
sys.stderr.write("ERROR: usage limit reached for your plan, try again later\\n")
sys.exit(1)
"""


OC_DOWN = "no_change"


def ep(stub):
    return {"kind": "openai", "base_url": stub.base_url, "local": True}


@pytest.fixture
def world(tmp_path, git_origin):
    """Factory: (rig, aider_stub, opencode_stub, ollama) with engines enabled and wired to the stubs."""
    cleanup = []

    def make(*, aider=(GOOD_AIDER,), opencode=(GOOD_OC, GIVE_UP), opencode_status=200, preference=None, codex=None, limits=None, lease_s=30, aider_delay=0.0,
             ollama_models=("small-local", "mid-local", "big-local")):
        a = StubLlm(list(aider), delay_s=aider_delay)
        o = StubLlm(list(opencode), tools_only=True, status=opencode_status)
        ol = FakeOllama(list(ollama_models), heavy=("big-local",))
        for s in (a, o):
            s.__enter__()
        cleanup.extend([lambda: a.__exit__(None, None, None), lambda: o.__exit__(None, None, None), ol.close])
        eng = {"enabled": True, "aider": {"bin": AIDER, "models": ["stub-model"], "endpoint": ep(a)},
               "opencode": {"bin": OPENCODE, "models": ["stub-model"], "endpoint": ep(o)}}
        if preference:
            eng["preference"] = preference
        if codex is not None:
            eng["codex"] = codex
        if limits:
            eng["limits"] = limits
        rig = Rig(tmp_path, git_origin, lease_s=lease_s, ollama=ol, extra={"engines": eng})
        cleanup.append(rig.cleanup)
        return rig, a, o, ol

    yield make
    for fn in reversed(cleanup):
        try:
            fn()
        except Exception:  # noqa: BLE001
            pass


def payload(size="M"):
    return {"qa_profile": "unit", "files_hint": ["app/calc.py"], "size": size}


def attempts_of(rig, mid):
    return [(e["data"]["engine"], e["data"]["kind"] or "ok") for e in rig.events(mid, "engine_attempt")]


def assert_clean_ready(rig, mid, engine):
    m = rig.mission(mid)
    assert m["status"] == state.READY_FOR_REVIEW, m["last_error"]
    assert m["checkpoint"]["engine"] == engine and m["checkpoint"]["qa"]["passed"]
    assert rig.commit_count(mid) == 1 and rig.remote_branches() == {"integration/test"}
    assert "return a + b" in (rig.workdir(mid) / "app" / "calc.py").read_text()
    assert "a - b" in (rig.seed / "app" / "calc.py").read_text()              # the user's clone is never touched
    assert not (rig.data / "attempts").exists() or not any((rig.data / "attempts").glob("*"))


# ---- (3) failover end to end ---------------------------------------------------------------------------------------------
def test_failover_opencode_fails_then_aider_applies(world):
    rig, aider, oc, _ = world(aider=[GOOD_AIDER], opencode=[GIVE_UP], preference={"M": ["opencode", "aider", "structured"]})
    mid = rig.submit(payload=payload("M"))
    rc, out = rig.run("drain", timeout=240)
    assert rc == 0, out
    assert attempts_of(rig, mid) == [("opencode", OC_DOWN), ("aider", "ok")]
    assert oc.requests and aider.requests                                      # both REAL binaries really ran against their stub
    assert_clean_ready(rig, mid, "aider")


def test_failover_aider_fails_then_v4_structured_engine_applies(world):
    rig, aider, _, ol = world(aider=[BAD_AIDER], preference={"M": ["aider", "structured"]})
    mid = rig.submit(payload=payload("M"))
    rc, out = rig.run("drain", timeout=240)
    assert rc == 0, out
    assert attempts_of(rig, mid) == [("aider", "search_replace_mismatch"), ("structured", "ok")]
    assert ol.chat_models() == ["mid-local"]                                   # structured engine = Ollama-first routing underneath
    assert_clean_ready(rig, mid, "structured")


def test_full_chain_codex_quota_then_opencode_then_aider_then_structured_and_quota_is_remembered(world, tmp_path):
    # Windows cannot CreateProcess a shebang script; use a .py shim (run_process normalizes it).
    shim = tmp_path / ("codex.py" if sys.platform == "win32" else "codex")
    shim.write_text(CODEX_SHIM.format(py=sys.executable))
    if sys.platform != "win32":
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    rig, aider, oc, ol = world(aider=[BAD_AIDER], opencode=[GIVE_UP], codex={"enabled": True, "bin": str(shim), "models": ["codex-model"]},
                               limits={"max_runs": 6})
    first = rig.submit(payload=payload("L"), title="first")
    rc, out = rig.run("drain", timeout=300)
    assert rc == 0, out
    assert attempts_of(rig, first) == [("codex", "quota"), ("opencode", OC_DOWN), ("aider", "search_replace_mismatch"), ("structured", "ok")]
    assert_clean_ready(rig, first, "structured")
    assert rig.store.quota_snapshot()["codex"]["active"] is True               # quota recorded persistently (hours)

    oc.steps, oc._scripted = [GOOD_OC, GIVE_UP], 0                             # next mission: OpenCode now works
    second = rig.submit(payload=payload("L"), title="second")
    rc, out = rig.run("drain", timeout=300)
    assert rc == 0, out
    sel = rig.events(second, "engine_selection")[0]["data"]
    assert "codex" not in sel["candidates"] and any(s["engine"] == "codex" and "quota" in s["reason"] for s in sel["skipped"]), sel
    assert attempts_of(rig, second) == [("opencode", "ok")]                    # the quota-limited engine is not even tried again
    assert rig.mission(second)["status"] == state.READY_FOR_REVIEW


def test_codex_enabled_but_binary_absent_is_skipped_and_local_engine_is_used(world, tmp_path):
    rig, _, oc, _ = world(opencode=[GOOD_OC, GIVE_UP], codex={"enabled": True, "bin": str(tmp_path / "no-such-codex")})
    mid = rig.submit(payload=payload("L"))
    rc, out = rig.run("drain", timeout=240)
    assert rc == 0, out
    sel = rig.events(mid, "engine_selection")[0]["data"]
    assert any(s["engine"] == "codex" for s in sel["skipped"]) and sel["candidates"][0] == "opencode"
    assert attempts_of(rig, mid) == [("opencode", "ok")]
    assert_clean_ready(rig, mid, "opencode")


# ---- (2) kill -9 while a REAL engine binary is running ---------------------------------------------------------------------
def test_kill9_worker_while_real_aider_runs_resumes_without_duplicates_or_leftovers(world):
    rig, aider, _, _ = world(aider=[GOOD_AIDER], aider_delay=120.0, preference={"M": ["aider", "structured"]}, lease_s=15)
    mid = rig.submit(payload=payload("M"))
    worker = rig.spawn("tick")
    wait_for(lambda: aider.requests, 90, what="REAL aider to be waiting on the stub (worker is mid-engine)")
    attempts_dir = rig.data / "attempts"
    assert any(attempts_dir.iterdir()), "an isolated attempt worktree must exist while the engine runs"
    st = rig.mission(mid)["checkpoint"]["engine_state"]
    assert st["runs"] == 1                                                       # budget consumed BEFORE the run: a crash still counts
    worker.kill9()
    try:                                                                         # hard-kill the worker tree (Task Scheduler "End task" / kill -9)
        if sys.platform == "win32":
            import subprocess as _sp
            _sp.run(["taskkill", "/T", "/F", "/PID", str(worker.pid)], capture_output=True, timeout=15)
        else:
            os.killpg(worker.pid, signal.SIGKILL)
    except (ProcessLookupError, OSError):
        pass
    aider.delay_s = 0.0
    rig.wait_lease_expired(mid, margin=0.5)
    assert rig.tick() == {"started": False, "reason": "no runnable mission"}
    m = rig.mission(mid)
    assert m["status"] == state.RETRY_WAIT and m["attempts"] == 1
    assert any(attempts_dir.iterdir())                                           # leftover attempt worktree from the dead worker
    rig.fast_forward_backoff(mid)
    rc, out = rig.run("drain", timeout=240)
    assert rc == 0, out
    assert rig.events(mid, "engine_orphans_removed"), "the resume must clean the dead worker's attempt worktree"
    m = rig.mission(mid)
    es = m["checkpoint"]["engine_state"]
    assert es["runs"] == 2 and es["by_engine"] == {"aider": 1, "structured": 1}   # the interrupted aider run counts: failover, not a free re-run
    assert_clean_ready(rig, mid, "structured")
    assert len(rig.events(mid, "edits_applied")) == 1
    assert run_git(rig.workdir(mid), "status", "--porcelain", "--untracked-files=no").strip() == ""


# ---- (5) per-mission budget exhaustion ------------------------------------------------------------------------------
def test_engine_run_budget_exhaustion_ends_failed_with_report_and_is_recoverable(world):
    rig, aider, _, _ = world(aider=[BAD_AIDER], preference={"M": ["aider"]}, limits={"max_runs": 1})
    token = create_token(rig.data, "proof", ["read", "write", "orchestrate", "approve"])
    mid = rig.submit(payload=payload("M"))
    rc, out = rig.run("drain", timeout=240)
    assert rc == 0, out
    m = rig.mission(mid)
    assert m["status"] == state.FAILED and "budget_exceeded" in m["last_error"] and m["attempts"] == 1           # non-retryable: straight to FAILED, no retry ladder
    assert m["lease_owner"] is None and m["lease_expires"] is None
    failed = rig.events(mid, "engine_failed")
    assert failed and failed[0]["data"]["kind"] == "budget_exceeded"
    assert len(rig.events(mid, "engine_attempt")) == 1 and m["checkpoint"]["engine_state"]["runs"] == 1   # no run beyond the budget
    assert not any((rig.data / "attempts").glob("*")) and run_git(rig.workdir(mid), "status", "--porcelain", "--untracked-files=no").strip() == ""
    assert rig.commit_count(mid) == 0 and rig.remote_branches() == {"integration/test"}
    assert rig.run("drain")[1].strip().endswith('{"ran": []}')                    # terminal: nothing is retried automatically

    srv, port = rig.serve(embedded_worker=False)
    rep = mcp_call(port, token, "mission_report", {"mission_id": mid})
    assert rep["mission"]["status"] == "FAILED" and "budget_exceeded" in rep["last_error"] and "retry" in rep["next_step"]

    aider.steps, aider._scripted = [GOOD_AIDER], 0                               # the owner raises the budget and retries
    cfg = json.loads(rig.cfg_path.read_text())
    cfg["engines"]["limits"]["max_runs"] = 4
    rig.cfg_path.write_text(json.dumps(cfg))
    assert mcp_call(port, token, "retry", {"mission_id": mid})["status"] == "QUEUED"
    rc, out = rig.run("drain", timeout=240)
    assert rc == 0, out
    assert_clean_ready(rig, mid, "aider")


def test_engine_time_budget_exhaustion_kills_the_engine_and_ends_the_mission(world):
    rig, aider, _, _ = world(aider=[GOOD_AIDER], aider_delay=120.0, preference={"M": ["aider"]}, limits={"max_seconds": 6, "max_runs": 4})
    mid = rig.submit(payload=payload("M"))
    t0 = time.monotonic()
    rc, out = rig.run("drain", timeout=240)
    assert rc == 0, out
    m = rig.mission(mid)
    assert m["status"] == state.FAILED and "budget_exceeded" in m["last_error"], m["last_error"]
    assert time.monotonic() - t0 < 100                                           # the 120 s generation was cut off, not waited for
    assert attempts_of(rig, mid) == [("aider", "timeout")]
    assert not any((rig.data / "attempts").glob("*")) and run_git(rig.workdir(mid), "status", "--porcelain", "--untracked-files=no").strip() == ""
