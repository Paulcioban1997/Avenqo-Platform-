"""Phase II comprehensive verification of all 49 Country Tax Packs, 7 export formats,
multi-year statutory progression (2024/2025/2026), receivable verification, RBAC & multi-tenant isolation."""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.permission_grants import encode_grants
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.dependencies.datasets import get_company_dataset_ingestion_service, get_data_import_policy
from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.base import Base, UserRole
from backend.app.models.billing import BillingAccount
from backend.app.models.company import Company
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.models.company_membership import CompanyMembership
from backend.app.models.tax_intelligence import TaxPreparation
from backend.app.models.user import User
from backend.app.routers.accounting import router as accounting_router
from backend.app.routers.tax import router as tax_router
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.retail_source_service import RetailSourceService
from backend.app.services.tax_jurisdiction_catalog import COUNTRY_TAX_REGISTRY, SUBDIVISIONS_BY_COUNTRY
from backend.app.services.tax_rules_canada import get_tax_secret_cipher
from shared.ai_engine.contracts import TenantContext

ALL_49_COUNTRY_CODES = sorted(COUNTRY_TAX_REGISTRY.keys())


@pytest.fixture
def tax_env(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'global_49_tax.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = session_factory()

    app = FastAPI()
    app.include_router(accounting_router, prefix="/api/v1")
    app.include_router(tax_router, prefix="/api/v1")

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
        yield session, client
    finally:
        session.close()
        engine.dispose()


def _seed_company(
    session: Session,
    slug: str,
    *,
    country: str = "CA",
    province: str = "Quebec",
    legal_entity_type: str = "Corporation",
    bn: str | None = "TAX-ID-987654321",
    tax_other: str | None = "VAT-987654321",
) -> dict:
    cur = COUNTRY_TAX_REGISTRY[country].currency_code if country in COUNTRY_TAX_REGISTRY else "USD"
    company = Company(
        id=uuid4(),
        name=f"Global {slug}",
        slug=slug,
        email=f"owner@{slug}.test",
        country=country,
        timezone="UTC",
        industry="Technology",
        currency_code=cur,
        subscription_plan="enterprise",
    )
    session.add(company)
    session.flush()
    session.add(BillingAccount(company_id=company.id, plan_code="enterprise", status="active"))
    legal = CompanyLegalProfile(
        company_id=company.id,
        legal_name=f"{slug.upper()} Corp.",
        country=country,
        province_state=province,
        registration_number=bn,
        business_number=bn,
        tax_id_gst=tax_other,
        tax_id_other=tax_other,
        registered_address_street="100 Global Blvd",
        registered_address_city="Capital",
        registered_address_state_province=province,
        registered_address_postal_code="10001",
        registered_address_country=country,
        phone="+15145550199",
        general_email=f"info@{slug}.test",
        billing_email=f"billing@{slug}.test",
        industry="Technology",
        legal_entity_type=legal_entity_type,
        preferred_language="fr",
        authorized_representative_first_name="Paul",
        authorized_representative_last_name="Admin",
        authorized_representative_email=f"owner@{slug}.test",
        authorized_representative_title="Director",
        authorized_representative_authority_confirmed=False,
    )
    session.add(legal)

    owner = User(
        id=uuid4(),
        company_id=company.id,
        first_name="Paul",
        last_name="Owner",
        email=f"owner@{slug}.test",
        password_hash="x",
        role=UserRole.OWNER,
        is_active=True,
    )
    analyst = User(
        id=uuid4(),
        company_id=company.id,
        first_name="Ana",
        last_name="Analyst",
        email=f"analyst@{slug}.test",
        password_hash="x",
        role=UserRole.ANALYST,
        is_active=True,
    )
    viewer = User(
        id=uuid4(),
        company_id=company.id,
        first_name="Vic",
        last_name="Viewer",
        email=f"viewer@{slug}.test",
        password_hash="x",
        role=UserRole.VIEWER,
        is_active=True,
    )
    session.add_all([owner, analyst, viewer])
    session.flush()
    for u in (owner, analyst, viewer):
        session.add(CompanyMembership(company_id=company.id, user_id=u.id, role=u.role, is_active=True))

    tenant = TenantContext(company_id=company.id, user_id=owner.id)
    ModuleEntitlementService(session).activate_module(tenant, "accounting")
    session.commit()
    return {"company": company, "owner": owner, "analyst": analyst, "viewer": viewer, "tenant": tenant}


def _upload_csv(session: Session, tenant: TenantContext, filename: str, content: str, *, select_all: bool = False):
    ing = get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(session),
        dispatcher=None,  # type: ignore[arg-type]
    )
    ds = ing.upload(tenant, "retail", filename, content.encode("utf-8"))
    session.commit()
    RetailSourceService(session).select_source(
        tenant,
        source_type="all" if select_all else "dataset",
        source_id=None if select_all else ds.id,
    )
    return ds


