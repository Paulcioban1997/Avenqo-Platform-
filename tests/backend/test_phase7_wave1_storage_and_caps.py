"""Phase 6.1 / Phase 7 Wave 1 tests: unlimited public-plan employee accounts, Enterprise annual CAD, and streaming multipart S3 vault."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base, BillingAddon, Company
from backend.app.services.addon_entitlements import paid_capacity_bonus
from backend.app.services.document_vault_service import (
    GIB,
    MIB,
    MULTIPART_CHUNK_BYTES,
    PLAN_MAX_FILE_BYTES,
    PLAN_STORAGE_QUOTA_BYTES,
    TIB,
    DocumentVaultService,
    StorageLimitExceededError,
)
from payments.addons import ADDONS_BY_CODE
from payments.plans import PlanCode, get_plan


@pytest.fixture
def db_session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'wave1.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        yield session


def _company(session, plan: str = "base") -> Company:
    co = Company(
        id=uuid4(),
        name=f"Wave1 {plan}",
        slug=f"wave1-{plan}-{uuid4().hex[:6]}",
        email=f"{uuid4().hex[:8]}@example.test",
        country="CA",
        timezone="America/Toronto",
        industry="retail",
        subscription_plan=plan,
    )
    session.add(co)
    session.commit()
    return co


def test_enterprise_annual_and_unlimited_employee_accounts(db_session):
    ent = get_plan(PlanCode.ENTERPRISE)
    assert ent.monthly_price_cad == 249.99
    assert ent.annual_price_cad == 2499.99
    assert get_plan(PlanCode.BASE).max_users is None
    assert get_plan(PlanCode.PROFESSIONAL).max_users is None

    extra_user = ADDONS_BY_CODE["extra_user"]
    assert extra_user.purchase_enabled is False
    assert extra_user.unavailable_reason == "users_included_unlimited"

    # Historical grandfathered active extra_user addon stays honored
    co = _company(db_session, "base")
    db_session.add(
        BillingAddon(
            company_id=co.id,
            addon_code="extra_user",
            quantity=1,
            status="active",
            billing_interval="month",
        )
    )
    db_session.commit()
    assert paid_capacity_bonus(db_session, co.id)["max_users"] == 1


def test_storage_limits_per_plan(db_session):
    assert PLAN_STORAGE_QUOTA_BYTES["base"] == 500 * GIB
    assert PLAN_STORAGE_QUOTA_BYTES["professional"] == 2 * TIB
    assert PLAN_STORAGE_QUOTA_BYTES["enterprise"] == 100 * TIB
    assert PLAN_MAX_FILE_BYTES["base"] == 250 * MIB
    assert PLAN_MAX_FILE_BYTES["professional"] == 1 * GIB
    assert PLAN_MAX_FILE_BYTES["enterprise"] == 5 * GIB

    co = _company(db_session, "professional")
    q = DocumentVaultService(db_session).storage_quota(co.id)
    assert q["quota_bytes"] == 2 * TIB
    assert q["max_file_bytes"] == 1 * GIB


def test_s3_multipart_streaming_upload_and_abort(db_session, monkeypatch):
    co = _company(db_session, "base")
    svc = DocumentVaultService(db_session)

    fake_s3 = MagicMock()
    fake_s3.create_multipart_upload.return_value = {"UploadId": "mp-123"}
    fake_s3.upload_part.side_effect = [{"ETag": '"e1"'}, {"ETag": '"e2"'}]

    monkeypatch.setattr(
        svc,
        "_s3_config",
        lambda: {"bucket": "avenqo-documents-test", "endpoint": "", "ak": "k", "sk": "s", "region": "auto"},
    )
    monkeypatch.setattr(svc, "_s3_client", lambda _cfg: fake_s3)

    chunks = [b"%PDF-1.4\n" + b"a" * MULTIPART_CHUNK_BYTES, b"b" * 1024, b""]
    idx = {"i": 0}

    async def reader(_n: int) -> bytes:
        val = chunks[idx["i"]]
        idx["i"] += 1
        return val

    doc = asyncio.run(
        svc.store_document_stream(
            company_id=co.id,
            source_module="manual",
            category="invoice",
            title="Large PDF",
            filename="large.pdf",
            read_chunk=reader,
            mime_type="application/pdf",
        )
    )
    assert doc.storage_backend == "s3"
    assert doc.byte_size == len(chunks[0]) + len(chunks[1])
    assert doc.metadata_json.get("multipart") is True
    fake_s3.create_multipart_upload.assert_called_once()
    assert fake_s3.upload_part.call_count == 2
    fake_s3.complete_multipart_upload.assert_called_once()
    fake_s3.abort_multipart_upload.assert_not_called()

    # Now exceed max_file_bytes mid-stream and verify abort_multipart_upload runs
    fake_s3.reset_mock()
    fake_s3.upload_part.side_effect = None
    fake_s3.create_multipart_upload.return_value = {"UploadId": "mp-abort"}
    fake_s3.upload_part.return_value = {"ETag": '"e1"'}
    monkeypatch.setitem(PLAN_MAX_FILE_BYTES, "base", MULTIPART_CHUNK_BYTES + 100)
    idx2 = {"i": 0}
    chunks2 = [b"%PDF-1.4\n" + b"x" * MULTIPART_CHUNK_BYTES, b"y" * 500, b""]

    async def reader2(_n: int) -> bytes:
        val = chunks2[idx2["i"]]
        idx2["i"] += 1
        return val

    with pytest.raises(StorageLimitExceededError):
        asyncio.run(
            svc.store_document_stream(
                company_id=co.id,
                source_module="manual",
                category="invoice",
                title="Too big",
                filename="toobig.pdf",
                read_chunk=reader2,
                mime_type="application/pdf",
            )
        )
    fake_s3.abort_multipart_upload.assert_called_once()
