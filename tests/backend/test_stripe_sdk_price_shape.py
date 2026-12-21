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


def test_legacy_price_ids_can_be_loaded_from_environment(monkeypatch):
    monkeypatch.setenv("STRIPE_LEGACY_PLAN_PRICES", '{"price_old":"professional"}')
    settings = Settings(_env_file=None, environment="development")
    assert settings.stripe_plan_code("price_old") == "professional"


def test_invalid_legacy_mapping_is_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="development", stripe_legacy_plan_prices={"price_unknown": "enterprise"})
