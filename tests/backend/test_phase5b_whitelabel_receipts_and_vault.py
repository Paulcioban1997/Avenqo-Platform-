"""Phase 5B & 5B.1 certification tests: White-Label Commercial Receipts & Universal Document Vault."""

from __future__ import annotations

import base64
import io
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from pypdf import PdfReader
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.models import (
    Base,
    CommercialSale,
    CommercialSalePayment,
    Company,
    CompanyVaultDocument,
    User,
)
from backend.app.models.base import CompanyStatus, UserRole
from backend.app.services.commercial_receipts_service import CommercialReceiptsService
from backend.app.services.document_vault_service import (
    PLAN_STORAGE_QUOTA_BYTES,
    DocumentVaultService,
    validate_upload_security,
)

# Tiny valid 1x1 PNG logo data URL
_PNG_1X1 = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


@pytest.fixture()
def db_session(tmp_path, monkeypatch):
    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path / "artifacts"))
    monkeypatch.delenv("DOCUMENT_S3_BUCKET", raising=False)
    monkeypatch.delenv("DATASET_S3_BUCKET", raising=False)
    from backend.app.config.settings import get_settings

    get_settings.cache_clear()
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
        get_settings.cache_clear()


def _make_tenant(db, name: str, currency: str, city: str, country: str, plan: str = "professional"):
    c = Company(
        name=name,
        slug=f"wl-{uuid4().hex[:8]}",
        email=f"billing-{uuid4().hex[:6]}@example.com",
        country=country,
        city=city,
        timezone="America/Toronto",
        currency_code=currency,
        industry="retail",
        sector_code="retail",
        subscription_plan=plan,
        status=CompanyStatus.ACTIVE,
        logo_url=_PNG_1X1,
    )
    db.add(c)
    db.flush()
    u = User(
        company_id=c.id,
        email=f"owner-{uuid4().hex[:6]}@example.com",
        password_hash="hash",
        first_name="Owner",
        last_name=name[:10],
        role=UserRole.OWNER,
        is_active=True,
    )
    db.add(u)
    db.commit()
    return c, u


def _pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def test_two_companies_whitelabel_pdfs_zero_platform_branding_and_zero_contamination(db_session):
    co_a, ua = _make_tenant(db_session, "Librairie Nordique", "CAD", "Québec", "Canada")
    co_b, ub = _make_tenant(db_session, "Atelier Lumière Paris", "EUR", "Paris", "France")
    svc = CommercialReceiptsService(db_session)

    # Split payment sale: 7.00 CAD = 5.00 Interac + 2.00 Cash -> 1 sale, 2 payments
    sale_a, created_a = svc.ingest_sale(
        company_id=co_a.id,
        source_provider="pos",
        external_sale_id="POS-A-001",
        invoice_number="INV-NORD-100",
        currency="CAD",
        channel="pos",
        source_mode="realtime",
        establishment_name="Boutique Ste-Foy",
        cashier_register="Caisse 02",
        items=[{"name": "Roman Québec", "quantity": 1, "total_minor": 700}],
        subtotal_minor=700,
        tax_total_minor=0,
        total_minor=700,
        payments=[
            {"method": "interac", "amount_minor": 500, "payment_status": "received", "card_last4": "4821", "auth_code": "A123"},
            {"method": "cash", "amount_minor": 200, "payment_status": "received"},
        ],
    )
    assert created_a is True

    sale_b, created_b = svc.ingest_sale(
        company_id=co_b.id,
        source_provider="shopify",
        external_sale_id="SHP-B-999",
        invoice_number="FAC-PAR-900",
        currency="EUR",
        channel="ecommerce",
        source_mode="historical",
        items=[{"name": "Lampe Laiton", "quantity": 2, "total_minor": 12000}],
        taxes=[{"name": "TVA 20%", "amount_minor": 2400}],
        subtotal_minor=12000,
        tax_total_minor=2400,
        total_minor=14400,
        payments=[{"method": "card", "amount_minor": 14400, "payment_status": "bank_settled", "card_last4": "9012"}],
    )
    assert created_b is True

    # Freeze snapshot check: rename Company A AFTER issuance -> historical PDF keeps original name!
    co_a.name = "Librairie Renommée Plus Tard"
    db_session.commit()

    # Check all 3 formats (58mm, 80mm, A4) and payment slip
    for fmt in ("thermal_58mm", "thermal_80mm", "a4"):
        pdf_a, _, doc_a = svc.render_and_archive_pdf(
            company_id=co_a.id,
            sale_id=sale_a.id,
            document_kind="invoice_client",
            page_format=fmt,
            actor_user_id=ua.id,
        )
        txt_a = _pdf_text(pdf_a)
        assert "Librairie Nordique" in txt_a
        assert "Librairie Renommée" not in txt_a
        assert "Atelier Lumière" not in txt_a
        assert "7,00 CAD" in txt_a
        assert "5,00 CAD" in txt_a
        assert "2,00 CAD" in txt_a
        assert "avenqo" not in txt_a.lower()
        assert "marché boréal" not in txt_a.lower()
        assert doc_a is not None

    pdf_b, _, _ = svc.render_and_archive_pdf(
        company_id=co_b.id,
        sale_id=sale_b.id,
        document_kind="invoice_merchant",
        page_format="a4",
        actor_user_id=ub.id,
    )
    txt_b = _pdf_text(pdf_b)
    assert "Atelier Lumière Paris" in txt_b
    assert "144,00 EUR" in txt_b
    assert "Librairie Nordique" not in txt_b
    assert "avenqo" not in txt_b.lower()
    assert "marché boréal" not in txt_b.lower()

    # Payment slip PDF
    slip_pdf, _, _ = svc.render_and_archive_pdf(
        company_id=co_a.id,
        sale_id=sale_a.id,
        document_kind="payment_slip_client",
        page_format="thermal_80mm",
        actor_user_id=ua.id,
    )
    slip_txt = _pdf_text(slip_pdf)
    assert "RELEVÉ DE TRANSACTION" in slip_txt
    assert "4821" in slip_txt
    assert "avenqo" not in slip_txt.lower()

    # Strict cross-tenant isolation
    with pytest.raises(FileNotFoundError):
        svc.render_and_archive_pdf(company_id=co_b.id, sale_id=sale_a.id)

    # Realtime vs historical strict mode separation
    assert len(svc.list_sales(company_id=co_a.id, source_mode="realtime")["items"]) == 1
    assert len(svc.list_sales(company_id=co_a.id, source_mode="historical")["items"]) == 0
    assert len(svc.list_sales(company_id=co_b.id, source_mode="historical")["items"]) == 1
    assert len(svc.list_sales(company_id=co_b.id, source_mode="realtime")["items"]) == 0


