"""PMC metrics under real PostgreSQL roles, grants and FORCE RLS (migrations 0109/0110)."""

from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.skipif(
    not os.getenv("AVENQO_TEST_POSTGRES_URL"), reason="Isolated PostgreSQL required"
)

ROOT = Path(__file__).resolve().parents[2]
TABLES = (
    "platform_mrr_snapshots",
    "platform_ai_credit_snapshots",
    "platform_health_probes",
    "platform_incidents",
)
TOKEN = "pg-test-scheduler-token"


class Database:
    def __init__(self) -> None:
        admin_url = make_url(os.environ["AVENQO_TEST_POSTGRES_URL"])
        assert admin_url.host in {"127.0.0.1", "localhost"}, "Never target a deployed database"
        self.name = "avenqo_pmc_metrics_" + uuid4().hex[:12]
        self.admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with self.admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{self.name}"'))
        self.url = admin_url.set(database=self.name)
        self.engine = create_engine(self.url)
        self.config = Config(str(ROOT / "alembic.ini"))
        self.config.set_main_option("script_location", str(ROOT / "alembic"))
        self._previous = os.environ.get("ALEMBIC_DATABASE_URL")
        os.environ["ALEMBIC_DATABASE_URL"] = self.url.render_as_string(hide_password=False)
        with self.engine.begin() as connection:
            connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(64) PRIMARY KEY)"))

    def version(self) -> str:
        with self.engine.connect() as connection:
            return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()

    def close(self) -> None:
        self.engine.dispose()
        if self._previous is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = self._previous
        with self.admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{self.name}" WITH (FORCE)'))
        self.admin.dispose()


@pytest.fixture(scope="module")
def pg():
    database = Database()
    try:
        command.upgrade(database.config, "head")
        yield database
    finally:
        database.close()


def _seed(engine):
    from backend.app.models import (
        BillingAccount,
        BillingInvoice,
        Company,
        PlatformCompanyClassification,
        User,
        UserRole,
    )

    now = datetime.now(timezone.utc)
    this_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    start = (this_month - timedelta(days=1)).replace(day=1)
    start = (start - timedelta(days=1)).replace(day=1)
    with Session(engine) as db:
        company = Company(
            name="Private Fixture Inc", slug="fixture", email="private-fixture@example.test", country="CA",
            industry="Retail", timezone="UTC", subscription_plan="base",
        )
        db.add(company)
        db.flush()
        db.add(PlatformCompanyClassification(company_id=company.id, classification="commercial"))
        db.add(BillingAccount(company_id=company.id, plan_code="base", status="active"))
        cursor = start
        for _ in range(3):
            following = (cursor + timedelta(days=32)).replace(day=1)
            db.add(BillingInvoice(
                company_id=company.id, stripe_invoice_id="private-in-" + uuid4().hex, stripe_livemode=True,
                plan_code="base", status="paid", currency="cad", subtotal=2999, tax_total=450, total=3449,
                amount_due=0, amount_paid=3449, period_start=cursor, period_end=following, issued_at=cursor,
                paid_at=cursor, line_items=[], billing_details={}, tax_identifiers=[],
            ))
            cursor = following
        operator = User(
            company_id=company.id, first_name="Platform", last_name="Owner", email="platform-owner@example.test",
            password_hash=secrets.token_hex(32), role=UserRole.OWNER, is_active=True, is_platform_admin=True,
            platform_role="PLATFORM_SUPER_ADMIN",
        )
        db.add(operator)
        db.commit()
        return operator.id, company.id


@pytest.fixture(scope="module")
def seeded(pg):
    return _seed(pg.engine)


def _app(pg, operator_id, scheduler_token: str):
    from backend.app.config.settings import Settings, get_settings
    from backend.app.database import get_db
    from backend.app.dependencies.auth import get_auth_service
    from backend.app.models import User
    from backend.app.routers import internal_platform_metrics, platform_metrics

    app = FastAPI()
    app.include_router(platform_metrics.router, prefix="/api/v1")
    app.include_router(internal_platform_metrics.router, prefix="/internal")

    def database():
        session = Session(pg.engine, expire_on_commit=False)
        try:
            yield session
        finally:
            session.rollback()
            session.close()

    with Session(pg.engine, expire_on_commit=False) as loader:
        operator = loader.get(User, operator_id)
        loader.expunge(operator)
    settings = Settings(
        CONNECTOR_AI_SCHEDULER_TOKEN=scheduler_token,
        ARTIFACT_ROOT=str(Path("/tmp") / ("pmc-artifacts-" + uuid4().hex[:8])),
    )
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_service] = lambda: SimpleNamespace(
        authenticate=lambda token: (SimpleNamespace(), operator)
    )
    return app


