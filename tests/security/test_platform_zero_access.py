"""Real authentication dependency: operator status overrides every tenant role."""
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.permission_grants import effective_permissions
from backend.app.core.platform_privacy import PLATFORM_ROLES
from backend.app.database import get_db
from backend.app.dependencies.auth import get_auth_service
from backend.app.models import Base, Company, User, UserRole, BillingInvoice
from backend.app.routers import auth, accounting, datasets, hr, live_intelligence, ai_chat, tax, platform_admin, secure_downloads, documents
from backend.app.services.tenant_rls import apply_platform_rls, apply_tenant_rls, set_rls_bypass


@pytest.fixture
def platform_client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'privacy.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        companies = []
        for name in ("Alpha", "Beta"):
            company = Company(name=name, slug=name.lower(), email=f"private-{name}@example.test", country="CA", industry="Transport", timezone="America/Toronto", subscription_plan="pro")
            db.add(company); db.flush(); companies.append(company)
        user = User(company_id=companies[0].id, first_name="Platform", last_name="Operator", email="operator@example.com", password_hash="test-only", role=UserRole.OWNER, is_active=True, is_platform_admin=True)
        db.add(user); db.commit()
        app = FastAPI()
        for router in (auth.router, accounting.router, datasets.router, hr.router, live_intelligence.router, ai_chat.router, tax.router, platform_admin.router, secure_downloads.router, documents.ocr_router):
            app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_auth_service] = lambda: SimpleNamespace(authenticate=lambda token: (SimpleNamespace(), user))
        with TestClient(app) as client:
            client.headers["Authorization"] = "Bearer test-only"
            yield client, db, user, companies


@pytest.mark.parametrize("method,path", [
    ("GET", "/accounting/overview"), ("GET", "/accounting/export"),
    ("GET", "/accounting/invoices"), ("GET", "/tax/overview"),
    ("GET", "/tax/export/pack"), ("GET", "/datasets/sources"),
    ("GET", "/datasets"), ("GET", "/hr/employees"),
    ("GET", "/live/dashboard"), ("GET", "/live/stream?once=true"),
    ("GET", "/ai/chat/conversations"), ("POST", "/auth/switch-tenant"),
    ("GET", "/secure-downloads/previously-issued-token"),
    ("GET", "/ocr/documents/00000000-0000-0000-0000-000000000001/original"),
    ("GET", "/ocr/documents/00000000-0000-0000-0000-000000000001/preview"),
])
def test_operator_cannot_read_business_routes_even_with_company_id(platform_client, method, path):
    client, db, user, companies = platform_client
    for company in companies:
        response = client.request(method, "/api/v1" + path, params={"company_id": str(company.id)}, json={"company_id": str(company.id)})
        assert response.status_code == 403, (path, response.text)
        assert response.json()["detail"] == "platform_business_access_forbidden"


def test_platform_identity_and_overview_never_serialize_private_company_fields(platform_client):
    client, db, user, companies = platform_client
    db.add(BillingInvoice(company_id=companies[1].id, stripe_invoice_id="private-provider-id", status="paid", currency="cad", subtotal=500, total=500, amount_due=0, amount_paid=500, issued_at=datetime.now(timezone.utc)))
    db.commit()
    identity = client.get("/api/v1/auth/me")
    assert identity.status_code == 200
    assert identity.json()["organizations"] == []
    assert identity.json()["user"]["permissions"] == []
    assert identity.json()["company"]["name"] == "PMC Solutions AI Inc."
    response = client.get("/api/v1/platform/overview")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["companies_count"] == 2
    assert body["avenqo_collected_revenue"] == [{"currency": "cad", "amount_minor": 500}]
    assert body["business_access"] is False and body["impersonation"] is False
    assert "private-" not in response.text
    assert all(set(row) == {"id", "name", "country", "sector", "plan"} for row in body["companies"])


def test_tenant_owner_cannot_access_platform_metadata(platform_client):
    client, db, user, companies = platform_client
    user.is_platform_admin = False
    assert client.get("/api/v1/platform/overview").status_code == 403


