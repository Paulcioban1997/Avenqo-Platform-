"""Guard checkout validation against the real SDK Price resource shape."""
from types import SimpleNamespace

import pytest
import stripe
from pydantic import ValidationError

from backend.app.config.settings import Settings

from backend.app.services.stripe_gateway import StripeGateway

# Approved catalog, CAD cents before tax. Legacy 2999 / 4999 stay on existing
# Stripe subscriptions and are not the displayed checkout amounts.
_MONTHLY_CENTS = {"base": 3999, "professional": 8999}
_ANNUAL_CENTS = {"base": 39999, "professional": 89999}


def _gateway(monkeypatch, *, interval: str, amount: int) -> tuple[StripeGateway, list]:
    resource = stripe.Price.construct_from(
        {"recurring": {"interval": interval}, "currency": "cad", "unit_amount": amount},
        None,
    )
    monkeypatch.setattr(stripe.Price, "retrieve", lambda *args, **kwargs: resource)
    created = []

    def create(**params):
        created.append(params)
        return SimpleNamespace(url="https://checkout.stripe.com/test-fixture")

    monkeypatch.setattr(stripe.checkout.Session, "create", create)
    return StripeGateway("fixture-not-a-credential"), created


@pytest.mark.parametrize("plan", ["base", "professional"])
def test_monthly_checkout_accepts_matching_stripe_price_resource(monkeypatch, plan):
    gateway, created = _gateway(monkeypatch, interval="month", amount=_MONTHLY_CENTS[plan])
    url = gateway.create_checkout(
        "fixture-customer",
        f"fixture-price-{plan}",
        "fixture-tenant",
        "http://localhost:3000/billing",
        "http://localhost:3000/pricing",
        interval="month",
    )
    assert url == "https://checkout.stripe.com/test-fixture"
    assert len(created) == 1
    assert created[0]["mode"] == "subscription"


@pytest.mark.parametrize("plan", ["base", "professional"])
def test_annual_checkout_accepts_matching_stripe_price_resource(monkeypatch, plan):
    gateway, created = _gateway(monkeypatch, interval="year", amount=_ANNUAL_CENTS[plan])
    url = gateway.create_checkout(
        "fixture-customer",
        f"fixture-price-{plan}-annual",
        "fixture-tenant",
        "http://localhost:3000/billing",
        "http://localhost:3000/pricing",
        interval="year",
    )
    assert url == "https://checkout.stripe.com/test-fixture"
    assert len(created) == 1
    assert created[0]["mode"] == "subscription"


@pytest.mark.parametrize("plan", ["base", "professional"])
def test_monthly_checkout_refuses_annual_stripe_price_resource(monkeypatch, plan):
    gateway, created = _gateway(monkeypatch, interval="year", amount=_ANNUAL_CENTS[plan])
    with pytest.raises(ValueError, match="does not match the displayed billing period"):
        gateway.create_checkout(
            "fixture-customer",
            f"fixture-price-{plan}-annual",
            "fixture-tenant",
            "http://localhost:3000/billing",
            "http://localhost:3000/pricing",
            interval="month",
        )
    assert created == []


@pytest.mark.parametrize("plan", ["base", "professional"])
def test_annual_checkout_refuses_monthly_stripe_price_resource(monkeypatch, plan):
    gateway, created = _gateway(monkeypatch, interval="month", amount=_MONTHLY_CENTS[plan])
    with pytest.raises(ValueError, match="does not match the displayed billing period"):
        gateway.create_checkout(
            "fixture-customer",
            f"fixture-price-{plan}",
            "fixture-tenant",
            "http://localhost:3000/billing",
            "http://localhost:3000/pricing",
            interval="year",
        )
    assert created == []


def test_legacy_prices_resolve_incoming_webhooks_but_not_new_checkout():
    settings = Settings(
        _env_file=None,
        environment="development",
        stripe_prices_by_currency={},
        stripe_price_base="price_new_base",
        stripe_price_professional="price_new_professional",
        stripe_price_base_annual="price_new_base_year",
        stripe_price_professional_annual="price_new_pro_year",
        stripe_legacy_plan_prices={
            "price_legacy_base": "demo",
            "price_legacy_professional": "professional",
        },
    )
    assert settings.stripe_plan_code("price_legacy_base") == "base"
    assert settings.stripe_plan_code("price_legacy_professional") == "professional"
    assert settings.stripe_plan_code("price_unrecognized") is None
    assert settings.stripe_price_id("base", "CAD") == "price_new_base"
    assert settings.stripe_price_id("professional", "CAD") == "price_new_professional"
    assert settings.stripe_price_id("professional", "CAD", interval="year") == "price_new_pro_year"


def test_enterprise_fixed_cad_prices_resolve_both_intervals_and_webhooks():
    settings = Settings(
        _env_file=None,
        environment="development",
        stripe_prices_by_currency={},
        stripe_price_enterprise="price_enterprise_month",
        stripe_price_enterprise_annual="price_enterprise_year",
    )
    assert settings.stripe_price_id("enterprise", "CAD", interval="month") == "price_enterprise_month"
    assert settings.stripe_price_id("enterprise", "CAD", interval="year") == "price_enterprise_year"
    assert settings.stripe_price_id("enterprise", "USD", interval="month") is None
    assert settings.stripe_price_id("enterprise", "USD", interval="year") is None
    assert settings.stripe_price_id("enterprise", "CAD", interval="week") is None
    assert settings.stripe_plan_code("price_enterprise_month") == "enterprise"
    assert settings.stripe_plan_code("price_enterprise_year") == "enterprise"
    assert settings.stripe_plan_code("price_unknown") is None


def test_legacy_price_ids_can_be_loaded_from_environment(monkeypatch):
    monkeypatch.setenv("STRIPE_LEGACY_PLAN_PRICES", '{"price_old":"professional"}')
    settings = Settings(_env_file=None, environment="development")
    assert settings.stripe_plan_code("price_old") == "professional"


def test_invalid_legacy_mapping_is_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="development", stripe_legacy_plan_prices={"price_unknown": "enterprise"})


def test_card_first_setup_has_no_subscription_or_payment_intent(monkeypatch):
    from types import SimpleNamespace
    from backend.app.services.stripe_gateway import StripeGateway
    import stripe

    gateway = StripeGateway("sk_test_fixture")
    monkeypatch.setattr(gateway, "_require_monthly_price", lambda _: {
        "livemode": False, "recurring": {"interval": "month"}, "currency": "cad",
    })
    requests = []
    def create(*, params, options):
        requests.append((params, options))
        return SimpleNamespace(livemode=False, url="https://checkout.stripe.test/setup")
    client = SimpleNamespace(v1=SimpleNamespace(
        checkout=SimpleNamespace(sessions=SimpleNamespace(create=create)),
    ))
    monkeypatch.setattr(stripe, "StripeClient", lambda key: client)
    assert gateway.create_card_first_setup(
        "cus_fixture", "price_fixture", "company-fixture", "https://example.com/success",
        "https://example.com/cancel", idempotency_key="setup-fixture", interval="month",
    ) == "https://checkout.stripe.test/setup"
    request, options = requests[0]
    assert options == {"idempotency_key": "setup-fixture"}
    assert request["mode"] == "setup"
    assert request["currency"] == "cad"
    assert "payment_method_types" not in request
    assert request["setup_intent_data"]["metadata"]["avenqo_company_id"] == "company-fixture"
    assert "subscription_data" not in request
    assert "payment_intent_data" not in request
    assert "line_items" not in request


def test_card_first_subscription_is_nonrenewing_in_initial_request(monkeypatch):
    from backend.app.services.stripe_gateway import StripeGateway
    import stripe

    gateway = StripeGateway("sk_test_fixture")
    monkeypatch.setattr(gateway, "_require_monthly_price", lambda _: {
        "livemode": False, "recurring": {"interval": "month"}, "currency": "cad",
    })
    from types import SimpleNamespace
    def retrieve(setup_intent_id):
        assert setup_intent_id == "seti_fixture"
        return {
            "livemode": False, "status": "succeeded", "customer": "cus_fixture",
            "payment_method": "pm_fixture", "metadata": {
                "avenqo_company_id": "company-fixture", "avenqo_card_first": "1",
                "avenqo_price_id": "price_fixture",
            },
        }
    requests = []
    def create(*, params, options):
        requests.append((params, options))
        return {"livemode": False, "cancel_at_period_end": True}
    client = SimpleNamespace(v1=SimpleNamespace(
        setup_intents=SimpleNamespace(retrieve=retrieve),
        subscriptions=SimpleNamespace(create=create),
    ))
    monkeypatch.setattr(stripe, "StripeClient", lambda key: client)
    gateway.create_cancelled_by_default_trial(
        "cus_fixture", "price_fixture", "company-fixture", "seti_fixture",
        idempotency_key="trial-fixture", interval="month",
    )
    params, options = requests[0]
    assert params["trial_period_days"] == 7
    assert params["cancel_at_period_end"] is True
    assert params["default_payment_method"] == "pm_fixture"
    assert options == {"idempotency_key": "trial-fixture"}


@pytest.mark.parametrize("operation", ["setup", "trial"])
def test_card_first_live_rejected_before_stripe_call(monkeypatch, operation):
    from backend.app.services.stripe_gateway import StripeGateway, StripeGatewayError
    import stripe

    def unexpected(*args, **kwargs):
        pytest.fail("Stripe must not be called in LIVE mode")
    monkeypatch.setattr(stripe, "StripeClient", unexpected)
    gateway = StripeGateway("_".join(("sk", "live", "fixture")))
    monkeypatch.setattr(gateway, "_require_monthly_price", unexpected)
    with pytest.raises(StripeGatewayError, match="requires Stripe Test"):
        if operation == "setup":
            gateway.create_card_first_setup(
                "cus_fixture", "price_fixture", "company-fixture",
                "https://example.com/success", "https://example.com/cancel",
                idempotency_key="setup-fixture", interval="month",
            )
        else:
            gateway.create_cancelled_by_default_trial(
                "cus_fixture", "price_fixture", "company-fixture", "seti_fixture",
                idempotency_key="trial-fixture", interval="month",
            )