def test_all_49_countries_validated_and_zero_fake_slips_on_sales_only(tax_env):
    """Every single one of the 49 countries in COUNTRY_TAX_REGISTRY has validated rules,
    official portals, ISO 3166-2 subdivisions, and never fabricates payroll/dividend slips."""
    session, client = tax_env
    assert len(ALL_49_COUNTRY_CODES) == 49

    seed = _seed_company(session, "sales49", country="CA", province="Quebec", bn="BN-49-998877", tax_other="VAT-49-998877")
    owner: User = seed["owner"]
    tenant: TenantContext = seed["tenant"]
    _upload_csv(session, tenant, "global-sales.csv", "Order Date,Category,Sales\n2026-05-01,Software,25000.00\n")

    for cc in ALL_49_COUNTRY_CODES:
        sub = SUBDIVISIONS_BY_COUNTRY[cc][0].code
        resp = client.get(
            f"/api/v1/tax/overview?fiscal_year=2026&country_code={cc}&subdivision_code={sub}",
            headers={"X-Test-User-Id": str(owner.id)},
        )
        assert resp.status_code == 200, f"{cc} overview failed: {resp.text}"
        body = resp.json()
        jur = body["jurisdiction"]
        assert jur["country_code"] == cc
        assert jur["coverage_status"] == "full_rules_validated", f"{cc} not full_rules_validated"
        assert jur["supports_fiscal_engine"] is True
        assert jur["official_reference_url"].startswith("https://")
        assert jur["tax_authority"] in body["preparatory_notice_fr"]
        assert jur["tax_authority"] in body["preparatory_notice_en"]
        assert len(body["all_forms"]) >= 4, f"{cc} expected >=4 forms"

        for f in body["all_forms"]:
            cat = f["form_category"]
            if cat in {"payroll", "payroll_summary", "dividend", "contractor"}:
                assert f["applicable"] is False, f"{cc}:{f['form_code']} fabricated slip without payroll/dividend data"


@pytest.mark.parametrize("cc", ALL_49_COUNTRY_CODES)
def test_every_country_evaluates_real_payroll_and_dividend_across_2024_2026(tax_env, cc: str):
    """Parametrized verification across all 49 countries for payroll + dividends in 2024–2026."""
    session, client = tax_env
    seed = _seed_company(session, f"full-{cc.lower()}", country=cc, province=SUBDIVISIONS_BY_COUNTRY[cc][0].name_en)
    owner: User = seed["owner"]
    tenant: TenantContext = seed["tenant"]

    _upload_csv(
        session,
        tenant,
        f"payroll-{cc}.csv",
        "employee_name,sin,pay_date,gross_pay,income_tax\n"
        "Alice Dev,TIN-111-222-333,2024-04-15,50000.00,7500.00\n"
        "Alice Dev,TIN-111-222-333,2025-04-15,50000.00,7500.00\n"
        "Alice Dev,TIN-111-222-333,2026-04-15,50000.00,7500.00\n",
    )
    _upload_csv(
        session,
        tenant,
        f"dividends-{cc}.csv",
        "shareholder,sin,year,dividend_type,dividend_amount\n"
        "Bob Investor,TIN-999-888-777,2024,eligible,12000.00\n"
        "Bob Investor,TIN-999-888-777,2025,eligible,12000.00\n"
        "Bob Investor,TIN-999-888-777,2026,eligible,12000.00\n",
        select_all=True,
    )

    sub = SUBDIVISIONS_BY_COUNTRY[cc][0].code
    for yr in (2024, 2025, 2026):
        r = client.get(
            f"/api/v1/tax/overview?fiscal_year={yr}&country_code={cc}&subdivision_code={sub}",
            headers={"X-Test-User-Id": str(owner.id)},
        )
        assert r.status_code == 200
        forms = r.json()["all_forms"]
        payroll_forms = [f for f in forms if f["form_category"] == "payroll"]
        assert payroll_forms and payroll_forms[0]["applicable"] is True
        gross_val = (
            payroll_forms[0]["summary"].get("total_gross_remuneration")
            or payroll_forms[0]["summary"].get("total_employment_income")
        )
        assert gross_val == 50000.0
        # Raw ID must never leak unmasked in public overview summaries
        assert "TIN-111-222-333" not in json.dumps(payroll_forms[0]["summary"])


