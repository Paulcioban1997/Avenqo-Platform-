from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.models import (
    Base,
    CommerceConnection,
    CommerceConnectionStatus,
    CommerceWebhookReceipt,
    Company,
)
from backend.app.services.commerce_sync_runner import CommerceSyncRunner
from backend.app.services.commerce_sync_service import CommerceSyncError, CommerceSyncService
from shared.ai_engine.contracts import TenantContext


class _ArrivingWebhookService:
    def __init__(self, session, connection: CommerceConnection) -> None:
        self._session = session
        self._connection = connection
        self.sync_calls = 0

    def reserve(self, tenant, connection_id) -> None:
        assert tenant.company_id == self._connection.company_id
        assert connection_id == self._connection.id

    async def synchronize(self, tenant, connection_id, *, reserved: bool = False) -> None:
        assert reserved is True
        self.sync_calls += 1
        if self.sync_calls <= 2:
            self._session.add(
                CommerceWebhookReceipt(
                    company_id=tenant.company_id,
                    connection_id=connection_id,
                    provider="shopify",
                    webhook_id=f"arrival-{self.sync_calls}",
                    topic="orders/updated",
                    payload_hash=f"hash-{self.sync_calls}",
                )
            )
            self._session.commit()


class _ReconciliationService:
    def __init__(self) -> None:
        self.reserved = []
        self.synchronized = []

    def reserve(self, tenant, connection_id) -> None:
        self.reserved.append((tenant.company_id, connection_id))

    async def synchronize(self, tenant, connection_id, *, reserved=False) -> None:
        assert reserved is True
        self.synchronized.append((tenant.company_id, connection_id))


class _WooSetupConnections:
    def __init__(self, connection) -> None:
        self.connection = connection
        self.degraded = None

    def get_connection(self, tenant, connection_id):
        return self.connection

    async def sync_context(self, tenant, connection_id):
        return object()

    def mark_setup_degraded(self, tenant, connection_id, *, error_category):
        self.connection.status = CommerceConnectionStatus.DEGRADED.value
        self.connection.error_category = error_category
        self.degraded = error_category


class _FailingWooConnector:
    async def test_connection(self, context):
        return True

    async def register_webhooks(self, context):
        raise RuntimeError("webhooks unavailable")


class _WooRegistry:
    def get(self, provider):
        assert provider == "woocommerce"
        return _FailingWooConnector()


@pytest.mark.asyncio
async def test_runner_drains_webhooks_arriving_during_multiple_rounds(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'commerce-runner.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = Company(
            name="Runner",
            slug="runner",
            email="runner@example.com",
            country="Canada",
            timezone="America/Toronto",
            industry="Retail",
            subscription_plan="professional",
        )
        session.add(company)
        session.flush()
        connection = CommerceConnection(
            company_id=company.id,
            provider="shopify",
            external_account_id="runner.myshopify.com",
            encrypted_credentials="unused-by-test",
            status=CommerceConnectionStatus.READY.value,
            capabilities=["orders"],
        )
        session.add(connection)
        session.flush()
        session.add(
            CommerceWebhookReceipt(
                company_id=company.id,
                connection_id=connection.id,
                provider="shopify",
                webhook_id="initial",
                topic="orders/create",
                payload_hash="initial-hash",
            )
        )
        session.commit()

        service = _ArrivingWebhookService(session, connection)
        runner = CommerceSyncRunner(factory, lambda _: service)
        await runner._drain_pending_webhooks(
            session,
            service,
            TenantContext(company_id=company.id),
            connection.id,
        )

        receipts = session.scalars(
            select(CommerceWebhookReceipt).order_by(CommerceWebhookReceipt.webhook_id)
        ).all()
        assert service.sync_calls == 3
        assert len(receipts) == 3
        assert all(receipt.status == "PROCESSED" for receipt in receipts)
        assert all(receipt.processed_at is not None for receipt in receipts)


@pytest.mark.asyncio
async def test_woocommerce_webhook_initialization_failure_is_degraded() -> None:
    connection = CommerceConnection(
        id=uuid4(),
        company_id=uuid4(),
        provider="woocommerce",
        external_account_id="https://shop.example.com",
        encrypted_credentials="encrypted",
        status=CommerceConnectionStatus.CONNECTING.value,
    )
    connections = _WooSetupConnections(connection)
    service = CommerceSyncService(None, _WooRegistry(), connections, None)

    with pytest.raises(CommerceSyncError, match="webhook initialization failed"):
        await service.initialize_woocommerce(
            TenantContext(company_id=connection.company_id),
            connection.id,
        )

    assert connection.status == CommerceConnectionStatus.DEGRADED.value
    assert connections.degraded == "webhook_registration_failed"


@pytest.mark.asyncio
async def test_reconciliation_claims_active_connections_and_skips_reauthorization(
    tmp_path,
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'commerce-reconciliation.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = Company(
            name="Reconciliation",
            slug="reconciliation",
            email="reconciliation@example.com",
            country="Canada",
            timezone="America/Toronto",
            industry="Retail",
            subscription_plan="professional",
        )
        session.add(company)
        session.flush()
        ready = CommerceConnection(
            company_id=company.id,
            provider="shopify",
            external_account_id="ready.myshopify.com",
            encrypted_credentials="encrypted",
            status=CommerceConnectionStatus.READY.value,
        )
        reauthorization = CommerceConnection(
            company_id=company.id,
            provider="woocommerce",
            external_account_id="https://reauthorize.example.com",
            encrypted_credentials="encrypted",
            status=CommerceConnectionStatus.ERROR.value,
            error_category="reauthorization_required",
        )
        session.add_all((ready, reauthorization))
        session.commit()

    service = _ReconciliationService()
    runner = CommerceSyncRunner(factory, lambda _: service)

    claimed = await runner.reconcile_active()

    assert claimed == 1
    assert service.reserved == [(company.id, ready.id)]
    assert service.synchronized == [(company.id, ready.id)]

