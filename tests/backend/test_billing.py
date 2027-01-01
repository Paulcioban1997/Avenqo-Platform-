import secrets
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config.settings import get_settings
from backend.app.ai.usage.policy import AIQuotaPolicy, MONTHLY_AI_REQUESTS
from backend.app.database import get_db
from backend.app.dependencies.auth import get_account_notifier
from backend.app.dependencies.subscription import require_signed_mandatory_contracts
from backend.app.dependencies.billing import get_billing_provider
from backend.app.models import (
    AICreditPurchase,
    Base,
    BillingAccount,
    BillingInvoice,
    Company,
    TenantAICreditBalance,
    TenantAICreditLedgerEntry,
    TenantAIProviderAttempt,
)
from backend.app.routers.billing import subscription_response
from backend.app.ai.usage.service import AIUsageService
from backend.app.services.stripe_gateway import CreditCheckoutSession, StripeGateway
from backend.app.services.account_notifications import AccountNotificationService
from backend.app.services.invoice_fiscal_service import InvoiceFiscalService
from backend.main import create_application


# Ephemeral fixture for local synthetic test accounts; no deployed credential.
NON_SENSITIVE_TEST_PASSWORD = secrets.token_urlsafe(24) + "Aa1!"

class RecordingNotifier:
    def __init__(self) -> None:
        self.verification_tokens: dict[str, str] = {}
        self.invoice_emails: list[dict[str, Any]] = []

    email_delivery_configured = True

    def send_email_verification(self, email: str, token: str) -> None:
        self.verification_tokens[email] = token

    def send_password_reset(self, email: str, token: str) -> None:
        pass

    def send_invoice_paid(self, recipient: str, company: Any, invoice: Any) -> None:
        self.invoice_emails.append({
            "recipient": recipient,
            "company_id": str(getattr(company, "id", "")),
            "invoice_id": str(getattr(invoice, "id", "")),
        })


class RecordingEmailTransport:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def send(
        self,
        recipient: str,
        subject: str,
        text_body: str,
        html_body: str,
    ) -> None:
        self.messages.append({
            "recipient": recipient,
            "subject": subject,
            "text_body": text_body,
            "html_body": html_body,
        })


def test_subscription_response_hides_unlinked_period_and_uses_tenant_currency() -> None:
    stale_period_end = datetime(2027, 9, 18, tzinfo=timezone.utc)
    account = SimpleNamespace(
        plan_code="base",
        status="active",
        stripe_subscription_id=None,
        current_period_end=stale_period_end,
        cancel_at_period_end=False,
    )
    company: Any = SimpleNamespace(name="Produits_Ero", currency_code="CAD")

    response = subscription_response(account, company)

    assert response.plan_name == "Base"
    assert response.monthly_price == 39.99
    assert response.currency == "CAD"
    assert response.stripe_subscription_linked is False
    assert response.current_period_end is None
    assert response.payment_method is None


class FakeStripeProvider:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.changed_prices: list[str] = []
        self.cancelled_subscriptions: list[str] = []
        self.reactivated_subscriptions: list[str] = []
        self.credit_checkouts: list[dict[str, Any]] = []

    def create_customer(self, email: str, name: str, company_id: str) -> str:
        return f"cus_{company_id}"

    def create_checkout(
        self,
        customer_id: str,
        price_id: str,
        company_id: str,
        success_url: str,
        cancel_url: str,
        *,
        idempotency_key: str | None = None,
        trial_days: int | None = 7,
        interval: str = "month",
    ) -> str:
        return f"https://checkout.stripe.test/{price_id}"

    def change_subscription(self, subscription_id: str, price_id: str, *, current_price_id: str) -> None:
        self.changed_prices.append(price_id)

    def create_credit_checkout(
        self,
        customer_id: str,
        price_id: str,
        metadata: dict[str, str],
        success_url: str,
        cancel_url: str,
    ) -> CreditCheckoutSession:
        self.credit_checkouts.append({
            "customer_id": customer_id,
            "price_id": price_id,
            "metadata": metadata,
            "success_url": success_url,
            "cancel_url": cancel_url,
            "mode": "payment",
        })
        return CreditCheckoutSession(
            id=f"cs_created_{len(self.credit_checkouts)}",
            url="https://checkout.stripe.test/credits",
        )

    def cancel_subscription(self, subscription_id: str) -> None:
        self.cancelled_subscriptions.append(subscription_id)

    def reactivate_subscription(self, subscription_id: str) -> None:
        self.reactivated_subscriptions.append(subscription_id)

    def create_portal(self, customer_id: str, return_url: str) -> str:
        return "https://billing.stripe.test/session"

    def construct_event(self, payload: bytes, signature: str, secret: str) -> dict[str, Any]:
        if signature != "valid_signature":
            raise ValueError("Signature incorrecte")
        return self.events.pop(0)

    def get_account_id(self) -> str:
        return "acct_fake_test"

    def get_active_subscription(self, customer_id: str) -> dict[str, Any] | None:
        return None


@pytest.fixture
def billing_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, FakeStripeProvider, RecordingNotifier], None, None]:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_avenqo")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_avenqo")
    monkeypatch.setenv("STRIPE_PRICE_BASE", "price_base")
    monkeypatch.setenv("STRIPE_PRICE_DEMO", "price_demo")
    monkeypatch.setenv("STRIPE_PRICE_PROFESSIONAL", "price_professional")
    monkeypatch.setenv(
        "STRIPE_PRICES_BY_CURRENCY",
            '{"CAD":{"base":"price_base_cad","demo":"price_demo_cad","professional":"price_professional_cad"},'
            '"EUR":{"base":"price_base_eur","demo":"price_demo_eur","professional":"price_professional_eur"}}',
    )
    monkeypatch.setenv("STRIPE_PRICE_CREDIT_DEMO", "price_credit_demo")
    monkeypatch.setenv("STRIPE_PRICE_CREDIT_PROFESSIONAL", "price_credit_professional")
    monkeypatch.setenv("STRIPE_PRICE_CREDIT_PROFESSIONAL_6500", "price_credit_professional_6500")
    monkeypatch.setenv("STRIPE_PRICE_CREDIT_PROFESSIONAL_25000", "price_credit_professional_25000")
    monkeypatch.setenv("STRIPE_PRICE_ENTERPRISE", "price_enterprise")
    monkeypatch.setenv(
        "AI_QUOTA_LIMITS",
        '{"demo":{"monthly_ai_requests":6500},"professional":{"monthly_ai_requests":25000}}',
    )
    get_settings.cache_clear()
    engine = create_engine(
        f"sqlite:///{tmp_path / 'billing.db'}",
        connect_args={"check_same_thread": False},
    )
    testing_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    provider = FakeStripeProvider()
    notifier = RecordingNotifier()
    app = create_application()

    def override_db() -> Generator[Session, None, None]:
        with testing_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_billing_provider] = lambda: provider
    app.dependency_overrides[get_account_notifier] = lambda: notifier
    with TestClient(app) as client:
        yield client, provider, notifier
    get_settings.cache_clear()


def create_owner(
    client: TestClient,
    notifier: RecordingNotifier,
    email: str = "owner@acme.ca",
    company_name: str = "Acme Retail",
    country: str = "Canada",
) -> dict[str, Any]:
    payload = {
        "company_name": company_name,
        "company_email": f"billing+{email}",
        "first_name": "Alex",
        "last_name": "Martin",
        "email": email,
        "password": NON_SENSITIVE_TEST_PASSWORD,
        "country": country,
        "timezone": "America/Toronto",
        "industry": "E-commerce",
    }
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    assert client.post(
        "/api/v1/auth/email/verify",
        json={"token": notifier.verification_tokens[email]},
    ).status_code == 200
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": payload["password"]},
    )
    assert login.status_code == 200
    # These helpers model bearer-only API clients; cookie sessions have their own tests.
    client.cookies.clear()
    return login.json()


def auth_headers(login: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {login['access_token']}"}


def test_modern_stripe_tax_webhook_preserves_breakdown_and_actual_payment(billing_environment):
    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier, email="tax-modern@acme.ca")
    event = invoice_event(owner['company']['id'], event_id='evt_tax_modern', invoice_id='in_tax_modern')
    invoice = event['data']['object']
    invoice.pop('total_tax_amounts')
    invoice.update(subtotal=2999,total=3448,amount_paid=3448,amount_due=3448,total_discount_amounts=[],
        total_taxes=[{'amount':150,'tax_rate_details':{'tax_rate':'txr_gst'},'_avenqo_tax_rate':{'tax_type':'gst','percentage':5}},
                     {'amount':299,'tax_rate_details':{'tax_rate':'txr_qst'},'_avenqo_tax_rate':{'tax_type':'qst','percentage':9.975}}])
    provider.events.append(event)
    assert client.post('/api/v1/billing/webhook',content=b'{}',headers={'Stripe-Signature':'valid_signature'}).status_code==200
    persisted=client.get('/api/v1/billing/invoices',headers=auth_headers(owner)).json()[0]
    assert persisted['tax_total']==449 and persisted['amount_paid']==3448
    assert [tax['name'] for tax in persisted['billing_details']['tax_breakdown']]==['TPS','TVQ']


