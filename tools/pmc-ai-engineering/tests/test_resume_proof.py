"""PROCESS-LEVEL proof of autonomy: missions keep going with no MCP client attached, survive `kill -9`, resume from persisted
state, never duplicate side effects and never loop forever.

Label: real_process = real `python -m pmc_ai` OS processes, real SIGKILL, real SQLite queue, real git (bare remote), real QA
subprocesses. Parts that are NOT real are named in each docstring: `simulated` = local HTTP double (FakeGitHub / FakeOllama) or
a clock jump (`fast_forward_backoff` moves a stored backoff to "now" instead of sleeping it). No real model, no real GitHub.
"""
import json
import os
import secrets
import signal
import sys
import time

import pytest

from conftest import run_git
from fake_github import FakeGitHub
from pmc_ai import state
from pmc_ai.audit import AuditLog
from pmc_ai.runtime import create_token
from proc_harness import FIX_EDITS, Rig, mcp_call, wait_for

pytestmark = [pytest.mark.real_process, pytest.mark.real_git]
_win = sys.platform == "win32"

ALL_SCOPES = ["read", "write", "orchestrate", "approve"]


@pytest.fixture
def rig_factory(tmp_path, git_origin):
    rigs = []

    def make(**kw):
        r = Rig(tmp_path, git_origin, **kw)
        rigs.append(r)
        return r

    yield make
    for r in rigs:
        r.cleanup()


def edits_payload(profile="unit", **kw):
    return {"qa_profile": profile, "edits": FIX_EDITS, **kw}


# ---- (1) a mission runs detached from any MCP session ---------------------------------------------------------------------
def test_mission_runs_detached_with_no_mcp_client_attached_and_state_is_persisted(rig_factory):
    """real_process: the MCP server process runs the mission in its own worker thread. The only client interaction is ONE
    stateless submit call; the client is gone (no session exists) for the whole run."""
    rig = rig_factory()
    token = create_token(rig.data, "proof", ALL_SCOPES)
    srv, port = rig.serve()
    sub = mcp_call(port, token, "submit_mission", {"title": "detached", "goal": "make add() return a + b", "repo": "proj",
                                                   "qa_profile": "unit", "edits": FIX_EDITS})
    mid = sub["mission_id"]
    wait_for(lambda: rig.status(mid) == state.READY_FOR_REVIEW, 120, what="mission to reach READY_FOR_REVIEW with no client attached")
    # between the submit and the end of the mission the server saw no other tool call: nobody was watching
    calls = [r["action"] for r in AuditLog(rig.data / "audit.jsonl").tail(200) if r["outcome"] == "ok"]
    assert calls == ["submit_mission"], calls
    m = rig.mission(mid)
    assert m["checkpoint"]["qa"]["passed"] and m["checkpoint"]["review"]["passed"] and m["lease_owner"] is None
    assert rig.commit_count(mid) == 1
    # a brand-new client (no session, new connection) reads the persisted result afterwards
    report = mcp_call(port, token, "mission_report", {"mission_id": mid})
    assert report["mission"]["status"] == state.READY_FOR_REVIEW and "app/calc.py" in report["changes"]["files"][0]["path"]
    # and the persisted state survives the death of the server itself
    srv.kill9()
    assert rig.status(mid) == state.READY_FOR_REVIEW and rig.mission(mid)["checkpoint"]["edit_head"]


def test_detached_cli_worker_runs_queued_mission_without_any_server(rig_factory):
    """real_process: n8n / Task Scheduler style. A queued mission is picked up by a standalone `drain` process: no MCP server at all."""
    rig = rig_factory()
    mid = rig.submit(payload=edits_payload())
    rc, out = rig.run("drain")
    assert rc == 0 and json.loads(out.strip().splitlines()[-1]) == {"ran": [mid]}
    assert rig.status(mid) == state.READY_FOR_REVIEW and rig.commit_count(mid) == 1


