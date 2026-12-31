"""Billing domain invariants and zero-access platform administration.

Legacy cross-tenant admin routes must now refuse platform operators, including
operators with tenant memberships. Only the allowlisted SaaS overview is readable.
Pricing immutability, cost review and tenant billing behavior remain covered.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.ai.tools.contracts import ToolExecutionContext
from backend.app.ai.tools.base import ToolArguments
from backend.app.ai.tools.support.support_tools import GetBillingStatusTool
from backend.app.ai.usage.policy import AIQuotaPolicy
from backend.app.ai.usage.service import AIUsageService
from backend.app.config.settings import Settings, get_settings
from backend.app.database import get_db
from backend.app.dependencies.auth import get_account_notifier
from backend.app.dependencies.tenant_business import get_tenant_sales_service
from backend.app.models import (
    Base,
    BillingAccount,
    BillingInvoice,
    Company,
    CompanyMembership,
    EnterpriseOverride,
    PlatformCompanyClassification,
    PlatformNotification,
    User,
    UserRole,
    TenantAICreditBalance,
)
from backend.app.services.audit_log_service import AuditLogService
from backend.main import create_application
from shared.ai_engine.contracts import TenantContext


class _NullNotifier:
    def send_email_verification(self, email: str, token: str) -> None:
        pass

    def send_password_reset(self, email: str, token: str) -> None:
        pass


def _settings() -> Settings:
    return Settings(AUTH_JWT_SECRET="a" * 32)


@pytest.fixture
def db_session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'phase33.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        yield session


def _company(session, *, plan: str = "enterprise", slug: str = "acme") -> Company:
    company = Company(
        name="Acme", slug=slug, email=f"{slug}@example.com", country="CA",
        timezone="America/Toronto", industry="Retail", subscription_plan=plan,
    )
    session.add(company)
    session.flush()
    return company


def _user(session, company: Company, *, platform_admin: bool = False, role: UserRole = UserRole.OWNER) -> User:
    user = User(
        company_id=company.id, first_name="Ana", last_name="Lyst",
        email=f"user-{uuid4()}@example.com", password_hash="hash", role=role,
        is_platform_admin=platform_admin,
    )
    session.add(user)
    session.flush()
    return user


# ---------------------------------------------------------------------------
# 1. Enterprise overrides — quota + capability resolution
# ---------------------------------------------------------------------------


def test_enterprise_override_replaces_plan_quota_limit(db_session) -> None:
    company = _company(db_session, plan="enterprise")
    db_session.add(EnterpriseOverride(
        company_id=company.id,
        quota_overrides={"monthly_ai_requests": 42},
        capability_overrides={},
    ))
    db_session.commit()

    service = AIUsageService(db_session, AIQuotaPolicy(Settings(
        AUTH_JWT_SECRET="a" * 32,
        AI_QUOTA_LIMITS={"enterprise": {"monthly_ai_requests": 5000}},
    )))

    assert service.limit_for(company.id, "enterprise", "monthly_ai_requests") == 42


def test_no_override_falls_back_to_plan_policy(db_session) -> None:
    company = _company(db_session, plan="enterprise")
    service = AIUsageService(db_session, AIQuotaPolicy(Settings(
        AUTH_JWT_SECRET="a" * 32,
        AI_QUOTA_LIMITS={"enterprise": {"monthly_ai_requests": 5000}},
    )))

    assert service.limit_for(company.id, "enterprise", "monthly_ai_requests") == 5000


def test_enterprise_capability_override_forces_capability_on_and_off(db_session) -> None:
    from backend.app.ai.tools.business.registry_factory import resolve_tenant_capabilities

    company = _company(db_session, plan="enterprise")
    db_session.add(EnterpriseOverride(
        company_id=company.id,
        quota_overrides={},
        capability_overrides={"segmentation": True, "churn": False},
    ))
    db_session.commit()

    class _FakePredictionService:
        pass

    capabilities = resolve_tenant_capabilities(
        db_session, TenantContext(company_id=company.id), _FakePredictionService()
    )

    assert "segmentation" in capabilities
    assert "churn" not in capabilities


# ---------------------------------------------------------------------------
# 2. Audit log
# ---------------------------------------------------------------------------


def test_audit_log_records_actor_action_and_safe_metadata_only(db_session) -> None:
    company = _company(db_session)
    admin = _user(db_session, company, platform_admin=True)
    audit_log = AuditLogService(db_session)

    entry = audit_log.record(
        actor_user_id=admin.id,
        action="enterprise_override.set",
        target_type="company",
        target_id=str(company.id),
        company_id=company.id,
        metadata={"quota_metrics": ["monthly_ai_requests"]},
    )

    recent = audit_log.recent()
    assert entry.id in {item.id for item in recent}
    assert entry.actor_user_id == admin.id
    assert "sk-" not in str(entry.safe_metadata)


# ---------------------------------------------------------------------------
# 3. Support AI billing tool — read-only, never exposes secrets
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_billing_status_tool_reports_own_plan_and_quota_state(db_session) -> None:
    company = _company(db_session, plan="demo")
    user = _user(db_session, company)
    db_session.add(BillingAccount(
        company_id=company.id, plan_code="demo", status="active", cancel_at_period_end=False,
    ))
    db_session.commit()

    usage_service = AIUsageService(db_session, AIQuotaPolicy(Settings(
        AUTH_JWT_SECRET="a" * 32,
        AI_QUOTA_LIMITS={"demo": {"monthly_ai_requests": 0}},
    )))
    tool = GetBillingStatusTool(db_session, usage_service)
    context = ToolExecutionContext(
        tenant=TenantContext(company_id=company.id), user_id=user.id,
        permissions=frozenset({"ai:use"}), request_id="req-1",
    )

    result = await tool.run(context, ToolArguments())

    assert result.success is True
    assert result.data["plan_code"] == "demo"
    assert result.data["subscription_status"] == "active"
    assert result.data["monthly_ai_quota_reached"] is True
    assert "sk-" not in str(result.data)
    assert "stripe" not in str(result.data).lower()


# ---------------------------------------------------------------------------
# 4. Avenqo Admin Command Center — platform_admin only, never automatic
# ---------------------------------------------------------------------------


@pytest.fixture
def admin_client(db_session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUTH_JWT_SECRET", "a" * 32)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_admin")
    monkeypatch.setenv(
        "AI_QUOTA_LIMITS",
        '{"professional":{"monthly_ai_requests":1000},"enterprise":{"monthly_ai_requests":5000}}',
    )
    get_settings.cache_clear()
    app = create_application()

    def override_db():
        yield db_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_account_notifier] = lambda: _NullNotifier()
    with TestClient(app) as client:
        yield client
    get_settings.cache_clear()


def _access_token(db_session, user: User) -> str:
    from datetime import datetime, timedelta, timezone

    from backend.app.core.security import create_access_token
    from backend.app.models import AuthSession

    session_id = uuid4()
    now = datetime.now(timezone.utc)
    db_session.add(AuthSession(
        id=session_id, user_id=user.id, token_hash=f"hash-{session_id}",
        created_at=now, expires_at=now + timedelta(days=1),
    ))
    db_session.commit()
    token, _ = create_access_token(user.id, user.company_id, session_id)
    return token


def test_credit_catalog_versions_are_immutable_and_activation_requires_cost_review(db_session, admin_client):
    from types import SimpleNamespace
    from fastapi import HTTPException
    from backend.app.models import AICreditPackOffer
    from backend.app.routers.admin import (CreditOfferCreate, CreditOfferActivation,
        create_credit_offer, activate_credit_offer, admin_credit_packs)
    company = _company(db_session, slug="pack-admin")
    admin = _user(db_session, company, platform_admin=True)
    headers = {"Authorization": f"Bearer {_access_token(db_session, admin)}"}
    offer = {"code": "starter_1000_v1", "name": "Starter", "credits": 1000, "price_cents": 1000}
    # The retired HTTP surface cannot acquire write privileges through platform identity.
    assert admin_client.post("/api/v1/admin/credit-packs", json=offer, headers=headers).status_code == 403
    assert db_session.get(AICreditPackOffer, offer["code"]) is None
    # Preserve the underlying pricing/activation invariants as service-level coverage.
    identity = SimpleNamespace(user=admin)
    create_credit_offer(CreditOfferCreate(**offer), db_session, identity)
    with pytest.raises(HTTPException) as duplicate:
        create_credit_offer(CreditOfferCreate(**{**offer, "price_cents": 2000}), db_session, identity)
    assert duplicate.value.status_code == 409
    offers = admin_credit_packs(db_session, get_settings())
    assert offers[0]["price_cents"] == 1000 and offers[0]["enabled"] is False
    assert offers[0]["profitability"]["status"] == "pending"
    with pytest.raises(HTTPException) as unreviewed:
        activate_credit_offer(offer["code"], CreditOfferActivation(enabled=True,
            reconciliation_reference="sample-review"), db_session, get_settings(), identity)
    assert unreviewed.value.status_code == 409
    assert db_session.get(AICreditPackOffer, offer["code"]).enabled is False


class _TenantEchoSalesService:
    def __init__(self, revenues: dict) -> None:
        self.revenues = revenues

    def build(self, tenant, **_) -> dict:
        revenue = self.revenues[tenant.company_id]
        return {
            "status": "ready",
            "available": True,
            "currency": "USD",
            "capabilities": ["sales"],
            "period": {
                "key": "last_30_days",
                "start": None,
                "end": None,
                "comparison_start": None,
                "comparison_end": None,
                "date_filter_available": False,
                "granularity": "day",
            },
            "summary": {
                "revenue": revenue,
                "orders": 1,
                "average_order_value": revenue,
                "rows_considered": 1,
                "previous_revenue": None,
                "previous_orders": None,
                "revenue_change_percent": None,
                "orders_change_percent": None,
            },
            "trend": {"granularity": "day", "points": []},
            "strongest_period": None,
            "weakest_period": None,
            "forecast": None,
        }


def test_tenant_owner_is_denied_admin_access(db_session, admin_client: TestClient) -> None:
    company = _company(db_session, slug="tenant-co")
    owner = _user(db_session, company, platform_admin=False, role=UserRole.OWNER)
    db_session.commit()
    token = _access_token(db_session, owner)

    response = admin_client.get(
        "/api/v1/admin/dashboard", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code in (401, 403)


def test_legacy_voice_health_cannot_expose_tenant_diagnostics(db_session, admin_client):
    tenant = _company(db_session, slug="voice-health-target")
    owner = _user(db_session, tenant)
    platform = _user(db_session, _company(db_session, slug="voice-platform"), platform_admin=True)
    for user in (owner, platform):
        response = admin_client.get("/api/v1/admin/voice/health",
            headers={"Authorization": f"Bearer {_access_token(db_session, user)}"})
        assert response.status_code == 403
        assert "tenants" not in response.json()
    overview = admin_client.get("/api/v1/platform/overview",
        headers={"Authorization": f"Bearer {_access_token(db_session, platform)}"})
    assert overview.status_code == 200
    assert overview.json()["infrastructure"]["voice"] == "not_measured"
    assert overview.json()["last_reconciliation_at"] is None


def test_platform_cannot_enter_retail_context_even_with_membership(db_session, admin_client):
    tenant = _company(db_session, slug="retail-context-target")
    owner = _user(db_session, tenant)
    admin = _user(db_session, _company(db_session, slug="retail-context-admin"), platform_admin=True)
    db_session.add(CompanyMembership(user_id=admin.id, company_id=tenant.id, role=UserRole.OWNER))
    db_session.commit()
    for user in (owner, admin):
        headers = {"Authorization": f"Bearer {_access_token(db_session, user)}"}
        for target in (tenant.id, uuid4()):
            response = admin_client.post(f"/api/v1/admin/companies/{target}/retail/context", headers=headers)
            assert response.status_code == 403
            assert str(tenant.id) not in response.text
        assert admin_client.post(f"/api/v1/admin/companies/{tenant.id}/retail/context/exit", headers=headers).status_code == 403
    assert not any(entry.action == "admin_retail_context_entered" for entry in AuditLogService(db_session).recent())


def test_platform_cannot_read_either_tenant_retail_data(db_session, admin_client):
    tenant_a = _company(db_session, slug="retail-admin-a")
    tenant_b = _company(db_session, slug="retail-admin-b")
    admin = _user(db_session, _company(db_session, slug="retail-admin-platform"), platform_admin=True)
    db_session.add_all([CompanyMembership(user_id=admin.id, company_id=t.id, role=UserRole.OWNER)
                        for t in (tenant_a, tenant_b)])
    db_session.commit()
    class NeverReadSales:
        def build(self, *args, **kwargs):
            pytest.fail("Platform request reached tenant sales service")
    admin_client.app.dependency_overrides[get_tenant_sales_service] = NeverReadSales
    headers = {"Authorization": f"Bearer {_access_token(db_session, admin)}"}
    for target in (tenant_a.id, tenant_b.id):
        response = admin_client.get(f"/api/v1/admin/companies/{target}/retail/sales/summary", headers=headers)
        assert response.status_code == 403
        assert "revenue" not in response.text
    assert admin_client.get("/api/v1/sales/summary", headers=headers).status_code == 403


def test_normal_sales_route_still_uses_authenticated_client_tenant(
    db_session,
    admin_client: TestClient,
) -> None:
    tenant = _company(db_session, slug="normal-retail-tenant", plan="professional")
    owner = _user(db_session, tenant)
    db_session.add(BillingAccount(company_id=tenant.id, plan_code="professional", status="active"))
    db_session.commit()
    admin_client.app.dependency_overrides[get_tenant_sales_service] = lambda: _TenantEchoSalesService(
        {tenant.id: 303.0}
    )
    headers = {"Authorization": f"Bearer {_access_token(db_session, owner)}"}

    response = admin_client.get("/api/v1/sales/summary", headers=headers)
    assert response.status_code == 200
    assert response.json()["summary"]["revenue"] == 303.0


def test_platform_console_replaces_legacy_directory_with_safe_metadata(db_session, admin_client):
    company = _company(db_session, slug="admin-view-co", plan="professional")
    period = AIUsageService(db_session, AIQuotaPolicy(Settings(AUTH_JWT_SECRET="a" * 32))).current_billing_period()
    db_session.add(BillingAccount(company_id=company.id, plan_code="professional", status="active"))
    db_session.add(PlatformCompanyClassification(company_id=company.id, classification="commercial"))
    db_session.add(TenantAICreditBalance(company_id=company.id, monthly_period=period,
        monthly_used=250, purchased_balance=500))
    admin = _user(db_session, _company(db_session, slug="avenqo-hq"), platform_admin=True)
    headers = {"Authorization": f"Bearer {_access_token(db_session, admin)}"}
    for path in ("/api/v1/admin/dashboard", "/api/v1/admin/companies"):
        assert admin_client.get(path, headers=headers).status_code == 403
    response = admin_client.get("/api/v1/platform/overview", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["companies_count"] == 2 and body["ai_credits_used"] == 250
    assert body["business_access"] is False and body["impersonation"] is False
    entry = next(row for row in body["companies"] if row["id"] == str(company.id))
    assert entry["classification"] == "commercial"
    assert entry["billing_status"] == "active"
    assert company.email not in response.text


@pytest.mark.parametrize("commercial_metadata", [
    {},
    {
        "reference": "sub_safe",
        "interval": "month",
        "amount_cents": 8999,
        "currency": "CAD",
        "livemode": False,
        "effective_at": "2026-12-28T00:00:00+00:00",
        "ends_at": "2027-01-04T00:00:00+00:00",
    },
], ids=["legacy", "commercial"])
def test_platform_subscription_notifications_expose_only_allowlisted_metadata(db_session, admin_client, commercial_metadata):
    company = _company(db_session, slug="notified-company", plan="professional")
    company.city = "Montréal"
    admin = _user(db_session, _company(db_session, slug="notifications-admin"), platform_admin=True)
    db_session.add(PlatformNotification(
        event_key="stripe_subscription:sub_safe",
        event_type="subscription_created",
        company_id=company.id,
        safe_metadata={
            "status": "trialing",
            "plan": "professional",
            **commercial_metadata,
            "customer_email": "private-notification@example.test",
            "internal_notes": "private-notification-note",
        },
    ))
    db_session.commit()

    response = admin_client.get(
        "/api/v1/platform/notifications",
        headers={"Authorization": f"Bearer {_access_token(db_session, admin)}"},
    )

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "scope": "platform_metadata_only",
        "unread_count": 1,
        "stats": {
            "signups": {"test": 0, "live": 0},
            "conversions": {"test": 0, "live": 0},
            "cancellations": {"test": 0, "live": 0},
            "payment_failures": {"test": 0, "live": 0},
            "quotes": {"test": 0, "live": 0},
            "support_questions": {"test": 0, "live": 0},
            "contracts_signed": {"test": 0, "live": 0},
            "deletion_requests": {"test": 0, "live": 0},
            "email_failures": {"test": 0, "live": 0},
        },
        "notifications": [{
            "id": response.json()["notifications"][0]["id"],
            "event_type": "subscription_created",
            "category": "commercial",
            "priority": "info",
            "environment_mode": "test",
            "read_at": None,
            "email_delivery_status": "pending",
            "email_provider_message_id": None,
            "email_delivery_attempts": 0,
            "email_last_error": None,
            "email_sent_at": None,
            "company_id": str(company.id),
            "company_name": company.name,
            "city": "Montréal",
            "country": company.country,
            "title": None,
            "summary": None,
            "status": "trialing",
            "plan": "professional",
            "reference": commercial_metadata.get("reference"),
            "interval": commercial_metadata.get("interval"),
            "amount_cents": commercial_metadata.get("amount_cents"),
            "currency": commercial_metadata.get("currency"),
            "livemode": commercial_metadata.get("livemode"),
            "signed_progress": None,
            "effective_at": commercial_metadata.get("effective_at"),
            "ends_at": commercial_metadata.get("ends_at"),
            "created_at": response.json()["notifications"][0]["created_at"],
        }],
    }
    assert company.email not in response.text
    assert "private-notification@example.test" not in response.text
    assert "private-notification-note" not in response.text


def test_platform_sees_saas_revenue_aggregate_without_invoice_links(db_session, admin_client):
    tenant = _company(db_session, slug="invoice-tenant")
    owner = _user(db_session, tenant)
    admin = _user(db_session, _company(db_session, slug="invoice-admin"), platform_admin=True)
    db_session.add(PlatformCompanyClassification(company_id=tenant.id, classification="commercial"))
    db_session.add(BillingInvoice(company_id=tenant.id, stripe_invoice_id="in_private",
        number="AVQ-1001", plan_code="professional", status="paid", currency="cad",
        amount_due=6700, amount_paid=6700,
        stripe_livemode=True, paid_at=datetime.now(timezone.utc),
        hosted_invoice_url="https://invoice.stripe.test/private", invoice_pdf="https://invoice.stripe.test/private.pdf",
        issued_at=datetime.now(timezone.utc)))
    db_session.commit()
    for user in (owner, admin):
        headers = {"Authorization": f"Bearer {_access_token(db_session, user)}"}
        for suffix in ("invoices", "summary/2026"):
            assert admin_client.get(f"/api/v1/admin/companies/{tenant.id}/billing/{suffix}", headers=headers).status_code == 403
    response = admin_client.get("/api/v1/platform/overview",
        headers={"Authorization": f"Bearer {_access_token(db_session, admin)}"})
    assert response.status_code == 200
    assert response.json()["avenqo_collected_revenue"] == [{"currency": "CAD", "amount_minor": 6700}]
    assert "in_private" not in response.text and "invoice.stripe.test" not in response.text


def test_platform_legacy_override_cannot_mutate_tenant_or_expose_audit_log(db_session, admin_client):
    company = _company(db_session, slug="enterprise-co")
    admin = _user(db_session, _company(db_session, slug="avenqo-hq-2"), platform_admin=True)
    headers = {"Authorization": f"Bearer {_access_token(db_session, admin)}"}
    response = admin_client.put(f"/api/v1/admin/companies/{company.id}/enterprise-override", headers=headers,
        json={"quota_overrides": {"monthly_ai_requests": 9999}, "capability_overrides": {"segmentation": True}, "notes": "private"})
    assert response.status_code == 403
    assert db_session.query(EnterpriseOverride).count() == 0
    assert admin_client.get("/api/v1/admin/audit-log", headers=headers).status_code == 403
    assert not any(entry.action == "enterprise_override.set" for entry in AuditLogService(db_session).recent())
