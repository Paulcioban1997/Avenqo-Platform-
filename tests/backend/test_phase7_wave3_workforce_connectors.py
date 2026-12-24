"""Phase 7 Wave 3 unit tests: leave-day calculation, My Day tasks, HR skill pills & guided webhook meta."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.models.base import Base, UserRole
from backend.app.models.company import Company
from backend.app.models.user import User
from backend.app.models.workforce_v2 import HrSkillAssessment, WorkforceTask
from backend.app.routers.live_intelligence import _guided_meta
from backend.app.services.hr_service import SKILL_ASSESSMENT_LEVELS, compute_leave_days
from backend.app.services.my_day_service import MyDayService


def _make_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_compute_leave_days_dec24_to_jan7_never_half_day() -> None:
    s = datetime(2026, 12, 24, tzinfo=timezone.utc)
    e = datetime(2027, 1, 7, tzinfo=timezone.utc)
    assert compute_leave_days(s, e, requested_days=0.5) == 15.0
    assert compute_leave_days(s, s, requested_days=0.5) == 0.5
    with pytest.raises(ValueError):
        compute_leave_days(e, s, requested_days=1.0)


def test_my_day_task_crud_and_zero_credit_brief() -> None:
    db = _make_session()
    co = Company(
        id=uuid4(),
        name="Transport QA",
        slug=f"tr-{uuid4().hex[:6]}",
        email=f"tr-{uuid4().hex[:6]}@example.test",
        country="CA",
        city="Montreal",
        timezone="America/Toronto",
        currency_code="CAD",
        industry="transport",
        sector_code="transport",
        subscription_plan="professional",
    )
    owner = User(
        id=uuid4(),
        company_id=co.id,
        email=f"owner-{uuid4().hex[:6]}@example.test",
        first_name="Paul",
        last_name="QA",
        role=UserRole.OWNER,
        password_hash="x",
    )
    db.add_all([co, owner])
    db.commit()

    svc = MyDayService(db)
    t = svc.create_task(actor=owner, title="Vérifier manifestes", start_time="08:00", priority="high")
    assert t["status"] == "todo"
    updated = svc.update_task(actor=owner, task_id=uuid4() if False else __import__("uuid").UUID(t["id"]), status="blocked", blocker_reason="Attente BOL")
    assert updated["status"] == "blocked"
    assert updated["blocker_reason"] == "Attente BOL"

    brief = svc.build_deterministic_brief(owner)
    assert brief["ai_credits_consumed"] == 0
    assert brief["blocked_count"] == 1
    assert db.query(WorkforceTask).count() == 1


def test_guided_connector_metadata_modes() -> None:
    oauth = _guided_meta({"name": "Shopify", "auth_method": "OAuth 2.0", "status": "operational"})
    api = _guided_meta({"name": "Samsara", "auth_method": "Bearer API Token", "status": "configurable"})
    blocked = _guided_meta({"name": "ISAAC", "auth_method": "Partner API", "status": "partner_blocked"})
    assert oauth["setup_mode"] == "oauth_1click"
    assert api["setup_mode"] == "api_key_guided"
    assert blocked["setup_mode"] == "universal_webhook"
    assert "not_evaluated" in SKILL_ASSESSMENT_LEVELS
    assert HrSkillAssessment.__tablename__ == "hr_skill_assessments"
