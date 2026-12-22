"""No network: verify configured tax product on the SDK boundary."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from backend.app.services.stripe_gateway import StripeGateway, StripeTaxConfigurationError


class SubscriptionTaxPolicyTests(TestCase):
    def _client(self, *, tax_code="txcd_10103001", price_behavior="exclusive",
                status="active", registered=True, default_behavior="exclusive"):
        price = {"recurring": {"interval": "month"}, "unit_amount": 3999,
                 "currency": "cad", "product": "fixture-product",
                 "tax_behavior": price_behavior}
        settings = {"status": status, "defaults": {"tax_behavior": default_behavior, "tax_code": None}}
        product = {"id": "fixture-product", "tax_code": tax_code}
        self.created = []

        def create(**kwargs):
            self.created.append(kwargs)
            return SimpleNamespace(url="https://checkout.stripe.test/session")

        return SimpleNamespace(v1=SimpleNamespace(
            prices=SimpleNamespace(retrieve=lambda _id: SimpleNamespace(to_dict=lambda: price)),
            products=SimpleNamespace(retrieve=lambda _id: SimpleNamespace(to_dict=lambda: product)),
            tax=SimpleNamespace(
                settings=SimpleNamespace(retrieve=lambda: SimpleNamespace(to_dict=lambda: settings)),
                registrations=SimpleNamespace(list=lambda **_kw: SimpleNamespace(data=[object()] if registered else [])),
            ),
            checkout=SimpleNamespace(sessions=SimpleNamespace(create=create)),
        ))

    def _checkout(self, client):
        with patch("backend.app.services.stripe_gateway.stripe.StripeClient", return_value=client):
            return StripeGateway("fixture-not-a-credential", automatic_tax_enabled=True).create_checkout(
                "fixture-customer", "fixture-price", "fixture-tenant",
                "https://avenqo.example/success", "https://avenqo.example/cancel",
            )

    def test_explicit_saas_product_does_not_require_account_default_code(self):
        self.assertEqual(self._checkout(self._client()), "https://checkout.stripe.test/session")
        self.assertEqual(len(self.created), 1)
        params = self.created[0]["params"]
        self.assertEqual(params["automatic_tax"], {"enabled": True})
        self.assertEqual(params["tax_id_collection"], {"enabled": True})
        self.assertEqual(params["billing_address_collection"], "required")
        self.assertEqual(params["adaptive_pricing"], {"enabled": False})

    def test_missing_or_unapproved_product_code_is_denied(self):
        for code in (None, "txcd_10000000"):
            with self.subTest(code=code):
                with self.assertRaises(StripeTaxConfigurationError):
                    self._checkout(self._client(tax_code=code))
                self.assertEqual(self.created, [])

    def test_nonexclusive_subscription_price_is_denied(self):
        for behavior in ("inclusive", "unspecified", None):
            with self.subTest(behavior=behavior):
                with self.assertRaises(StripeTaxConfigurationError):
                    self._checkout(self._client(price_behavior=behavior))
                self.assertEqual(self.created, [])

    def test_inactive_tax_configuration_is_denied(self):
        with self.assertRaises(StripeTaxConfigurationError):
            self._checkout(self._client(status="pending"))
        self.assertEqual(self.created, [])

    def test_missing_registration_is_denied(self):
        with self.assertRaises(StripeTaxConfigurationError):
            self._checkout(self._client(registered=False))
        self.assertEqual(self.created, [])

    def test_incompatible_default_behavior_is_denied(self):
        with self.assertRaises(StripeTaxConfigurationError):
            self._checkout(self._client(default_behavior="inclusive"))
        self.assertEqual(self.created, [])

    def test_credit_checkout_guard_is_unchanged(self):
        client = self._client()
        with patch("backend.app.services.stripe_gateway.stripe.StripeClient", return_value=client):
            gateway = StripeGateway("fixture-not-a-credential", automatic_tax_enabled=True)
            with self.assertRaises(StripeTaxConfigurationError):
                gateway._tax_options()
        self.assertEqual(self.created, [])
