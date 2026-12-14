"""PROCESS-LEVEL proof of Ollama-first routing and of the one-heavy-model rule, against a SIMULATED Ollama HTTP API.

Label: real_process (real `python -m pmc_ai` worker processes, real SQLite, real git) + simulated (FakeOllama: a local HTTP double
of /api/tags and /api/chat; it is NOT Ollama and no model runs). Paul's real Ollama is covered by windows/Run-Validation.ps1 (V13).
"""
import time

import pytest

from pmc_ai import state
from proc_harness import FakeOllama, Rig, wait_for

pytestmark = [pytest.mark.real_process, pytest.mark.simulated, pytest.mark.real_git]

TWO_HEAVY = [{"name": "big-local", "provider": "ollama", "tier": "L", "heavy": True},
             {"name": "big2-local", "provider": "ollama", "tier": "L", "heavy": True}]


@pytest.fixture
def make_rig(tmp_path, git_origin):
    made = []

    def make(**kw):
        r = Rig(tmp_path, git_origin, **kw)
        made.append(r)
        return r

    yield make
    for r in made:
        r.cleanup()


@pytest.fixture
def ollamas():
    made = []

    def make(*a, **kw):
        o = FakeOllama(*a, **kw)
        made.append(o)
        return o

    yield make
    for o in made:
        o.close()


def model_payload(size="M"):
    return {"qa_profile": "unit", "files_hint": ["app/calc.py"], "size": size}


def answered(rig, mid):
    return rig.events(mid, "model_answer")[0]["data"]


def test_model_reported_by_api_tags_is_the_first_one_called(make_rig, ollamas):
    ol = ollamas(["small-local", "mid-local", "big-local"], heavy=("big-local",))
    rig = make_rig(ollama=ol)
    mid = rig.submit(payload=model_payload("M"))
    assert rig.run("drain")[0] == 0
    assert rig.status(mid) == state.READY_FOR_REVIEW
    assert ol.chat_models() == ["mid-local"]                     # smallest sufficient installed model first, never the heavy one
    assert answered(rig, mid)["model"] == "mid-local" and answered(rig, mid)["degraded"] is False
    assert ol.tag_requests >= 1 and rig.commit_count(mid) == 1


def test_missing_model_is_skipped_without_calling_it_and_the_next_installed_one_is_used(make_rig, ollamas):
    ol = ollamas(["small-local", "big-local"], heavy=("big-local",))       # mid-local is not pulled on this machine
    rig = make_rig(ollama=ol)
    mid = rig.submit(payload=model_payload("M"))
    assert rig.run("drain")[0] == 0
    assert rig.status(mid) == state.READY_FOR_REVIEW
    assert ol.chat_models() == ["big-local"] and "mid-local" not in ol.chat_models()
    assert answered(rig, mid)["model"] == "big-local" and answered(rig, mid)["degraded"] is False
    assert rig.store.lock_holder("heavy-model") is None


def test_only_a_weaker_model_installed_is_used_but_flagged_degraded(make_rig, ollamas):
    ol = ollamas(["small-local"])
    rig = make_rig(ollama=ol)
    mid = rig.submit(payload=model_payload("M"))
    assert rig.run("drain")[0] == 0
    assert rig.status(mid) == state.READY_FOR_REVIEW
    assert ol.chat_models() == ["small-local"] and answered(rig, mid)["degraded"] is True


def test_model_listed_by_tags_but_gone_at_chat_time_triggers_fallback_inside_the_same_mission(make_rig, ollamas):
    ol = ollamas(["small-local", "mid-local", "big-local"], heavy=("big-local",), gone_at_chat=("mid-local",))
    rig = make_rig(ollama=ol)
    mid = rig.submit(payload=model_payload("M"))
    assert rig.run("drain")[0] == 0
    m = rig.mission(mid)
    assert m["status"] == state.READY_FOR_REVIEW and m["attempts"] == 0
    assert ol.chat_models() == ["mid-local", "big-local"]
    ans = answered(rig, mid)
    assert ans["model"] == "big-local" and ans["fallbacks"][0]["model"] == "mid-local"
    assert rig.store.lock_holder("heavy-model") is None