def test_invoice_mode_uses_authenticated_webhook_provenance(billing_environment, tmp_path):
    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier, email="stripe-mode@acme.ca")
    event = invoice_event(owner["company"]["id"], event_id="evt_mode", invoice_id="in_mode")
    event["livemode"] = False
    event["data"]["object"]["livemode"] = True
    provider.events.append(event)

    response = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )

    assert response.status_code == 200
    with Session(create_engine(f"sqlite:///{tmp_path / 'billing.db'}")) as db:
        invoice = db.scalar(select(BillingInvoice).where(BillingInvoice.stripe_invoice_id == "in_mode"))
        assert invoice is not None
        assert invoice.stripe_livemode is False


def test_archived_test_pdf_is_tenant_scoped_and_excluded_from_financial_totals(billing_environment, tmp_path):
    import hashlib
    from backend.app.models import BillingTestDocument

    client, _, notifier = billing_environment
    owner = create_owner(client, notifier)
    stranger = create_owner(client, notifier, email="other@acme.ca", company_name="Other")
    company_id = UUID(owner["company"]["id"])
    factory = sessionmaker(bind=create_engine(f"sqlite:///{tmp_path / 'billing.db'}"))
    pdf = b"%PDF-1.4\nTEST - aucun debit reel\n%%EOF"
    with factory() as db:
        document = BillingTestDocument(company_id=company_id, source_company_id=str(uuid4()),
            source_invoice_id="in_test_paid", number="TEST-0006", currency="CAD", total=2999,
            issued_at=datetime.now(timezone.utc), pdf_sha256=hashlib.sha256(pdf).hexdigest(), pdf_content=pdf)
        db.add(document); db.commit(); document_id = str(document.id)
    response = client.get("/api/v1/billing/invoices/history", headers=auth_headers(owner))
    assert response.status_code == 200
    assert response.json()["total"] == 0 and response.json()["items"] == []
    assert response.json()["test_documents"][0]["id"] == document_id
    assert "pdf_content" not in response.text and "source_company_id" not in response.text
    path = f"/api/v1/billing/test-invoice-documents/{document_id}/pdf"
    download = client.get(path, headers=auth_headers(owner))
    assert download.status_code == 200 and download.content == pdf
    assert download.headers["content-type"] == "application/pdf"
    assert download.headers["cache-control"] == "private, no-store"
    assert "test" in download.headers["content-disposition"]
    assert client.get(path, headers=auth_headers(stranger)).status_code == 404
    assert client.get(path).status_code == 401
    assert client.get("/api/v1/billing/invoices/history", headers=auth_headers(stranger)).json()["test_documents"] == []
    with factory() as db:
        assert InvoiceFiscalService(db).get_paid_subscription_totals(company_id, 2026)["invoices_paid"] == 0


def test_ai_credit_views_filter_period_and_report_exact_attempt_credits(
    billing_environment,
    tmp_path: Path,
    monkeypatch,
) -> None:
    import backend.app.routers.billing as billing_router

    now = datetime(2026, 10, 5, 16, tzinfo=timezone.utc)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)

    monkeypatch.setattr(billing_router, "datetime", FrozenDateTime)
    client, _, notifier = billing_environment
    login = create_owner(client, notifier, email="credit-period@acme.ca")
    company_id = UUID(login["company"]["id"])
    today_start = now.astimezone(ZoneInfo("America/Toronto")).replace(
        hour=0, minute=0, second=0, microsecond=0,
    ).astimezone(timezone.utc)
    today_attempts = (
        max(today_start, now - timedelta(hours=1)),
        max(today_start, now - timedelta(hours=2)),
    )
    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def attempt(operation: str, credits: int, created_at: datetime) -> TenantAIProviderAttempt:
        return TenantAIProviderAttempt(
            id=uuid4(),
            company_id=company_id,
            avenqo_request_id=str(uuid4()),
            operation=operation,
            attempt_number=1,
            provider="openai",
            model="test-model",
            success=True,
            latency_ms=1,
            input_tokens=1,
            output_tokens=1,
            provider_cost_usd=Decimal("0.001"),
            input_cost_per_million_usd=Decimal("1"),
            cached_input_cost_per_million_usd=Decimal("0"),
            output_cost_per_million_usd=Decimal("1"),
            tool_call_cost_usd=Decimal("0"),
            avenqo_credits=credits,
            created_at=created_at,
        )

    with factory() as session:
        session.add_all([
            attempt("generate_with_tools", 3, today_attempts[0]),
            attempt("generate", 0, today_attempts[1]),
            attempt("generate", 7, now - timedelta(days=40)),
        ])
        session.commit()

    headers = auth_headers(login)
    for period in ("today", "7d", "30d", "billing_period"):
        breakdown = client.get(
            f"/api/v1/billing/ai-credits/breakdown?period={period}", headers=headers
        )
        assert breakdown.status_code == 200
        body = breakdown.json()
        assert body["total_used"] == 3
        copilot = next(item for item in body["items"] if item["module"] == "Copilot")
        assert copilot["credits_used"] == 3

    history = client.get(
        "/api/v1/billing/ai-credits/history?offset=0&limit=20&period=today",
        headers=headers,
    )
    assert history.status_code == 200
    history_body = history.json()
    assert history_body["total"] == 2
    assert {item["credits_used"] for item in history_body["items"]} == {0, 3}
    assert all(datetime.fromisoformat(item["date"]) >= now - timedelta(days=1) for item in history_body["items"])


def test_enterprise_quote_success_message_uses_accept_language(billing_environment) -> None:
    client, _, notifier = billing_environment
    login = create_owner(client, notifier, email="quote@acme.ca")

    response = client.post(
        "/api/v1/billing/enterprise-quote",
        json={"requested_modules": ["retail"]},
        headers={**auth_headers(login), "Accept-Language": "de-CH"},
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"reference_id", "status", "message", "created_at"}
    assert body["status"] == "received"
    assert body["message"].startswith("Ihre Enterprise-Angebotsanfrage ist eingegangen.")


def test_subscription_webhook_rejects_metadata_customer_mismatch(billing_environment) -> None:
    client, provider, notifier = billing_environment
    login_a = create_owner(client, notifier, email="meta-a@acme.ca", company_name="Meta A")
    login_b = create_owner(client, notifier, email="meta-b@acme.ca", company_name="Meta B")
    company_a = login_a["company"]["id"]
    company_b = login_b["company"]["id"]
    provider.events.append(subscription_event(company_a, event_id="evt_meta_a"))
    assert client.post("/api/v1/billing/webhook", content=b"{}", headers={"Stripe-Signature": "valid_signature"}).status_code == 200
    provider.events.append(subscription_event(company_b, event_id="evt_meta_b"))
    assert client.post("/api/v1/billing/webhook", content=b"{}", headers={"Stripe-Signature": "valid_signature"}).status_code == 200
    mismatched = subscription_event(company_a, event_id="evt_meta_mismatch")
    mismatched["data"]["object"]["customer"] = f"cus_{company_b}"
    provider.events.append(mismatched)
    response = client.post("/api/v1/billing/webhook", content=b"{}", headers={"Stripe-Signature": "valid_signature"})
    assert response.status_code == 400


def test_country_currency_selects_base_price_and_webhook_plan(
    billing_environment,
) -> None:
    client, _, notifier = billing_environment
    login = create_owner(
        client,
        notifier,
        email="owner@acme.fr",
        company_name="Acme France",
        country="France",
    )

    assert login["company"]["currency_code"] == "EUR"
    # This test isolates currency routing; contract authorization is covered separately.
    client.app.dependency_overrides[require_signed_mandatory_contracts] = lambda: None
    checkout = client.post(
        "/api/v1/billing/checkout",
        json={"plan_code": "demo"},
        headers=auth_headers(login),
    )

    assert checkout.status_code == 200
    assert checkout.json()["url"].endswith("price_base_eur")
    assert get_settings().stripe_plan_code("price_base_eur") == "base"
    assert get_settings().stripe_plan_code("price_demo_eur") == "base"


