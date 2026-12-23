"""Tests for interactive Accounting UX, Transaction Review, Zero-Clutter KPIs, and Accountant Export."""

from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.testclient import TestClient
import openpyxl
from pypdf import PdfReader
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.permission_grants import encode_grants
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.models.base import Base, DatasetStatus, UserRole
from backend.app.models.billing import BillingAccount
from backend.app.models.company import Company
from backend.app.models.company_membership import CompanyMembership
from backend.app.models.dataset import Dataset
from backend.app.models.dataset_version import DatasetVersion
from backend.app.models.mapping import Mapping
from backend.app.models.user import User
from backend.app.routers.accounting import router as accounting_router
from backend.app.services.dynamic_kpi_engine import KPIPreferencesService
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.retail_source_service import RetailSourceService
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def env(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'accounting_ux_export.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = session_factory()

    app = FastAPI()
    app.include_router(accounting_router, prefix="/api/v1")

    def _override_get_db():
        yield session

    def _override_current_identity(request: Request) -> CurrentIdentity:
        raw_uid = request.headers.get("X-Test-User-Id")
        if not raw_uid:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-Test-User-Id")
        user = session.get(User, UUID(raw_uid))
        if user is None or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid test user")
        return CurrentIdentity(auth_session=None, user=user, raw_token="test-token")

    def _override_tenant_context(
        identity: CurrentIdentity = Depends(_override_current_identity),
    ) -> TenantContext:
        return TenantContext(company_id=identity.company_id, user_id=identity.user_id)

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_identity] = _override_current_identity
    app.dependency_overrides[get_tenant_context] = _override_tenant_context

    client = TestClient(app)
    try:
        yield session, client, tmp_path
    finally:
        session.close()
        engine.dispose()


def _seed_company(session: Session, tmp_path: Path, slug: str) -> dict:
    company = Company(
        id=uuid4(),
        name=f"Entreprise {slug.upper()}",
        slug=slug,
        email=f"owner@{slug}.example.com",
        country="CA",
        timezone="America/Montreal",
        industry="Logistics",
        currency_code="CAD",
        subscription_plan="enterprise",
    )
    session.add(company)
    session.flush()

    session.add(BillingAccount(company_id=company.id, plan_code="enterprise", status="active"))
    owner = User(
        id=uuid4(),
        company_id=company.id,
        first_name="Paul",
        last_name="Owner",
        email=f"owner@{slug}.example.com",
        password_hash="x",
        role=UserRole.OWNER,
        is_active=True,
    )
    reader = User(
        id=uuid4(),
        company_id=company.id,
        first_name="Luc",
        last_name="Reader",
        email=f"reader@{slug}.example.com",
        password_hash="x",
        role=UserRole.USER,
        permission_grants=encode_grants(("accounting:read", "data:read")),
        is_active=True,
    )
    session.add_all([owner, reader])
    session.flush()
    session.add_all([
        CompanyMembership(company_id=company.id, user_id=owner.id, role=UserRole.OWNER, is_active=True),
        CompanyMembership(company_id=company.id, user_id=reader.id, role=UserRole.USER, is_active=True),
    ])
    ModuleEntitlementService(session).activate_module(
        TenantContext(company_id=company.id, user_id=owner.id),
        "accounting",
    )

    csv_path = tmp_path / f"{slug}_sales.csv"
    csv_path.write_text(
        "order_id,order_date,category,sales,profit\n"
        "ORD-1,2026-11-01,Transport,1200.00,300.00\n"
        "ORD-2,2026-11-10,Freight,800.00,200.00\n",
        encoding="utf-8",
    )
    ds = Dataset(
        id=uuid4(),
        company_id=company.id,
        name=f"{slug}_sales.csv",
        type="csv",
        source=f"{slug}_sales.csv",
        status=DatasetStatus.READY,
        rows_count=2,
        columns_count=5,
        uploaded_at=datetime.now(timezone.utc),
    )
    ds.mapping = Mapping(mapping_json={"accepted": {}}, confidence=1.0, approved=True)
    ds.versions.append(DatasetVersion(name="v1", artifact_path=str(csv_path), is_current=True))
    session.add(ds)
    session.commit()

    RetailSourceService(session).select_source(
        TenantContext(company_id=company.id, user_id=owner.id),
        source_type="dataset",
        source_id=ds.id,
    )
    return {"company": company, "owner": owner, "reader": reader, "dataset": ds}


def test_transaction_review_rbac_isolation_and_ledger_posting(env):
    session, client, tmp_path = env
    seed_a = _seed_company(session, tmp_path, "alpha")
    seed_b = _seed_company(session, tmp_path, "beta")
    owner_a: User = seed_a["owner"]
    reader_a: User = seed_a["reader"]
    owner_b: User = seed_b["owner"]
    ds_a: Dataset = seed_a["dataset"]

    tx_approve = AccountingTransaction(
        id=uuid4(),
        company_id=seed_a["company"].id,
        dataset_id=ds_a.id,
        transaction_date=datetime(2026, 11, 12, tzinfo=timezone.utc),
        transaction_type="revenue",
        entry_kind="journal_entry",
        category="sales",
        description="Ventes transport novembre",
        amount=1500.0,
        tax_amount=150.0,
        currency="CAD",
        status="proposed",
        is_confirmed=False,
        verification_status="to_verify",
        accounting_status="proposed",
        source_module="dataset_import",
    )
    tx_reject = AccountingTransaction(
        id=uuid4(),
        company_id=seed_a["company"].id,
        dataset_id=ds_a.id,
        transaction_date=datetime(2026, 11, 13, tzinfo=timezone.utc),
        transaction_type="expense",
        entry_kind="journal_entry",
        category="other",
        description="Doublon proposé à rejeter",
        amount=400.0,
        tax_amount=0.0,
        currency="CAD",
        status="proposed",
        is_confirmed=False,
        verification_status="to_verify",
        accounting_status="proposed",
        source_module="dataset_import",
    )
    session.add_all([tx_approve, tx_reject])
    session.commit()

    # 1. Read-only user lacks accounting:write -> 403 Forbidden
    r_rbac = client.post(
        f"/api/v1/accounting/transactions/{tx_approve.id}/review",
        headers={"X-Test-User-Id": str(reader_a.id)},
        json={"action": "approve"},
    )
    assert r_rbac.status_code == 403

    # 2. Cross-tenant user from Company B cannot review Company A's transaction -> 404
    r_cross = client.post(
        f"/api/v1/accounting/transactions/{tx_approve.id}/review",
        headers={"X-Test-User-Id": str(owner_b.id)},
        json={"action": "approve"},
    )
    assert r_cross.status_code == 404

    # 3. Overview before approval has 2 pending items and zero confirmed revenue
    r_before = client.get(
        "/api/v1/accounting/intelligence",
        headers={"X-Test-User-Id": str(owner_a.id)},
    )
    assert r_before.status_code == 200
    before = r_before.json()
    assert before["epistemological_tiers"]["accounting_proposals"]["total_pending_count"] == 2
    assert len(before["epistemological_tiers"]["accounting_proposals"]["pending_items"]) == 2

    # 4. Owner approves tx_approve -> posts to Grand Livre and balances statements
    r_ok = client.post(
        f"/api/v1/accounting/transactions/{tx_approve.id}/review",
        headers={"X-Test-User-Id": str(owner_a.id)},
        json={"action": "approve", "reason": "Vérifié sur relevé"},
    )
    assert r_ok.status_code == 200
    body_ok = r_ok.json()
    assert body_ok["is_confirmed"] is True
    assert body_ok["accounting_status"] == "posted"

    # 5. Owner rejects tx_reject -> removed from pending queue and never posted
    r_rej = client.post(
        f"/api/v1/accounting/transactions/{tx_reject.id}/review",
        headers={"X-Test-User-Id": str(owner_a.id)},
        json={"action": "reject", "reason": "Non applicable"},
    )
    assert r_rej.status_code == 200
    assert r_rej.json()["accounting_status"] == "rejected"

    r_after = client.get(
        "/api/v1/accounting/intelligence",
        headers={"X-Test-User-Id": str(owner_a.id)},
    )
    assert r_after.status_code == 200
    after = r_after.json()
    assert after["epistemological_tiers"]["accounting_proposals"]["total_pending_count"] == 0
    assert after["ledger_status"]["has_confirmed_entries"] is True
    assert after["ledger_status"]["posted_revenue"] == pytest.approx(1350.0)
    vis_cards = {c["key"]: c for c in after["visible_kpis"]}
    assert "action_target" in vis_cards["posted_revenue"]

    r_stmt = client.get(
        "/api/v1/accounting/statements",
        headers={"X-Test-User-Id": str(owner_a.id)},
    )
    assert r_stmt.status_code == 200
    stmt = r_stmt.json()
    assert stmt["available"] is True
    assert stmt["trial_balance"]["is_balanced"] is True
    assert stmt["income_statement"]["revenue"] == pytest.approx(1350.0)  # 1500 TTC - 150 tax