# ---- (2) kill -9 the mission worker mid-run ----------------------------------------------------------------------------
def test_kill9_worker_mid_qa_resumes_after_lease_expiry_and_backoff_without_duplicates(rig_factory):
    """real_process, real time: SIGKILL of the worker while QA is running. The lease must protect the mission until it expires,
    the recovery must count an attempt and wait the real 30 s backoff, then the mission resumes from its checkpoint."""
    rig = rig_factory(lease_s=15)
    mid = rig.submit(payload=edits_payload("slow"))
    worker = rig.spawn("tick")
    wait_for(lambda: (rig.marks / "run-0").exists(), 60, what="QA to start (worker is mid-run)")
    recorded = (rig.marks / "run-0").read_text().strip()
    # On Windows the venv python launcher may re-exec; QA's getppid() is the real worker, not Popen's launcher pid.
    if _win:
        assert recorded.isdigit() and int(recorded) > 0
    else:
        assert recorded == str(worker.pid)                              # the QA step really ran under that worker
    pre = rig.mission(mid)
    assert pre["status"] == state.RUNNING and pre["stage"] == "qa" and pre["checkpoint"]["edit_head"] and pre["lease_owner"]
    worker.kill9()
    if _win and recorded.isdigit():
        # Ensure the real worker (not only the launcher) is dead so the lease goes stale.
        import subprocess as _sp
        _sp.run(["taskkill", "/T", "/F", "/PID", recorded], capture_output=True, timeout=15)

    after = rig.mission(mid)                                                # the crash left a stale RUNNING lease behind
    assert after["status"] == state.RUNNING and after["attempts"] == 0
    # while the lease is valid nobody may steal the mission (no double execution)
    t0 = time.time()
    assert rig.tick() == {"started": False, "reason": "no runnable mission"}
    assert not (rig.marks / "run-1").exists()
    rig.wait_lease_expired(mid, margin=0.5)

    # lease expired: the next worker recovers the mission, counts the attempt and schedules a backed-off retry (30 s for attempt 1)
    assert rig.tick() == {"started": False, "reason": "no runnable mission"}
    m = rig.mission(mid)
    assert m["status"] == state.RETRY_WAIT and m["attempts"] == 1 and "lease expired" in m["last_error"]
    assert m["lease_owner"] is None and m["lease_expires"] is None
    delay = m["next_run_at"] - time.time()
    assert 20 < delay <= 30.5, delay
    assert rig.tick() == {"started": False, "reason": "no runnable mission"}   # backoff respected: not retried early
    assert not (rig.marks / "run-1").exists()

    wait_for(lambda: m["next_run_at"] <= time.time(), 40, what="the real backoff to elapse")
    res = rig.tick(timeout=180)
    assert res["started"] and res["mission_id"] == mid
    done = rig.mission(mid)
    assert done["status"] == state.READY_FOR_REVIEW, done["last_error"]
    assert time.time() - t0 >= 30                                           # the retry really waited for the backoff
    # resumed from the checkpoint: edit stage not replayed, QA re-run once, exactly one commit and one local branch
    assert len(rig.events(mid, "edits_applied")) == 1
    assert (rig.marks / "run-1").exists() and not (rig.marks / "run-2").exists()
    assert rig.commit_count(mid) == 1 and rig.local_mission_branches() == [f"pmc-ai/{mid}"]
    assert rig.remote_branches() == {"integration/test"}                    # nothing published
    assert done["attempts"] == 1 and done["lease_owner"] is None


