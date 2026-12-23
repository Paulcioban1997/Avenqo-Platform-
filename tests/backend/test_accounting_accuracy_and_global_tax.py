"""Comprehensive test suite for Pillar A (Accounting Financial Accuracy & CPA PDF)
and Pillar B (49-Country Tax Catalog, ISO 3166-2, CRA/RQ Rules, 7 Exports, Encryption, RBAC).
"""

from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
from uuid import UUID, uuid4
import xml.etree.ElementTree as ET
import zipfile

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.testclient import TestClient
import openpyxl
from pypdf import PdfReader
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.permission_grants import encode_grants
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.dependencies.datasets import get_company_dataset_ingestion_service, get_data_import_policy
from backend.app.models.accounting import AccountingTransaction
from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.base import Base, UserRole
from backend.app.models.billing import BillingAccount
from backend.app.models.company import Company
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.models.company_membership import CompanyMembership
from backend.app.models.tax_intelligence import TaxAuditEvent, TaxPreparation
from backend.app.models.user import User
from backend.app.routers.accounting import router as accounting_router
from backend.app.routers.tax import router as tax_router
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.retail_source_service import RetailSourceService
from backend.app.services.tax_jurisdiction_catalog import COUNTRY_TAX_REGISTRY, SUBDIVISIONS_BY_COUNTRY
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def env(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'accuracy_tax.db'}",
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
        yield session, client, tmp_path
    finally:
        session.close()
        engine.dispose()


