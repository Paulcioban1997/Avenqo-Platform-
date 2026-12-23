"""Lot 1 tests: OCR preview (TIFF/WEBP), export (DOCX/PDF/TXT), manual field corrections, credit packs."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.config.settings import get_settings
from backend.app.database import get_db
from backend.app.dependencies.auth import get_current_identity, get_tenant_context
from backend.app.dependencies.subscription import require_active_subscription
from backend.app.models import (
    AICreditPackOffer,
    Base,
    BillingAccount,
    Company,
    CompanyModule,
    CompanyModuleStatus,
    Module,
    TenantDocument,
    User,
    UserRole,
)
from backend.app.services.billing_service import BillingService
from backend.app.services.document_original_preview import render_office_original
from backend.main import create_application
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def db_session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'lot1.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        yield session


def test_render_tiff_and_webp_preview_returns_safe_html(tmp_path: Path) -> None:
    for ext, fmt in ((".tiff", "TIFF"), (".webp", "WEBP")):
        p = tmp_path / f"scan{ext}"
        img = Image.new("RGB", (64, 48), color=(12, 120, 220))
        img.save(p, format=fmt)
        html = render_office_original(p)
        assert "data:image/png;base64," in html
        assert "<script" not in html.lower()


def test_list_credit_packs_filters_disabled_legacy_offers(db_session) -> None:
    company = Company(
        id=uuid.uuid4(),
        name="Pack Filter Test",
        slug=f"pack-filter-{uuid.uuid4().hex[:6]}",
        email="owner@packfilter.example",
        country="CA",
        timezone="America/Toronto",
        industry="retail",
        subscription_plan="base",
    )
    db_session.add(company)
    db_session.add_all([
        AICreditPackOffer(code="starter_1000_v1", name="Legacy", credits=1000, price_cents=1000, enabled=False),
        AICreditPackOffer(code="credits_6500", name="Starter", credits=6500, price_cents=1999, enabled=True),
        AICreditPackOffer(code="credits_25000", name="Growth", credits=25000, price_cents=6999, enabled=True),
        AICreditPackOffer(code="credits_65000", name="Scale", credits=65000, price_cents=12999, enabled=True),
    ])
    db_session.commit()

    packs = BillingService(db_session, None, get_settings(), None, None).list_credit_packs(company.id, "base")
    assert [p["code"] for p in packs] == ["credits_6500", "credits_25000", "credits_65000"]
    assert [p["price_cents"] for p in packs] == [1999, 6999, 12999]


def test_ocr_export_and_field_corrections_preserve_isolation(db_session) -> None:
    comp_a = Company(id=uuid.uuid4(), name="OCR Co A", slug=f"ocra-{uuid.uuid4().hex[:6]}", email="a@ocr.example", country="CA", timezone="America/Toronto", industry="retail", subscription_plan="professional")
    comp_b = Company(id=uuid.uuid4(), name="OCR Co B", slug=f"ocrb-{uuid.uuid4().hex[:6]}", email="b@ocr.example", country="CA", timezone="America/Toronto", industry="retail", subscription_plan="professional")
    db_session.add_all([comp_a, comp_b])
    db_session.flush()

    now = datetime.now(timezone.utc)
    user_a = User(id=uuid.uuid4(), company_id=comp_a.id, email=f"u_a_{uuid.uuid4().hex[:6]}@ocr.example", password_hash="x", first_name="A", last_name="T", role=UserRole.OWNER, is_active=True, email_verified_at=now)
    user_b = User(id=uuid.uuid4(), company_id=comp_b.id, email=f"u_b_{uuid.uuid4().hex[:6]}@ocr.example", password_hash="x", first_name="B", last_name="T", role=UserRole.OWNER, is_active=True, email_verified_at=now)
    db_session.add_all([user_a, user_b])
    ocr_module = Module(id=uuid.uuid4(), name="OCR AI", code="ocr", is_active=True)
    db_session.add(ocr_module)
    db_session.flush()
    for c in (comp_a, comp_b):
        db_session.add(BillingAccount(company_id=c.id, plan_code="professional", status="active", current_period_end=now + timedelta(days=30)))
        db_session.add(CompanyModule(company_id=c.id, module_id=ocr_module.id, activated_at=now, status=CompanyModuleStatus.ACTIVE))

    doc = TenantDocument(
        company_id=comp_a.id,
        uploaded_by_user_id=user_a.id,
        kind="ocr",
        filename="facture_test.pdf",
        content_type="application/pdf",
        byte_size=123,
        sha256="0" * 64,
        extracted_text="Facture F-2026-001 Total 150.00 CAD",
        classification="invoice",
        analysis_json=json.dumps({"fields": {"invoice_number": "F-2026-001", "total": "150.00"}}),
        storage_path=None,
    )
    db_session.add(doc)
    db_session.commit()

    current = {"user": user_a, "company": comp_a}
    app = create_application()
    app.dependency_overrides[get_db] = lambda: (yield db_session)
    app.dependency_overrides[get_current_identity] = lambda: SimpleNamespace(user=current["user"], company=current["company"])
    app.dependency_overrides[get_tenant_context] = lambda: TenantContext(company_id=current["company"].id)
    app.dependency_overrides[require_active_subscription] = lambda: None
    client = TestClient(app)

    # Manual field correction by owner A
    res = client.patch(
        f"/api/v1/ocr/documents/{doc.id}/fields",
        json={"fields": {"total": "155.00", "vendor": "Fournisseur Test"}},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["analysis"]["fields"]["total"] == "155.00"
    assert data["analysis"]["fields"]["vendor"] == "Fournisseur Test"

    # Exports: TXT, DOCX, PDF
    txt = client.get(f"/api/v1/ocr/documents/{doc.id}/export?format=txt")
    assert txt.status_code == 200 and b"155.00" in txt.content
    docx = client.get(f"/api/v1/ocr/documents/{doc.id}/export?format=docx")
    assert docx.status_code == 200 and docx.content[:2] == b"PK"
    pdf = client.get(f"/api/v1/ocr/documents/{doc.id}/export?format=pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    # Tenant B isolation: 404 on patch & export
    current["user"] = user_b
    current["company"] = comp_b
    assert client.patch(
        f"/api/v1/ocr/documents/{doc.id}/fields",
        json={"fields": {"total": "0.01"}},
    ).status_code == 404
    assert client.get(f"/api/v1/ocr/documents/{doc.id}/export?format=txt").status_code == 404