@pytest.mark.parametrize("role", sorted(PLATFORM_ROLES))
def test_platform_role_alone_cancels_tenant_permissions(role):
    user = SimpleNamespace(is_platform_admin=False, platform_role=role, role=UserRole.OWNER, permission_grants=["data:read", "accounting:read"])
    assert not effective_permissions(user)


def test_platform_db_context_cannot_rebind_tenant_or_bypass():
    db = SimpleNamespace(info={})
    apply_platform_rls(db)
    with pytest.raises(PermissionError):
        apply_tenant_rls(db, uuid4())
    with pytest.raises(PermissionError):
        set_rls_bypass(db, enabled=True)


def test_ai_and_voice_reject_operator_before_reading_business_data(platform_client):
    from backend.app.ai.tools.authorization import ToolAuthorizationPolicy
    from backend.app.ai.tools.exceptions import ToolAuthorizationError
    from backend.app.voice.tool_guard import VoiceToolGuard, VoiceToolDenied
    from shared.ai_engine.contracts import TenantContext
    client, db, user, companies = platform_client
    tenant = TenantContext(company_id=companies[0].id, user_id=user.id)
    context = SimpleNamespace(user_id=user.id, tenant=tenant, voice_path=False, permissions=frozenset({"data:read"}))
    with pytest.raises(ToolAuthorizationError):
        ToolAuthorizationPolicy(db, SimpleNamespace()).authorize(SimpleNamespace(name="search_documents"), context)
    with pytest.raises(VoiceToolDenied, match="platform_business_access_forbidden"):
        VoiceToolGuard(db).authorize(tenant, "get_company_summary", {"data:read"}, user_id=user.id)


@pytest.mark.asyncio
async def test_voice_websocket_rejects_operator_before_loading_conversation(monkeypatch):
    from backend.app.routers import ai_voice
    from unittest.mock import AsyncMock, Mock
    user_id, tenant_id = uuid4(), uuid4()
    monkeypatch.setattr(ai_voice, "decode_access_token", lambda token: {
        "sub": str(user_id), "tenant_id": str(tenant_id), "session_id": str(uuid4()),
    })
    bind = Mock()
    monkeypatch.setattr(ai_voice, "apply_tenant_rls", bind)
    db = SimpleNamespace(get=Mock(return_value=SimpleNamespace(is_platform_admin=True)), scalar=Mock())
    ws = SimpleNamespace(headers={"authorization": "Bearer test-only"}, close=AsyncMock())
    await ai_voice._stream_session(ws, uuid4(), db, None)
    ws.close.assert_awaited_once_with(code=4403)
    db.scalar.assert_not_called()
    bind.assert_not_called()


def test_owner_provisioning_is_explicit_verified_and_preserves_tenants(platform_client):
    from scripts.provision_sandbox_platform_owner import provision
    from backend.app.models import AuthSession
    from datetime import timedelta
    client, db, user, companies = platform_client
    user.is_platform_admin = False
    with pytest.raises(ValueError):
        provision(db, user.email, apply=True)
    assert user.is_platform_admin is False
    user.email_verified_at = datetime.now(timezone.utc)
    now = datetime.now(timezone.utc)
    session = AuthSession(user_id=user.id, token_hash="synthetic-session-hash", created_at=now, expires_at=now + timedelta(hours=1))
    db.add(session); db.commit()
    old_hash, old_company = user.password_hash, user.company_id
    assert provision(db, user.email) == "verified_account_found_no_changes"
    assert user.is_platform_admin is False and session.revoked_at is None
    assert provision(db, user.email, apply=True) == "platform_owner_assigned_reauthentication_required"
    db.refresh(session)
    assert session.revoked_at is not None
    assert user.password_hash == old_hash and user.company_id == old_company
    assert user.platform_role == "PLATFORM_SUPER_ADMIN"
    assert not effective_permissions(user)
    assert all(db.get(Company, company.id) is not None for company in companies)