def test_accountant_exports_pdf_xlsx_csv_and_zero_hygiene_suppression(env):
    session, client, tmp_path = env
    seed = _seed_company(session, tmp_path, "exportco")
    owner: User = seed["owner"]
    company: Company = seed["company"]
    ds: Dataset = seed["dataset"]

    # Seed 1 confirmed transaction and 1 paid invoice (overdue_invoices == 0)
    session.add(
        AccountingTransaction(
            id=uuid4(),
            company_id=company.id,
            dataset_id=ds.id,
            transaction_date=datetime(2026, 11, 20, tzinfo=timezone.utc),
            transaction_type="revenue",
            entry_kind="journal_entry",
            category="sales",
            description="Transport Montréal - Toronto",
            amount=2300.0,
            tax_amount=300.0,
            currency="CAD",
            status="confirmed",
            is_confirmed=True,
            verification_status="confirmed",
            accounting_status="posted",
            source_module="manual",
        )
    )
    session.add(
        AccountingInvoice(
            id=uuid4(),
            company_id=company.id,
            dataset_id=ds.id,
            invoice_number="FAC-EXP-100",
            party_name="Client Export Inc.",
            invoice_type="receivable",
            issue_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
            due_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
            subtotal_amount=2000.0,
            tax_amount=300.0,
            total_amount=2300.0,
            paid_amount=2300.0,
            currency="CAD",
            status="paid",
            is_confirmed=True,
            verification_status="verified",
            accounting_status="posted",
            source_module="manual",
        )
    )
    session.commit()

    # Check zero-value audit-hygiene suppression in `large` default mode
    KPIPreferencesService(session).save_preferences(company.id, owner.id, "accounting", preset="large")
    r_intel = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)})
    assert r_intel.status_code == 200
    vis_keys = {c["key"] for c in r_intel.json()["visible_kpis"]}
    assert "duplicates_detected" not in vis_keys
    assert "uncategorized_transactions" not in vis_keys

    # Small preset keeps genuine zero overdue_invoices visible
    KPIPreferencesService(session).save_preferences(company.id, owner.id, "accounting", preset="small")
    r_intel_small = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)})
    assert r_intel_small.status_code == 200
    vis_small = {c["key"]: c for c in r_intel_small.json()["visible_kpis"]}
    assert "overdue_invoices" in vis_small
    assert vis_small["overdue_invoices"]["value"] == 0

    # 1. PDF export
    r_pdf = client.get(
        "/api/v1/accounting/export?format=pdf&locale=fr",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_pdf.status_code == 200
    assert r_pdf.headers["content-type"].startswith("application/pdf")
    assert r_pdf.content.startswith(b"%PDF-")
    reader = PdfReader(BytesIO(r_pdf.content))
    pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "EXPORTCO" in pdf_text
    assert "Transport" in pdf_text
    assert "FAC-EXP-100" in pdf_text

    # 2. Excel XLSX export
    r_xlsx = client.get(
        "/api/v1/accounting/export?format=xlsx&locale=fr",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_xlsx.status_code == 200
    wb = openpyxl.load_workbook(BytesIO(r_xlsx.content))
    assert {"Synthèse", "Balance", "Grand Livre", "Factures AR-AP"}.issubset(set(wb.sheetnames))
    gl_values = [row for row in wb["Grand Livre"].iter_rows(values_only=True)]
    assert any("Transport Montréal - Toronto" in str(r) for r in gl_values)

    # 3. CSV UTF-8 BOM export
    r_csv = client.get(
        "/api/v1/accounting/export?format=csv&locale=fr",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_csv.status_code == 200
    assert r_csv.content.startswith(b"\xef\xbb\xbf")
    csv_text = r_csv.content.decode("utf-8-sig")
    assert "Transport Montréal - Toronto" in csv_text
    assert "FAC-EXP-100" in csv_text


def test_4_kpi_cap_cash_revenue_separation_historical_chart_and_multipage_legal_pdf(env):
    from backend.app.models.company_legal_profile import CompanyLegalProfile

    session, client, tmp_path = env
    seed = _seed_company(session, tmp_path, "v2simple")
    owner: User = seed["owner"]
    company: Company = seed["company"]
    ds: Dataset = seed["dataset"]

    # Attach verified legal coordinates & tax IDs
    session.add(
        CompanyLegalProfile(
            company_id=company.id,
            legal_name="Les Entreprises V2Simple Inc.",
            trade_name="V2Simple Transport",
            country="CA",
            province_state="QC",
            registration_number="1178901234",
            business_number="820001234",
            tax_id_gst="820001234RT0001",
            tax_id_qst="1229998888TQ0001",
            registered_address_street="500 Boulevard René-Lévesque Ouest",
            registered_address_city="Montréal",
            registered_address_state_province="QC",
            registered_address_postal_code="H2Z 1W7",
            registered_address_country="Canada",
            phone="+1 514-555-0199",
            general_email="compta@v2simple.example.com",
            billing_email="factures@v2simple.example.com",
            industry="Transport",
            authorized_representative_first_name="Paul",
            authorized_representative_last_name="Owner",
            authorized_representative_email="paul@v2simple.example.com",
            authorized_representative_title="Président",
            authorized_representative_authority_confirmed=True,
        )
    )

    # Create persistent confirmed manual entry (dataset_id=None) + single confirmed dataset proposal
    # representing un-reconciled accrued sales -> MUST NOT pollute cash_balance or ebitda,
    # and MUST keep confirmed_tx_count matching statements!
    session.add(
        AccountingTransaction(
            id=uuid4(),
            company_id=company.id,
            dataset_id=None,
            transaction_date=datetime(2026, 11, 20, tzinfo=timezone.utc),
            transaction_type="revenue",
            entry_kind="journal_entry",
            category="sales",
            description="Honoraires permanents manuels",
            amount=1000.0,
            tax_amount=150.0,
            currency="CAD",
            status="confirmed",
            is_confirmed=True,
            verification_status="confirmed",
            accounting_status="posted",
            source_module="manual",
        )
    )
    session.add(
        AccountingTransaction(
            id=uuid4(),
            company_id=company.id,
            dataset_id=ds.id,
            transaction_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
            transaction_type="revenue",
            entry_kind="journal_entry",
            category="sales",
            description="Proposition globale confirmée (v2simple_sales.csv)",
            amount=2000.0,
            tax_amount=0.0,
            currency="CAD",
            status="confirmed",
            is_confirmed=True,
            verification_status="confirmed",
            accounting_status="posted",
            source_module="dataset_import",
            idempotency_key=f"dataset-proposal:{ds.id}:sales:total",
        )
    )
    # Seed 35 transactions to force multipage PDF generation with Page X / Y
    for idx in range(35):
        session.add(
            AccountingTransaction(
                id=uuid4(),
                company_id=company.id,
                dataset_id=ds.id,
                transaction_date=datetime(2026, 10, (idx % 28) + 1, tzinfo=timezone.utc),
                transaction_type="expense",
                entry_kind="journal_entry",
                category="utilities",
                description=f"Frais carburant flotte #{idx + 1}",
                amount=45.0,
                tax_amount=5.0,
                currency="CAD",
                status="confirmed",
                is_confirmed=True,
                verification_status="confirmed",
                accounting_status="posted",
                source_module="manual",
            )
        )
    session.commit()

    # Even if preset="large" is saved with explicit keys, Accounting caps default grid at <= 4 KPIs
    KPIPreferencesService(session).save_preferences(
        company.id,
        owner.id,
        "accounting",
        preset="large",
        enabled_keys=["posted_revenue", "net_profit", "operating_expenses", "cash_balance", "ebitda", "imported_sales"],
    )

    r_intel = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)})
    assert r_intel.status_code == 200
    intel = r_intel.json()

    # 1. Strictly <= 4 visible KPIs
    assert len(intel["visible_kpis"]) <= 4
    vis_keys = {c["key"] for c in intel["visible_kpis"]}
    # Un-reconciled manual/dataset_import revenue MUST NEVER fake cash_balance
    assert "cash_balance" not in vis_keys

    # 2. Persistent Grand Livre counter in ledger_status matches scoped statements (36 dataset entries isolated from unrelated manual entry)
    assert intel["ledger_status"]["confirmed_tx_count"] == 36
    assert intel["ledger_status"]["company_confirmed_tx_count"] == 37
    assert intel["ledger_status"]["is_balanced"] is True

    # 3. Anti-duplicate proposal sync state is "synced_to_ledger" & button flag is False
    prop_meta = intel["epistemological_tiers"]["accounting_proposals"]
    assert prop_meta["proposal_sync_status"] == "synced_to_ledger"
    assert prop_meta["can_generate_from_selected_source"] is False

    # 4. Multipage PDF contains verified legal coordinates, tax IDs, taxes summary, and Page X / Y
    r_pdf = client.get(
        "/api/v1/accounting/export?format=pdf&locale=fr",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_pdf.status_code == 200
    reader = PdfReader(BytesIO(r_pdf.content))
    assert len(reader.pages) >= 2
    full_pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Les Entreprises V2Simple Inc." in full_pdf_text
    assert "820001234RT0001" in full_pdf_text
    assert "1229998888TQ0001" in full_pdf_text
    assert "1178901234" in full_pdf_text
    assert "Taxes documentées" in full_pdf_text
    assert f"Page 1 / {len(reader.pages)}" in full_pdf_text
    assert "fisqora" not in full_pdf_text.lower()

    # 5. All 6 export formats (PDF, XLSX, CSV, FEC, IIF, JSON) work and contain zero Fisqora references
    r_fec = client.get("/api/v1/accounting/export?format=fec&locale=fr", headers={"X-Test-User-Id": str(owner.id)})
    assert r_fec.status_code == 200
    fec_text = r_fec.content.decode("utf-8-sig")
    assert "JournalCode\tJournalLib\tEcritureNum" in fec_text
    assert "fisqora" not in fec_text.lower()

    r_iif = client.get("/api/v1/accounting/export?format=iif&locale=en", headers={"X-Test-User-Id": str(owner.id)})
    assert r_iif.status_code == 200
    iif_text = r_iif.content.decode("utf-8")
    assert "!TRNS\tTRNSID\tTRNSTYPE" in iif_text
    assert "GENERAL JOURNAL" in iif_text
    assert "fisqora" not in iif_text.lower()

    r_json = client.get("/api/v1/accounting/export?format=json&locale=fr&scope=company", headers={"X-Test-User-Id": str(owner.id)})
    assert r_json.status_code == 200
    json_payload = r_json.json()
    assert json_payload["schema_version"] == "avenqo.accounting_pack.v2"
    assert json_payload["company_profile"]["legal_name"] == "Les Entreprises V2Simple Inc."
    assert len(json_payload["transactions"]) == 37
    assert "fisqora" not in r_json.content.decode("utf-8").lower()

    # 6. Pre-v2 legacy "custom" layout preference is automatically upgraded to non-redundant 4 CPA KPIs
    from backend.app.models.accounting import AccountingTenantPolicy
    from sqlalchemy import select as sa_select

    pol = session.scalar(sa_select(AccountingTenantPolicy).where(AccountingTenantPolicy.company_id == company.id))
    assert pol is not None
    pol_extra = dict(pol.extra_config or {})
    pol_extra["kpi_preferences"]["users"][str(owner.id)]["accounting"] = {
        "preset": "custom",
        "enabled_keys": ["imported_sales", "imported_profit", "posted_revenue", "net_profit", "ebitda", "cash_balance"],
        "disabled_keys": [],
        "order": [],
        "layout_version": 1,
    }
    pol.extra_config = pol_extra
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(pol, "extra_config")
    session.commit()

    r_upgraded = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)})
    assert r_upgraded.status_code == 200
    upgraded = r_upgraded.json()
    assert len(upgraded["visible_kpis"]) <= 4
    upg_keys = [c["key"] for c in upgraded["visible_kpis"]]
    # Must prioritize confirmed CPA metrics (posted_revenue, total_expenses, net_profit, taxes_known),
    # never duplicating imported_sales alongside posted_revenue in default mode!
    assert "posted_revenue" in upg_keys
    assert "total_expenses" in upg_keys
    assert "net_profit" in upg_keys
    assert "taxes_known" in upg_keys
    assert "imported_sales" not in upg_keys


def test_universal_timestamp_parsing_and_multi_month_chart_series() -> None:
    from datetime import date
    from backend.app.ai.tools.business.analytics import parse_business_datetime
    from backend.app.services.dynamic_kpi_engine import SemanticDatasetFinancialAnalyzer

    assert parse_business_datetime(date(2016, 11, 8)) == datetime(2016, 11, 8, tzinfo=timezone.utc)
    assert parse_business_datetime("11/8/2016 0:00:00") == datetime(2016, 11, 8, 0, 0)
    assert parse_business_datetime("2016-12-01 14:30:00") == datetime(2016, 12, 1, 14, 30)

    analysis = SemanticDatasetFinancialAnalyzer.analyze_rows(
        dataset_id="ds-canon-ts",
        dataset_name="Store.csv",
        source_format="csv",
        columns=["order_timestamp", "total_amount", "profit"],
        rows=[
            {"order_timestamp": "2016-01-15T10:00:00Z", "total_amount": 100.0, "profit": 20.0},
            {"order_timestamp": "2016-02-20T10:00:00Z", "total_amount": 250.0, "profit": 55.0},
        ],
        company_default_currency="CAD",
        existing_canonical={"order_timestamp": "order_timestamp", "total_amount": "total_amount"},
    )
    assert [pt["period"] for pt in analysis.monthly_series] == ["2016-01", "2016-02"]