def test_checkout_rejects_unapproved_contract_governance(billing_environment) -> None:
    client, _, notifier = billing_environment
    login = create_owner(client, notifier, email="unsigned@acme.ca", company_name="Unsigned")

    response = client.post(
        "/api/v1/billing/checkout",
        json={"plan_code": "base"},
        headers=auth_headers(login),
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "contract_governance_unavailable"


def subscription_event(
    company_id: str,
    event_id: str = "evt_subscription",
    plan_code: str = "professional",
) -> dict[str, Any]:
    return {
        "id": event_id,
        "type": "customer.subscription.updated",
        "data": {"object": {
            "id": f"sub_{company_id}",
            "customer": f"cus_{company_id}",
            "status": "active",
            "cancel_at_period_end": False,
            "current_period_end": 1_800_000_000,
            "metadata": {"avenqo_company_id": company_id},
            "items": {"data": [{"price": {"id": f"price_{plan_code}"}}]},
        }},
    }


def invoice_event(
    company_id: str,
    *,
    event_id: str = "evt_invoice",
    event_type: str = "invoice.paid",
    billing_reason: str | None = None,
    invoice_id: str = "in_acme",
    plan_code: str = "professional",
    total_tax_amounts: list[dict[str, Any]] | None = None,
    total_taxes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": event_id,
        "type": event_type,
        "data": {"object": {
            "id": invoice_id,
            "customer": f"cus_{company_id}",
            "customer_email": "stripe-billing@acme.ca",
            "customer_name": "Acme Retail",
            "customer_address": {"country": "CA", "postal_code": "H2X 1Y4"},
            "customer_tax_ids": [{"type": "ca_bn", "value": "123456789"}],
            "number": "AVQ-0001",
            "status": "paid" if event_type == "invoice.paid" else "open",
            "billing_reason": billing_reason,
            "currency": "cad",
            "subtotal": 6000,
            "total_discount_amounts": [],
            "total": 6700,
            "amount_due": 6700,
            "amount_paid": 6700 if event_type == "invoice.paid" else 0,
            "hosted_invoice_url": "https://invoice.stripe.test/in_acme",
            "invoice_pdf": "https://invoice.stripe.test/in_acme.pdf",
            "created": 1_750_000_000,
            "due_date": 1_752_000_000,
            "status_transitions": {"paid_at": 1_750_000_100 if event_type == "invoice.paid" else None},
            "metadata": {"avenqo_company_id": company_id},
            "parent": {"subscription_details": {"subscription": "sub_acme"}},
            "lines": {"data": [{
                "description": f"Avenqo {plan_code.title()}",
                "quantity": 1,
                "amount": 6000,
                "currency": "cad",
                "price": {"id": f"price_{plan_code}", "product": f"prod_{plan_code}"},
                "period": {"start": 1_749_000_000, "end": 1_751_000_000},
            }]},
        }},
    }
    invoice = payload["data"]["object"]
    if total_taxes is not None:
        invoice["total_taxes"] = total_taxes
    else:
        invoice["total_tax_amounts"] = total_tax_amounts or [{"amount": 700}]
    return payload


def test_checkout_et_cycle_abonnement(billing_environment, monkeypatch) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(client, notifier)
    headers = auth_headers(login)
    # Synthetic approved-contract fixture for the billing-flow test only.
    client.app.dependency_overrides[require_signed_mandatory_contracts] = lambda: None

    plans = client.get("/api/v1/billing/plans")
    assert plans.status_code == 200
    catalog = plans.json()
    assert [plan["code"] for plan in catalog] == [
        "base", "professional", "enterprise"
    ]
    assert [plan["monthly_price_cad"] for plan in catalog] == [69.99, 199.99, 449.99]
    assert [plan["monthly_price_usd"] for plan in catalog] == [None, None, None]
    assert [plan["requires_sales_contact"] for plan in catalog] == [False, False, False]
    assert [plan["monthly_ai_credits"] for plan in catalog] == [15000, 45000, 100000]
    assert [plan["max_sites"] for plan in catalog] == [1, 3, 10]

    # Un nouveau tenant peut ouvrir le portail : le Customer Stripe est créé à la demande.
    portal = client.post("/api/v1/billing/portal", headers=headers)
    assert portal.status_code == 200
    assert portal.json()["url"] == "https://billing.stripe.test/session"

    base_checkout = client.post(
        "/api/v1/billing/checkout",
        json={"plan_code": "base"},
        headers=headers,
    )
    assert base_checkout.status_code == 200
    assert base_checkout.json()["url"].endswith("price_base_cad")

    checkout = client.post(
        "/api/v1/billing/checkout",
        json={"plan_code": "professional"},
        headers=headers,
    )
    assert checkout.status_code == 200
    assert checkout.json()["url"].endswith("price_professional_cad")

    # Les offres nécessitant un contact commercial ne peuvent jamais contourner
    # cette règle en appelant directement l'API Checkout.
    assert client.post(
        "/api/v1/billing/checkout",
        json={"plan_code": "enterprise"},
        headers=headers,
    ).status_code == 400
    assert client.post(
        "/api/v1/billing/checkout",
        json={"plan_code": "custom_enterprise"},
        headers=headers,
    ).status_code == 400

    provider.events.append(subscription_event(login["company"]["id"]))
    webhook = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert webhook.status_code == 200
    subscription = client.get("/api/v1/billing/subscription", headers=headers)
    assert subscription.json()["plan_code"] == "professional"
    assert subscription.json()["status"] == "active"

    # Même politique pour un changement d'offre existante.
    assert client.post(
        "/api/v1/billing/change-plan",
        json={"plan_code": "enterprise"},
        headers=headers,
    ).status_code == 400
    # A plan change must read the actual Stripe period before selecting a price.
    remote = subscription_event(login["company"]["id"])["data"]["object"]
    remote["items"]["data"][0]["price"]["recurring"] = {"interval": "month"}
    monkeypatch.setattr(provider, "get_active_subscription", lambda customer_id: remote)
    changed = client.post(
        "/api/v1/billing/change-plan",
        json={"plan_code": "demo"},
        headers=headers,
    )
    assert changed.status_code == 200
    assert provider.changed_prices == ["price_base_cad"]
    canceled = client.post("/api/v1/billing/cancel", headers=headers).json()
    assert canceled["cancel_at_period_end"] is True
    assert canceled["status"] == "canceling_at_period_end"
    assert canceled["current_period_end"] is not None
    assert provider.cancelled_subscriptions == [f"sub_{login['company']['id']}"]


def credit_checkout_event(
    company_id: str,
    *,
    event_id: str = "evt_credit_checkout",
    customer_id: str | None = None,
    payment_status: str = "paid",
    amount_total: int = 1_000,
    event_type: str = "checkout.session.completed",
    checkout_session_id: str | None = None,
    payment_intent_id: str | None = None,
    currency: str = "usd",
    metadata: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "id": event_id,
        "type": event_type,
        "data": {"object": {
            "id": checkout_session_id or f"cs_{event_id}",
            "customer": customer_id or f"cus_{company_id}",
            "payment_intent": payment_intent_id or f"pi_{event_id}",
            "payment_status": payment_status,
            "amount_total": amount_total,
            "currency": currency,
            "metadata": metadata or {
                "avenqo_kind": "ai_credit_pack",
                "avenqo_company_id": company_id,
                "avenqo_credit_pack": "professional_extra",
                "avenqo_plan_code": "professional",
                "avenqo_credits": "25000",
            },
        }},
    }


def test_credit_pack_checkout_requires_subscription_and_fulfills_once(billing_environment) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(client, notifier, email="credits@acme.ca", company_name="Credits Inc")
    headers = auth_headers(login)
    company_id = login["company"]["id"]

    packs = client.get("/api/v1/billing/credit-packs", headers=headers)
    assert packs.status_code == 200
    assert packs.json() == [
        {"code": "credits_6500", "credits": 6500, "price_usd": 19.99, "price_cad": 19.99, "price_cents": 1999, "currency": "CAD"},
    ]
    assert "price_id" not in packs.text

    refused = client.post(
        "/api/v1/billing/credit-packs/checkout",
        json={"pack_code": "demo_extra"},
        headers=headers,
    )
    assert refused.status_code == 400

    provider.events.append(subscription_event(
        company_id,
        event_id="evt_credit_subscription",
        plan_code="demo",
    ))
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200

    checkout = client.post(
        "/api/v1/billing/credit-packs/checkout",
        json={
            "pack_code": "credits_6500",
            "company_id": "00000000-0000-0000-0000-000000000000",
            "credits": 999_999_999,
            "price_usd": 1,
        },
        headers=headers,
    )
    assert checkout.status_code == 200
    assert len(provider.credit_checkouts) == 1
    credit_checkout = provider.credit_checkouts[0]
    purchase_id = credit_checkout["metadata"]["avenqo_credit_purchase_id"]
    assert UUID(purchase_id)
    assert credit_checkout == {
        "customer_id": f"cus_{company_id}",
        "price_id": "price_credit_demo",
        "metadata": {
            "avenqo_kind": "ai_credit_pack",
            "avenqo_company_id": company_id,
            "avenqo_credit_purchase_id": purchase_id,
            "avenqo_credit_pack": "credits_6500",
            "avenqo_plan_code": "base",
            "avenqo_credits": "6500",
        },
        "success_url": "http://localhost:3000/billing?credits=success",
        "cancel_url": "http://localhost:3000/billing?credits=cancelled",
        "mode": "payment",
    }

    event = credit_checkout_event(
        company_id,
        checkout_session_id="cs_created_1",
        payment_intent_id="pi_demo_purchase",
        metadata=credit_checkout["metadata"],
    )
    provider.events.extend([event, event])
    first = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    duplicate = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert first.json() == {"processed": True}
    assert duplicate.json() == {"processed": False}
    balance = client.get(
        "/api/v1/billing/ai-credits?company_id=00000000-0000-0000-0000-000000000000",
        headers=headers,
    )
    assert balance.status_code == 200
    assert balance.json()["monthly_included"] == 6500
    assert balance.json()["purchased_remaining"] == 6500
    assert balance.json()["total_remaining"] == 13000

    policy = AIQuotaPolicy(get_settings())
    assert policy.limit_for("demo", MONTHLY_AI_REQUESTS) == 6500
    assert policy.limit_for("professional", MONTHLY_AI_REQUESTS) == 25000
    assert policy.limit_for("enterprise", MONTHLY_AI_REQUESTS) is None


def test_active_demo_account_controls_wallet_when_company_plan_is_stale(
    billing_environment,
    tmp_path: Path,
) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(client, notifier, email="demo-wallet@acme.ca")
    headers = auth_headers(login)
    company_id = login["company"]["id"]
    provider.events.append(subscription_event(company_id, plan_code="demo"))
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200

    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    with Session(engine) as session:
        company = session.get(Company, UUID(company_id))
        assert company is not None
        company.subscription_plan = "enterprise"
        session.commit()
    engine.dispose()

    subscription = client.get("/api/v1/billing/subscription", headers=headers)
    balance = client.get("/api/v1/billing/ai-credits", headers=headers)

    assert subscription.json()["plan_code"] == "base"
    assert subscription.json()["status"] == "active"
    payload = balance.json()
    assert payload["monthly_allocation"] == payload["monthly_included"] == 6500
    assert payload["monthly_used"] == 0
    assert payload["monthly_remaining"] == 6500
    assert payload["purchased_total_available"] == payload["purchased_remaining"] == 0
    assert payload["total_available"] == payload["total_remaining"] == 6500
    assert payload["billing_period_start"] == f'{payload["billing_period"]}-01T00:00:00Z'
    year, month = map(int, payload["billing_period"].split("-"))
    next_period = f"{year + (month == 12):04d}-{1 if month == 12 else month + 1:02d}"
    assert payload["billing_period_end"] == f"{next_period}-01T00:00:00Z"


def test_active_plan_wallet_uses_catalog_allowance_without_quota_environment(
    billing_environment,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(client, notifier, email="catalog-wallet@acme.ca")
    headers = auth_headers(login)
    provider.events.append(subscription_event(login["company"]["id"], plan_code="demo"))
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200
    monkeypatch.delenv("AI_QUOTA_LIMITS")
    get_settings.cache_clear()

    demo = client.get("/api/v1/billing/ai-credits", headers=headers).json()
    assert demo["monthly_allocation"] == demo["monthly_included"] == 6500
    assert demo["monthly_used"] == 0
    assert demo["monthly_remaining"] == 6500
    assert demo["purchased_total_available"] == demo["purchased_remaining"] == 0
    assert demo["total_available"] == demo["total_remaining"] == 6500

    provider.events.append(
        subscription_event(
            login["company"]["id"],
            event_id="evt_professional_wallet",
            plan_code="professional",
        )
    )
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200
    professional = client.get("/api/v1/billing/ai-credits", headers=headers).json()
    assert professional["monthly_included"] == 25000
    assert professional["monthly_remaining"] == 25000
    assert professional["purchased_remaining"] == 0
    assert professional["total_remaining"] == 25000


def test_existing_professional_subscription_keeps_acquired_credits(
    billing_environment,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(client, notifier, email="acquired-wallet@acme.ca")
    headers = auth_headers(login)
    company_id = login["company"]["id"]
    provider.events.append(
        subscription_event(company_id, event_id="evt_acquired_professional", plan_code="professional")
    )
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200
    monkeypatch.delenv("AI_QUOTA_LIMITS")
    get_settings.cache_clear()

    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    with Session(engine) as session:
        account = session.scalar(select(BillingAccount).where(BillingAccount.company_id == UUID(company_id)))
        assert account is not None
        account.acquired_monthly_ai_credits = 20000
        session.commit()
    engine.dispose()

    kept = client.get("/api/v1/billing/ai-credits", headers=headers).json()
    assert kept["monthly_included"] == 20000
    assert kept["monthly_remaining"] == 20000


def test_credit_api_excludes_active_reservations_from_displayed_usage(
    billing_environment,
    tmp_path: Path,
) -> None:
    client, _, notifier = billing_environment
    login = create_owner(client, notifier, email="reserved-wallet@acme.ca")
    headers = auth_headers(login)
    company_id = UUID(login["company"]["id"])

    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    with Session(engine) as session:
        usage = AIUsageService(session, AIQuotaPolicy(get_settings()))
        usage.add_purchased_credits(company_id, 2)
        session.commit()
        reservation = usage.reserve_credits(
            company_id,
            "demo",
            "in-flight-request",
            6_501,
        )
        assert reservation.reserved_included == 6_500
        assert reservation.reserved_purchased == 1
    engine.dispose()

    balance = client.get("/api/v1/billing/ai-credits", headers=headers).json()
    assert balance["monthly_used"] == 0
    assert balance["monthly_remaining"] == 6_500
    assert balance["purchased_total_available"] == 2
    assert balance["reserved_credits"] == 6_501
    assert balance["available_credits"] == 1
    assert balance["total_available"] == 1
    assert balance["total_remaining"] == 6_502
    assert balance["consumed_percent"] == 0
    assert balance["remaining_percent"] != 100


def test_credit_webhook_rejects_unpaid_or_tenant_mismatched_metadata(billing_environment) -> None:
    client, provider, notifier = billing_environment
    login_a = create_owner(client, notifier, email="credits-a@acme.ca", company_name="Credits A")
    headers_a = auth_headers(login_a)
    company_a = login_a["company"]["id"]
    provider.events.append(subscription_event(company_a, event_id="evt_sub_a"))
    client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )

    login_b = create_owner(client, notifier, email="credits-b@acme.ca", company_name="Credits B")
    headers_b = auth_headers(login_b)
    company_b = login_b["company"]["id"]
    provider.events.append(subscription_event(company_b, event_id="evt_sub_b"))
    client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )

    provider.events.append(credit_checkout_event(
        company_a,
        event_id="evt_wrong_customer",
        customer_id=f"cus_{company_b}",
    ))
    wrong_customer = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert wrong_customer.status_code == 400

    provider.events.append(credit_checkout_event(
        company_a,
        event_id="evt_unpaid",
        payment_status="unpaid",
    ))
    unpaid = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert unpaid.status_code == 200
    assert unpaid.json() == {"processed": True}

    provider.events.append(credit_checkout_event(
        company_a,
        event_id="evt_unknown_pack",
        metadata={
            "avenqo_kind": "ai_credit_pack",
            "avenqo_company_id": company_a,
            "avenqo_credit_pack": "forged",
            "avenqo_plan_code": "professional",
            "avenqo_credits": "999999999",
        },
    ))
    unknown_pack = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert unknown_pack.status_code == 400

    provider.events.append(credit_checkout_event(
        company_a,
        event_id="evt_tampered_credits",
        metadata={
            "avenqo_kind": "ai_credit_pack",
            "avenqo_company_id": company_a,
            "avenqo_credit_pack": "professional_extra",
            "avenqo_plan_code": "professional",
            "avenqo_credits": "999999999",
        },
    ))
    tampered_credits = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert tampered_credits.status_code == 400

    localized_event = credit_checkout_event(
        company_a,
        event_id="evt_localized_amount",
        amount_total=1400,
    )
    localized_event["data"]["object"]["currency"] = "cad"
    provider.events.append(localized_event)
    localized_amount = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert localized_amount.status_code == 200

    balance_a = client.get("/api/v1/billing/ai-credits", headers=headers_a).json()
    balance_b = client.get("/api/v1/billing/ai-credits", headers=headers_b).json()
    assert balance_a["purchased_remaining"] == 25000
    assert balance_b["purchased_remaining"] == 0


@pytest.mark.parametrize("billing_reason", ["subscription_cycle", "subscription_create"])
def test_professional_packs_accumulate_then_survive_subscription_renewal(
    billing_environment,
    billing_reason,
    tmp_path,
) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(
        client,
        notifier,
        email="renewal@acme.ca",
        company_name="Renewal Inc",
    )
    headers = auth_headers(login)
    company_id = login["company"]["id"]
    provider.events.append(subscription_event(company_id, event_id="evt_renewal_sub"))
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200

    assert client.get("/api/v1/billing/credit-packs", headers=headers).json() == [
        {"code": "credits_25000", "credits": 25000, "price_usd": 69.99, "price_cad": 69.99, "price_cents": 6999, "currency": "CAD"},
        {"code": "credits_65000", "credits": 65000, "price_usd": 129.99, "price_cad": 129.99, "price_cents": 12999, "currency": "CAD"},
    ]
    assert client.post(
        "/api/v1/billing/credit-packs/checkout",
        json={"pack_code": "demo_extra"},
        headers=headers,
    ).status_code == 400

    first_pack = credit_checkout_event(company_id, event_id="evt_pack_one")
    second_pack = credit_checkout_event(company_id, event_id="evt_pack_two")
    provider.events.extend([first_pack, second_pack])
    for _ in range(2):
        assert client.post(
            "/api/v1/billing/webhook",
            content=b"{}",
            headers={"Stripe-Signature": "valid_signature"},
        ).json() == {"processed": True}

    accumulated = client.get("/api/v1/billing/ai-credits", headers=headers).json()
    assert accumulated["monthly_included"] == 25000
    assert accumulated["purchased_remaining"] == 50000
    assert accumulated["total_remaining"] == 75000

    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    with Session(engine) as session:
        balance = session.scalar(select(TenantAICreditBalance).where(TenantAICreditBalance.company_id == UUID(company_id)))
        balance.monthly_used = 7000
        session.commit()
    engine.dispose()
    renewal = invoice_event(
        company_id,
        event_id="evt_subscription_cycle",
        billing_reason=billing_reason,
    )
    provider.events.extend([renewal, renewal])
    reset = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    duplicate = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert reset.json() == {"processed": True}
    assert duplicate.json() == {"processed": False}

    renewed = client.get("/api/v1/billing/ai-credits", headers=headers).json()
    assert renewed["monthly_included"] == 25000
    assert renewed["monthly_used"] == 0
    assert renewed["purchased_remaining"] == 50000
    assert renewed["total_remaining"] == 75000


def test_professional_pack_purchases_are_idempotent_by_session_and_payment(
    billing_environment,
    tmp_path: Path,
) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(client, notifier, email="durable-packs@acme.ca")
    headers = auth_headers(login)
    company_id = login["company"]["id"]
    provider.events.append(subscription_event(company_id, event_id="evt_durable_sub"))
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200

    expected_packs = (
        ("professional_6500", "price_credit_professional_6500", 6_500, 1_000),
        ("professional_25000", "price_credit_professional_25000", 25_000, 2_500),
    )
    for index, (pack_code, price_id, credits, amount) in enumerate(expected_packs, start=1):
        checkout = client.post(
            "/api/v1/billing/credit-packs/checkout",
            json={"pack_code": pack_code},
            headers=headers,
        )
        assert checkout.status_code == 200
        created = provider.credit_checkouts[-1]
        assert created["price_id"] == price_id
        assert created["metadata"]["avenqo_credits"] == str(credits)
        session_id = f"cs_created_{index}"
        payment_intent_id = f"pi_durable_{index}"
        provider.events.append(credit_checkout_event(
            company_id,
            event_id=f"evt_durable_paid_{index}",
            checkout_session_id=session_id,
            payment_intent_id=payment_intent_id,
            amount_total=amount,
            metadata=created["metadata"],
        ))
        assert client.post(
            "/api/v1/billing/webhook",
            content=b"{}",
            headers={"Stripe-Signature": "valid_signature"},
        ).json() == {"processed": True}

        provider.events.append(credit_checkout_event(
            company_id,
            event_id=f"evt_duplicate_session_{index}",
            checkout_session_id=session_id,
            payment_intent_id=payment_intent_id,
            amount_total=amount,
            metadata=created["metadata"],
        ))
        provider.events.append(credit_checkout_event(
            company_id,
            event_id=f"evt_duplicate_payment_{index}",
            checkout_session_id=f"cs_replayed_{index}",
            payment_intent_id=payment_intent_id,
            amount_total=amount,
            metadata=created["metadata"],
        ))
        for _ in range(2):
            assert client.post(
                "/api/v1/billing/webhook",
                content=b"{}",
                headers={"Stripe-Signature": "valid_signature"},
            ).json() == {"processed": True}

    balance = client.get("/api/v1/billing/ai-credits", headers=headers).json()
    assert balance["purchased_remaining"] == 31_500

    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    with Session(engine) as session:
        purchases = list(session.scalars(
            select(AICreditPurchase).where(
                AICreditPurchase.company_id == UUID(company_id)
            )
        ))
        assert len(purchases) == 2
        assert {purchase.pack_code for purchase in purchases} == {
            "professional_6500",
            "professional_25000",
        }
        assert all(purchase.status == "paid" for purchase in purchases)
        assert session.query(TenantAICreditLedgerEntry).filter_by(
            transaction_type="purchase_grant"
        ).count() == 2
    engine.dispose()


def test_delayed_async_payment_uses_purchase_snapshot_after_subscription_change(
    billing_environment,
    tmp_path: Path,
) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(client, notifier, email="async-pack@acme.ca")
    headers = auth_headers(login)
    company_id = login["company"]["id"]
    provider.events.append(subscription_event(company_id, event_id="evt_async_sub"))
    client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert client.post(
        "/api/v1/billing/credit-packs/checkout",
        json={"pack_code": "professional_6500"},
        headers=headers,
    ).status_code == 200
    created = provider.credit_checkouts[-1]

    pending = credit_checkout_event(
        company_id,
        event_id="evt_async_pending",
        payment_status="unpaid",
        checkout_session_id="cs_created_1",
        payment_intent_id="pi_async",
        metadata=created["metadata"],
    )
    failed = credit_checkout_event(
        company_id,
        event_id="evt_async_failed",
        event_type="checkout.session.async_payment_failed",
        payment_status="unpaid",
        checkout_session_id="cs_created_1",
        payment_intent_id="pi_async",
        metadata=created["metadata"],
    )
    provider.events.extend([pending, failed])
    for _ in range(2):
        assert client.post(
            "/api/v1/billing/webhook",
            content=b"{}",
            headers={"Stripe-Signature": "valid_signature"},
        ).status_code == 200
    assert client.get("/api/v1/billing/ai-credits", headers=headers).json()[
        "purchased_remaining"
    ] == 0

    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    with Session(engine) as session:
        account = session.scalar(select(BillingAccount).where(
            BillingAccount.company_id == UUID(company_id)
        ))
        assert account is not None
        account.status = "canceled"
        session.commit()
    engine.dispose()

    provider.events.append(credit_checkout_event(
        company_id,
        event_id="evt_async_succeeded",
        event_type="checkout.session.async_payment_succeeded",
        payment_status="unpaid",
        checkout_session_id="cs_created_1",
        payment_intent_id="pi_async",
        metadata=created["metadata"],
    ))
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200
    assert client.get("/api/v1/billing/ai-credits", headers=headers).json()[
        "purchased_remaining"
    ] == 6_500


def test_refund_reverses_only_unconsumed_purchase_credits_and_flags_shortfall(
    billing_environment,
    tmp_path: Path,
) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(client, notifier, email="refund-pack@acme.ca")
    headers = auth_headers(login)
    company_id = login["company"]["id"]
    provider.events.append(subscription_event(company_id, event_id="evt_refund_sub"))
    client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    client.post(
        "/api/v1/billing/credit-packs/checkout",
        json={"pack_code": "professional_6500"},
        headers=headers,
    )
    created = provider.credit_checkouts[-1]
    provider.events.append(credit_checkout_event(
        company_id,
        event_id="evt_refund_paid",
        checkout_session_id="cs_created_1",
        payment_intent_id="pi_refund",
        metadata=created["metadata"],
    ))
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200

    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    with Session(engine) as session:
        usage = AIUsageService(session, AIQuotaPolicy(get_settings()))
        balance = session.get(TenantAICreditBalance, UUID(company_id))
        assert balance is not None
        balance.monthly_used = 25_000
        session.commit()
        usage.record_usage(UUID(company_id), "professional")
        session.commit()
    engine.dispose()

    refund = {
        "id": "evt_full_refund",
        "type": "charge.refunded",
        "data": {"object": {
            "id": "ch_refund",
            "customer": f"cus_{company_id}",
            "payment_intent": "pi_refund",
            "amount": 1_000,
            "amount_refunded": 1_000,
            "currency": "usd",
            "metadata": created["metadata"],
        }},
    }
    provider.events.append(refund)
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200
    assert client.get("/api/v1/billing/ai-credits", headers=headers).json()[
        "purchased_remaining"
    ] == 0

    provider.events.append({
        **refund,
        "id": "evt_same_cumulative_refund",
    })
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200
    assert client.get("/api/v1/billing/ai-credits", headers=headers).json()[
        "purchased_remaining"
    ] == 0

    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    with Session(engine) as session:
        purchase = session.scalar(select(AICreditPurchase).where(
            AICreditPurchase.stripe_payment_intent_id == "pi_refund"
        ))
        assert purchase is not None
        assert purchase.credits_reversed == 6_499
        assert purchase.refund_shortfall_credits == 1
        assert purchase.review_required is True
        assert purchase.status == "refund_review"
        assert session.query(TenantAICreditLedgerEntry).filter_by(
            transaction_type="purchase_refund"
        ).count() == 1
    engine.dispose()


@pytest.mark.parametrize("configured_currency", ["cad", "usd"])
def test_stripe_credit_checkout_uses_approved_cad_amount(monkeypatch: pytest.MonkeyPatch, configured_currency) -> None:
    captured: dict[str, Any] = {}

    def create_session(params) -> SimpleNamespace:
        captured.update(params)
        return SimpleNamespace(id="cs_inline", url="https://checkout.stripe.test/inline")

    monkeypatch.setattr(
        "backend.app.services.stripe_gateway.stripe.StripeClient",
        lambda key: SimpleNamespace(v1=SimpleNamespace(
            prices=SimpleNamespace(retrieve=lambda price_id: {"currency": configured_currency, "unit_amount": 1999, "product": "prod_credits", "recurring": None}),
            checkout=SimpleNamespace(sessions=SimpleNamespace(create=create_session)),
        )),
    )
    metadata = {
        "avenqo_kind": "ai_credit_pack",
        "avenqo_company_id": "company-1",
        "avenqo_credit_pack": "credits_6500",
        "avenqo_plan_code": "base",
        "avenqo_credits": "6500",
    }

    checkout = StripeGateway("sk_test").create_credit_checkout(
        "cus_company_1",
        "price_credit_professional",
        metadata,
        "https://app.test/success",
        "https://app.test/cancel",
    )

    assert checkout == CreditCheckoutSession(
        id="cs_inline",
        url="https://checkout.stripe.test/inline",
    )
    assert captured["mode"] == "payment"
    assert captured["adaptive_pricing"] == {"enabled": False}
    assert captured["currency"] == "cad"
    if configured_currency == "cad":
        assert captured["line_items"] == [{"price": "price_credit_professional", "quantity": 1}]
    else:
        assert captured["line_items"] == [{"price_data": {"currency": "cad", "unit_amount": 1999, "product": "prod_credits"}, "quantity": 1}]
    assert captured["metadata"] == metadata
    assert captured["payment_intent_data"] == {"metadata": metadata}


def test_stripe_subscription_checkout_uses_price_and_adaptive_pricing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def create_session(**kwargs: Any) -> SimpleNamespace:
        captured.update(kwargs)
        return SimpleNamespace(url="https://checkout.stripe.test/subscription")

    monkeypatch.setattr(
        "backend.app.services.stripe_gateway.stripe.checkout.Session.create",
        create_session,
    )
    monkeypatch.setattr(
        "backend.app.services.stripe_gateway.stripe.Price.retrieve",
        lambda *_args, **_kwargs: {"recurring": {"interval": "month"}},
    )

    url = StripeGateway("sk_test").create_checkout(
        "cus_company_1",
        "price_professional",
        "company-1",
        "https://app.test/success",
        "https://app.test/cancel",
    )

    assert url == "https://checkout.stripe.test/subscription"
    assert captured["mode"] == "subscription"
    assert captured["line_items"] == [{"price": "price_professional", "quantity": 1}]
    assert captured["adaptive_pricing"] == {"enabled": False}
    assert captured["subscription_data"] == {
        "metadata": {"avenqo_company_id": "company-1"},
    }


def test_stripe_subscription_checkout_rejects_non_monthly_price(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "backend.app.services.stripe_gateway.stripe.Price.retrieve",
        lambda *_args, **_kwargs: {"recurring": {"interval": "week"}},
    )

    with pytest.raises(ValueError, match="must recur monthly or yearly"):
        StripeGateway("sk_test").create_checkout(
            "cus_company_1",
            "price_yearly",
            "company-1",
            "https://app.test/success",
            "https://app.test/cancel",
        )


def test_modern_stripe_tax_webhook_preserves_base_breakdown(billing_environment) -> None:
    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier, email="tax-modern@acme.ca")
    event = invoice_event(
        owner["company"]["id"],
        event_id="evt_tax_modern",
        invoice_id="in_tax_modern",
        plan_code="base",
        total_taxes=[
            {
                "amount": 150,
                "taxable_amount": 2999,
                "tax_behavior": "exclusive",
                "tax_rate_details": {"tax_rate": "txr_gst"},
                "_avenqo_tax_rate": {"tax_type": "gst", "percentage": 5, "country": "CA"},
                "taxability_reason": "standard_rated",
            },
            {
                "amount": 299,
                "tax_rate_details": {"tax_rate": "txr_qst"},
                "_avenqo_tax_rate": {"tax_type": "qst", "percentage": 9.975, "state": "QC"},
            },
        ],
    )
    # Modern Stripe payloads omit the legacy total_tax_amounts key.
    event["data"]["object"].pop("total_tax_amounts", None)
    event["data"]["object"]["subtotal"] = 2999
    event["data"]["object"]["total"] = 3448
    event["data"]["object"]["amount_due"] = 3448
    event["data"]["object"]["amount_paid"] = 3448
    event["data"]["object"]["lines"]["data"][0]["amount"] = 2999
    provider.events.append(event)

    webhook = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert webhook.status_code == 200
    invoices = client.get("/api/v1/billing/invoices", headers=auth_headers(owner)).json()
    assert len(invoices) == 1
    persisted = invoices[0]
    assert persisted["plan_code"] == "base"
    assert persisted["tax_total"] == 449
    assert persisted["amount_paid"] == 3448
    assert [tax["name"] for tax in persisted["billing_details"]["tax_breakdown"]] == ["TPS", "TVQ"]