def test_idempotency_refunds_and_pci_pan_rejection(db_session):
    co, _ = _make_tenant(db_session, "Café Saint-Denis", "CAD", "Montréal", "Canada")
    svc = CommercialReceiptsService(db_session)

    # Duplicate webhook ingestion returns same sale & zero duplicates
    s1, created1 = svc.ingest_sale(
        company_id=co.id,
        source_provider="square",
        external_sale_id="DUP-1",
        invoice_number="INV-DUP-1",
        currency="CAD",
        items=[{"name": "Latte", "quantity": 1, "total_minor": 650}],
        subtotal_minor=650,
        total_minor=650,
        payments=[{"method": "card", "amount_minor": 650, "card_last4": "1111"}],
    )
    s2, created2 = svc.ingest_sale(
        company_id=co.id,
        source_provider="square",
        external_sale_id="DUP-1",
        invoice_number="INV-DUP-1",
        currency="CAD",
        items=[{"name": "Latte", "quantity": 1, "total_minor": 650}],
        subtotal_minor=650,
        total_minor=650,
        payments=[{"method": "card", "amount_minor": 650, "card_last4": "1111"}],
    )
    assert created1 is True
    assert created2 is False
    assert s1.id == s2.id
    assert len(db_session.scalars(select(CommercialSale)).all()) == 1
    assert len(db_session.scalars(select(CommercialSalePayment)).all()) == 1

    # Partial then full refund
    r1 = svc.apply_refund(company_id=co.id, sale_id=s1.id, refund_minor=250)
    assert r1["status"] == "partially_refunded"
    r2 = svc.apply_refund(company_id=co.id, sale_id=s1.id, refund_minor=400)
    assert r2["status"] == "refunded"
    assert r2["refunded_minor"] == 650

    # Strict PCI guard: reject full PAN and CVV
    with pytest.raises(ValueError):
        svc.ingest_sale(
            company_id=co.id,
            source_provider="pos",
            external_sale_id="BAD-PAN",
            invoice_number="INV-BAD",
            currency="CAD",
            items=[],
            total_minor=100,
            payments=[{"method": "card", "amount_minor": 100, "card_number": "4111111111111111"}],
        )
    with pytest.raises(ValueError):
        svc.ingest_sale(
            company_id=co.id,
            source_provider="pos",
            external_sale_id="BAD-CVV",
            invoice_number="INV-BAD-2",
            currency="CAD",
            items=[],
            total_minor=100,
            payments=[{"method": "card", "amount_minor": 100, "cvv": "123"}],
        )