def test_excel_invoice_workbook_isolated_from_manual_entries_and_padded_to_present(env):
    import openpyxl
    from sqlalchemy import select
    from backend.app.dependencies.datasets import (
        get_company_dataset_ingestion_service,
        get_data_import_policy,
    )
    from backend.app.services.retail_source_service import RetailSourceService

    session, client, tmp_path = env
    seed = _seed_company(session, tmp_path, "novinv")
    owner: User = seed["owner"]
    company: Company = seed["company"]
    tenant = TenantContext(company_id=company.id, user_id=owner.id)

    # Seed an unrelated permanent company manual ledger entry from August 2026
    session.add(
        AccountingTransaction(
            id=uuid4(),
            company_id=company.id,
            dataset_id=None,
            transaction_date=datetime(2026, 8, 17, tzinfo=timezone.utc),
            transaction_type="revenue",
            entry_kind="journal_entry",
            category="sales",
            description="Honoraires permanents août",
            amount=5000.0,
            tax_amount=0.0,
            currency="CAD",
            status="confirmed",
            is_confirmed=True,
            verification_status="confirmed",
            accounting_status="posted",
            source_module="manual",
        )
    )
    session.commit()

    # Upload an unvalidated November 2026 Excel invoice workbook (like 08-21.11.2026.xlsx from CIM TRANS Inc. for JAF 2000)
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Facture simple"
    ws["A1"] = "CIM TRANS Inc."
    ws["D1"] = "FACTURE"
    ws["A2"] = "Client: JAF 2000"
    ws["A3"] = "Facture #: 8 - 21 November 2026"
    ws["A4"] = "Date: 2026-11-22"
    ws["A6"] = "Description"
    ws["D6"] = "Montant"
    ws["A7"] = "Transport régional novembre"
    ws["D7"] = 12299.28
    ws["C33"] = "Sous-total"
    ws["D33"] = 12299.28
    ws["C34"] = "Total"
    ws["D34"] = 12299.28
    x_buf = BytesIO()
    wb.save(x_buf)

    ing = get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(session),
        dispatcher=None,  # type: ignore[arg-type]
    )
    nov_ds = ing.upload(tenant, "retail", "08-21.11.2026.xlsx", x_buf.getvalue())
    session.commit()
    assert nov_ds is not None

    RetailSourceService(session).select_source(tenant, source_type="dataset", source_id=nov_ds.id)

    r_intel = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)})
    assert r_intel.status_code == 200
    intel = r_intel.json()

    # 1. Shows true extracted November workbook figures (12299.28), NOT August $5,000 manual entry!
    imp = intel["epistemological_tiers"]["imported_financials"]
    assert imp["imported_sales"] == pytest.approx(12299.28)
    assert imp["imported_taxes"] is None  # Untaxed invoice must NOT fabricate 0.00 documented taxes
    vis = {c["key"]: c for c in intel["visible_kpis"]}
    assert "imported_sales" in vis
    assert vis["imported_sales"]["value"] == pytest.approx(12299.28)
    assert "facturé" in vis["imported_sales"]["label_fr"].lower()
    assert "à taxer" in vis["imported_sales"]["label_fr"].lower()
    assert "commandes" not in (vis["imported_sales"].get("sub_value_fr") or "").lower()
    assert "ar_total" not in vis  # Never duplicate identical 12299.28 in adjacent AR card
    assert "taxes_known" not in vis  # Never display fake "Taxes documentées : 0,00 $" on untaxed invoice
    assert "posted_revenue" not in vis

    lib_by_key = {c["key"]: c for c in intel["kpi_library"]}
    assert lib_by_key["taxes_known"]["calculable"] is False
    assert "hors taxes" in lib_by_key["taxes_known"]["unavailable_reason_fr"].lower()

    # 2. Honest proposal state: NEVER claims synced_to_ledger before validation!
    props = intel["epistemological_tiers"]["accounting_proposals"]
    assert props["proposal_sync_status"] == "ready_to_propose"
    assert props["can_generate_from_selected_source"] is True

    # 3. Context-aware chart reflects untaxed billing (NOT "Ventes" / "Revenus & Profit"), starts at 2026-11 & pads to present
    chart = intel["chart"]
    assert chart["context_kind"] == "pretax_billing"
    assert "à taxer" in chart["primary_label_fr"].lower()
    assert "ventes" not in chart["primary_label_fr"].lower()
    assert "revenus & profit" not in chart["title_fr"].lower()
    assert "hors taxes" in (chart.get("tax_status_note_fr") or "").lower()
    series = chart["series"]
    assert len(series) >= 1
    assert series[0]["period"] == "2026-11"
    assert series[0]["primary_value"] == pytest.approx(12299.28)
    assert series[0]["has_activity"] is True
    cur_ym = datetime.now(timezone.utc).strftime("%Y-%m")
    if cur_ym >= "2026-12":
        assert series[-1]["period"] == cur_ym
        assert series[-1]["primary_value"] == 0.0
        assert series[-1]["has_activity"] is False

    # 4. Strict single-source isolation on Grand Livre (/statements, /transactions) & Accountant + Client PDFs:
    # Default scope=selected MUST NEVER leak unrelated company manual entries ($5,000) into 08-21.11.2026.xlsx!
    r_stmt_sel = client.get("/api/v1/accounting/statements", headers={"X-Test-User-Id": str(owner.id)})
    assert r_stmt_sel.status_code == 200
    stmt_sel = r_stmt_sel.json()
    assert stmt_sel["available"] is False
    assert stmt_sel["confirmed_tx_count"] == 0
    assert stmt_sel["company_confirmed_tx_count"] == 1
    dossier = stmt_sel["source_dossier"]
    assert dossier is not None
    assert dossier["issuer_name"] == "CIM TRANS Inc."
    assert dossier["recipient_name"] == "JAF 2000"
    assert dossier["subtotal_amount"] == pytest.approx(12299.28)
    assert dossier["prepared_entries"][0]["debit_account_code"] == "1100"
    assert dossier["prepared_entries"][0]["credit_account_code"] == "4100"

    r_tx_sel = client.get("/api/v1/accounting/transactions", headers={"X-Test-User-Id": str(owner.id)})
    assert r_tx_sel.status_code == 200
    assert all(tx["description"] != "Honoraires permanents août" for tx in r_tx_sel.json())

    # Global company scope remains accessible explicitly via ?scope=company
    r_stmt_co = client.get("/api/v1/accounting/statements?scope=company", headers={"X-Test-User-Id": str(owner.id)})
    assert r_stmt_co.status_code == 200
    assert r_stmt_co.json()["available"] is True
    assert r_stmt_co.json()["income_statement"]["revenue"] == pytest.approx(5000.0)

    # Accountant PDF (scoped) shows CIM TRANS Inc. -> JAF 2000 & 12 299.28 CAD, NEVER leaks 5 000.00 CAD!
    r_pdf = client.get(
        "/api/v1/accounting/export?format=pdf&locale=fr",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_pdf.status_code == 200
    pdf_txt = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(r_pdf.content)).pages)
    assert "08-21.11.2026.xlsx" in pdf_txt
    assert "CIM TRANS Inc." in pdf_txt
    assert "JAF 2000" in pdf_txt
    assert "12 299.28 CAD" in pdf_txt
    assert "5 000.00" not in pdf_txt

    # Client-ready PDF (audience=client) renders clean invoice statement for JAF 2000, zero Fisqora, zero unrelated ledger
    r_cli_pdf = client.get(
        "/api/v1/accounting/export?format=pdf&locale=fr&audience=client",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_cli_pdf.status_code == 200
    cli_txt = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(r_cli_pdf.content)).pages)
    assert "CIM TRANS Inc." in cli_txt
    assert "JAF 2000" in cli_txt
    assert "12 299.28 CAD" in cli_txt
    assert "5 000.00" not in cli_txt
    assert "fisqora" not in cli_txt.lower()

    # 5. Proposing from selected source creates a 2026-11 to_verify entry for 12299.28 (real Nov 2026 economic date)
    r_prop = client.post(
        "/api/v1/accounting/proposals/from-selected-source",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_prop.status_code == 201
    assert r_prop.json()["created_count"] >= 1
    after_prop = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)}).json()
    pending = after_prop["epistemological_tiers"]["accounting_proposals"]["pending_items"]
    assert any(item["date"].startswith("2026-11-") and item["amount"] == pytest.approx(12299.28) for item in pending)


def test_expense_and_bank_statement_and_commercial_sales_context_adaptation(env):
    from backend.app.dependencies.datasets import (
        get_company_dataset_ingestion_service,
        get_data_import_policy,
    )
    from backend.app.services.retail_source_service import RetailSourceService

    session, client, tmp_path = env
    seed = _seed_company(session, tmp_path, "ctxmulti")
    owner: User = seed["owner"]
    company: Company = seed["company"]
    tenant = TenantContext(company_id=company.id, user_id=owner.id)
    ing = get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(session),
        dispatcher=None,  # type: ignore[arg-type]
    )

    # 1) Supplier expenses CSV
    exp_csv = (
        "date,supplier,category,expense_amount,currency\n"
        "2026-10-05,CloudHost Inc,software,1250.00,CAD\n"
        "2026-11-12,Meta Ads,marketing,3400.50,CAD\n"
    ).encode("utf-8")
    ds_exp = ing.upload(tenant, "accounting", "factures_fournisseurs.csv", exp_csv)
    session.commit()
    assert ds_exp is not None
    RetailSourceService(session).select_source(tenant, source_type="dataset", source_id=ds_exp.id)
    intel_exp = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)}).json()
    assert intel_exp["chart"]["context_kind"] == "supplier_expenses"
    assert intel_exp["chart"]["primary_label_fr"] == "Charges & Achats"
    assert "Ventes" not in intel_exp["chart"]["title_fr"]
    assert intel_exp["chart"]["series"][0]["primary_value"] == pytest.approx(1250.0)
    assert intel_exp["chart"]["series"][1]["primary_value"] == pytest.approx(3400.5)

    # 2) Bank statement CSV
    bank_csv = (
        "date,description,debit,credit,balance,currency\n"
        "2026-10-02,Client Stripe Payout,0,9800.00,9800.00,CAD\n"
        "2026-10-18,Loyer Montréal,2200.00,0,7600.00,CAD\n"
    ).encode("utf-8")
    ds_bank = ing.upload(tenant, "accounting", "releve_bancaire_oct.csv", bank_csv)
    session.commit()
    assert ds_bank is not None
    RetailSourceService(session).select_source(tenant, source_type="dataset", source_id=ds_bank.id)
    intel_bank = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)}).json()
    assert intel_bank["chart"]["context_kind"] == "bank_cashflow"
    assert intel_bank["chart"]["primary_label_fr"] == "Encaissements"
    assert intel_bank["chart"]["secondary_label_fr"] == "Décaissements"
    assert intel_bank["chart"]["series"][0]["primary_value"] == pytest.approx(9800.0)
    assert intel_bank["chart"]["series"][0]["secondary_value"] == pytest.approx(2200.0)

    # 3) Commercial sales CSV (Superstore style) preserves retail sales & profit semantics
    retail_csv = (
        "Order ID,Order Date,Customer ID,Product Name,Sales,Profit\n"
        "CA-101,2026-09-10,Cust-1,Laptop Stand,1500.00,320.00\n"
        "CA-102,2026-10-14,Cust-2,Dock Pro,2100.00,480.00\n"
    ).encode("utf-8")
    ds_ret = ing.upload(tenant, "retail", "Superstore-sample.csv", retail_csv)
    session.commit()
    assert ds_ret is not None
    RetailSourceService(session).select_source(tenant, source_type="dataset", source_id=ds_ret.id)
    intel_ret = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)}).json()
    assert intel_ret["chart"]["context_kind"] == "commercial_sales"
    assert intel_ret["chart"]["primary_label_fr"] == "Ventes"
    assert intel_ret["chart"]["secondary_label_fr"] == "Profit"
    vis_ret = {c["key"]: c for c in intel_ret["visible_kpis"]}
    assert vis_ret["imported_sales"]["label_fr"] == "Ventes commerciales importées"