def test_factures_sont_isolees_et_webhooks_idempotents(billing_environment) -> None:
    client, provider, notifier = billing_environment
    acme = create_owner(client, notifier)
    nova = create_owner(client, notifier, "owner@nova.ca", "Nova Commerce")
    company_id = acme["company"]["id"]
    paid_event = invoice_event(company_id)
    repeated_invoice = invoice_event(company_id, event_id="evt_invoice_replayed")
    provider.events.extend([paid_event, repeated_invoice])
    first = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    second = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert first.json() == {"processed": True}
    assert second.json() == {"processed": True}
    invoices = client.get("/api/v1/billing/invoices", headers=auth_headers(acme)).json()
    assert len(invoices) == 1
    invoice = invoices[0]
    assert invoice["plan_code"] == "professional"
    assert invoice["currency"] == "cad"
    assert invoice["subtotal"] == 6000
    assert invoice["tax_total"] == 700
    assert invoice["total"] == 6700
    assert invoice["amount_paid"] == 6700
    assert invoice["status"] == "paid"
    assert invoice["stripe_subscription_id"] == "sub_acme"
    assert invoice["line_items"][0]["product_id"] == "prod_professional"
    assert invoice["billing_details"]["address"]["country"] == "CA"
    assert invoice["billing_details"]["tax_breakdown"][0]["amount"] == 700
    assert invoice["tax_identifiers"][0]["type"] == "ca_bn"
    assert invoices[0]["period_start"] is not None
    assert invoices[0]["period_end"] is not None
    assert len(notifier.invoice_emails) == 1
    assert notifier.invoice_emails[0]["recipient"] == "billing+owner@acme.ca"

    invoice_id = invoice["id"]
    history = client.get(
        "/api/v1/billing/invoices/history?offset=0&limit=1",
        headers=auth_headers(acme),
    ).json()
    assert history["total"] == 1
    assert history["items"][0]["id"] == invoice_id

    csv_export = client.get(
        f"/api/v1/billing/invoices/{invoice_id}/export/csv",
        headers=auth_headers(acme),
    )
    assert csv_export.status_code == 200
    assert "AVQ-0001" in csv_export.text
    assert "6700" in csv_export.text

    xlsx_export = client.get(
        "/api/v1/billing/invoices/export/xlsx",
        params={"start": "2025-01-01T00:00:00Z", "end": "2026-01-01T00:00:00Z"},
        headers=auth_headers(acme),
    )
    assert xlsx_export.status_code == 200
    assert xlsx_export.content.startswith(b"PK")

    fiscal_export = client.get(
        "/api/v1/billing/invoices/export/csv?fiscal_year=2025",
        headers=auth_headers(acme),
    )
    assert fiscal_export.status_code == 200
    assert "in_acme" in fiscal_export.text
    fiscal = client.get(
        "/api/v1/billing/invoices/fiscal/2025",
        headers=auth_headers(acme),
    ).json()
    assert fiscal == {
        "fiscal_year": 2025,
        "invoices_paid": 1,
        "totals_by_currency": [{
            "currency": "CAD",
            "subscription_expense": 6000,
            "taxes_paid": 700,
            "total_paid": 6700,
        }],
        "missing_or_unpaid_invoices": 0,
    }
    fiscal_pdf = client.get(
        "/api/v1/billing/invoices/fiscal/2025/pdf",
        headers=auth_headers(acme),
    )
    assert fiscal_pdf.status_code == 200
    assert fiscal_pdf.content.startswith(b"%PDF")
    assert "fiscal-summary" in fiscal_pdf.headers["content-disposition"]

    official_pdf = client.get(
        f"/api/v1/billing/invoices/{invoice_id}/pdf",
        headers=auth_headers(acme),
        follow_redirects=False,
    )
    assert official_pdf.status_code == 307
    assert official_pdf.headers["location"] == "https://invoice.stripe.test/in_acme.pdf"

    for path in (
        f"/api/v1/billing/invoices/{invoice_id}",
        f"/api/v1/billing/invoices/{invoice_id}/pdf",
        f"/api/v1/billing/invoices/{invoice_id}/export/csv",
    ):
        assert client.get(path, headers=auth_headers(nova), follow_redirects=False).status_code == 404
    provider.events.append(invoice_event(
        company_id,
        event_id="evt_invoice_failed",
        event_type="invoice.payment_failed",
    ))
    failed = client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    )
    assert failed.json() == {"processed": True}
    assert client.get("/api/v1/billing/invoices", headers=auth_headers(acme)).json()[0]["status"] == "open"
    assert len(notifier.invoice_emails) == 1
    assert client.get("/api/v1/billing/invoices", headers=auth_headers(nova)).json() == []
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "invalid"},
    ).status_code == 400