def test_document_vault_security_quotas_signed_urls_and_bulk_zip(db_session, monkeypatch):
    co_a, ua = _make_tenant(db_session, "Co A Vault", "CAD", "Montréal", "Canada", plan="base")
    co_b, ub = _make_tenant(db_session, "Co B Vault", "USD", "New York", "USA", plan="professional")
    vault = DocumentVaultService(db_session)

    # Quotas match founder specification
    assert vault.storage_quota(co_a.id)["quota_bytes"] == PLAN_STORAGE_QUOTA_BYTES["base"]
    assert vault.storage_quota(co_b.id)["quota_bytes"] == PLAN_STORAGE_QUOTA_BYTES["professional"]

    # Refuse colliding with BACKUP_S3_BUCKET
    monkeypatch.setenv("DOCUMENT_S3_BUCKET", "my-pg-backups")
    monkeypatch.setenv("BACKUP_S3_BUCKET", "my-pg-backups")
    with pytest.raises(RuntimeError):
        vault.storage_quota(co_a.id)
    monkeypatch.delenv("DOCUMENT_S3_BUCKET", raising=False)
    monkeypatch.delenv("BACKUP_S3_BUCKET", raising=False)

    # Block dangerous files
    with pytest.raises(ValueError):
        validate_upload_security("malware.exe", "application/octet-stream", b"MZ\x90\x00")
    with pytest.raises(ValueError):
        validate_upload_security("xss.svg", "image/svg+xml", b"<svg onload=alert(1)></svg>")
    with pytest.raises(ValueError):
        validate_upload_security("fake.pdf", "application/pdf", b"<html><script>bad</script></html>")

    # Store original doc + new version + download bulk ZIP
    d1 = vault.store_document(
        company_id=co_a.id,
        source_module="manual",
        category="invoice",
        title="Facture originale fournisseur",
        filename="fournisseur.pdf",
        content=b"%PDF-1.4 original content",
        mime_type="application/pdf",
        is_original=True,
        uploaded_by_user_id=ua.id,
    )
    d2 = vault.store_document(
        company_id=co_a.id,
        source_module="manual",
        category="invoice",
        title="Facture v2",
        filename="fournisseur-v2.pdf",
        content=b"%PDF-1.4 updated content",
        mime_type="application/pdf",
        parent_document_id=d1.id,
        uploaded_by_user_id=ua.id,
    )
    assert d1.is_original is True
    assert d2.version_number == 2

    # Signed token works, tampering fails
    tok = vault.create_signed_download_token(ua, d1.id, ttl_seconds=120)
    resolved_doc, resolved_bytes = vault.resolve_signed_token(tok)
    assert resolved_doc.id == d1.id
    assert resolved_bytes == b"%PDF-1.4 original content"
    with pytest.raises(PermissionError):
        vault.resolve_signed_token(tok[:-1] + ("0" if tok[-1] != "0" else "1"))

    # Cross-tenant isolation on vault download & bulk ZIP
    with pytest.raises(FileNotFoundError):
        vault.get_document_bytes(ub, d1.id)
    zip_b = vault.build_zip(ub, [d1.id, d2.id])
    with zipfile.ZipFile(io.BytesIO(zip_b)) as zf:
        assert zf.namelist() == []

    zip_a = vault.build_zip(ua, [d1.id, d2.id])
    with zipfile.ZipFile(io.BytesIO(zip_a)) as zf:
        assert sorted(zf.namelist()) == ["fournisseur-v2.pdf", "fournisseur.pdf"]