def test_ollama_down_keeps_the_mission_recoverable_instead_of_failing_it(make_rig):
    rig = make_rig()                                             # nothing listens on the Ollama port
    mid = rig.submit(payload=model_payload("M"))
    assert rig.run("drain")[0] == 0
    m = rig.mission(mid)
    assert m["status"] == state.RETRY_WAIT and m["attempts"] == 1 and "no model produced an answer" in m["last_error"]
    assert rig.remote_branches() == {"integration/test"}


def test_two_missions_in_two_worker_processes_never_load_two_heavy_models_at_once(make_rig, ollamas):
    """Both missions need a heavy model. The second worker process must be told 'heavy model busy' and defer, never calling
    Ollama while the first heavy generation is in flight; it finishes after the first one released the lock."""
    ol = ollamas(["big-local", "big2-local"], heavy=("big-local", "big2-local"), delays=[6.0])
    rig = make_rig(ollama=ol, lease_s=30, extra={"models": TWO_HEAVY})
    a = rig.submit(payload=model_payload("L"), title="A")
    wa = rig.spawn("tick")
    wait_for(lambda: len(ol._inflight) == 1, 60, what="first heavy generation to be in flight")
    assert rig.store.lock_holder("heavy-model") == a
    b = rig.submit(payload=model_payload("L"), title="B")
    res = rig.tick()
    assert res["started"] and res["mission_id"] == b
    mb = rig.mission(b)
    assert mb["status"] == state.QUEUED and mb["attempts"] == 0 and mb["next_run_at"] - time.time() > 30
    assert len(ol.chats) == 1 and ol.max_heavy_inflight == 1       # B never reached Ollama
    assert any("heavy model busy" in str(e["data"]) for e in rig.store.events(b))
    assert wa.wait(120) == 0
    assert rig.status(a) == state.READY_FOR_REVIEW and rig.store.lock_holder("heavy-model") is None
    rig.fast_forward_backoff(b)
    assert rig.run("drain")[0] == 0
    assert rig.status(b) == state.READY_FOR_REVIEW
    assert len(ol.chats) == 2 and ol.max_heavy_inflight == 1 and ol.max_distinct_heavy_inflight == 1
    assert ol.chats[1]["t0"] >= ol.chats[0]["t1"]


def test_heavy_model_lock_of_a_killed_worker_is_released_on_recovery(make_rig, ollamas):
    """REGRESSION (bug found by this proof): `kill -9` of a worker that was running a heavy model left the 30-minute
    `heavy-model` lock behind, so every other heavy mission was told 'busy' until the TTL expired although nothing ran any more.
    Recovering the expired lease now releases the locks owned by the dead mission."""
    ol = ollamas(["big-local", "big2-local"], heavy=("big-local", "big2-local"), delays=[300.0, 0.0])
    rig = make_rig(ollama=ol, lease_s=15, extra={"models": TWO_HEAVY})
    a = rig.submit(payload=model_payload("L"), title="A")
    wa = rig.spawn("tick")
    wait_for(lambda: len(ol._inflight) == 1, 60, what="heavy generation in flight")
    assert rig.store.lock_holder("heavy-model") == a
    wa.kill9()
    wait_for(lambda: len(ol._inflight) == 0, 10, what="Ollama to notice the dead client")
    assert rig.store.lock_holder("heavy-model") == a              # stale 30-minute lock left by the dead worker
    b = rig.submit(payload=model_payload("L"), title="B")
    rig.wait_lease_expired(a, margin=0.5)
    assert rig.run("drain")[0] == 0
    assert rig.status(a) == state.RETRY_WAIT and rig.mission(a)["attempts"] == 1
    assert rig.status(b) == state.READY_FOR_REVIEW, rig.mission(b)["last_error"]
    assert rig.store.lock_holder("heavy-model") is None
    rig.fast_forward_backoff(a)                                   # the dead mission itself resumes too
    assert rig.run("drain")[0] == 0
    assert rig.status(a) == state.READY_FOR_REVIEW and ol.max_heavy_inflight == 1
    assert rig.commit_count(a) == 1 and rig.commit_count(b) == 1
