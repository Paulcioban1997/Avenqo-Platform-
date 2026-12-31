"""Persist a minimal commercial audit event in the existing platform-only inbox.

This is not an email delivery receipt. The caller must derive every value from
a committed business transition or authenticated Stripe event, never from a
client-supplied payload. Insert-only tenant privileges are intentional.
"""
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models.platform_notification import PlatformNotification


_EVENT_CLASSIFICATION: dict[str, tuple[str, str]] = {
    "company_registered": ("signup", "info"),
    "trial_started": ("trial", "info"),
    "trial_activated": ("trial", "info"),
    "trial_continuation_confirmed": ("trial", "commercial"),
    "trial_declined": ("trial", "followup"),
    "trial_expired": ("trial", "followup"),
    "trial_expired_without_decision": ("trial", "followup"),
    "subscription_activated": ("payment", "commercial"),
    "payment_succeeded": ("payment", "commercial"),
    "subscription_renewed": ("payment", "commercial"),
    "payment_recovered": ("payment", "commercial"),
    "payment_failed": ("payment", "urgent"),
    "refund_issued": ("payment", "commercial"),
    "credit_pack_purchased": ("payment", "commercial"),
    "addon_purchased": ("payment", "commercial"),
    "subscription_cancelled": ("subscription", "commercial"),
    "subscription_cancellation_scheduled": ("subscription", "commercial"),
    "subscription_reactivated": ("subscription", "commercial"),
    "subscription_changed": ("subscription", "commercial"),
    "plan_upgraded": ("subscription", "commercial"),
    "plan_downgraded": ("subscription", "commercial"),
    "billing_interval_changed": ("subscription", "commercial"),
    "enterprise_quote_requested": ("quote", "opportunity"),
    "contact_inquiry_received": ("support", "action_required"),
    "company_deletion_requested": ("deletion", "action_required"),
    "contract_signed": ("contract", "commercial"),
    "contracts_dossier_completed": ("contract", "commercial"),
    "email_delivery_failed": ("email_delivery", "urgent"),
}


def record_commercial_event(
    session: Session,
    *,
    company_id: UUID,
    event_type: str,
    reference: str,
    plan: str,
    status: str,
    interval: str | None = None,
    amount_cents: int | None = None,
    currency: str | None = None,
    effective_at: datetime | None = None,
    ends_at: datetime | None = None,
    livemode: bool | None = None,
) -> None:
    """Insert once per business reference/event type without reading inbox rows."""
    metadata: dict[str, str | int | bool] = {"plan": plan, "status": status, "reference": reference[:255]}
    if interval in {"month", "year"}:
        metadata["interval"] = interval
    if amount_cents is not None:
        metadata["amount_cents"] = amount_cents
    if currency:
        metadata["currency"] = currency.upper()
    if effective_at is not None:
        metadata["effective_at"] = effective_at.isoformat()
    if ends_at is not None:
        metadata["ends_at"] = ends_at.isoformat()
    if livemode is not None:
        metadata["livemode"] = livemode
    category, priority = _EVENT_CLASSIFICATION.get(event_type, ("commercial", "info"))
    env_mode = "live" if livemode is True else "test"
    values = {
        "id": uuid4(),
        "company_id": company_id,
        "event_key": f"commercial:{event_type}:{company_id}:{sha256(reference.encode()).hexdigest()}",
        "event_type": event_type,
        "category": category,
        "priority": priority,
        "environment_mode": env_mode,
        "email_delivery_status": "recorded_only",
        "safe_metadata": metadata,
    }
    dialect = session.get_bind().dialect.name
    if dialect in {"postgresql", "sqlite"}:
        dialect_insert = pg_insert if dialect == "postgresql" else sqlite_insert
        # No conflict target or RETURNING: app role has INSERT only, no SELECT.
        session.execute(dialect_insert(PlatformNotification).values(**values).on_conflict_do_nothing())
        return
    try:
        with session.begin_nested():
            session.execute(insert(PlatformNotification).values(**values))
    except IntegrityError:
        return