def test_kill9_of_the_mcp_supervisor_process_mid_run_resumes_after_restart(rig_factory):
    """real_process: SIGKILL of the MCP server that hosts the embedded worker. The state survives, the same token works on the
    restarted server, and the restarted embedded worker resumes the mission (clock jump instead of sleeping the backoff)."""
    rig = rig_factory(lease_s=15)
    token = create_token(rig.data, "proof", ALL_SCOPES)
    srv, port = rig.serve()
    mid = mcp_call(port, token, "submit_mission", {"title": "t", "goal": "make add() return a + b", "repo": "proj", "qa_profile": "slow",
                                                   "edits": FIX_EDITS})["mission_id"]
    wait_for(lambda: (rig.marks / "run-0").exists(), 60, what="QA to start under the embedded worker")
    recorded = (rig.marks / "run-0").read_text().strip()
    if _win:
        assert recorded.isdigit() and int(recorded) > 0
    else:
        assert recorded == str(srv.pid)
    srv.kill9()
    if _win and recorded.isdigit():
        import subprocess as _sp
        _sp.run(["taskkill", "/T", "/F", "/PID", recorded], capture_output=True, timeout=15)
    assert not rig._port_open(port)

    srv2, port2 = rig.serve()                                               # supervisor restarted over the same data dir
    st = mcp_call(port2, token, "mission_status", {"mission_id": mid})      # persisted state is visible immediately
    assert st["status"] == state.RUNNING and st["stage"] == "qa"
    rig.wait_lease_expired(mid, margin=0.5)
    wait_for(lambda: rig.status(mid) == state.RETRY_WAIT, 30, what="restarted worker to recover the expired lease")
    assert rig.mission(mid)["attempts"] == 1
    rig.fast_forward_backoff(mid)
    wait_for(lambda: rig.status(mid) == state.READY_FOR_REVIEW, 120, what="resumed mission to finish")
    assert rig.commit_count(mid) == 1 and len(rig.events(mid, "edits_applied")) == 1
    run1 = (rig.marks / "run-1").read_text().strip()
    if _win:
        assert run1.isdigit() and int(run1) > 0 and run1 != recorded        # resumed under a new worker
    else:
        assert run1 == str(srv2.pid)                                        # the resume ran in the NEW process


def test_kill9_during_publication_never_duplicates_branch_or_pull_request(rig_factory, git_origin):
    """real_process + simulated GitHub (FakeGitHub on a real socket; the bare remote is real git). The MCP server is killed while
    the pull request is being created. Case A: GitHub processed the request. Case B: GitHub never saw it. Both must end with
    exactly one branch and one PR."""
    for processed in (True, False):
        gh_result = _publication_crash_case(rig_factory, git_origin, processed)
        assert gh_result["prs"] == 1 and gh_result["post_requests"] == (1 if processed else 2)


class DelayedGitHub(FakeGitHub):
    """FakeGitHub whose first `POST /pulls` stalls (so the caller can be killed mid-request); optionally processes it anyway."""

    def __init__(self, *a, processed: bool, **kw):
        self.stall_s, self.processed, self.stalled = 0.0, processed, False
        self.in_post = False
        super().__init__(*a, **kw)

    def _route(self, method, path, query, body):
        if method == "POST" and path.endswith("/pulls") and self.stall_s and not self.stalled:
            self.stalled, self.in_post = True, True
            time.sleep(self.stall_s)
            if not self.processed:
                return 500, {"message": "connection dropped before the PR was recorded"}
        return super()._route(method, path, query, body)


def _publication_crash_case(rig_factory, git_origin, processed: bool) -> dict:
    import shutil
    gh = DelayedGitHub(git_origin["bare"], processed=processed)
    # fresh sandbox per case
    tmp_case = git_origin["bare"].parent / f"case-{int(processed)}"
    tmp_case.mkdir()
    bare2, seed2 = tmp_case / "remote.git", tmp_case / "seed"
    shutil.copytree(git_origin["bare"], bare2)
    gh.close()
    gh = DelayedGitHub(bare2, processed=processed)
    run_git(tmp_case, "clone", "-q", str(bare2), str(seed2))
    run_git(seed2, "checkout", "-q", "integration/test")
    rig = Rig(tmp_case, {"bare": bare2, "seed": seed2}, lease_s=15, github_url=gh.url)
    rig.env_extra["PMC_GITHUB_TOKEN"] = "fake-" + secrets.token_hex(12)
    try:
        token = create_token(rig.data, "proof", ALL_SCOPES)
        from pmc_ai.owner_pin import OwnerPin
        pin = "pin-" + secrets.token_hex(6)
        OwnerPin(rig.data / "owner_pin.json").set(pin)
        srv, port = rig.serve()
        mid = mcp_call(port, token, "submit_mission", {"title": "pub", "goal": "g", "repo": "proj", "qa_profile": "unit", "edits": FIX_EDITS})["mission_id"]
        wait_for(lambda: rig.status(mid) == state.READY_FOR_REVIEW, 120, what="READY_FOR_REVIEW")
        pv = mcp_call(port, token, "publication_preview", {"mission_id": mid})
        gh.stall_s = 12
        mcp_call(port, token, "authorize_publish", {"mission_id": mid, "head_sha": pv["head_sha"], "challenge": pv["publish_challenge"], "owner_pin": pin})
        wait_for(lambda: gh.in_post, 60, what="PR creation request to be in flight")
        assert run_git(bare2, "rev-parse", pv["branch"]).strip() == pv["head_sha"]     # branch already pushed, PR not recorded
        assert rig.status(mid) == state.RUNNING
        srv.kill9()
        assert rig.status(mid) == state.RUNNING and not rig.mission(mid)["checkpoint"].get("pull_request")

        srv2, port2 = rig.serve()
        rig.wait_lease_expired(mid, margin=0.5)
        wait_for(lambda: rig.status(mid) == state.RETRY_WAIT, 30, what="lease recovery")
        rig.fast_forward_backoff(mid)
        wait_for(lambda: rig.status(mid) == state.PUBLISHED, 120, what="publication to resume and finish")
        m = rig.mission(mid)
        assert m["checkpoint"]["pull_request"]["number"] == 1 and m["checkpoint"]["published_sha"] == pv["head_sha"]
        assert rig.remote_branches() == {"integration/test", pv["branch"]}
        assert len(rig.events(mid, "published")) == 1 and rig.commit_count(mid) == 1
        assert run_git(bare2, "rev-parse", pv["branch"]).strip() == pv["head_sha"]
        return {"prs": len(gh.prs), "post_requests": len([r for r in gh.requests if r["method"] == "POST"])}
    finally:
        rig.cleanup()
        gh.close()