@pytest.mark.parametrize(
    ("plan_code", "expected_plan"),
    [("demo", "base"), ("professional", "professional")],
)
def test_subscription_invoice_uses_stripe_plan_and_currency(
    billing_environment,
    plan_code: str,
    expected_plan: str,
) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(
        client,
        notifier,
        email=f"{plan_code}@acme.ca",
        company_name=f"{plan_code.title()} Company",
    )
    provider.events.append(
        invoice_event(
            login["company"]["id"],
            event_id=f"evt_{plan_code}_invoice",
            invoice_id=f"in_{plan_code}",
            plan_code=plan_code,
        )
    )

    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200
    invoice = client.get(
        "/api/v1/billing/invoices",
        headers=auth_headers(login),
    ).json()[0]
    assert invoice["plan_code"] == expected_plan
    assert invoice["currency"] == "cad"
    assert invoice["amount_paid"] == 6700


def test_invoice_email_uses_existing_transport_and_localized_stripe_values(
    billing_environment,
    tmp_path: Path,
) -> None:
    client, provider, notifier = billing_environment
    login = create_owner(client, notifier, email="correo@acme.ca", company_name="Acme España")
    company_id = login["company"]["id"]
    provider.events.append(invoice_event(company_id, event_id="evt_email_content"))
    assert client.post(
        "/api/v1/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "valid_signature"},
    ).status_code == 200

    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    with Session(engine) as session:
        company = session.get(Company, UUID(company_id))
        assert company is not None
        from backend.app.services.tenant_locale_service import upsert_profile
        upsert_profile(session, company.id, primary_locale="es")
        invoice = InvoiceFiscalService(session).get_company_invoices(company.id)[0][0]
        transport = RecordingEmailTransport()
        AccountNotificationService(get_settings(), transport).send_invoice_paid(
            company.billing_email,
            company,
            invoice,
        )

    assert len(transport.messages) == 1
    message = transport.messages[0]
    assert message["recipient"] == "billing+correo@acme.ca"
    assert message["subject"] == "Factura AVQ-0001 pagada"
    assert "Total pagado: 67.00 CAD" in message["text_body"]
    assert "https://invoice.stripe.test/in_acme.pdf" in message["text_body"]
    assert "<p" in message["html_body"]
    assert "avenqo-email-logo.png" in message["html_body"]
    engine.dispose()


