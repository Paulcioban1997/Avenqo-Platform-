"""Sandbox Stripe recovery and pilot contract acceptance. Production gates stay closed."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.config.settings import Settings, get_settings
from backend.app.models.base import Base, CompanyStatus, UserRole
from backend.app.models.billing import BillingAccount, BillingInvoice
from backend.app.models.billing_addon import BillingAddon
from backend.app.models.company import Company
from backend.app.models.company_contract import CompanyContract
from backend.app.models.platform_notification import PlatformNotification
from backend.app.models.user import User
from backend.app.routers.billing import _stripe_paid_invoice_ids
from backend.app.services.billing_service import BillingOperationError, BillingService
from backend.app.services.commercial_reconciler import CommercialReconciler
from backend.app.services.contract_signature_service import (
    ContractAuthorityError,
    ContractSignatureService,
)
from backend.app.services.signing_challenge_service import SigningChallengeService
from backend.app.services.stripe_gateway import StripeCustomerNotFoundError
from backend.app.routers.billing import subscription_response


class _Settings:
    def __init__(self, **values):
        self.environment = values.get("environment", "sandbox")
        self.stripe_secret_key = values.get("stripe_secret_key", "sk_test_sandbox")
        self.frontend_url = "https://avenqo-sandbox-web.onrender.com"
        self.provider_incorporation_verified = False
        self.provider_incorporation_status = "UNVERIFIED_PENDING_INCORPORATION"
        self.legal_signing_enabled = False
        self.provider_contracts_published = False
        self.artifact_root = values.get("artifact_root", ".")
        self.stripe_addon_prices = values.get("stripe_addon_prices", {})
        self.stripe_master_plan_prices = values.get("stripe_master_plan_prices", {})
        self.stripe_master_local_plan_prices = values.get("stripe_master_local_plan_prices", {})
        self.stripe_price_base = "price_base_existing"
        self.stripe_price_demo = "price_base_existing"
        self.stripe_price_professional = "price_professional_existing"
        self.stripe_price_base_annual = None
        self.stripe_price_professional_annual = None
        self.stripe_price_enterprise = None
        self.stripe_price_enterprise_annual = None
        self.stripe_prices_by_currency = {}
        self.stripe_legacy_plan_prices = {}

    stripe_addon_code = Settings.stripe_addon_code
    stripe_master_price_id = Settings.stripe_master_price_id
    stripe_master_plan_code = Settings.stripe_master_plan_code
    stripe_plan_code = Settings.stripe_plan_code

    def stripe_price_id(self, plan_code: str, currency: str, interval: str = "month") -> str:
        return "price_professional_existing"


def test_repair_settings_resolves_legacy_cad_and_configured_local_prices():
    settings = _Settings(stripe_master_local_plan_prices={
        "RON": {"professional:month": {"price_id": "price_test_ron_professional", "amount_minor": 69635}},
    })
    assert settings.stripe_plan_code("price_professional_existing") == "professional"
    assert settings.stripe_plan_code("price_test_ron_professional") == "professional"
    assert settings.stripe_plan_code("price_unknown") is None
    assert _Settings().stripe_plan_code("price_professional_existing") == "professional"


@pytest.fixture
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'repair.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        yield session


def _company(session) -> Company:
    company = Company(
        name="Produits Ero",
        slug=f"ero-{uuid4().hex[:8]}",
        email=f"ero-{uuid4().hex[:6]}@example.com",
        country="CA",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
        status=CompanyStatus.ACTIVE,
        currency_code="CAD",
    )
    session.add(company)
    session.flush()
    return company


def _owner(session, company: Company) -> User:
    user = User(
        company_id=company.id,
        first_name="Francis",
        last_name="Queval",
        email=f"owner-{uuid4().hex[:6]}@example.com",
        password_hash="hashed",
        role=UserRole.OWNER,
        is_active=True,
        email_verified_at=datetime.now(timezone.utc),
    )
    session.add(user)
    session.commit()
    return user


def test_sandbox_replaces_a_missing_test_customer_and_leaves_old_invoices(db_session):
    company = _company(db_session)
    old_customer = "cus_old_missing"
    account = BillingAccount(
        company_id=company.id,
        plan_code="professional",
        status="active",
        stripe_customer_id=old_customer,
        stripe_subscription_id="sub_old_missing",
    )
    invoice = BillingInvoice(
        company_id=company.id,
        stripe_invoice_id="in_historical_0001",
        stripe_customer_id=old_customer,
        number="XVMNAYLP-0001",
        status="paid",
        currency="usd",
        subtotal=2800,
        total=2800,
        amount_due=0,
        amount_paid=2800,
        line_items=[],
        billing_details={},
        tax_identifiers=[],
        issued_at=datetime.now(timezone.utc),
    )
    db_session.add_all([account, invoice])
    db_session.commit()

    class Provider:
        def get_active_subscription(self, customer_id: str):
            if customer_id == old_customer:
                raise StripeCustomerNotFoundError("missing")
            return None

        def find_customer_by_company(self, company_id: str):
            return None

        def create_customer(self, email: str, name: str, company_id: str) -> str:
            assert company_id == str(company.id)
            return "cus_new_test"

        def create_portal(self, customer_id: str, return_url: str) -> str:
            raise AssertionError("portal requires a real Stripe subscription")

        def create_checkout(self, *args, **kwargs):
            raise AssertionError("checkout must wait for the SaaS agreement")

    service = BillingService(db_session, Provider(), _Settings(), None, None)
    with pytest.raises(BillingOperationError) as refused:
        service.create_portal(company)
    assert "accords SaaS" in str(refused.value)
    reloaded = db_session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    assert reloaded.stripe_customer_id == "cus_new_test"
    assert reloaded.stripe_subscription_id is None
    assert reloaded.plan_code == "professional"
    assert reloaded.status == "active"
    kept = db_session.scalar(select(BillingInvoice).where(BillingInvoice.number == "XVMNAYLP-0001"))
    assert kept.status == "paid"
    assert kept.amount_paid == 2800
    assert kept.total == 2800

    class Missing:
        def list_customer_invoices(self, customer_id: str, *, limit: int = 100):
            raise StripeCustomerNotFoundError("no such customer")

    confirmed = _stripe_paid_invoice_ids(Missing(), "cus_new_test")
    assert confirmed == set()
    assert "in_historical_0001" not in confirmed


def test_sandbox_reuses_the_tagged_test_customer(db_session):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id,
        plan_code="professional",
        status="active",
        stripe_customer_id="cus_old_missing",
        stripe_subscription_id="sub_old_missing",
    )
    db_session.add(account)
    db_session.commit()
    created = {"count": 0}

    class Provider:
        def get_active_subscription(self, customer_id: str):
            if customer_id == "cus_old_missing":
                raise StripeCustomerNotFoundError("missing")
            return None

        def find_customer_by_company(self, company_id: str):
            assert company_id == str(company.id)
            return "cus_existing_test"

        def create_customer(self, *args, **kwargs):
            created["count"] += 1
            raise AssertionError("an existing tagged customer must be reused")

        def create_portal(self, customer_id: str, return_url: str) -> str:
            raise AssertionError("portal requires a real Stripe subscription")

        def create_checkout(self, *args, **kwargs):
            raise AssertionError("checkout must wait for the SaaS agreement")

    service = BillingService(db_session, Provider(), _Settings(), None, None)
    with pytest.raises(BillingOperationError) as refused:
        service.create_portal(company)
    assert "accords SaaS" in str(refused.value)
    reloaded = db_session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    assert reloaded.stripe_customer_id == "cus_existing_test"
    assert reloaded.stripe_subscription_id is None
    assert created["count"] == 0


def test_production_does_not_replace_a_missing_customer(db_session):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id,
        plan_code="professional",
        status="active",
        stripe_customer_id="cus_keep",
        stripe_subscription_id="sub_keep",
    )
    db_session.add(account)
    db_session.commit()

    class Provider:
        def create_portal(self, customer_id: str, return_url: str) -> str:
            raise StripeCustomerNotFoundError("missing")

        def get_active_subscription(self, customer_id: str):
            return None

        def create_customer(self, *args, **kwargs):
            raise AssertionError("production must not create a replacement customer")

    settings = _Settings(environment="production", stripe_secret_key="sk_live_secret")
    service = BillingService(db_session, Provider(), settings, None, None)
    with pytest.raises(StripeCustomerNotFoundError):
        service.create_portal(company)
    reloaded = db_session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    assert reloaded.stripe_customer_id == "cus_keep"
    assert reloaded.stripe_subscription_id == "sub_keep"


@pytest.mark.parametrize(
    "plan,monthly,modules,credits",
    [("base", 69.99, 2, 15000), ("professional", 199.99, 5, 45000), ("enterprise", 449.99, 11, 100000)],
)
def test_master_contract_reconciles_account_catalog_and_stripe_prices(db_session, plan, monthly, modules, credits):
    from payments.master_catalog import CATALOG_VERSION

    company = _company(db_session)
    company.subscription_plan = plan
    company.currency_code = "USD"
    account = BillingAccount(company_id=company.id, plan_code=plan, status="trialing", price_schedule=CATALOG_VERSION)
    db_session.add(account)
    db_session.commit()
    settings = Settings(
        _env_file=None, environment="sandbox", stripe_secret_key="sk_test_fixture",
        auth_jwt_secret="fixture-only-auth-secret-at-least-32-chars",
        stripe_master_plan_prices={
            f"{code}:{interval}": f"price_test_{code}_{interval}"
            for code in ("base", "professional", "enterprise")
            for interval in ("month", "year")
        },
    )
    schedule = CommercialReconciler.reconcile(company, settings)
    assert not schedule.is_blocked
    assert (schedule.monthly_price, schedule.currency, schedule.max_selectable_modules, schedule.included_ai_credits) == (
        monthly, "CAD", modules, credits,
    )
    assert settings.stripe_plan_code(f"price_test_{plan}_year") == plan
    missing = settings.model_copy(update={"stripe_master_plan_prices": {}})
    assert CommercialReconciler.reconcile(company, missing).is_blocked


@pytest.mark.parametrize("price_schedule,monthly", [("current", 89.99), ("legacy_2026", 49.99)])
def test_existing_contract_retains_acquired_price_and_credits(db_session, price_schedule, monthly):
    company = _company(db_session)
    db_session.add(BillingAccount(
        company_id=company.id, plan_code="professional", status="active",
        price_schedule=price_schedule, acquired_monthly_ai_credits=20000,
    ))
    db_session.commit()
    schedule = CommercialReconciler.reconcile(company, Settings(_env_file=None, environment="test", stripe_secret_key=None))
    assert not schedule.is_blocked
    assert schedule.monthly_price == monthly
    assert schedule.included_ai_credits == 20000


def test_sandbox_checkout_uses_the_existing_price_after_pilot_saas_acceptance(db_session, tmp_path):
    company = _company(db_session)
    owner = _owner(db_session, company)
    account = BillingAccount(
        company_id=company.id,
        plan_code="professional",
        status="active",
        stripe_customer_id="cus_old_missing",
        stripe_subscription_id="sub_old_missing",
    )
    db_session.add(account)
    db_session.commit()
    settings = get_settings().model_copy(update={
        "environment": "sandbox",
        "stripe_secret_key": None,
        "legal_signing_enabled": False,
        "provider_incorporation_verified": False,
        "provider_contracts_published": False,
        "provider_incorporation_status": "UNVERIFIED_PENDING_INCORPORATION",
        "artifact_root": str(tmp_path),
    })
    contracts = ContractSignatureService(db_session, settings=settings)
    contracts.ensure_contracts_for_company(company)
    saas = contracts.get_contract(company.id, "SAAS_SUBSCRIPTION")
    schedule = CommercialReconciler.reconcile(company, settings)
    challenge, code = SigningChallengeService(db_session).create_challenge(
        company_id=company.id,
        user_id=owner.id,
        contract_id=saas.id,
        contract_version=saas.version,
        content_hash=contracts.compute_sha256(saas.content_text),
        commercial_hash=SigningChallengeService.snapshot_hash(schedule.to_dict()),
    )
    receipt = contracts.sign_contract_electronic(
        company=company,
        user=owner,
        contract_type="SAAS_SUBSCRIPTION",
        signatory_title="Propriétaire",
        declared_authority=True,
        consent_checkbox=True,
        challenge_id=str(challenge.id),
        challenge_code=code,
    )
    assert receipt["signature_mode"] == "SANDBOX_PILOT"
    assert receipt["signature_label"] == "pilot/test"
    signed = contracts.get_contract(company.id, "SAAS_SUBSCRIPTION")
    assert signed.status == "CUSTOMER_SIGNED"
    assert signed.version == "2026-V1"
    assert signed.signatory_email == owner.email
    assert signed.signed_at is not None
    assert signed.provider_signed_at is None
    assert signed.completion_record_json["provider_incorporated"] is False
    assert signed.completion_record_json["provider_countersigned"] is False
    assert signed.completion_record_json["consent_recorded"] is True
    assert contracts.get_contract(company.id, "PRIVATE_LICENSE").status == "PENDING_SIGNATURE"
    assert contracts.sandbox_saas_accepted(company.id) is True
    assert settings.provider_incorporation_verified is False

    production = get_settings().model_copy(update={
        "environment": "production",
        "legal_signing_enabled": False,
        "provider_incorporation_verified": False,
        "provider_contracts_published": False,
        "provider_incorporation_status": "UNVERIFIED_PENDING_INCORPORATION",
    })
    with pytest.raises(ContractAuthorityError):
        ContractSignatureService(db_session, settings=production).sign_contract_electronic(
            company=company, user=owner, contract_type="MUTUAL_NDA",
            signatory_title="Propriétaire", declared_authority=True, consent_checkbox=True,
        )

    class Provider:
        def get_active_subscription(self, customer_id: str):
            if customer_id == "cus_old_missing":
                raise StripeCustomerNotFoundError("missing")
            return None

        def find_customer_by_company(self, company_id: str):
            return None

        def create_customer(self, email: str, name: str, company_id: str) -> str:
            return "cus_checkout_test"

        def create_checkout(self, customer_id, price_id, company_id, success_url, cancel_url, *, idempotency_key=None, trial_days=7, interval="month"):
            assert customer_id == "cus_checkout_test"
            assert price_id == "price_professional_existing"
            assert "checkout=success" in success_url
            assert "checkout=cancelled" in cancel_url
            assert idempotency_key
            assert trial_days == 7
            return "https://checkout.stripe.com/c/pay/cs_test_session"

        def create_portal(self, customer_id: str, return_url: str) -> str:
            raise AssertionError("an accepted SaaS agreement should open Checkout")

    billing = BillingService(db_session, Provider(), _Settings(), None, None)
    assert billing.create_portal(company) == "https://checkout.stripe.com/c/pay/cs_test_session"


def test_sandbox_portal_opens_when_real_test_subscription_exists(db_session):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id,
        plan_code="professional",
        status="active",
        stripe_customer_id="cus_test_live",
        stripe_subscription_id=None,
    )
    db_session.add(account)
    db_session.commit()

    class Provider:
        def get_active_subscription(self, customer_id: str):
            assert customer_id == "cus_test_live"
            return {"id": "sub_test_active", "status": "active", "current_period_end": 1_900_000_000}

        def create_portal(self, customer_id: str, return_url: str) -> str:
            assert customer_id == "cus_test_live"
            return "https://billing.stripe.com/p/session/active_sub"

        def create_checkout(self, *args, **kwargs):
            raise AssertionError("real subscription must open the portal")

    service = BillingService(db_session, Provider(), _Settings(), None, None)
    assert service.create_portal(company).endswith("/active_sub")
    reloaded = db_session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    assert reloaded.stripe_subscription_id == "sub_test_active"
    payload = subscription_response(reloaded, company=company)
    assert payload.stripe_subscription_linked is True
    assert payload.status == "active"
    assert payload.stripe_payment_status == "active"


def test_sandbox_trial_is_offered_only_once_per_company(db_session):
    eligible_company = _company(db_session)
    used_company = _company(db_session)
    db_session.add(BillingAccount(
        company_id=used_company.id,
        plan_code="professional",
        status="canceled",
        trial_started_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
    ))
    db_session.commit()

    class Provider:
        trial_days: list[int | None] = []

        def find_customer_by_company(self, company_id: str):
            return None

        def get_active_subscription(self, customer_id: str):
            return None

        def create_customer(self, email: str, name: str, company_id: str) -> str:
            return f"cus_{company_id}"

        def create_checkout(
            self, customer_id, price_id, company_id, success_url, cancel_url,
            *, idempotency_key=None, trial_days=7, interval="month",
        ):
            self.trial_days.append(trial_days)
            return "https://checkout.stripe.test/session"

    provider = Provider()
    service = BillingService(db_session, provider, _Settings(), None, None)

    service.create_checkout(eligible_company, "professional")
    service.create_checkout(used_company, "professional")

    assert provider.trial_days == [7, None]


def test_refresh_overwrites_stale_period_end_from_subscription_items(db_session):
    company = _company(db_session)
    stale = datetime(2026, 12, 10, 16, 45, 8, tzinfo=timezone.utc)
    stripe_period_end = int(datetime(2026, 12, 16, 1, 14, 42, tzinfo=timezone.utc).timestamp())
    account = BillingAccount(
        company_id=company.id,
        plan_code="professional",
        status="active",
        stripe_customer_id="cus_paid",
        stripe_subscription_id="sub_stale_period",
        current_period_end=stale,
    )
    db_session.add(account)
    db_session.commit()

    class Provider:
        def get_active_subscription(self, customer_id: str):
            return {
                "id": "sub_paid_now",
                "status": "active",
                "cancel_at_period_end": False,
                "current_period_end": None,
                "items": {"data": [{"current_period_end": stripe_period_end, "price": {"id": "price_professional_existing"}}]},
            }

        def list_customer_invoices(self, customer_id: str, *, limit: int = 100):
            return []

    class Usage:
        def reset_credits_for_renewal(self, *args, **kwargs):
            raise AssertionError("no paid invoice in this fixture")

    service = BillingService(db_session, Provider(), _Settings(), Usage(), None)
    refreshed = service.refresh_stripe_payment_evidence(company)
    assert refreshed.stripe_subscription_id == "sub_paid_now"
    assert refreshed.current_period_end == datetime(2026, 12, 16, 1, 14, 42, tzinfo=timezone.utc)
    payload = subscription_response(refreshed, company=company)
    assert payload.stripe_subscription_linked is True
    assert payload.current_period_end == refreshed.current_period_end


def test_refresh_heals_missed_subscription_create_credit_renewal_once(db_session):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id,
        plan_code="professional",
        status="active",
        stripe_customer_id="cus_paid",
        stripe_subscription_id=None,
    )
    db_session.add(account)
    db_session.commit()
    period_start = int(datetime(2026, 11, 16, 1, 14, 42, tzinfo=timezone.utc).timestamp())
    period_end = int(datetime(2026, 12, 16, 1, 14, 42, tzinfo=timezone.utc).timestamp())
    renewals: list[str] = []

    class Provider:
        def get_active_subscription(self, customer_id: str):
            return {
                "id": "sub_paid_now",
                "status": "active",
                "current_period_end": None,
                "items": {"data": [{"current_period_end": period_end}]},
            }

        def list_customer_invoices(self, customer_id: str, *, limit: int = 100):
            return [{
                "id": "in_paid_create",
                "status": "paid",
                "billing_reason": "subscription_create",
                "created": period_start,
                "parent": {"subscription_details": {"subscription": "sub_paid_now"}},
                "lines": {"data": [{"period": {"start": period_start, "end": period_end}}]},
            }]

    class Usage:
        def reset_credits_for_renewal(self, company_id, billing_period):
            renewals.append(f"{company_id}:{billing_period}")

    service = BillingService(db_session, Provider(), _Settings(), Usage(), None)
    service.refresh_stripe_payment_evidence(company)
    assert renewals == [f"{company.id}:2026-11"]
    reloaded = db_session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    assert reloaded.stripe_subscription_id == "sub_paid_now"
    assert reloaded.current_period_end == datetime(2026, 12, 16, 1, 14, 42, tzinfo=timezone.utc)


def test_local_entitlement_stays_active_without_claiming_stripe_paid(db_session):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id,
        plan_code="professional",
        status="active",
        stripe_customer_id="cus_visible",
        stripe_subscription_id="sub_stale",
        current_period_end=datetime.now(timezone.utc),
    )
    db_session.add(account)
    db_session.commit()

    class Provider:
        def get_active_subscription(self, customer_id: str):
            return None

    service = BillingService(db_session, Provider(), _Settings(), None, None)
    refreshed = service.refresh_stripe_payment_evidence(company)
    assert refreshed.plan_code == "professional"
    assert refreshed.status == "active"
    assert refreshed.stripe_subscription_id is None
    assert refreshed.current_period_end is None
    payload = subscription_response(refreshed, company=company)
    assert payload.stripe_subscription_linked is False
    assert payload.status == "inactive"
    assert payload.entitlement_status == "active"
    assert payload.stripe_payment_status == "unlinked"
    assert payload.current_period_end is None


def test_cancel_requires_linked_stripe_subscription(db_session):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id,
        plan_code="professional",
        status="active",
        stripe_customer_id="cus_visible",
        stripe_subscription_id=None,
    )
    db_session.add(account)
    db_session.commit()
    service = BillingService(db_session, object(), _Settings(), None, None)
    with pytest.raises(BillingOperationError):
        service.cancel(company.id)
    assert account.cancel_at_period_end is False
    account.cancel_at_period_end = True
    db_session.commit()
    with pytest.raises(BillingOperationError):
        service.reactivate(company.id)
    assert account.cancel_at_period_end is True


def test_genuine_local_trial_can_cancel_and_reactivate_without_stripe(db_session):
    company = _company(db_session)
    now = datetime.now(timezone.utc)
    account = BillingAccount(
        company_id=company.id, plan_code="base", status="trialing",
        trial_started_at=now, current_period_end=now + timedelta(days=7),
    )
    db_session.add(account)
    db_session.commit()
    service = BillingService(db_session, object(), _Settings(), None, None)
    assert service.cancel(company.id).cancel_at_period_end is True
    assert service.reactivate(company.id).cancel_at_period_end is False


def test_payment_success_webhook_links_subscription_and_replay_is_idempotent(db_session, monkeypatch):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id,
        plan_code="professional",
        status="inactive",
        stripe_customer_id="cus_pay",
    )
    db_session.add(account)
    db_session.commit()

    class Provider:
        def construct_event(self, payload, signature, secret):
            return {
                "id": "evt_sub_paid_once",
                "type": "customer.subscription.updated",
                "data": {
                    "object": {
                        "id": "sub_paid",
                        "status": "active",
                        "customer": "cus_pay",
                        "cancel_at_period_end": False,
                        "current_period_end": 1_900_000_000,
                        "metadata": {"avenqo_company_id": str(company.id)},
                        "items": {
                            "data": [
                                {
                                    "price": {"id": "price_professional_existing"},
                                    "current_period_end": 1_900_000_000,
                                },
                                {"price": {"id": "price_extra_site_test"}, "quantity": 2},
                                {"price": {"id": "price_unknown_test"}, "quantity": 10},
                            ]
                        },
                    }
                },
            }

    settings = _Settings()
    settings.stripe_webhook_secret = "whsec_test"
    settings.stripe_addon_prices = {"extra_site": {"month": "price_extra_site_test"}}
    settings.stripe_price_professional = "price_professional_existing"
    settings.stripe_price_demo = "price_base_existing"
    settings.stripe_price_base = "price_base_existing"
    settings.stripe_prices_by_currency = {}
    settings.stripe_plan_code = lambda price_id: {
        "price_professional_existing": "professional",
        "price_base_existing": "base",
    }.get(price_id)

    class Usage:
        def reset_credits_for_renewal(self, *args, **kwargs):
            return None

    class Notifier:
        email_delivery_configured = False

    service = BillingService(db_session, Provider(), settings, Usage(), Notifier())
    assert service.process_webhook(b"{}", "sig") is True
    assert service.process_webhook(b"{}", "sig") is False
    reloaded = db_session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    assert reloaded.stripe_subscription_id == "sub_paid"
    assert reloaded.status == "active"
    assert reloaded.plan_code == "professional"
    rows = list(db_session.scalars(select(BillingAddon).where(BillingAddon.company_id == company.id)))
    assert len(rows) == 1
    assert (rows[0].addon_code, rows[0].quantity, rows[0].status) == ("extra_site", 2, "active")



def test_webhook_invoice_cross_tenant_is_rejected(db_session):
    company_a = _company(db_session)
    company_b = _company(db_session)
    account_a = BillingAccount(
        company_id=company_a.id,
        plan_code="professional",
        status="active",
        stripe_customer_id="cus_a",
        stripe_subscription_id="sub_a",
    )
    account_b = BillingAccount(
        company_id=company_b.id,
        plan_code="base",
        status="active",
        stripe_customer_id="cus_b",
        stripe_subscription_id="sub_b",
    )
    db_session.add_all([account_a, account_b])
    db_session.commit()

    class Provider:
        def construct_event(self, payload, signature, secret):
            return {
                "id": "evt_cross_tenant_invoice",
                "type": "invoice.paid",
                "data": {
                    "object": {
                        "id": "in_cross",
                        "customer": "cus_a",
                        "status": "paid",
                        "currency": "cad",
                        "subtotal": 4999,
                        "total": 4999,
                        "amount_due": 0,
                        "amount_paid": 4999,
                        "created": int(datetime.now(timezone.utc).timestamp()),
                        "lines": {"data": []},
                        "metadata": {"avenqo_company_id": str(company_b.id)},
                        "status_transitions": {"paid_at": int(datetime.now(timezone.utc).timestamp())},
                    }
                },
            }

    settings = _Settings()
    settings.stripe_webhook_secret = "whsec_test"
    settings.stripe_plan_code = lambda price_id: None

    class Usage:
        def reset_credits_for_renewal(self, *args, **kwargs):
            raise AssertionError("cross-tenant invoice must not renew credits")

    class Notifier:
        email_delivery_configured = False

    service = BillingService(db_session, Provider(), settings, Usage(), Notifier())
    with pytest.raises(BillingOperationError):
        service.process_webhook(b"{}", "sig")
    assert db_session.scalar(select(BillingInvoice).where(BillingInvoice.stripe_invoice_id == "in_cross")) is None


def test_webhook_out_of_order_invoice_and_subscription_checkout_and_stale_delete(db_session):
    from backend.app.ai.usage.policy import AIQuotaPolicy
    from backend.app.ai.usage.service import AIUsageService

    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id,
        plan_code="base",
        status="inactive",
        stripe_customer_id="cus_order",
    )
    db_session.add(account)
    db_session.commit()

    usage = AIUsageService(db_session, AIQuotaPolicy(get_settings()))
    events = [
        # 1. invoice.paid arrives BEFORE customer.subscription.created
        {
            "id": "evt_inv_first",
            "type": "invoice.paid",
            "data": {
                "object": {
                    "id": "in_first",
                    "customer": "cus_order",
                    "subscription": "sub_new_pro",
                    "billing_reason": "subscription_create",
                    "status": "paid",
                    "currency": "cad",
                    "subtotal": 4999,
                    "total": 4999,
                    "amount_due": 0,
                    "amount_paid": 4999,
                    "created": 1_890_000_000,
                    "lines": {
                        "data": [
                            {
                                "price": {"id": "price_professional_existing"},
                                "period": {"start": 1_890_000_000, "end": 1_892_600_000},
                            }
                        ]
                    },
                    "metadata": {"avenqo_company_id": str(company.id)},
                    "status_transitions": {"paid_at": 1_890_000_000},
                }
            },
        },
        # 2. checkout.session.completed (mode=subscription) arrives idempotently
        {
            "id": "evt_chk_sub",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_sub_1",
                    "mode": "subscription",
                    "payment_status": "paid",
                    "customer": "cus_order",
                    "subscription": "sub_new_pro",
                    "metadata": {"avenqo_company_id": str(company.id)},
                }
            },
        },
        # 3. Stale deletion for an older replaced subscription must NOT deactivate sub_new_pro
        {
            "id": "evt_stale_del",
            "type": "customer.subscription.deleted",
            "data": {
                "object": {
                    "id": "sub_old_replaced",
                    "status": "canceled",
                    "customer": "cus_order",
                    "metadata": {"avenqo_company_id": str(company.id)},
                    "items": {"data": [{"price": {"id": "price_base_existing"}}]},
                }
            },
        },
    ]

    class Provider:
        def __init__(self):
            self.idx = 0

        def construct_event(self, payload, signature, secret):
            ev = events[self.idx]
            self.idx += 1
            return ev

        def get_active_subscription(self, customer_id):
            return {
                "id": "sub_new_pro",
                "status": "active",
                "customer": customer_id,
                "cancel_at_period_end": False,
                "items": {
                    "data": [
                        {
                            "price": {"id": "price_professional_existing"},
                            "current_period_end": 1_892_600_000,
                        }
                    ]
                },
            }

        def list_customer_invoices(self, customer_id, limit=20):
            return [events[0]["data"]["object"]]

    settings = _Settings()
    settings.stripe_webhook_secret = "whsec_test"
    settings.stripe_plan_code = lambda price_id: {
        "price_professional_existing": "professional",
        "price_base_existing": "base",
    }.get(price_id)

    class Notifier:
        email_delivery_configured = False

    service = BillingService(db_session, Provider(), settings, usage, Notifier())
    assert service.process_webhook(b"{}", "sig") is True
    assert service.process_webhook(b"{}", "sig") is True
    assert service.process_webhook(b"{}", "sig") is True

    # Replaying the signed invoice event must not create a second payment notification.
    events.append(events[0])
    assert service.process_webhook(b"{}", "sig") is False

    reloaded = db_session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    assert reloaded.stripe_subscription_id == "sub_new_pro"
    assert reloaded.status == "active"
    assert reloaded.plan_code == "professional"
    # The duplicate webhook rolls back the session and expires its identity map.
    # SQLite reloads DateTime(timezone=True) as naive UTC; compare the actual
    # instant without depending on whether the ORM has reloaded the account.
    period_end = reloaded.current_period_end
    assert period_end is not None
    if period_end.tzinfo is None:
        period_end = period_end.replace(tzinfo=timezone.utc)
    assert period_end == datetime.fromtimestamp(1_892_600_000, timezone.utc)
    notifications = db_session.scalars(select(PlatformNotification)).all()
    assert len(notifications) == 2
    by_type = {notification.event_type: notification for notification in notifications}
    assert set(by_type) == {"subscription_created", "payment_succeeded"}
    assert all(notification.company_id == company.id for notification in notifications)
    assert by_type["subscription_created"].event_key == "stripe_subscription:sub_new_pro"
    assert by_type["subscription_created"].safe_metadata == {"status": "active", "plan": "professional"}
    assert by_type["payment_succeeded"].safe_metadata == {
        "reference": "in_first",
        "plan": "professional",
        "status": "paid",
        "amount_cents": 4999,
        "currency": "CAD",
        "effective_at": datetime.fromtimestamp(1_890_000_000, timezone.utc).isoformat(),
    }


def test_webhook_router_distinguishes_signature_config_and_internal_errors():
    from fastapi import HTTPException
    from starlette.requests import Request
    from backend.app.routers.billing import webhook
    from backend.app.services.billing_service import BillingConfigurationError
    from backend.app.services.stripe_gateway import StripeWebhookSignatureError
    import asyncio

    async def _receive():
        return {"type": "http.request", "body": b"{}", "more_body": False}

    req = Request({"type": "http", "headers": []}, receive=_receive)

    class BadSigService:
        def process_webhook(self, payload, sig):
            raise StripeWebhookSignatureError("bad sig")

    with pytest.raises(HTTPException) as exc_sig:
        asyncio.run(webhook(req, "sig", BadSigService()))
    assert exc_sig.value.status_code == 400

    class ConfigErrService:
        def process_webhook(self, payload, sig):
            raise BillingConfigurationError("missing secret")

    with pytest.raises(HTTPException) as exc_cfg:
        asyncio.run(webhook(req, "sig", ConfigErrService()))
    assert exc_cfg.value.status_code == 503

    class InternalErrService:
        def process_webhook(self, payload, sig):
            raise RuntimeError("db connection lost")

    with pytest.raises(HTTPException) as exc_int:
        asyncio.run(webhook(req, "sig", InternalErrService()))
    assert exc_int.value.status_code == 500


def test_non_credit_charge_refund_modern_invoice_pricing_and_stale_canceled_update(db_session):
    from backend.app.ai.usage.policy import AIQuotaPolicy
    from backend.app.ai.usage.service import AIUsageService
    from backend.app.services.billing_service import BillingService

    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id,
        stripe_customer_id="cus_edge_123",
        stripe_subscription_id="sub_active_pro",
        plan_code="base",
        status="active",
        cancel_at_period_end=False,
    )
    db_session.add(account)
    db_session.commit()

    usage = AIUsageService(db_session, AIQuotaPolicy(get_settings()))
    events = [
        # 1. Non-credit-pack charge.refunded (e.g. subscription refund) should succeed without 400
        {
            "id": "evt_sub_refund_1",
            "type": "charge.refunded",
            "data": {
                "object": {
                    "id": "ch_sub_1",
                    "payment_intent": "pi_sub_unknown",
                    "customer": "cus_edge_123",
                    "amount": 4999,
                    "amount_refunded": 4999,
                    "currency": "cad",
                    "metadata": {},
                }
            },
        },
        # 2. Out-of-order customer.subscription.updated (status=canceled) for an old replaced subscription
        {
            "id": "evt_stale_sub_canceled_1",
            "type": "customer.subscription.updated",
            "data": {
                "object": {
                    "id": "sub_old_replaced",
                    "customer": "cus_edge_123",
                    "status": "canceled",
                    "metadata": {"avenqo_company_id": str(company.id)},
                    "items": {
                        "data": [{"price": {"id": "price_base_existing"}}]
                    },
                }
            },
        },
        # 3. Modern Stripe invoice.paid with pricing.price_details.price instead of line.price.id
        {
            "id": "evt_modern_invoice_1",
            "type": "invoice.paid",
            "data": {
                "object": {
                    "id": "in_modern_pro_1",
                    "customer": "cus_edge_123",
                    "subscription": "sub_active_pro",
                    "status": "paid",
                    "billing_reason": "subscription_cycle",
                    "currency": "cad",
                    "created": 1_890_000_100,
                    "subtotal": 4999,
                    "total": 4999,
                    "amount_due": 4999,
                    "amount_paid": 4999,
                    "metadata": {"avenqo_company_id": str(company.id)},
                    "lines": {
                        "data": [
                            {
                                "description": "Avenqo Professional",
                                "quantity": 1,
                                "amount": 4999,
                                "currency": "cad",
                                "period": {"start": 1_890_000_000, "end": 1_892_600_000},
                                "pricing": {
                                    "price_details": {
                                        "price": "price_professional_existing",
                                        "product": "prod_pro",
                                    }
                                },
                            }
                        ]
                    },
                }
            },
        },
    ]

    class Provider:
        def construct_event(self, payload: bytes, signature: str, secret: str):
            return events.pop(0)

    settings = _Settings()
    settings.stripe_webhook_secret = "whsec_test"
    settings.stripe_plan_code = lambda price_id: {
        "price_professional_existing": "professional",
        "price_base_existing": "base",
    }.get(price_id)

    class Notifier:
        email_delivery_configured = False

    service = BillingService(db_session, Provider(), settings, usage, Notifier())
    assert service.process_webhook(b"{}", "sig") is True
    assert service.process_webhook(b"{}", "sig") is True
    assert service.process_webhook(b"{}", "sig") is True

    reloaded = db_session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    assert reloaded.stripe_subscription_id == "sub_active_pro"
    assert reloaded.status == "active"
    assert reloaded.plan_code == "professional"
    assert reloaded.company.subscription_plan == "professional"


@pytest.mark.parametrize("remote_id", [None, "sub_other", "sub_card_trial"])
def test_zero_due_checkout_never_invents_paid_subscription(db_session, remote_id):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id, plan_code="professional", status="inactive",
        stripe_customer_id="cus_card_trial",
    )
    db_session.add(account)
    db_session.commit()

    class Provider:
        def get_active_subscription(self, customer_id):
            assert customer_id == "cus_card_trial"
            if remote_id is None:
                return None
            return {"id": remote_id, "status": "trialing", "trial_start": 1798400000,
                    "current_period_end": 1799004800, "items": {"data": []}}

    service = BillingService(db_session, Provider(), _Settings(), None, None)
    service._sync_subscription_checkout({
        "payment_status": "no_payment_required", "customer": "cus_card_trial",
        "subscription": "sub_card_trial", "metadata": {"avenqo_company_id": str(company.id)},
    })
    if remote_id == "sub_card_trial":
        assert account.stripe_subscription_id == remote_id
        assert account.status == "trialing"
        assert account.trial_started_at is not None
    else:
        assert account.stripe_subscription_id is None
        assert account.status == "inactive"
    assert account.first_payment_confirmed_at is None


def test_annual_checkout_forwards_interval_to_gateway(db_session):
    company = _company(db_session)

    class Provider:
        def find_customer_by_company(self, company_id):
            return None

        def get_active_subscription(self, customer_id):
            return None

        def create_customer(self, email, name, company_id):
            return "cus_annual_interval"

        def create_checkout(self, *args, **kwargs):
            assert kwargs["interval"] == "year"
            assert kwargs["trial_days"] == 7
            return "https://checkout.stripe.test/annual"

    assert BillingService(db_session, Provider(), _Settings(), None, None).create_checkout(
        company, "professional", interval="year",
    ) == "https://checkout.stripe.test/annual"


@pytest.mark.parametrize("with_card", [False, True])
def test_card_first_trial_requires_test_payment_method_and_never_resets(db_session, with_card):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id, plan_code="professional", status="pending_card",
        stripe_customer_id="cus_card_first", trial_notifications_json={"card_first_signup": True, "card_first_interval": "month"},
    )
    db_session.add(account)
    db_session.commit()
    service = BillingService(db_session, object(), _Settings(), None, None)
    trial = {
        "id": "sub_card_first", "customer": "cus_card_first", "livemode": False,
        "status": "trialing", "trial_start": 1798400000, "trial_end": 1799004800,
        "default_payment_method": "pm_example" if with_card else None,
        "cancel_at_period_end": True,
        "items": {"data": [{"price": {"id": "price_professional_existing"}}]},
    }
    assert service._apply_remote_subscription(account, trial) is with_card
    if not with_card:
        assert account.status == "pending_card" and account.trial_started_at is None
        return
    assert account.status == "trialing"
    assert account.trial_cutoff_exclusive_at == datetime.fromtimestamp(trial["trial_end"], timezone.utc)
    assert account.first_payment_confirmed_at is None
    start = account.trial_started_at
    assert service._apply_remote_subscription(account, trial)
    assert account.trial_started_at == start


def test_card_first_never_accepts_live_or_active_without_trial(db_session):
    company = _company(db_session)
    account = BillingAccount(company_id=company.id, plan_code="professional", status="pending_card",
        stripe_customer_id="cus_card_first", trial_notifications_json={"card_first_signup": True, "card_first_interval": "month"})
    db_session.add(account)
    db_session.commit()
    service = BillingService(db_session, object(), _Settings(), None, None)
    event = {"id": "sub_card_first", "customer": "cus_card_first", "livemode": True,
        "status": "trialing", "trial_start": 1798400000, "trial_end": 1799004800,
        "default_payment_method": "pm_example"}
    assert not service._apply_remote_subscription(account, event)
    assert not service._apply_remote_subscription(account, {**event, "livemode": False, "status": "active"})
    assert account.status == "pending_card" and account.trial_started_at is None


def test_card_first_setup_never_creates_subscription_checkout(db_session):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id, plan_code="professional", status="pending_card",
        stripe_customer_id="cus_card_first", trial_notifications_json={"card_first_signup": True, "card_first_interval": "month"},
    )
    db_session.add(account)
    db_session.commit()
    class Provider:
        def get_active_subscription(self, customer_id):
            return None
        def create_card_first_setup(self, *args, **kwargs):
            assert args[:3] == ("cus_card_first", "price_professional_existing", str(company.id))
            return "https://checkout.stripe.test/setup"
        def create_checkout(self, *args, **kwargs):
            pytest.fail("Card-first must use setup mode, not subscription Checkout")
    service = BillingService(db_session, Provider(), _Settings(), None, None)
    from backend.app.schemas.billing import CheckoutConsents, CHECKOUT_CONSENT_REVISION
    from backend.app.models.audit_log import AuditLogEntry
    owner = _owner(db_session, company)
    with pytest.raises(BillingOperationError, match="Explicit checkout consents"):
        service.create_checkout(company, "professional")
    accepted = CheckoutConsents(
        revision=CHECKOUT_CONSENT_REVISION, terms=True, privacy=True,
        trial=True, payment_authority=True,
    )
    assert service.create_checkout(company, "professional", consents=accepted, actor_user_id=owner.id) == "https://checkout.stripe.test/setup"
    evidence = db_session.scalar(select(AuditLogEntry).where(
        AuditLogEntry.company_id == company.id,
        AuditLogEntry.action == "billing.checkout_consents_recorded",
    ))
    assert evidence is not None and evidence.actor_user_id == owner.id
    assert evidence.safe_metadata["revision"] == CHECKOUT_CONSENT_REVISION
    assert evidence.safe_metadata["marketing_email"] is False
    assert evidence.safe_metadata["marketing_sms"] is False
    assert evidence.created_at is not None
    assert account.trial_started_at is None


def test_card_first_setup_webhook_starts_nonrenewing_trial_once(db_session, monkeypatch):
    import time
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id, plan_code="professional", status="pending_card",
        stripe_customer_id="cus_card_first", trial_notifications_json={"card_first_signup": True, "card_first_interval": "month"},
    )
    db_session.add(account)
    db_session.commit()
    created = []
    renewed = []
    class Provider:
        def get_active_subscription(self, customer_id):
            return None
        def reactivate_subscription(self, subscription_id):
            renewed.append(subscription_id)
        def create_cancelled_by_default_trial(self, *args, **kwargs):
            created.append(kwargs["idempotency_key"])
            start = int(time.time())
            return {"id": "sub_card_first", "customer": "cus_card_first", "livemode": False,
                    "status": "trialing", "trial_start": start, "trial_end": start + 7 * 86400,
                    "cancel_at_period_end": True, "default_payment_method": "pm_example",
                    "items": {"data": [{"price": {"id": "price_professional_existing"}}]}}
    service = BillingService(db_session, Provider(), _Settings(), None, None)
    monkeypatch.setattr(service, "_record_subscription_notification", lambda **kwargs: None)
    checkout = {"mode": "setup", "status": "complete", "payment_status": "no_payment_required",
                "livemode": False, "setup_intent": "seti_example", "customer": "cus_card_first",
                "_avenqo_event_created": int(time.time()),
                "metadata": {"avenqo_card_first": "1", "avenqo_company_id": str(company.id),
                             "avenqo_price_id": "price_professional_existing"}}
    service._sync_card_first_setup(checkout)
    assert account.status == "trialing"
    assert account.cancel_at_period_end is True
    assert account.first_payment_confirmed_at is None
    service._sync_card_first_setup(checkout)
    assert created == [f"card_first_trial_{company.id}"]
    assert renewed == []
    # Only the existing explicit, audited continuation action enables renewal.
    service.reactivate(company.id)
    assert renewed == ["sub_card_first"]
    assert account.cancel_at_period_end is False
    service.reactivate(company.id)
    assert renewed == ["sub_card_first"]


def test_card_first_rejects_automatic_renewal(db_session):
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id, plan_code="professional", status="pending_card",
        stripe_customer_id="cus_card_first", trial_notifications_json={"card_first_signup": True, "card_first_interval": "month"},
    )
    db_session.add(account)
    db_session.commit()
    service = BillingService(db_session, object(), _Settings(), None, None)
    trial = {"id": "sub_card_first", "customer": "cus_card_first", "livemode": False,
             "status": "trialing", "trial_start": 1798400000, "trial_end": 1799004800,
             "default_payment_method": "pm_example", "cancel_at_period_end": False,
             "items": {"data": [{"price": {"id": "price_professional_existing"}}]}}
    assert not service._apply_remote_subscription(account, trial)
    assert account.trial_started_at is None


@pytest.mark.parametrize("change", ["live", "wrong_customer", "wrong_price", "expired"])
def test_card_first_setup_rejects_untrusted_or_stale_events(db_session, change):
    import time
    company = _company(db_session)
    account = BillingAccount(
        company_id=company.id, plan_code="professional", status="pending_card",
        stripe_customer_id="cus_card_first", trial_notifications_json={"card_first_signup": True, "card_first_interval": "month"},
    )
    db_session.add(account)
    db_session.commit()
    class Provider:
        def get_active_subscription(self, customer_id):
            return None
        def create_cancelled_by_default_trial(self, *args, **kwargs):
            pytest.fail("Invalid event must not create a subscription")
    checkout = {"mode": "setup", "status": "complete", "payment_status": "no_payment_required",
                "livemode": False, "setup_intent": "seti_example", "customer": "cus_card_first",
                "_avenqo_event_created": int(time.time()),
                "metadata": {"avenqo_card_first": "1", "avenqo_company_id": str(company.id),
                             "avenqo_price_id": "price_professional_existing"}}
    if change == "live":
        checkout["livemode"] = True
    elif change == "wrong_customer":
        checkout["customer"] = "cus_other"
    elif change == "wrong_price":
        checkout["metadata"]["avenqo_price_id"] = "price_other"
    else:
        checkout["_avenqo_event_created"] -= 24 * 3600
    service = BillingService(db_session, Provider(), _Settings(), None, None)
    with pytest.raises(BillingOperationError):
        service._sync_card_first_setup(checkout)
    assert account.trial_started_at is None


@pytest.mark.parametrize("field", ["terms", "privacy", "trial", "payment_authority"])
def test_checkout_consent_requires_each_explicit_boolean(field):
    from pydantic import ValidationError
    from backend.app.schemas.billing import CheckoutConsents, CHECKOUT_CONSENT_REVISION
    values = dict(revision=CHECKOUT_CONSENT_REVISION, terms=True, privacy=True,
                  trial=True, payment_authority=True)
    for invalid in (False, "true", None):
        with pytest.raises(ValidationError):
            CheckoutConsents.model_validate({**values, field: invalid})
    with pytest.raises(ValidationError):
        CheckoutConsents.model_validate({key: value for key, value in values.items() if key != field})
    with pytest.raises(ValidationError):
        CheckoutConsents.model_validate({**values, "revision": "old"})
