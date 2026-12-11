"""The four Accounting headline KPIs come from the selected company's ledger."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models.accounting import AccountingTransaction
from backend.app.models.base import Base, DatasetStatus, UserRole
from backend.app.models.company import Company
from backend.app.models.dataset import Dataset
from backend.app.models.mapping import Mapping
from backend.app.models.user import User
from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine
from backend.app.services.dynamic_kpi_engine import DetectedFinancialDatasetAnalysis
from backend.app.services.retail_source_service import RetailSourceService
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def db_session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'headline-kpis.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        yield session


def _company(session, slug: str) -> Company:
    company = Company(
        id=uuid4(),
        name=f"Company {slug}",
        slug=slug,
        email=f"{slug}@example.com",
        country="CA",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
        currency_code="CAD",
    )
    session.add(company)
    session.flush()
    return company


def _user(session, company: Company) -> User:
    user = User(
        id=uuid4(),
        company_id=company.id,
        email=f"owner-{company.slug}@example.com",
        password_hash="x",
        first_name="Owner",
        last_name="Test",
        role=UserRole.OWNER,
        is_active=True,
        email_verified_at=datetime.now(timezone.utc),
    )
    session.add(user)
    session.flush()
    return user


def _dataset(session, company: Company, name: str) -> Dataset:
    dataset = Dataset(
        id=uuid4(),
        company_id=company.id,
        name=name,
        type="csv",
        source=name,
        status=DatasetStatus.READY,
        rows_count=4,
        columns_count=3,
        uploaded_at=datetime.now(timezone.utc),
    )
    dataset.mapping = Mapping(mapping_json={"accepted": {}}, confidence=1, approved=True)
    session.add(dataset)
    session.flush()
    return dataset


def _tx(company, dataset, **kwargs) -> AccountingTransaction:
    payload = {
        "company_id": company.id,
        "dataset_id": dataset.id,
        "transaction_date": datetime(2026, 6, 15, tzinfo=timezone.utc),
        "transaction_type": "revenue",
        "entry_kind": "journal_entry",
        "category": "sales",
        "description": "Ledger row",
        "amount": 0.0,
        "tax_amount": 0.0,
        "currency": "CAD",
        "status": "confirmed",
        "is_confirmed": True,
        "source_module": "dataset_import",
    }
    payload.update(kwargs)
    return AccountingTransaction(**payload)


def _sample_file_analysis() -> DetectedFinancialDatasetAnalysis:
    """Unposted file totals that must never become the four ledger KPIs."""
    return DetectedFinancialDatasetAnalysis(
        dataset_id="sample-file",
        dataset_name="Superstore-sample.csv",
        source_format="csv",
        source_natures=["commercial_sales", "bank_statement"],
        row_count=4,
        detected_columns={"sales_amount": "Sales", "profit_amount": "Profit", "bank_balance": "Balance"},
        currency="CAD",
        currency_confirmed=True,
        currency_provenance="file",
        currencies_found=["CAD"],
        min_date=None,
        max_date=None,
        distinct_orders=4,
        distinct_customers=2,
        distinct_products=2,
        distinct_entities=[],
        duplicate_rows_count=0,
        missing_cells_ratio=0.0,
        sales_total=Decimal("9999.50"),
        profit_total=Decimal("4000.00"),
        bank_latest_balance=Decimal("7777.00"),
        bank_inflows=Decimal("7777.00"),
    )


def _headline(engine: AccountingDynamicEngine, tenant: TenantContext, period: str = "year") -> dict[str, dict]:
    intel = engine.build_intelligence(tenant, period=period)
    return {card["key"]: card for card in intel["headline_kpis"]}


def test_headline_kpis_follow_the_selected_company_ledger_only(db_session, monkeypatch):
    monkeypatch.setattr(
        AccountingDynamicEngine,
        "_analyze_selected_datasets",
        lambda self, tenant, **kwargs: [_sample_file_analysis()],
    )
    company_a = _company(db_session, "tenant-a")
    company_b = _company(db_session, "tenant-b")
    user_a = _user(db_session, company_a)
    user_b = _user(db_session, company_b)
    selected = _dataset(db_session, company_a, "selected.csv")
    other = _dataset(db_session, company_a, "other.csv")
    empty = _dataset(db_session, company_a, "empty.csv")
    foreign = _dataset(db_session, company_b, "foreign.csv")
    june = datetime(2026, 6, 15, tzinfo=timezone.utc)
    old = datetime(2024, 6, 15, tzinfo=timezone.utc)

    db_session.add_all(
        [
            _tx(company_a, selected, description="Imported sales", amount=1000.0, transaction_date=june),
            _tx(
                company_a,
                selected,
                description="Imported COGS",
                transaction_type="expense",
                category="cogs",
                amount=250.0,
                transaction_date=june,
            ),
            _tx(
                company_a,
                selected,
                description="Bank receipt",
                amount=80.0,
                source_module="bank",
                transaction_date=june,
            ),
            _tx(
                company_a,
                selected,
                description="Unconverted USD sales",
                amount=40.0,
                currency="USD",
                transaction_date=june,
            ),
            _tx(
                company_a,
                selected,
                description="Converted USD sales",
                amount=10.0,
                currency="USD",
                transaction_date=june,
                extra_data={"exchange_rate": 1.5, "exchange_rate_currency": "CAD"},
            ),
            _tx(
                company_a,
                selected,
                description="Prior year sales",
                amount=7000.0,
                transaction_date=old,
            ),
            _tx(company_a, other, description="Other source sales", amount=5000.0, transaction_date=june),
            _tx(
                company_a,
                other,
                description="Other source COGS",
                transaction_type="expense",
                category="cogs",
                amount=500.0,
                transaction_date=june,
            ),
        ]
    )
    db_session.commit()

    tenant_a = TenantContext(company_id=company_a.id, user_id=user_a.id)
    RetailSourceService(db_session).select_source(tenant_a, source_type="dataset", source_id=selected.id)
    engine = AccountingDynamicEngine(db_session)
    before = _headline(engine, tenant_a)

    assert before["posted_revenue"]["value"] == pytest.approx(1095.0)
    assert before["imported_profit"]["value"] == pytest.approx(765.0)
    assert before["net_profit"]["value"] == pytest.approx(845.0)
    assert before["cash_balance"]["value"] == pytest.approx(80.0)
    assert before["posted_revenue"]["currency"] == "CAD"
    for card in before.values():
        assert card["value"] not in {4000.0, 7777.0, 9999.5}

    db_session.add_all(
        [
            _tx(company_b, foreign, description="Tenant B sales", amount=90000.0, transaction_date=june),
            _tx(
                company_b,
                foreign,
                description="Tenant B COGS",
                transaction_type="expense",
                category="cogs",
                amount=10000.0,
                transaction_date=june,
            ),
            _tx(
                company_b,
                foreign,
                description="Tenant B cash",
                amount=80000.0,
                source_module="bank",
                transaction_date=june,
            ),
        ]
    )
    db_session.commit()
    RetailSourceService(db_session).select_source(
        TenantContext(company_id=company_b.id, user_id=user_b.id),
        source_type="dataset",
        source_id=foreign.id,
    )

    after_b = _headline(engine, tenant_a)
    assert after_b["posted_revenue"]["value"] == before["posted_revenue"]["value"]
    assert after_b["imported_profit"]["value"] == before["imported_profit"]["value"]
    assert after_b["net_profit"]["value"] == before["net_profit"]["value"]
    assert after_b["cash_balance"]["value"] == before["cash_balance"]["value"]

    tenant_b = TenantContext(company_id=company_b.id, user_id=user_b.id)
    company_b_figures = _headline(AccountingDynamicEngine(db_session), tenant_b)
    assert company_b_figures["posted_revenue"]["value"] == pytest.approx(170000.0)
    assert company_b_figures["imported_profit"]["value"] == pytest.approx(80000.0)
    assert company_b_figures["net_profit"]["value"] == pytest.approx(160000.0)
    assert company_b_figures["cash_balance"]["value"] == pytest.approx(80000.0)

    RetailSourceService(db_session).select_source(tenant_a, source_type="dataset", source_id=other.id)
    other_figures = _headline(engine, tenant_a)
    assert other_figures["posted_revenue"]["value"] == pytest.approx(5000.0)
    assert other_figures["imported_profit"]["value"] == pytest.approx(4500.0)
    assert other_figures["net_profit"]["value"] == pytest.approx(4500.0)
    assert other_figures["cash_balance"]["value"] is None
    assert other_figures["cash_balance"]["empty"] is True

    RetailSourceService(db_session).select_source(tenant_a, source_type="dataset", source_id=empty.id)
    empty_figures = _headline(engine, tenant_a)
    assert [card["value"] for card in empty_figures.values()] == [None, None, None, None]
    assert all(card["calculable"] is False for card in empty_figures.values())

    RetailSourceService(db_session).select_source(tenant_a, source_type="dataset", source_id=selected.id)
    recent = _headline(engine, tenant_a, period="last_30d")
    assert [card["value"] for card in recent.values()] == [None, None, None, None]