@pytest.mark.skipif(_win, reason="SIGSTOP/SIGCONT are Unix-only; Windows has no equivalent freeze signal")
def test_stalled_worker_waking_after_takeover_cannot_fail_the_new_owners_run(rig_factory):
    """real_process: SIGSTOP freezes a worker mid-QA (what a PC suspend / VM pause does: process alive, lease not renewed). Another
    worker takes the mission over after the lease expired. When the frozen worker wakes up with a failing QA it must NOT fail,
    retry or otherwise touch the run that now belongs to someone else."""
    rig = rig_factory(lease_s=15)
    mid = rig.submit(payload=edits_payload("gated"))
    a = rig.spawn("tick")
    wait_for(lambda: (rig.marks / "run-0").exists(), 60, what="QA of the first worker to start")
    os.kill(a.pid, signal.SIGSTOP)
    rig.wait_lease_expired(mid, margin=0.5)
    assert rig.tick() == {"started": False, "reason": "no runnable mission"} and rig.status(mid) == state.RETRY_WAIT
    rig.fast_forward_backoff(mid)
    b = rig.spawn("tick")
    wait_for(lambda: (rig.marks / "run-1").exists(), 60, what="QA of the second (new owner) worker to start")
    assert rig.status(mid) == state.RUNNING and rig.mission(mid)["attempts"] == 1
    (rig.marks / "gate-0").write_text("3")                              # the stale QA run will report a failure...
    os.kill(a.pid, signal.SIGCONT)                                      # ...and the frozen worker wakes up
    assert a.wait(60) == 0, a.output()
    m = rig.mission(mid)
    assert m["status"] == state.RUNNING and m["attempts"] == 1, (m["status"], m["attempts"], m["last_error"])   # B's run is untouched
    (rig.marks / "gate-1").write_text("0")
    assert b.wait(120) == 0, b.output()
    done = rig.mission(mid)
    assert done["status"] == state.READY_FOR_REVIEW and done["attempts"] == 1, (done["status"], done["last_error"])
    assert rig.commit_count(mid) == 1 and len(rig.events(mid, "edits_applied")) == 1


