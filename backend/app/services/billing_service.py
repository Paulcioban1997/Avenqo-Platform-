import logging
import time
"""Cas d'usage de facturation Stripe limités au tenant authentifié."""

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config.settings import Settings
from backend.app.ai.usage.service import AIUsageService
from backend.app.models import (
    AICreditPackOffer,
    AICreditPurchase,
    BillingAccount,
    BillingInvoice,
    Company,
    PlatformNotification,
    StripeWebhookEvent,
    User,
    UserRole,
)
from backend.app.services.account_notifications import AccountNotifier
from backend.app.services.commercial_event_service import record_commercial_event
from backend.app.schemas.billing import CheckoutConsents
from backend.app.services.tenant_locale_service import get_company_locale
from backend.app.services.stripe_gateway import BillingProvider, StripeCustomerNotFoundError
from backend.app.services.invoice_tax import invoice_tax_snapshot
from backend.app.services.tenant_rls import apply_tenant_rls
from payments import PlanCode, get_plan
from payments.plans import AI_CREDIT_PACKS, AICreditPack, get_ai_credit_pack, plan_for_account
from payments.master_catalog import CATALOG_VERSION

logger = logging.getLogger(__name__)


class BillingConfigurationError(RuntimeError):
    pass


class BillingOperationError(ValueError):
    pass


