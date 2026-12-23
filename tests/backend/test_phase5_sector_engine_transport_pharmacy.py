"""Phase 5 tests: Universal Adaptive Business Engine (30 sectors), RBAC anti-escalation,
Transport ELD/Dispatch freshness guard & Driver isolation, and Pharmacy synthetic human-gate."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.connectors.geotab import GeotabAdapter
from backend.app.connectors.isaac_instruments import IsaacInstrumentsAdapter
from backend.app.models.base import Base, CompanyStatus, UserRole
from backend.app.models.company import Company
from backend.app.models.user import User
from backend.app.services.adaptive_business_engine_service import AdaptiveBusinessEngineService
from backend.app.services.pharmacy_prototype_service import PharmacyPrototypeService
from backend.app.services.transport_intelligence_service import TransportIntelligenceService
from shared.company_sectors import COMPANY_SECTORS


@pytest.fixture
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'phase5.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as s:
        yield s


def _make_company_and_user(session, sector_code: str, role: UserRole):
    tag = uuid4().hex[:6]
    c = Company(
        name=f"Co {sector_code} {tag}",
        slug=f"co-{sector_code}-{tag}",
        email=f"co-{tag}@example.com",
        billing_email=f"co-{tag}@example.com",
        country="Canada",
        timezone="America/Toronto",
        industry=sector_code,
        sector_code=sector_code,
        status=CompanyStatus.ACTIVE,
        subscription_plan="professional",
    )
    session.add(c)
    session.flush()
    u = User(
        company_id=c.id,
        first_name="Test",
        last_name="User",
        email=f"u-{tag}@example.com",
        password_hash="hash",
        role=role,
        job_title="User",
        is_active=True,
    )
    session.add(u)
    session.commit()
    return c, u


def test_adaptive_engine_covers_all_30_sectors_and_never_escalates_role(db_session):
    c, member = _make_company_and_user(db_session, "transport", UserRole.USER)
    svc = AdaptiveBusinessEngineService(db_session)
    catalog = svc.catalog()
    assert catalog["sectors_count"] == len(COMPANY_SECTORS) == 30

    pos = svc.create_position(
        c.id,
        title="Président / propriétaire",
        department="Direction",
        assigned_user_id=member.id,
    )
    assert pos["role_escalated"] is False
    db_session.refresh(member)
    # Job title MUST NEVER escalate RBAC role!
    assert member.role == UserRole.USER


def test_transport_eld_stale_guard_driver_isolation_and_bol_pod(db_session):
    c, owner = _make_company_and_user(db_session, "transport", UserRole.OWNER)
    driver_a = User(company_id=c.id, first_name="A", last_name="D", email=f"da-{uuid4().hex[:5]}@example.com", password_hash="h", role=UserRole.USER, is_active=True)
    driver_b = User(company_id=c.id, first_name="B", last_name="D", email=f"db-{uuid4().hex[:5]}@example.com", password_hash="h", role=UserRole.USER, is_active=True)
    db_session.add_all((driver_a, driver_b))
    db_session.commit()

    # Adapter sanity (honest partner status)
    assert IsaacInstrumentsAdapter.status == "PARTNER_ACCESS_REQUIRED"
    assert GeotabAdapter.status == "PARTNER_ACCESS_REQUIRED"

    svc = TransportIntelligenceService(db_session)
    now = datetime.now(timezone.utc)
    # Fresh snapshot -> verified & available
    svc.upsert_eld_snapshot(
        c.id,
        driver_user_id=driver_a.id,
        driver_name="Driver A",
        vehicle_code="Camion 032",
        duty_status="OFF",
        driving_remaining_minutes=500,
        on_duty_remaining_minutes=600,
        break_remaining_minutes=300,
        cycle_remaining_minutes=2000,
        source_provider="samsara",
        synced_at=now - timedelta(minutes=2),
    )
    # Stale snapshot (> 15 min) -> MUST mark À vérifier and NOT recommended
    svc.upsert_eld_snapshot(
        c.id,
        driver_user_id=driver_b.id,
        driver_name="Driver B",
        vehicle_code="Camion 023",
        duty_status="OFF",
        driving_remaining_minutes=450,
        on_duty_remaining_minutes=500,
        break_remaining_minutes=200,
        cycle_remaining_minutes=1800,
        source_provider="isaac_instruments",
        synced_at=now - timedelta(minutes=45),
    )

    board = svc.list_fleet_board(c.id)
    assert board["summary"]["available_count"] == 1
    assert board["summary"]["to_verify_count"] == 1
    stale_row = next(d for d in board["drivers"] if d["vehicle_code"] == "Camion 023")
    assert stale_row["display_status"] == "À vérifier"
    assert stale_row["recommended_for_dispatch"] is False

    # Dispatch & BOL/POD
    disp = svc.create_dispatch(
        c.id,
        actor_user_id=owner.id,
        reference="DSP-101",
        vehicle_code="Camion 032",
        origin_city="Montréal",
        destination_city="Québec",
        driver_user_id=driver_a.id,
        driver_name="Driver A",
    )
    svc.attach_document(
        c.id,
        dispatch_id=disp["id"] if isinstance(disp["id"], type(owner.id)) else __import__("uuid").UUID(disp["id"]),
        doc_type="POD",
        file_name="pod-101.pdf",
        signed_by="Réception Québec",
        accounting_entry_ref="JE-2026-101",
    )

    # Driver B MUST NOT see Driver A's missions or documents
    self_a = svc.driver_self_view(c.id, driver_a.id)
    self_b = svc.driver_self_view(c.id, driver_b.id)
    assert len(self_a["missions"]) == 1
    assert len(self_a["documents"]) == 1
    assert len(self_b["missions"]) == 0
    assert len(self_b["documents"]) == 0


def test_pharmacy_prototype_requires_human_validation_and_pharmacist_review(db_session):
    c, pharmacist = _make_company_and_user(db_session, "pharmacy", UserRole.OWNER)
    tech = User(company_id=c.id, first_name="T", last_name="P", email=f"tech-{uuid4().hex[:5]}@example.com", password_hash="h", role=UserRole.USER, is_active=True)
    db_session.add(tech)
    db_session.commit()

    svc = PharmacyPrototypeService(db_session)
    item = svc.create_inventory_item(c.id, sku="SYN-001", label="Article synthétique démo", on_hand_units=40)
    proposed = svc.propose_vision_count(c.id, __import__("uuid").UUID(item["id"]), 38)
    # Vision proposal MUST NOT silently mutate on_hand_units!
    assert proposed["on_hand_units"] == 40
    assert proposed["proposed_vision_count"] == 38
    assert proposed["vision_count_status"] == "pending_human_review"

    confirmed = svc.confirm_human_count(c.id, __import__("uuid").UUID(item["id"]), pharmacist.id, 38)
    assert confirmed["on_hand_units"] == 38
    assert confirmed["vision_count_status"] == "confirmed"

    task = svc.create_prep_task(c.id, reference="RX-SYN-01")
    with pytest.raises(PermissionError):
        svc.advance_prep_task(
            c.id,
            __import__("uuid").UUID(task["id"]),
            next_stage="ready_for_pickup",
            actor_user_id=tech.id,
            is_authorized_pharmacist=False,
        )
    done = svc.advance_prep_task(
        c.id,
        __import__("uuid").UUID(task["id"]),
        next_stage="ready_for_pickup",
        actor_user_id=pharmacist.id,
        is_authorized_pharmacist=True,
    )
    assert done["workflow_stage"] == "ready_for_pickup"
    assert done["is_synthetic_prototype"] is True
