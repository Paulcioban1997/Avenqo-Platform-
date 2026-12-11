"""Background-safe execution for commerce synchronization jobs."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models import (
    CommerceConnection,
    CommerceConnectionStatus,
    CommerceWebhookReceipt,
)
from backend.app.services.commerce_sync_service import (
    CommerceSyncAlreadyRunning,
    CommerceSyncService,
)
from backend.app.services.tenant_rls import apply_tenant_rls
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)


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

    async def reconcile_active(self) -> int:
        from backend.app.config.settings import get_settings

        if not get_settings().is_commerce_sync_allowed:
            logger.info("Commerce reconciliation skipped: synchronization disabled by Sandbox isolation guard.")
            return 0
        with self._session_factory() as session:
            apply_tenant_rls(session, UUID(int=0), bypass=True)
            candidates = list(
                session.execute(
                    select(CommerceConnection.id, CommerceConnection.company_id).where(
                        CommerceConnection.provider.in_(("shopify", "woocommerce")),
                        CommerceConnection.encrypted_credentials.is_not(None),
                        or_(
                            and_(
                                CommerceConnection.status.in_(self._RECONCILABLE_STATUSES),
                                or_(
                                    CommerceConnection.error_category.is_(None),
                                    CommerceConnection.error_category.notin_(
                                        self._NON_RETRYABLE_ERRORS
                                    ),
                                ),
                            ),
                            and_(
                                CommerceConnection.status == CommerceConnectionStatus.FAILED.value,
                                or_(
                                    CommerceConnection.error_category.is_(None),
                                    CommerceConnection.error_category.in_(self._TRANSIENT_FAILURES),
                                ),
                            ),
                        ),
                    )
                ).all()
            )

        claimed = 0
        for connection_id, company_id in candidates:
            tenant = TenantContext(company_id=company_id)
            with self._session_factory() as session:
                apply_tenant_rls(session, company_id)
                service = self._service_factory(session)
                try:
                    service.reserve(tenant, connection_id)
                except CommerceSyncAlreadyRunning:
                    continue
                except Exception:
                    logger.exception(
                        "Commerce reconciliation reservation failed company=%s connection=%s",
                        company_id,
                        connection_id,
                    )
                    continue
            claimed += 1
            await self.run_reserved(tenant, connection_id)
        return claimed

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
