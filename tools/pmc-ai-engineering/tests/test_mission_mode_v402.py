"""V4.0.2 intelligent mission router — deterministic modes & deny-by-default caps."""
import pytest

from pmc_ai.mission_mode import (
    AUDIT_READ_ONLY,
    DEVELOP,
    MONITOR,
    classify_mission,
    enforce_capability,
    CAP_EDIT,
    CAP_PUBLISH,
)


def test_explicit_payload_mode_wins():
    plan = classify_mission(title="fix bug", goal="implement patch", payload={"mode": "AUDIT_READ_ONLY"})
    assert plan.mode == AUDIT_READ_ONLY
    assert plan.source == "explicit_payload"
    assert not plan.allow_edit and plan.no_modify


def test_audit_language_does_not_route_through_develop():
    plan = classify_mission(title="Security audit", goal="Read-only audit of auth; findings only, no modify")
    assert plan.mode == AUDIT_READ_ONLY
    assert CAP_EDIT not in plan.capabilities


def test_monitor_language():
    plan = classify_mission(title="Health", goal="Monitor uptime and probe services")
    assert plan.mode == MONITOR
    assert plan.allows("monitor")
    assert not plan.allow_edit


def test_develop_with_edits():
    plan = classify_mission(title="x", goal="y", payload={"edits": [{"op": "create", "path": "a", "content": "b"}]})
    assert plan.mode == DEVELOP


def test_deny_by_default_edit_on_audit():
    plan = classify_mission(goal="audit RLS", payload={"mode": "AUDIT_READ_ONLY"})
    with pytest.raises(PermissionError):
        enforce_capability(plan, CAP_EDIT)
    with pytest.raises(PermissionError):
        enforce_capability(plan, CAP_PUBLISH)


def test_unknown_mode_raises():
    with pytest.raises(ValueError):
        classify_mission(payload={"mode": "HACK"})


def test_no_modify_flag():
    plan = classify_mission(title="look around", goal="inspect files", payload={"no_modify": True})
    assert plan.mode == AUDIT_READ_ONLY


def test_ambiguous_audit_and_develop_rejected():
    from pmc_ai.mission_mode import AmbiguousMission
    with pytest.raises(AmbiguousMission):
        classify_mission(title="Do both", goal="Audit the auth module then implement a patch")


def test_explicit_mode_clears_ambiguity():
    plan = classify_mission(
        title="Do both",
        goal="Audit the auth module then implement a patch",
        payload={"mode": "DEVELOP"},
    )
    assert plan.mode == DEVELOP
