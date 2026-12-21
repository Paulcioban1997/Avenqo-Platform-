"""Guard checkout validation against the real SDK Price resource shape."""
from types import SimpleNamespace

import pytest
import stripe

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
