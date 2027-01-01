"""Adaptateur Stripe isolÃ© des cas d'usage de facturation Avenqo."""

from dataclasses import dataclass
from typing import Any, Protocol, cast

import stripe


class StripeTaxConfigurationError(RuntimeError):
    """Requested tax collection is not configured; do not silently collect zero."""

class StripeGatewayError(RuntimeError):
    """Erreur de base pour les anomalies d'accès ou de configuration Stripe."""


class StripeCustomerNotFoundError(StripeGatewayError, ValueError):
    """Le client Stripe n'existe pas dans le compte Stripe configuré."""


class StripePriceNotFoundError(StripeGatewayError, ValueError):
    """Le tarif Stripe n'existe pas dans le compte Stripe configuré."""


class StripeWebhookSignatureError(ValueError):
    """La signature ou le payload du webhook Stripe est invalide."""



def _stripe_obj_to_dict(obj: Any, *, recursive: bool = False) -> dict[str, Any]:
    """Normalize a StripeObject or dict mock into a plain string-keyed dictionary."""
    if recursive and hasattr(obj, "to_dict_recursive"):
        return cast(dict[str, Any], obj.to_dict_recursive())
    if hasattr(obj, "to_dict"):
        return cast(dict[str, Any], obj.to_dict())
    if isinstance(obj, dict):
        return cast(dict[str, Any], obj)
    return dict(cast(Any, obj))


@dataclass(frozen=True, slots=True)
class CreditCheckoutSession:
    id: str
    url: str


class BillingProvider(Protocol):
    def create_customer(self, email: str, name: str, company_id: str) -> str: ...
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
    ) -> str: ...
    def create_card_first_setup(
        self, customer_id: str, price_id: str, company_id: str,
        success_url: str, cancel_url: str, *, idempotency_key: str, interval: str,
    ) -> str: ...
    def create_cancelled_by_default_trial(
        self, customer_id: str, price_id: str, company_id: str, setup_intent_id: str,
        *, idempotency_key: str, interval: str,
    ) -> dict[str, Any]: ...
    def retrieve_price(self, price_id: str) -> dict[str, Any]: ...
    def create_credit_checkout(
        self,
        customer_id: str,
        price_id: str,
        metadata: dict[str, str],
        success_url: str,
        cancel_url: str,
    ) -> CreditCheckoutSession: ...
    def list_customer_invoices(self, customer_id: str, *, limit: int = 100) -> list[dict[str, Any]]: ...
    def change_subscription(self, subscription_id: str, price_id: str, *, current_price_id: str) -> None: ...
    def cancel_subscription(self, subscription_id: str) -> None: ...
    def reactivate_subscription(self, subscription_id: str) -> None: ...
    def create_portal(self, customer_id: str, return_url: str) -> str: ...
    def construct_event(self, payload: bytes, signature: str, secret: str) -> dict[str, Any]: ...
    def get_account_id(self) -> str: ...
    def get_active_subscription(self, customer_id: str) -> dict[str, Any] | None: ...
    def get_customer_card_payment_method(self, customer_id: str) -> dict[str, Any] | None: ...