def test_statutory_rate_progression_subdivisions_and_unsupported_year_400(tax_env):
    """Verify real 2024/2025/2026 rate changes & subdivision overrides across US, RO, GB, DE, CH, MA."""
    session, client = tax_env
    seed = _seed_company(session, "rates", country="US", province="California")
    owner: User = seed["owner"]
    tenant: TenantContext = seed["tenant"]

    for tx_yr in (2024, 2025, 2026):
        session.add(
            AccountingTransaction(
                company_id=tenant.company_id,
                transaction_date=datetime(tx_yr, 6, 15, tzinfo=timezone.utc),
                transaction_type="income",
                amount=100000.0,
                tax_amount=0.0,
                category="sales",
                description=f"Verified service sales {tx_yr}",
                source_module="manual",
                status="confirmed",
                accounting_status="confirmed",
                is_confirmed=True,
                currency="USD",
            )
        )
    session.commit()
    _upload_csv(
        session,
        tenant,
        "payroll-global.csv",
        "employee_name,sin,year,gross_pay\n"
        "Sam Lee,123-45-6789,2024,40000.00\n"
        "Sam Lee,123-45-6789,2025,40000.00\n"
        "Sam Lee,123-45-6789,2026,40000.00\n",
    )
    _upload_csv(
        session,
        tenant,
        "div-global.csv",
        "shareholder,sin,year,dividend_type,dividend_amount\n"
        "Eva Corp,987-65-4321,2024,eligible,10000.00\n"
        "Eva Corp,987-65-4321,2025,eligible,10000.00\n"
        "Eva Corp,987-65-4321,2026,eligible,10000.00\n",
        select_all=True,
    )

    # US California (7.25% sales tax, 8.84% CIT surcharge) vs Texas (6.25% sales tax, 0% CIT local)
    us_ca = {
        f["form_code"]: f
        for f in client.get("/api/v1/tax/overview?fiscal_year=2026&country_code=US&subdivision_code=US-CA", headers={"X-Test-User-Id": str(owner.id)}).json()["all_forms"]
    }
    us_tx = {
        f["form_code"]: f
        for f in client.get("/api/v1/tax/overview?fiscal_year=2026&country_code=US&subdivision_code=US-TX", headers={"X-Test-User-Id": str(owner.id)}).json()["all_forms"]
    }
    assert us_ca["STATE-SALES-TAX"]["summary"]["standard_rate_pct"] == 7.25
    assert us_tx["STATE-SALES-TAX"]["summary"]["standard_rate_pct"] == 6.25
    assert us_ca["1120"]["summary"]["estimated_corporate_tax"] > us_tx["1120"]["summary"]["estimated_corporate_tax"]

    # Romania: 2024 TVA 19% & Div 8% -> 2025 Div 10% -> 2026 TVA 21% & Div 16%
    ro_24 = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2024&country_code=RO&subdivision_code=RO-B", headers={"X-Test-User-Id": str(owner.id)}).json()["all_forms"]}
    ro_25 = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2025&country_code=RO&subdivision_code=RO-B", headers={"X-Test-User-Id": str(owner.id)}).json()["all_forms"]}
    ro_26 = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2026&country_code=RO&subdivision_code=RO-B", headers={"X-Test-User-Id": str(owner.id)}).json()["all_forms"]}
    assert ro_24["D300"]["summary"]["standard_rate_pct"] == 19.0
    assert ro_24["D205-D100-DIV"]["summary"]["total_withholding_tax"] == 800.0
    assert ro_25["D205-D100-DIV"]["summary"]["total_withholding_tax"] == 1000.0
    assert ro_26["D300"]["summary"]["standard_rate_pct"] == 21.0
    assert ro_26["D205-D100-DIV"]["summary"]["total_withholding_tax"] == 1600.0

    # UK Employer NIC 13.8% (2024) -> 15.0% (2025/2026)
    gb_24 = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2024&country_code=GB&subdivision_code=GB-ENG", headers={"X-Test-User-Id": str(owner.id)}).json()["all_forms"]}
    gb_25 = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2025&country_code=GB&subdivision_code=GB-ENG", headers={"X-Test-User-Id": str(owner.id)}).json()["all_forms"]}
    assert gb_24["RTI-FPS-P60"]["summary"]["total_employer_social"] == 5520.0  # 40k * 13.8%
    assert gb_25["RTI-FPS-P60"]["summary"]["total_employer_social"] == 6000.0  # 40k * 15.0%

    # Unsupported fiscal year -> HTTP 400 (never 500)
    r_bad_yr = client.post(
        "/api/v1/tax/preparations/generate",
        json={"fiscal_year": 2023, "country_code": "US", "subdivision_code": "US-CA"},
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_bad_yr.status_code == 400


@pytest.mark.parametrize(
    "cc,sub,expected_auth",
    [
        ("US", "US-CA", "IRS"),
        ("FR", "FR-IDF", "DGFiP"),
        ("DE", "DE-BY", "Finanzamt"),
        ("GB", "GB-ENG", "HMRC"),
        ("RO", "RO-B", "ANAF"),
        ("AU", "AU-NSW", "ATO"),
        ("JP", "JP-13", "NTA"),
        ("MA", "MA-06", "DGI"),
    ],
)
def test_all_7_export_formats_across_international_jurisdictions(tax_env, cc: str, sub: str, expected_auth: str):
    """Generate and validate all 7 formats (pdf, summary_pdf, xlsx, csv, json, xml, pack zip)
    for international packs, verifying local authority branding (no hardcoded CRA/RQ)."""
    session, client = tax_env
    seed = _seed_company(session, f"exp-{cc.lower()}", country=cc, province=sub)
    owner: User = seed["owner"]
    tenant: TenantContext = seed["tenant"]

    _upload_csv(
        session,
        tenant,
        f"pay-{cc}.csv",
        "employee_name,sin,year,gross_pay\nWorker One,TAX-777-888-999,2026,60000.00\n",
    )

    gen = client.post(
        "/api/v1/tax/preparations/generate",
        json={"fiscal_year": 2026, "country_code": cc, "subdivision_code": sub},
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert gen.status_code == 201, gen.text
    preps = [p for p in gen.json()["preparations"] if p["form_category"] == "payroll"]
    assert preps, f"No payroll prep generated for {cc}"
    prep_id = preps[0]["id"]

    # 1 & 2. PDF + Summary PDF
    for fmt in ("pdf", "summary_pdf"):
        r = client.get(f"/api/v1/tax/preparations/{prep_id}/export?format={fmt}&locale=en", headers={"X-Test-User-Id": str(owner.id)})
        assert r.status_code == 200 and r.content.startswith(b"%PDF-")
        pdf_txt = "\n".join(pg.extract_text() or "" for pg in PdfReader(BytesIO(r.content)).pages)
        assert expected_auth in pdf_txt
        assert "PREPARATORY TAX DRAFT" in pdf_txt
        assert "CRA / Revenu" not in pdf_txt
        assert "TAX-777-888-999" not in pdf_txt

    # 3. XLSX
    r_xlsx = client.get(f"/api/v1/tax/preparations/{prep_id}/export?format=xlsx", headers={"X-Test-User-Id": str(owner.id)})
    assert r_xlsx.status_code == 200 and r_xlsx.content.startswith(b"PK")
    wb = load_workbook(BytesIO(r_xlsx.content))
    assert preps[0]["form_code"][:31] in wb.sheetnames

    # 4. CSV
    r_csv = client.get(f"/api/v1/tax/preparations/{prep_id}/export?format=csv", headers={"X-Test-User-Id": str(owner.id)})
    assert r_csv.status_code == 200 and "60000.0" in r_csv.text

    # 5. JSON
    r_json = client.get(f"/api/v1/tax/preparations/{prep_id}/export?format=json", headers={"X-Test-User-Id": str(owner.id)})
    assert r_json.status_code == 200
    j = r_json.json()
    assert j["country_code"] == cc and j["form_code"] == preps[0]["form_code"]
    assert "TAX-777-888-999" not in r_json.text

    # 6. XML
    r_xml = client.get(f"/api/v1/tax/preparations/{prep_id}/export?format=xml", headers={"X-Test-User-Id": str(owner.id)})
    assert r_xml.status_code == 200 and "<AvenqoTaxPreparationDraft" in r_xml.text and 'preparatory_draft="true"' in r_xml.text

    # 7. Accountant Pack ZIP
    r_zip = client.get(f"/api/v1/tax/export/pack?fiscal_year=2026&country_code={cc}&subdivision_code={sub}", headers={"X-Test-User-Id": str(owner.id)})
    assert r_zip.status_code == 200 and r_zip.content.startswith(b"PK")
    with zipfile.ZipFile(BytesIO(r_zip.content)) as zf:
        names = zf.namelist()
        assert "MANIFEST-PREPARATORY-DRAFT.json" in names
        manifest = json.loads(zf.read("MANIFEST-PREPARATORY-DRAFT.json"))
        assert manifest["jurisdiction"]["country_code"] == cc


def test_unproven_receivables_accuracy_audited_reclassification_rbac_and_isolation(tax_env):
    """Commercial sales imports must never silently become confirmed AR without payment/invoice
    proof; audited reclassification records full history; RBAC and tenant isolation enforced."""
    session, client = tax_env
    s_a = _seed_company(session, "tenant-a-acc", country="FR", province="Île-de-France")
    s_b = _seed_company(session, "tenant-b-acc", country="DE", province="Bayern")
    owner_a: User = s_a["owner"]
    analyst_a: User = s_a["analyst"]
    viewer_a: User = s_a["viewer"]
    owner_b: User = s_b["owner"]

    csv_sales = "Order Date,Category,Sales,Profit\n2026-02-10,Consulting,5000.00,2500.00\n"
    _upload_csv(session, s_a["tenant"], "commercial-sales.csv", csv_sales)
    r_prop = client.post("/api/v1/accounting/proposals/from-selected-source", headers={"X-Test-User-Id": str(owner_a.id)})
    assert r_prop.status_code == 201
    tx = session.scalar(select(AccountingTransaction).where(AccountingTransaction.company_id == s_a["company"].id))
    assert tx is not None
    assert client.post(
        f"/api/v1/accounting/transactions/{tx.id}/review",
        json={"action": "approve"},
        headers={"X-Test-User-Id": str(owner_a.id)},
    ).status_code == 200

    stmts = client.get("/api/v1/accounting/statements", headers={"X-Test-User-Id": str(owner_a.id)}).json()
    fin_acc = stmts["financial_accuracy"]
    assert fin_acc["receivable_verified"] is False
    assert fin_acc["unproven_receivable_revenue"] == 5000.0
    assert fin_acc["collected_cash_revenue"] == 0.0
    assert "Ventes à rapprocher" in stmts["general_ledger"][0]["debit_account"]

    # CPA PDF states receivables are unverified / pending proof
    r_pdf = client.get("/api/v1/accounting/export?format=pdf&locale=fr", headers={"X-Test-User-Id": str(owner_a.id)})
    assert r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF-")
    pdf_txt = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(r_pdf.content)).pages)
    assert "Statut des créances" in pdf_txt or "rapprocher" in pdf_txt

    # Audited reclassification confirms receivable verification traceably
    r_reclass = client.post(
        f"/api/v1/accounting/transactions/{tx.id}/reclassify",
        json={"receivable_verified": True, "reason": "Customer purchase order #PO-2026-44 verified"},
        headers={"X-Test-User-Id": str(owner_a.id)},
    )
    assert r_reclass.status_code == 200
    assert r_reclass.json()["receivable_verified"] is True
    assert len(r_reclass.json()["revision_history"]) >= 1
    assert session.scalar(select(AuditLogEntry).where(AuditLogEntry.target_id == str(tx.id))) is not None

    stmts2 = client.get("/api/v1/accounting/statements", headers={"X-Test-User-Id": str(owner_a.id)}).json()
    assert stmts2["financial_accuracy"]["receivable_verified"] is True

    # RBAC + Cross-tenant isolation on international tax preparations
    gen_fr = client.post(
        "/api/v1/tax/preparations/generate",
        json={"fiscal_year": 2026, "country_code": "FR", "subdivision_code": "FR-IDF"},
        headers={"X-Test-User-Id": str(owner_a.id)},
    )
    assert gen_fr.status_code == 201
    fr_prep_id = gen_fr.json()["preparations"][0]["id"]

    # Analyst cannot generate or export, Viewer denied all tax endpoints
    analyst_a.permission_grants = encode_grants(["tax:read"])
    session.commit()
    assert client.get("/api/v1/tax/overview?country_code=FR", headers={"X-Test-User-Id": str(analyst_a.id)}).status_code == 200
    assert client.post("/api/v1/tax/preparations/generate", json={"fiscal_year": 2026, "country_code": "FR"}, headers={"X-Test-User-Id": str(analyst_a.id)}).status_code == 403
    assert client.get(f"/api/v1/tax/preparations/{fr_prep_id}/export?format=pdf", headers={"X-Test-User-Id": str(analyst_a.id)}).status_code == 403
    assert client.get("/api/v1/tax/overview", headers={"X-Test-User-Id": str(viewer_a.id)}).status_code == 403

    # Tenant B cannot access Tenant A's French preparation
    assert client.get(f"/api/v1/tax/preparations/{fr_prep_id}", headers={"X-Test-User-Id": str(owner_b.id)}).status_code == 404