# ---- (2b) poison missions end in a clear terminal state -------------------------------------------------------------------
@pytest.mark.skipif(_win, reason="Poison QA uses Unix SIGKILL-of-parent semantics; Windows venv launcher re-exec makes stale RUNNING leases non-reproducible. Crash/resume covered by kill9_worker_mid_qa.")
def test_poison_mission_that_kills_its_worker_every_time_ends_failed_not_in_a_loop(rig_factory):
    """real_process: the QA step SIGKILLs the worker on every run. Each restart recovers the expired lease (+1 attempt) and,
    once max_attempts is reached, the mission is terminal FAILED with a clear reason. Clock jumps replace the 30 s/60 s backoffs
    (their values are asserted)."""
    rig = rig_factory(lease_s=15, max_attempts=3)
    mid = rig.submit(payload=edits_payload("poison"))
    runs = []
    backoffs = []
    for crash in range(1, 4):
        w = rig.spawn("tick")
        assert w.wait(60) == -9, w.output()                                  # the worker died by SIGKILL (from its own QA step)
        runs.append(len(list(rig.marks.glob("run-*"))))
        assert rig.status(mid) == state.RUNNING                              # stale lease, nobody finished it
        rig.wait_lease_expired(mid, margin=0.5)
        res = rig.tick()                                                     # recovery happens on the next claim
        m = rig.mission(mid)
        assert m["attempts"] == crash
        if crash < 3:
            assert res == {"started": False, "reason": "no runnable mission"} and m["status"] == state.RETRY_WAIT
            backoffs.append(round(m["next_run_at"] - time.time()))
            rig.fast_forward_backoff(mid)
    assert runs == [1, 2, 3]
    assert 25 <= backoffs[0] <= 30 and 55 <= backoffs[1] <= 60, backoffs        # 30 s, then 60 s: exponential
    m = rig.mission(mid)
    assert m["status"] == state.FAILED and m["attempts"] == 3 and "worker crashed" in m["last_error"]
    assert m["lease_owner"] is None and m["lease_expires"] is None
    # terminal: more workers do nothing, no further run is made
    for _ in range(2):
        assert rig.tick() == {"started": False, "reason": "no runnable mission"}
    assert len(list(rig.marks.glob("run-*"))) == 3 and rig.commit_count(mid) == 1
    assert rig.event_kinds(mid).count("edits_applied") == 1


def test_mission_failing_with_a_retryable_error_stops_after_max_attempts_with_exponential_backoff(rig_factory):
    """real_process: no Ollama is reachable, the model path keeps failing with a retryable error. Attempt limit and exponential
    backoff are respected and the mission ends FAILED (it does not retry forever, and does not fail on the first error)."""
    rig = rig_factory(max_attempts=3)
    mid = rig.submit(payload={"qa_profile": "unit", "files_hint": ["app/calc.py"], "size": "M"})
    seen = []
    for n in range(1, 4):
        res = rig.tick(timeout=120)
        assert res["started"] and res["mission_id"] == mid
        m = rig.mission(mid)
        seen.append((m["status"], m["attempts"]))
        if m["status"] == state.RETRY_WAIT:
            seen[-1] = (m["status"], m["attempts"], round(m["next_run_at"] - time.time()))
            assert rig.tick() == {"started": False, "reason": "no runnable mission"}   # respects next_run_at
            rig.fast_forward_backoff(mid)
    assert seen[0][0] == state.RETRY_WAIT and 25 <= seen[0][2] <= 30
    assert seen[1][0] == state.RETRY_WAIT and 55 <= seen[1][2] <= 60
    assert seen[2] == (state.FAILED, 3)
    m = rig.mission(mid)
    assert "no model produced an answer" in m["last_error"] or "ProviderUnavailable" in m["last_error"]
    assert rig.tick() == {"started": False, "reason": "no runnable mission"}


# ---- (6) QA failure and git conflict: recoverable terminal states with a report -------------------------------------------
def test_qa_failure_ends_failed_with_report_and_is_recoverable_by_retry(rig_factory):
    """real_process: QA really fails (non-zero exit). The mission stops before review/publish with a readable report; after the
    operator fixes the cause, `retry` resumes from the checkpoint (no second commit)."""
    rig = rig_factory()
    token = create_token(rig.data, "proof", ALL_SCOPES)
    mid = rig.submit(payload=edits_payload("flag"))
    assert rig.run("drain")[0] == 0
    m = rig.mission(mid)
    assert m["status"] == state.FAILED and m["last_error"].startswith("QA failed: needs-flag") and m["lease_owner"] is None
    assert rig.commit_count(mid) == 1 and rig.remote_branches() == {"integration/test"}
    srv, port = rig.serve(embedded_worker=False)
    rep = mcp_call(port, token, "mission_report", {"mission_id": mid})
    assert rep["mission"]["status"] == "FAILED" and rep["qa"]["passed"] is False and "retry" in rep["next_step"]
    assert [s["name"] for s in rep["qa"]["steps"]] == ["needs-flag"] and "QA failed" in rep["last_error"]
    errs = mcp_call(port, token, "mission_errors", {"mission_id": mid})
    assert errs["status"] == "FAILED"

    rig.flag.write_text("fixed")                                             # the operator fixes the cause
    assert mcp_call(port, token, "retry", {"mission_id": mid})["status"] == "QUEUED"
    assert rig.run("drain")[0] == 0
    m = rig.mission(mid)
    assert m["status"] == state.READY_FOR_REVIEW, m["last_error"]
    assert rig.commit_count(mid) == 1 and len(rig.events(mid, "edits_applied")) == 1


