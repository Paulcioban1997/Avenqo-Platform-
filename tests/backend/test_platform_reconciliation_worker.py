from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.config.settings import Settings
from backend.app.models import (
    AuditLogEntry,
    Base,
    BillingAccount,
    Company,
    PlatformNotification,
)
from backend.app.models.base import CompanyStatus
from backend.app.services.platform_reconciliation_worker import (
    reconcile_platform_subscriptions,
    reconciliation_loop,
)


@pytest.fixture
def session_factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'platform-reconcile.db'}")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _settings(**overrides) -> Settings:
    values = {
        "AUTH_JWT_SECRET": "a" * 32,
        "ENVIRONMENT": "sandbox",
        "STRIPE_SECRET_KEY": "sk_" + "test_hourly",
        "PLATFORM_RECONCILIATION_ENABLED": True,
        "PLATFORM_RECONCILIATION_INTERVAL_SECONDS": 3600,
        "PLATFORM_RECONCILIATION_INITIAL_DELAY_SECONDS": 0,
    }
    values.update(overrides)
    return Settings(**values)


def _seed_company(session_factory) -> Company:
    with session_factory() as db:
        company = Company(
            id=uuid4(),
            name="Sandbox Subscriber",
            slug=f"sandbox-{uuid4().hex[:8]}",
            email=f"sandbox-{uuid4().hex[:8]}@example.test",
            country="CA",
            timezone="America/Toronto",
            industry="Software",
            status=CompanyStatus.ACTIVE,
            subscription_plan="base",
        )
        db.add(company)
        db.flush()
        db.add(BillingAccount(
            company_id=company.id,
            stripe_customer_id="cus_hourly",
            plan_code="base",
            status="inactive",
        ))
        db.commit()
        return company


class _Provider:
    def get_active_subscription(self, customer_id):
        assert customer_id == "cus_hourly"
        return {
            "id": "sub_hourly",
            "customer": customer_id,
            "status": "trialing",
            "trial_start": int(datetime(2026, 12, 5, tzinfo=timezone.utc).timestamp()),
            "cancel_at_period_end": False,
            "current_period_end": int(datetime(2026, 12, 12, tzinfo=timezone.utc).timestamp()),
        }

    def list_customer_invoices(self, customer_id, limit=20):
        return []


def test_hourly_reconciliation_heals_subscription_and_persists_safe_proof(session_factory):
    company = _seed_company(session_factory)
    settings = _settings()

    first = reconcile_platform_subscriptions(
        settings,
        session_factory=session_factory,
        provider=_Provider(),
    )
    second = reconcile_platform_subscriptions(
        settings,
        session_factory=session_factory,
        provider=_Provider(),
    )

    assert first["checked"] == 1
    assert first["updated"] == 1
    assert first["failed"] == 0
    assert second["checked"] == 1
    assert second["updated"] == 0
    with session_factory() as db:
        account = db.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
        assert account is not None
        assert account.stripe_subscription_id == "sub_hourly"
        assert account.status == "trialing"
        notifications = db.scalars(select(PlatformNotification)).all()
        assert len(notifications) == 1
        assert notifications[0].event_key == "stripe_subscription:sub_hourly"
        audits = db.scalars(
            select(AuditLogEntry)
            .where(AuditLogEntry.action == "platform_hourly_reconciliation")
            .order_by(AuditLogEntry.created_at)
        ).all()
        assert len(audits) == 2
        assert audits[0].safe_metadata["updated"] == 1
        assert audits[1].safe_metadata["updated"] == 0
        assert "stripe_secret_key" not in str(audits)


def test_reconciliation_refuses_non_sandbox_environment(session_factory):
    settings = _settings()
    settings.environment = "production"
    with pytest.raises(RuntimeError, match="restricted to Sandbox"):
        reconcile_platform_subscriptions(
            settings,
            session_factory=session_factory,
            provider=_Provider(),
        )


@pytest.mark.asyncio
async def test_reconciliation_loop_executes_automatically(monkeypatch):
    calls = []

    def fake_reconcile(settings):
        calls.append(settings.environment)
        return {"checked": 0, "updated": 0, "failed": 0}

    monkeypatch.setattr(
        "backend.app.services.platform_reconciliation_worker.reconcile_platform_subscriptions",
        fake_reconcile,
    )
    stop = asyncio.Event()

    async def stop_after_first_run():
        while not calls:
            await asyncio.sleep(0.001)
        stop.set()

    await asyncio.gather(
        reconciliation_loop(_settings(), stop),
        stop_after_first_run(),
    )

    assert calls == ["sandbox"]