@pytest.fixture
def client(pg, seeded, monkeypatch):
    from backend.app.config.settings import get_settings

    monkeypatch.setenv("CONNECTOR_AI_SCHEDULER_TOKEN", TOKEN)
    get_settings.cache_clear()
    operator_id, _ = seeded
    with TestClient(_app(pg, operator_id, TOKEN), raise_server_exceptions=True) as value:
        value.headers["Authorization"] = "Bearer test-only"
        yield value
    get_settings.cache_clear()


def test_tables_are_platform_only_with_force_rls_and_no_company_id(pg):
    inspector = inspect(pg.engine)
    with pg.engine.connect() as connection:
        for table in TABLES:
            assert "company_id" not in {c["name"] for c in inspector.get_columns(table)}, table
            row = connection.execute(
                text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :t"),
                {"t": table},
            ).one()
            assert tuple(row) == (True, True), table
            policies = connection.execute(
                text("SELECT policyname, roles FROM pg_policies WHERE tablename = :t"), {"t": table},
            ).all()
            assert [p[0] for p in policies] == ["platform_operator_only"], table
            assert "avenqo_platform" in str(policies[0][1]) and "avenqo_app" not in str(policies[0][1])


@pytest.mark.parametrize("table", TABLES)
def test_tenant_role_has_no_access_even_when_rls_is_bypassed_by_ownership(pg, table):
    with pg.engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("SET LOCAL ROLE avenqo_app"))
            with pytest.raises((ProgrammingError, DBAPIError)) as denied:
                connection.execute(text(f"SELECT count(*) FROM {table}"))
            assert "permission denied" in str(denied.value).lower()
        finally:
            transaction.rollback()


def test_platform_role_cannot_leak_through_a_tenant_scoped_session(pg):
    with pg.engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("SET LOCAL ROLE avenqo_platform"))
            connection.execute(text("SELECT set_config('app.platform_operator', 'off', true)"))
            assert connection.execute(text("SELECT count(*) FROM platform_health_probes")).scalar_one() == 0
            with pytest.raises((ProgrammingError, DBAPIError)):
                connection.execute(text(
                    "INSERT INTO platform_health_probes (id, component, status, source, probed_at) "
                    "VALUES (gen_random_uuid(), 'api', 'ok', 'external_cron', now())"
                ))
        finally:
            transaction.rollback()


def test_platform_role_privileges_are_minimal(pg):
    with pg.engine.connect() as connection:
        def privileges(table: str) -> set[str]:
            return {
                row[0] for row in connection.execute(text(
                    "SELECT privilege_type FROM information_schema.role_table_grants "
                    "WHERE grantee = 'avenqo_platform' AND table_name = :t"
                ), {"t": table})
            }
        assert privileges("platform_mrr_snapshots") == {"SELECT", "INSERT", "UPDATE"}
        assert privileges("platform_ai_credit_snapshots") == {"SELECT", "INSERT", "UPDATE"}
        assert privileges("platform_health_probes") == {"SELECT", "INSERT", "DELETE"}
        assert privileges("platform_incidents") == {"SELECT", "INSERT", "UPDATE"}
        for table in TABLES:
            public = connection.execute(
                text("SELECT count(*) FROM information_schema.role_table_grants WHERE grantee = 'PUBLIC' AND table_name = :t"),
                {"t": table},
            ).scalar_one()
            assert public == 0, table


def test_mrr_history_is_real_under_the_platform_role(client, seeded):
    _, company_id = seeded
    response = client.get("/api/v1/platform/metrics/mrr-history?months=4")
    assert response.status_code == 200, response.text
    body = response.json()
    commercial = body["views"]["commercial"]
    assert commercial["status"] == "stored", commercial
    current = commercial["current"]
    assert current == [{"currency": "CAD", "mrr_minor": 2999, "arr_minor": 35988, "active_subscriptions": 1}]
    assert str(company_id) not in response.text and "private-" not in response.text


@pytest.mark.parametrize("path", [
    "/api/v1/platform/metrics/availability",
    "/api/v1/platform/metrics/incidents",
    "/api/v1/platform/metrics/stats?view=commercial",
    "/api/v1/platform/metrics/stats?view=consolidated",
    "/api/v1/platform/metrics/stats?view=test",
])
def test_every_metrics_route_loads_under_the_platform_role(client, path):
    response = client.get(path)
    assert response.status_code == 200, (path, response.text)
    assert response.headers["cache-control"] == "no-store"
    assert "private-" not in response.text and "@example.test" not in response.text


def test_recorder_writes_probes_incidents_and_snapshots_under_the_platform_role(client, pg):
    headers = {"X-Avenqo-Scheduler-Token": TOKEN}
    assert client.post("/internal/platform/health-probe").status_code == 401
    failed = client.post(
        "/internal/platform/health-probe", headers=headers,
        json={"external_api": {"ok": False, "http_status": 503, "latency_ms": 12}, "run_snapshots": True},
    )
    assert failed.status_code == 200, failed.text
    assert failed.json()["incidents_opened"] == 1
    assert failed.json()["snapshots"]["mrr_snapshots_inserted"] >= 1
    repeated = client.post("/internal/platform/health-probe", headers=headers, json={"run_snapshots": True})
    assert repeated.json()["snapshots"]["mrr_snapshots_inserted"] == 0
    for _ in range(2):
        assert client.post(
            "/internal/platform/health-probe", headers=headers,
            json={"external_api": {"ok": True, "http_status": 200, "latency_ms": 20}},
        ).status_code == 200
    incidents = client.get("/api/v1/platform/metrics/incidents").json()
    assert incidents["total"] == 1 and incidents["incidents"][0]["status"] == "resolved"
    assert incidents["incidents"][0]["last_error_code"] == "http_503"
    availability = client.get("/api/v1/platform/metrics/availability").json()
    by_key = {item["key"]: item for item in availability["components"]}
    assert by_key["api"]["window"]["probes"] == 3 and by_key["api"]["window"]["down"] == 1
    assert by_key["database"]["window"]["probes"] >= 4
    history = client.get("/api/v1/platform/metrics/mrr-history?months=4").json()
    assert any(point["source"] == "snapshot" for point in history["views"]["commercial"]["series"])


def test_migrations_0109_0110_downgrade_and_upgrade_keep_data(pg):
    with pg.engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO platform_health_probes (id, component, status, source, probed_at) "
            "VALUES (gen_random_uuid(), 'database', 'ok', 'api_internal', now())"
        ))
    before = _count(pg, "platform_health_probes")
    command.downgrade(pg.config, "0108_platform_statistics_provenance")
    assert pg.version() == "0108_platform_statistics_provenance"
    assert _count(pg, "platform_health_probes") == before
    command.upgrade(pg.config, "head")
    command.upgrade(pg.config, "head")
    assert pg.version() == "0140_vendor_invoice_provenance"
    assert _count(pg, "platform_health_probes") == before


def _count(pg, table: str) -> int:
    with pg.engine.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def test_vendor_invoice_replay_concurrent_under_platform_rls(pg):
    """Two simultaneous imports under the real platform role create one line."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from backend.app.services.vendor_invoice_ledger import VendorInvoiceLine, append_invoice_line

    actor = uuid4()
    line = VendorInvoiceLine(
        period="2026-12", provider="Railway", category="Hosting", currency="USD",
        amount_minor=1200, product_center="AVENQO",
        invoice_reference="qa-" + uuid4().hex, invoice_line_reference="whole",
        cost_basis="operating_invoice",
    )
    barrier = Barrier(2)

    def import_one():
        with Session(pg.engine) as session:
            session.execute(text("SET LOCAL ROLE avenqo_platform"))
            session.execute(text("SELECT set_config('app.platform_operator', 'on', true)"))
            barrier.wait(timeout=10)
            result = append_invoice_line(session, line, actor)
            session.commit()
            return result

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = list(executor.map(lambda _: import_one(), range(2)))
    assert first.id == second.id
    assert int(first.created) + int(second.created) == 1
    with Session(pg.engine) as session:
        session.execute(text("SET LOCAL ROLE avenqo_platform"))
        session.execute(text("SELECT set_config('app.platform_operator', 'on', true)"))
        assert session.scalar(text(
            "SELECT count(*) FROM platform_infrastructure_costs WHERE import_key=:key"
        ), {"key": line.key}) == 1

