from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.security import hash_password
from backend.app.models.base import Base, CompanyStatus, UserRole
from backend.app.models.company import Company
from backend.app.models.live_intelligence import LiveBusinessEvent
from backend.app.models.user import User
from backend.app.services.dynamic_kpi_engine import KPIPreferencesService
from backend.app.services.kpi_intelligence_service import KPIIntelligenceService


@pytest.fixture
def session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'kpi_intel.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as db:
        yield db


def _seed_tenant(session, *, name: str, sector: str):
    tag = uuid.uuid4().hex[:8]
    company = Company(
        id=uuid.uuid4(),
        name=name,
        slug=f"kpi-{tag}",
        email=f"kpi-{tag}@example.test",
        country="CA",
        timezone="America/Toronto",
        industry=sector,
        sector_code=sector,
        currency_code="CAD",
        display_currency="CAD",
        subscription_plan="professional",
        status=CompanyStatus.ACTIVE,
    )
    user = User(
        id=uuid.uuid4(),
        company_id=company.id,
        first_name="KPI",
        last_name="Tester",
        email=f"u-{tag}@example.test",
        password_hash=hash_password("Pass123456!"),
        role=UserRole.OWNER,
        is_active=True,
    )
    session.add_all([company, user])
    session.flush()
    return company, user


def test_kpi_intelligence_distinct_per_module_and_honest_states(session):
    comp_a, user_a = _seed_tenant(session, name="Retail A", sector="retail")
    comp_b, user_b = _seed_tenant(session, name="Services B", sector="professional_services")

    session.add(
        LiveBusinessEvent(
            seq_id=1,
            company_id=comp_a.id,
            event_type="SaleCreated",
            sector_code="retail",
            source_mode="direct_entry",
            idempotency_key=f"sale-{uuid.uuid4().hex[:8]}",
            occurred_at=datetime.now(timezone.utc),
            amount=150.0,
            currency="CAD",
            status="validated",
            payload_json={"city": "Montréal", "country": "CA", "quantity": 3},
        )
    )
    session.commit()

    svc = KPIIntelligenceService(session)

    retail_a = svc.build_snapshot(comp_a.id, user_a.id, "retail", period="30d")
    assert retail_a["ai_credits_consumed"] == 0
    retail_map = {k["key"]: k for k in retail_a["kpis"]}
    assert retail_map["retail_sales"]["value"] == 150.0
    assert retail_map["retail_sales"]["status"] == "computed"
    assert retail_map["retail_avg_basket"]["value"] == 150.0
    assert retail_map["retail_stock_updates"]["value"] == 0
    assert retail_map["retail_stock_updates"]["status"] == "zero"

    # Tenant B must see zero sales / unavailable average basket (zero cross-tenant leak!)
    retail_b = svc.build_snapshot(comp_b.id, user_b.id, "retail", period="30d")
    retail_b_map = {k["key"]: k for k in retail_b["kpis"]}
    assert retail_b_map["retail_sales"]["status"] == "unavailable"
    assert retail_b_map["retail_sales"]["value"] is None
    assert retail_b_map["retail_avg_basket"]["status"] == "unavailable"

    # Distinct KPIs across all modules
    module_keys = {}
    for mod in ("global", "live", "retail", "accounting", "hr", "crm", "marketing", "voice", "ocr", "team", "contracts", "connections"):
        snap = svc.build_snapshot(comp_a.id, user_a.id, mod, period="30d")
        assert snap["ai_credits_consumed"] == 0
        assert len(snap["kpis"]) >= 3
        module_keys[mod] = {k["key"] for k in snap["kpis"]}

    assert module_keys["hr"] != module_keys["crm"]
    assert module_keys["ocr"] != module_keys["accounting"]
    assert module_keys["contracts"] != module_keys["connections"]

    # HR hours worked is honestly unavailable (no payroll connector), while headcount is 1
    hr_map = {k["key"]: k for k in svc.build_snapshot(comp_a.id, user_a.id, "hr")["kpis"]}
    assert hr_map["hr_headcount"]["value"] == 1
    assert hr_map["hr_hours_worked"]["status"] == "unavailable"

    # Custom toggle persists
    KPIPreferencesService(session).save_preferences(
        comp_a.id, user_a.id, "retail", disabled_keys=["retail_stock_updates"]
    )
    retail_after = {k["key"]: k for k in svc.build_snapshot(comp_a.id, user_a.id, "retail")["kpis"]}
    assert retail_after["retail_stock_updates"]["enabled"] is False
    assert retail_after["retail_sales"]["enabled"] is True
