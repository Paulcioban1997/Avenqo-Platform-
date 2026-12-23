"""Background-safe execution for commerce synchronization jobs."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import cast
from uuid import UUID

from sqlalchemy import Table, and_, or_, select, update
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models import (
    CommerceConnection,
    CommerceConnectionStatus,
    CommerceWebhookReceipt,
    Company,
    CompanySchedulerOptIn,
    CompanyStatus,
)
from backend.app.models.commerce_connection import RECONCILE_FAILURE_COUNT
from backend.app.models.company_scheduler_opt_in import COMMERCE_RECONCILIATION_JOB
from backend.app.services.commerce_sync_service import (
    CommerceSyncAlreadyRunning,
    CommerceSyncService,
)
from backend.app.services.tenant_rls import apply_tenant_rls
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)

_BACKOFF_CAP_SECONDS = 6 * 3600
_CONNECTIONS = cast(Table, CommerceConnection.__table__)
_OPT_IN_TABLE = CompanySchedulerOptIn.__tablename__


@dataclass
class ReconciliationReport:
    """Outcome of one scheduled reconciliation run (counts only, never tenant data)."""

    status: str = "ok"
    dry_run: bool = False
    companies: int = 0
    candidates: int = 0
    claimed: int = 0
    skipped: int = 0
    failed: int = 0
    dead_lettered: int = 0

    def as_payload(self) -> dict[str, int | str | bool]:
        return asdict(self)


def reconciliation_retry_delay(base_seconds: int, failure_count: int) -> timedelta:
    exponent = max(failure_count - 1, 0)
    return timedelta(seconds=min(base_seconds * (2 ** min(exponent, 16)), _BACKOFF_CAP_SECONDS))


class CommerceSyncRunner:
    """Open an independent session for work executed after the HTTP response."""

    _RECONCILABLE_STATUSES = (
        CommerceConnectionStatus.CONNECTED.value,
        CommerceConnectionStatus.SYNCING.value,
        CommerceConnectionStatus.PROCESSING.value,
        CommerceConnectionStatus.READY.value,
        CommerceConnectionStatus.ERROR.value,
        CommerceConnectionStatus.DEGRADED.value,
    )
    _NON_RETRYABLE_ERRORS = (
        "authorization_failed",
        "reauthorization_required",
        "insufficient_permissions",
    )
    # A transient provider outage or an interrupted (zombie) run must not leave a
    # connection permanently stale: such FAILED connections are retried by the
    # scheduled reconciliation. Authorization and invalid-data failures are not.
    _TRANSIENT_FAILURES = (
        "provider_temporarily_unavailable",
        "rate_limited",
        "provider_error",
        "storage_unavailable",
        "sync_failed",
    )

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        service_factory: Callable[[Session], CommerceSyncService],
    ) -> None:
        self._session_factory = session_factory
        self._service_factory = service_factory

    async def run_reserved(
        self,
        tenant: TenantContext,
        connection_id: UUID,
        max_pages_per_entity: int | None = None,
    ) -> None:
        from backend.app.config.settings import get_settings

        if not get_settings().is_commerce_sync_allowed:
            logger.warning(
                "Commerce sync job rejected: synchronization disabled by Sandbox isolation guard company=%s connection=%s",
                tenant.company_id,
                connection_id,
            )
            return
        with self._session_factory() as session:
            apply_tenant_rls(session, tenant.company_id)
            service = self._service_factory(session)
            try:
                if max_pages_per_entity is None:
                    await service.synchronize(tenant, connection_id, reserved=True)
                    await self._drain_pending_webhooks(session, service, tenant, connection_id)
                else:
                    await service.synchronize(tenant, connection_id, reserved=True, max_pages_per_entity=max_pages_per_entity)
            except Exception:
                session.rollback()
                logger.exception(
                    "Commerce sync job failed company=%s connection=%s",
                    tenant.company_id,
                    connection_id,
                )
            finally:
                session.close()

    async def run_all_reserved(
        self,
        tenant: TenantContext,
        connection_ids: Sequence[UUID] | None = None,
        max_pages_per_entity: int | None = None,
    ) -> None:
        target_ids: list[UUID] = []
        if connection_ids is None:
            with self._session_factory() as session:
                apply_tenant_rls(session, tenant.company_id)
                conns = session.scalars(
                    select(CommerceConnection.id).where(
                        CommerceConnection.company_id == tenant.company_id,
                        CommerceConnection.status != CommerceConnectionStatus.DISCONNECTED.value,
                    )
                ).all()
                target_ids = list(conns)
        else:
            target_ids = list(connection_ids)

        if not target_ids:
            return

        tasks = [
            self.run_reserved(tenant, cid, max_pages_per_entity=max_pages_per_entity)
            for cid in target_ids
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for cid, res in zip(target_ids, results):
            if isinstance(res, Exception):
                logger.error(
                    "Parallel sync error for company=%s connection=%s: %s",
                    tenant.company_id,
                    cid,
                    res,
                )

    async def initialize_woocommerce(
        self,
        tenant: TenantContext,
        connection_id: UUID,
    ) -> None:
        with self._session_factory() as session:
            apply_tenant_rls(session, tenant.company_id)
            service = self._service_factory(session)
            try:
                await service.initialize_woocommerce(tenant, connection_id)
            except Exception:
                session.rollback()
                logger.exception(
                    "WooCommerce initialization failed company=%s connection=%s",
                    tenant.company_id,
                    connection_id,
                )
            finally:
                session.close()

    async def reconcile_active(self, *, dry_run: bool = False) -> int:
        """Number of connections reserved and synchronized (0 for a dry run)."""

        return (await self.reconcile_report(dry_run=dry_run)).claimed

    async def reconcile_report(self, *, dry_run: bool = False) -> ReconciliationReport:
        """Reconcile due connections company by company.

        ``commerce_connections`` is FORCE RLS: there is no cross-company query. Companies are listed
        from the unscoped ``companies`` table (ids only); each one is then handled in its own
        tenant-bound transactions (candidates, lease via ``reserve`` = ``SELECT ... FOR UPDATE``,
        synchronization, outcome). In Sandbox/Staging only companies with a row in
        ``company_scheduler_opt_ins`` are touched. ``dry_run`` lists candidates and changes nothing.
        """

        from backend.app.config.settings import get_settings

        settings = get_settings()
        report = ReconciliationReport(dry_run=dry_run)
        if not settings.commerce_reconciliation_enabled:
            logger.warning("Commerce reconciliation skipped: kill switch COMMERCE_RECONCILIATION_ENABLED=false")
            report.status = "disabled"
            return report
        if not settings.is_commerce_sync_allowed:
            logger.info("Commerce reconciliation skipped: synchronization disabled by Sandbox isolation guard.")
            report.status = "sandbox_guard"
            return report

        opt_in_required = settings.commerce_reconciliation_requires_company_opt_in
        if not self._scheduler_schema_ready(opt_in_required):
            logger.warning(
                "Commerce reconciliation skipped: migration 0113_scheduler_opt_in_retry is not applied yet."
            )
            report.status = "migration_pending"
            return report
        budget = settings.commerce_reconciliation_batch_size
        for company_id in self._active_company_ids():
            remaining = budget - report.claimed - (report.candidates if dry_run else 0)
            if remaining <= 0:
                break
            try:
                candidates = self._company_candidates(
                    company_id,
                    opt_in_required=opt_in_required,
                    limit=remaining,
                    max_attempts=settings.commerce_reconciliation_max_attempts,
                    backoff_seconds=settings.commerce_reconciliation_backoff_seconds,
                    report=report,
                )
            except ProgrammingError:
                # The schema changed under us (column or opt-in table vanished): nothing is processed.
                logger.exception("Commerce reconciliation candidate query failed; treating as migration_pending")
                report.status = "migration_pending"
                return report
            except DBAPIError:
                # Timeout / connection error on one company: never let it stop the other companies.
                logger.exception("Commerce reconciliation candidate query failed company=%s", company_id)
                report.failed += 1
                continue
            if candidates is None:
                continue
            report.companies += 1
            report.candidates += len(candidates)
            if dry_run:
                continue
            tenant = TenantContext(company_id=company_id)
            for connection_id in candidates:
                with self._session_factory() as session:
                    apply_tenant_rls(session, company_id)
                    service = self._service_factory(session)
                    try:
                        service.reserve(tenant, connection_id)
                    except CommerceSyncAlreadyRunning:
                        report.skipped += 1
                        continue
                    except Exception:
                        logger.exception(
                            "Commerce reconciliation reservation failed company=%s connection=%s",
                            company_id,
                            connection_id,
                        )
                        report.failed += 1
                        continue
                report.claimed += 1
                await self.run_reserved(tenant, connection_id)
                if not self._record_outcome(company_id, connection_id):
                    report.failed += 1
        return report

    def _scheduler_schema_ready(self, opt_in_required: bool) -> bool:
        """True when migration 0113 is applied. Checked on every run (a positive answer is cheap and a
        negative one must flip as soon as the owner applies the migration, without a redeploy)."""

        with self._session_factory() as session:
            inspector = sa_inspect(session.get_bind())
            if not inspector.has_table(_CONNECTIONS.name):
                return False
            columns = {column["name"] for column in inspector.get_columns(_CONNECTIONS.name)}
            if RECONCILE_FAILURE_COUNT.name not in columns:
                return False
            return not opt_in_required or inspector.has_table(_OPT_IN_TABLE)

    def _active_company_ids(self) -> list[UUID]:
        with self._session_factory() as session:
            ids = list(
                session.scalars(select(Company.id).where(Company.status == CompanyStatus.ACTIVE)).all()
            )
        random.shuffle(ids)
        return ids

    def _company_candidates(
        self,
        company_id: UUID,
        *,
        opt_in_required: bool,
        limit: int,
        max_attempts: int,
        backoff_seconds: int,
        report: ReconciliationReport,
    ) -> list[UUID] | None:
        """Connection ids due for this company, or ``None`` when the company is not enabled."""

        now = datetime.now(timezone.utc)
        with self._session_factory() as session:
            apply_tenant_rls(session, company_id)
            if opt_in_required:
                opted_in = session.scalar(
                    select(CompanySchedulerOptIn.company_id).where(
                        CompanySchedulerOptIn.company_id == company_id,
                        CompanySchedulerOptIn.job == COMMERCE_RECONCILIATION_JOB,
                    )
                )
                if opted_in is None:
                    return None
            c = _CONNECTIONS.c
            rows = session.execute(
                select(c.id, c.status, c.reconcile_failure_count, c.sync_failed_at)
                .where(
                    c.company_id == company_id,
                    c.provider.in_(("shopify", "woocommerce")),
                    c.encrypted_credentials.is_not(None),
                    or_(
                        and_(
                            c.status.in_(self._RECONCILABLE_STATUSES),
                            or_(
                                c.error_category.is_(None),
                                c.error_category.notin_(self._NON_RETRYABLE_ERRORS),
                            ),
                        ),
                        and_(
                            c.status == CommerceConnectionStatus.FAILED.value,
                            or_(
                                c.error_category.is_(None),
                                c.error_category.in_(self._TRANSIENT_FAILURES),
                            ),
                        ),
                    ),
                )
                .order_by(c.id)
            ).all()
        due: list[UUID] = []
        for connection_id, status, failure_count, failed_at in rows:
            if failure_count >= max_attempts:
                report.dead_lettered += 1
                continue
            if failure_count > 0 and status == CommerceConnectionStatus.FAILED.value and failed_at is not None:
                failed_utc = failed_at if failed_at.tzinfo else failed_at.replace(tzinfo=timezone.utc)
                if failed_utc + reconciliation_retry_delay(backoff_seconds, failure_count) > now:
                    report.skipped += 1
                    continue
            if len(due) < limit:
                due.append(connection_id)
        return due

    def _record_outcome(self, company_id: UUID, connection_id: UUID) -> bool:
        """Update the consecutive-failure counter after a run. Returns False when it failed."""

        c = _CONNECTIONS.c
        scope = (c.id == connection_id, c.company_id == company_id)
        with self._session_factory() as session:
            apply_tenant_rls(session, company_id)
            row = session.execute(select(c.status, c.reconcile_failure_count).where(*scope)).first()
            if row is None:
                return True
            status, failures = row
            if status == CommerceConnectionStatus.FAILED.value:
                session.execute(
                    update(_CONNECTIONS).where(*scope).values(reconcile_failure_count=(failures or 0) + 1)
                )
                session.commit()
                return False
            if failures and status in {
                CommerceConnectionStatus.READY.value,
                CommerceConnectionStatus.COMPLETED.value,
            }:
                session.execute(update(_CONNECTIONS).where(*scope).values(reconcile_failure_count=0))
                session.commit()
            return True

    async def run_webhook(self, receipt_id: UUID) -> None:
        with self._session_factory() as session:
            receipt = session.get(CommerceWebhookReceipt, receipt_id)
            if receipt is None or receipt.status == "PROCESSED":
                return
            tenant = TenantContext(company_id=receipt.company_id)
            apply_tenant_rls(session, receipt.company_id)
            service = self._service_factory(session)
            if receipt.connection_id is None:
                return
            conn_id = receipt.connection_id
            try:
                if service.is_active(tenant, conn_id):
                    return
                if receipt.topic.lower() == "app/uninstalled":
                    self._disconnect_uninstalled(session, receipt)
                    return
                service.reserve(tenant, conn_id)
                receipt.status = "PROCESSING"
                receipt.error_category = None
                session.commit()
                await service.synchronize(
                    tenant,
                    conn_id,
                    reserved=True,
                )
                self._mark_receipts_processed(session, [receipt])
                await self._drain_pending_webhooks(
                    session,
                    service,
                    tenant,
                    conn_id,
                )
            except CommerceSyncAlreadyRunning:
                receipt.status = "RECEIVED"
                session.commit()
            except Exception:
                session.rollback()
                failed = session.get(CommerceWebhookReceipt, receipt_id)
                if failed is not None:
                    failed.status = "ERROR"
                    failed.error_category = "reconciliation_failed"
                    session.commit()
                logger.exception("Commerce webhook reconciliation failed receipt=%s", receipt_id)

    async def _drain_pending_webhooks(
        self,
        session: Session,
        service: CommerceSyncService,
        tenant: TenantContext,
        connection_id: UUID,
    ) -> None:
        while True:
            pending = list(
                session.scalars(
                    select(CommerceWebhookReceipt)
                    .where(
                        CommerceWebhookReceipt.company_id == tenant.company_id,
                        CommerceWebhookReceipt.connection_id == connection_id,
                        CommerceWebhookReceipt.status == "RECEIVED",
                    )
                    .order_by(CommerceWebhookReceipt.created_at)
                ).all()
            )
            if not pending:
                return
            uninstall = next(
                (
                    item
                    for item in pending
                    if item.topic.lower() == "app/uninstalled"
                ),
                None,
            )
            if uninstall is not None:
                self._disconnect_uninstalled(session, uninstall)
                self._mark_receipts_processed(session, pending)
                return
            service.reserve(tenant, connection_id)
            for receipt in pending:
                receipt.status = "PROCESSING"
                receipt.error_category = None
            session.commit()
            try:
                await service.synchronize(tenant, connection_id, reserved=True)
            except Exception:
                session.rollback()
                for receipt_id in (item.id for item in pending):
                    failed = session.get(CommerceWebhookReceipt, receipt_id)
                    if failed is not None:
                        failed.status = "ERROR"
                        failed.error_category = "reconciliation_failed"
                session.commit()
                raise
            self._mark_receipts_processed(session, pending)

    @staticmethod
    def _mark_receipts_processed(
        session: Session,
        receipts: list[CommerceWebhookReceipt],
    ) -> None:
        processed_at = datetime.now(timezone.utc)
        for receipt in receipts:
            from backend.app.services.live_commerce_bridge import emit_reconciled_commerce_event
            emit_reconciled_commerce_event(session, receipt)
            receipt.status = "PROCESSED"
            receipt.error_category = None
            receipt.processed_at = processed_at
        session.commit()
        for receipt in receipts:
            topic = (receipt.topic or "").lower()
            if "order" not in topic:
                continue
            try:
                from backend.app.services.automation_service import AutomationService

                AutomationService(session).dispatch(
                    receipt.company_id,
                    "shopify_order",
                    {"receipt_id": str(receipt.id), "topic": receipt.topic},
                    idempotency_key=str(receipt.id),
                )
            except Exception:
                logger.exception("Automation dispatch failed for commerce receipt=%s", receipt.id)

    @staticmethod
    def _disconnect_uninstalled(
        session: Session,
        receipt: CommerceWebhookReceipt,
    ) -> None:
        apply_tenant_rls(session, receipt.company_id)
        connection = session.scalar(
            select(CommerceConnection).where(
                CommerceConnection.id == receipt.connection_id,
                CommerceConnection.company_id == receipt.company_id,
            )
        )
        if connection is not None:
            connection.encrypted_credentials = None
            connection.status = CommerceConnectionStatus.DISCONNECTED.value
            connection.current_entity = None
            connection.error_category = None
            connection.sync_started_at = None
            connection.disconnected_at = datetime.now(timezone.utc)
            session.commit()
        receipt.status = "PROCESSED"
        receipt.error_category = None
        receipt.processed_at = datetime.now(timezone.utc)
        session.commit()
