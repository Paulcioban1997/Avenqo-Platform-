"""Phase 7 Wave 2 integrity tests: aggregated import detection & unified Documents & Data vault."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.models.base import Base, DatasetStatus, UserRole
from backend.app.models.company import Company
from backend.app.models.dataset import Dataset
from backend.app.models.user import User
from backend.app.services.accounting_dynamic_engine import _is_aggregated_dataset_summary
from backend.app.services.document_vault_service import DocumentVaultService


def _make_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_is_aggregated_dataset_summary_detection() -> None:
    agg_origin = SimpleNamespace(
        source_module="manual",
        description="Ventes",
        extra_data={"origin": "selected_dataset_proposal"},
    )
    agg_desc = SimpleNamespace(
        source_module="dataset_import",
        description="Proposition globale de ventes importées (Superstore-utf8.csv)",
        extra_data={},
    )
    agg_monthly = SimpleNamespace(
        source_module="dataset_import",
        description="Proposition mensuelle — Ventes (export.csv · 2026-11)",
        extra_data={},
    )
    normal_manual = SimpleNamespace(
        source_module="manual",
        description="Facture client #1042",
        extra_data={},
    )
    assert _is_aggregated_dataset_summary(agg_origin) is True
    assert _is_aggregated_dataset_summary(agg_desc) is True
    assert _is_aggregated_dataset_summary(agg_monthly) is True
    assert _is_aggregated_dataset_summary(normal_manual) is False


def test_document_vault_merges_datasets_and_guards_original_invoice(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("DOCUMENT_S3_BUCKET", "")
    monkeypatch.setenv("BACKUP_S3_BUCKET", "")
    db = _make_session()
    company = Company(
        id=uuid4(),
        name="Test Co",
        slug=f"test-co-{uuid4().hex[:6]}",
        email=f"co-{uuid4().hex[:6]}@example.test",
        country="CA",
        city="Montreal",
        timezone="America/Toronto",
        currency_code="CAD",
        industry="retail",
        sector_code="retail",
        subscription_plan="professional",
    )
    owner = User(
        id=uuid4(),
        company_id=company.id,
        email=f"owner-{uuid4().hex[:6]}@example.test",
        first_name="Owner",
        last_name="Test",
        role=UserRole.OWNER,
        password_hash="x",
    )
    db.add_all([company, owner])
    db.flush()

    ds = Dataset(
        company_id=company.id,
        name="Superstore-utf8.csv",
        type="csv",
        source="upload",
        rows_count=9994,
        columns_count=21,
        status=DatasetStatus.READY,
    )
    db.add(ds)
    db.commit()

    svc = DocumentVaultService(db)
    svc._settings.artifact_root = str(tmp_path)  # type: ignore[attr-defined]
    monkeypatch.setattr(svc, "_s3_config", lambda: None)

    inv_doc = svc.store_document(
        company_id=company.id,
        source_module="receipts",
        category="invoice",
        title="Facture originale #1",
        filename="facture-1.pdf",
        content=b"%PDF-1.4\n%fake-pdf",
        mime_type="application/pdf",
        is_original=True,
        uploaded_by_user_id=owner.id,
        skip_upload_scan=True,
    )
    gen_doc = svc.store_document(
        company_id=company.id,
        source_module="manual",
        category="general",
        title="Note interne",
        filename="note.txt",
        content=b"hello world",
        mime_type="text/plain",
        is_original=False,
        uploaded_by_user_id=owner.id,
    )

    merged = svc.list_documents(user=owner, category="all", include_datasets=True)
    assert merged["datasets_count"] == 1
    assert merged["total"] == 3
    item_types = {i["item_type"] for i in merged["items"]}
    assert item_types == {"document", "dataset"}

    updated = svc.update_document_metadata(user=owner, document_id=gen_doc.id, title="Note renommée")
    assert updated.title == "Note renommée"

    svc.set_document_archived(user=owner, document_id=gen_doc.id, archived=True)
    trash = svc.list_documents(user=owner, category="trash", include_datasets=True, include_archived=True)
    assert [i["id"] for i in trash["items"]] == [str(gen_doc.id)]

    with pytest.raises(RuntimeError):
        svc.delete_document_safely(user=owner, document_id=inv_doc.id)

    svc.delete_document_safely(user=owner, document_id=gen_doc.id)
    after_trash = svc.list_documents(user=owner, category="trash", include_datasets=True, include_archived=True)
    assert after_trash["total"] == 0
