import pytest

from pmc_ai import state
from pmc_ai.util import backoff_seconds


def test_submit_claim_priority_and_complete(store):
    low = store.submit(title="low", goal="g", repo="r", priority=9)
    hi = store.submit(title="hi", goal="g", repo="r", priority=1)
    m = store.claim("w1")
    assert m["id"] == hi and m["status"] == state.RUNNING
    store.finish(hi, state.DONE)
    assert store.claim("w1")["id"] == low


def test_only_one_worker_can_claim_a_mission(store):
    store.submit(title="a", goal="g", repo="r")
    assert store.claim("w1") is not None
    assert store.claim("w2") is None


def test_invalid_transition_rejected(store):
    mid = store.submit(title="a", goal="g", repo="r")
    with pytest.raises(state.InvalidTransition):
        store.transition(mid, state.PUBLISHED)
    store.cancel(mid)
    with pytest.raises(state.InvalidTransition):
        store.transition(mid, state.QUEUED)


def test_retry_with_exponential_backoff_then_fail(store, clock):
    mid = store.submit(title="a", goal="g", repo="r")
    delays = []
    for attempt in range(1, 3):
        assert store.claim("w") is not None
        assert store.fail_attempt(mid, "boom") == state.RETRY_WAIT
        delays.append(store.get(mid)["next_run_at"] - clock())
        assert store.claim("w") is None  # still backing off
        clock.advance(delays[-1] + 1)
    assert delays == [backoff_seconds(1), backoff_seconds(2)] and delays[1] == 2 * delays[0]
    assert store.claim("w") is not None
    assert store.fail_attempt(mid, "boom") == state.FAILED  # max_attempts=3 reached
    assert store.get(mid)["attempts"] == 3


def test_non_retryable_failure_is_final(store):
    mid = store.submit(title="a", goal="g", repo="r")
    store.claim("w")
    assert store.fail_attempt(mid, "bad input", retryable=False) == state.FAILED
    store.retry(mid)
    assert store.get(mid)["status"] == state.QUEUED and store.get(mid)["attempts"] == 0


def test_crash_recovery_expired_lease_resumes_with_checkpoint(store, clock):
    mid = store.submit(title="a", goal="g", repo="r")
    store.claim("w1", lease_seconds=60)
    store.set_stage(mid, "edit", {"base": "abc123"})
    clock.advance(61)  # worker died, no heartbeat
    assert store.recover_expired() == [mid]
    m = store.get(mid)
    assert m["status"] == state.RETRY_WAIT and m["attempts"] == 1
    clock.advance(backoff_seconds(1) + 1)
    again = store.claim("w2")
    assert again["id"] == mid and again["checkpoint"]["base"] == "abc123"


def test_recovery_releases_locks_held_by_the_dead_mission_only(store, clock):
    dead = store.submit(title="a", goal="g", repo="r")
    other = store.submit(title="b", goal="g", repo="r", priority=9)
    store.claim("w1", lease_seconds=60)                       # claims `dead` (lower priority number first)
    assert store.acquire_lock("heavy-model", dead, 1800) and store.acquire_lock("someone-else", other, 1800)
    clock.advance(61)
    assert store.recover_expired() == [dead]
    assert store.lock_holder("heavy-model") is None           # not kept for the 30 minute TTL
    assert store.lock_holder("someone-else") == other         # unrelated owners keep their locks
    assert store.acquire_lock("heavy-model", other, 1800)


def test_last_crash_that_ends_in_failed_also_releases_locks(store, clock):
    mid = store.submit(title="a", goal="g", repo="r", max_attempts=1)
    store.claim("w1", lease_seconds=10)
    assert store.acquire_lock("heavy-model", mid, 1800)
    clock.advance(11)
    store.recover_expired()
    assert store.get(mid)["status"] == state.FAILED and store.lock_holder("heavy-model") is None


def test_holds_lease_is_true_only_for_the_current_owner_of_a_running_mission(store, clock):
    mid = store.submit(title="a", goal="g", repo="r")
    assert not store.holds_lease(mid, "w1")
    store.claim("w1", lease_seconds=60)
    assert store.holds_lease(mid, "w1") and not store.holds_lease(mid, "w2")
    clock.advance(61)
    store.recover_expired()                                   # taken away from the (frozen) worker
    assert not store.holds_lease(mid, "w1")
    clock.advance(backoff_seconds(1) + 1)
    store.claim("w2", lease_seconds=60)
    assert store.holds_lease(mid, "w2") and not store.holds_lease(mid, "w1")


def test_repeated_crashes_end_in_failed(store, clock):
    mid = store.submit(title="a", goal="g", repo="r")
    for _ in range(3):
        clock.advance(4000)
        store.claim("w", lease_seconds=10)
        clock.advance(11)
        store.recover_expired()
    assert store.get(mid)["status"] == state.FAILED


def test_heartbeat_extends_lease(store, clock):
    mid = store.submit(title="a", goal="g", repo="r")
    store.claim("w1", lease_seconds=60)
    clock.advance(50)
    assert store.heartbeat(mid, "w1", 60)
    clock.advance(50)
    assert store.recover_expired() == []
    assert not store.heartbeat(mid, "intruder", 60)


def test_suspend_resume_cancel_and_interrupt_flag(store):
    mid = store.submit(title="a", goal="g", repo="r")
    store.claim("w")
    store.suspend(mid)
    assert store.is_interrupted(mid)
    assert store.claim("w") is None
    store.resume(mid)
    assert store.claim("w")["id"] == mid
    store.cancel(mid)
    assert store.is_interrupted(mid)


def test_defer_does_not_consume_attempt(store, clock):
    mid = store.submit(title="a", goal="g", repo="r")
    store.claim("w")
    store.defer(mid, 60, "heavy model busy")
    m = store.get(mid)
    assert m["attempts"] == 0 and m["status"] == state.QUEUED and m["next_run_at"] == clock() + 60
    assert store.claim("w") is None
    clock.advance(61)
    assert store.claim("w") is not None


def test_persistence_across_reopen(tmp_path, clock):
    p = tmp_path / "x.sqlite3"
    s1 = state.Store(p, clock)
    mid = s1.submit(title="persist", goal="g", repo="r")
    s2 = state.Store(p, clock)
    assert s2.get(mid)["title"] == "persist" and s2.events(mid)[0]["kind"] == "submitted"


def test_locks_ttl_and_ownership(store, clock):
    assert store.acquire_lock("heavy", "a", 100)
    assert not store.acquire_lock("heavy", "b", 100)
    assert store.acquire_lock("heavy", "a", 100)  # re-entrant for owner
    assert not store.release_lock("heavy", "b")
    clock.advance(101)
    assert store.acquire_lock("heavy", "b", 100)
    assert store.lock_holder("heavy") == "b"


def test_quota_expiry(store, clock):
    store.mark_quota_exhausted("codex", clock() + 100, "usage limit")
    assert store.quota_exhausted("codex")
    clock.advance(101)
    assert not store.quota_exhausted("codex")


def test_events_are_scrubbed(store):
    mid = store.submit(title="a", goal="g", repo="r")
    store.add_event(mid, "note", {"msg": "key sk-" + "z" * 40})
    assert "zzzz" not in str(store.events(mid))


def test_backoff_cap():
    assert backoff_seconds(1) == 30 and backoff_seconds(30) == 1800
