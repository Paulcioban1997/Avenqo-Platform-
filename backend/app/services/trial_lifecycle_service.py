"""Exact second-accurate Free Trial & Subscription Lifecycle Engine (Phase 8).

SEPARATION OF PERIODS:
1. Free trial: starts ONLY when Step 9 of onboarding completes (NOT account creation,
   email verification, or plan selection). Activation day is offered in addition to the
   7 following calendar days in the company's fixed reference IANA timezone, ending at
   23:59:59 local (technical exclusive cutoff = next day 00:00:00 local stored in UTC).
2. Grace period: 7 calendar days starting immediately at midnight local after trial ends.
   Read-only + document downloads + Stripe subscription checkout allowed. Operational writes,
   active connectors, automations, and billable AI are suspended.
3. Paid subscription: starts ONLY upon verified signed Stripe webhook confirming payment.
   Never activated by redirect alone, never counts trial tenants in Super Admin MRR/ARR.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.billing import BillingAccount
from backend.app.models.company import Company
from backend.app.services.commercial_event_service import record_commercial_event

# Canonical lifecycle states
ONBOARDING_IN_PROGRESS = "ONBOARDING_IN_PROGRESS"
TRIAL_ACTIVE = "TRIAL_ACTIVE"
TRIAL_GRACE_PERIOD = "TRIAL_GRACE_PERIOD"
PAYMENT_PENDING = "PAYMENT_PENDING"
SUBSCRIPTION_ACTIVE = "SUBSCRIPTION_ACTIVE"
SUBSCRIPTION_PAST_DUE = "SUBSCRIPTION_PAST_DUE"
ACCESS_EXPIRED = "ACCESS_EXPIRED"
SUBSCRIPTION_CANCELLED = "SUBSCRIPTION_CANCELLED"

TRIAL_REMINDER_HOURS = 96
TRIAL_FULL_CALENDAR_DAYS = 7
GRACE_CALENDAR_DAYS = 7


def resolve_tz(tz_name: str | None) -> tuple[ZoneInfo, str]:
    candidate = (tz_name or "UTC").strip() or "UTC"
    try:
        return ZoneInfo(candidate), candidate
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        return ZoneInfo("UTC"), "UTC"


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _local_midnight_utc(local_day: date, tz: ZoneInfo) -> datetime:
    """DST-safe conversion of local 00:00:00 on `local_day` to UTC."""
    return datetime(local_day.year, local_day.month, local_day.day, 0, 0, 0, tzinfo=tz).astimezone(timezone.utc)


@dataclass(frozen=True, slots=True)
class TrialSchedule:
    activated_at_utc: datetime
    reference_timezone: str
    reminder_at_utc: datetime
    trial_ends_at_utc: datetime
    trial_cutoff_exclusive_utc: datetime
    grace_started_at_utc: datetime
    grace_ends_at_utc: datetime
    grace_cutoff_exclusive_utc: datetime


def compute_trial_schedule(activated_at_utc: datetime, tz_name: str | None) -> TrialSchedule:
    """Compute exact second-accurate UTC timestamps for the 7-day trial + 7-day grace cycle.

    Example (America/Toronto):
      activated_at:            2027-01-10 14:32:18 EST
      reminder_at (+96h):      2027-01-14 14:32:18 EST
      trial_ends_at:           2027-01-17 23:59:59 EST
      trial_cutoff_exclusive:  2027-01-18 00:00:00 EST  (= grace_started_at)
      grace_ends_at:           2027-01-24 23:59:59 EST
      grace_cutoff_exclusive:  2027-01-25 00:00:00 EST  (= access_expired_at if unpaid)
    """
    act_utc = ensure_utc(activated_at_utc) or datetime.now(timezone.utc)
    # Truncate microseconds so timestamps are cleanly reproducible to the second
    act_utc = act_utc.replace(microsecond=0)
    tz, canonical_tz = resolve_tz(tz_name)
    local_act_date = act_utc.astimezone(tz).date()

    # Day 0 = activation day (partial, offered free); Days 1..7 = 7 full calendar days
    trial_cutoff_day = local_act_date + timedelta(days=TRIAL_FULL_CALENDAR_DAYS + 1)
    trial_cutoff_utc = _local_midnight_utc(trial_cutoff_day, tz)
    trial_ends_utc = trial_cutoff_utc - timedelta(seconds=1)

    grace_cutoff_day = trial_cutoff_day + timedelta(days=GRACE_CALENDAR_DAYS)
    grace_cutoff_utc = _local_midnight_utc(grace_cutoff_day, tz)
    grace_ends_utc = grace_cutoff_utc - timedelta(seconds=1)

    return TrialSchedule(
        activated_at_utc=act_utc,
        reference_timezone=canonical_tz,
        reminder_at_utc=act_utc + timedelta(hours=TRIAL_REMINDER_HOURS),
        trial_ends_at_utc=trial_ends_utc,
        trial_cutoff_exclusive_utc=trial_cutoff_utc,
        grace_started_at_utc=trial_cutoff_utc,
        grace_ends_at_utc=grace_ends_utc,
        grace_cutoff_exclusive_utc=grace_cutoff_utc,
    )


def evaluate_lifecycle_state(account: BillingAccount, now_utc: datetime) -> str:
    """Deterministically compute the real lifecycle state at `now_utc`."""
    now = ensure_utc(now_utc) or datetime.now(timezone.utc)
    stripe_status = str(account.status or "").strip().lower()

    # Paid Stripe subscription takes precedence (never confuse with trial grace)
    if account.stripe_subscription_id and stripe_status == "active":
        return SUBSCRIPTION_ACTIVE
    if account.stripe_subscription_id and stripe_status == "past_due":
        return SUBSCRIPTION_PAST_DUE
    if account.subscription_cancelled_at is not None and not account.stripe_subscription_id:
        if account.lifecycle_state == SUBSCRIPTION_CANCELLED:
            return SUBSCRIPTION_CANCELLED

    # Legacy active account without stripe_subscription_id
    if stripe_status == "active" and account.first_payment_confirmed_at is not None:
        return SUBSCRIPTION_ACTIVE
    if account.lifecycle_state == SUBSCRIPTION_ACTIVE and stripe_status == "active":
        return SUBSCRIPTION_ACTIVE

    trial_start = ensure_utc(account.trial_started_at)
    if trial_start is None:
        return account.lifecycle_state or ONBOARDING_IN_PROGRESS

    trial_cutoff = ensure_utc(account.trial_cutoff_exclusive_at)
    grace_cutoff = ensure_utc(account.grace_cutoff_exclusive_at)
    if trial_cutoff is None or grace_cutoff is None:
        sched = compute_trial_schedule(trial_start, account.trial_timezone)
        trial_cutoff = trial_cutoff or sched.trial_cutoff_exclusive_utc
        grace_cutoff = grace_cutoff or sched.grace_cutoff_exclusive_utc

    if now < trial_cutoff:
        return TRIAL_ACTIVE
    if now < grace_cutoff:
        return TRIAL_GRACE_PERIOD
    return ACCESS_EXPIRED


def is_counted_in_paid_mrr(account: BillingAccount) -> bool:
    """Trial, grace, and expired tenants MUST NEVER count in Super Admin MRR/ARR or paid counts."""
    if not account.stripe_subscription_id:
        return False
    return str(account.status or "").strip().lower() == "active"


def _iso_utc(dt: datetime | None) -> str | None:
    utc_dt = ensure_utc(dt)
    return utc_dt.isoformat() if utc_dt is not None else None


def format_local_ts(dt: datetime | None, tz_name: str | None) -> str | None:
    utc_dt = ensure_utc(dt)
    if utc_dt is None:
        return None
    tz, _ = resolve_tz(tz_name)
    return utc_dt.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S")


class TrialLifecycleService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_or_create_account(self, company_id: UUID) -> BillingAccount:
        account = self._db.scalar(select(BillingAccount).where(BillingAccount.company_id == company_id))
        if account is None:
            company = self._db.get(Company, company_id)
            account = BillingAccount(
                company_id=company_id,
                plan_code=(company.subscription_plan if company else "base") or "base",
                status="inactive",
                lifecycle_state=ONBOARDING_IN_PROGRESS,
            )
            self._db.add(account)
            self._db.flush()
        return account

    def activate_trial_idempotent(
        self,
        company_id: UUID,
        *,
        activated_at_utc: datetime | None = None,
        plan_code: str | None = None,
        tz_name: str | None = None,
    ) -> BillingAccount:
        """Start the 7-day free trial EXACTLY ONCE when onboarding Step 9 completes.

        IDEMPOTENT: Never resets or extends dates on refresh, re-login, profile/timezone
        edit, or Railway restart.
        """
        account = self.get_or_create_account(company_id)
        if account.onboarding_completed_at is not None or account.trial_started_at is not None:
            return account

        company = self._db.get(Company, company_id)
        ref_tz = tz_name or (company.timezone if company else "UTC") or "UTC"
        now = ensure_utc(activated_at_utc) or datetime.now(timezone.utc)
        sched = compute_trial_schedule(now, ref_tz)

        if plan_code:
            account.plan_code = plan_code
        account.status = "trialing"
        account.lifecycle_state = TRIAL_ACTIVE
        account.onboarding_completed_at = sched.activated_at_utc
        account.trial_started_at = sched.activated_at_utc
        account.trial_timezone = sched.reference_timezone
        account.trial_reminder_at = sched.reminder_at_utc
        account.trial_ends_at = sched.trial_ends_at_utc
        account.trial_cutoff_exclusive_at = sched.trial_cutoff_exclusive_utc
        account.grace_started_at = sched.grace_started_at_utc
        account.grace_ends_at = sched.grace_ends_at_utc
        account.grace_cutoff_exclusive_at = sched.grace_cutoff_exclusive_utc
        account.current_period_end = sched.trial_ends_at_utc
        notifications = dict(account.trial_notifications_json or {})
        account.trial_notifications_json = notifications
        record_commercial_event(
            self._db, company_id=company_id, event_type="trial_activated",
            reference=str(account.id), plan=account.plan_code, status=TRIAL_ACTIVE,
            interval=notifications.get("card_first_interval"),
            effective_at=sched.activated_at_utc, ends_at=sched.trial_ends_at_utc,
        )
        self._db.commit()
        # Trigger official Welcome Day 1 transactional email idempotently when trial starts.
        if not notifications.get("welcome_day1_sent_at"):
            try:
                from backend.app.config.settings import get_settings
                from backend.app.dependencies.auth import get_account_notifier
                from backend.app.models.user import User
                from backend.app.services.account_notifications import deliver_trial_lifecycle_email
                from payments.plans import contractual_monthly_cad, plan_for_account

                owner = self._db.scalar(
                    select(User).where(User.company_id == company_id).order_by(User.created_at.asc())
                )
                if owner is not None and owner.email:
                    settings = get_settings()
                    notifier = get_account_notifier()
                    interval = notifications.get("card_first_interval", "month")
                    p_obj = plan_for_account(account.plan_code, str(getattr(account, "price_schedule", "current") or "current"))
                    amt = p_obj.annual_price_cad if interval == "year" else contractual_monthly_cad(account.plan_code, str(getattr(account, "price_schedule", "current") or "current"))
                    price_lbl = (f"{amt:,.2f}".replace(",", " ").replace(".", ",") + f" $ CAD / {'an' if interval == 'year' else 'mois'}") if amt is not None else "Selon contrat"
                    res = deliver_trial_lifecycle_email(
                        notifier=notifier,
                        settings=settings,
                        recipient=owner.email,
                        stage="day1",
                        first_name=getattr(owner, "first_name", "") or "",
                        company_name=company.name if company else "votre entreprise",
                        plan_label=account.plan_code.title(),
                        sector_label=(getattr(company, "industry", None) or "entreprise"),
                        start_date=format_local_ts(sched.activated_at_utc, sched.reference_timezone) or sched.activated_at_utc.date().isoformat(),
                        end_date=format_local_ts(sched.trial_ends_at_utc, sched.reference_timezone) or sched.trial_ends_at_utc.date().isoformat(),
                        price_label=price_lbl,
                        recipient_verified=(getattr(owner, "email_verified_at", None) is not None),
                    )
                    if res in {"email_accepted", "sandbox_internal_capture"}:
                        notifications["welcome_day1_sent_at"] = datetime.now(timezone.utc).isoformat()
                        account.trial_notifications_json = notifications
                        self._db.commit()
                    from backend.app.services.admin_notification_service import (
                        commercial_event_key,
                        dispatch_admin_commercial_notification,
                    )
                    dispatch_admin_commercial_notification(
                        self._db,
                        settings,
                        notifier,
                        event_type="trial_activated",
                        event_key=commercial_event_key("trial_activated", company_id, str(account.id)),
                        category="trial",
                        priority="info",
                        title=f"Essai gratuit 7 jours démarré — {company.name if company else ''}",
                        summary="Le client a complété l'étape 9/9 et son essai gratuit sans prélèvement a débuté.",
                        company_id=company_id,
                        company_name=company.name if company else None,
                        details=(
                            ("Forfait sélectionné", account.plan_code.title()),
                            ("Tarif après confirmation", price_lbl),
                            ("Début (UTC)", sched.activated_at_utc.strftime("%Y-%m-%d %H:%M UTC")),
                            ("Expiration prévue", sched.trial_ends_at_utc.strftime("%Y-%m-%d %H:%M UTC")),
                            ("Statut", "Essai gratuit — 0 $ prélevé"),
                        ),
                        safe_metadata={"plan": account.plan_code, "status": TRIAL_ACTIVE, "reference": str(account.id)},
                        commit=True,
                        reuse_existing_row=True,
                    )
            except Exception:
                pass
        return account

    def sync_state(
        self,
        company_id: UUID,
        *,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Evaluate current state, transition idempotently, and compute eligible pop-up."""
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        account = self.get_or_create_account(company_id)
        state = evaluate_lifecycle_state(account, now)
        notifs = dict(account.trial_notifications_json or {})
        changed = False

        if account.lifecycle_state != state:
            account.lifecycle_state = state
            changed = True
            if state == TRIAL_GRACE_PERIOD and account.status == "trialing":
                account.status = "trial_grace_period"
            elif state == ACCESS_EXPIRED:
                if account.access_expired_at is None:
                    account.access_expired_at = ensure_utc(account.grace_cutoff_exclusive_at) or now
                if not account.stripe_subscription_id:
                    # Honest local closure — never claim to cancel a non-existent Stripe subscription
                    account.status = "expired"
                self._record_notification_once(notifs, "expired_notice", now)
                changed = True

        # Ensure legacy trial rows always have exact computed boundaries in memory
        company = self._db.get(Company, company_id)
        tz_name = account.trial_timezone or (company.timezone if company else "UTC") or "UTC"
        tz, canonical_tz = resolve_tz(tz_name)
        trial_start = ensure_utc(account.trial_started_at)
        sched = compute_trial_schedule(trial_start, canonical_tz) if trial_start else None

        reminder_at = ensure_utc(account.trial_reminder_at) or (sched.reminder_at_utc if sched else None)
        trial_ends_at = ensure_utc(account.trial_ends_at) or (sched.trial_ends_at_utc if sched else None)
        trial_cutoff = ensure_utc(account.trial_cutoff_exclusive_at) or (sched.trial_cutoff_exclusive_utc if sched else None)
        grace_started_at = ensure_utc(account.grace_started_at) or (sched.grace_started_at_utc if sched else None)
        grace_ends_at = ensure_utc(account.grace_ends_at) or (sched.grace_ends_at_utc if sched else None)
        grace_cutoff = ensure_utc(account.grace_cutoff_exclusive_at) or (sched.grace_cutoff_exclusive_utc if sched else None)

        # Reconcile legacy active Stripe subscriptions against real BillingInvoice history (NEVER mutate acquired rights!)
        first_paid_at = ensure_utc(account.first_payment_confirmed_at)
        sub_started_at = ensure_utc(account.subscription_started_at)
        next_renewal_at = ensure_utc(account.next_renewal_at)
        last_payment_amount_cents: int | None = None
        last_payment_currency: str | None = None
        last_payment_at: datetime | None = None
        price_schedule = str(getattr(account, "price_schedule", "current") or "current")
        acquired_monthly_credits = getattr(account, "acquired_monthly_ai_credits", None)

        if state in {SUBSCRIPTION_ACTIVE, SUBSCRIPTION_PAST_DUE} or (
            account.stripe_subscription_id and str(account.status or "").lower() == "active"
        ):
            from backend.app.models.billing import BillingInvoice
            paid_invoices = list(
                self._db.scalars(
                    select(BillingInvoice)
                    .where(
                        BillingInvoice.company_id == company_id,
                        BillingInvoice.status == "paid",
                    )
                    .order_by(BillingInvoice.period_start.asc())
                ).all()
            )
            if paid_invoices:
                earliest = paid_invoices[0]
                latest = paid_invoices[-1]
                if first_paid_at is None:
                    first_paid_at = ensure_utc(getattr(earliest, "period_start", None) or getattr(earliest, "created_at", None))
                if sub_started_at is None:
                    sub_started_at = ensure_utc(getattr(earliest, "period_start", None) or getattr(earliest, "created_at", None))
                last_payment_amount_cents = int(getattr(latest, "amount_paid", 0) or 0)
                last_payment_currency = str(getattr(latest, "currency", "cad") or "cad").upper()
                last_payment_at = ensure_utc(getattr(latest, "period_start", None) or getattr(latest, "created_at", None))
            elif first_paid_at is None and account.stripe_subscription_id:
                first_paid_at = ensure_utc(getattr(account, "created_at", None))
            if sub_started_at is None and account.stripe_subscription_id:
                sub_started_at = first_paid_at or ensure_utc(getattr(account, "created_at", None))
            if next_renewal_at is None:
                next_renewal_at = ensure_utc(account.billing_period_end or account.current_period_end)

        plan_key = (account.plan_code or "professional").strip().lower()
        is_legacy = price_schedule.startswith("legacy")
        from payments.master_catalog import CATALOG_VERSION
        from payments.plans import contractual_monthly_cad, plan_for_account
        try:
            plan = plan_for_account(plan_key, price_schedule)
            interval = notifs.get("verified_billing_interval") or notifs.get("card_first_interval", "month")
            amount = plan.annual_price_cad if interval == "year" else contractual_monthly_cad(plan_key, price_schedule)
            period_label = "an" if interval == "year" else "mois"
            suffix = " (tarif acquis)" if is_legacy else ""
            contractual_price_label = (f"{amount:,.2f}".replace(",", " ").replace(".", ",") + f" $ CAD / {period_label}" + suffix
                                       if amount is not None else "Selon contrat")
            if plan.requires_sales_contact and price_schedule != CATALOG_VERSION and amount is not None:
                contractual_price_label = "À partir de " + contractual_price_label
        except ValueError:
            contractual_price_label = "Selon contrat"

        active_popup: str | None = None
        email_stage_to_send: str | None = None
        if state == TRIAL_ACTIVE and trial_start and reminder_at and trial_ends_at and trial_cutoff:
            local_now_date = now.astimezone(tz).date()
            local_end_date = trial_ends_at.astimezone(tz).date()
            if local_now_date == local_end_date:
                if not notifs.get("last_day_dismissed_at"):
                    active_popup = "last_day"
                    if self._record_notification_once(notifs, "last_day_notified", now):
                        changed = True
                if not notifs.get("email_j_minus_1_sent_at"):
                    email_stage_to_send = "j_minus_1"
            elif now >= reminder_at:
                if not notifs.get("reminder_96h_dismissed_at"):
                    active_popup = "reminder_96h"
                    if self._record_notification_once(notifs, "reminder_96h_notified", now):
                        changed = True
                if not notifs.get("email_j_minus_3_sent_at"):
                    email_stage_to_send = "j_minus_3"
        elif state == TRIAL_GRACE_PERIOD:
            if not notifs.get("grace_dismissed_today") == now.astimezone(tz).date().isoformat():
                active_popup = "grace_period"
            if self._record_notification_once(notifs, "grace_notified", now):
                changed = True
            if not notifs.get("email_j_0_sent_at"):
                email_stage_to_send = "j_0"

        if email_stage_to_send and not notifs.get(f"email_{email_stage_to_send}_sent_at"):
            try:
                from backend.app.config.settings import get_settings
                from backend.app.dependencies.auth import get_account_notifier
                from backend.app.models.user import User
                from backend.app.services.account_notifications import deliver_trial_lifecycle_email

                owner = self._db.scalar(
                    select(User).where(User.company_id == company_id).order_by(User.created_at.asc())
                )
                if owner is not None and owner.email:
                    res = deliver_trial_lifecycle_email(
                        notifier=get_account_notifier(),
                        settings=get_settings(),
                        recipient=owner.email,
                        stage=email_stage_to_send,
                        first_name=getattr(owner, "first_name", "") or "",
                        company_name=company.name if company else "votre entreprise",
                        plan_label=plan_key.title(),
                        sector_label=(getattr(company, "industry", None) or "entreprise"),
                        start_date=(format_local_ts(trial_start, canonical_tz) or ""),
                        end_date=(format_local_ts(trial_ends_at, canonical_tz) or ""),
                        price_label=contractual_price_label,
                        recipient_verified=(getattr(owner, "email_verified_at", None) is not None),
                        locale=getattr(company, "preferred_language", None) or "fr",
                    )
                    if res in {"email_accepted", "sandbox_internal_capture"}:
                        notifs[f"email_{email_stage_to_send}_sent_at"] = now.isoformat()
                        changed = True
            except Exception:
                pass

        # Record expiration even when the first reconciliation occurs after grace.
        if state in {TRIAL_GRACE_PERIOD, ACCESS_EXPIRED} and trial_start and trial_cutoff:
            # Safely detach trial-only PaymentMethod if customer never confirmed continuation.
            trial_pm_id = str(notifs.get("trial_setup_payment_method_id") or "")
            if (
                trial_pm_id
                and not notifs.get("customer_confirmed_continuation_at")
                and not notifs.get("trial_pm_detached_at")
                and account.stripe_customer_id
            ):
                try:
                    from backend.app.config.settings import get_settings
                    from backend.app.dependencies.auth import get_account_notifier
                    from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification
                    from backend.app.services.stripe_gateway import StripeGateway

                    _st = get_settings()
                    if _st.stripe_secret_key:
                        gw = StripeGateway(_st.stripe_secret_key, automatic_tax_enabled=False)
                        detach_res = gw.detach_trial_payment_method_safely(
                            account.stripe_customer_id,
                            trial_pm_id,
                            exclude_subscription_id=account.stripe_subscription_id,
                        )
                        if detach_res.get("detached"):
                            notifs["trial_pm_detached_at"] = now.isoformat()
                            notifs["trial_pm_detach_reason"] = "unconfirmed_trial_expiry"
                            changed = True
                            dispatch_admin_commercial_notification(
                                self._db,
                                _st,
                                get_account_notifier(),
                                event_type="payment_method_detached",
                                event_key=f"pm_detached_expiry:{account.id}:{trial_pm_id}",
                                category="payment",
                                priority="commercial",
                                title=f"Moyen de paiement retiré — {company.name if company else ''}",
                                summary="Le moyen de paiement d'essai a été retiré automatiquement après expiration sans confirmation.",
                                company_id=company_id,
                                company_name=company.name if company else None,
                                details=(
                                    ("Motif", "Essai expiré sans confirmation explicite"),
                                    ("Montant prélevé", "0,00 $"),
                                    ("Autres abonnements", "Préservés intact"),
                                ),
                                safe_metadata={"plan": str(account.plan_code), "status": state, "detached": True},
                                commit=False,
                            )
                except Exception:
                    pass
            if not notifs.get("commercial_trial_expired_recorded"):
                record_commercial_event(
                    self._db, company_id=company_id, event_type="trial_expired",
                    reference=str(account.id), plan=account.plan_code, status=state,
                    interval=notifs.get("card_first_interval"), effective_at=trial_cutoff,
                )
                notifs["commercial_trial_expired_recorded"] = True
                changed = True
                try:
                    from backend.app.config.settings import get_settings
                    from backend.app.dependencies.auth import get_account_notifier
                    from backend.app.services.admin_notification_service import (
                        commercial_event_key,
                        dispatch_admin_commercial_notification,
                    )

                    dispatch_admin_commercial_notification(
                        self._db,
                        get_settings(),
                        get_account_notifier(),
                        event_type="trial_expired",
                        event_key=commercial_event_key("trial_expired", company_id, str(account.id)),
                        category="trial",
                        priority="followup",
                        title=f"Essai terminé — Décision attendue ({company.name if company else ''})",
                        summary="La période d'essai de 7 jours est expirée sans confirmation explicite ni paiement.",
                        company_id=company_id,
                        company_name=company.name if company else None,
                        details=(
                            ("Forfait essayé", str(account.plan_code)),
                            ("Statut actuel", state),
                            ("Montant prélevé", "0,00 $ (aucun prélèvement automatique)"),
                        ),
                        callout_title="Suivi commercial recommandé",
                        callout_body="Le compte passe en période de grâce / suspension tant que le client n'a pas confirmé.",
                        callout_tone="warning",
                        safe_metadata={"plan": str(account.plan_code), "status": state, "reference": str(account.id)},
                        commit=False,
                        reuse_existing_row=True,
                    )
                except Exception:
                    pass
        if changed:
            account.trial_notifications_json = notifs
            self._db.commit()

        # Compute days remaining cleanly for UI pop-ups
        grace_days_remaining = 0
        if state == TRIAL_GRACE_PERIOD and grace_cutoff is not None:
            secs = max(0, (grace_cutoff - now).total_seconds())
            grace_days_remaining = max(1, int((secs + 86399) // 86400))

        trial_days_elapsed = 0
        if state == TRIAL_ACTIVE and trial_start is not None:
            trial_days_elapsed = min(7, max(0, int((now - trial_start).total_seconds() // 86400)))

        return {
            "company_id": str(company_id),
            "lifecycle_state": state,
            "stripe_status": account.status,
            "plan_code": account.plan_code,
            "reference_timezone": canonical_tz,
            "onboarding_completed_at": _iso_utc(account.onboarding_completed_at),
            "trial_started_at": trial_start.isoformat() if trial_start else None,
            "trial_reminder_at": reminder_at.isoformat() if reminder_at else None,
            "trial_ends_at": trial_ends_at.isoformat() if trial_ends_at else None,
            "trial_cutoff_exclusive_at": trial_cutoff.isoformat() if trial_cutoff else None,
            "grace_started_at": grace_started_at.isoformat() if grace_started_at else None,
            "grace_ends_at": grace_ends_at.isoformat() if grace_ends_at else None,
            "grace_cutoff_exclusive_at": grace_cutoff.isoformat() if grace_cutoff else None,
            "access_expired_at": _iso_utc(account.access_expired_at),
            "subscription_started_at": _iso_utc(sub_started_at),
            "first_payment_confirmed_at": _iso_utc(first_paid_at),
            "billing_period_start": _iso_utc(account.billing_period_start),
            "billing_period_end": _iso_utc(account.billing_period_end or account.current_period_end),
            "next_renewal_at": _iso_utc(next_renewal_at),
            "subscription_cancelled_at": _iso_utc(account.subscription_cancelled_at),
            "price_schedule": price_schedule,
            "is_legacy_schedule": is_legacy,
            "contractual_price_label": contractual_price_label,
            "acquired_monthly_ai_credits": acquired_monthly_credits,
            "last_payment_amount_cents": last_payment_amount_cents,
            "last_payment_currency": last_payment_currency,
            "last_payment_at": _iso_utc(last_payment_at),
            "display_local": {
                "activation": format_local_ts(account.onboarding_completed_at or trial_start or sub_started_at, canonical_tz),
                "reminder_96h": format_local_ts(reminder_at, canonical_tz),
                "trial_ends": format_local_ts(trial_ends_at, canonical_tz),
                "grace_started": format_local_ts(grace_started_at, canonical_tz),
                "grace_ends": format_local_ts(grace_ends_at, canonical_tz),
                "access_expires": format_local_ts(grace_cutoff, canonical_tz),
                "next_renewal": format_local_ts(next_renewal_at, canonical_tz),
            },
            "active_popup": active_popup,
            "trial_days_elapsed": trial_days_elapsed,
            "grace_days_remaining": grace_days_remaining,
            "read_only_mode": state == TRIAL_GRACE_PERIOD,
            "operational_access_allowed": state in {TRIAL_ACTIVE, SUBSCRIPTION_ACTIVE, SUBSCRIPTION_PAST_DUE, ONBOARDING_IN_PROGRESS},
            "ai_allowed": state in {TRIAL_ACTIVE, SUBSCRIPTION_ACTIVE},
            "connectors_allowed": state in {TRIAL_ACTIVE, SUBSCRIPTION_ACTIVE},
            "has_stripe_subscription": bool(account.stripe_subscription_id),
            "trial_pm_brand": notifs.get("trial_pm_brand"),
            "trial_pm_last4": notifs.get("trial_pm_last4"),
            "trial_pm_detached_at": notifs.get("trial_pm_detached_at"),
            "counted_in_mrr": is_counted_in_paid_mrr(account),
            "data_deleted_on_expiration": False,
        }

    def acknowledge_popup(self, company_id: UUID, popup_type: str, *, now_utc: datetime | None = None) -> dict[str, Any]:
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        account = self.get_or_create_account(company_id)
        notifs = dict(account.trial_notifications_json or {})
        _, tz_name = resolve_tz(account.trial_timezone)
        tz = ZoneInfo(tz_name)
        if popup_type == "reminder_96h":
            notifs["reminder_96h_dismissed_at"] = now.isoformat()
        elif popup_type == "last_day":
            notifs["last_day_dismissed_at"] = now.isoformat()
        elif popup_type == "grace_period":
            notifs["grace_dismissed_today"] = now.astimezone(tz).date().isoformat()
        account.trial_notifications_json = notifs
        self._db.commit()
        return self.sync_state(company_id, now_utc=now)

    def confirm_paid_subscription(
        self,
        company_id: UUID,
        *,
        stripe_subscription_id: str,
        confirmed_at_utc: datetime,
        period_start_utc: datetime | None = None,
        period_end_utc: datetime | None = None,
        plan_code: str | None = None,
    ) -> BillingAccount:
        """Transition to SUBSCRIPTION_ACTIVE ONLY after verified signed Stripe webhook."""
        account = self.get_or_create_account(company_id)
        confirmed = ensure_utc(confirmed_at_utc) or datetime.now(timezone.utc)
        account.stripe_subscription_id = stripe_subscription_id
        account.status = "active"
        account.lifecycle_state = SUBSCRIPTION_ACTIVE
        if plan_code:
            account.plan_code = plan_code
        if account.first_payment_confirmed_at is None:
            account.first_payment_confirmed_at = confirmed
        if account.subscription_started_at is None:
            account.subscription_started_at = ensure_utc(period_start_utc) or confirmed
        if period_start_utc is not None:
            account.billing_period_start = ensure_utc(period_start_utc)
        if period_end_utc is not None:
            end_utc = ensure_utc(period_end_utc)
            account.billing_period_end = end_utc
            account.next_renewal_at = end_utc
            account.current_period_end = end_utc
        self._db.commit()
        return account

    def _record_notification_once(self, notifs: dict[str, Any], key: str, now_utc: datetime) -> bool:
        if notifs.get(key):
            return False
        notifs[key] = now_utc.isoformat()
        return True
