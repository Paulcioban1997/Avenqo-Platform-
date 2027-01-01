"""Real authentication dependency: operator status overrides every tenant role."""
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.permission_grants import effective_permissions
from backend.app.core.platform_privacy import PLATFORM_ROLES, enforce_platform_route
from backend.app.database import get_db
from backend.app.dependencies.auth import get_auth_service
from backend.app.models import (
    Base,
    Company,
    PlatformCompanyClassification,
    PlatformCompanyClassificationEvent,
    User,
    UserRole,
    BillingInvoice,
    AuditLogEntry,
)
from backend.app.routers import auth, accounting, crm, datasets, documents, employees, hr, live_intelligence, ai_chat, tax, platform_admin, secure_downloads, security, voice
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
        user = User(company_id=companies[0].id, first_name="Platform", last_name="Operator", email="operator@example.com", password_hash="test-only", role=UserRole.OWNER, is_active=True, is_platform_admin=True, platform_role="PLATFORM_FINANCE")
        db.add(user); db.commit()
        app = FastAPI()
        for router in (auth.router, accounting.router, datasets.router, hr.router, live_intelligence.router, ai_chat.router, tax.router, platform_admin.router, secure_downloads.router, documents.ocr_router, documents.legal_router, employees.router, crm.router, voice.router, security.router):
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
    ("GET", "/ocr/documents"),
    ("GET", "/legal/documents"),
    ("GET", "/crm/clients"),
    ("GET", "/employees"),
    ("GET", "/tax/establishments"),
    ("GET", "/voice/business-profile"),
    ("GET", "/voice/auth/audit"),
])
def test_operator_cannot_read_business_routes_even_with_company_id(platform_client, method, path):
    client, db, user, companies = platform_client
    for company in companies:
        response = client.request(method, "/api/v1" + path, params={"company_id": str(company.id)}, json={"company_id": str(company.id)})
        assert response.status_code == 403, (path, response.text)
        assert response.json()["detail"] == "platform_business_access_forbidden"


def test_platform_identity_and_overview_never_serialize_private_company_fields(platform_client):
    client, db, user, companies = platform_client
    now = datetime.now(timezone.utc)
    db.add(PlatformCompanyClassification(company_id=companies[1].id, classification="commercial"))
    db.add(BillingInvoice(company_id=companies[1].id, stripe_invoice_id="private-provider-id", status="paid", currency="cad", subtotal=500, total=500, amount_due=0, amount_paid=500, paid_at=now, stripe_livemode=True, issued_at=now))
    db.add(BillingInvoice(company_id=companies[1].id, stripe_invoice_id="test-mode-invoice", status="paid", currency="cad", subtotal=900, total=900, amount_due=0, amount_paid=900, paid_at=now, stripe_livemode=False, issued_at=now))
    db.add(BillingInvoice(company_id=companies[1].id, stripe_invoice_id="live-usd-invoice", status="paid", currency="usd", subtotal=1200, total=1200, amount_due=0, amount_paid=1200, paid_at=now, stripe_livemode=True, issued_at=now))
    db.add(BillingInvoice(company_id=companies[0].id, stripe_invoice_id="unclassified-live-invoice", status="paid", currency="cad", subtotal=4000, total=4000, amount_due=0, amount_paid=4000, paid_at=now, stripe_livemode=True, issued_at=now))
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
    assert body["company_classifications"] == {"commercial": 1, "test": 0, "demo": 0, "internal": 0, "to_verify": 1}
    assert body["avenqo_collected_revenue"] == [
        {"currency": "CAD", "amount_minor": 500},
        {"currency": "USD", "amount_minor": 1200},
    ]
    assert body["commercial_data_status"] == "connected"
    assert body["financial_data_limits"]["mrr_arr"] == "connected"
    assert body["business_access"] is False and body["impersonation"] is False
    assert "private-" not in response.text
    assert "test-mode-invoice" not in response.text and "unclassified-live-invoice" not in response.text
    assert all(set(row) == {
        "id", "name", "country", "city", "latitude", "longitude", "timezone",
        "sector", "sector_code", "website", "public_description", "logo_url", "plan",
        "globe_visible", "account_status", "classification", "billing_status", "billing_mode",
        "current_period_end", "trial_started_at", "trial_ends_at", "cancel_at_period_end",
        "created_at", "last_activity_at", "users_count", "storage_bytes_used",
        "ai_credits_used", "enabled_modules",
        "ai_credits_balance_period", "ai_credits_last_recorded", "purchased_credits_balance",
        "payment_profile", "diagnostics",
    } for row in body["companies"])