def test_invoice_sync_failure_is_distinguished_from_an_empty_history(monkeypatch):
    from unittest.mock import MagicMock
    from backend.app.routers.billing import _backfill_stripe_invoices
    db = MagicMock()
    def unavailable(*args, **kwargs):
        raise RuntimeError("provider unavailable")
    monkeypatch.setattr("backend.app.routers.billing.sync_customer_invoices", unavailable)
    assert _backfill_stripe_invoices(db, MagicMock(), get_settings(), __import__("uuid").uuid4()) is False
    db.rollback.assert_called_once()


def test_avenqo_pdf_contains_actual_addons_and_paid_balance(billing_environment):
    from io import BytesIO
    from pypdf import PdfReader
    from backend.app.models import BillingInvoice
    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier, email="pdf@example.ca", company_name="PDF Client")
    other = create_owner(client, notifier, email="otherpdf@example.ca", company_name="Other PDF")
    factory = client.app.dependency_overrides[get_db]
    with next(factory()) as db:
        invoice = BillingInvoice(id=uuid4(), company_id=UUID(owner["company"]["id"]), stripe_invoice_id="in_pdf_native",
            number="AVQ-PDF-01", status="paid", currency="cad", plan_code="base", subtotal=3999, total=3999,
            tax_total=0, discount_total=0, amount_paid=3999, amount_due=3999, issued_at=datetime.now(timezone.utc),
            line_items=[{"description":"Avenqo Base", "quantity":1, "amount":2999}, {"description":"Starter - 1000 crédits IA", "quantity":1, "amount":1000}],
            invoice_pdf="https://invoice.stripe.test/original.pdf")
        db.add(invoice); db.commit(); invoice_id = invoice.id
    response = client.get(f"/api/v1/billing/invoices/{invoice_id}/avenqo-pdf", headers=auth_headers(owner))
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    text = " ".join(page.extract_text() for page in PdfReader(BytesIO(response.content)).pages)
    assert "Avenqo Base" in text and "Starter - 1000 crédits IA" in text
    assert "39,99 CAD" in text and "Solde à payer" in text and "0,00 CAD" in text
    assert "PAYÉE" in text and "illimité" not in text
    assert client.get(f"/api/v1/billing/invoices/{invoice_id}/avenqo-pdf", headers=auth_headers(other)).status_code == 404
    original = client.get(
        f"/api/v1/billing/invoices/{invoice_id}/pdf",
        headers=auth_headers(owner),
        follow_redirects=False,
    )
    assert original.status_code == 307
    assert original.headers["location"] == "https://invoice.stripe.test/original.pdf"


