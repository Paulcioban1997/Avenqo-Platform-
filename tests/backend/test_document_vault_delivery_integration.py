"""Router + real ORM + local physical bytes; no hosted provider certification."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.models import Base, Company, User
from backend.app.models.base import UserRole
from backend.app.models.commercial_documents import CompanyVaultDocument
from backend.app.routers.document_vault import router
from backend.app.services.document_vault_service import DocumentVaultService


@pytest.fixture
def vault(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCUMENT_ANTIVIRUS_REQUIRED", "0")
    monkeypatch.setattr(DocumentVaultService, "_signing_secret", lambda self: b"unit-fixture-signing-key")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    data = b"%PDF-1.7\nfixture only\n"
    path = tmp_path / "fixture.pdf"
    path.write_bytes(data)
    with Session(engine) as db:
        companies = [
            Company(name=f"Vault Test {i}", slug=f"vault-{i}", email=f"vault-{i}@example.test",
                    country="CA", timezone="America/Toronto", industry="Retail", subscription_plan="enterprise",
                    currency_code="CAD")
            for i in range(2)
        ]
        db.add_all(companies)
        db.flush()
        owners = [
            User(company_id=c.id, first_name="Test", last_name="Owner", email=f"owner-{i}@example.test",
                 password_hash="not-a-login", role=UserRole.OWNER, is_active=True)
            for i, c in enumerate(companies)
        ]
        db.add_all(owners)
        db.flush()
        def document(company, actor, **overrides):
            values = dict(company_id=company.id, source_module="manual", category="general",
                          document_kind="upload", title="Sample", filename="fixture.pdf", mime_type="application/pdf",
                          byte_size=len(data), sha256_hex=sha256(data).hexdigest(), storage_backend="local_volume",
                          storage_key=str(path), uploaded_by_user_id=actor.id, visibility_roles_json=["owner"],
                          metadata_json={"scan_status":"signature_clean"})
            values.update(overrides)
            return CompanyVaultDocument(**values)
        own = document(companies[0], owners[0])
        foreign = document(companies[1], owners[1])
        trashed = document(companies[0], owners[0], deleted_at=datetime.now(timezone.utc))
        pending = document(companies[0], owners[0], document_kind="multipart_pending")
        quarantined = document(companies[0], owners[0], metadata_json={"scan_status":"quarantined"})
        active_legacy = document(companies[0], owners[0], mime_type="text/html", filename="unsafe\r\nfile.html")
        docs = [own, foreign, trashed, pending, quarantined, active_legacy]
        db.add_all(docs)
        db.commit()
        actor_id = owners[0].id
        ids = [doc.id for doc in docs]

    def fixture_db():
        with Session(engine) as db:
            yield db

    def fixture_identity(db: Session = Depends(get_db)):
        return CurrentIdentity(auth_session=None, user=db.get(User, actor_id), raw_token="fixture")

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = fixture_db
    app.dependency_overrides[get_current_identity] = fixture_identity
    with TestClient(app) as client:
        yield client, engine, actor_id, ids, data
    engine.dispose()


def url(doc_id, suffix):
    return f"/api/v1/documents-vault/{doc_id}/{suffix}"


def test_download_scope_and_grant_scope(vault):
    client, _, _, ids, data = vault
    own, foreign, trashed, pending, quarantined, _ = ids
    response = client.get(url(own, "download"))
    assert response.status_code == 200 and response.content == data
    assert response.headers["content-length"] == str(len(data))
    assert response.headers["cache-control"] == "private, no-store"
    for doc in (foreign, trashed, pending):
        assert client.get(url(doc, "download")).status_code == 404
        assert client.post(url(doc, "signed-url")).status_code == 404
    assert client.get(url(quarantined, "download")).status_code == 403
    assert client.post(url(quarantined, "signed-url")).status_code == 403
    signed = client.post(url(own, "signed-url")).json()["url"]
    assert client.get(signed).content == data
    assert client.get(signed.replace(str(own), str(foreign))).status_code == 403


@pytest.mark.parametrize("change,status", [
    ("deactivate", 403), ("platform", 403), ("role", 404), ("quarantine", 403), ("trash", 404),
])
def test_signed_grant_rechecks_current_database_state(vault, change, status):
    client, engine, actor_id, ids, _ = vault
    own = ids[0]
    signed = client.post(url(own, "signed-url")).json()["url"]
    assert client.get(signed).status_code == 200
    with Session(engine) as db:
        if change == "deactivate":
            db.get(User, actor_id).is_active = False
        elif change == "platform":
            db.get(User, actor_id).is_platform_admin = True
        elif change == "role":
            db.get(User, actor_id).role = UserRole.USER
        elif change == "quarantine":
            db.get(CompanyVaultDocument, own).metadata_json = {"scan_status":"quarantined"}
        else:
            db.get(CompanyVaultDocument, own).deleted_at = datetime.now(timezone.utc)
        db.commit()
    assert client.get(signed).status_code == status


def test_active_legacy_mime_is_attachment_and_header_safe(vault):
    client, _, _, ids, data = vault
    signed = client.post(url(ids[-1], "signed-url")).json()["url"]
    response = client.get(signed)
    assert response.status_code == 200 and response.content == data
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert "\r" not in response.headers["content-disposition"] and "\n" not in response.headers["content-disposition"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_zip_rejects_oversized_batch_before_reading(vault, monkeypatch):
    client, _, _, ids, data = vault
    monkeypatch.setattr("backend.app.services.document_vault_service.MAX_BUFFERED_DOWNLOAD_BYTES", len(data) - 1)
    response = client.post("/api/v1/documents-vault/bulk-zip", json={"document_ids":[str(ids[0])]})
    assert response.status_code == 413
    # The individually streamed download remains available.
    assert client.get(url(ids[0], "download")).content == data