def test_cpa_trial_balance_chart_of_accounts_separation_and_exports(env):
    session, client, tmp_path = env
    seed = _seed_company(session, tmp_path, "cpacoa")
    owner: User = seed["owner"]
    company: Company = seed["company"]
    ModuleEntitlementService(session).activate_module(
        TenantContext(company_id=company.id, user_id=owner.id),
        "hr",
    )

    tx_rows = [
        ("revenue", "sales", "Ventes Stripe", 50000.0, 5000.0, datetime(2026, 9, 10, tzinfo=timezone.utc)),
        ("expense", "cogs", "Achat stock", 12000.0, 1200.0, datetime(2026, 9, 11, tzinfo=timezone.utc)),
        ("expense", "payroll", "Paie équipe", 9500.0, 0.0, datetime(2026, 9, 12, tzinfo=timezone.utc)),
        ("expense", "marketing", "Campagne Google Ads", 4200.0, 420.0, datetime(2026, 9, 13, tzinfo=timezone.utc)),
        ("expense", "software", "Facture AWS", 1650.0, 150.0, datetime(2026, 9, 14, tzinfo=timezone.utc)),
        ("expense", "utilities", "Loyer bureau", 2200.0, 200.0, datetime(2026, 9, 15, tzinfo=timezone.utc)),
    ]
    for ttype, cat, desc, amt, tax, dt in tx_rows:
        session.add(
            AccountingTransaction(
                id=uuid4(),
                company_id=company.id,
                transaction_date=dt,
                transaction_type=ttype,
                entry_kind="journal_entry",
                category=cat,
                description=desc,
                amount=amt,
                tax_amount=tax,
                currency="CAD",
                status="confirmed",
                is_confirmed=True,
                verification_status="confirmed",
                accounting_status="posted",
                source_module="manual",
            )
        )
    session.add(
        AccountingInvoice(
            id=uuid4(),
            company_id=company.id,
            invoice_number="AP-2026-99",
            invoice_type="payable",
            party_name="Fournisseur Logistique Inc.",
            issue_date=datetime(2026, 9, 16, tzinfo=timezone.utc),
            due_date=datetime(2026, 10, 16, tzinfo=timezone.utc),
            tax_amount=0.0,
            total_amount=3000.0,
            paid_amount=0.0,
            currency="CAD",
            status="unpaid",
            is_confirmed=True,
            verification_status="confirmed",
            accounting_status="posted",
            source_module="manual",
        )
    )
    session.commit()

    r_stmt = client.get("/api/v1/accounting/statements?scope=company", headers={"X-Test-User-Id": str(owner.id)})
    assert r_stmt.status_code == 200
    stmt = r_stmt.json()
    assert stmt["available"] is True
    assert stmt["period_start"] == "2026-09-10"
    assert stmt["period_end"] == "2026-09-16"

    tb = stmt["trial_balance"]
    assert tb["is_balanced"] is True
    assert tb["total_debit"] == pytest.approx(tb["total_credit"])

    by_code = {a["account_code"]: a for a in tb["accounts"]}
    # Distinct CPA accounts instead of dumping everything into 6000 Charges — Marketing!
    assert "6000" not in by_code
    assert by_code["5000"]["debit"] == pytest.approx(10800.0)
    assert by_code["6100"]["account_name_fr"] == "Salaires et charges sociales"
    assert by_code["6100"]["debit"] == pytest.approx(9500.0)
    assert by_code["6200"]["account_name_fr"] == "Marketing et publicité"
    assert by_code["6200"]["debit"] == pytest.approx(3780.0)
    assert by_code["6300"]["account_name_fr"] == "Logiciels, cloud et TI"
    assert by_code["6300"]["debit"] == pytest.approx(1500.0)
    assert by_code["6400"]["account_name_fr"] == "Loyer, bureaux et services publics"
    assert by_code["6400"]["debit"] == pytest.approx(2000.0)
    assert by_code["6800"]["account_name_fr"] == "Charges facturées fournisseurs (AP)"
    assert by_code["6800"]["debit"] == pytest.approx(3000.0)

    # Itemized Income Statement & Balance Sheet breakdowns match
    inc = stmt["income_statement"]
    exp_codes = [e["account_code"] for e in inc["expense_breakdown"]]
    assert exp_codes == ["6100", "6200", "6300", "6400", "6800"]
    assert stmt["balance_sheet"]["is_balanced"] is True
    assert len(stmt["balance_sheet"]["asset_breakdown"]) >= 2
    assert len(stmt["balance_sheet"]["liability_breakdown"]) >= 2

    # FEC & IIF match exact same separated account codes
    fec_txt = client.get("/api/v1/accounting/export?format=fec&locale=fr&scope=company", headers={"X-Test-User-Id": str(owner.id)}).content.decode("utf-8-sig")
    assert "\t6100\tSalaires et charges sociales\t" in fec_txt
    assert "\t6200\tMarketing et publicite\t" in fec_txt or "\t6200\tMarketing et publicité\t" in fec_txt
    assert "\t6800\tCharges facturees fournisseurs (AP)\t" in fec_txt
    iif_txt = client.get("/api/v1/accounting/export?format=iif&locale=en&scope=company", headers={"X-Test-User-Id": str(owner.id)}).content.decode("utf-8")
    assert "\t6100 Payroll & Benefits\t" in iif_txt
    assert "\t6800 Billed Supplier Expenses (AP)\t" in iif_txt


def test_pr157_no_duplicate_revenue_kpi_and_bulk_csv_hides_client_pdf(env) -> None:
    """Multi-customer commercial CSV suppresses Client PDF (`can_export_client_pdf=False`)
    and hides duplicate `imported_sales` card when `posted_revenue` already equals it."""
    from backend.app.dependencies.datasets import (
        get_company_dataset_ingestion_service,
        get_data_import_policy,
    )
    from backend.app.services.retail_source_service import RetailSourceService

    session, client, tmp_path = env
    seed = _seed_company(session, tmp_path, "dupcheck")
    owner: User = seed["owner"]
    company: Company = seed["company"]
    tenant = TenantContext(company_id=company.id, user_id=owner.id)
    ing = get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(session),
        dispatcher=None,  # type: ignore[arg-type]
    )
    csv_bytes = (
        "Order ID,Order Date,Customer Name,Category,Sales,Profit\n"
        "ORD-1,2026-10-01,Alice Martin,Furniture,1000.00,150.00\n"
        "ORD-2,2026-11-05,Bob Tremblay,Office,1500.00,225.00\n"
    ).encode("utf-8")
    ds = ing.upload(tenant, "retail", "Superstore-dup.csv", csv_bytes)
    session.commit()
    assert ds is not None

    session.add(
        AccountingTransaction(
            id=uuid4(),
            company_id=company.id,
            dataset_id=ds.id,
            transaction_date=datetime(2026, 11, 5, tzinfo=timezone.utc),
            transaction_type="revenue",
            entry_kind="journal_entry",
            category="sales",
            description="Ventes confirmées Superstore-dup.csv",
            amount=2500.0,
            tax_amount=0.0,
            currency="CAD",
            status="posted",
            is_confirmed=True,
            verification_status="confirmed",
            accounting_status="posted",
            source_module="dataset_import",
        )
    )
    session.commit()

    RetailSourceService(session).select_source(
        tenant,
        source_type="dataset",
        source_id=ds.id,
    )

    r_intel = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)})
    assert r_intel.status_code == 200
    vis_keys = [c["key"] for c in r_intel.json()["visible_kpis"]]
    assert "posted_revenue" in vis_keys
    assert "imported_sales" not in vis_keys

    r_stmt = client.get("/api/v1/accounting/statements", headers={"X-Test-User-Id": str(owner.id)})
    assert r_stmt.status_code == 200
    assert r_stmt.json()["source_dossier"]["can_export_client_pdf"] is False


