"""Stripe webhook with the real stripe-python event object (no fake provider).

stripe-python >= 15 no longer makes ``StripeObject`` a ``dict``; ``event.get`` raised
``AttributeError`` and every signed delivery answered HTTP 500.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.config.settings import get_settings
from backend.app.models import Base, BillingAccount, Company
from backend.app.models.platform_notification import PlatformNotification
from backend.app.services.billing_service import BillingService
from backend.app.services.stripe_gateway import StripeGateway, StripeWebhookSignatureError

SECRET = "whsec_local_unit_test_secret"


class _OfflineGateway(StripeGateway):
    """Real signature verification, no Stripe API call."""

    def list_customer_invoices(self, customer_id, *, limit=100):
        return []

    def get_active_subscription(self, customer_id):
        return None


def _signed(event: dict, secret: str = SECRET) -> tuple[bytes, str]:
    payload = json.dumps(event).encode()
    timestamp = int(time.time())
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return payload, f"t={timestamp},v1={digest}"


def _subscription_event(company_id: str, *, event_id: str = "evt_sdk_1", price: str = "price_professional") -> dict:
    now = int(time.time())
    return {
        "id": event_id,
        "object": "event",
        "type": "customer.subscription.created",
        "created": now,
        "livemode": False,
        "data": {"object": {
            "id": "sub_sdk_1",
            "object": "subscription",
            "customer": "cus_sdk_1",
            "status": "active",
            "cancel_at_period_end": False,
            "current_period_end": now + 2_592_000,
            "metadata": {"avenqo_company_id": company_id},
            "items": {"object": "list", "data": [{
                "id": "si_1",
                "current_period_end": now + 2_592_000,
                "price": {"id": price},
            }]},
        }},
    }


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_local")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("STRIPE_PRICE_BASE", "price_base")
    monkeypatch.setenv("STRIPE_PRICE_PROFESSIONAL", "price_professional")
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


@pytest.fixture
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'sdk-event.db'}")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)() as session:
        yield session


def _company_with_account(session) -> Company:
    company = Company(
        name="SDK Co",
        slug=f"sdk-{uuid4().hex[:8]}",
        email=f"sdk-{uuid4().hex[:6]}@example.com",
        country="CA",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="base",
    )
    session.add(company)
    session.flush()
    session.add(BillingAccount(
        company_id=company.id, plan_code="base", status="inactive", stripe_customer_id="cus_sdk_1",
    ))
    session.commit()
    return company


def test_construct_event_returns_plain_dicts_from_real_sdk() -> None:
    payload, header = _signed(_subscription_event(str(uuid4())))

    event = StripeGateway("sk_test_local").construct_event(payload, header, SECRET)

    assert isinstance(event, dict)
    assert event.get("livemode") is False
    assert isinstance(event["data"]["object"], dict)
    assert isinstance(event["data"]["object"]["items"]["data"][0], dict)


def test_construct_event_rejects_a_bad_signature() -> None:
    payload, header = _signed(_subscription_event(str(uuid4())), secret="whsec_other")

    with pytest.raises(StripeWebhookSignatureError):
        StripeGateway("sk_test_local").construct_event(payload, header, SECRET)


def test_process_webhook_accepts_a_real_sdk_event_and_stays_idempotent(db_session, settings) -> None:
    company = _company_with_account(db_session)
    service = BillingService(db_session, _OfflineGateway("sk_test_local"), settings, None, None)
    payload, header = _signed(_subscription_event(str(company.id)))

    assert service.process_webhook(payload, header) is True
    assert service.process_webhook(payload, header) is False

    account = db_session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    assert account is not None
    assert (account.status, account.plan_code, account.stripe_subscription_id) == (
        "active", "professional", "sub_sdk_1",
    )
    notifications = db_session.scalars(select(PlatformNotification)).all()
    assert [item.event_key for item in notifications] == ["stripe_subscription:sub_sdk_1"]


def test_process_webhook_unknown_price_is_a_configuration_error_not_a_crash(db_session, settings) -> None:
    from backend.app.services.billing_service import BillingConfigurationError

    company = _company_with_account(db_session)
    service = BillingService(db_session, _OfflineGateway("sk_test_local"), settings, None, None)
    payload, header = _signed(_subscription_event(str(company.id), price="price_not_configured"))

    with pytest.raises(BillingConfigurationError):
        service.process_webhook(payload, header)


def test_invoice_company_id_reads_pre_basil_subscription_details_metadata(db_session, settings) -> None:
    company_id = uuid4()
    service = BillingService(db_session, None, settings, None, None)
    captured: dict[str, object] = {}

    def resolve(*, metadata_company_id, customer_id, missing_message):
        captured["metadata_company_id"] = metadata_company_id
        return company_id

    service._resolve_stripe_company_id = resolve  # type: ignore[method-assign]
    invoice = {
        "id": "in_legacy",
        "customer": "cus_sdk_1",
        "metadata": {},
        "subscription_details": {"metadata": {"avenqo_company_id": str(company_id)}},
    }

    assert service._invoice_company_id(invoice) == company_id
    assert captured["metadata_company_id"] == str(company_id)


@pytest.mark.parametrize("event_type", ["customer.subscription.created", "invoice.payment_succeeded"])
def test_provider_only_sandbox_webhook_is_acknowledged_without_tenant(
    db_session, settings, monkeypatch, event_type,
) -> None:
    from backend.app.models import StripeWebhookEvent

    monkeypatch.setattr(settings, "environment", "sandbox")
    service = BillingService(db_session, _OfflineGateway("sk_test_local"), settings, None, None)
    event = _subscription_event(str(uuid4()), event_id="evt_provider_qa")
    event["type"] = event_type
    obj = event["data"]["object"]
    obj["metadata"] = {"avenqo_qa": "provider-only"}
    if event_type.startswith("invoice."):
        obj["parent"] = {"subscription_details": {"metadata": obj.pop("metadata")}}
    payload, header = _signed(event)
    assert service.process_webhook(payload, header) is True
    assert service.process_webhook(payload, header) is False
    assert db_session.scalars(select(BillingAccount)).all() == []
    assert len(db_session.scalars(select(StripeWebhookEvent)).all()) == 1


def test_provider_only_marker_cannot_bypass_existing_tenant_or_live_mode(
    db_session, settings, monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "environment", "sandbox")
    service = BillingService(db_session, _OfflineGateway("sk_test_local"), settings, None, None)
    event = _subscription_event(str(uuid4()))
    obj = event["data"]["object"]
    obj["metadata"] = {"avenqo_qa": "provider-only"}
    assert service._is_provider_only_qa_event(event["type"], event, obj) is True
    monkeypatch.setattr(settings, "environment", "production")
    assert service._is_provider_only_qa_event(event["type"], event, obj) is False
    monkeypatch.setattr(settings, "environment", "sandbox")
    event["livemode"] = True
    assert service._is_provider_only_qa_event(event["type"], event, obj) is False
    event["livemode"] = False
    obj["metadata"]["avenqo_company_id"] = str(uuid4())
    assert service._is_provider_only_qa_event(event["type"], event, obj) is False
    obj["metadata"] = {"avenqo_qa": "provider-only"}
    _company_with_account(db_session)
    assert service._is_provider_only_qa_event(event["type"], event, obj) is False


def test_unmarked_or_invalid_signature_still_rejected(db_session, settings, monkeypatch) -> None:
    from backend.app.services.billing_service import BillingOperationError

    monkeypatch.setattr(settings, "environment", "sandbox")
    service = BillingService(db_session, _OfflineGateway("sk_test_local"), settings, None, None)
    event = _subscription_event(str(uuid4()))
    event["data"]["object"]["metadata"] = {}
    payload, header = _signed(event)
    with pytest.raises(BillingOperationError):
        service.process_webhook(payload, header)
    db_session.rollback()
    event["data"]["object"]["metadata"] = {"avenqo_qa": "provider-only"}
    payload, header = _signed(event, secret="whsec_wrong_unit_test")
    with pytest.raises(StripeWebhookSignatureError):
        service.process_webhook(payload, header)
