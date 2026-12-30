"""Tests for per-dataset authoritative currency persistence & Global Intelligence FX reporting."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.base import Base, DatasetStatus
from backend.app.models.company import Company
from backend.app.models.dataset import Dataset
from backend.app.models.dataset_profile import DatasetProfile
from backend.app.services.dataset_currency import (
    get_dataset_declared_currency,
    normalize_currency_code,
    set_dataset_declared_currency,
)
from backend.app.services.fx_rates import convert_amount
from backend.app.services.global_intelligence_service import GlobalIntelligenceService
from shared.ai_engine.contracts import TenantContext


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _make_company_and_dataset(session: Session, name: str = "Sales.csv") -> tuple[Company, Dataset, TenantContext]:
    cid = uuid4()
    uid = uuid4()
    company = Company(
        id=cid,
        name="Test Co",
        slug=f"test-{cid.hex[:8]}",
        email=f"owner-{cid.hex[:6]}@example.com",
        country="CA",
        industry="retail",
        timezone="America/Toronto",
        currency_code="CAD",
        subscription_plan="professional",
    )
    ds = Dataset(
        id=uuid4(),
        company_id=cid,
        name=name,
        type="csv",
        source="upload",
        rows_count=2,
        columns_count=4,
        status=DatasetStatus.READY,
        uploaded_at=datetime.now(timezone.utc),
    )
    session.add(company)
    session.add(ds)
    session.commit()
    return company, ds, TenantContext(company_id=cid, user_id=uid)


def test_normalize_currency_code() -> None:
    assert normalize_currency_code("cad") == "CAD"
    assert normalize_currency_code(" USD ") == "USD"
    assert normalize_currency_code("XXX") is None
    assert normalize_currency_code("") is None
    assert normalize_currency_code("INVALID") is None


def test_set_and_get_dataset_currency_creates_profile_and_audit(db_session: Session) -> None:
    company, ds, tenant = _make_company_and_dataset(db_session)
    assert get_dataset_declared_currency(db_session, ds.id) is None

    res = set_dataset_declared_currency(db_session, tenant, ds.id, "eur", actor_user_id=tenant.user_id)
    assert res["currency"] == "EUR"
    assert res["currency_confirmed"] is True
    assert get_dataset_declared_currency(db_session, ds.id) == "EUR"

    profile = db_session.query(DatasetProfile).filter_by(dataset_id=ds.id).one()
    assert profile.schema_json["_currency_config"]["currency_code"] == "EUR"

    audit = db_session.query(AuditLogEntry).filter_by(company_id=company.id, action="dataset.currency_confirmed").one()
    assert audit.safe_metadata["currency"] == "EUR"


def test_cross_tenant_currency_update_blocked_and_xxx_rejected(db_session: Session) -> None:
    _, ds, tenant = _make_company_and_dataset(db_session)
    other = TenantContext(company_id=uuid4(), user_id=uuid4())

    with pytest.raises(LookupError):
        set_dataset_declared_currency(db_session, other, ds.id, "USD")

    with pytest.raises(ValueError):
        set_dataset_declared_currency(db_session, tenant, ds.id, "XXX")


def test_convert_amount_with_timestamped_rate_and_fail_closed() -> None:
    q = convert_amount(100.0, "USD", "CAD", fetch=lambda s, t, *_: (1.38, "2026-12-29"))
    assert q["converted"] is True
    assert q["amount"] == pytest.approx(138.0)
    assert q["rate_date"] == "2026-12-29"
    assert q["original_currency"] == "USD"

    def boom(*_args):
        raise RuntimeError("offline")

    q_fail = convert_amount(100.0, "USD", "CAD", fetch=boom)
    assert q_fail["unavailable"] is True
    assert q_fail["converted"] is False


def test_global_intelligence_currency_needs_selection_and_confirmed_flow(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    _, ds, tenant = _make_company_and_dataset(db_session, name="Superstore-utf8.csv")

    fake_rows = [
        {"Order ID": "O-1", "City": "Montreal", "Country": "Canada", "Sales": "100.50", "Order Date": "2026-01-10"},
        {"Order ID": "O-2", "City": "Toronto", "Country": "Canada", "Sales": "200.25", "Order Date": "2026-01-11"},
    ]

    class FakeIngestion:
        def __init__(self, _s):
            pass

        def get_cleaned_rows(self, _t, _id):
            return list(fake_rows)

    import backend.app.dependencies.datasets as deps_ds

    monkeypatch.setattr(deps_ds, "build_company_dataset_ingestion_service", FakeIngestion)

    svc = GlobalIntelligenceService(db_session)
    snap1 = svc.snapshot(tenant, mode="history", dataset_id=ds.id, period="all")
    assert snap1["selected_dataset"]["currency_needs_selection"] is True
    assert snap1["selected_dataset"]["currency"] is None
    assert snap1["selected_dataset"]["total_revenue"] == pytest.approx(300.75)

    # Confirm once -> immediately propagates!
    set_dataset_declared_currency(db_session, tenant, ds.id, "CAD", actor_user_id=tenant.user_id)
    snap2 = svc.snapshot(tenant, mode="history", dataset_id=ds.id, period="all")
    assert snap2["selected_dataset"]["currency_needs_selection"] is False
    assert snap2["selected_dataset"]["currency"] == "CAD"
    assert snap2["selected_dataset"]["currency_confirmed"] is True
    assert snap2["selected_dataset"]["total_revenue"] == pytest.approx(300.75)
    assert len(snap2["arcs"]) >= 1


def test_multicurrency_requires_explicit_reporting_currency_and_converts_with_fx(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, ds, tenant = _make_company_and_dataset(db_session, name="multi-currency-sales.csv")

    fake_rows = [
        {"Order ID": "M-1", "City": "Paris", "Country": "France", "Currency": "EUR", "Sales": "100.00", "Order Date": "2026-01-10"},
        {"Order ID": "M-2", "City": "Montreal", "Country": "Canada", "Currency": "CAD", "Sales": "50.00", "Order Date": "2026-01-11"},
    ]

    class FakeIngestion:
        def __init__(self, _s):
            pass

        def get_cleaned_rows(self, _t, _id):
            return list(fake_rows)

    import backend.app.dependencies.datasets as deps_ds
    import backend.app.services.fx_rates as fx_mod

    monkeypatch.setattr(deps_ds, "build_company_dataset_ingestion_service", FakeIngestion)
    monkeypatch.setattr(
        fx_mod,
        "convert_amount",
        lambda amt, src, dst, **_: {
            "amount": round(float(amt) * 1.5, 2) if (src, dst) == ("EUR", "CAD") else float(amt),
            "currency": dst,
            "converted": src != dst,
            "unavailable": False,
            "rate": 1.5 if (src, dst) == ("EUR", "CAD") else 1.0,
            "rate_date": "2026-12-29",
            "source": "ecb-frankfurter",
        },
    )

    svc = GlobalIntelligenceService(db_session)
    # Without reporting_currency: NEVER sum disparate currencies raw
    snap_raw = svc.snapshot(tenant, mode="history", dataset_id=ds.id, period="all")
    assert snap_raw["selected_dataset"]["mixed_currencies"] is True
    assert snap_raw["selected_dataset"]["total_revenue"] is None
    assert snap_raw["selected_dataset"]["revenue_by_currency"] == {"CAD": 50.0, "EUR": 100.0}

    # With explicit reporting_currency="CAD": convert via timestamped FX
    snap_fx = svc.snapshot(tenant, mode="history", dataset_id=ds.id, period="all", reporting_currency="CAD")
    assert snap_fx["selected_dataset"]["currency"] == "CAD"
    assert snap_fx["selected_dataset"]["total_revenue"] == pytest.approx(200.0)
    assert len(snap_fx["selected_dataset"]["fx_rates_used"]) == 1
    assert snap_fx["selected_dataset"]["fx_rates_used"][0]["rate_date"] == "2026-12-29"