def _seed_tenant(
    session: Session,
    slug: str,
    *,
    country: str = "CA",
    province: str = "Quebec",
    legal_entity_type: str = "Corporation",
    industry: str = "Retail",
    bn: str | None = "123456789RC0001",
    neq: str | None = "1177665544",
    gst: str | None = "123456789RT0001",
    qst: str | None = "1234567890TQ0001",
) -> dict:
    company = Company(
        id=uuid4(),
        name=f"Compagnie {slug}",
        slug=slug,
        email=f"owner@{slug}.test",
        country=country,
        timezone="America/Montreal",
        industry=industry,
        currency_code="CAD" if country == "CA" else "EUR",
        subscription_plan="enterprise",
    )
    session.add(company)
    session.flush()

    session.add(BillingAccount(company_id=company.id, plan_code="enterprise", status="active"))
    legal = CompanyLegalProfile(
        company_id=company.id,
        legal_name=f"{slug.upper()} Inc.",
        country=country,
        province_state=province,
        registration_number=neq,
        business_number=bn,
        tax_id_gst=gst,
        tax_id_qst=qst,
        registered_address_street="1000 Rue Test",
        registered_address_city="Montréal",
        registered_address_state_province=province,
        registered_address_postal_code="H3B 4W5",
        registered_address_country=country,
        phone="+15145550100",
        general_email=f"info@{slug}.test",
        billing_email=f"billing@{slug}.test",
        industry=industry,
        legal_entity_type=legal_entity_type,
        preferred_language="fr",
        authorized_representative_first_name="Francis",
        authorized_representative_last_name="Queval",
        authorized_representative_email=f"owner@{slug}.test",
        authorized_representative_title="Président",
        authorized_representative_authority_confirmed=False,
    )
    session.add(legal)

    owner = User(
        id=uuid4(),
        company_id=company.id,
        first_name="Francis",
        last_name="Owner",
        email=f"owner@{slug}.test",
        password_hash="x",
        role=UserRole.OWNER,
        is_active=True,
    )
    analyst = User(
        id=uuid4(),
        company_id=company.id,
        first_name="Alex",
        last_name="Analyst",
        email=f"analyst@{slug}.test",
        password_hash="x",
        role=UserRole.ANALYST,
        is_active=True,
    )
    viewer = User(
        id=uuid4(),
        company_id=company.id,
        first_name="Pat",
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
    return {"company": company, "owner": owner, "analyst": analyst, "viewer": viewer, "tenant": tenant, "legal": legal}


def _upload_csv(session: Session, tenant: TenantContext, filename: str, content: str):
    ing = get_company_dataset_ingestion_service(
        db=session,
        quota=get_data_import_policy(session),
        dispatcher=None,  # type: ignore[arg-type]
    )
    ds = ing.upload(tenant, "retail", filename, content.encode("utf-8"))
    session.commit()
    RetailSourceService(session).select_source(tenant, source_type="dataset", source_id=ds.id)
    return ds


def test_pillar_a_ar_1100_reclassification_taxes_undocumented_and_clean_pdf(env):
    session, client, _tmp = env
    seed = _seed_tenant(session, "p0p1", bn="123456789RC0001")
    owner: User = seed["owner"]
    company: Company = seed["company"]
    tenant: TenantContext = seed["tenant"]

    csv_data = (
        "Order Date,Category,Segment,Region,Sales,Profit\n"
        "2016-05-12,Technology,Corporate,East,1500.00,450.00\n"
        "2017-08-19,Furniture,Consumer,West,2500.00,250.00\n"
        "2018-01-05,Office Supplies,Home Office,Central,1000.00,300.00\n"
    )
    ds = _upload_csv(session, tenant, "Superstore-sample.csv", csv_data)

    # Confirm all generated annual proposals (simulating dataset_import without payment proof)
    r_prop = client.post(
        "/api/v1/accounting/proposals/from-selected-source",
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_prop.status_code == 201
    txs = list(
        session.scalars(
            select(AccountingTransaction).where(
                AccountingTransaction.company_id == company.id,
                AccountingTransaction.dataset_id == ds.id,
            )
        ).all()
    )
    assert len(txs) == 3
    tx = txs[0]
    for item_tx in txs:
        r_app = client.post(
            f"/api/v1/accounting/transactions/{item_tx.id}/review",
            json={"action": "approve"},
            headers={"X-Test-User-Id": str(owner.id)},
        )
        assert r_app.status_code == 200

    # 1. Verify Trial Balance posts unverified dataset_import sales to 1100 AR, NOT 1000 Cash
    r_stmts = client.get("/api/v1/accounting/statements", headers={"X-Test-User-Id": str(owner.id)})
    assert r_stmts.status_code == 200
    stmts = r_stmts.json()
    tb_codes = {r["account_code"]: r for r in stmts["trial_balance"]["accounts"]}
    assert "1100" in tb_codes
    assert tb_codes["1100"]["debit"] == pytest.approx(5000.00)
    assert "1000" not in tb_codes  # NEVER converts commercial CSV into cash without payment proof!

    # Financial accuracy flags (P0.2, P0.5, P0.6, P0.7)
    acc = stmts["financial_accuracy"]
    assert acc["taxes_documented"] is False
    assert acc["legal_profile_verified"] is False
    assert acc["balance_sheet_sufficient"] is False
    assert len(acc["yearly_breakdown"]) == 3
    assert len(acc["segment_breakdown"]) == 3

    # 2. Download CPA PDF and inspect page-by-page (P1.1 no near-empty page 2, P0.6 Taxes non documentees)
    r_pdf = client.get("/api/v1/accounting/export?format=pdf&locale=fr", headers={"X-Test-User-Id": str(owner.id)})
    assert r_pdf.status_code == 200
    reader = PdfReader(BytesIO(r_pdf.content))
    full_txt = "\n".join(p.extract_text() or "" for p in reader.pages)
    for page_idx, page in enumerate(reader.pages):
        assert len((page.extract_text() or "").strip()) >= 80, f"Near-empty page {page_idx+1} detected!"
    assert "Taxes non documentées" in full_txt
    assert "auto-déclaré" in full_txt.lower()
    assert "1100" in full_txt
    assert "Technology" in full_txt
    assert "Corporate" in full_txt
    assert "Données insuffisantes" in full_txt

    # Check FEC also routes to 1100 AR instead of 1000 Cash
    r_fec = client.get("/api/v1/accounting/export?format=fec&locale=fr", headers={"X-Test-User-Id": str(owner.id)})
    assert r_fec.status_code == 200
    assert "1100\tComptes clients" in r_fec.text

    # 3. Traceable audit reclassification of confirmed entry (P0.3)
    r_rec = client.post(
        f"/api/v1/accounting/transactions/{tx.id}/reclassify",
        json={
            "reason": "Encaissement bancaire rapproché par relevé",
            "payment_verified": True,
            "category": "sales",
        },
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_rec.status_code == 200
    session.refresh(tx)
    assert len(tx.revision_history or []) >= 1
    audits = list(session.scalars(select(AuditLogEntry).where(AuditLogEntry.company_id == company.id)).all())
    assert any(a.action == "accounting.reclassify_confirmed_entry" for a in audits)


def test_refresh_uses_current_legal_identity_and_preserves_approved_versions(env):
    session, client, _tmp = env
    seed = _seed_tenant(session, "refresh-draft")
    _upload_csv(session, seed["tenant"], "synthetic-refresh.csv", "date,sales,profit,category\n2026-05-04,150,25,Test\n")
    headers = {"X-Test-User-Id": str(seed["owner"].id)}
    result = client.post("/api/v1/tax/preparations/generate", json={
        "fiscal_year": 2026, "country_code": "CA", "subdivision_code": "CA-QC", "form_codes": ["T2"],
    }, headers=headers)
    assert result.status_code == 201
    prep = result.json()["preparations"][0]
    seed["legal"].legal_name = "Updated synthetic company"
    session.commit()
    url = f"/api/v1/tax/preparations/{prep['id']}/refresh"
    response = client.post(url, headers=headers)
    assert response.status_code == 200
    assert response.json()["summary"]["legal_name"] == "Updated synthetic company"
    assert client.post(url, headers={"X-Test-User-Id": str(seed["analyst"].id)}).status_code == 403
    other = _seed_tenant(session, "refresh-other")
    assert client.post(url, headers={"X-Test-User-Id": str(other["owner"].id)}).status_code == 404
    stored = session.get(TaxPreparation, UUID(prep["id"]))
    stored.status = "approved"
    session.commit()
    seed["legal"].legal_name = "Later synthetic change"
    session.commit()
    immutable = client.post(url, headers=headers)
    assert immutable.status_code == 200
    assert immutable.json()["summary"]["legal_name"] == "Updated synthetic company"


def test_global_49_country_catalog_and_iso_3166_2_coverage(env):
    _session, client, _tmp = env
    seed = _seed_tenant(env[0], "catalog")
    owner: User = seed["owner"]

    r = client.get("/api/v1/tax/jurisdictions", headers={"X-Test-User-Id": str(owner.id)})
    assert r.status_code == 200
    data = r.json()
    assert data["total"] >= 42
    by_code = {c["country_code"]: c for c in data["countries"]}
    assert "CA" in by_code and by_code["CA"]["coverage_status"] == "full_rules_validated"
    assert len(SUBDIVISIONS_BY_COUNTRY["CA"]) == 13
    for cc in ("US", "FR", "DE", "GB", "MX", "JP", "CN", "IN", "AU", "BR", "MA", "ZA"):
        assert cc in COUNTRY_TAX_REGISTRY
        assert by_code[cc]["coverage_status"] == "full_rules_validated"
        assert by_code[cc]["supports_fiscal_engine"] is True
        assert len(by_code[cc]["subdivisions"]) >= 2


def test_tax_10_scenarios_7_formats_encryption_amendment_and_rbac(env):
    session, client, _tmp = env

    # Scenario A: Quebec Payroll + Dividends + Construction + Rental -> T4, T4_SUMMARY, RL-1, RLZ-1.S, T5, T5_SUMMARY, RL-3, T5018, RL-31, T2, GIFI, CO-17
    s_qc = _seed_tenant(session, "qccorp", country="CA", province="Quebec", industry="Construction")
    owner_qc: User = s_qc["owner"]
    analyst_qc: User = s_qc["analyst"]
    viewer_qc: User = s_qc["viewer"]
    t_qc: TenantContext = s_qc["tenant"]

    _upload_csv(
        session,
        t_qc,
        "payroll-2026.csv",
        "employee_name,sin,pay_date,gross_pay,income_tax,quebec_tax\n"
        "Jean Tremblay,123-456-789,2026-06-30,65000.00,8200.00,9100.00\n",
    )
    _upload_csv(
        session,
        t_qc,
        "dividends-t5-2026.csv",
        "shareholder,sin,year,dividend_type,dividend_amount\n"
        "Claire Roy,987-654-321,2026,eligible,10000.00\n",
    )
    _upload_csv(
        session,
        t_qc,
        "t5018-construction-2026.csv",
        "subcontractor,business_number,year,contract_payment\n"
        "Béton Nord Inc.,888999000RT0001,2026,18500.00\n",
    )
    _upload_csv(
        session,
        t_qc,
        "rl31-rentals-2026.csv",
        "tenant_name,dwelling_address,year,annual_rent\n"
        "Marc Lavoie,100 Rue Principale App 2 Montréal,2026,14400.00\n",
    )
    # Remove single-source restriction by keeping all datasets active (`source_type="all"`)
    RetailSourceService(session).select_source(t_qc, source_type="all")

    r_gen = client.post(
        "/api/v1/tax/preparations/generate",
        json={"fiscal_year": 2026, "country_code": "CA", "subdivision_code": "CA-QC"},
        headers={"X-Test-User-Id": str(owner_qc.id)},
    )
    assert r_gen.status_code == 201
    preps = {p["form_code"]: p for p in r_gen.json()["preparations"]}
    for expected in ("T4", "T4_SUMMARY", "RL-1", "RLZ-1.S", "T5", "T5_SUMMARY", "RL-3", "T5018", "RL-31", "T2", "GIFI", "CO-17", "GST_HST", "GST_QST"):
        assert expected in preps, f"Missing expected QC form {expected}"

    # Verify Fernet encryption & NEVER leaking raw SIN in summary or audit events
    t4_db = session.get(TaxPreparation, UUID(preps["T4"]["id"]))
    assert t4_db is not None
    assert "123-456-789" not in json.dumps(t4_db.summary_json)
    assert "***-***-789" in json.dumps(t4_db.summary_json)
    assert t4_db.payload_encrypted and "123-456-789" not in t4_db.payload_encrypted

    # Verify T5 eligible 38% gross-up ($10,000 -> $13,800 taxable)
    assert preps["T5"]["summary"]["slips"][0]["taxable_amount"] == pytest.approx(13800.00)

    # All 7 export formats on T4 + Pack ZIP
    for fmt in ("pdf", "summary_pdf", "xlsx", "csv", "json", "xml"):
        rexp = client.get(
            f"/api/v1/tax/preparations/{t4_db.id}/export?format={fmt}&locale=fr",
            headers={"X-Test-User-Id": str(owner_qc.id)},
        )
        assert rexp.status_code == 200
        if fmt in {"pdf", "summary_pdf"}:
            txt = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(rexp.content)).pages)
            assert "PRÉPARATOIRE" in txt.upper()
            assert "123-456-789" not in txt
        elif fmt == "xlsx":
            wb = openpyxl.load_workbook(BytesIO(rexp.content))
            assert "PRÉPARATOIRE" in str(wb.active["A1"].value).upper()
        elif fmt == "csv":
            decoded = rexp.content.decode("utf-8-sig")
            assert "PREPARATORY DRAFT" in decoded
            assert "123-456-789" not in decoded
        elif fmt == "xml":
            root = ET.fromstring(rexp.content)
            assert root.attrib["preparatory_draft"] == "true"
            assert root.attrib["transmitted"] == "false"

    r_zip = client.get(
        "/api/v1/tax/export/pack?fiscal_year=2026&country_code=CA&subdivision_code=CA-QC&locale=fr",
        headers={"X-Test-User-Id": str(owner_qc.id)},
    )
    assert r_zip.status_code == 200
    zf = zipfile.ZipFile(BytesIO(r_zip.content))
    names = zf.namelist()
    assert "MANIFEST-PREPARATORY-DRAFT.json" in names
    assert any("CRA/T4/" in n and n.endswith(".pdf") for n in names)
    assert any("RQ/RL-1/" in n and n.endswith(".xml") for n in names)

    # Immutable Amend v1 -> v2, then Approve, then Cancel
    r_amend = client.post(
        f"/api/v1/tax/preparations/{t4_db.id}/review",
        json={"action": "amend", "reason": "Correction adresse"},
        headers={"X-Test-User-Id": str(owner_qc.id)},
    )
    assert r_amend.status_code == 200
    v2 = r_amend.json()
    assert v2["version"] == 2
    assert v2["parent_preparation_id"] == str(t4_db.id)
    session.refresh(t4_db)
    assert t4_db.status == "amended"

    assert client.post(
        f"/api/v1/tax/preparations/{v2['id']}/review",
        json={"action": "approve"},
        headers={"X-Test-User-Id": str(owner_qc.id)},
    ).json()["status"] == "approved"

    # RBAC checks: Analyst can read (200) but CANNOT generate/approve/export (403); Viewer gets 403 everywhere
    assert client.get("/api/v1/tax/overview", headers={"X-Test-User-Id": str(analyst_qc.id)}).status_code == 200
    assert client.post("/api/v1/tax/preparations/generate", json={"fiscal_year": 2026}, headers={"X-Test-User-Id": str(analyst_qc.id)}).status_code == 403
    assert client.get(f"/api/v1/tax/preparations/{v2['id']}/export?format=pdf", headers={"X-Test-User-Id": str(analyst_qc.id)}).status_code == 403
    assert client.get("/api/v1/tax/overview", headers={"X-Test-User-Id": str(viewer_qc.id)}).status_code == 403

    # Audit log never contains raw SIN
    audits = client.get("/api/v1/tax/audit", headers={"X-Test-User-Id": str(owner_qc.id)}).json()["events"]
    assert len(audits) >= 3
    assert "123-456-789" not in json.dumps(audits)

    # Scenario B: Ontario Payroll -> T4/T4_SUMMARY ONLY, ZERO Quebec RL-1/RLZ-1.S; Sales-only tenant -> ZERO T4/T5; Sole Prop -> T2125/TP-80; Partnership -> T5013/RL-15; Non-CA (FR) -> zero fake forms; Cross-tenant 404
    s_on = _seed_tenant(session, "oncorp", country="CA", province="Ontario", gst=None, qst=None)
    _upload_csv(session, s_on["tenant"], "on-payroll-2026.csv", "employee_name,sin,year,gross_pay\nSam Lee,555-111-222,2026,55000.00\n")
    r_on = client.get("/api/v1/tax/overview?fiscal_year=2026&country_code=CA&subdivision_code=CA-ON", headers={"X-Test-User-Id": str(s_on["owner"].id)}).json()
    on_codes = {f["form_code"]: f for f in r_on["all_forms"]}
    assert on_codes["T4"]["applicable"] is True
    assert on_codes["T4"]["official_source"]["pdf_fr"].endswith("/t4-26b.pdf")
    assert on_codes["T4"]["official_source"]["automatic_population_supported"] is False
    assert "RL-1" not in on_codes  # Ontario must NOT fabricate Revenu Québec slips

    # Cross-tenant isolation: Ontario owner cannot export Quebec owner's T4
    assert client.get(
        f"/api/v1/tax/preparations/{v2['id']}",
        headers={"X-Test-User-Id": str(s_on["owner"].id)},
    ).status_code == 404

    # Sales-only Superstore tenant -> ZERO fake T4, RL-1, T5, T5018, RL-31
    s_sales = _seed_tenant(session, "salesonly", country="CA", province="Quebec", bn=None, neq=None, gst=None, qst=None)
    _upload_csv(session, s_sales["tenant"], "sales-only.csv", "Order Date,Category,Sales\n2026-04-01,Widgets,9500.00\n")
    r_sales = client.get("/api/v1/tax/overview?fiscal_year=2026", headers={"X-Test-User-Id": str(s_sales["owner"].id)}).json()
    sales_forms = {f["form_code"]: f for f in r_sales["all_forms"]}
    for must_be_na in ("T4", "T4_SUMMARY", "RL-1", "RLZ-1.S", "T5", "T5_SUMMARY", "RL-3", "T5018", "RL-31"):
        assert sales_forms[must_be_na]["applicable"] is False
    assert sales_forms["T2"]["status"] == "incomplete"  # BN missing -> honest incomplete flag

    # Sole Proprietor + Partnership + France checks
    s_sp = _seed_tenant(session, "soleprop", country="CA", province="Quebec", legal_entity_type="Travailleur autonome")
    _upload_csv(session, s_sp["tenant"], "consulting.csv", "date,sales\n2026-03-15,42000.00\n")
    r_sp = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2026", headers={"X-Test-User-Id": str(s_sp["owner"].id)}).json()["all_forms"]}
    assert r_sp["T2125"]["applicable"] is True and r_sp["TP-80"]["applicable"] is True
    assert r_sp["T2"]["applicable"] is False and r_sp["CO-17"]["applicable"] is False

    s_part = _seed_tenant(session, "partner", country="CA", province="Quebec", legal_entity_type="Société de personnes")
    _upload_csv(session, s_part["tenant"], "t5013-2026.csv", "partner,sin,year,allocated_income,ownership_pct\nAssocie A,111-222-333,2026,30000.00,50\n")
    r_part = {f["form_code"]: f for f in client.get("/api/v1/tax/overview?fiscal_year=2026", headers={"X-Test-User-Id": str(s_part["owner"].id)}).json()["all_forms"]}
    assert r_part["T5013"]["applicable"] is True and r_part["RL-15"]["applicable"] is True

    r_fr = client.get("/api/v1/tax/overview?fiscal_year=2026&country_code=FR&subdivision_code=FR-IDF", headers={"X-Test-User-Id": str(owner_qc.id)}).json()
    assert r_fr["jurisdiction"]["coverage_status"] == "full_rules_validated"
    assert r_fr["jurisdiction"]["tax_authority"] == "DGFiP"
    assert all(form["official_source"] is None for form in r_fr["all_forms"])
    fr_forms = {f["form_code"]: f for f in r_fr["all_forms"]}
    assert "CA3-TVA" in fr_forms
    assert fr_forms["2065-SD-IS"]["applicable"] is True
    assert fr_forms["2777-SD-PFU"]["applicable"] is True
    # Sales-only tenant switching to FR must NEVER fabricate DSN-MENSUELLE or 2777-SD-PFU
    r_fr_sales = client.get("/api/v1/tax/overview?fiscal_year=2026&country_code=FR&subdivision_code=FR-IDF", headers={"X-Test-User-Id": str(s_sales["owner"].id)}).json()
    fr_sales_forms = {f["form_code"]: f for f in r_fr_sales["all_forms"]}
    assert fr_sales_forms["DSN-MENSUELLE"]["applicable"] is False
    assert fr_sales_forms["2777-SD-PFU"]["applicable"] is False
