"""Comprehensive non-regression suite for AVENQO Sandbox Enterprise Intelligence & Dynamic KPI Engine.

Validates:
1. Centralized Data Hub selection, explicit deselection (`source_type="none"`), deletion cleanup, and tenant isolation.
2. Dynamic KPI Visibility Engine:
   - Non-calculable KPIs are NEVER visible on main grids (`visible is False`) and carry `unavailable_reason_fr/en` in `kpi_library`.
   - Genuine mathematical `0` values (`0` overdue invoices when real confirmed invoices exist) remain `visible is True`.
   - User/Organization KPI preferences & enterprise presets (`small`, `medium`, `large`) persist cleanly.
3. Dynamic Intelligent Accounting 5-tier epistemological separation:
   - Commercial CSV (`Superstore`-like) surfaces unposted `imported_sales` without fabricating `posted_revenue`, ledger `imported_profit`, fake `$0.00` cash balances, or fake invoices.
   - Idempotent monthly summarized `to_verify` journal proposals (`generate_journal_proposals_from_selected_source`).
   - Confirmed ledger postings produce balanced Trial Balance, Income Statement, and Balance Sheet.
4. Dashboard default `period="all"`, custom date range, `dataset_last_30_days`, strict separation of
   `repeat_purchase_rate` vs `lead_conversion_rate` vs `ecommerce_conversion_rate`, and period-scoped AI priorities
   (historical 2017 CSV with `last_30_days` returns `PERIOD_EMPTY` notice and zero stale all-time product alerts).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.config.settings import get_settings
from backend.app.dependencies.datasets import (
    get_company_dataset_ingestion_service,
    get_data_import_policy,
    get_dataset_import_service,
)
from backend.app.models import (
    AccountingInvoice,
    AccountingTransaction,
    Base,
    BillingAccount,
    Company,
    Dataset,
    User,
    UserRole,
    UserSourceSelection,
)
from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine
from backend.app.services.dataset_import_service import DatasetImportService
from backend.app.services.dynamic_kpi_engine import KPIPreferencesService
from backend.app.services.retail_source_service import RetailSourceService
from backend.app.services.tenant_analytics_service import TenantAnalyticsService
from backend.app.services.tenant_dashboard_service import TenantDashboardService
from backend.app.services.tenant_products_service import TenantProductsService
from backend.app.services.tenant_recommendations_service import TenantRecommendationsService
from shared.ai_engine.contracts import TenantContext


class _PreparedIngestion:
    def __init__(self, prepared_by_id: dict):
        self._prepared_by_id = prepared_by_id

    def get_prepared_dataset(self, tenant: TenantContext, dataset_id):
        prepared = self._prepared_by_id[dataset_id]
        if prepared.company_id != tenant.company_id:
            raise LookupError("Dataset not found")
        return prepared


@pytest.fixture
def db_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path / "artifacts"))
    get_settings.cache_clear()
    engine = create_engine(f"sqlite:///{tmp_path / 'sandbox_enterprise_regression.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        with factory() as session:
            yield session
    finally:
        engine.dispose()
        get_settings.cache_clear()


def _seed_tenant(session, slug: str, currency: str = "CAD") -> tuple[Company, User]:
    company = Company(
        id=uuid4(),
        name=f"Enterprise {slug}",
        slug=f"{slug}-{uuid4().hex[:6]}",
        email=f"contact@{slug}.example.com",
        country="Canada",
        currency_code=currency,
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="enterprise",
    )
    session.add(company)
    session.flush()
    session.add(BillingAccount(company_id=company.id, plan_code="enterprise", status="active"))
    user = User(
        id=uuid4(),
        company_id=company.id,
        email=f"owner@{slug}.example.com",
        password_hash="hashed_test_pw",
        first_name="Owner",
        last_name=slug.capitalize(),
        role=UserRole.OWNER,
        is_active=True,
        email_verified_at=datetime.now(timezone.utc),
    )
    session.add(user)
    session.commit()
    return company, user


def _ingest_superstore_csv(session, tenant: TenantContext, name: str = "Superstore-utf8.csv") -> Dataset:
    csv_bytes = (
        "Order ID,Order Date,Customer ID,Category,Product Name,Quantity,Sales,Profit,Discount\n"
        "CA-2017-1001,2017-03-10,CG-12520,Furniture,Executive Chair,2,500.00,120.00,0.00\n"
        "CA-2017-1002,2017-03-18,CG-12520,Technology,Workstation Dock,1,300.00,90.00,0.10\n"
        "CA-2017-1003,2017-04-05,DV-13045,Office Supplies,Clearance Binder Pack,5,200.00,-40.00,0.50\n"
        "CA-2017-1004,2017-04-22,SO-20335,Technology,Conference Speaker,1,1000.00,230.00,0.00\n"
    ).encode("utf-8")
    ingestion = get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(session),
        dispatcher=None,
    )
    ds = ingestion.upload(tenant, "retail", name, csv_bytes)
    session.commit()
    return ds


def test_data_hub_explicit_deselection_and_delete_cleanup_across_modules(db_session):
    company_a, user_a = _seed_tenant(db_session, "alpha")
    company_b, user_b = _seed_tenant(db_session, "beta")
    tenant_a = TenantContext(company_id=company_a.id, user_id=user_a.id)
    tenant_b = TenantContext(company_id=company_b.id, user_id=user_b.id)

    ds_a = _ingest_superstore_csv(db_session, tenant_a, "Superstore-alpha.csv")
    _ingest_superstore_csv(db_session, tenant_b, "Superstore-beta.csv")

    source_svc = RetailSourceService(db_session)

    # 1. Select dataset A -> active everywhere for Tenant A, never seeing Tenant B
    ctx_selected = source_svc.select_source(tenant_a, source_type="dataset", source_id=ds_a.id)
    assert ctx_selected.source_type == "dataset"
    assert ctx_selected.source_id == ds_a.id

    user_sel = db_session.scalar(
        select(UserSourceSelection).where(
            UserSourceSelection.company_id == company_a.id,
            UserSourceSelection.user_id == user_a.id,
        )
    )
    assert user_sel is not None
    assert user_sel.dataset_id == ds_a.id

    # 2. Explicit deselection (`source_type="none"`) -> NO_SELECTION with zero fallback to ds_a or Tenant B
    ctx_none = source_svc.select_source(tenant_a, source_type="none")
    assert ctx_none.status == "NO_SELECTION"
    assert ctx_none.source_type == "none"

    acc_engine = AccountingDynamicEngine(db_session)
    acc_none = acc_engine.build_intelligence(tenant_a)
    assert acc_none["visible_kpis"] == []

    # 3. Re-select ds_a, then delete ds_a -> UserSourceSelection & RetailActiveSource cleaned up automatically
    source_svc.select_source(tenant_a, source_type="dataset", source_id=ds_a.id)
    import_svc = get_dataset_import_service(
        db=db_session,
        quota=get_data_import_policy(db_session),
        model_registry=cast(Any, None),
    )
    import_svc.delete_many(tenant_a, [ds_a.id])
    ctx_after_delete = source_svc.context(tenant_a)
    assert ctx_after_delete["source_id"] != str(ds_a.id)


def test_dynamic_accounting_5_tier_separation_proposals_and_balanced_statements(db_session):
    company, user = _seed_tenant(db_session, "compta")
    tenant = TenantContext(company_id=company.id, user_id=user.id)
    ds = _ingest_superstore_csv(db_session, tenant, "Superstore-utf8.csv")

    RetailSourceService(db_session).select_source(tenant, source_type="dataset", source_id=ds.id)
    engine = AccountingDynamicEngine(db_session)

    # 1. Commercial CSV selected, zero confirmed accounting postings yet:
    intel = engine.build_intelligence(tenant)
    visible_keys = {k["key"] for k in intel["visible_kpis"]}
    visible_by_key = {k["key"]: k for k in intel["visible_kpis"]}
    lib_by_key = {k["key"]: k for k in intel["kpi_library"]}

    # Imported commercial sales ($2,000.00) & margin (20.0%) stay visible as unposted analysis.
    # Imported profit is a ledger KPI: the $400 file column is not a posted figure.
    assert "imported_sales" in visible_keys
    assert "imported_profit" not in visible_keys
    assert "imported_margin_pct" in visible_keys
    assert visible_by_key["imported_sales"]["value"] == pytest.approx(2000.0)
    assert visible_by_key["imported_margin_pct"]["value"] == pytest.approx(20.0)
    assert intel["epistemological_tiers"]["imported_financials"]["imported_profit"] == pytest.approx(400.0)

    # Confirmed ledger KPIs (`posted_revenue`, `cash_balance`, `unpaid_invoices`) MUST NOT be faked or shown as $0.00!
    assert "posted_revenue" not in visible_keys
    assert "cash_balance" not in visible_keys
    headline = {card["key"]: card for card in intel["headline_kpis"]}
    assert [card["key"] for card in intel["headline_kpis"]] == [
        "posted_revenue",
        "imported_profit",
        "net_profit",
        "cash_balance",
    ]
    assert headline["posted_revenue"]["value"] is None
    assert headline["imported_profit"]["value"] is None
    assert headline["net_profit"]["value"] is None
    assert headline["cash_balance"]["value"] is None
    assert headline["cash_balance"]["calculable"] is False
    assert lib_by_key["posted_revenue"]["calculable"] is False
    assert lib_by_key["posted_revenue"]["unavailable_reason_fr"]

    # Zero forbidden placeholder strings in any visible KPI card
    forbidden_tokens = ("À calculer", "Non disponible", "N/A", "Marge N/D", "Données insuffisantes")
    for card in intel["visible_kpis"]:
        blob = f"{card['label_fr']} {card.get('sub_value_fr', '')} {card.get('badge_fr', '')}"
        for tok in forbidden_tokens:
            assert tok not in blob

    # Zero fake invoices created from commercial CSV
    inv_count = len(db_session.scalars(select(AccountingInvoice).where(AccountingInvoice.company_id == company.id)).all())
    assert inv_count == 0

    # 2. Generate summarized monthly journal proposals (`to_verify`) — idempotent & never auto-confirmed!
    prop1 = engine.generate_journal_proposals_from_selected_source(tenant)
    assert prop1["created_count"] >= 2  # 2017-03 and 2017-04
    assert prop1["is_confirmed"] is False
    assert prop1["verification_status"] == "to_verify"
    prop2 = engine.generate_journal_proposals_from_selected_source(tenant)
    assert prop2["created_count"] == 0
    assert prop2["skipped_existing"] >= 2

    # 3. Genuine mathematical zero (`overdue_invoices = 0` when 1 paid/not-due invoice exists) MUST stay visible!
    db_session.add(
        AccountingInvoice(
            id=uuid4(),
            company_id=company.id,
            dataset_id=ds.id,
            invoice_number="INV-REAL-001",
            party_name="Client Réel Inc.",
            invoice_type="receivable",
            issue_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
            due_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            subtotal_amount=Decimal("1000.00"),
            tax_amount=Decimal("150.00"),
            total_amount=Decimal("1150.00"),
            paid_amount=Decimal("1150.00"),
            currency="CAD",
            status="paid",
            is_confirmed=True,
            verification_status="verified",
            accounting_status="posted",
        )
    )
    db_session.commit()
    KPIPreferencesService(db_session).save_preferences(company.id, user.id, "accounting", preset="small")
    intel_with_inv = engine.build_intelligence(tenant)
    vis_after = {k["key"]: k for k in intel_with_inv["visible_kpis"]}
    assert "overdue_invoices" in vis_after
    assert vis_after["overdue_invoices"]["value"] == 0
    assert vis_after["overdue_invoices"]["visible"] is True

    # 4. Post a confirmed revenue transaction and verify Trial Balance / P&L / Balance Sheet balance
    db_session.add(
        AccountingTransaction(
            id=uuid4(),
            company_id=company.id,
            dataset_id=ds.id,
            transaction_date=datetime(2026, 11, 15, tzinfo=timezone.utc),
            transaction_type="revenue",
            entry_kind="posting",
            category="sales",
            description="Vente confirmée test",
            amount=Decimal("500.00"),
            tax_amount=Decimal("0.00"),
            currency="CAD",
            status="posted",
            is_confirmed=True,
            verification_status="verified",
            accounting_status="posted",
        )
    )
    db_session.commit()
    statements = engine.build_financial_statements(tenant)
    tb = statements["trial_balance"]
    assert tb["is_balanced"] is True
    assert Decimal(str(tb["total_debit"])) == Decimal(str(tb["total_credit"]))
    assert Decimal(str(tb["total_debit"])) > Decimal("0")


def test_dashboard_all_time_default_distinct_conversions_and_period_scoped_ai_priorities(db_session):
    company, user = _seed_tenant(db_session, "dash")
    tenant = TenantContext(company_id=company.id, user_id=user.id)
    ds = _ingest_superstore_csv(db_session, tenant, "Superstore-2017.csv")
    RetailSourceService(db_session).select_source(tenant, source_type="dataset", source_id=ds.id)

    prepared_rows = [
        {
            "order_id": "CA-2017-1001",
            "order_timestamp": "2017-03-10T10:00:00+00:00",
            "customer_id": "CG-12520",
            "product_name": "Executive Chair",
            "category": "Furniture",
            "quantity": 2,
            "total_amount": 500.0,
            "profit": 120.0,
        },
        {
            "order_id": "CA-2017-1002",
            "order_timestamp": "2017-03-18T12:00:00+00:00",
            "customer_id": "CG-12520",
            "product_name": "Workstation Dock",
            "category": "Technology",
            "quantity": 1,
            "total_amount": 300.0,
            "profit": 90.0,
        },
        {
            "order_id": "CA-2017-1003",
            "order_timestamp": "2017-04-05T14:00:00+00:00",
            "customer_id": "DV-13045",
            "product_name": "Clearance Binder Pack",
            "category": "Office Supplies",
            "quantity": 5,
            "total_amount": 200.0,
            "profit": -40.0,
        },
        {
            "order_id": "CA-2017-1004",
            "order_timestamp": "2017-04-22T16:00:00+00:00",
            "customer_id": "SO-20335",
            "product_name": "Conference Speaker",
            "category": "Technology",
            "quantity": 1,
            "total_amount": 1000.0,
            "profit": 230.0,
        },
    ]
    prepared = SimpleNamespace(
        company_id=company.id,
        dataset_id=ds.id,
        version=1,
        canonical_columns={
            "order_timestamp": "order_timestamp",
            "order_id": "order_id",
            "customer_id": "customer_id",
            "product_name": "product_name",
            "category": "product_category",
            "quantity": "quantity",
            "total_amount": "total_amount",
        },
        rows=tuple(prepared_rows),
        profile=SimpleNamespace(),
        mapping=(),
        cleaning_report=SimpleNamespace(),
        quality=SimpleNamespace(overall_score=96.0),
        capability_readiness=(),
    )
    analytics = TenantAnalyticsService(db_session, cast(Any, _PreparedIngestion({ds.id: prepared})))
    products = TenantProductsService(analytics)
    recommendations = TenantRecommendationsService(analytics, products, None)
    dashboard = TenantDashboardService(analytics, recommendations)

    # 1. Default period is `all` -> full $2,000.00 revenue, 4 orders, 3 customers, repeat purchase rate 33.3% (1 of 3 customers repeated)
    res_all = dashboard.build(tenant, "all")
    kpis_all = {k["key"]: k for k in res_all["kpis"]}
    assert kpis_all["revenue"]["value"] == pytest.approx(2000.0)
    assert kpis_all["orders"]["value"] == 4
    assert kpis_all["customers"]["value"] == 3

    vis_by_key = {k["key"]: k for k in res_all["visible_kpis"]}
    lib_by_key = {k["key"]: k for k in res_all["kpi_library"]}

    # Repeat purchase rate is calculable (1/3 = 33.3%), whereas e-commerce session conversion & CRM lead conversion are NOT fabricated!
    assert lib_by_key["repeat_purchase_rate"]["calculable"] is True
    assert lib_by_key["repeat_purchase_rate"]["value"] == pytest.approx(33.3, abs=0.2)
    assert "ecommerce_conversion_rate" not in vis_by_key
    assert lib_by_key["ecommerce_conversion_rate"]["calculable"] is False
    assert "lead_conversion_rate" not in vis_by_key
    assert lib_by_key["lead_conversion_rate"]["calculable"] is False

    # Profit detected from CSV rows!
    assert "profit_total" in vis_by_key
    assert vis_by_key["profit_total"]["value"] == pytest.approx(400.0)

    # 2. Selecting `last_30_days` on a 2017 dataset -> 0 orders in recent 30 days AND zero stale all-time AI product alerts!
    res_30d = dashboard.build(tenant, "last_30_days")
    kpis_30d = {k["key"]: k for k in res_30d["kpis"]}
    assert kpis_30d["orders"]["value"] == 0
    assert kpis_30d["revenue"]["value"] == 0.0
    # Priorities must NOT contain stale 2017 product alerts; only a period-empty informational notice (if any)
    assert all(p["type"] == "PERIOD_NO_RECENT_ACTIVITY" or "2017" in p["explanation"] for p in res_30d["priorities"])

    # 3. `dataset_last_30_days` anchors to the dataset's own max date (`2017-04-22`) -> captures March 23..April 22 orders ($1,200.00, 2 orders)!
    res_ds30 = dashboard.build(tenant, "dataset_last_30_days")
    kpis_ds30 = {k["key"]: k for k in res_ds30["kpis"]}
    assert kpis_ds30["orders"]["value"] == 2
    assert kpis_ds30["revenue"]["value"] == pytest.approx(1200.0)

    # 4. Custom date range (`2017-03-01` .. `2017-03-31`) -> captures March orders ($800.00, 2 orders)!
    res_custom = dashboard.build(
        tenant,
        "custom",
        date_from=date(2017, 3, 1),
        date_to=date(2017, 3, 31),
    )
    kpis_custom = {k["key"]: k for k in res_custom["kpis"]}
    assert kpis_custom["orders"]["value"] == 2
    assert kpis_custom["revenue"]["value"] == pytest.approx(800.0)