def test_git_conflict_on_publication_is_never_forced_and_is_recoverable(rig_factory, git_origin):
    """real_process + real git: somebody already pushed a diverging commit to the mission branch name. The non-fast-forward push is
    rejected by git, the worker NEVER force-pushes, the mission goes RETRY_WAIT then FAILED (attempt limit) with a clear error.
    After the owner removes the foreign branch, `retry` publishes the approved commit."""
    gh = FakeGitHub(git_origin["bare"])
    rig = rig_factory(github_url=gh.url, max_attempts=2)
    rig.env_extra["PMC_GITHUB_TOKEN"] = "fake-" + secrets.token_hex(12)
    token = create_token(rig.data, "proof", ALL_SCOPES)
    try:
        from pmc_ai.owner_pin import OwnerPin
        pin = "pin-" + secrets.token_hex(6)
        OwnerPin(rig.data / "owner_pin.json").set(pin)
        mid = rig.submit(payload=edits_payload())
        assert rig.run("drain")[0] == 0 and rig.status(mid) == state.READY_FOR_REVIEW
        branch = f"pmc-ai/{mid}"
        other = rig.tmp / "other"
        run_git(rig.tmp, "clone", "-q", str(rig.bare), str(other))
        run_git(other, "checkout", "-q", "-b", branch, "origin/integration/test")
        (other / "app" / "calc.py").write_text("def add(a, b):\n    return 42  # someone else\n")
        run_git(other, "commit", "-qam", "foreign work on the mission branch")
        run_git(other, "push", "-q", "origin", branch)
        foreign_tip = run_git(rig.bare, "rev-parse", branch).strip()

        srv, port = rig.serve(embedded_worker=False)
        pv = mcp_call(port, token, "publication_preview", {"mission_id": mid})
        mcp_call(port, token, "authorize_publish", {"mission_id": mid, "head_sha": pv["head_sha"], "challenge": pv["publish_challenge"], "owner_pin": pin})
        assert rig.run("tick")[0] == 0
        m = rig.mission(mid)
        assert m["status"] == state.RETRY_WAIT and m["attempts"] == 1 and "git push" in m["last_error"] and "failed" in m["last_error"]
        rig.fast_forward_backoff(mid)
        assert rig.run("tick")[0] == 0
        m = rig.mission(mid)
        assert m["status"] == state.FAILED and m["attempts"] == 2
        assert run_git(rig.bare, "rev-parse", branch).strip() == foreign_tip       # never forced, foreign work untouched
        assert gh.prs == {}
        rep = mcp_call(port, token, "mission_report", {"mission_id": mid})
        assert rep["mission"]["status"] == "FAILED" and "git push" in rep["last_error"] and rep["publication"]["publish_approved"]

        run_git(rig.bare, "update-ref", "-d", f"refs/heads/{branch}")         # the owner resolves the conflict by removing the foreign branch
        assert mcp_call(port, token, "retry", {"mission_id": mid})["status"] == "QUEUED"
        assert rig.run("tick")[0] == 0
        m = rig.mission(mid)
        assert m["status"] == state.PUBLISHED, m["last_error"]
        assert run_git(rig.bare, "rev-parse", branch).strip() == pv["head_sha"] and len(gh.prs) == 1
        assert rig.commit_count(mid) == 1
    finally:
        gh.close()