def test_platform_operator_can_enroll_only_its_own_mfa(platform_client):
    from backend.app.services.totp import totp_code

    client, db, user, companies = platform_client
    other = User(
        company_id=companies[1].id,
        first_name="Other",
        last_name="Platform",
        email="other-platform@example.test",
        password_hash="test-only",
        role=UserRole.OWNER,
        is_active=True,
        is_platform_admin=True,
        platform_role="PLATFORM_SUPER_ADMIN",
    )
    db.add(other)
    db.commit()

    enrolled = client.post("/api/v1/security/mfa/enroll")
    assert enrolled.status_code == 200, enrolled.text
    secret = enrolled.json()["secret"]
    confirmed = client.post(
        "/api/v1/security/mfa/confirm",
        json={"code": totp_code(secret)},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["mfa_enabled"] is True
    db.refresh(user)
    db.refresh(other)
    assert user.mfa_enabled is True
    assert other.mfa_enabled is False and other.mfa_secret_encrypted is None
    audit = db.query(AuditLogEntry).filter_by(actor_user_id=user.id, action="mfa_enabled").one()
    assert audit.target_id == str(user.id)

    # The narrow self-security exception must not open adjacent diagnostics.
    assert client.get("/api/v1/security/overview").status_code == 403


def test_platform_globe_uses_explicit_company_visibility(platform_client):
    client, db, _, companies = platform_client
    companies[1].platform_globe_visible = True
    db.commit()
    response = client.get("/api/v1/platform/overview")

    assert response.status_code == 200
    visibility = {row["id"]: row["globe_visible"] for row in response.json()["companies"]}
    assert visibility == {
        str(companies[0].id): False,
        str(companies[1].id): True,
    }


def test_platform_classification_is_explicit_persistent_and_audited(platform_client):
    client, db, user, companies = platform_client
    headers = {"Authorization": "Bearer test"}

    response = client.patch(
        f"/api/v1/platform/companies/{companies[1].id}/classification",
        headers=headers,
        json={"classification": "test"},
    )

    assert response.status_code == 200
    assert response.json()["classification"] == "test"
    record = db.get(PlatformCompanyClassification, companies[1].id)
    assert record.classification == "test"
    events = db.query(PlatformCompanyClassificationEvent).all()
    assert len(events) == 1
    assert events[0].previous_classification == "to_verify"
    assert events[0].classification == "test"
    assert events[0].actor_user_id == user.id

    response = client.patch(
        f"/api/v1/platform/companies/{companies[1].id}/classification",
        headers=headers,
        json={"classification": "commercial"},
    )
    assert response.status_code == 200
    assert db.get(PlatformCompanyClassification, companies[1].id).classification == "commercial"
    assert db.query(PlatformCompanyClassificationEvent).count() == 2


def test_platform_classification_rejects_unknown_values_and_unsupported_methods(platform_client):
    client, db, _, companies = platform_client
    headers = {"Authorization": "Bearer test"}
    path = f"/api/v1/platform/companies/{companies[1].id}/classification"

    assert client.patch(path, headers=headers, json={"classification": "guessed-from-name"}).status_code == 422
    assert client.delete(path, headers=headers).status_code == 405
    assert db.get(PlatformCompanyClassification, companies[1].id) is None


def test_tenant_owner_cannot_access_platform_metadata(platform_client):
    client, db, user, companies = platform_client
    user.is_platform_admin = False
    user.platform_role = None
    assert client.get("/api/v1/platform/overview").status_code == 403
    assert client.get("/api/v1/platform/catalog").status_code == 403


def test_platform_catalog_is_read_only_and_locks_canonical_figures(platform_client):
    client, _, _, _ = platform_client
    response = client.get("/api/v1/platform/catalog")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    plans = {plan["code"]: plan for plan in body["plans"]}
    assert plans["base"] == {
        **plans["base"],
        "monthly_price_cad": 69.99,
        "included_monthly_credits": 15000,
    }
    assert plans["professional"]["monthly_price_cad"] == 199.99
    assert plans["professional"]["included_monthly_credits"] == 45000
    assert plans["enterprise"]["monthly_price_cad"] == 449.99
    assert plans["enterprise"]["included_monthly_credits"] == 100000
    add_ons = {pack["code"]: pack for pack in body["credit_add_ons"]}
    assert add_ons["credits_25000"]["kind"] == "add_on"
    assert add_ons["credits_25000"]["credits"] == 25000
    assert add_ons["credits_25000"]["price_cad"] == 69.99
    assert add_ons["credits_25000"]["included_in_monthly_plan"] is False
    assert add_ons["professional_25000"]["kind"] == "add_on"
    assert add_ons["professional_25000"]["credits"] == 25000
    assert add_ons["professional_25000"]["price_cad"] == 25
    assert add_ons["professional_25000"]["included_in_monthly_plan"] is False
    assert plans["base"]["included_monthly_credits"] != 25000
    assert body["read_only"] is True and body["business_access"] is False
    catalog_routes = [
        route for route in platform_admin.router.routes
        if isinstance(route, APIRoute) and route.path == "/platform/catalog"
    ]
    assert len(catalog_routes) == 1
    assert catalog_routes[0].methods is not None
    assert "GET" in catalog_routes[0].methods
    assert {"POST", "PUT", "PATCH", "DELETE"}.isdisjoint(catalog_routes[0].methods)
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        denied = client.request(method, "/api/v1/platform/catalog")
        assert denied.status_code in {403, 405}
        assert denied.status_code != 200


@pytest.mark.parametrize("path", [
    "/api/v1/ocr/documents",
    "/api/v1/legal/documents",
    "/api/v1/accounting/overview",
    "/api/v1/accounting/invoices",
    "/api/v1/crm/clients",
    "/api/v1/employees",
    "/api/v1/hr/employees",
    "/api/v1/tax/overview",
    "/api/v1/tax/export/pack",
    "/api/v1/tax/establishments",
    "/api/v1/voice/business-profile",
    "/api/v1/voice/auth/audit",
])
def test_platform_allowlist_denies_tenant_business_routes(path):
    user = SimpleNamespace(is_platform_admin=True, platform_role="PLATFORM_SUPER_ADMIN")
    with pytest.raises(HTTPException) as exc:
        enforce_platform_route(user, "GET", path)
    assert exc.value.status_code == 403
    assert exc.value.detail == "platform_business_access_forbidden"


def test_platform_catalog_writes_stay_off_the_allowlist():
    user = SimpleNamespace(is_platform_admin=True, platform_role="PLATFORM_FINANCE")
    enforce_platform_route(user, "GET", "/api/v1/platform/catalog")
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(HTTPException) as exc:
            enforce_platform_route(user, method, "/api/v1/platform/catalog")
        assert exc.value.status_code == 403
        assert exc.value.detail == "platform_business_access_forbidden"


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