@pytest.mark.asyncio
async def test_reconciliation_retries_transient_failures_but_not_authorization_or_invalid_data(
    tmp_path,
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'commerce-failed-retry.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = Company(
            name="Retry",
            slug="retry",
            email="retry@example.com",
            country="Canada",
            timezone="America/Toronto",
            industry="Retail",
            subscription_plan="professional",
        )
        session.add(company)
        session.flush()

        def failed(name: str, category: str | None, *, credentials: str | None = "encrypted"):
            return CommerceConnection(
                company_id=company.id,
                provider="woocommerce",
                external_account_id=f"https://{name}.example.com",
                encrypted_credentials=credentials,
                status=CommerceConnectionStatus.FAILED.value,
                error_category=category,
            )

        retried = [
            failed("outage", "provider_temporarily_unavailable"),
            failed("throttled", "rate_limited"),
            failed("provider", "provider_error"),
            failed("generic", "sync_failed"),
            failed("zombie", None),
        ]
        skipped = [
            failed("auth", "reauthorization_required"),
            failed("perms", "insufficient_permissions"),
            failed("invalid", "provider_data_invalid"),
            failed("revoked", "provider_temporarily_unavailable", credentials=None),
        ]
        session.add_all(retried + skipped)
        session.commit()

    service = _ReconciliationService()
    runner = CommerceSyncRunner(factory, lambda _: service)

    claimed = await runner.reconcile_active()

    assert claimed == len(retried)
    assert sorted(cid for _, cid in service.synchronized) == sorted(c.id for c in retried)
    assert all(company_id == company.id for company_id, _ in service.reserved)


def test_failed_connection_can_be_reserved_again(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'commerce-failed-reserve.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = Company(
            name="Reserve",
            slug="reserve",
            email="reserve@example.com",
            country="Canada",
            timezone="America/Toronto",
            industry="Retail",
            subscription_plan="professional",
        )
        session.add(company)
        session.flush()
        connection = CommerceConnection(
            company_id=company.id,
            provider="woocommerce",
            external_account_id="https://reserve.example.com",
            encrypted_credentials="encrypted",
            status=CommerceConnectionStatus.FAILED.value,
            error_category="provider_temporarily_unavailable",
        )
        session.add(connection)
        session.commit()

        service = CommerceSyncService(session, None, None, None)
        service.reserve(TenantContext(company_id=company.id), connection.id)
        session.commit()
        session.refresh(connection)

        assert connection.status == CommerceConnectionStatus.SYNCING.value
        with pytest.raises(Exception, match="already running"):
            service.reserve(TenantContext(company_id=company.id), connection.id)


def _company(session, slug: str) -> Company:
    company = Company(
        name=slug,
        slug=slug,
        email=f"{slug}@example.com",
        country="Canada",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
    )
    session.add(company)
    session.flush()
    return company


def _forbidden_factory(_session):
    raise AssertionError("no commerce service (provider call) may be built when nothing is eligible")


@pytest.mark.asyncio
async def test_reconciliation_with_nothing_eligible_builds_no_service_and_reports_zero(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'commerce-nothing.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    runner = CommerceSyncRunner(factory, _forbidden_factory)

    empty = await runner.reconcile_report()
    assert (empty.status, empty.claimed, empty.candidates) == ("ok", 0, 0)

    with factory() as session:
        company = _company(session, "idle")
        session.add_all(
            [
                CommerceConnection(
                    company_id=company.id,
                    provider="shopify",
                    external_account_id="disconnected.myshopify.com",
                    encrypted_credentials="encrypted",
                    status=CommerceConnectionStatus.DISCONNECTED.value,
                ),
                CommerceConnection(
                    company_id=company.id,
                    provider="woocommerce",
                    external_account_id="https://auth.example.com",
                    encrypted_credentials="encrypted",
                    status=CommerceConnectionStatus.ERROR.value,
                    error_category="reauthorization_required",
                ),
            ]
        )
        session.commit()

    report = await runner.reconcile_report()
    assert (report.claimed, report.candidates, report.failed) == (0, 0, 0)


@pytest.mark.asyncio
async def test_one_company_query_failure_does_not_stop_the_other_companies(tmp_path, monkeypatch) -> None:
    from sqlalchemy.exc import OperationalError

    engine = create_engine(f"sqlite:///{tmp_path / 'commerce-isolated-failure.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        broken, healthy = _company(session, "broken"), _company(session, "healthy")
        for company in (broken, healthy):
            session.add(
                CommerceConnection(
                    company_id=company.id,
                    provider="shopify",
                    external_account_id=f"{company.slug}.myshopify.com",
                    encrypted_credentials="encrypted",
                    status=CommerceConnectionStatus.READY.value,
                )
            )
        session.commit()
        broken_id, healthy_id = broken.id, healthy.id

    service = _ReconciliationService()
    runner = CommerceSyncRunner(factory, lambda _: service)
    monkeypatch.setattr(runner, "_active_company_ids", lambda: [broken_id, healthy_id])
    real_candidates = runner._company_candidates

    def flaky(company_id, **kwargs):
        if company_id == broken_id:
            raise OperationalError("SELECT 1", {}, Exception("statement timeout"))
        return real_candidates(company_id, **kwargs)

    monkeypatch.setattr(runner, "_company_candidates", flaky)

    report = await runner.reconcile_report()

    assert report.status == "ok"
    assert report.failed == 1 and report.claimed == 1
    assert service.synchronized == [(healthy_id, service.synchronized[0][1])]
    assert service.synchronized[0][0] == healthy_id