def test_official_pdf_does_not_fall_back_to_an_avenqo_copy(billing_environment):
    from backend.app.models import BillingInvoice
    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier, email="nopdf@example.ca", company_name="No PDF Client")
    factory = client.app.dependency_overrides[get_db]
    with next(factory()) as db:
        invoice = BillingInvoice(
            id=uuid4(),
            company_id=UUID(owner["company"]["id"]),
            stripe_invoice_id="in_pdf_missing",
            number="AVQ-PDF-02",
            status="paid",
            currency="cad",
            plan_code="base",
            subtotal=3999,
            total=3999,
            tax_total=0,
            discount_total=0,
            amount_paid=3999,
            amount_due=0,
            issued_at=datetime.now(timezone.utc),
            line_items=[{"description": "Avenqo Base", "quantity": 1, "amount": 3999}],
            invoice_pdf=None,
        )
        db.add(invoice)
        db.commit()
        invoice_id = invoice.id
    official = client.get(f"/api/v1/billing/invoices/{invoice_id}/pdf", headers=auth_headers(owner), follow_redirects=False)
    assert official.status_code == 404
    copy = client.get(f"/api/v1/billing/invoices/{invoice_id}/avenqo-pdf", headers=auth_headers(owner))
    assert copy.status_code == 200
    assert copy.content.startswith(b"%PDF")


def test_new_pack_catalog_is_shared_but_cannot_sell_before_validation(billing_environment):
    from backend.app.models import AICreditPackOffer
    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier, email="catalog@example.ca", company_name="Catalogue Client")
    client.get("/api/v1/billing/subscription", headers=auth_headers(owner))
    factory = client.app.dependency_overrides[get_db]
    with next(factory()) as db:
        db.add(AICreditPackOffer(code="starter_1000_v1", name="Starter", credits=1000, price_cents=1000, enabled=False))
        account = db.scalar(select(BillingAccount).where(BillingAccount.company_id==UUID(owner["company"]["id"])))
        account.status="active"
        account.stripe_customer_id=f"cus_{owner['company']['id']}"
        db.commit()
    response=client.get("/api/v1/billing/credit-packs",headers=auth_headers(owner))
    assert response.status_code==200
    assert len(response.json()) == 1
    assert response.json()[0]["code"] == "starter_1000_v1"
    assert response.json()[0]["credits"]==1000 and response.json()[0]["enabled"] is False
    checkout=client.post("/api/v1/billing/credit-packs/checkout",json={"pack_code":"starter_1000_v1"},headers=auth_headers(owner))
    assert checkout.status_code==400 and provider.credit_checkouts==[]
    legacy_fallback = client.post("/api/v1/billing/credit-packs/checkout", json={"pack_code": "credits_6500"}, headers=auth_headers(owner))
    assert legacy_fallback.status_code == 400 and provider.credit_checkouts == []
    assert client.get("/api/v1/admin/credit-packs",headers=auth_headers(owner)).status_code==403


def test_enabled_canonical_catalog_supersedes_disabled_legacy_offers(billing_environment):
    from backend.app.models import AICreditPackOffer

    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier, email="canonical-packs@example.ca", company_name="Canonical Catalogue")
    headers = auth_headers(owner)
    client.get("/api/v1/billing/subscription", headers=headers)
    factory = client.app.dependency_overrides[get_db]
    with next(factory()) as db:
        db.add_all([
            AICreditPackOffer(code="starter_1000_v1", name="Legacy", credits=1000, price_cents=1000, enabled=False),
            AICreditPackOffer(code="credits_6500", name="Starter", credits=6500, price_cents=1999, enabled=True),
            AICreditPackOffer(code="credits_25000", name="Growth", credits=25000, price_cents=6999, enabled=True),
            AICreditPackOffer(code="credits_65000", name="Scale", credits=65000, price_cents=12999, enabled=True),
        ])
        db.commit()
    response = client.get("/api/v1/billing/credit-packs", headers=headers)
    assert response.status_code == 200
    assert [(p["code"], p["credits"], p["price_cents"], p["enabled"]) for p in response.json()] == [
        ("credits_6500", 6500, 1999, True),
        ("credits_25000", 25000, 6999, True),
        ("credits_65000", 65000, 12999, True),
    ]
    assert provider.credit_checkouts == []