def test_historical_receipts_require_selected_tenant_source_and_confirmed_currency(db_session, monkeypatch):
    from types import SimpleNamespace
    from backend.app.models import Dataset, DatasetStatus, RetailActiveSource

    own, _ = _make_tenant(db_session, "Own", "CAD", "Montreal", "CA")
    other, _ = _make_tenant(db_session, "Other", "EUR", "Paris", "FR")
    source = Dataset(company_id=own.id, name="restaurant-export.xlsx", type="xlsx", source="unused", status=DatasetStatus.READY)
    foreign = Dataset(company_id=other.id, name="foreign.csv", type="csv", source="unused", status=DatasetStatus.READY)
    db_session.add_all([source, foreign])
    db_session.flush()
    service = CommercialReceiptsService(db_session)
    assert service._resolve_active_historical_dataset(own.id) is None
    assert service._load_dataset_orders(company_id=own.id, identity_snapshot={}, dataset_id_filter=str(foreign.id)) == []
    db_session.add(RetailActiveSource(company_id=own.id, source_type="dataset", dataset_id=source.id))
    db_session.commit()
    rows = [
        {"ticket": "R1", "montant": "12.30", "monnaie": "CAD", "article": "Repas"},
        {"ticket": "R1", "montant": "2.70", "monnaie": "CAD", "article": "Boisson"},
        {"ticket": "R2", "montant": "11", "monnaie": "EUR", "article": "Repas"},
        {"ticket": "R2", "montant": "10", "monnaie": "CAD", "article": "Repas"},
        {"ticket": "R3", "montant": "5", "monnaie": "", "article": "Repas"},
    ]
    prepared = SimpleNamespace(company_id=own.id, dataset_id=source.id,
        canonical_columns={"ticket": "order_id", "montant": "total_amount", "monnaie": "currency", "article": "product_name"}, rows=rows)
    stub = SimpleNamespace(get_prepared_dataset=lambda tenant, dataset_id: prepared)
    monkeypatch.setattr("backend.app.dependencies.datasets.build_company_dataset_ingestion_service", lambda db: stub)
    orders = service._load_dataset_orders(company_id=own.id, identity_snapshot={})
    assert len(orders) == 1
    assert orders[0]["external_sale_id"] == "R1"
    assert orders[0]["currency"] == "CAD"
    assert orders[0]["total_minor"] == 1500
    assert orders[0]["payments"] == []
    assert service._load_dataset_orders(company_id=own.id, identity_snapshot={}, dataset_id_filter="not-a-uuid") == []
    assert service._load_dataset_orders(company_id=own.id, identity_snapshot={}, dataset_id_filter=str(foreign.id)) == []


def test_ambiguous_amount_columns_require_explicit_customer_mapping(db_session):
    from backend.app.dependencies.datasets import build_company_dataset_ingestion_service
    from backend.app.models import DatasetStatus
    from backend.app.services.company_dataset_ingestion_service import InvalidMappingError
    from shared.ai_engine.contracts import TenantContext

    company, user = _make_tenant(db_session, "Mapping review", "CAD", "Montreal", "Canada")
    tenant = TenantContext(company_id=company.id, user_id=user.id)
    service = build_company_dataset_ingestion_service(db_session)
    dataset = service.upload(tenant, "retail", "orders.csv", b"order_id,gross_amount,net_amount,currency\nA,15.00,10.00,CAD\nB,30.00,20.00,CAD\n")
    assert dataset.status == DatasetStatus.MAPPING_REQUIRED
    assert not dataset.mapping.approved
    assert {"canonical_field": "total_amount", "columns": ["gross_amount", "net_amount"]} in dataset.mapping.mapping_json["required_confirmation"]
    with pytest.raises(InvalidMappingError):
        service.submit_mapping(tenant, dataset.id, {})
    assert service.get(tenant, dataset.id).status == DatasetStatus.MAPPING_REQUIRED
    service.reconcile_existing(tenant)
    assert service.get(tenant, dataset.id).status == DatasetStatus.MAPPING_REQUIRED
    dataset = service.submit_mapping(tenant, dataset.id, {"gross_amount": "total_amount"})
    assert dataset.status == DatasetStatus.READY
    assert dataset.mapping.approved
    assert dataset.mapping.mapping_json["required_confirmation"] == []
    assert dataset.mapping.mapping_json["accepted"]["gross_amount"] == "total_amount"
    assert "net_amount" not in dataset.mapping.mapping_json["accepted"]


def test_cross_currency_payments_require_reconciliation_and_keep_pdf_currency(db_session):
    company, owner = _make_tenant(db_session, "Currency QA", "CAD", "Montréal", "Canada")
    service = CommercialReceiptsService(db_session)
    sale, created = service.ingest_sale(
        company_id=company.id,
        source_provider="pos",
        external_sale_id="QA-FX-001",
        invoice_number="QA-FX-001",
        currency="CAD",
        channel="pos",
        source_mode="realtime",
        items=[{"name": "Synthetic QA", "quantity": 1, "total_minor": 1000}],
        subtotal_minor=1000,
        total_minor=1000,
        payments=[
            {"method": "cash", "amount_minor": 200, "currency": "CAD", "payment_status": "received"},
            {"method": "card", "amount_minor": 9000, "currency": "JPY", "payment_status": "received"},
        ],
    )
    assert created is True
    assert sale.status == "partially_paid"
    for fmt in ("thermal_58mm", "thermal_80mm", "a4"):
        document, _, _ = service.render_and_archive_pdf(
            company_id=company.id,
            sale_id=sale.id,
            document_kind="invoice_client",
            page_format=fmt,
            actor_user_id=owner.id,
        )
        text = _pdf_text(document)
        assert "10,00 CAD" in text
        assert "2,00 CAD" in text
        assert "9000 JPY" in text
        assert "90,00 CAD" not in text
