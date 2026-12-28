from types import SimpleNamespace

import stripe

from backend.app.services.stripe_gateway import StripeGateway


def _capture_checkout(monkeypatch, api_key: str, *, trial_days: int | None = 7) -> dict:
    params: dict = {}
    monkeypatch.setattr(
        stripe.Price,
        "retrieve",
        lambda price_id, **kwargs: {"recurring": {"interval": "month"}},
    )

    def create_session(**kwargs):
        params.update(kwargs)
        return SimpleNamespace(url="https://checkout.stripe.test/session")

    monkeypatch.setattr(stripe.checkout.Session, "create", create_session)
    gateway = StripeGateway(api_key)
    url = gateway.create_checkout(
        "cus_sandbox",
        "price_monthly",
        "company-id",
        "https://avenqo.example/success",
        "https://avenqo.example/cancel",
        trial_days=trial_days,
    )
    assert url == "https://checkout.stripe.test/session"
    return params


def test_sandbox_test_mode_checkout_has_seven_day_trial_and_requires_card(monkeypatch):
    params = _capture_checkout(monkeypatch, "sk_test_sandbox")

    assert params["subscription_data"]["trial_period_days"] == 7
    assert params["subscription_data"]["trial_settings"]["end_behavior"]["missing_payment_method"] == "cancel"
    assert params["payment_method_collection"] == "always"
    assert params["payment_method_types"] == ["card"]


def test_live_mode_checkout_does_not_inherit_sandbox_trial(monkeypatch):
    params = _capture_checkout(monkeypatch, "_".join(("sk", "live", "configured")))

    assert "trial_period_days" not in params["subscription_data"]
    assert "payment_method_collection" not in params


def test_sandbox_checkout_after_trial_does_not_grant_another_trial(monkeypatch):
    params = _capture_checkout(monkeypatch, "sk_test_sandbox", trial_days=None)

    assert "trial_period_days" not in params["subscription_data"]
    assert "trial_settings" not in params["subscription_data"]
    assert "payment_method_collection" not in params