def test_versioned_pack_fulfills_server_terms_once_and_rejects_wrong_subtotal(billing_environment):
    from backend.app.models import AICreditPackOffer
    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier, email="newpack@example.ca", company_name="New Pack Client")
    headers=auth_headers(owner); company_id=owner["company"]["id"]
    client.get("/api/v1/billing/subscription",headers=headers)
    factory=client.app.dependency_overrides[get_db]
    with next(factory()) as db:
        db.add(AICreditPackOffer(code="starter_1000_v1",name="Starter",credits=1000,price_cents=1000,enabled=True))
        account=db.scalar(select(BillingAccount).where(BillingAccount.company_id==UUID(company_id)))
        account.status="active"; account.stripe_customer_id=f"cus_{company_id}"; db.commit()
    checkout=client.post("/api/v1/billing/credit-packs/checkout",json={"pack_code":"starter_1000_v1"},headers=headers)
    assert checkout.status_code==200
    metadata=provider.credit_checkouts[0]["metadata"]
    assert metadata["avenqo_credits"]=="1000" and metadata["avenqo_price_cents"]=="1000"
    event=credit_checkout_event(company_id,checkout_session_id="cs_created_1",payment_intent_id="pi_starter_1",metadata=metadata)
    event["data"]["object"]["amount_subtotal"]=1000
    event["data"]["object"]["currency"]="cad"
    from copy import deepcopy
    bad_event=deepcopy(event); bad_event["id"]="evt_starter_wrong_amount"
    bad_event["data"]["object"]["amount_subtotal"]=999
    provider.events.append(bad_event)
    assert client.post("/api/v1/billing/webhook",content=b"{}",headers={"Stripe-Signature":"valid_signature"}).status_code==400
    provider.events.extend([event,event])
    assert client.post("/api/v1/billing/webhook",content=b"{}",headers={"Stripe-Signature":"valid_signature"}).json()=={"processed":True}
    assert client.post("/api/v1/billing/webhook",content=b"{}",headers={"Stripe-Signature":"valid_signature"}).json()=={"processed":False}
    balance=client.get("/api/v1/billing/ai-credits",headers=headers).json()
    assert balance["purchased_remaining"]==1000 and balance["monthly_included"]==6500

def test_credit_balance_does_not_require_stripe_and_remains_tenant_scoped(billing_environment, monkeypatch):
    client, provider, notifier = billing_environment
    first = create_owner(client, notifier, email='credit-no-gateway-first@example.com')
    second = create_owner(client, notifier, email='credit-no-gateway-second@example.com')
    provider.events.append(subscription_event(second['company']['id'], plan_code='professional'))
    assert client.post('/api/v1/billing/webhook', content=b'{}', headers={'Stripe-Signature':'valid_signature'}).status_code == 200
    from backend.app.dependencies.billing import get_billing_provider
    def forbidden_gateway():
        raise AssertionError('local ledger must not require Stripe')
    client.app.dependency_overrides[get_billing_provider] = forbidden_gateway
    response = client.get('/api/v1/billing/ai-credits?company_id=' + second['company']['id'], headers=auth_headers(first))
    assert response.status_code == 200
    second_balance = client.get('/api/v1/billing/ai-credits', headers=auth_headers(second))
    assert second_balance.status_code == 200
    assert second_balance.json()['monthly_included'] == 25000
    assert response.json()['monthly_included'] == 6500
    assert client.get('/api/v1/billing/ai-credits').status_code == 401


def test_credit_packs_blocked_in_stripe_live_without_explicit_opt_in(billing_environment, monkeypatch) -> None:
    from backend.app.config.settings import get_settings
    from backend.app.models import AICreditPackOffer, AICreditPurchase

    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier, email="live-guard@example.ca", company_name="Live Guard Corp")
    headers = auth_headers(owner)
    company_id = UUID(owner["company"]["id"])
    client.get("/api/v1/billing/subscription", headers=headers)
    factory = client.app.dependency_overrides[get_db]
    with next(factory()) as db:
        db.add_all([
            AICreditPackOffer(code="credits_6500", name="Starter", credits=6500, price_cents=1999, enabled=True),
            AICreditPackOffer(code="credits_25000", name="Growth", credits=25000, price_cents=6999, enabled=True),
            AICreditPackOffer(code="credits_65000", name="Scale", credits=65000, price_cents=12999, enabled=True),
        ])
        account = db.scalar(select(BillingAccount).where(BillingAccount.company_id == company_id))
        account.status = "active"
        account.stripe_customer_id = f"cus_{company_id}"
        db.commit()

    # Case 1: Live Stripe key without explicit opt-in
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_test_guard")
    monkeypatch.setenv("STRIPE_LIVE_CREDIT_PACKS_ENABLED", "false")
    get_settings.cache_clear()
    try:
        packs_res = client.get("/api/v1/billing/credit-packs", headers=headers)
        assert packs_res.status_code == 200
        assert len(packs_res.json()) == 3
        assert all(p["enabled"] is False for p in packs_res.json())

        checkout_res = client.post(
            "/api/v1/billing/credit-packs/checkout",
            json={"pack_code": "credits_6500"},
            headers=headers,
        )
        assert checkout_res.status_code == 400
        assert "Stripe TEST" in checkout_res.text
        assert provider.credit_checkouts == []
        with next(factory()) as db:
            assert db.scalars(select(AICreditPurchase).where(AICreditPurchase.company_id == company_id)).all() == []

        # Case 2: Production environment even with sk_test_ key (service-level check to avoid mutating auth env)
        from backend.app.services.billing_service import BillingOperationError, BillingService
        from backend.app.models import Company

        prod_settings = get_settings().model_copy(
            update={
                "environment": "production",
                "stripe_secret_key": "sk_test_avenqo",
                "stripe_live_credit_packs_enabled": False,
            }
        )
        with next(factory()) as db:
            company = db.get(Company, company_id)
            svc = BillingService(db, provider, prod_settings, None, notifier)
            packs_prod = svc.list_credit_packs(company_id, "base")
            assert len(packs_prod) == 3
            assert all(p["enabled"] is False for p in packs_prod)
            with pytest.raises(BillingOperationError, match="Stripe TEST"):
                svc.create_credit_checkout(company, "credits_6500")
            assert provider.credit_checkouts == []
    finally:
        monkeypatch.delenv("ENVIRONMENT", raising=False)
        monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_avenqo")
        monkeypatch.delenv("STRIPE_LIVE_CREDIT_PACKS_ENABLED", raising=False)
        get_settings.cache_clear()


def test_credit_packs_allowed_in_stripe_live_only_with_explicit_opt_in(billing_environment, monkeypatch) -> None:
    from backend.app.config.settings import get_settings
    from backend.app.models import AICreditPackOffer

    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier, email="live-optin@example.ca", company_name="Live OptIn Corp")
    headers = auth_headers(owner)
    company_id = UUID(owner["company"]["id"])
    client.get("/api/v1/billing/subscription", headers=headers)
    factory = client.app.dependency_overrides[get_db]
    with next(factory()) as db:
        db.add(AICreditPackOffer(code="credits_6500", name="Starter", credits=6500, price_cents=1999, enabled=True))
        account = db.scalar(select(BillingAccount).where(BillingAccount.company_id == company_id))
        account.status = "active"
        account.stripe_customer_id = f"cus_{company_id}"
        db.commit()

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_test_guard")
    monkeypatch.setenv("STRIPE_LIVE_CREDIT_PACKS_ENABLED", "true")
    get_settings.cache_clear()
    try:
        packs_res = client.get("/api/v1/billing/credit-packs", headers=headers)
        assert packs_res.status_code == 200
        assert packs_res.json()[0]["enabled"] is True

        checkout_res = client.post(
            "/api/v1/billing/credit-packs/checkout",
            json={"pack_code": "credits_6500"},
            headers=headers,
        )
        assert checkout_res.status_code == 200
        assert len(provider.credit_checkouts) == 1
    finally:
        monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_avenqo")
        monkeypatch.delenv("STRIPE_LIVE_CREDIT_PACKS_ENABLED", raising=False)
        get_settings.cache_clear()


def test_commercial_payment_events_are_verified_idempotent_and_not_trial_cash(billing_environment):
    from backend.app.models.platform_notification import PlatformNotification

    client, provider, notifier = billing_environment
    owner = create_owner(client, notifier)
    company_id = owner["company"]["id"]
    paid = invoice_event(company_id, billing_reason="subscription_cycle")
    paid["livemode"] = False
    replay = invoice_event(company_id, event_id="evt_paid_duplicate", billing_reason="subscription_cycle")
    zero = invoice_event(company_id, event_id="evt_zero_trial", invoice_id="in_zero")
    zero["data"]["object"]["amount_paid"] = 0
    failed = invoice_event(company_id, event_id="evt_failed", invoice_id="in_failed", event_type="invoice.payment_failed")
    provider.events.extend([paid, replay, zero, failed])
    for _ in range(4):
        r = client.post("/api/v1/billing/webhook", content=b"{}", headers={"Stripe-Signature": "valid_signature"})
        assert r.status_code == 200, r.text
    session_generator = client.app.dependency_overrides[get_db]()
    db = next(session_generator)
    try:
        rows = db.scalars(select(PlatformNotification)).all()
        events = [row for row in rows if row.event_type != "company_registered"]
        assert sorted(row.event_type for row in events) == ["payment_failed", "payment_succeeded", "subscription_renewed"]
        received = next(row for row in events if row.event_type == "payment_succeeded")
        assert received.safe_metadata["amount_cents"] == 6700
        assert received.safe_metadata["livemode"] is False
        assert not {"customer_email", "customer_address", "customer_tax_ids"} & received.safe_metadata.keys()
    finally:
        session_generator.close()