def test_pr157_multi_entry_proposals_and_export_connection_release(env, monkeypatch) -> None:
    """Dataset with Sales, COGS, Expenses & Taxes proposes all streams + preserves taxes,
    and AccountingExportService releases Postgres transactions before parsing files."""
    import openpyxl
    from sqlalchemy import select
    from backend.app.dependencies.datasets import (
        get_company_dataset_ingestion_service,
        get_data_import_policy,
    )
    from backend.app.services import accounting_export_service as exp_mod
    from backend.app.services.retail_source_service import RetailSourceService

    session, client, tmp_path = env
    seed = _seed_company(session, tmp_path, "multistream")
    owner: User = seed["owner"]
    company: Company = seed["company"]
    tenant = TenantContext(company_id=company.id, user_id=owner.id)
    ing = get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(session),
        dispatcher=None,  # type: ignore[arg-type]
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["Date", "Description", "Sales", "COGS", "Expenses", "Tax", "Currency"])
    ws.append(["2026-10-15", "Lot Oct", 10000.0, 4000.0, 2500.0, 1497.5, "CAD"])
    ws.append(["2026-11-15", "Lot Nov", 12000.0, 4800.0, 3000.0, 1797.0, "CAD"])
    buf = BytesIO()
    wb.save(buf)

    ds = ing.upload(tenant, "retail", "Journal_PME.xlsx", buf.getvalue())
    session.commit()
    assert ds is not None

    RetailSourceService(session).select_source(
        tenant,
        source_type="dataset",
        source_id=ds.id,
    )
    r_prop = client.post(
        "/api/v1/accounting/proposals/from-selected-source",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_prop.status_code == 201
    # auto-proposals on upload + endpoint idempotency -> ensure all 3 streams exist in DB
    txs = session.scalars(
        select(AccountingTransaction).where(AccountingTransaction.company_id == company.id)
    ).all()
    streams = {t.category for t in txs}
    assert {"sales", "cogs", "other"}.issubset(streams)
    assert sum(float(t.tax_amount or 0) for t in txs) == pytest.approx(3294.5)

    release_calls: list[bool] = []
    monkeypatch.setattr(exp_mod, "supports_rls", lambda _db: True)
    monkeypatch.setattr(exp_mod, "release_tenant_connection", lambda _db: release_calls.append(True))

    # Multi-stream tabular workbook is not a single-customer invoice -> Client PDF must be rejected (400)
    r_cli = client.get(
        "/api/v1/accounting/export?format=pdf&audience=client&locale=fr",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_cli.status_code == 400

    # Accountant PDF succeeds (200) and triggers DB connection releases around disk I/O + rendering
    r_acc = client.get(
        "/api/v1/accounting/export?format=pdf&audience=accountant&locale=fr",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_acc.status_code == 200 and r_acc.content.startswith(b"%PDF")
    assert len(release_calls) >= 3

    # Approve all proposed entries and verify General Ledger posts exact pretax HT revenue/COGS/expenses + exact taxes
    for tx in txs:
        r_rev = client.post(
            f"/api/v1/accounting/transactions/{tx.id}/review",
            json={"action": "approve"},
            headers={"X-Test-User-Id": str(owner.id)},
        )
        assert r_rev.status_code == 200

    r_stmt = client.get(
        "/api/v1/accounting/statements",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_stmt.status_code == 200
    stmt = r_stmt.json()
    assert stmt["trial_balance"]["is_balanced"] is True
    assert stmt["income_statement"]["revenue"] == pytest.approx(22000.0)
    assert stmt["income_statement"]["cogs"] == pytest.approx(8800.0)
    assert stmt["income_statement"]["operating_expenses"] == pytest.approx(5500.0)
    assert stmt["taxes_summary"]["collected_payable"] == pytest.approx(3294.5)


def test_pr157_copilot_edge_cases_payroll_tax_slices_multi_customer_and_custom_kpis(env) -> None:
    """Verify payroll category preservation, non-skewed skipped-month tax slices,
    multi-customer client PDF guard, and custom KPI layout preservation."""
    import openpyxl
    from sqlalchemy import delete, select
    from backend.app.dependencies.datasets import (
        get_company_dataset_ingestion_service,
        get_data_import_policy,
    )
    from backend.app.services.dynamic_kpi_engine import KPIPreferencesService
    from backend.app.services.retail_source_service import RetailSourceService

    session, client, tmp_path = env
    seed = _seed_company(session, tmp_path, "copilot_edges")
    owner: User = seed["owner"]
    company: Company = seed["company"]
    tenant = TenantContext(company_id=company.id, user_id=owner.id)
    ing = get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(session),
        dispatcher=None,  # type: ignore[arg-type]
    )

    # 1) Payroll dataset generates proposals with category='payroll' (preserving RBAC filtering)
    payroll_csv = (
        "date,employee,expense_amount,currency\n"
        "2026-11-01,Alice,4500.00,CAD\n"
        "2026-11-15,Bob,5000.00,CAD\n"
    ).encode("utf-8")
    ds_pay = ing.upload(tenant, "accounting", "registre_paie_nov.csv", payroll_csv)
    session.commit()
    assert ds_pay is not None
    RetailSourceService(session).select_source(tenant, source_type="dataset", source_id=ds_pay.id)
    r_pay_prop = client.post(
        "/api/v1/accounting/proposals/from-selected-source",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_pay_prop.status_code == 201
    pay_txs = session.scalars(
        select(AccountingTransaction).where(
            AccountingTransaction.company_id == company.id,
            AccountingTransaction.dataset_id == ds_pay.id,
        )
    ).all()
    assert len(pay_txs) == 1
    assert pay_txs[0].category == "payroll"

    # 2) Skipping an already-created month never dumps that month's tax onto the remaining month
    wb_tax = openpyxl.Workbook()
    ws_tax = wb_tax.active
    assert ws_tax is not None
    ws_tax.append(["Date", "Description", "Sales", "Tax", "Currency"])
    ws_tax.append(["2026-09-10", "Facture Sept", 1000.0, 149.75, "CAD"])
    ws_tax.append(["2026-10-10", "Facture Oct", 2000.0, 299.50, "CAD"])
    buf_tax = BytesIO()
    wb_tax.save(buf_tax)
    ds_tax = ing.upload(tenant, "accounting", "ventes_mensuelles_taxes.xlsx", buf_tax.getvalue())
    session.commit()
    assert ds_tax is not None
    RetailSourceService(session).select_source(tenant, source_type="dataset", source_id=ds_tax.id)
    r_tax_prop1 = client.post(
        "/api/v1/accounting/proposals/from-selected-source",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_tax_prop1.status_code == 201

    oct_key = f"dataset-proposal:{ds_tax.id}:sales:2026-10"
    oct_row = session.scalar(
        select(AccountingTransaction).where(
            AccountingTransaction.company_id == company.id,
            AccountingTransaction.idempotency_key == oct_key,
        )
    )
    assert oct_row is not None
    expected_oct_tax = float(oct_row.tax_amount)
    expected_oct_amt = float(oct_row.amount)
    session.execute(
        delete(AccountingTransaction).where(
            AccountingTransaction.company_id == company.id,
            AccountingTransaction.idempotency_key == oct_key,
        )
    )
    session.commit()

    r_reprop = client.post(
        "/api/v1/accounting/proposals/from-selected-source",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_reprop.status_code == 201
    recreated_oct = session.scalar(
        select(AccountingTransaction).where(
            AccountingTransaction.company_id == company.id,
            AccountingTransaction.idempotency_key == oct_key,
        )
    )
    assert recreated_oct is not None
    assert float(recreated_oct.tax_amount) == pytest.approx(expected_oct_tax)
    assert float(recreated_oct.amount) == pytest.approx(expected_oct_amt)

    # 3) Multi-customer invoice workbook (Alice + Bob) hides Client PDF and returns 400 on audience=client
    wb_mc = openpyxl.Workbook()
    ws1 = wb_mc.active
    assert ws1 is not None
    ws1.title = "Facture_1"
    ws1.append(["Produits Ero Inc.", None, None, "FACTURE"])
    ws1.append(["Client: Alice Inc."])
    ws1.append(["Facture #: INV-001"])
    ws1.append(["Date: 2026-11-10"])
    ws1.append(["Description", "Qté", "Prix unitaire", "Montant"])
    ws1.append(["Service Conseil", 1, 1000.0, 1000.0])
    ws1.append([None, None, "Sous-total", 1000.0])
    ws1.append([None, None, "TPS (5%)", 50.0])
    ws1.append([None, None, "TVQ (9.975%)", 99.75])
    ws1.append([None, None, "Total (CAD)", 1149.75])

    ws2 = wb_mc.create_sheet("Facture_2")
    ws2.append(["Produits Ero Inc.", None, None, "FACTURE"])
    ws2.append(["Client: Bob Ltée"])
    ws2.append(["Facture #: INV-002"])
    ws2.append(["Date: 2026-11-12"])
    ws2.append(["Description", "Qté", "Prix unitaire", "Montant"])
    ws2.append(["Support Mensuel", 1, 2000.0, 2000.0])
    ws2.append([None, None, "Sous-total", 2000.0])
    ws2.append([None, None, "TPS (5%)", 100.0])
    ws2.append([None, None, "TVQ (9.975%)", 199.50])
    ws2.append([None, None, "Total (CAD)", 2299.50])
    buf_mc = BytesIO()
    wb_mc.save(buf_mc)

    ds_mc = ing.upload(tenant, "accounting", "factures_multi_clients.xlsx", buf_mc.getvalue())
    session.commit()
    assert ds_mc is not None
    RetailSourceService(session).select_source(tenant, source_type="dataset", source_id=ds_mc.id)
    r_stmt_mc = client.get("/api/v1/accounting/statements", headers={"X-Test-User-Id": str(owner.id)})
    assert r_stmt_mc.status_code == 200
    assert r_stmt_mc.json()["source_dossier"]["can_export_client_pdf"] is False
    r_cli_mc = client.get(
        "/api/v1/accounting/export?format=pdf&audience=client&locale=fr",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_cli_mc.status_code == 400

    # 4) Custom KPI layout enabling imported_sales & disabling posted_revenue preserves imported_sales
    session.add(
        AccountingTransaction(
            id=uuid4(),
            company_id=company.id,
            dataset_id=ds_mc.id,
            transaction_date=datetime(2026, 11, 12, tzinfo=timezone.utc),
            transaction_type="revenue",
            entry_kind="journal_entry",
            category="sales",
            description="Factures confirmées",
            amount=3000.0,
            tax_amount=0.0,
            currency="CAD",
            status="posted",
            is_confirmed=True,
            verification_status="confirmed",
            accounting_status="posted",
            source_module="dataset_import",
        )
    )
    session.commit()
    KPIPreferencesService(session).save_preferences(
        company.id,
        owner.id,
        "accounting",
        preset="custom",
        enabled_keys=["imported_sales"],
        disabled_keys=["posted_revenue"],
        order=["imported_sales"],
    )
    session.commit()
    r_custom = client.get("/api/v1/accounting/intelligence", headers={"X-Test-User-Id": str(owner.id)})
    assert r_custom.status_code == 200
    custom_vis = {c["key"]: c for c in r_custom.json()["visible_kpis"]}
    assert "imported_sales" in custom_vis
    assert custom_vis["imported_sales"]["value"] == pytest.approx(3000.0)
    assert "posted_revenue" not in custom_vis


def test_export_single_parse_per_request_and_tenant_isolated_cache(env, monkeypatch) -> None:
    """Exporting after uploading parses a dataset at most once (instead of 3x),
    reuses the short-lived cache for subsequent export formats, and isolates cache entries by tenant."""
    from backend.app.dependencies.datasets import (
        get_company_dataset_ingestion_service,
        get_data_import_policy,
    )
    from backend.app.services import dynamic_kpi_engine as dke_mod
    from backend.app.services import universal_data_intelligence as udi_mod
    from backend.app.services.retail_source_service import RetailSourceService

    with udi_mod._DATASET_ANALYSIS_CACHE_LOCK:
        udi_mod._DATASET_ANALYSIS_CACHE.clear()

    session, client, tmp_path = env
    seed_a = _seed_company(session, tmp_path, "cache_a")
    seed_b = _seed_company(session, tmp_path, "cache_b")
    owner_a: User = seed_a["owner"]
    company_a: Company = seed_a["company"]
    owner_b: User = seed_b["owner"]
    company_b: Company = seed_b["company"]

    tenant_a = TenantContext(company_id=company_a.id, user_id=owner_a.id)
    tenant_b = TenantContext(company_id=company_b.id, user_id=owner_b.id)
    ing = get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(session),
        dispatcher=None,  # type: ignore[arg-type]
    )

    csv_a = (
        "Order ID,Order Date,Customer Name,Category,Sales,Profit,Currency\n"
        "ORD-A1,2026-10-01,Client A,Sales,1200.00,300.00,CAD\n"
        "ORD-A2,2026-11-01,Client A2,Sales,800.00,200.00,CAD\n"
    ).encode("utf-8")
    csv_b = (
        "Order ID,Order Date,Customer Name,Category,Sales,Profit,Currency\n"
        "ORD-B1,2026-11-05,Client B,Sales,5500.00,1100.00,CAD\n"
    ).encode("utf-8")

    # Note: ing.upload may trigger auto-proposals via hook on upload; clear cache cleanly after upload
    ds_a = ing.upload(tenant_a, "retail", "cache_sales.csv", csv_a)
    ds_b = ing.upload(tenant_b, "retail", "cache_sales.csv", csv_b)
    session.commit()
    assert ds_a is not None and ds_b is not None

    RetailSourceService(session).select_source(tenant_a, source_type="dataset", source_id=ds_a.id)
    RetailSourceService(session).select_source(tenant_b, source_type="dataset", source_id=ds_b.id)

    with udi_mod._DATASET_ANALYSIS_CACHE_LOCK:
        udi_mod._DATASET_ANALYSIS_CACHE.clear()

    parse_calls: list[str] = []
    orig_analyze_rows = dke_mod.SemanticDatasetFinancialAnalyzer.analyze_rows

    def _counting_analyze_rows(*args, **kwargs):
        parse_calls.append(str(kwargs.get("dataset_id") or (args[0] if args else "")))
        return orig_analyze_rows(*args, **kwargs)

    monkeypatch.setattr(dke_mod.SemanticDatasetFinancialAnalyzer, "analyze_rows", _counting_analyze_rows)

    # First export on Company A parses Dataset A at most once (NOT 3 times!)
    r_pdf = client.get(
        "/api/v1/accounting/export?format=pdf&locale=fr",
        headers={"X-Test-User-Id": str(owner_a.id)},
    )
    assert r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF")
    assert parse_calls == [str(ds_a.id)]

    # Subsequent export format on Company A hits cache (0 additional parses)
    r_xlsx = client.get(
        "/api/v1/accounting/export?format=xlsx&locale=fr",
        headers={"X-Test-User-Id": str(owner_a.id)},
    )
    assert r_xlsx.status_code == 200
    assert parse_calls == [str(ds_a.id)]

    # Company B never shares Company A's cached analysis even with the same filename
    r_b_intel = client.get(
        "/api/v1/accounting/intelligence",
        headers={"X-Test-User-Id": str(owner_b.id)},
    )
    assert r_b_intel.status_code == 200
    assert r_b_intel.json()["epistemological_tiers"]["imported_financials"]["imported_sales"] == pytest.approx(5500.0)
    assert parse_calls == [str(ds_a.id), str(ds_b.id)]


def test_summary_footer_detection_speed_and_single_flight_dedup(monkeypatch) -> None:
    """is_summary_footer_row stays accurate on all footer variants while filtering 9,994x21 Superstore rows
    in <1.5s, and concurrent analyze_dataset calls share a single parse via single-flight coalescing."""
    import threading
    import time
    from types import SimpleNamespace
    from uuid import uuid4

    from backend.app.dependencies import datasets as datasets_deps
    from backend.app.services import universal_data_intelligence as udi_mod

    # 1. Accuracy assertions across footer variants & normal data rows
    for footer_label in (
        "Total",
        "Sous-total",
        "TPS",
        "TVQ",
        "Montant dû",
        "Solde à payer",
        "Grand Total",
        "Total général",
    ):
        assert udi_mod.is_summary_footer_row(
            {"Order Date": "", "Product Name": footer_label, "Sales": "1250.00"},
            primary_id_cols=("Order Date",),
        )

    assert not udi_mod.is_summary_footer_row(
        {"Order Date": "2026-11-15", "Product Name": "Xerox Total Paper", "Sales": "125.00"},
        primary_id_cols=("Order Date",),
    )
    assert not udi_mod.is_summary_footer_row(
        {"Order Date": "2026-11-15", "Product Name": "Total", "Sales": "99.00"},
        primary_id_cols=("Order Date",),
    )

    # 2. Speed guard on 9,994 x 21 Superstore-shaped rows
    superstore_rows = [
        {
            "Row ID": str(i),
            "Order ID": f"CA-2016-{100000 + (i // 2)}",
            "Order Date": f"{(i % 12) + 1}/{(i % 28) + 1}/{2014 + (i % 4)}",
            "Ship Date": f"{(i % 12) + 1}/{(i % 28) + 1}/{2014 + (i % 4)}",
            "Ship Mode": "Second Class",
            "Customer ID": f"CG-{10000 + (i % 793)}",
            "Customer Name": f"Customer {i % 793}",
            "Segment": "Consumer",
            "Country": "United States",
            "City": "Henderson",
            "State": "Kentucky",
            "Postal Code": "42420",
            "Region": "South",
            "Product ID": f"FUR-BO-{10000000 + (i % 1800)}",
            "Category": "Office Supplies",
            "Sub-Category": "Paper",
            "Product Name": f"Xerox Total Solution {i % 1800}",
            "Sales": "125.40",
            "Quantity": "2",
            "Discount": "0.1",
            "Profit": "15.20",
        }
        for i in range(1, 9995)
    ]
    t0 = time.perf_counter()
    kept = [
        r
        for r in superstore_rows
        if not udi_mod.is_summary_footer_row(r, primary_id_cols=("Order Date", "Order ID"))
    ]
    elapsed = time.perf_counter() - t0
    assert len(kept) == 9994
    assert elapsed < 1.5, f"is_summary_footer_row too slow on 9,994x21 rows: {elapsed:.2f}s"

    # 3. Single-flight deduplication under concurrent analyze_dataset calls
    with udi_mod._DATASET_ANALYSIS_CACHE_LOCK:
        udi_mod._DATASET_ANALYSIS_CACHE.clear()
        udi_mod._DATASET_ANALYSIS_INFLIGHT.clear()

    read_calls = 0
    read_lock = threading.Lock()
    entered_read = threading.Event()

    class _FakeIngestion:
        def get_cleaned_rows(self, _tenant, _ds_id, **_kwargs):
            nonlocal read_calls
            with read_lock:
                read_calls += 1
            entered_read.set()
            time.sleep(0.08)
            return (
                {"Order Date": "2026-11-01", "Order ID": "ORD-1", "Sales": "500.00", "Currency": "CAD"},
            )

    monkeypatch.setattr(datasets_deps, "get_company_dataset_ingestion_service", lambda **_kw: _FakeIngestion())
    monkeypatch.setattr(datasets_deps, "get_data_import_policy", lambda _db: None)

    ds_stub = SimpleNamespace(
        id=uuid4(),
        name="concurrent_sales.csv",
        type="csv",
        uploaded_at=None,
        updated_at=None,
        rows_count=1,
        profile=None,
        mapping=None,
        versions=[SimpleNamespace(version_number=1, is_current=True)],
    )
    tenant = TenantContext(company_id=uuid4(), user_id=uuid4())

    results: list[Any] = []
    errors: list[BaseException] = []

    def _worker(wait_first: bool) -> None:
        try:
            if wait_first:
                assert entered_read.wait(timeout=2.0)
            res = udi_mod.UniversalDataIntelligenceEngine(None).analyze_dataset(  # type: ignore[arg-type]
                tenant,
                ds_stub,  # type: ignore[arg-type]
                company_currency="CAD",
            )
            results.append(res)
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    t1 = threading.Thread(target=_worker, args=(False,))
    t2 = threading.Thread(target=_worker, args=(True,))
    t1.start()
    t2.start()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)

    assert not errors
    assert len(results) == 2
    assert read_calls == 1
    assert float(results[0].sales_total) == pytest.approx(500.0)
    assert float(results[1].sales_total) == pytest.approx(500.0)


def test_sales_only_accountant_pdf_eliminates_duplicate_totals_and_includes_breakdown(env) -> None:
    """For a confirmed sales-only multi-category source (like Superstore-utf8.csv), the accountant PDF must
    eliminate duplicate KPI cards / zero-COGS rows / TOTAL wrap, include category + year analytical breakdowns,
    and never leak unrelated branding."""
    from io import BytesIO
    from pypdf import PdfReader

    from backend.app.dependencies.datasets import (
        get_company_dataset_ingestion_service,
        get_data_import_policy,
    )
    from backend.app.services.retail_source_service import RetailSourceService

    session, client, tmp_path = env
    seed = _seed_company(session, tmp_path, "pdf_dedup")
    owner: User = seed["owner"]
    company: Company = seed["company"]
    tenant = TenantContext(company_id=company.id, user_id=owner.id)
    ing = get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(session),
        dispatcher=None,  # type: ignore[arg-type]
    )

    csv_bytes = (
        "Order ID,Order Date,Customer Name,Category,Sales,Profit,Quantity,Currency\n"
        "ORD-1,2024-03-10,Client A,Furniture,1500.00,300.00,2,CAD\n"
        "ORD-2,2024-09-18,Client B,Office Supplies,2500.00,500.00,3,CAD\n"
        "ORD-3,2025-05-22,Client C,Technology,6000.00,1200.00,4,CAD\n"
    ).encode("utf-8")
    ds = ing.upload(tenant, "retail", "superstore_sample.csv", csv_bytes)
    session.commit()
    assert ds is not None

    RetailSourceService(session).select_source(tenant, source_type="dataset", source_id=ds.id)

    r_prop = client.post(
        "/api/v1/accounting/proposals/from-selected-source",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_prop.status_code == 201
    r_txs = client.get("/api/v1/accounting/transactions?limit=20", headers={"X-Test-User-Id": str(owner.id)})
    assert r_txs.status_code == 200
    for tx in r_txs.json():
        if not tx.get("is_confirmed"):
            r_rev = client.post(
                f"/api/v1/accounting/transactions/{tx['id']}/review",
                json={"action": "approve"},
                headers={"X-Test-User-Id": str(owner.id)},
            )
            assert r_rev.status_code == 200

    r_pdf = client.get(
        "/api/v1/accounting/export?format=pdf&locale=fr",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF")
    reader = PdfReader(BytesIO(r_pdf.content))
    pdf_txt = "\n".join(p.extract_text() or "" for p in reader.pages)

    # 1. Total amount (10 000.00 CAD) appears only where structurally distinct:
    # 1x Synthèse, 4x Balance de vérification (Debit/Credit + Total Debit/Total Credit), 1x État des résultats, 1x Journal (<= 7x, not 12+)
    assert pdf_txt.count("10 000.00 CAD") <= 7

    # 2. Zero duplicate / empty-zero P&L or Bilan filler rows on sales-only source
    assert "Marge brute" not in pdf_txt
    assert "Coût des marchandises vendues" not in pdf_txt
    assert "Total Passifs confirmés" not in pdf_txt
    assert "TOTAL ÉQ" not in pdf_txt
    assert "Volume analysé" in pdf_txt
    assert "Taxes documentées" in pdf_txt

    # 3. Real source analytical breakdowns present
    assert "Ventilation analytique de la source" in pdf_txt
    assert "Furniture" in pdf_txt
    assert "Office Supplies" in pdf_txt
    assert "Technology" in pdf_txt
    assert "2024" in pdf_txt and "2025" in pdf_txt
    assert "fisqora" not in pdf_txt.lower()