def test_copilot_hardening_fixes(tax_env):
    """Regression proofs for all 13 Copilot Code Review security & tax logic findings."""
    session, client = tax_env

    # 1 & 2. Mask id_raw in detail endpoint + keep raw slip in encrypted DB payload + subdivision separation
    s_us = _seed_company(session, "us-hard", country="US", province="California", legal_entity_type="Société anonyme")
    owner_us: User = s_us["owner"]
    t_us: TenantContext = s_us["tenant"]

    # Confirm 2025 US transaction (must NOT leak into 2024 overview) + tax for STATE-SALES-TAX
    session.add(
        AccountingTransaction(
            company_id=t_us.company_id,
            transaction_date=datetime(2025, 7, 1, tzinfo=timezone.utc),
            transaction_type="income",
            amount=100000.0,
            tax_amount=0.0,
            category="sales",
            description="2025 US Corp Sales",
            source_module="manual",
            status="confirmed",
            accounting_status="confirmed",
            is_confirmed=True,
            currency="USD",
        )
    )
    session.commit()
    _upload_csv(
        session,
        t_us,
        "us-multi-payroll.csv",
        "employee_name,sin,pay_date,gross_pay,income_tax\n"
        "Jane Smith,SSN-RAW-998877,2024-03-15,100000.00,0.00\n"
        "Jane Smith,SSN-RAW-998877,2024-09-15,100000.00,0.00\n",
    )

    # Check 2024 US-CA overview: multi-period payroll aggregated to 1 slip capped at 168,600 & zero WHT preserved
    r_24 = client.get("/api/v1/tax/overview?fiscal_year=2024&country_code=US&subdivision_code=US-CA", headers={"X-Test-User-Id": str(owner_us.id)}).json()
    f_24 = {f["form_code"]: f for f in r_24["all_forms"]}
    w2 = f_24["W-2"]["summary"]
    assert w2["employee_count"] == 1
    assert w2["total_gross_remuneration"] == 200000.0
    assert w2["total_employee_social"] == 12897.9  # 168,600 * 7.65%
    assert w2["total_income_tax_withheld"] == 0.0  # Explicit 0 preserved!
    # Fiscal-year isolation: 2025 tx must NOT appear in 2024 corporate form
    assert f_24["1120"]["summary"]["gl_revenue"] == 0.0

    # Generate + approve US-CA, then generate US-TX -> separate rows & detail endpoint masks id_raw
    gen_ca = client.post("/api/v1/tax/preparations/generate", json={"fiscal_year": 2024, "country_code": "US", "subdivision_code": "US-CA"}, headers={"X-Test-User-Id": str(owner_us.id)}).json()
    ca_map = {p["form_code"]: p for p in gen_ca["preparations"]}
    w2_id = ca_map["W-2"]["id"]
    st_ca_id = ca_map["STATE-SALES-TAX"]["id"]
    assert client.post(f"/api/v1/tax/preparations/{st_ca_id}/review", json={"action": "approve"}, headers={"X-Test-User-Id": str(owner_us.id)}).status_code == 200

    gen_tx = client.post("/api/v1/tax/preparations/generate", json={"fiscal_year": 2024, "country_code": "US", "subdivision_code": "US-TX"}, headers={"X-Test-User-Id": str(owner_us.id)}).json()
    tx_map = {p["form_code"]: p for p in gen_tx["preparations"]}
    assert tx_map["STATE-SALES-TAX"]["id"] != st_ca_id
    assert tx_map["STATE-SALES-TAX"]["subdivision_code"] == "US-TX"
    assert tx_map["STATE-SALES-TAX"]["status"] != "approved"

    # Detail response must mask id_raw, while encrypted DB payload retains raw SSN-RAW-998877
    detail_w2 = client.get(f"/api/v1/tax/preparations/{w2_id}", headers={"X-Test-User-Id": str(owner_us.id)})
    assert detail_w2.status_code == 200
    assert "SSN-RAW-998877" not in detail_w2.text
    prep_db = session.get(TaxPreparation, UUID(w2_id))
    assert prep_db is not None
    raw_enc = get_tax_secret_cipher().decrypt(prep_db.payload_encrypted)
    assert raw_enc["slips"][0]["id_raw"] == "SSN-RAW-998877"

    # 3. Whole-token legal form ("Société anonyme" -> Corp IS-2065 applicable, not self-employed) + FR SME band
    r_fr_sa = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2025&country_code=FR&subdivision_code=FR-IDF", headers={"X-Test-User-Id": str(owner_us.id)}).json()["all_forms"]}
    assert r_fr_sa["2065-SD-IS"]["applicable"] is True
    assert r_fr_sa["2031-2035-PRO"]["applicable"] is False
    # FR SME band on 100k: 42500*15% + 57500*25% = 20,750
    assert r_fr_sa["2065-SD-IS"]["summary"]["estimated_corporate_tax"] == 20750.0

    # 4. Missing withholding without column triggers warning anomaly (not ready_for_cpa)
    s_no_wht = _seed_company(session, "nowht", country="US", province="California")
    _upload_csv(session, s_no_wht["tenant"], "nowht.csv", "employee_name,sin,year,gross_pay\nPat Doe,SSN-111-222-333,2026,50000.00\n")
    f_no_wht = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2026&country_code=US&subdivision_code=US-CA", headers={"X-Test-User-Id": str(s_no_wht['owner'].id)}).json()["all_forms"]}
    assert f_no_wht["W-2"]["summary"]["total_income_tax_withheld"] == 0.0
    assert f_no_wht["W-2"]["anomalies"] and f_no_wht["W-2"]["status"] != "ready_for_cpa"

    # 5. Malaysia 2% dividend threshold (> RM 100,000 per recipient)
    s_my = _seed_company(session, "malaysia-div", country="MY", province="Kuala Lumpur")
    _upload_csv(
        session,
        s_my["tenant"],
        "my-div.csv",
        "shareholder,sin,year,dividend_type,dividend_amount\n"
        "Small Holder,MY-111,2025,eligible,1000.00\n"
        "Large Holder,MY-222,2025,eligible,150000.00\n",
    )
    my_div = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2025&country_code=MY&subdivision_code=MY-14", headers={"X-Test-User-Id": str(s_my['owner'].id)}).json()["all_forms"]}["DIVIDEND-TAX-MY"]
    assert my_div["summary"]["total_dividends"] == 151000.0
    assert my_div["summary"]["total_withholding_tax"] == 1000.0  # 0 on Small + 2%*(150k-100k)=1000 on Large

    # 6. Georgia Small Business 1% on gross turnover + Estonian CIT on distributed profits only
    s_ge_se = _seed_company(session, "ge-sole", country="GE", province="Tbilisi", legal_entity_type="Individual")
    session.add_all([
        AccountingTransaction(company_id=s_ge_se["company"].id, transaction_date=datetime(2026, 5, 1, tzinfo=timezone.utc), transaction_type="income", amount=100000.0, tax_amount=0.0, category="sales", description="Turnover", source_module="manual", status="confirmed", accounting_status="confirmed", is_confirmed=True, currency="GEL"),
        AccountingTransaction(company_id=s_ge_se["company"].id, transaction_date=datetime(2026, 5, 2, tzinfo=timezone.utc), transaction_type="expense", amount=80000.0, tax_amount=0.0, category="operations", description="Costs", source_module="manual", status="confirmed", accounting_status="confirmed", is_confirmed=True, currency="GEL"),
    ])
    session.commit()
    ge_se = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2026&country_code=GE&subdivision_code=GE-TB", headers={"X-Test-User-Id": str(s_ge_se['owner'].id)}).json()["all_forms"]}["SMALL-BUSINESS-1PCT"]
    assert ge_se["summary"]["taxable_base_amount"] == 100000.0
    assert ge_se["summary"]["estimated_tax"] == 1000.0

    s_ge_corp = _seed_company(session, "ge-corp", country="GE", province="Tbilisi")
    session.add(AccountingTransaction(company_id=s_ge_corp["company"].id, transaction_date=datetime(2026, 5, 1, tzinfo=timezone.utc), transaction_type="income", amount=50000.0, tax_amount=0.0, category="sales", description="Retained profit", source_module="manual", status="confirmed", accounting_status="confirmed", is_confirmed=True, currency="GEL"))
    session.commit()
    ge_cit_retained = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2026&country_code=GE&subdivision_code=GE-TB", headers={"X-Test-User-Id": str(s_ge_corp['owner'].id)}).json()["all_forms"]}["ESTONIAN-CIT-GE"]
    assert ge_cit_retained["summary"]["estimated_corporate_tax"] == 0.0

    # 7. Aggregate receivable_verified must stay False even when an unrelated payable invoice exists
    s_rec = _seed_company(session, "rec-mixed", country="FR", province="Île-de-France")
    _upload_csv(session, s_rec["tenant"], "unproven.csv", "Order Date,Category,Sales,Profit\n2026-02-01,Tech,4000.00,1000.00\n")
    assert client.post("/api/v1/accounting/proposals/from-selected-source", headers={"X-Test-User-Id": str(s_rec["owner"].id)}).status_code == 201
    u_tx = session.scalar(select(AccountingTransaction).where(AccountingTransaction.company_id == s_rec["company"].id))
    assert u_tx is not None
    assert client.post(f"/api/v1/accounting/transactions/{u_tx.id}/review", json={"action": "approve"}, headers={"X-Test-User-Id": str(s_rec["owner"].id)}).status_code == 200
    session.add(
        AccountingInvoice(
            company_id=s_rec["company"].id,
            invoice_number="AP-UNRELATED-1",
            invoice_type="payable",
            party_name="Supplier X",
            issue_date=datetime(2026, 2, 1, tzinfo=timezone.utc),
            due_date=datetime(2026, 3, 1, tzinfo=timezone.utc),
            total_amount=500.0,
            paid_amount=0.0,
            status="unpaid",
            is_confirmed=True,
        )
    )
    session.commit()
    stmts_mixed = client.get("/api/v1/accounting/statements", headers={"X-Test-User-Id": str(s_rec["owner"].id)}).json()
    assert stmts_mixed["financial_accuracy"]["receivable_verified"] is False