class StripeGateway:
    """Traduit les opÃ©rations Avenqo vers le SDK officiel Stripe."""

    def __init__(self, api_key: str, *, automatic_tax_enabled: bool = False) -> None:
        self._api_key = api_key
        self._automatic_tax_enabled = automatic_tax_enabled

    def _tax_options(self, *, subscription_price: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._automatic_tax_enabled:
            return {}
        client = stripe.StripeClient(self._api_key)
        try:
            tax_settings = client.v1.tax.settings.retrieve().to_dict()
            registrations = client.v1.tax.registrations.list(params={"status": "active", "limit": 100})
        except stripe.StripeError as exc:
            raise StripeTaxConfigurationError("Impossible de vérifier la configuration Stripe Tax ; aucun paiement créé.") from exc
        if tax_settings.get("status") != "active" or not registrations.data:
            raise StripeTaxConfigurationError("Stripe Tax exige une adresse fiscale et une inscription active avant la collecte.")
        # A shared Stripe account may host other products. Do not require
        # changing its default tax code to qualify an explicitly classified
        # AVENQO SaaS subscription. Validate the actual Stripe product instead.
        if subscription_price is not None:
            product_id = subscription_price.get("product")
            if not isinstance(product_id, str) or not product_id:
                raise StripeTaxConfigurationError("Le produit du tarif Avenqo est introuvable.")
            try:
                product = client.v1.products.retrieve(product_id).to_dict()
            except stripe.StripeError as exc:
                raise StripeTaxConfigurationError("Impossible de vérifier la classification fiscale du produit Avenqo.") from exc
            if product.get("tax_code") != "txcd_10103001":
                raise StripeTaxConfigurationError("La classification fiscale SaaS approuvée doit être configurée sur le produit Avenqo.")
            if subscription_price.get("tax_behavior") != "exclusive":
                raise StripeTaxConfigurationError("Le nouvel abonnement Avenqo exige un tarif explicitement hors taxes.")
        elif not (tax_settings.get("defaults") or {}).get("tax_code"):
            # Keep the existing fail-closed guard for non-subscription offers.
            # Credit packs and add-ons require their own fiscal certification.
            raise StripeTaxConfigurationError("La classification fiscale du service Avenqo doit être configurée dans Stripe Tax.")
        if (tax_settings.get("defaults") or {}).get("tax_behavior") != "exclusive":
            raise StripeTaxConfigurationError("Les tarifs hors taxes exigent un comportement fiscal exclusif dans Stripe Tax.")
        return {"automatic_tax": {"enabled": True}, "billing_address_collection": "required",
                "customer_update": {"address": "auto", "name": "auto"}, "tax_id_collection": {"enabled": True}}

    def enrich_invoice_taxes(self, invoice: dict[str, Any]) -> dict[str, Any]:
        client = stripe.StripeClient(self._api_key)
        cache = {}
        for tax in invoice.get("total_taxes") or invoice.get("total_tax_amounts") or []:
            rate = (tax.get("tax_rate_details") or {}).get("tax_rate") or tax.get("tax_rate")
            if isinstance(rate, str):
                if rate not in cache:
                    try:
                        cache[rate] = client.v1.tax_rates.retrieve(rate).to_dict()
                    except stripe.StripeError:
                        cache[rate] = {}  # Amount persists even if the descriptive lookup is unavailable.
                tax["_avenqo_tax_rate"] = cache[rate]
        return invoice

    def _require_monthly_price(self, price_id: str) -> dict[str, Any]:
        try:
            price = (stripe.StripeClient(self._api_key).v1.prices.retrieve(price_id).to_dict()
                     if self._automatic_tax_enabled else stripe.Price.retrieve(price_id, api_key=self._api_key))
        except stripe.InvalidRequestError as exc:
            if "No such price" in str(exc):
                raise StripePriceNotFoundError(
                    "Stripe price not found in the configured Stripe account."
                ) from exc
            raise
        # Stripe SDK resources expose to_dict(), but do not always expose get().
        price_map: dict[str, Any] = (
            cast(Any, price).to_dict() if hasattr(price, "to_dict") else dict(cast(Any, price))
        )
        recurring = price_map.get("recurring") if hasattr(price_map, "get") else None
        if not recurring or recurring.get("interval") not in {"month", "year"}:
            raise ValueError("Avenqo subscription prices must recur monthly or yearly")
        if self._automatic_tax_enabled and price_map.get("tax_behavior") == "inclusive":
            raise StripeTaxConfigurationError("Ce tarif Stripe inclut les taxes ; utilisez un nouveau tarif hors taxes.")
        return price_map

    def retrieve_price(self, price_id: str) -> dict[str, Any]:
        price_map = self._require_monthly_price(price_id)
        return {
            "id": price_id,
            "active": price_map.get("active"),
            "livemode": price_map.get("livemode"),
            "currency": str(price_map.get("currency") or "").lower(),
            "unit_amount": price_map.get("unit_amount"),
            "interval": (price_map.get("recurring") or {}).get("interval"),
        }

    def find_customer_by_company(self, company_id: str) -> str | None:
        """Reuse one test customer already tagged for this tenant."""
        if not company_id or not all(char in "0123456789abcdef-" for char in company_id.lower()):
            return None
        try:
            result = stripe.Customer.search(
                query=f"metadata['avenqo_company_id']:'{company_id}'",
                limit=1,
                api_key=self._api_key,
            )
        except Exception:
            return None
        data = getattr(result, "data", None) or []
        if not data:
            return None
        found = data[0]
        return str(getattr(found, "id", "") or "") or None

    def create_customer(self, email: str, name: str, company_id: str) -> str:
        customer = stripe.Customer.create(
            email=email,
            name=name,
            metadata={"avenqo_company_id": company_id},
            api_key=self._api_key,
        )
        return customer.id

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
        price_map = self._require_monthly_price(price_id)
        recurring = price_map.get("recurring") if hasattr(price_map, "get") else None
        if interval in {"month", "year"} and recurring and recurring.get("interval") != interval:
            raise ValueError("Stripe price interval does not match the displayed billing period")
        tax_options = self._tax_options(subscription_price=price_map)
        subscription_data: dict[str, Any] = {
            "metadata": {"avenqo_company_id": company_id},
        }
        if self._api_key.startswith("sk_test_") and trial_days is not None:
            subscription_data.update(
                {
                    "trial_period_days": trial_days,
                    "trial_settings": {
                        "end_behavior": {"missing_payment_method": "cancel"},
                    },
                }
            )
        params = dict(
            mode="subscription",
            customer=customer_id,
            line_items=[{"price": price_id, "quantity": 1}],
            client_reference_id=company_id,
            subscription_data=subscription_data,
            adaptive_pricing={"enabled": False},
            success_url=success_url,
            cancel_url=cancel_url,
            **tax_options,
        )
        if self._api_key.startswith("sk_test_") and trial_days is not None:
            params["payment_method_collection"] = "always"
            params["payment_method_types"] = ["card"]
        extra_kwargs = {"idempotency_key": idempotency_key} if idempotency_key else {}
        try:
            checkout = (
                stripe.StripeClient(self._api_key).v1.checkout.sessions.create(
                    params=cast(Any, params),
                    options=cast(Any, extra_kwargs),
                )
                if tax_options
                else stripe.checkout.Session.create(**cast(Any, params), api_key=self._api_key, **cast(Any, extra_kwargs))
            )
        except stripe.InvalidRequestError as exc:
            if "No such customer" in str(exc):
                raise StripeCustomerNotFoundError(
                    f"Le client Stripe '{customer_id}' n'a pas été trouvé dans le compte Stripe configuré."
                ) from exc
            if "No such price" in str(exc):
                raise StripePriceNotFoundError(
                    "Stripe price not found in the configured Stripe account."
                ) from exc
            raise
        if not checkout.url:
            raise RuntimeError("Stripe n'a pas retournÃ© d'URL Checkout")
        return checkout.url

    def create_card_first_setup(
        self, customer_id: str, price_id: str, company_id: str,
        success_url: str, cancel_url: str, *, idempotency_key: str, interval: str,
    ) -> str:
        """Save an eligible payment method without creating a subscription or a PaymentIntent."""
        if not self._api_key.startswith("sk_test_"):
            raise StripeGatewayError("Card-first setup requires Stripe Test")
        price = self._require_monthly_price(price_id)
        if price.get("livemode") is not False or (price.get("recurring") or {}).get("interval") != interval:
            raise StripeGatewayError("Card-first setup requires the matching Test price")
        tax = self._tax_options(subscription_price=price)
        metadata = {"avenqo_company_id": company_id, "avenqo_card_first": "1", "avenqo_price_id": price_id}
        params: dict[str, Any] = {
            "mode": "setup", "customer": customer_id, "currency": price["currency"],
            "metadata": metadata,
            "setup_intent_data": {"metadata": metadata},
            "client_reference_id": company_id, "success_url": success_url, "cancel_url": cancel_url,
        }
        if tax:
            params.update(billing_address_collection="required", customer_update={"address": "auto", "name": "auto"})
        # Hosted Checkout determines eligible methods for the currency, setup
        # mode, account configuration and customer's browser/device. Do not
        # force a wallet or collect any payment credentials in AVENQO.
        checkout = stripe.StripeClient(self._api_key).v1.checkout.sessions.create(
            params=cast(Any, params), options={"idempotency_key": idempotency_key},
        )
        if checkout.livemode is not False or not checkout.url:
            raise StripeGatewayError("Stripe did not return a Test setup session")
        return checkout.url

    def create_cancelled_by_default_trial(
        self, customer_id: str, price_id: str, company_id: str, setup_intent_id: str,
        *, idempotency_key: str, interval: str,
    ) -> dict[str, Any]:
        """An unconfirmed trial must be non-renewing from its first API write."""
        if not self._api_key.startswith("sk_test_"):
            raise StripeGatewayError("Card-first trial requires Stripe Test")
        price = self._require_monthly_price(price_id)
        if price.get("livemode") is not False or (price.get("recurring") or {}).get("interval") != interval:
            raise StripeGatewayError("Card-first trial requires the matching Test price")
        client = stripe.StripeClient(self._api_key)
        setup = _stripe_obj_to_dict(client.v1.setup_intents.retrieve(setup_intent_id), recursive=True)
        metadata = setup.get("metadata") or {}
        if (
            setup.get("livemode") is not False or setup.get("status") != "succeeded"
            or setup.get("customer") != customer_id or not setup.get("payment_method")
            or metadata.get("avenqo_company_id") != company_id
            or metadata.get("avenqo_card_first") != "1"
            or metadata.get("avenqo_price_id") != price_id
        ):
            raise StripeGatewayError("Stripe setup intent does not match the verified trial")
        tax = self._tax_options(subscription_price=price)
        params: dict[str, Any] = {
            "customer": customer_id, "items": [{"price": price_id, "quantity": 1}],
            "default_payment_method": setup["payment_method"],
            "trial_period_days": 7, "cancel_at_period_end": True,
            "trial_settings": {"end_behavior": {"missing_payment_method": "cancel"}},
            "metadata": {"avenqo_company_id": company_id, "avenqo_card_first": "1"},
        }
        if tax:
            params["automatic_tax"] = tax["automatic_tax"]
        subscription = client.v1.subscriptions.create(
            params=cast(Any, params), options={"idempotency_key": idempotency_key},
        )
        result = _stripe_obj_to_dict(subscription, recursive=True)
        if result.get("livemode") is not False or result.get("cancel_at_period_end") is not True:
            raise StripeGatewayError("Stripe did not confirm a non-renewing Test trial")
        return result

    def create_credit_checkout(
        self,
        customer_id: str,
        price_id: str,
        metadata: dict[str, str],
        success_url: str,
        cancel_url: str,
    ) -> CreditCheckoutSession:
        from payments.plans import get_ai_credit_pack
        client = stripe.StripeClient(self._api_key)
        if "avenqo_price_cents" in metadata:
            amount = int(metadata["avenqo_price_cents"])
            if amount <= 0 or int(metadata["avenqo_credits"]) <= 0:
                raise ValueError("Positive credit pack terms required")
            line_item = {"price_data": {"currency": "cad", "unit_amount": amount,
                "tax_behavior": "exclusive", "product_data": {"name": metadata["avenqo_pack_name"] + " - " + metadata["avenqo_credits"] + " crédits IA"}}, "quantity": 1}
        else:
            pack = get_ai_credit_pack(metadata["avenqo_credit_pack"])
            price = client.v1.prices.retrieve(price_id)
            product = price["product"]
            if not isinstance(product, str) or price["recurring"]:
                raise ValueError("A one-time credit product is required")
            amount = int(round(float(pack.price_cad) * 100))
            line_item = {"price": price_id, "quantity": 1} if (
                price["currency"] == "cad" and price["unit_amount"] == amount
            ) else {"price_data": {"currency": "cad", "unit_amount": amount, "product": product}, "quantity": 1}
        checkout = client.v1.checkout.sessions.create(params=cast(Any, dict(
            mode="payment",
            customer=customer_id,
            currency="cad",
            line_items=[line_item],
            metadata=metadata,
            payment_intent_data={"metadata": metadata},
            invoice_creation={
                "enabled": True,
                "invoice_data": {"metadata": metadata},
            },
            adaptive_pricing={"enabled": False},
            success_url=success_url,
            cancel_url=cancel_url,
            **self._tax_options(),
        )))
        if not checkout.url:
            raise RuntimeError("Stripe n'a pas retourné d'URL Checkout")
        return CreditCheckoutSession(id=str(checkout.id), url=str(checkout.url))

    def list_customer_invoices(self, customer_id: str, *, limit: int = 100) -> list[dict[str, Any]]:
        """Retourne les factures Stripe du Customer courant, jamais celles d'un autre tenant."""
        result = stripe.Invoice.list(
            customer=customer_id,
            limit=min(max(limit, 1), 100),
            api_key=self._api_key,
        )
        invoices: list[dict[str, Any]] = [_stripe_obj_to_dict(invoice, recursive=True) for invoice in result.data]
        return [self.enrich_invoice_taxes(invoice) for invoice in invoices]

    def add_subscription_item(
        self,
        subscription_id: str,
        price_id: str,
        quantity: int,
        metadata: dict[str, str],
    ) -> dict[str, Any]:
        """Add or update one recurring add-on item. Rights stay pending until invoice payment."""

        self._require_monthly_price(price_id)
        subscription = stripe.Subscription.retrieve(subscription_id, api_key=self._api_key)
        items = subscription["items"]["data"]
        existing = next((item for item in items if str(item["price"]["id"]) == price_id), None)
        payload: dict[str, Any]
        if existing is not None:
            payload = {"id": existing["id"], "quantity": max(int(quantity), 0), "metadata": metadata}
        else:
            payload = {"price": price_id, "quantity": max(int(quantity), 1), "metadata": metadata}
        updated = stripe.Subscription.modify(
            subscription_id,
            items=cast(Any, [payload]),
            proration_behavior="create_prorations",
            payment_behavior="pending_if_incomplete",
            api_key=self._api_key,
        )
        return _stripe_obj_to_dict(updated, recursive=True)

    def change_subscription(self, subscription_id: str, price_id: str, *, current_price_id: str) -> None:
        target = self._require_monthly_price(price_id)
        subscription = _stripe_obj_to_dict(
            stripe.Subscription.retrieve(subscription_id, api_key=self._api_key), recursive=True,
        )
        items = (subscription.get("items") or {}).get("data", [])
        core = [item for item in items if (item.get("price") or {}).get("id") == current_price_id]
        if len(core) != 1:
            raise ValueError("Current core subscription item is missing or ambiguous")
        current_interval = (core[0]["price"].get("recurring") or {}).get("interval")
        target_interval = (target.get("recurring") or {}).get("interval")
        if current_interval not in {"month", "year"} or current_interval != target_interval:
            raise ValueError("Plan change must preserve the current billing interval")
        stripe.Subscription.modify(
            subscription_id,
            items=[{"id": core[0]["id"], "price": price_id}],
            proration_behavior="create_prorations",
            api_key=self._api_key,
        )

    def cancel_subscription(self, subscription_id: str) -> None:
        stripe.Subscription.modify(
            subscription_id,
            cancel_at_period_end=True,
            api_key=self._api_key,
        )

    def reactivate_subscription(self, subscription_id: str) -> None:
        stripe.Subscription.modify(
            subscription_id,
            cancel_at_period_end=False,
            api_key=self._api_key,
        )

    def get_account_id(self) -> str:
        try:
            account: Any = stripe.Account.retrieve(api_key=self._api_key)
            account_id = getattr(account, "id", None)
            if account_id is not None:
                return str(account_id)
            return str(account.get("id", "")) if hasattr(account, "get") else ""
        except Exception as exc:
            raise StripeGatewayError(f"Impossible de récupérer l'ID de compte Stripe: {exc}") from exc

    def get_active_subscription(self, customer_id: str) -> dict[str, Any] | None:
        try:
            subscriptions = stripe.Subscription.list(
                customer=customer_id,
                status="all",
                limit=10,
                api_key=self._api_key,
            )
            data = getattr(subscriptions, "data", subscriptions)
            for sub in data:
                sub_dict = _stripe_obj_to_dict(sub, recursive=True)
                if sub_dict.get("status") in {"active", "trialing", "past_due"}:
                    return sub_dict
            return None
        except stripe.InvalidRequestError as exc:
            if "No such customer" in str(exc):
                raise StripeCustomerNotFoundError(
                    f"Le client Stripe '{customer_id}' n'a pas été trouvé dans le compte Stripe configuré."
                ) from exc
            raise

    def get_customer_card_payment_method(self, customer_id: str) -> dict[str, Any] | None:
        """Return the first card payment method summary for portal/status display."""
        try:
            methods = stripe.PaymentMethod.list(
                customer=customer_id,
                type="card",
                limit=1,
                api_key=self._api_key,
            )
        except stripe.InvalidRequestError as exc:
            if "No such customer" in str(exc):
                raise StripeCustomerNotFoundError(
                    f"Le client Stripe '{customer_id}' n'a pas été trouvé dans le compte Stripe configuré."
                ) from exc
            raise
        data = getattr(methods, "data", None) or []
        if not data:
            return None
        method = data[0]
        method_dict = _stripe_obj_to_dict(method)
        card = method_dict.get("card") or {}
        return {
            "brand": card.get("brand"),
            "last4": card.get("last4"),
            "exp_month": card.get("exp_month"),
            "exp_year": card.get("exp_year"),
        }

    def get_setup_intent_payment_method(self, setup_intent_id: str) -> dict[str, Any] | None:
        """Return safe masked payment method summary from a completed SetupIntent (never PAN/CVC)."""
        try:
            client = stripe.StripeClient(self._api_key)
            si = _stripe_obj_to_dict(client.v1.setup_intents.retrieve(setup_intent_id), recursive=True)
            pm_id = si.get("payment_method")
            if not pm_id or not isinstance(pm_id, str):
                return None
            pm = _stripe_obj_to_dict(client.v1.payment_methods.retrieve(pm_id), recursive=True)
            pm_type = str(pm.get("type") or "card")
            card = pm.get("card") or {}
            wallet = (card.get("wallet") or {}).get("type") if isinstance(card, dict) else None
            return {
                "payment_method_id": pm_id,
                "type": pm_type,
                "brand": card.get("brand") or wallet or pm_type,
                "last4": card.get("last4"),
                "exp_month": card.get("exp_month"),
                "exp_year": card.get("exp_year"),
            }
        except stripe.StripeError:
            return None

    def detach_trial_payment_method_safely(
        self,
        customer_id: str,
        payment_method_id: str,
        *,
        exclude_subscription_id: str | None = None,
    ) -> dict[str, Any]:
        """Detach a trial-specific PaymentMethod ONLY if no other active subscription uses it."""
        if not customer_id or not payment_method_id:
            return {"detached": False, "reason": "missing_ids"}
        client = stripe.StripeClient(self._api_key)
        try:
            subs = client.v1.subscriptions.list(params={"customer": customer_id, "status": "all", "limit": 20})
            for sub in getattr(subs, "data", []) or []:
                sub_d = _stripe_obj_to_dict(sub, recursive=True)
                sub_id = str(sub_d.get("id") or "")
                sub_status = str(sub_d.get("status") or "").lower()
                if exclude_subscription_id and sub_id == exclude_subscription_id:
                    continue
                if sub_status in {"active", "trialing", "past_due", "unpaid"}:
                    default_pm = sub_d.get("default_payment_method")
                    default_pm_id = default_pm.get("id") if isinstance(default_pm, dict) else default_pm
                    if str(default_pm_id or "") == payment_method_id:
                        return {"detached": False, "reason": "used_by_active_subscription", "subscription_id": sub_id}
            client.v1.payment_methods.detach(payment_method_id)
            return {"detached": True, "payment_method_id": payment_method_id}
        except stripe.InvalidRequestError as exc:
            msg = str(exc).lower()
            if "not attached" in msg or "no such paymentmethod" in msg:
                return {"detached": True, "already_detached": True, "payment_method_id": payment_method_id}
            return {"detached": False, "reason": f"stripe_error:{exc.code or 'invalid_request'}"}
        except stripe.StripeError as exc:
            return {"detached": False, "reason": f"stripe_error:{getattr(exc, 'code', 'error')}"}

    def list_setup_eligible_payment_methods(self) -> dict[str, Any]:
        """Inspect active Stripe PaymentMethodConfiguration for SetupIntent + recurring compatibility."""
        pmc_id: str | None = None
        pmc_flags: dict[str, bool] = {}
        try:
            client = stripe.StripeClient(self._api_key)
            pmcs = client.v1.payment_method_configurations.list(params={"limit": 5})
            active = next((p for p in (getattr(pmcs, "data", []) or []) if getattr(p, "active", False)), None)
            if active is not None:
                pmc_id = str(getattr(active, "id", "") or "") or None
                d = _stripe_obj_to_dict(active, recursive=True)
                for key in ("card", "apple_pay", "google_pay", "link", "affirm", "klarna"):
                    val = d.get(key)
                    if isinstance(val, dict):
                        pmc_flags[key] = bool(val.get("available"))
        except stripe.StripeError:
            pmc_flags = {}

        eligible: list[dict[str, Any]] = []
        excluded: list[dict[str, Any]] = []

        if pmc_flags.get("card", True):
            eligible.append({
                "code": "card",
                "label": "Visa / Mastercard",
                "setup_intent_compatible": True,
                "recurring_compatible": True,
                "stripe_pmc_available": pmc_flags.get("card", True),
            })
        if pmc_flags.get("apple_pay", False):
            eligible.append({
                "code": "apple_pay",
                "label": "Apple Pay",
                "setup_intent_compatible": True,
                "recurring_compatible": True,
                "stripe_pmc_available": True,
                "device_note": "Safari / appareil Apple uniquement",
            })
        if pmc_flags.get("link", False):
            eligible.append({
                "code": "link",
                "label": "Link",
                "setup_intent_compatible": True,
                "recurring_compatible": True,
                "stripe_pmc_available": True,
            })

        # Explicitly disclose excluded methods so UI never advertises unsupported options.
        if not pmc_flags.get("google_pay", False):
            excluded.append({
                "code": "google_pay",
                "label": "Google Pay",
                "reason": "disabled_in_stripe_pmc",
                "label_fr": "Désactivé dans la configuration Stripe actuelle.",
            })
        excluded.append({
            "code": "samsung_pay",
            "label": "Samsung Pay",
            "reason": "unsupported_by_stripe_checkout_setup",
            "label_fr": "Non proposé comme méthode autonome dans Stripe Checkout SetupIntent.",
        })
        excluded.append({
            "code": "affirm",
            "label": "Affirm",
            "reason": "incompatible_with_setup_intent_recurring",
            "label_fr": "Paiement fractionné incompatible avec SetupIntent et la facturation récurrente.",
        })
        excluded.append({
            "code": "klarna",
            "label": "Klarna",
            "reason": "incompatible_with_setup_intent_recurring",
            "label_fr": "Paiement fractionné incompatible avec SetupIntent et la facturation récurrente.",
        })

        return {
            "pmc_id": pmc_id,
            "mode": "test" if self._api_key.startswith(("sk_test_", "rk_test_")) else "live",
            "eligible_methods": eligible,
            "excluded_methods": excluded,
            "source": "stripe_live_pmc" if pmc_id else "safe_default_card_only",
        }

    def create_portal(self, customer_id: str, return_url: str) -> str:
        try:
            portal = stripe.billing_portal.Session.create(
                customer=customer_id,
                return_url=return_url,
                api_key=self._api_key,
            )
            return portal.url
        except stripe.InvalidRequestError as exc:
            if "No such customer" in str(exc):
                raise StripeCustomerNotFoundError(
                    f"Le client Stripe '{customer_id}' n'a pas été trouvé dans le compte Stripe configuré. "
                    "Vérifiez que la clé STRIPE_SECRET_KEY correspond au bon compte Stripe (contexte multi-compte)."
                ) from exc
            if "configuration" in str(exc).lower() or "portal" in str(exc).lower():
                raise StripeGatewayError(
                    f"Le portail client Stripe n'est pas activé ou configuré dans le compte Stripe : {exc}"
                ) from exc
            raise

    def construct_event(self, payload: bytes, signature: str, secret: str) -> dict[str, Any]:
        try:
            event = stripe.Webhook.construct_event(payload, signature, secret)
        except (stripe.SignatureVerificationError, ValueError) as exc:
            raise StripeWebhookSignatureError("Signature ou payload webhook Stripe invalide") from exc
        # stripe-python >= 15 no longer exposes StripeObject as a dict (no .get()).
        return _stripe_obj_to_dict(event, recursive=True)
