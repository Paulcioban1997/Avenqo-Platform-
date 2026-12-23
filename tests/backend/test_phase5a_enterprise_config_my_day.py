"""Phase 5A tests: Sector Template Engine, Enterprise Configuration Engine, Versioning/Audit & My Day."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.models import (
    Base,
    Company,
    CompanyEnterpriseConfigAudit,
    CompanyEnterpriseConfiguration,
    CompanyOrgPosition,
    PharmacyPrepTask,
    TransportDispatch,
    TransportEldSnapshot,
    User,
)
from backend.app.models.base import CompanyStatus, UserRole
from backend.app.schemas.auth import EnterpriseConfigDraft, RegisterRequest
from backend.app.services.adaptive_business_engine_service import AdaptiveBusinessEngineService
from backend.app.services.my_day_service import MyDayService
from shared.sector_profiles import get_sector_template, list_sector_templates


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _make_company(db, sector_code: str, name: str):
    c = Company(
        name=name,
        slug=f"test-{uuid4().hex[:8]}",
        email=f"{uuid4().hex[:6]}@example.com",
        country="Canada",
        city="Montréal",
        timezone="America/Toronto",
        industry=sector_code,
        sector_code=sector_code,
        subscription_plan="professional",
        status=CompanyStatus.ACTIVE,
    )
    db.add(c)
    db.flush()
    owner = User(
        company_id=c.id,
        email=f"owner-{uuid4().hex[:6]}@example.com",
        password_hash="hashed",
        first_name="Alice",
        last_name="Owner",
        role=UserRole.OWNER,
        is_active=True,
    )
    member = User(
        company_id=c.id,
        email=f"driver-{uuid4().hex[:6]}@example.com",
        password_hash="hashed",
        first_name="Bob",
        last_name="Driver",
        role=UserRole.USER,
        job_title="Chauffeur",
        is_active=True,
    )
    db.add_all([owner, member])
    db.commit()
    return c, owner, member


def test_sector_template_engine_covers_key_sectors_without_duplication():
    templates = list_sector_templates()
    codes = {t["sector_code"] for t in templates}
    assert len(templates) == 30
    for code in ("transport", "pharmacy", "retail", "construction"):
        assert code in codes
        tpl = get_sector_template(code)
        assert tpl["template_id"] == f"tpl.{code}.v1"
        assert tpl["version"] == "v1"
        assert len(tpl["implemented_functions"]) >= 2
        assert len(tpl["kpi_definitions"]) >= 1
        assert len(tpl["roles_hierarchy"]) >= 3
        assert all(r["auto_escalate_rbac"] is False for r in tpl["roles_hierarchy"])
        assert tpl["default_departments"]


def test_enterprise_config_versioning_audit_and_anti_escalation(db_session):
    c, owner, member = _make_company(db_session, "transport", "Transport Alpha")
    svc = AdaptiveBusinessEngineService(db_session)

    # Default unpersisted view comes from sector template
    initial = svc.get_enterprise_config(c.id)
    assert initial["persisted"] is False
    assert initial["config_version"] == 0
    assert initial["permissions_auto_escalated"] is False

    # Save v1
    v1 = svc.save_enterprise_config(
        c.id,
        actor_user_id=owner.id,
        org_structure="hierarchical_departments",
        departments=["executive", "operations", "logistics", "finance"],
        site_organization="multi_site",
        work_mode="hybrid_mobile",
    )
    assert v1["persisted"] is True
    assert v1["config_version"] == 1
    assert v1["site_organization"] == "multi_site"

    # Update -> v2 with audit trail preserved
    v2 = svc.save_enterprise_config(
        c.id,
        actor_user_id=owner.id,
        org_structure="multidivisional",
        departments=["executive", "operations", "logistics", "finance", "hr"],
    )
    assert v2["config_version"] == 2
    assert len(v2["audit_trail"]) == 2
    assert v2["audit_trail"][0]["version_number"] == 2
    assert v2["audit_trail"][0]["action"] == "updated"

    # Assigning a high-sounding position NEVER escalates User.role
    pos = svc.create_position(
        c.id,
        title="Directeur des opérations",
        department="operations",
        assigned_user_id=member.id,
        missions=["Suivre les livraisons quotidiennes"],
    )
    assert pos["role_escalated"] is False
    db_session.refresh(member)
    assert member.role == UserRole.USER


def test_my_day_rbac_scoping_and_cross_tenant_isolation(db_session):
    ct, owner_t, driver_t = _make_company(db_session, "transport", "Transport Beta")
    cp, owner_p, _ = _make_company(db_session, "pharmacy", "Pharmacie Gamma")

    db_session.add(
        TransportDispatch(
            company_id=ct.id,
            reference="DSP-MY",
            driver_user_id=driver_t.id,
            vehicle_code="TRK-1",
            origin_city="Montréal",
            destination_city="Ottawa",
            status="assigned",
        )
    )
    db_session.add(
        TransportDispatch(
            company_id=ct.id,
            reference="DSP-OTHER",
            driver_user_id=None,
            vehicle_code="TRK-2",
            origin_city="Québec",
            destination_city="Sherbrooke",
            status="planned",
        )
    )
    db_session.add(
        TransportEldSnapshot(
            company_id=ct.id,
            driver_name="Stale Driver",
            vehicle_code="TRK-2",
            synced_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        )
    )
    db_session.add(
        PharmacyPrepTask(
            company_id=cp.id,
            reference="RX-SYN-99",
            workflow_stage="pharmacist_review_required",
            notes_admin="Synthétique",
            is_synthetic_prototype=True,
        )
    )
    db_session.commit()

    # Driver sees ONLY their own dispatch and NO fleet stale ELD alerts
    drv_day = MyDayService(db_session).build_workspace(driver_t)
    assert [m["reference"] for m in drv_day["missions"]] == ["DSP-MY"]
    assert drv_day["alerts"] == []
    assert drv_day["ai_credits_consumed"] == 0

    # Owner sees both dispatches + stale ELD alert
    own_day = MyDayService(db_session).build_workspace(owner_t)
    assert len(own_day["missions"]) == 2
    assert len(own_day["alerts"]) == 1

    # Pharmacy owner sees ZERO transport items and ONLY their synthetic pharmacy queue
    ph_day = MyDayService(db_session).build_workspace(owner_p)
    assert ph_day["missions"] == []
    assert [t["reference"] for t in ph_day["priority_tasks"]] == ["RX-SYN-99"]


def test_register_request_accepts_enterprise_config_without_team_size_requirement():
    req = RegisterRequest(
        company_name="Construction Nord",
        company_email="nord@example.com",
        first_name="Luc",
        last_name="Tremblay",
        email="luc@example.com",
        password="StrongPassword!123",
        country="Canada",
        city="Québec",
        industry="Construction",
        sector_code="construction",
        enterprise_config=EnterpriseConfigDraft(
            org_structure="hierarchical_departments",
            departments=["executive", "operations", "finance"],
            site_organization="multi_site",
            work_mode="hybrid_mobile",
            deferred_setup=False,
        ),
    )
    assert req.enterprise_config is not None
    assert req.enterprise_config.departments == ["executive", "operations", "finance"]