class BillingService:
    """Orchestre Stripe sans transmettre de logique de paiement aux modules IA."""

    def __init__(
        self,
        session: Session,
        provider: BillingProvider | None,
        settings: Settings,
        usage_service: AIUsageService,
        notifier: AccountNotifier,
    ) -> None:
        self._session = session
        self._provider = provider
        self._settings = settings
        self._usage_service = usage_service
        self._notifier = notifier

    @property
    def provider(self) -> BillingProvider:
        if self._provider is None:
            raise BillingConfigurationError("Stripe n'est pas configuré")
        return self._provider

    def _sandbox_test_stripe(self) -> bool:
        environment = str(getattr(self._settings, "environment", "") or "").lower()
        key = str(getattr(self._settings, "stripe_secret_key", "") or "")
        return environment == "sandbox" and key.startswith("sk_test_")

    @staticmethod
    def _master_currency(account: BillingAccount) -> str:
        # Older subscriptions retain CAD; only explicit new signup can lock a local currency.
        return str((account.trial_notifications_json or {}).get("master_billing_currency") or "CAD")

    def _credit_packs_live_blocked(self) -> bool:
        """Keep AI credit packs exclusively sellable in Stripe TEST until profitability & tax review is approved."""
        if getattr(self._settings, "stripe_live_credit_packs_enabled", False):
            return False
        key = str(getattr(self._settings, "stripe_secret_key", "") or "").strip()
        environment = str(getattr(self._settings, "environment", "") or "").strip().lower()
        is_live_key = bool(key) and not key.startswith("sk_test_")
        return is_live_key or environment == "production"

    def _record_subscription_notification(
        self,
        *,
        company_id: UUID,
        subscription_id: str,
        status: str,
        plan_code: str,
    ) -> None:
        if not subscription_id:
            return
        values = {
            "id": uuid4(),
            "event_key": f"stripe_subscription:{subscription_id}",
            "event_type": "subscription_created",
            "company_id": company_id,
            "safe_metadata": {"status": status, "plan": plan_code},
        }
        # The tenant SQL role may only INSERT into platform_notifications (RLS, 0111):
        # idempotency is the unique event_key. No conflict target: inferring one needs SELECT.
        dialect = self._session.get_bind().dialect.name
        if dialect in {"postgresql", "sqlite"}:
            dialect_insert = pg_insert if dialect == "postgresql" else sqlite_insert
            self._session.execute(
                dialect_insert(PlatformNotification)
                .values(**values)
                .on_conflict_do_nothing()
            )
            return
        try:
            with self._session.begin_nested():
                self._session.execute(insert(PlatformNotification).values(**values))
        except IntegrityError:
            return

    def _customer_is_visible(self, customer_id: str) -> bool:
        try:
            self.provider.get_active_subscription(customer_id)
        except StripeCustomerNotFoundError:
            return False
        return True

    def _reconcile_sandbox_customer(self, account: BillingAccount, company: Company) -> BillingAccount:
        """Replace a test customer this Stripe account cannot see. Production ids stay untouched."""
        if not self._sandbox_test_stripe():
            return account
        previous = account.stripe_customer_id
        if previous and self._customer_is_visible(previous):
            return account
        found: str | None = None
        finder = getattr(self.provider, "find_customer_by_company", None)
        if callable(finder):
            raw_found = finder(str(company.id))
            if isinstance(raw_found, str):
                found = raw_found
        if found and self._customer_is_visible(found):
            account.stripe_customer_id = found
        else:
            account.stripe_customer_id = self.provider.create_customer(
                company.email,
                company.name,
                str(company.id),
            )
        if previous and account.stripe_customer_id != previous:
            account.stripe_subscription_id = None
        self._session.commit()
        return account

    def _sandbox_saas_accepted(self, company: Company) -> bool:
        from backend.app.services.contract_signature_service import ContractSignatureService

        return ContractSignatureService(self._session, settings=self._settings).sandbox_saas_accepted(company.id)

    @staticmethod
    def _resource_dict(value: Any) -> dict[str, Any]:
        if value is None:
            return {}
        if isinstance(value, dict):
            return value
        if hasattr(value, "to_dict_recursive"):
            return value.to_dict_recursive()
        if hasattr(value, "to_dict"):
            return value.to_dict()
        return dict(value)

    @classmethod
    def _subscription_period_end_ts(cls, subscription: dict[str, Any]) -> int | None:
        """Stripe Billing moved current_period_end onto subscription items."""
        if subscription.get("status") == "trialing" and subscription.get("trial_end"):
            return int(subscription["trial_end"])
        root = subscription.get("current_period_end")
        if root:
            return int(root)
        items = ((subscription.get("items") or {}).get("data") or [])
        for item in items:
            item_end = item.get("current_period_end") if isinstance(item, dict) else None
            if item_end:
                return int(item_end)
        return None

    @staticmethod
    def _record_trial_start(account: BillingAccount, subscription: dict[str, Any]) -> None:
        if subscription.get("status") != "trialing" or account.trial_started_at is not None:
            return
        trial_start = subscription.get("trial_start")
        account.trial_started_at = (
            datetime.fromtimestamp(int(trial_start), timezone.utc)
            if trial_start
            else datetime.now(timezone.utc)
        )

    @staticmethod
    def _card_first_pending(account: BillingAccount) -> bool:
        return bool(
            (getattr(account, "trial_notifications_json", None) or {}).get("card_first_signup")
            and account.trial_started_at is None
        )

    def _accept_card_first_trial(self, account: BillingAccount, subscription: dict[str, Any]) -> bool:
        """Only a matching Stripe Test trial with a saved payment method starts this pilot."""
        if not self._card_first_pending(account):
            return True
        if (
            not self._sandbox_test_stripe()
            or subscription.get("livemode") is not False
            or subscription.get("status") != "trialing"
            or not subscription.get("default_payment_method")
            or subscription.get("cancel_at_period_end") is not True
            or str(subscription.get("customer") or "") != str(account.stripe_customer_id or "")
        ):
            return False
        interval = (account.trial_notifications_json or {}).get("card_first_interval")
        if interval not in {"month", "year"}:
            return False
        expected_price = (
            self._settings.stripe_master_price_id(account.plan_code, interval, self._master_currency(account))
            if account.price_schedule == CATALOG_VERSION
            else self._settings.stripe_price_id(account.plan_code, account.company.currency_code, interval=interval)
        )
        items = (subscription.get("items") or {}).get("data") or []
        if (
            not expected_price
            or len(items) != 1
            or str((items[0].get("price") or {}).get("id") or "") != expected_price
        ):
            return False
        start, end = subscription.get("trial_start"), subscription.get("trial_end")
        if not isinstance(start, int) or not isinstance(end, int) or end - start != 7 * 86400:
            return False
        start_at = datetime.fromtimestamp(start, timezone.utc)
        cutoff = datetime.fromtimestamp(end, timezone.utc)
        # Stripe is the source of truth for this trial's exact cutoff.
        account.trial_started_at = start_at
        account.trial_timezone = account.company.timezone or "UTC"
        account.trial_reminder_at = start_at + timedelta(hours=96)
        account.trial_ends_at = cutoff - timedelta(seconds=1)
        account.trial_cutoff_exclusive_at = cutoff
        account.grace_started_at = cutoff
        grace_cutoff = cutoff + timedelta(days=7)
        account.grace_cutoff_exclusive_at = grace_cutoff
        account.grace_ends_at = grace_cutoff - timedelta(seconds=1)
        account.current_period_end = cutoff
        account.lifecycle_state = "TRIAL_ACTIVE"
        return True

    def _apply_remote_subscription(self, account: BillingAccount, remote: Any) -> bool:
        remote_dict = self._resource_dict(remote)
        sub_id = remote_dict.get("id")
        if not sub_id or not self._accept_card_first_trial(account, remote_dict):
            return False
        account.stripe_subscription_id = str(sub_id)
        self._adopt_verified_master_price(account, remote_dict)
        if remote_dict.get("status"):
            account.status = str(remote_dict["status"])
        if "cancel_at_period_end" in remote_dict:
            account.cancel_at_period_end = bool(remote_dict.get("cancel_at_period_end"))
        period_end = self._subscription_period_end_ts(remote_dict)
        if period_end:
            # Always overwrite stale local period ends with Stripe's confirmed value.
            account.current_period_end = datetime.fromtimestamp(period_end, timezone.utc)
        self._record_trial_start(account, remote_dict)
        return True

    def _heal_paid_subscription_credits(self, company_id: UUID, customer_id: str) -> None:
        """Apply missed invoice.paid renewals once; never invent tax or unpaid renewals."""
        if self._usage_service is None:
            return
        list_invoices = getattr(self.provider, "list_customer_invoices", None)
        if not callable(list_invoices):
            return
        try:
            invoices = list_invoices(customer_id, limit=20)
        except Exception:
            logger.exception("Stripe invoice credit heal failed for tenant %s", company_id)
            return
        if not isinstance(invoices, Iterable):
            return
        for invoice in invoices:
            if str(invoice.get("status") or "") != "paid":
                continue
            reason = str(invoice.get("billing_reason") or "")
            parent = invoice.get("parent") or {}
            subscription_details = parent.get("subscription_details") or {}
            has_subscription = bool(
                invoice.get("subscription")
                or subscription_details.get("subscription")
            )
            if reason not in {"subscription_cycle", "subscription_create"}:
                if reason or not has_subscription:
                    continue
            lines = (invoice.get("lines") or {}).get("data") or []
            period = (lines[0].get("period") if lines else {}) or {}
            period_start = self._stripe_datetime(period.get("start")) or self._stripe_datetime(
                invoice.get("created")
            )
            if period_start is None:
                continue
            self._usage_service.reset_credits_for_renewal(
                company_id,
                period_start.strftime("%Y-%m"),
            )

    def refresh_stripe_payment_evidence(self, company: Company) -> BillingAccount:
        """Keep local plan/entitlement; only claim Stripe payment when a test subscription is visible."""

        account = self.get_account(company.id)
        if not self._sandbox_test_stripe():
            return account
        account = self._reconcile_sandbox_customer(account, company)
        remote = None
        if account.stripe_customer_id:
            try:
                remote = self.provider.get_active_subscription(account.stripe_customer_id)
            except StripeCustomerNotFoundError:
                remote = None
            if remote is None:
                # Visible empty customer must not hide another company-tagged customer with an active sub.
                finder = getattr(self.provider, "find_customer_by_company", None)
                if callable(finder):
                    alternate = finder(str(company.id))
                    if isinstance(alternate, str) and alternate and alternate != account.stripe_customer_id:
                        try:
                            remote = self.provider.get_active_subscription(alternate)
                        except StripeCustomerNotFoundError:
                            remote = None
                        if remote:
                            account.stripe_customer_id = alternate
        if remote and self._apply_remote_subscription(account, remote):
            self._record_subscription_notification(
                company_id=company.id,
                subscription_id=account.stripe_subscription_id or "",
                status=account.status,
                plan_code=account.plan_code,
            )
            if account.stripe_customer_id:
                self._heal_paid_subscription_credits(company.id, account.stripe_customer_id)
            self._session.commit()
            return account
        if account.stripe_subscription_id:
            account.stripe_subscription_id = None
            account.current_period_end = None
            # Preserve plan_code and local entitlement status for modules/credits.
            self._session.commit()
        return account

    def get_account(self, company_id: UUID) -> BillingAccount:
        account = self._session.scalar(select(BillingAccount).where(
            BillingAccount.company_id == company_id,
        ))
        if account is None:
            account = BillingAccount(company_id=company_id, plan_code="base", status="inactive")
            self._session.add(account)
            self._session.flush()
        elif account.plan_code == "demo":
            self._retain_acquired_credits_on_plan_change(account, "base")
            account.plan_code = "base"
            if account.company and account.company.subscription_plan == "demo":
                account.company.subscription_plan = "base"
            self._session.commit()
        return account

    def _adopt_verified_master_price(self, account: BillingAccount, subscription: dict[str, Any]) -> None:
        # Adoption is based on the recognized immutable Stripe price, never the UI.
        items = (subscription.get("items") or {}).get("data") or []
        prices = [item.get("price") or {} for item in items
                  if self._settings.stripe_plan_code(str((item.get("price") or {}).get("id") or ""))]
        if len(prices) != 1:
            return
        price = prices[0]
        if self._settings.stripe_master_plan_code(str(price.get("id") or "")):
            if account.price_schedule != CATALOG_VERSION:
                account.price_schedule = CATALOG_VERSION
                account.acquired_monthly_ai_credits = None
        interval = (price.get("recurring") or {}).get("interval")
        amount = price.get("unit_amount")
        currency = price.get("currency")
        if interval in {"month", "year"}:
            notes = dict(account.trial_notifications_json or {})
            notes["verified_billing_interval"] = interval
            if isinstance(amount, int) and amount >= 0 and isinstance(currency, str):
                notes["verified_billing_amount_cents"] = amount
                notes["verified_billing_currency"] = currency.upper()
            else:
                notes.pop("verified_billing_amount_cents", None)
                notes.pop("verified_billing_currency", None)
            account.trial_notifications_json = notes

    def _retain_acquired_credits_on_plan_change(self, account: BillingAccount, new_plan: str) -> None:
        """A plan change adopts the new catalog allowance. The same plan keeps acquired credits."""

        if account.plan_code == new_plan or account.acquired_monthly_ai_credits is None:
            return
        try:
            account.acquired_monthly_ai_credits = get_plan(new_plan).monthly_ai_credits
        except ValueError:
            account.acquired_monthly_ai_credits = None

    def create_checkout(
        self, company: Company, plan_code: str, interval: str = "month", *,
        consents: CheckoutConsents | None = None, actor_user_id: UUID | None = None,
    ) -> str:
        plan = get_plan(plan_code)
        if plan.requires_sales_contact:
            raise BillingOperationError(f"{plan.name} nécessite un contact commercial")

        # Verrou anti-double-abonnement : verrouillage transactionnel de la ligne account
        account = self._session.scalar(
            select(BillingAccount)
            .where(BillingAccount.company_id == company.id)
            .with_for_update()
        )
        if account is None:
            account = self.get_account(company.id)

        if account.price_schedule != CATALOG_VERSION and not self._settings.stripe_master_plan_prices and plan_for_account(plan_code, "current").requires_sales_contact:
            raise BillingOperationError(f"{plan.name} nécessite un contact commercial")
        card_first_pending = self._card_first_pending(account)
        if card_first_pending:
            if not self._sandbox_test_stripe():
                raise BillingConfigurationError("Card-first trial checkout is restricted to Stripe Test Sandbox")
            if consents is None or actor_user_id is None:
                raise BillingOperationError("Explicit checkout consents are required")
            original_interval = (account.trial_notifications_json or {}).get("card_first_interval")
            if plan.code.value != account.plan_code or interval != original_interval:
                raise BillingOperationError("Finish or cancel the original trial selection before changing plans")
        if self._sandbox_test_stripe():
            account = self._reconcile_sandbox_customer(account, company)
            remote = None
            if account.stripe_customer_id:
                remote = self.provider.get_active_subscription(account.stripe_customer_id)
            if remote:
                if self._apply_remote_subscription(account, remote):
                    self._session.commit()
                raise BillingOperationError(
                    "Un abonnement test existe déjà sur ce client Stripe. "
                    "Utilisez le portail Stripe pour le gérer sans créer de doublon."
                )
            if not account.stripe_customer_id:
                account.stripe_customer_id = self.provider.create_customer(
                    company.email, company.name, str(company.id),
                )
                self._session.commit()
            master = account.price_schedule == CATALOG_VERSION
            price_id = self._required_price(plan.code, self._master_currency(account) if master else company.currency_code, interval=interval, master=master)
            window_bucket = int(time.time() // 300)
            idempotency_key = (
                f"card_first_{company.id}_{price_id}" if card_first_pending
                else f"checkout_{company.id}_{price_id}_{window_bucket}"
            )
            if card_first_pending:
                if consents is None or actor_user_id is None:
                    raise BillingOperationError("Explicit checkout consents are required")
                from backend.app.models.audit_log import AuditLogEntry
                self._session.add(AuditLogEntry(
                    actor_user_id=actor_user_id, company_id=company.id,
                    action="billing.checkout_consents_recorded",
                    target_type="billing_account", target_id=str(account.id),
                    safe_metadata={
                        **consents.model_dump(),
                        "plan_code": account.plan_code, "interval": interval,
                        "currency": self._master_currency(account) if master else company.currency_code, "country": company.country,
                        "terms_path": "/terms", "privacy_path": "/privacy",
                        "price_id": price_id,
                    },
                ))
                # Commit the evidence before redirecting to an external provider.
                # These consents never authorize paid continuation or marketing delivery.
                self._session.commit()
                return self.provider.create_card_first_setup(
                    account.stripe_customer_id, price_id, str(company.id),
                    f"{self._settings.frontend_url.rstrip('/')}/onboarding/checkout?checkout=success",
                    f"{self._settings.frontend_url.rstrip('/')}/onboarding/checkout?checkout=cancelled",
                    idempotency_key=f"{idempotency_key}_{window_bucket}", interval=interval,
                )
            return self.provider.create_checkout(
                account.stripe_customer_id,
                price_id,
                str(company.id),
                f"{self._settings.frontend_url.rstrip('/')}/onboarding/checkout?checkout=success" if card_first_pending else f"{self._settings.frontend_url.rstrip('/')}/billing?checkout=success",
                f"{self._settings.frontend_url.rstrip('/')}/onboarding/checkout?checkout=cancelled" if card_first_pending else f"{self._settings.frontend_url.rstrip('/')}/pricing?checkout=cancelled",
                idempotency_key=idempotency_key,
                trial_days=7 if account.trial_started_at is None else None,
                interval=interval,
            )

        # 1. Vérification locale immédiate : abonnement déjà lié et actif
        if account.stripe_subscription_id and account.status not in {"canceled", "incomplete_expired"}:
            raise BillingOperationError("Un abonnement existe déjà; utilisez le portail client pour le gérer")

        # 2. Protection locale : forfait Professional déjà actif
        if account.plan_code == "professional" and account.status in {"active", "trialing"}:
            raise BillingOperationError(
                "Votre compte bénéficie déjà d'un forfait Professional actif. "
                "Utilisez le portail Stripe pour gérer vos modalités de paiement sans créer de second abonnement."
            )

        # 3. Protection distante : vérification sur Stripe avant tout nouveau checkout
        if account.stripe_customer_id:
            remote_sub = self.provider.get_active_subscription(account.stripe_customer_id)
            if remote_sub:
                applied = self._apply_remote_subscription(account, remote_sub)
                if applied:
                    self._session.commit()
                linked_id = account.stripe_subscription_id or ""
                raise BillingOperationError(
                    f"Un abonnement actif ({linked_id}) existe déjà sur votre compte Stripe. "
                    "Votre compte a été synchronisé. Utilisez le portail Stripe pour le gérer sans créer de doublon."
                )

        if not account.stripe_customer_id:
            account.stripe_customer_id = self.provider.create_customer(
                company.email,
                company.name,
                str(company.id),
            )
            self._session.commit()

        master = account.price_schedule == CATALOG_VERSION
        price_id = self._required_price(plan.code, self._master_currency(account) if master else company.currency_code, interval=interval, master=master)
        window_bucket = int(time.time() // 300)
        idempotency_key = f"checkout_{company.id}_{price_id}_{window_bucket}"
        return self.provider.create_checkout(
            account.stripe_customer_id,
            price_id,
            str(company.id),
            f"{self._settings.frontend_url.rstrip('/')}/billing?checkout=success",
            f"{self._settings.frontend_url.rstrip('/')}/pricing?checkout=cancelled",
            idempotency_key=idempotency_key,
            trial_days=7 if self._sandbox_test_stripe() and account.trial_started_at is None else None,
            interval=interval,
        )

    def change_plan(self, company_id: UUID, plan_code: str) -> BillingAccount:
        plan = get_plan(plan_code)
        if plan.requires_sales_contact:
            raise BillingOperationError(f"{plan.name} nécessite un contact commercial")
        account = self.get_account(company_id)
        if not self._settings.stripe_master_plan_prices and plan_for_account(plan_code, "current").requires_sales_contact:
            raise BillingOperationError(f"{plan.name} nécessite un contact commercial")
        if not account.stripe_subscription_id or not account.stripe_customer_id:
            raise BillingOperationError("Aucun abonnement Stripe actif")
        # Resolve the current billing period from Stripe, not an implicit monthly default.
        # A subscription may contain add-ons before the core plan item.
        remote = self.provider.get_active_subscription(account.stripe_customer_id)
        if (not remote or str(remote.get("id")) != account.stripe_subscription_id
                or str(remote.get("customer")) != account.stripe_customer_id):
            raise BillingOperationError("Abonnement Stripe incompatible avec le tenant")
        core_items = [
            item for item in (remote.get("items") or {}).get("data", [])
            if self._settings.stripe_plan_code(str((item.get("price") or {}).get("id") or ""))
        ]
        if len(core_items) != 1:
            raise BillingConfigurationError("Exactly one known Avenqo core plan is required")
        current_price = core_items[0]["price"]
        interval = (current_price.get("recurring") or {}).get("interval")
        if interval not in {"month", "year"}:
            raise BillingConfigurationError("Stripe subscription billing interval is unknown")
        # Re-selecting the same plan must not reprice a grandfathered subscription.
        if self._settings.stripe_plan_code(str(current_price["id"])) == plan.code.value:
            return account
        master = bool(self._settings.stripe_master_plan_prices)
        target_price_id = self._required_price(plan.code, self._master_currency(account) if master else account.company.currency_code, interval=interval, master=master)
        if target_price_id != current_price["id"]:
            self.provider.change_subscription(
                account.stripe_subscription_id, target_price_id,
                current_price_id=str(current_price["id"]),
            )
        return account

    @staticmethod
    def _is_local_trial(account: BillingAccount) -> bool:
        # An unlinked paid entitlement is not proof that Stripe has stopped
        # charging. Only a genuinely local trial can be changed locally.
        return (
            str(account.status or "").lower() == "trialing"
            and account.trial_started_at is not None
            and not account.stripe_customer_id
            and not account.stripe_test_customer_id
            and not account.stripe_test_subscription_id
        )

    def cancel(self, company_id: UUID, *, actor_user_id: UUID | None = None) -> BillingAccount:
        account = self.get_account(company_id)
        if account.stripe_subscription_id:
            self.provider.cancel_subscription(account.stripe_subscription_id)
        elif not self._is_local_trial(account):
            raise BillingOperationError("Aucun abonnement Stripe actif")
        account.cancel_at_period_end = True
        from backend.app.models.audit_log import AuditLogEntry
        self._session.add(AuditLogEntry(
            actor_user_id=actor_user_id,
            company_id=company_id,
            action="billing.auto_renew_disabled",
            target_type="billing_account",
            target_id=str(account.id),
            safe_metadata={
                "plan_code": account.plan_code,
                "stripe_synced": bool(account.stripe_subscription_id),
                "current_period_end": account.current_period_end.isoformat() if account.current_period_end else None,
            },
        ))
        self._session.commit()
        try:
            from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

            dispatch_admin_commercial_notification(
                self._session,
                self._settings,
                self._notifier,
                event_type="subscription_cancellation_scheduled",
                event_key=f"sub_cancel_sched:{account.id}:{account.current_period_end.date().isoformat() if account.current_period_end else 'now'}",
                category="subscription",
                priority="commercial",
                title=f"Résiliation programmée — {account.company.name}",
                summary="Le client a désactivé le renouvellement automatique de son abonnement.",
                company_id=company_id,
                company_name=account.company.name,
                details=(
                    ("Forfait", str(account.plan_code)),
                    ("Fin effective", account.current_period_end.date().isoformat() if account.current_period_end else "Fin de période"),
                ),
                safe_metadata={"plan": str(account.plan_code), "status": str(account.status)},
                commit=True,
            )
        except Exception:
            logger.warning("Admin cancel-scheduled notice skipped company_id=%s", company_id)
        return account

    def reactivate(self, company_id: UUID, *, actor_user_id: UUID | None = None) -> BillingAccount:
        account = self.get_account(company_id)
        status_norm = str(account.status or "").lower()
        if status_norm not in {"active", "trialing"}:
            raise BillingOperationError("L'abonnement ne peut pas être réactivé dans son état actuel.")
        if not account.cancel_at_period_end:
            return account
        if account.current_period_end is not None:
            period_end = account.current_period_end
            if period_end.tzinfo is None:
                period_end = period_end.replace(tzinfo=timezone.utc)
            if period_end <= datetime.now(timezone.utc):
                raise BillingOperationError("La période payée est déjà expirée.")
        if account.stripe_subscription_id:
            self.provider.reactivate_subscription(account.stripe_subscription_id)
        elif not self._is_local_trial(account):
            raise BillingOperationError("Aucun abonnement Stripe actif")
        account.cancel_at_period_end = False
        from backend.app.models.audit_log import AuditLogEntry
        self._session.add(AuditLogEntry(
            actor_user_id=actor_user_id,
            company_id=company_id,
            action="billing.auto_renew_reactivated",
            target_type="billing_account",
            target_id=str(account.id),
            safe_metadata={
                "plan_code": account.plan_code,
                "stripe_synced": bool(account.stripe_subscription_id),
                "current_period_end": account.current_period_end.isoformat() if account.current_period_end else None,
            },
        ))
        self._session.commit()
        try:
            from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

            dispatch_admin_commercial_notification(
                self._session,
                self._settings,
                self._notifier,
                event_type="subscription_reactivated",
                event_key=f"sub_reactivated:{account.id}:{datetime.now(timezone.utc).strftime('%Y-%m-%d')}",
                category="subscription",
                priority="commercial",
                title=f"Abonnement réactivé — {account.company.name}",
                summary="Le client a réactivé le renouvellement automatique avant expiration.",
                company_id=company_id,
                company_name=account.company.name,
                details=(
                    ("Forfait", str(account.plan_code)),
                    ("Prochain renouvellement", account.current_period_end.date().isoformat() if account.current_period_end else "N/A"),
                ),
                callout_tone="success",
                safe_metadata={"plan": str(account.plan_code), "status": str(account.status)},
                commit=True,
            )
        except Exception:
            logger.warning("Admin reactivation notice skipped company_id=%s", company_id)
        return account

    def create_portal(self, company: Company) -> str:
        """Checkout when no real Stripe subscription; Customer Portal when one exists."""
        account = self.get_account(company.id)
        if self._sandbox_test_stripe():
            account = self.refresh_stripe_payment_evidence(company)
            remote = None
            if account.stripe_customer_id:
                try:
                    remote = self.provider.get_active_subscription(account.stripe_customer_id)
                except StripeCustomerNotFoundError:
                    remote = None
            if remote is None:
                if self._sandbox_saas_accepted(company):
                    return self.create_checkout(
                        company,
                        account.plan_code or company.subscription_plan or "professional",
                    )
                raise BillingOperationError(
                    "Les accords SaaS requis doivent être acceptés avant le paiement test. "
                    "Ouvrez Paramètres → Contrats, puis réessayez Gérer l'abonnement."
                )
            customer_id = account.stripe_customer_id
            if not customer_id:
                raise BillingOperationError("Compte client Stripe introuvable")
            return_url = f"{self._settings.frontend_url.rstrip('/')}/billing"
            return self.provider.create_portal(customer_id, return_url)
        if not account.stripe_customer_id:
            account.stripe_customer_id = self.provider.create_customer(
                company.email,
                company.name,
                str(company.id),
            )
            self._session.commit()
        if not account.stripe_subscription_id and account.stripe_customer_id:
            try:
                remote_sub = self.provider.get_active_subscription(account.stripe_customer_id)
                if remote_sub and self._apply_remote_subscription(account, remote_sub):
                    self._session.commit()
            except Exception as e:
                logger.warning("Impossible de synchroniser l'abonnement distant à l'ouverture du portail: %s", e)

        return_url = f"{self._settings.frontend_url.rstrip('/')}/billing"
        customer_id = account.stripe_customer_id
        if not customer_id:
            raise BillingOperationError("Compte client Stripe introuvable")
        try:
            return self.provider.create_portal(customer_id, return_url)
        except StripeCustomerNotFoundError:
            if not self._sandbox_test_stripe():
                raise
            account = self._reconcile_sandbox_customer(account, company)
            reconciled_customer_id = account.stripe_customer_id
            if not reconciled_customer_id:
                raise BillingOperationError("Compte client Stripe introuvable")
            return self.provider.create_portal(reconciled_customer_id, return_url)

    def list_invoices(self, company_id: UUID) -> list[BillingInvoice]:
        return list(self._session.scalars(
            select(BillingInvoice)
            .where(
                BillingInvoice.company_id == company_id,
                BillingInvoice.stripe_invoice_id.not_like("in_seed_%"),
            )
            .order_by(BillingInvoice.issued_at.desc())
        ))

    def list_credit_packs(
        self,
        company_id: UUID,
        fallback_plan_code: str,
    ) -> list[dict[str, Any]]:
        live_blocked = self._credit_packs_live_blocked()
        offers = list(
            self._session.scalars(
                select(AICreditPackOffer)
                .order_by(AICreditPackOffer.credits)
            )
        )
        if offers:
            # An existing catalog is authoritative, even while all offers are disabled.
            # Never fall back to purchasable legacy packs in that case.
            visible_offers = [offer for offer in offers if offer.enabled] or offers
            return self._unique_credit_packs([{
                "code": offer.code, "name": offer.name, "credits": offer.credits,
                "price_usd": offer.price_cents / 100, "price_cad": offer.price_cents / 100,
                "price_cents": offer.price_cents, "currency": "CAD",
                "enabled": False if live_blocked else offer.enabled,
                "tax_exclusive": True,
            } for offer in visible_offers])
        # Existing test installations and delayed checkouts retain their legacy terms.
        account = self._session.scalar(select(BillingAccount).where(BillingAccount.company_id == company_id))
        plan_code = account.plan_code if account is not None else fallback_plan_code
        return self._unique_credit_packs([{
            "code": pack.code, "credits": pack.credits, "price_usd": pack.price_usd,
            "price_cad": pack.price_cad, "price_cents": int(round(float(pack.price_cad) * 100)), "currency": "CAD",
            **({"enabled": False} if live_blocked else {}),
        } for pack in AI_CREDIT_PACKS if pack.code.startswith("credits_")
            and pack.plan_code.value == ("base" if plan_code == "demo" else plan_code)])

    @staticmethod
    def _unique_credit_packs(packs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        unique: dict[int, dict[str, Any]] = {}
        for pack in packs:
            credits = int(pack.get("credits") or 0)
            price_cents = int(pack.get("price_cents") or 0)
            if credits <= 0 or price_cents <= 0:
                continue
            existing = unique.get(credits)
            code = str(pack.get("code") or "")
            prefer_canonical = existing is None or (
                code.startswith("credits_")
                and not str(existing.get("code") or "").startswith("credits_")
            ) or (
                pack.get("enabled") is not False and existing.get("enabled") is False
            )
            if prefer_canonical:
                unique[credits] = pack
        return [unique[key] for key in sorted(unique)]

    def get_credit_balance(self, company_id: UUID, fallback_plan_code: str) -> dict[str, Any]:
        account = self._session.scalar(
            select(BillingAccount).where(BillingAccount.company_id == company_id)
        )
        plan_code = account.plan_code if account is not None else fallback_plan_code
        balance = self._usage_service.get_credit_balance(company_id, plan_code)
        period_start = datetime.strptime(
            str(balance["billing_period"]),
            "%Y-%m",
        ).replace(tzinfo=timezone.utc)
        period_end = period_start.replace(
            year=period_start.year + (period_start.month == 12),
            month=1 if period_start.month == 12 else period_start.month + 1,
        )
        return {
            **balance,
            "billing_period_start": period_start,
            "billing_period_end": period_end,
            "monthly_allocation": balance["monthly_included"],
            "purchased_total_available": balance["purchased_remaining"],
            "total_available": balance.get("available_credits", balance["total_remaining"]),
        }

    def create_credit_checkout(self, company: Company, pack_code: str) -> str:
        if self._credit_packs_live_blocked():
            raise BillingOperationError(
                "Les packs de crédits IA restent exclusivement commercialisables en Stripe TEST "
                "jusqu'à validation explicite de leur rentabilité et fiscalité."
            )
        account = self.get_account(company.id)
        if account.status not in {"active", "trialing"}:
            raise BillingOperationError("Un abonnement Avenqo actif est requis")
        pack = self._credit_pack(pack_code)
        offer = self._session.get(AICreditPackOffer, pack_code)
        if offer is not None and not offer.enabled:
            raise BillingOperationError("Pack en attente de validation commerciale")
        if offer is None and self._session.scalar(select(AICreditPackOffer.code).limit(1)):
            raise BillingOperationError("Ce pack a été remplacé ; consultez le catalogue actuel")
        if offer is None and pack.plan_code.value != account.plan_code:
            raise BillingOperationError("Pack de crédits indisponible pour cette offre")
        if not account.stripe_customer_id:
            raise BillingOperationError("Client Stripe introuvable pour cet abonnement")
        purchase = AICreditPurchase(
            id=uuid4(),
            company_id=company.id,
            stripe_customer_id=account.stripe_customer_id,
            pack_code=pack.code,
            offer_snapshot={"name": offer.name, "credits": offer.credits, "price_cents": offer.price_cents} if offer else {},
            plan_code=account.plan_code,
            price_usd_cents=int(pack.price_usd * 100),
            status="creating",
        )
        self._session.add(purchase)
        self._session.commit()
        metadata = {
            "avenqo_kind": "ai_credit_pack",
            "avenqo_company_id": str(company.id),
            "avenqo_credit_purchase_id": str(purchase.id),
            "avenqo_credit_pack": pack.code,
            "avenqo_plan_code": account.plan_code,
            "avenqo_credits": str(pack.credits),
            **({"avenqo_pack_name": offer.name, "avenqo_price_cents": str(offer.price_cents)} if offer else {}),
        }
        try:
            checkout = self.provider.create_credit_checkout(
                account.stripe_customer_id,
                "" if offer else self._required_credit_price(pack.code),
                metadata,
                f"{self._settings.frontend_url.rstrip('/')}/billing?credits=success",
                f"{self._settings.frontend_url.rstrip('/')}/billing?credits=cancelled",
            )
        except Exception:
            purchase.status = "checkout_failed"
            self._session.commit()
            raise
        purchase.stripe_checkout_session_id = checkout.id
        if purchase.status == "creating":
            purchase.status = "pending"
        self._session.commit()
        return checkout.url

    def process_webhook(self, payload: bytes, signature: str) -> bool:
        if not self._settings.stripe_webhook_secret:
            raise BillingConfigurationError("STRIPE_WEBHOOK_SECRET n'est pas configuré")
        event = self.provider.construct_event(
            payload,
            signature,
            self._settings.stripe_webhook_secret,
        )
        if not isinstance(event, dict):
            event = self._resource_dict(event)
        event_id = str(event["id"])
        event_type = str(event["type"])
        self._session.add(StripeWebhookEvent(
            stripe_event_id=event_id,
            event_type=event_type,
            processed_at=datetime.now(timezone.utc),
        ))
        try:
            self._session.flush()
        except IntegrityError:
            self._session.rollback()
            return False

        data = event["data"]["object"]
        if hasattr(data, "to_dict_recursive"):
            data = data.to_dict_recursive()
        elif hasattr(data, "to_dict"):
            data = data.to_dict()
        if isinstance(data, dict) and isinstance(event.get("livemode"), bool):
            data["livemode"] = event["livemode"]
        if (
            event_type in {"checkout.session.completed", "checkout.session.async_payment_succeeded"}
            and isinstance(data, dict)
            and isinstance(event.get("created"), (int, float))
        ):
            data.setdefault("_avenqo_event_created", event["created"])
        if self._is_provider_only_qa_event(event_type, event, data):
            # Signed Stripe TEST certification events intentionally have no tenant.
            # Record the event id for idempotency without changing billing or sending mail.
            logger.info("Stripe provider-only QA event acknowledged: %s (%s)", event_id, event_type)
            self._session.commit()
            return True
        if event_type.startswith("customer.subscription."):
            self._sync_subscription(data, event_type=event_type, event_id=event_id)
        elif event_type.startswith("invoice."):
            self._sync_invoice(data, event_type=event_type, event_id=event_id)
        elif event_type in {
            "checkout.session.completed",
            "checkout.session.async_payment_succeeded",
        }:
            if str(data.get("mode") or "") == "subscription":
                self._sync_subscription_checkout(data)
            elif str(data.get("mode") or "") == "setup":
                self._sync_card_first_setup(data)
            else:
                self._fulfill_credit_checkout(
                    data,
                    payment_confirmed=event_type == "checkout.session.async_payment_succeeded",
                )
        elif event_type in {
            "checkout.session.async_payment_failed",
            "checkout.session.expired",
        }:
            self._mark_credit_checkout_failed(data)
        elif event_type == "charge.refunded":
            self._refund_credit_purchase(data)
        # Disabling new sales must not discard payments or suspension events for
        # existing orders. Provider purchases remain gated in the worker.
        from backend.app.services.voice_provisioning_service import VoiceProvisioningService
        from backend.app.services.voice_billing_gateway import VoiceBillingGateway
        from backend.app.voice.providers import TelnyxClient
        VoiceProvisioningService(self._session,self._settings,TelnyxClient(self._settings),VoiceBillingGateway(self._settings)).handle_verified_event(event)
        self._session.commit()
        return True

    def _is_provider_only_qa_event(
        self, event_type: str, event: dict[str, Any], data: Any,
    ) -> bool:
        """Only acknowledge explicitly tagged, unbound provider-only Sandbox tests."""
        if not self._sandbox_test_stripe() or event.get("livemode") is not False:
            return False
        if not isinstance(data, dict) or not (
            event_type.startswith("customer.subscription.") or event_type.startswith("invoice.")
        ):
            return False
        parent = data.get("parent") or {}
        details = parent.get("subscription_details") or {}
        legacy_details = data.get("subscription_details") or {}
        metadata_sources = [
            data.get("metadata") or {},
            details.get("metadata") or {},
            legacy_details.get("metadata") or {},
        ]
        if any(m.get("avenqo_company_id") for m in metadata_sources):
            return False
        if not any(m.get("avenqo_qa") == "provider-only" for m in metadata_sources):
            return False
        customer_id = str(data.get("customer") or "")
        if not customer_id:
            return False
        account = self._session.scalar(
            select(BillingAccount).where(BillingAccount.stripe_customer_id == customer_id)
        )
        return account is None

    def _fulfill_credit_checkout(
        self,
        checkout: dict[str, Any],
        *,
        payment_confirmed: bool = False,
    ) -> None:
        resolved = self._resolve_credit_purchase(checkout)
        if resolved is None:
            return
        purchase, pack = resolved
        if not payment_confirmed and checkout.get("payment_status") != "paid":
            if purchase.status in {"creating", "pending"}:
                purchase.status = "pending_payment"
            if isinstance(checkout.get("livemode"), bool):
                purchase.stripe_livemode = checkout["livemode"]
            return
        if isinstance(checkout.get("livemode"), bool):
            purchase.stripe_livemode = checkout["livemode"]
        if purchase.paid_at is None:
            purchase.paid_at = self._stripe_datetime(checkout.get("_avenqo_event_created"))
        if purchase.credits_granted > 0 or purchase.status == "refunded":
            return
        credits_to_grant = max(pack.credits - purchase.credits_reversed, 0)
        if credits_to_grant:
            self._usage_service.add_purchased_credits(
                purchase.company_id,
                credits_to_grant,
                idempotency_key=f"credit-purchase:{purchase.id}",
                reference_id=str(purchase.id),
                details={
                    "pack_code": purchase.pack_code,
                    "stripe_checkout_session_id": purchase.stripe_checkout_session_id,
                    "stripe_payment_intent_id": purchase.stripe_payment_intent_id,
                },
            )
            purchase.credits_granted = credits_to_grant
            purchase.credits_remaining = credits_to_grant
        purchase.status = "partially_refunded" if purchase.refunded_amount else "paid"
        if credits_to_grant > 0:
            try:
                from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

                comp = self._session.get(Company, purchase.company_id)
                cur = (purchase.currency or "cad").upper()
                dispatch_admin_commercial_notification(
                    self._session,
                    self._settings,
                    self._notifier,
                    event_type="credit_pack_purchased",
                    event_key=f"credit_pack:{purchase.id}",
                    category="payment",
                    priority="commercial",
                    title=f"Achat de crédits IA — {comp.name if comp else ''}",
                    summary=f"Pack {pack.code} ({credits_to_grant:,} crédits IA) payé et crédité.",
                    company_id=purchase.company_id,
                    company_name=comp.name if comp else None,
                    details=(
                        ("Pack", pack.code),
                        ("Crédits ajoutés", str(credits_to_grant)),
                        ("Montant payé", f"{int(purchase.amount_paid or 0) / 100:.2f} {cur}"),
                    ),
                    livemode=purchase.stripe_livemode,
                    safe_metadata={
                        "plan": str(purchase.plan_code),
                        "status": purchase.status,
                        "amount_cents": int(purchase.amount_paid or 0),
                        "currency": cur,
                        "reference": str(purchase.stripe_checkout_session_id or purchase.id),
                    },
                    commit=False,
                )
            except Exception:
                logger.warning("Admin credit-pack notice skipped purchase_id=%s", purchase.id)

    def _resolve_credit_purchase(
        self,
        checkout: dict[str, Any],
        *,
        require_payment_intent: bool = True,
    ) -> tuple[AICreditPurchase, AICreditPack] | None:
        metadata = checkout.get("metadata") or {}
        if metadata.get("avenqo_kind") != "ai_credit_pack":
            return None
        try:
            company_id = UUID(str(metadata["avenqo_company_id"]))
            pack_code = str(metadata["avenqo_credit_pack"])
        except (KeyError, TypeError, ValueError) as exc:
            raise BillingOperationError("Métadonnées du pack de crédits invalides") from exc
        apply_tenant_rls(self._session, company_id)
        account = self._session.scalar(
            select(BillingAccount).where(BillingAccount.company_id == company_id)
        )
        if account is None:
            raise BillingOperationError("Compte de facturation introuvable pour ce pack de crédits")
        if str(checkout.get("customer") or "") != account.stripe_customer_id:
            raise BillingOperationError("Client Stripe incompatible avec le tenant")
        pack = self._credit_pack(pack_code)
        if metadata.get("avenqo_credits") != str(pack.credits):
            raise BillingOperationError("Quantité du pack de crédits invalide")
        checkout_session_id = str(checkout.get("id") or "")
        payment_intent_id = str(checkout.get("payment_intent") or "")
        if not checkout_session_id:
            raise BillingOperationError("Session Checkout Stripe absente")
        if require_payment_intent and not payment_intent_id:
            raise BillingOperationError("PaymentIntent Stripe absent")
        amount_total = checkout.get("amount_total")
        currency = str(checkout.get("currency") or "").lower()
        if not currency or not isinstance(amount_total, int) or amount_total < 0:
            raise BillingOperationError("Résultat de paiement Stripe incomplet")

        purchase_id = metadata.get("avenqo_credit_purchase_id")
        purchase = None
        if purchase_id:
            try:
                purchase = self._session.get(AICreditPurchase, UUID(str(purchase_id)))
            except ValueError as exc:
                raise BillingOperationError("Référence d'achat de crédits invalide") from exc
            if purchase is None:
                raise BillingOperationError("Achat de crédits introuvable")
        by_session = self._session.scalar(select(AICreditPurchase).where(
            AICreditPurchase.stripe_checkout_session_id == checkout_session_id
        ))
        by_payment = (
            self._session.scalar(select(AICreditPurchase).where(
                AICreditPurchase.stripe_payment_intent_id == payment_intent_id
            ))
            if payment_intent_id
            else None
        )
        matched = {item.id for item in (purchase, by_session, by_payment) if item is not None}
        if len(matched) > 1:
            raise BillingOperationError("Références Stripe associées à des achats différents")
        purchase = purchase or by_session or by_payment
        if purchase is None:
            if self._session.get(AICreditPackOffer, pack_code) is not None:
                raise BillingOperationError("Achat serveur requis pour ce pack de crédits")
            if account.status not in {"active", "trialing"}:
                raise BillingOperationError("Abonnement Avenqo inactif pour ce pack de crédits")
            if metadata.get("avenqo_plan_code") != account.plan_code:
                raise BillingOperationError("Offre du pack de crédits incompatible")
            if self._session.get(AICreditPackOffer, pack_code) is None and pack.plan_code.value != account.plan_code:
                raise BillingOperationError("Pack de crédits incompatible avec l'abonnement")
            purchase = AICreditPurchase(
                company_id=company_id,
                stripe_customer_id=account.stripe_customer_id,
                stripe_checkout_session_id=checkout_session_id,
                stripe_payment_intent_id=payment_intent_id,
                pack_code=pack.code,
                plan_code=account.plan_code,
                price_usd_cents=pack.price_usd * 100,
                status="pending",
            )
            self._session.add(purchase)
            self._session.flush()

        if purchase.company_id != company_id or purchase.stripe_customer_id != account.stripe_customer_id:
            raise BillingOperationError("Achat de crédits incompatible avec le tenant")
        if purchase.pack_code != pack.code or purchase.plan_code != str(metadata.get("avenqo_plan_code")):
            raise BillingOperationError("Métadonnées incompatibles avec l'achat de crédits")
        if purchase.offer_snapshot:
            expected = purchase.offer_snapshot
            if (currency != "cad" or checkout.get("amount_subtotal") != expected["price_cents"]
                or metadata.get("avenqo_price_cents") != str(expected["price_cents"])
                or metadata.get("avenqo_credits") != str(expected["credits"])):
                raise BillingOperationError("Montant ou quantité incompatible avec l'offre achetée")
        if purchase.stripe_checkout_session_id not in {None, checkout_session_id} and by_payment is None:
            raise BillingOperationError("Session Checkout incompatible avec l'achat de crédits")
        if payment_intent_id and purchase.stripe_payment_intent_id not in {None, payment_intent_id}:
            raise BillingOperationError("PaymentIntent incompatible avec l'achat de crédits")
        purchase.stripe_checkout_session_id = purchase.stripe_checkout_session_id or checkout_session_id
        if payment_intent_id:
            purchase.stripe_payment_intent_id = purchase.stripe_payment_intent_id or payment_intent_id
        purchase.amount_paid = amount_total
        purchase.currency = currency
        return purchase, pack

    def _mark_credit_checkout_failed(self, checkout: dict[str, Any]) -> None:
        resolved = self._resolve_credit_purchase(checkout, require_payment_intent=False)
        if resolved is None:
            return
        purchase, _ = resolved
        if purchase.credits_granted == 0 and purchase.status != "refunded":
            purchase.status = "failed"

    def _refund_credit_purchase(self, charge: dict[str, Any]) -> None:
        payment_intent_id = str(charge.get("payment_intent") or "")
        metadata = charge.get("metadata") or {}
        purchase = self._session.scalar(select(AICreditPurchase).where(
            AICreditPurchase.stripe_payment_intent_id == payment_intent_id
        )) if payment_intent_id else None
        if purchase is None and metadata.get("avenqo_credit_purchase_id"):
            try:
                purchase = self._session.get(
                    AICreditPurchase,
                    UUID(str(metadata["avenqo_credit_purchase_id"])),
                )
            except ValueError as exc:
                raise BillingOperationError("Référence de remboursement invalide") from exc
        if purchase is None:
            if (
                metadata.get("avenqo_kind") == "ai_credit_pack"
                or metadata.get("avenqo_credit_purchase_id")
            ):
                raise BillingOperationError("Achat de crédits introuvable pour le remboursement")
            # Also notify Super Admin for subscription/general Stripe charge refunds.
            charge_id = str(charge.get("id") or "")
            charge_customer = str(charge.get("customer") or "")
            ref_amt = int(charge.get("amount_refunded") or 0)
            tot_amt = int(charge.get("amount") or 0)
            ref_cur = str(charge.get("currency") or "cad").upper()
            if charge_id and ref_amt > 0 and charge_customer:
                acct = self._session.scalar(select(BillingAccount).where(BillingAccount.stripe_customer_id == charge_customer))
                if acct is not None:
                    try:
                        from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

                        is_full = tot_amt > 0 and ref_amt >= tot_amt
                        label = "Remboursement total" if is_full else "Remboursement partiel"
                        dispatch_admin_commercial_notification(
                            self._session,
                            self._settings,
                            self._notifier,
                            event_type="refund_issued",
                            event_key=f"refund:{charge_id}:{ref_amt}",
                            category="payment",
                            priority="commercial",
                            title=f"{label} — {acct.company.name}",
                            summary=f"{label} confirmé sur Stripe ({ref_amt / 100:.2f} {ref_cur}).",
                            company_id=acct.company_id,
                            company_name=acct.company.name,
                            details=(
                                ("Type", label),
                                ("Montant remboursé", f"{ref_amt / 100:.2f} {ref_cur}"),
                                ("Montant initial", f"{tot_amt / 100:.2f} {ref_cur}"),
                                ("Référence", charge_id),
                            ),
                            callout_tone="warning",
                            livemode=charge.get("livemode") if isinstance(charge.get("livemode"), bool) else None,
                            safe_metadata={
                                "plan": str(acct.plan_code),
                                "status": "refunded" if is_full else "partially_refunded",
                                "amount_cents": ref_amt,
                                "currency": ref_cur,
                                "reference": charge_id,
                            },
                            commit=False,
                        )
                    except Exception:
                        logger.warning("Admin refund notice skipped charge_id=%s", charge_id)
            return
        if payment_intent_id:
            if purchase.stripe_payment_intent_id not in {None, payment_intent_id}:
                raise BillingOperationError("PaymentIntent incompatible avec le remboursement")
            purchase.stripe_payment_intent_id = payment_intent_id
        charge_customer = str(charge.get("customer") or "")
        if charge_customer and charge_customer != purchase.stripe_customer_id:
            raise BillingOperationError("Client Stripe incompatible avec le remboursement")

        amount_paid = purchase.amount_paid or int(charge.get("amount") or 0)
        refunded_amount = int(charge.get("amount_refunded") or 0)
        if amount_paid <= 0 or refunded_amount < 0 or refunded_amount > amount_paid:
            raise BillingOperationError("Montant de remboursement Stripe invalide")
        currency = str(charge.get("currency") or purchase.currency or "").lower()
        if not currency or (purchase.currency and purchase.currency != currency):
            raise BillingOperationError("Devise de remboursement Stripe incompatible")
        purchase.amount_paid = amount_paid
        purchase.currency = currency

        pack = self._credit_pack(purchase.pack_code)
        target_reversal = int(
            (Decimal(pack.credits) * Decimal(refunded_amount) / Decimal(amount_paid)).to_integral_value(
                rounding=ROUND_CEILING
            )
        )
        handled_reversal = purchase.credits_reversed + purchase.refund_shortfall_credits
        incremental_reversal = max(target_reversal - handled_reversal, 0)
        if incremental_reversal and purchase.credits_granted == 0:
            purchase.credits_reversed += incremental_reversal
            self._usage_service.record_credit_event(
                purchase.company_id,
                idempotency_key=f"credit-refund:{purchase.id}:{refunded_amount}",
                transaction_type="purchase_refund_withheld",
                reference_id=str(purchase.id),
                details={"credits": incremental_reversal, "amount_refunded": refunded_amount},
            )
        elif incremental_reversal:
            reversible = min(
                incremental_reversal,
                max(purchase.credits_remaining - purchase.credits_reserved, 0),
            )
            reversed_credits = self._usage_service.reverse_purchased_credits(
                purchase.company_id,
                reversible,
                idempotency_key=f"credit-refund:{purchase.id}:{refunded_amount}",
                reference_id=str(purchase.id),
                details={"credits_requested": incremental_reversal, "amount_refunded": refunded_amount},
            )
            purchase.credits_remaining -= reversed_credits
            purchase.credits_reversed += reversed_credits
            purchase.refund_shortfall_credits += incremental_reversal - reversed_credits
        purchase.refunded_amount = max(purchase.refunded_amount, refunded_amount)
        purchase.review_required = purchase.refund_shortfall_credits > 0
        if purchase.review_required:
            purchase.status = "refund_review"
        elif purchase.refunded_amount == amount_paid:
            purchase.status = "refunded"
        else:
            purchase.status = "partially_refunded"

    def _credit_pack(self, code: str) -> AICreditPack:
        offer = self._session.get(AICreditPackOffer, code)
        if offer is not None:
            return AICreditPack(code, PlanCode.BASE, offer.credits, Decimal(offer.price_cents) / 100, Decimal(offer.price_cents) / 100)
        try:
            return get_ai_credit_pack(code)
        except ValueError as exc:
            raise BillingOperationError("Pack de crédits inconnu") from exc

    def _sync_card_first_setup(self, checkout: dict[str, Any]) -> None:
        """Signed Setup Checkout event, tenant-bound; never create a renewing trial."""
        metadata = checkout.get("metadata") or {}
        if metadata.get("avenqo_card_first") != "1":
            return
        if (
            not self._sandbox_test_stripe() or checkout.get("livemode") is not False
            or checkout.get("status") != "complete"
            or checkout.get("payment_status") != "no_payment_required"
            or not checkout.get("setup_intent") or not checkout.get("customer")
        ):
            raise BillingOperationError("Card-first setup is not a completed Stripe Test setup")
        company_id = self._resolve_stripe_company_id(
            metadata_company_id=metadata.get("avenqo_company_id"),
            customer_id=str(checkout["customer"]),
            missing_message="Tenant introuvable pour le setup Stripe",
        )
        account = self._session.scalar(
            select(BillingAccount).where(BillingAccount.company_id == company_id).with_for_update()
        )
        if account is None or not self._card_first_pending(account):
            return
        customer_id = account.stripe_customer_id
        if not customer_id or customer_id != checkout["customer"]:
            raise BillingOperationError("Setup customer does not match the trial account")
        interval = (account.trial_notifications_json or {}).get("card_first_interval")
        if interval not in {"month", "year"}:
            raise BillingOperationError("Invalid trial billing period")
        master = account.price_schedule == CATALOG_VERSION
        price_id = self._required_price(PlanCode(account.plan_code), self._master_currency(account) if master else account.company.currency_code, interval=interval, master=master)
        if metadata.get("avenqo_price_id") != price_id:
            raise BillingOperationError("Setup price does not match the selected trial")
        remote = self.provider.get_active_subscription(customer_id)
        if remote is None:
            # Never recreate from a stale event after Stripe's idempotency retention.
            event_created = checkout.get("_avenqo_event_created")
            if not isinstance(event_created, (int, float)) or not 0 <= time.time() - event_created < 23 * 3600:
                raise BillingOperationError("Expired setup event requires a fresh checkout")
            remote = self.provider.create_cancelled_by_default_trial(
                customer_id, price_id, str(company_id), str(checkout["setup_intent"]),
                idempotency_key=f"card_first_trial_{company_id}", interval=interval,
            )
        if not self._apply_remote_subscription(account, remote):
            raise BillingOperationError("Stripe did not confirm the matching non-renewing trial")
        # Persist masked trial-specific payment method reference for safe detach on decline/expiry (zero PAN/CVC).
        setup_pm_summary: dict[str, Any] | None = None
        pm_lookup = getattr(self.provider, "get_setup_intent_payment_method", None)
        if callable(pm_lookup):
            try:
                raw_summary = pm_lookup(str(checkout["setup_intent"]))
                setup_pm_summary = raw_summary if isinstance(raw_summary, dict) else None
            except Exception:
                setup_pm_summary = None
        notifs = dict(account.trial_notifications_json or {})
        if setup_pm_summary and setup_pm_summary.get("payment_method_id"):
            notifs["trial_setup_payment_method_id"] = str(setup_pm_summary["payment_method_id"])
            notifs["trial_pm_brand"] = str(setup_pm_summary.get("brand") or "card")
            notifs["trial_pm_last4"] = str(setup_pm_summary.get("last4") or "")
            notifs["trial_pm_configured_at"] = datetime.now(timezone.utc).isoformat()
            account.trial_notifications_json = notifs
        try:
            from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

            dispatch_admin_commercial_notification(
                self._session,
                self._settings,
                self._notifier,
                event_type="payment_method_configured",
                event_key=f"pm_configured:{account.id}:{checkout['setup_intent']}",
                category="payment",
                priority="commercial",
                title=f"Moyen de paiement configuré — {account.company.name}",
                summary="Configuration sécurisée complétée via Stripe SetupIntent (0,00 $ prélevé).",
                company_id=company_id,
                company_name=account.company.name,
                details=(
                    ("Forfait sélectionné", str(account.plan_code)),
                    ("Méthode", str((setup_pm_summary or {}).get("brand") or "Carte")),
                    ("Terminaison", f"•••• {(setup_pm_summary or {}).get('last4') or '****'}"),
                    ("Montant prélevé", "0,00 $ (essai 7 jours sans prélèvement automatique)"),
                ),
                callout_title="Aucune donnée bancaire sensible stockée",
                callout_body="Seule la référence Stripe sécurisée est conservée. Aucun prélèvement automatique sans confirmation explicite.",
                callout_tone="info",
                livemode=False,
                safe_metadata={"plan": str(account.plan_code), "status": str(account.status), "has_pm": True},
                commit=False,
            )
        except Exception:
            logger.warning("Admin payment_method_configured notice skipped company_id=%s", company_id)
        self._record_subscription_notification(
            company_id=company_id, subscription_id=account.stripe_subscription_id or "",
            status=account.status, plan_code=account.plan_code,
        )

    def _sync_subscription_checkout(self, checkout: dict[str, Any]) -> None:
        """Reconcile a completed subscription checkout if subscription/invoice webhooks are delayed or missing."""
        payment_status = str(checkout.get("payment_status") or "")
        if payment_status not in {"paid", "no_payment_required"}:
            return
        company_id = self._resolve_stripe_company_id(
            metadata_company_id=(checkout.get("metadata") or {}).get("avenqo_company_id"),
            customer_id=str(checkout.get("customer") or ""),
            missing_message="Tenant introuvable pour la session Checkout Stripe",
        )
        account = self.get_account(company_id)
        customer_id = str(checkout.get("customer") or account.stripe_customer_id or "")
        if customer_id and not account.stripe_customer_id:
            account.stripe_customer_id = customer_id
        sub_id = str(checkout.get("subscription") or "")
        # A zero-due Checkout is not proof of a paid subscription. Wait for
        # the matching Stripe subscription (or its signed subscription event).
        if self._card_first_pending(account) and payment_status != "no_payment_required":
            return
        if payment_status == "paid" and sub_id and not account.stripe_subscription_id:
            account.stripe_subscription_id = sub_id
            account.status = "active"
        get_sub = getattr(self.provider, "get_active_subscription", None)
        if customer_id and callable(get_sub):
            try:
                remote = get_sub(customer_id)
            except StripeCustomerNotFoundError:
                remote = None
            if remote:
                remote_dict = self._resource_dict(remote)
                if payment_status == "no_payment_required" and (
                    not sub_id or str(remote_dict.get("id") or "") != sub_id
                ):
                    return
                if not self._apply_remote_subscription(account, remote):
                    return
                items = ((remote_dict.get("items") or {}).get("data") or [])
                for item in items:
                    price_id = str((item.get("price") or {}).get("id") or "")
                    mapped_plan = self._settings.stripe_plan_code(price_id)
                    if mapped_plan:
                        self._retain_acquired_credits_on_plan_change(account, mapped_plan)
                        account.plan_code = mapped_plan
                        account.company.subscription_plan = mapped_plan
                        break
            elif payment_status == "no_payment_required":
                return
        elif payment_status == "no_payment_required":
            return
        if customer_id:
            self._heal_paid_subscription_credits(company_id, customer_id)
        self._record_subscription_notification(
            company_id=company_id,
            subscription_id=account.stripe_subscription_id or sub_id,
            status=account.status,
            plan_code=account.plan_code,
        )

    def _sync_subscription(self, subscription: dict[str, Any], *, event_type: str = "", event_id: str = "") -> None:
        company_id = self._company_id(subscription)
        account = self.get_account(company_id)
        sub_id = str(subscription["id"])
        incoming_status = str(subscription.get("status") or "")
        previous_plan = account.plan_code
        previous_subscription = account.stripe_subscription_id
        previous_cancel_at_period_end = bool(account.cancel_at_period_end)
        previous_interval = str((account.trial_notifications_json or {}).get("verified_billing_interval") or "")
        # Ignore out-of-order deletion or terminal cancellation for a previously replaced subscription.
        if (
            account.stripe_subscription_id
            and account.stripe_subscription_id != sub_id
            and (
                event_type == "customer.subscription.deleted"
                or (
                    incoming_status in {"canceled", "incomplete_expired"}
                    and account.status in {"active", "trialing", "past_due"}
                )
            )
        ):
            return
        core_items=[x for x in subscription["items"]["data"] if self._settings.stripe_plan_code(str(x["price"]["id"]))]
        if len(core_items)!=1:
            raise BillingConfigurationError("Exactly one known Avenqo core plan is required")
        core_item=core_items[0]
        price_id = str(core_item["price"]["id"])
        plan_code = self._settings.stripe_plan_code(price_id)
        if not plan_code:
            raise BillingConfigurationError("Exactly one known Avenqo core plan is required")
        if not self._accept_card_first_trial(account, subscription):
            return
        account.stripe_customer_id = str(subscription["customer"])
        account.stripe_subscription_id = sub_id
        self._retain_acquired_credits_on_plan_change(account, plan_code)
        self._adopt_verified_master_price(account, subscription)
        account.plan_code = plan_code
        account.status = str(subscription["status"])
        self._record_trial_start(account, subscription)
        account.cancel_at_period_end = bool(subscription.get("cancel_at_period_end", False))
        period_end = self._subscription_period_end_ts(subscription)
        if period_end is None:
            item_end = core_item.get("current_period_end")
            period_end = int(item_end) if item_end else None
        account.current_period_end = (
            datetime.fromtimestamp(period_end, timezone.utc) if period_end else None
        )
        # Phase 8 Trial Lifecycle sync from verified Stripe subscription events
        from backend.app.services.trial_lifecycle_service import (
            SUBSCRIPTION_ACTIVE,
            SUBSCRIPTION_CANCELLED,
            SUBSCRIPTION_PAST_DUE,
        )
        period_start_ts = subscription.get("current_period_start") or core_item.get("current_period_start")
        period_start_dt = datetime.fromtimestamp(int(period_start_ts), timezone.utc) if period_start_ts else None
        if account.status == "active":
            account.lifecycle_state = SUBSCRIPTION_ACTIVE
            now_utc = datetime.now(timezone.utc)
            if account.first_payment_confirmed_at is None:
                account.first_payment_confirmed_at = now_utc
            if account.subscription_started_at is None:
                account.subscription_started_at = period_start_dt or now_utc
            if period_start_dt is not None:
                account.billing_period_start = period_start_dt
            if account.current_period_end is not None:
                account.billing_period_end = account.current_period_end
                account.next_renewal_at = account.current_period_end
        elif account.status == "past_due":
            account.lifecycle_state = SUBSCRIPTION_PAST_DUE
        elif account.status in {"canceled", "unpaid", "incomplete_expired"} or event_type == "customer.subscription.deleted":
            account.lifecycle_state = SUBSCRIPTION_CANCELLED
            if account.subscription_cancelled_at is None:
                account.subscription_cancelled_at = datetime.now(timezone.utc)
        account.company.subscription_plan = plan_code
        self._sync_paid_addons(account, subscription)
        customer_id = account.stripe_customer_id
        if account.status in {"active", "trialing"} and customer_id:
            self._heal_paid_subscription_credits(company_id, customer_id)
        if event_type == "customer.subscription.created":
            self._record_subscription_notification(
                company_id=company_id,
                subscription_id=sub_id,
                status=account.status,
                plan_code=account.plan_code,
            )
        elif event_id and event_type == "customer.subscription.deleted":
            record_commercial_event(
                self._session, company_id=company_id, event_type="subscription_cancelled",
                reference=sub_id, plan=account.plan_code, status=account.status,
                effective_at=account.subscription_cancelled_at,
                livemode=subscription.get("livemode") if isinstance(subscription.get("livemode"), bool) else None,
            )
            try:
                from backend.app.services.admin_notification_service import (
                    commercial_event_key,
                    dispatch_admin_commercial_notification,
                )

                dispatch_admin_commercial_notification(
                    self._session,
                    self._settings,
                    self._notifier,
                    event_type="subscription_cancelled",
                    event_key=commercial_event_key("subscription_cancelled", company_id, sub_id),
                    category="subscription",
                    priority="commercial",
                    title=f"Abonnement résilié — {account.company.name}",
                    summary="L'abonnement Stripe a pris fin et les droits payants associés sont suspendus.",
                    company_id=company_id,
                    company_name=account.company.name,
                    details=(
                        ("Forfait", str(account.plan_code)),
                        ("Statut", str(account.status)),
                        ("Date effective", (account.subscription_cancelled_at or datetime.now(timezone.utc)).date().isoformat()),
                    ),
                    callout_tone="warning",
                    livemode=subscription.get("livemode") if isinstance(subscription.get("livemode"), bool) else None,
                    safe_metadata={"plan": str(account.plan_code), "status": str(account.status), "reference": sub_id},
                    commit=False,
                    reuse_existing_row=True,
                )
            except Exception:
                logger.warning("Admin subscription-deleted notice skipped company_id=%s", company_id)
            notifs = dict(account.trial_notifications_json or {})
            if not notifs.get("email_cancelled_sent_at"):
                try:
                    from backend.app.services.account_notifications import deliver_subscription_cancelled_email

                    owner = self._session.scalar(
                        select(User).where(User.company_id == company_id).order_by(User.created_at.asc())
                    )
                    recipient = self._invoice_recipient(account.company, owner.email if owner else None)
                    if recipient:
                        eff_dt = (account.subscription_cancelled_at or datetime.now(timezone.utc)).date().isoformat()
                        res = deliver_subscription_cancelled_email(
                            notifier=self._notifier,
                            settings=self._settings,
                            recipient=recipient,
                            first_name=getattr(owner, "first_name", "") or "" if owner else "",
                            company_name=account.company.name,
                            plan_label=(account.plan_code or "AVENQO").title(),
                            effective_date=eff_dt,
                            recipient_verified=(getattr(owner, "email_verified_at", None) is not None if owner else True),
                            locale=getattr(account.company, "preferred_language", None) or "fr",
                        )
                        if res in {"email_accepted", "sandbox_internal_capture"}:
                            notifs["email_cancelled_sent_at"] = datetime.now(timezone.utc).isoformat()
                            account.trial_notifications_json = notifs
                except Exception:
                    logger.warning("Failed to deliver subscription cancellation email company_id=%s", company_id)
        elif event_id and event_type == "customer.subscription.updated" and previous_subscription == sub_id:
            new_interval = str((core_item["price"].get("recurring") or {}).get("interval") or "")
            if new_interval in {"month", "year"}:
                tnotifs = dict(account.trial_notifications_json or {})
                tnotifs["verified_billing_interval"] = new_interval
                account.trial_notifications_json = tnotifs
            tier_rank = {"base": 1, "professional": 2, "enterprise": 3}
            lm = subscription.get("livemode") if isinstance(subscription.get("livemode"), bool) else None
            if previous_plan != account.plan_code:
                upgraded = tier_rank.get(str(account.plan_code).lower(), 0) >= tier_rank.get(str(previous_plan).lower(), 0)
                ev_t = "plan_upgraded" if upgraded else "plan_downgraded"
                title_fr = f"Changement de forfait ({'supérieur' if upgraded else 'inférieur'}) — {account.company.name}"
                record_commercial_event(
                    self._session, company_id=company_id, event_type=ev_t,
                    reference=event_id, plan=account.plan_code, status=account.status,
                    interval=new_interval or None,
                    effective_at=period_start_dt, ends_at=account.current_period_end,
                    livemode=lm,
                )
                try:
                    from backend.app.services.admin_notification_service import (
                        commercial_event_key,
                        dispatch_admin_commercial_notification,
                    )

                    dispatch_admin_commercial_notification(
                        self._session,
                        self._settings,
                        self._notifier,
                        event_type=ev_t,
                        event_key=commercial_event_key(ev_t, company_id, event_id),
                        category="subscription",
                        priority="commercial",
                        title=title_fr,
                        summary=f"Passage de {previous_plan} vers {account.plan_code}.",
                        company_id=company_id,
                        company_name=account.company.name,
                        details=(
                            ("Ancien forfait", str(previous_plan)),
                            ("Nouveau forfait", str(account.plan_code)),
                            ("Fréquence", "Annuelle" if new_interval == "year" else "Mensuelle"),
                        ),
                        livemode=lm,
                        safe_metadata={"plan": str(account.plan_code), "previous_plan": str(previous_plan), "status": str(account.status), "reference": event_id},
                        commit=False,
                        reuse_existing_row=True,
                    )
                except Exception:
                    logger.warning("Admin plan-change notice skipped company_id=%s", company_id)
            if previous_interval in {"month", "year"} and new_interval in {"month", "year"} and previous_interval != new_interval:
                try:
                    from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

                    dispatch_admin_commercial_notification(
                        self._session,
                        self._settings,
                        self._notifier,
                        event_type="billing_interval_changed",
                        event_key=f"sub_interval:{event_id}",
                        category="subscription",
                        priority="commercial",
                        title=f"Fréquence de facturation modifiée — {account.company.name}",
                        summary=f"Changement de fréquence : {previous_interval} → {new_interval}.",
                        company_id=company_id,
                        company_name=account.company.name,
                        details=(
                            ("Ancienne fréquence", "Annuelle" if previous_interval == "year" else "Mensuelle"),
                            ("Nouvelle fréquence", "Annuelle" if new_interval == "year" else "Mensuelle"),
                            ("Forfait", str(account.plan_code)),
                        ),
                        livemode=lm,
                        safe_metadata={"plan": str(account.plan_code), "interval": new_interval, "status": str(account.status), "reference": event_id},
                        commit=False,
                    )
                except Exception:
                    logger.warning("Admin interval-change notice skipped company_id=%s", company_id)
            if previous_cancel_at_period_end != account.cancel_at_period_end:
                ev_c = "subscription_cancellation_scheduled" if account.cancel_at_period_end else "subscription_reactivated"
                try:
                    from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

                    dispatch_admin_commercial_notification(
                        self._session,
                        self._settings,
                        self._notifier,
                        event_type=ev_c,
                        event_key=f"sub_cancel_toggle:{event_id}",
                        category="subscription",
                        priority="commercial",
                        title=(f"Résiliation programmée — {account.company.name}" if account.cancel_at_period_end else f"Abonnement réactivé — {account.company.name}"),
                        summary=("Renouvellement automatique désactivé." if account.cancel_at_period_end else "Renouvellement automatique réactivé avant expiration."),
                        company_id=company_id,
                        company_name=account.company.name,
                        details=(
                            ("Forfait", str(account.plan_code)),
                            ("Échéance", account.current_period_end.date().isoformat() if account.current_period_end else "N/A"),
                        ),
                        livemode=lm,
                        safe_metadata={"plan": str(account.plan_code), "status": str(account.status), "reference": event_id},
                        commit=False,
                    )
                except Exception:
                    logger.warning("Admin cancel-toggle notice skipped company_id=%s", company_id)

    def _sync_paid_addons(self, account: BillingAccount, subscription: dict[str, Any]) -> None:
        """Grant add-on rights only from a paid active subscription item."""

        from backend.app.services.addon_service import sync_subscription_addons

        sync_subscription_addons(self._session, account, subscription, self._settings.stripe_addon_code)
        if str(subscription.get("status") or "").lower() == "active":
            items = ((subscription.get("items") or {}).get("data") or [])
            for item in items:
                price_id = str((item.get("price") or {}).get("id") or "")
                addon_code = self._settings.stripe_addon_code(price_id)
                qty = int(item.get("quantity") or 1)
                if addon_code and qty > 0:
                    try:
                        from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

                        dispatch_admin_commercial_notification(
                            self._session,
                            self._settings,
                            self._notifier,
                            event_type="addon_purchased",
                            event_key=f"addon:{subscription.get('id')}:{addon_code}:{qty}",
                            category="payment",
                            priority="commercial",
                            title=f"Extension activée — {account.company.name}",
                            summary=f"Extension {addon_code} (quantité : {qty}) active sur l'abonnement.",
                            company_id=account.company_id,
                            company_name=account.company.name,
                            details=(
                                ("Extension", addon_code),
                                ("Quantité", str(qty)),
                                ("Forfait", str(account.plan_code)),
                            ),
                            livemode=subscription.get("livemode") if isinstance(subscription.get("livemode"), bool) else None,
                            safe_metadata={"plan": str(account.plan_code), "addon_code": addon_code, "quantity": qty, "status": "active"},
                            commit=False,
                        )
                    except Exception:
                        logger.warning("Admin addon notice skipped company_id=%s", account.company_id)

    def _sync_invoice(self, invoice: dict[str, Any], *, event_type: str = "", event_id: str = "") -> None:
        company_id = self._invoice_company_id(invoice)
        account = self.get_account(company_id)
        prior_account_status = str(account.status or "").lower()
        existing = self._session.scalar(select(BillingInvoice).where(
            BillingInvoice.stripe_invoice_id == str(invoice["id"]),
        ))
        if existing is not None and existing.company_id != company_id:
            raise BillingOperationError("Facture Stripe incompatible avec le tenant")
        if account.stripe_customer_id and str(invoice.get("customer") or "") != account.stripe_customer_id:
            raise BillingOperationError("Client Stripe incompatible avec le tenant de la facture")
        issued_at = datetime.fromtimestamp(int(invoice["created"]), timezone.utc)
        lines = (invoice.get("lines") or {}).get("data") or []
        line = lines[0] if lines else {}
        period = line.get("period") or {}
        legacy_price = line.get("price") or {}
        price_details = ((line.get("pricing") or {}).get("price_details")) or {}
        price_id = str(legacy_price.get("id") or price_details.get("price") or "")
        plan_code = self._settings.stripe_plan_code(price_id) or account.plan_code
        parent = invoice.get("parent") or {}
        subscription_details = parent.get("subscription_details") or {}
        subscription_id = (
            subscription_details.get("subscription")
            or invoice.get("subscription")
            or account.stripe_subscription_id
        )
        discounts = invoice.get("total_discount_amounts") or []
        enrich = getattr(self._provider, "enrich_invoice_taxes", None)
        if enrich:
            invoice = enrich(invoice)
        taxes = invoice_tax_snapshot(invoice)
        status_transitions = invoice.get("status_transitions") or {}
        values = {
            "company_id": company_id,
            "stripe_subscription_id": str(subscription_id) if subscription_id else None,
            "stripe_customer_id": str(invoice.get("customer") or "") or None,
            "stripe_livemode": invoice.get("livemode") if isinstance(invoice.get("livemode"), bool) else None,
            "number": invoice.get("number"),
            "plan_code": plan_code,
            "status": str(invoice.get("status") or "unknown"),
            "currency": str(invoice["currency"]),
            "subtotal": int(invoice.get("subtotal", 0)),
            "discount_total": sum(int(item.get("amount", 0)) for item in discounts),
            "tax_total": sum(int(item.get("amount", 0)) for item in taxes),
            "total": int(invoice.get("total", invoice.get("amount_due", 0))),
            "amount_due": int(invoice.get("amount_due", 0)),
            "amount_paid": int(invoice.get("amount_paid", 0)),
            "line_items": [self._line_item_snapshot(item) for item in lines],
            "billing_details": {
                "name": invoice.get("customer_name"),
                "address": invoice.get("customer_address"),
                "phone": invoice.get("customer_phone"),
                "tax_breakdown": taxes,
                "automatic_tax": invoice.get("automatic_tax") or {},
            },
            "tax_identifiers": invoice.get("customer_tax_ids") or [],
            "customer_email": invoice.get("customer_email"),
            "hosted_invoice_url": invoice.get("hosted_invoice_url"),
            "invoice_pdf": invoice.get("invoice_pdf"),
            "period_start": self._stripe_datetime(period.get("start")),
            "period_end": self._stripe_datetime(period.get("end")),
            "issued_at": issued_at,
            "paid_at": self._stripe_datetime(status_transitions.get("paid_at")),
            "due_at": self._stripe_datetime(invoice.get("due_date")),
        }
        if existing is None:
            existing = BillingInvoice(
                stripe_invoice_id=str(invoice["id"]),
                **values,
            )
            self._session.add(existing)
        else:
            for field, value in values.items():
                setattr(existing, field, value)
        if (
            invoice.get("status") == "paid"
            and subscription_id
            and (not account.stripe_subscription_id or account.stripe_subscription_id == str(subscription_id))
        ):
            if not account.stripe_customer_id and values["stripe_customer_id"]:
                account.stripe_customer_id = values["stripe_customer_id"]
            if not account.stripe_subscription_id:
                account.stripe_subscription_id = str(subscription_id)
            if account.status not in {"active", "trialing"}:
                account.status = "active"
            if plan_code:
                self._retain_acquired_credits_on_plan_change(account, plan_code)
                account.plan_code = plan_code
                account.company.subscription_plan = plan_code
            if account.current_period_end is None and values["period_end"] is not None:
                account.current_period_end = values["period_end"]
        if (
            invoice.get("status") == "paid"
            and invoice.get("billing_reason") in {"subscription_cycle", "subscription_create"}
        ):
            period_start = values["period_start"] or issued_at
            self._usage_service.reset_credits_for_renewal(
                company_id,
                period_start.strftime("%Y-%m"),
            )
        # Only signed webhook dispatch supplies event_type. Zero-due trial
        # invoices must not appear as cash payments.
        if event_type in {"invoice.paid", "invoice.payment_succeeded"} and values["status"] == "paid" and values["amount_paid"] > 0:
            record_commercial_event(
                self._session, company_id=company_id, event_type="payment_succeeded",
                reference=str(invoice["id"]), plan=plan_code, status="paid",
                amount_cents=values["amount_paid"], currency=values["currency"],
                effective_at=values["paid_at"] or issued_at,
                livemode=values["stripe_livemode"],
            )
            if invoice.get("billing_reason") == "subscription_cycle":
                record_commercial_event(
                    self._session, company_id=company_id, event_type="subscription_renewed",
                    reference=str(invoice["id"]), plan=plan_code, status="paid",
                    amount_cents=values["amount_paid"], currency=values["currency"],
                    effective_at=values["period_start"], ends_at=values["period_end"],
                    livemode=values["stripe_livemode"],
                )
            try:
                from backend.app.services.admin_notification_service import (
                    commercial_event_key,
                    dispatch_admin_commercial_notification,
                )

                amt_str = f"{int(values['amount_paid']) / 100:.2f} {str(values['currency']).upper()}"
                if prior_account_status in {"past_due", "unpaid"}:
                    pay_ev, pay_title = "payment_recovered", f"Paiement régularisé — {account.company.name}"
                    pay_summary = f"Un paiement précédemment échoué a été régularisé ({amt_str})."
                elif invoice.get("billing_reason") == "subscription_create":
                    pay_ev, pay_title = "subscription_activated", f"Nouvel abonnement payé & activé — {account.company.name}"
                    pay_summary = f"Paiement réellement confirmé par Stripe ({amt_str}). Activation commerciale effectuée."
                else:
                    pay_ev, pay_title = "payment_succeeded", f"Paiement confirmé — {account.company.name}"
                    pay_summary = f"Paiement de renouvellement confirmé par Stripe ({amt_str})."
                dispatch_admin_commercial_notification(
                    self._session,
                    self._settings,
                    self._notifier,
                    event_type=pay_ev,
                    event_key=commercial_event_key("payment_succeeded", company_id, str(invoice["id"])),
                    category="payment",
                    priority="commercial",
                    title=pay_title,
                    summary=pay_summary,
                    company_id=company_id,
                    company_name=account.company.name,
                    details=(
                        ("Forfait", str(plan_code)),
                        ("Montant encaissé", amt_str),
                        ("Facture", str(invoice.get("number") or invoice["id"])),
                        ("Statut", "Paiement confirmé (LIVE)" if values["stripe_livemode"] is True else "Paiement confirmé (TEST)"),
                    ),
                    callout_tone="success",
                    livemode=values["stripe_livemode"],
                    safe_metadata={
                        "plan": str(plan_code),
                        "status": "paid",
                        "amount_cents": int(values["amount_paid"]),
                        "currency": str(values["currency"]).upper(),
                        "reference": str(invoice["id"]),
                    },
                    commit=False,
                    reuse_existing_row=True,
                )
            except Exception:
                logger.warning("Admin invoice-paid notice skipped invoice=%s", invoice.get("id"))
        elif event_type == "invoice.payment_failed" and event_id:
            record_commercial_event(
                self._session, company_id=company_id, event_type="payment_failed",
                reference=event_id, plan=plan_code, status="failed",
                amount_cents=values["amount_due"], currency=values["currency"],
                effective_at=issued_at, livemode=values["stripe_livemode"],
            )
            try:
                from backend.app.services.admin_notification_service import (
                    commercial_event_key,
                    dispatch_admin_commercial_notification,
                )

                due_str = f"{int(values['amount_due']) / 100:.2f} {str(values['currency']).upper()}"
                dispatch_admin_commercial_notification(
                    self._session,
                    self._settings,
                    self._notifier,
                    event_type="payment_failed",
                    event_key=commercial_event_key("payment_failed", company_id, event_id),
                    category="payment",
                    priority="urgent",
                    title=f"Paiement échoué / impayé — {account.company.name}",
                    summary=f"Stripe a signalé un échec de paiement ({due_str}).",
                    company_id=company_id,
                    company_name=account.company.name,
                    details=(
                        ("Forfait", str(plan_code)),
                        ("Montant dû", due_str),
                        ("Facture", str(invoice.get("number") or invoice["id"])),
                    ),
                    callout_title="Action urgente",
                    callout_body="Suivez ce dossier dans le Super Admin pour régulariser le paiement.",
                    callout_tone="warning",
                    livemode=values["stripe_livemode"],
                    safe_metadata={
                        "plan": str(plan_code),
                        "status": "failed",
                        "amount_cents": int(values["amount_due"]),
                        "currency": str(values["currency"]).upper(),
                        "reference": event_id,
                    },
                    commit=False,
                    reuse_existing_row=True,
                )
            except Exception:
                logger.warning("Admin invoice-failed notice skipped event_id=%s", event_id)
        if invoice.get("status") == "paid" and existing.email_sent_at is None:
            recipient = self._invoice_recipient(account.company, values["customer_email"])
            if (
                recipient
                and getattr(self._notifier, "email_delivery_configured", True)
                and self._allows_invoice_email(recipient, account.company)
            ):
                get_company_locale(self._session, company_id)
                is_renewal = invoice.get("billing_reason") == "subscription_cycle"
                try:
                    try:
                        self._notifier.send_invoice_paid(recipient, account.company, existing, is_renewal=is_renewal)  # type: ignore[call-arg]
                    except TypeError:
                        self._notifier.send_invoice_paid(recipient, account.company, existing)
                    existing.email_sent_at = datetime.now(timezone.utc)
                except Exception:
                    logger.warning(
                        "Failed to deliver paid invoice email for invoice %s",
                        existing.stripe_invoice_id,
                        exc_info=True,
                    )

    def _allows_invoice_email(self, recipient: str, company: Company | None = None) -> bool:
        env = self._settings.environment.strip().lower()
        notifier_cls = type(self._notifier).__name__
        if env in {"sandbox", "staging"} and notifier_cls in {"HTTPSAccountNotifier", "SMTPAccountNotifier"}:
            if self._settings.is_sandbox_email_recipient_approved(recipient):
                return True
            if bool(getattr(self._settings, "sandbox_allow_external_email", False)) and company is not None:
                norm = recipient.strip().lower()
                if (company.billing_email or "").strip().lower() == norm:
                    return True
                owner = self._session.scalar(
                    select(User).where(
                        User.company_id == company.id,
                        User.email == norm,
                        User.email_verified_at.is_not(None),
                    )
                )
                return owner is not None
            return False
        return True

    @staticmethod
    def _line_item_snapshot(line: dict[str, Any]) -> dict[str, Any]:
        price = line.get("price") or {}
        price_details = ((line.get("pricing") or {}).get("price_details")) or {}
        return {
            "description": line.get("description"),
            "quantity": line.get("quantity"),
            "amount": int(line.get("amount", 0)),
            "currency": line.get("currency"),
            "price_id": price.get("id") or price_details.get("price"),
            "product_id": price.get("product") or price_details.get("product"),
        }

    def _invoice_recipient(self, company: Company, stripe_email: object) -> str | None:
        if (company.billing_email or "").strip():
            return (company.billing_email or "").strip().lower()
        if stripe_email:
            return str(stripe_email).strip().lower()
        owner = self._session.scalar(
            select(User)
            .where(
                User.company_id == company.id,
                User.role.in_((UserRole.OWNER, UserRole.ADMIN)),
            )
            .order_by(User.role.asc())
        )
        return owner.email if owner else None

    @staticmethod
    def _stripe_datetime(timestamp: object) -> datetime | None:
        if isinstance(timestamp, (int, float, str)) and not isinstance(timestamp, bool) and timestamp:
            return datetime.fromtimestamp(int(timestamp), timezone.utc)
        return None

    def _invoice_company_id(self, invoice: dict[str, Any]) -> UUID:
        parent = invoice.get("parent") or {}
        subscription_details = parent.get("subscription_details") or invoice.get("subscription_details") or {}
        metadata = subscription_details.get("metadata") or invoice.get("metadata") or {}
        return self._resolve_stripe_company_id(
            metadata_company_id=metadata.get("avenqo_company_id"),
            customer_id=str(invoice.get("customer") or ""),
            missing_message="Tenant introuvable pour la facture Stripe",
        )

    def _company_id(self, resource: dict[str, Any]) -> UUID:
        return self._resolve_stripe_company_id(
            metadata_company_id=(resource.get("metadata") or {}).get("avenqo_company_id"),
            customer_id=str(resource.get("customer") or ""),
            missing_message="Métadonnée avenqo_company_id absente",
        )

    def _resolve_stripe_company_id(
        self,
        *,
        metadata_company_id: object,
        customer_id: str,
        missing_message: str,
    ) -> UUID:
        account_by_customer = None
        if customer_id:
            account_by_customer = self._session.scalar(
                select(BillingAccount).where(BillingAccount.stripe_customer_id == customer_id)
            )
        if metadata_company_id:
            company_id = UUID(str(metadata_company_id))
            if account_by_customer is not None and account_by_customer.company_id != company_id:
                raise BillingOperationError("Client Stripe incompatible avec le tenant des métadonnées")
            account = self._session.scalar(
                select(BillingAccount).where(BillingAccount.company_id == company_id)
            )
            if (
                account is not None
                and account.stripe_customer_id
                and customer_id
                and account.stripe_customer_id != customer_id
            ):
                raise BillingOperationError("Client Stripe incompatible avec le tenant des métadonnées")
            apply_tenant_rls(self._session, company_id)
            return company_id
        if account_by_customer is not None:
            apply_tenant_rls(self._session, account_by_customer.company_id)
            return account_by_customer.company_id
        raise BillingOperationError(missing_message)

    def _required_price(self, plan_code: PlanCode, currency_code: str, interval: str = "month", *, master: bool = False) -> str:
        if master and interval not in {"month", "year"}:
            raise BillingConfigurationError("Master checkout requires a valid billing interval")
        price_id = (self._settings.stripe_master_price_id(plan_code.value, interval, currency_code)
                    if master else self._settings.stripe_price_id(plan_code.value, currency_code, interval=interval))
        if not price_id:
            raise BillingConfigurationError(
                f"Prix Stripe non configuré pour {plan_code.value} en {currency_code}"
            )
        self._assert_displayed_price(price_id, plan_code, currency_code, interval, master=master)
        return price_id

    def _assert_displayed_price(
        self,
        price_id: str,
        plan_code: PlanCode,
        currency_code: str,
        interval: str,
        *, master: bool = False,
    ) -> None:
        """Refuse checkout when Stripe would charge a different amount than the selected catalog."""

        retrieve = getattr(self.provider, "retrieve_price", None)
        if master and currency_code != "CAD":
            from payments.master_local_catalog import LocalTariffError, local_tariff, verify_tariff
            if not callable(retrieve):
                raise BillingConfigurationError("Cannot verify foreign Stripe tariff")
            try:
                tariff = local_tariff(self._settings.stripe_master_local_plan_prices, currency_code, plan_code.value, interval)
                if tariff.price_id != price_id:
                    raise LocalTariffError("Unexpected price identifier")
                remote = retrieve(price_id)
                if not isinstance(remote, dict):
                    raise LocalTariffError("Invalid Stripe price response")
                verify_tariff(tariff, remote, test_mode=(self._settings.stripe_secret_key or "").startswith(("sk_test_", "rk_test_")))
            except LocalTariffError as exc:
                raise BillingConfigurationError(str(exc)) from exc
            return
        if not callable(retrieve):
            return
        plan = plan_for_account(plan_code, CATALOG_VERSION if master else "current")
        currency = (currency_code or "CAD").strip().upper()
        if interval == "year":
            if currency != "CAD" or plan.annual_price_cad is None:
                raise BillingConfigurationError("Le tarif annuel Stripe n'est configuré qu'en CAD")
            expected_cents = int(round(float(plan.annual_price_cad) * 100))
            expected_currency = "cad"
        elif currency == "CAD":
            if plan.monthly_price_cad is None:
                raise BillingConfigurationError("Prix catalogue CAD absent")
            expected_cents = int(round(float(plan.monthly_price_cad) * 100))
            expected_currency = "cad"
        else:
            if plan.monthly_price_usd is None:
                raise BillingConfigurationError("Prix catalogue USD absent")
            expected_cents = int(round(float(plan.monthly_price_usd) * 100))
            expected_currency = currency.lower()
        price = retrieve(price_id)
        if not isinstance(price, dict):
            raise BillingConfigurationError("Le tarif Stripe est illisible. Aucun paiement n'est créé.")
        unit_amount = price.get("unit_amount")
        charged_currency = str(price.get("currency") or "").lower()
        charged_interval = price.get("interval")
        if unit_amount != expected_cents or charged_currency != expected_currency or charged_interval != interval:
            raise BillingConfigurationError(
                "Le tarif Stripe ne correspond pas au prix affiché. Aucun paiement n'est créé."
            )

    def _required_credit_price(self, pack_code: str) -> str:
        price_id = self._settings.stripe_credit_price_id(pack_code)
        if not price_id:
            raise BillingConfigurationError(
                f"Prix Stripe du pack de crédits non configuré pour {pack_code}"
            )
        return price_id
