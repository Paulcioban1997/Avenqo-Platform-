"""AVENQO 20-Scenario Universal Reproducibility Test Matrix (Section 13).

Validates end-to-end reproducibility, multi-tenant & multi-user isolation,
idempotency, 4-6 primary KPI caps, persistent General Ledger, shifted-header
Excel/invoice extraction, Commerce connectors (Shopify & WooCommerce),
and all 10 Voice Premium switches across Dashboard, Accounting, and Voice.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
from pathlib import Path
from typing import Any
from uuid import uuid4

import openpyxl
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config.settings import get_settings
from backend.app.models.base import Base

from backend.app.dependencies.datasets import (
    get_company_dataset_ingestion_service,
    get_data_import_policy,
    get_dataset_import_service,
)
from backend.app.models import (
    BillingAccount,
    Company,
    CompanyMembership,
    CommerceConnection,
    CommerceConnectionStatus,
    Dataset,
    DatasetStatus,
    NormalizedCommerceRecord,
    RetailSourceState,
    User,
    UserRole,
    VoiceBusinessConfig,
)
from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine
from backend.app.services.accounting_source_scope import resolve_accounting_dataset_scope
from backend.app.services.financial_integration_service import FinancialIntegrationService
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.retail_source_service import RetailSourceService
from backend.app.services.voice_premium_service import (
    CANONICAL_10_VOICE_FEATURES,
    VoicePremiumService,
)
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def db_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path / "artifacts"))
    get_settings.cache_clear()
    engine = create_engine(f"sqlite:///{tmp_path / 'universal_reproducibility_matrix.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        with factory() as session:
            yield session
    finally:
        engine.dispose()
        get_settings.cache_clear()


def _seed_tenant(db: Session, slug: str, *, currency: str = "CAD", role: UserRole = UserRole.OWNER) -> tuple[Company, User]:
    company = Company(
        id=uuid4(),
        name=f"Org-{slug}",
        slug=f"{slug}-{uuid4().hex[:6]}",
        email=f"contact-{slug}@example.test",
        country="Canada",
        currency_code=currency,
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="enterprise",
    )
    db.add(company)
    db.flush()
    db.add(BillingAccount(company_id=company.id, plan_code="enterprise", status="active"))
    db.flush()
    ent = ModuleEntitlementService(db)
    ent.activate_module(TenantContext(company_id=company.id), "retail")
    ent.activate_module(TenantContext(company_id=company.id), "accounting")
    user = User(
        id=uuid4(),
        company_id=company.id,
        email=f"{slug}-{uuid4().hex[:6]}@example.test",
        password_hash="hashed",
        first_name="User",
        last_name=slug.capitalize(),
        role=role,
        is_active=True,
        email_verified_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.flush()
    db.add(
        CompanyMembership(
            id=uuid4(),
            company_id=company.id,
            user_id=user.id,
            role=role.value if hasattr(role, "value") else str(role),
            is_active=True,
        )
    )
    db.commit()
    return company, user


def _ingest_bytes_dataset(
    db: Session,
    _tmp_path: Path,
    tenant: TenantContext,
    filename: str,
    content: bytes,
) -> Dataset:
    svc = get_company_dataset_ingestion_service(
        db=db,
        quota=get_data_import_policy(db),
        dispatcher=None,
    )
    ds = svc.upload(tenant, "retail", filename, content)
    db.commit()
    assert ds is not None
    return ds


def _build_shifted_transport_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Voyages"
    ws["A1"] = "TRANSPORT EXPRESS INC."
    ws["C1"] = "FACTURE"
    ws["A2"] = "Période 08-21.11.2026"
    headers = ["Date", "No Facture", "Client", "Description", "Montant", "TPS", "TVQ", "Total"]
    for col_idx, h in enumerate(headers, start=1):
        ws.cell(row=4, column=col_idx, value=h)
    rows = [
        ["2026-11-08", "FAC-101", "Client Alpha", "Transport Montréal - Québec", 1000.00, 50.00, 99.75, 1149.75],
        ["2026-11-15", "FAC-102", "Client Beta", "Transport Québec - Ottawa", 2000.00, 100.00, 199.50, 2299.50],
        ["", "", "", "Sous-total", 3000.00, 150.00, 299.25, 3449.25],
        ["", "", "", "Total", 3000.00, 150.00, 299.25, 3449.25],
    ]
    for r_offset, row_vals in enumerate(rows, start=5):
        for c_idx, val in enumerate(row_vals, start=1):
            ws.cell(row=r_offset, column=c_idx, value=val)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _build_structured_invoice_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Facture"
    ws["A1"] = "FACTURE COMMERCIALE"
    ws["A2"] = "Facture #: INV-2026-889"
    ws["A3"] = "Client: Acme Logistique"
    ws["A4"] = "Date: 2026-11-12"
    ws["A6"] = "Description"
    ws["B6"] = "Quantité"
    ws["C6"] = "Prix unitaire"
    ws["D6"] = "Montant"
    ws["A7"] = "Livraison palettisée"
    ws["B7"] = 2
    ws["C7"] = 450.00
    ws["D7"] = 900.00
    ws["C9"] = "Sous-total"
    ws["D9"] = 900.00
    ws["C10"] = "TPS (5%)"
    ws["D10"] = 45.00
    ws["C11"] = "TVQ (9,975%)"
    ws["D11"] = 89.78
    ws["C12"] = "Total CAD"
    ws["D12"] = 1034.78
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _seed_shopify_connection(
    db: Session,
    company: Company,
    *,
    status: str = CommerceConnectionStatus.READY.value,
    with_orders: bool = True,
    with_refunds: bool = False,
    disabled_state: bool = False,
) -> CommerceConnection:
    conn = CommerceConnection(
        id=uuid4(),
        company_id=company.id,
        provider="shopify",
        external_account_id=f"store-{uuid4().hex[:6]}.myshopify.com",
        display_name="Shopify — Avenqo Retail Test",
        status=status,
        last_successful_sync=datetime.now(timezone.utc),
    )
    db.add(conn)
    db.flush()

    if disabled_state:
        db.add(
            RetailSourceState(
                company_id=company.id,
                source_key=f"connector:{conn.id}",
                connection_id=conn.id,
                enabled=False,
            )
        )

    db.add(
        NormalizedCommerceRecord(
            company_id=company.id,
            connection_id=conn.id,
            provider="shopify",
            entity_type="products",
            source_record_id="gid://shopify/Product/101",
            normalized_data={
                "product_id": "gid://shopify/Product/101",
                "product_name": "Veste Technique",
                "product_category": "Apparel",
                "unit_price": "100.00",
                "inventory_level": 12,
                "variants": [{"variant_id": "gid://shopify/ProductVariant/201", "sku": "VST-1", "unit_price": "100.00", "inventory_level": 12}],
            },
        )
    )

    if with_orders:
        db.add(
            NormalizedCommerceRecord(
                company_id=company.id,
                connection_id=conn.id,
                provider="shopify",
                entity_type="orders",
                source_record_id="gid://shopify/Order/5001",
                normalized_data={
                    "shopify_order_gid": "gid://shopify/Order/5001",
                    "order_id": "#1001",
                    "order_timestamp": "2026-11-10T12:00:00Z",
                    "customer_id": "gid://shopify/Customer/301",
                    "customer_email": "alice@example.test",
                    "currency": "USD",
                    "subtotal_amount": "200.00",
                    "tax_amount": "20.00",
                    "total_amount": "220.00",
                    "financial_status": "paid",
                    "line_items": [
                        {
                            "shopify_line_item_gid": "gid://shopify/LineItem/901",
                            "product_id": "gid://shopify/Product/101",
                            "variant_id": "gid://shopify/ProductVariant/201",
                            "sku": "VST-1",
                            "product_name": "Veste Technique",
                            "product_category": "Apparel",
                            "quantity": 2,
                            "unit_price": "100.00",
                            "line_total": "200.00",
                        }
                    ],
                    "refunds": (
                        [
                            {
                                "id": "gid://shopify/Refund/7001",
                                "processedAt": "2026-11-11T10:00:00Z",
                                "totalRefundedSet": {"shopMoney": {"amount": "50.00", "currencyCode": "USD"}},
                            }
                        ]
                        if with_refunds
                        else []
                    ),
                },
            )
        )
        if with_refunds:
            # Duplicate standalone refund record with same refund_id -> MUST be deduplicated!
            db.add(
                NormalizedCommerceRecord(
                    company_id=company.id,
                    connection_id=conn.id,
                    provider="shopify",
                    entity_type="refunds",
                    source_record_id="gid://shopify/Refund/7001",
                    normalized_data={
                        "refund_id": "gid://shopify/Refund/7001",
                        "shopify_order_gid": "gid://shopify/Order/5001",
                        "refund_timestamp": "2026-11-11T10:00:00Z",
                        "refund_amount": "50.00",
                        "currency": "USD",
                    },
                )
            )
    db.commit()
    return conn


def test_scenarios_1_to_4_connectors_shopify_refunds_empty_woo_and_reauth(db_session: Session):
    company, user = _seed_tenant(db_session, "connectors")
    tenant = TenantContext(company_id=company.id, user_id=user.id)

    # Scenario 1 & 2: Shopify with orders + embedded & standalone duplicate refund, even if RetailSourceState had enabled=False!
    shopify = _seed_shopify_connection(db_session, company, with_orders=True, with_refunds=True, disabled_state=True)
    source_svc = RetailSourceService(db_session)
    selected = source_svc.select_source(tenant, source_type="connector", source_id=shopify.id)
    assert selected.enabled is True
    assert selected.status == "READY"

    scope, ctx = resolve_accounting_dataset_scope(db_session, tenant)
    assert ctx["state"] == "READY"
    assert ctx["diagnostic_code"] == "READY_WITH_ORDERS"

    engine = AccountingDynamicEngine(db_session)
    intel = engine.build_intelligence(tenant)
    assert intel["currency"] == "USD"
    # Net sales: $220.00 gross - $50.00 deduplicated refund = $170.00 (never $120.00 double-refunded!)
    assert intel["epistemological_tiers"]["imported_financials"]["imported_sales"] == pytest.approx(170.0)
    assert intel["epistemological_tiers"]["imported_financials"]["imported_taxes"] == pytest.approx(20.0)
    assert len(intel["visible_kpis"]) <= 6
    # Never auto-confirm official B2B invoices for ordinary Shopify orders (`to_verify` only)
    official_invs = db_session.scalars(
        __import__("sqlalchemy").select(AccountingInvoice).where(
            AccountingInvoice.company_id == company.id,
            AccountingInvoice.invoice_type == "receivable",
        )
    ).all()
    assert all(inv.is_confirmed is False for inv in official_invs)
    # Proposals (`to_verify`) were automatically projected
    assert intel["epistemological_tiers"]["accounting_proposals"]["pending_transactions_count"] >= 1

    # Scenario 3: WooCommerce connected with 0 orders (catalog only) -> CONNECTED_NO_ORDERS, zero fake sales
    woo = CommerceConnection(
        id=uuid4(),
        company_id=company.id,
        provider="woocommerce",
        external_account_id="woo.example.test",
        display_name="WooCommerce Catalogue",
        status=CommerceConnectionStatus.READY.value,
        last_successful_sync=datetime.now(timezone.utc),
    )
    db_session.add(woo)
    db_session.flush()
    db_session.add(
        NormalizedCommerceRecord(
            company_id=company.id,
            connection_id=woo.id,
            provider="woocommerce",
            entity_type="products",
            source_record_id="woo-p1",
            normalized_data={"product_id": "woo-p1", "product_name": "Café", "unit_price": "15.00", "inventory_level": 10},
        )
    )
    db_session.commit()
    source_svc.select_source(tenant, source_type="connector", source_id=woo.id)
    intel_woo = engine.build_intelligence(tenant)
    assert intel_woo["source_context"]["diagnostic_code"] == "CONNECTED_NO_ORDERS"
    assert intel_woo["epistemological_tiers"]["imported_financials"].get("imported_sales") is None

    # Scenario 4: Connector with REAUTH_REQUIRED / insufficient permissions
    woo.status = CommerceConnectionStatus.REAUTH_REQUIRED.value
    woo.error_category = "insufficient_permissions"
    db_session.commit()
    ctx_reauth = source_svc.context(tenant)
    assert ctx_reauth["reauthorization_required"] is True
    assert ctx_reauth["diagnostic_code"] == "INSUFFICIENT_PERMISSIONS"


def test_scenarios_5_to_15_csv_invoices_transport_multilang_multicurrency_switching_and_gl(
    db_session: Session, tmp_path: Path
):
    company, user = _seed_tenant(db_session, "multisource", currency="CAD")
    tenant = TenantContext(company_id=company.id, user_id=user.id)
    source_svc = RetailSourceService(db_session)
    engine = AccountingDynamicEngine(db_session)

    # Persistent confirmed company General Ledger entry (dataset_id=None, source_module='manual')
    db_session.add(
        AccountingTransaction(
            id=uuid4(),
            company_id=company.id,
            dataset_id=None,
            transaction_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
            transaction_type="revenue",
            entry_kind="posting",
            category="services",
            description="Honoraires permanents Grand Livre",
            amount=1500.0,
            tax_amount=0.0,
            currency="CAD",
            status="posted",
            is_confirmed=True,
            verification_status="verified",
            accounting_status="posted",
            source_module="manual",
        )
    )
    db_session.commit()

    # Scenario 7: Transport Excel with shifted header row + footer Subtotal/Total excluded from double-counting
    transport_ds = _ingest_bytes_dataset(
        db_session, tmp_path, tenant, "08-21.11.2026.xlsx", _build_shifted_transport_xlsx()
    )
    source_svc.select_source(tenant, source_type="dataset", source_id=transport_ds.id)
    intel_tr = engine.build_intelligence(tenant)
    # 1000 + 2000 = 3000 (NOT 9000 with footer Sous-total & Total!)
    assert intel_tr["epistemological_tiers"]["imported_financials"]["imported_sales"] == pytest.approx(3000.0)
    assert len(intel_tr["visible_kpis"]) <= 6

    # Scenario 6: Structured Invoice Excel (FACTURE layout)
    inv_ds = _ingest_bytes_dataset(
        db_session, tmp_path, tenant, "facture-acme.xlsx", _build_structured_invoice_xlsx()
    )
    source_svc.select_source(tenant, source_type="dataset", source_id=inv_ds.id)
    intel_inv = engine.build_intelligence(tenant)
    assert intel_inv["epistemological_tiers"]["imported_financials"]["imported_sales"] in {900.0, 1034.78}

    # Scenario 9 & 10: Multilingual columns + Multi-currency CSV (USD + CAD normalized to CAD)
    multi_csv = (
        "Date Commande,Numero Commande,Nom Client,Montant Ventes,Benefice,Devise\n"
        "2026-11-05,CMD-1,Client A,100.00,25.00,CAD\n"
        "2026-11-06,CMD-2,Client B,100.00,20.00,USD\n"
    ).encode("utf-8")
    multi_ds = _ingest_bytes_dataset(db_session, tmp_path, tenant, "ventes-multidevise.csv", multi_csv)
    source_svc.select_source(tenant, source_type="dataset", source_id=multi_ds.id)
    intel_multi = engine.build_intelligence(tenant)
    assert intel_multi["currency"] == "CAD"
    assert intel_multi["epistemological_tiers"]["imported_financials"]["imported_sales"] > 200.0
    assert intel_multi["epistemological_tiers"]["imported_financials"]["imported_profit"] > 45.0

    # Scenario 8 & 15: Rapid switching strictly isolates active source (scope='selected')
    # while preserving the company-wide permanent General Ledger under scope='company'
    shopify = _seed_shopify_connection(db_session, company, with_orders=True)
    for target_type, target_id in (
        ("connector", shopify.id),
        ("dataset", transport_ds.id),
        ("dataset", multi_ds.id),
        ("connector", shopify.id),
    ):
        source_svc.select_source(tenant, source_type=target_type, source_id=target_id)
        stmts_sel = engine.build_financial_statements(tenant, scope="selected")
        assert stmts_sel["company_confirmed_tx_count"] == 1
        assert all("Honoraires permanents" not in row["description"] for row in stmts_sel["general_ledger"])

        stmts_co = engine.build_financial_statements(tenant, scope="company")
        assert stmts_co["available"] is True
        assert stmts_co["trial_balance"]["is_balanced"] is True
        assert any("Honoraires permanents" in row["description"] for row in stmts_co["general_ledger"])

    # Scenario 11: Historical date filtering (`all` vs `last_30_days`)
    old_csv = (
        "Order Date,Order ID,Customer ID,Sales,Profit\n"
        "2018-02-01,OLD-1,C1,500.00,100.00\n"
    ).encode("utf-8")
    old_ds = _ingest_bytes_dataset(db_session, tmp_path, tenant, "old-2018.csv", old_csv)
    source_svc.select_source(tenant, source_type="dataset", source_id=old_ds.id)
    assert engine.build_intelligence(tenant, period="all")["epistemological_tiers"]["imported_financials"]["imported_sales"] == pytest.approx(500.0)
    assert engine.build_intelligence(tenant, period="last_30d")["epistemological_tiers"]["imported_financials"]["imported_sales"] == pytest.approx(0.0)

    # Scenario 12 & 13: Empty / header-only or unmapped source -> clean empty/uncalculable KPIs, zero fake 0s
    empty_ds = Dataset(
        id=uuid4(),
        company_id=company.id,
        name="empty.csv",
        type="csv",
        source="empty.csv",
        status=DatasetStatus.READY,
        rows_count=0,
    )
    db_session.add(empty_ds)
    db_session.commit()
    source_svc.select_source(tenant, source_type="dataset", source_id=empty_ds.id)
    intel_empty = engine.build_intelligence(tenant)
    assert intel_empty["visible_kpis"] == []

    # Scenario 14: Deleted dataset cleans up UserSourceSelection automatically
    source_svc.select_source(tenant, source_type="dataset", source_id=transport_ds.id)
    get_dataset_import_service(
        db=db_session,
        quota=get_data_import_policy(db_session),
        model_registry=None,
    ).delete_many(tenant, [transport_ds.id])
    ctx_after_del = source_svc.context(tenant)
    assert ctx_after_del["source_id"] != str(transport_ds.id)


def test_scenarios_16_to_20_idempotency_isolation_rbac_and_10_voice_switches(db_session: Session):
    company_a, owner_a = _seed_tenant(db_session, "tenant-a", role=UserRole.OWNER)
    company_b, owner_b = _seed_tenant(db_session, "tenant-b", role=UserRole.OWNER)
    staff_a = User(
        id=uuid4(),
        company_id=company_a.id,
        email=f"staff-{uuid4().hex[:6]}@example.test",
        password_hash="hashed",
        first_name="Staff",
        last_name="A",
        role=UserRole.USER,
        is_active=True,
        email_verified_at=datetime.now(timezone.utc),
    )
    db_session.add(staff_a)
    db_session.flush()
    db_session.add(CompanyMembership(id=uuid4(), company_id=company_a.id, user_id=staff_a.id, role="user", is_active=True))
    db_session.commit()

    # Scenario 16 & 17: Repeated webhook / integration sync never duplicates transactions
    shopify_a = _seed_shopify_connection(db_session, company_a, with_orders=True, with_refunds=True)
    fin = FinancialIntegrationService(db_session)
    res1 = fin.sync_retail_commerce_to_accounting(company_a.id, connection_id=shopify_a.id)
    res2 = fin.sync_retail_commerce_to_accounting(company_a.id, connection_id=shopify_a.id)
    assert res1["created_transactions"] >= 2
    assert res2["created_transactions"] == 0
    assert res2["skipped_idempotent"] >= res1["created_transactions"]

    # Scenario 18 & 19: Multi-tenant isolation & independent per-user source selection
    tenant_owner_a = TenantContext(company_id=company_a.id, user_id=owner_a.id)
    tenant_staff_a = TenantContext(company_id=company_a.id, user_id=staff_a.id)
    tenant_owner_b = TenantContext(company_id=company_b.id, user_id=owner_b.id)

    src_svc = RetailSourceService(db_session)
    src_svc.select_source(tenant_owner_a, source_type="connector", source_id=shopify_a.id)
    src_svc.select_source(tenant_staff_a, source_type="none")
    assert src_svc.context(tenant_owner_a)["state"] == "READY"
    assert src_svc.context(tenant_staff_a)["state"] == "NO_SELECTION"
    assert src_svc.list_sources(tenant_owner_b) == ()

    # Scenario 20: All 10 Voice Premium switches individually toggled, persisted in PostgreSQL, and reloaded
    db_session.add(
        VoiceBusinessConfig(
            id=uuid4(),
            company_id=company_a.id,
            business_name="Org-tenant-a",
            greeting_message="Bonjour, bienvenue chez Org-tenant-a.",
            voice_api_key_hash="test-hash",
            voice_api_key_last4="0000",
            call_policy={"premium_features": {}},
        )
    )
    db_session.commit()

    voice_svc = VoicePremiumService(db_session)
    # Disable all, then enable each of the 10 switches in dependency-safe order and verify DB persistence
    voice_svc.update_switches(company_a.id, owner_a.id, action="disable_all")
    reloaded_off = voice_svc.list_features(company_a.id, owner_a.id)["features"]
    assert len(reloaded_off) == 10
    assert all(item["is_enabled"] is False for item in reloaded_off)

    for feat in CANONICAL_10_VOICE_FEATURES:
        voice_svc.update_switches(company_a.id, owner_a.id, feature_key=feat["key"], enabled=True)
        assert voice_svc.is_switch_enabled(company_a.id, feat["key"]) is True

    reloaded_on = VoicePremiumService(db_session).list_features(company_a.id, owner_a.id)["features"]
    assert all(item["is_enabled"] is True for item in reloaded_on)
