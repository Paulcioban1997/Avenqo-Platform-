"""Hourly Sandbox reconciliation for Stripe subscription state and notifications."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from backend.app.ai.usage.policy import AIQuotaPolicy
from backend.app.ai.usage.service import AIUsageService
from backend.app.config.settings import Settings
from backend.app.database.session import SessionLocal
from backend.app.dependencies.auth import get_account_notifier
from backend.app.models import AuditLogEntry, BillingAccount, Company
from backend.app.services.billing_service import BillingService
from backend.app.services.stripe_gateway import BillingProvider, StripeGateway

logger = logging.getLogger("avenqo.platform.reconciliation")
_worker_lock = asyncio.Lock()


def _account_snapshot(account: BillingAccount) -> tuple[Any, ...]:
    def timestamp(value: datetime | None) -> float | None:
        if value is None:
            return None
        normalized = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
        return normalized.timestamp()

    return (
        account.stripe_customer_id,
        account.stripe_subscription_id,
        account.status,
        timestamp(account.current_period_end),
        account.cancel_at_period_end,
        timestamp(account.trial_started_at),
    )


def reconcile_platform_subscriptions(
    settings: Settings,
    *,
    session_factory: sessionmaker = SessionLocal,
    provider: BillingProvider | None = None,
) -> dict[str, Any]:
    if settings.environment.lower() != "sandbox":
        raise RuntimeError("Platform subscription reconciliation is restricted to Sandbox")
    if provider is None:
        if not settings.stripe_secret_key:
            raise RuntimeError("Stripe Sandbox is not configured")
        provider = StripeGateway(
            settings.stripe_secret_key,
            automatic_tax_enabled=settings.stripe_automatic_tax_enabled,
        )

    started_at = datetime.now(timezone.utc)
    with session_factory() as discovery:
        company_ids = list(discovery.scalars(
            select(Company.id)
            .join(BillingAccount, BillingAccount.company_id == Company.id)
            .where(BillingAccount.stripe_customer_id.is_not(None))
            .order_by(Company.id)
        ))

    checked = 0
    updated = 0
    failed = 0
    for company_id in company_ids:
        try:
            with session_factory() as db:
                company = db.get(Company, company_id)
                account = db.scalar(
                    select(BillingAccount).where(BillingAccount.company_id == company_id)
                )
                if company is None or account is None:
                    continue
                before = _account_snapshot(account)
                service = BillingService(
                    db,
                    provider,
                    settings,
                    AIUsageService(
                        db,
                        AIQuotaPolicy(settings),
                        settings.avenqo_provider_cost_per_credit_usd,
                        settings.ai_credit_reservation_ttl_minutes,
                    ),
                    get_account_notifier(),
                )
                refreshed = service.refresh_stripe_payment_evidence(company)
                after = _account_snapshot(refreshed)
                checked += 1
                if after != before:
                    updated += 1
        except Exception:
            failed += 1
            logger.exception("platform_reconciliation_company_failed company_id=%s", company_id)

    completed_at = datetime.now(timezone.utc)
    result = {
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "checked": checked,
        "updated": updated,
        "failed": failed,
    }
    with session_factory() as audit_db:
        audit_db.add(AuditLogEntry(
            actor_user_id=None,
            action="platform_hourly_reconciliation",
            target_type="sandbox_platform",
            target_id="stripe_subscriptions",
            company_id=None,
            safe_metadata=result,
        ))
        if audit_db.get_bind().dialect.name == "postgresql":
            audit_db.execute(
                text("""
                    INSERT INTO platform_reconciliation_status
                        (id, last_reconciliation_at, checked, updated, failed)
                    VALUES (1, :completed_at, :checked, :updated, :failed)
                    ON CONFLICT (id) DO UPDATE SET
                        last_reconciliation_at = EXCLUDED.last_reconciliation_at,
                        checked = EXCLUDED.checked,
                        updated = EXCLUDED.updated,
                        failed = EXCLUDED.failed
                """),
                {
                    "completed_at": completed_at,
                    "checked": checked,
                    "updated": updated,
                    "failed": failed,
                },
            )
        audit_db.commit()
    return result


async def reconciliation_loop(settings: Settings, stop_event: asyncio.Event) -> None:
    interval = settings.platform_reconciliation_interval_seconds
    initial_delay = settings.platform_reconciliation_initial_delay_seconds
    logger.info(
        "platform_reconciliation_worker_started interval_seconds=%d initial_delay=%.1f",
        interval,
        initial_delay,
    )
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=initial_delay)
        return
    except asyncio.TimeoutError:
        pass

    while not stop_event.is_set():
        if _worker_lock.locked():
            logger.warning("platform_reconciliation_skipped_already_in_progress")
        else:
            async with _worker_lock:
                try:
                    result = await asyncio.to_thread(reconcile_platform_subscriptions, settings)
                    logger.info(
                        "platform_reconciliation_success checked=%d updated=%d failed=%d",
                        result["checked"],
                        result["updated"],
                        result["failed"],
                    )
                except Exception:
                    logger.exception("platform_reconciliation_failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue
