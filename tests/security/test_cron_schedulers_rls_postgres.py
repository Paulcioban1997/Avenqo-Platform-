"""Sandbox crons (Connector AI, Commerce reconciliation) on real PostgreSQL roles with FORCE RLS.

The API connects as ``avenqo_app`` (no BYPASSRLS, not the table owner). Every business table the
schedulers touch is FORCE RLS with ``company_id = avenqo_tenant_id()``: a query without a bound tenant
context sees zero rows. These tests drive the exact flow of the Railway cron (real HTTP call of the
cron module against the internal route) and prove that work due for several companies is claimed, that
each company is processed under its own tenant context, and that runs never duplicate or leak.
"""

from __future__ import annotations

import asyncio
import os
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import uuid4

import pytest
import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

pytestmark = pytest.mark.skipif(
    not os.getenv("AVENQO_TEST_POSTGRES_URL"), reason="Isolated PostgreSQL required"
)

ROOT = Path(__file__).resolve().parents[2]
SAFE_JWT = "test-jwt-secret-at-least-32-characters-long-safe"
SCHEDULER_TOKEN = "scheduler-" + uuid4().hex + uuid4().hex


class Database:
    def __init__(self) -> None:
        admin_url = make_url(os.environ["AVENQO_TEST_POSTGRES_URL"])
        assert admin_url.host in {"127.0.0.1", "localhost"}, "Never target a deployed database"
        self.name = "avenqo_cron_rls_" + uuid4().hex[:12]
        self.admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with self.admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{self.name}"'))
        self.url = admin_url.set(database=self.name)
        self.engine = create_engine(self.url)
        self.config = Config(str(ROOT / "alembic.ini"))
        self.config.set_main_option("script_location", str(ROOT / "alembic"))
        self._previous = os.environ.get("ALEMBIC_DATABASE_URL")
        os.environ["ALEMBIC_DATABASE_URL"] = self.url.render_as_string(hide_password=False)

    def app_engine(self, role: str = "avenqo_app"):
        """Engine whose every connection runs as ``role`` (NOBYPASSRLS), like the deployed API."""

        engine = create_engine(self.url, pool_size=10, max_overflow=10)

        @event.listens_for(engine, "connect")
        def _become_role(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute(f"SET ROLE {role}")
            cursor.close()
            dbapi_connection.commit()

        return engine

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


@pytest.fixture(scope="module")
def app_factory(pg):
    engine = pg.app_engine()
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def _new_company(session: Session, label: str):
    from backend.app.models import Company

    columns = {column["name"] for column in inspect(session.get_bind()).get_columns("companies")}
    if {"subsector_code", "ai_analysis_mode"} <= columns:
        company = Company(
            name=f"Cron {label}",
            slug=f"cron-{label}-{uuid4().hex[:8]}",
            email=f"{label}-{uuid4().hex[:6]}@example.test",
            country="Canada",
            timezone="America/Toronto",
            industry="Retail",
            subscription_plan="professional",
            ai_analysis_mode="proactive",
        )
        session.add(company)
        session.flush()
        return company

    company_id = uuid4()
    values = {
        "id": company_id,
        "name": f"Cron {label}",
        "slug": f"cron-{label}-{uuid4().hex[:8]}",
        "email": f"{label}-{uuid4().hex[:6]}@example.test",
        "billing_email": "",
        "country": "Canada",
        "timezone": "America/Toronto",
        "business_hours": "{}",
        "industry": "Retail",
        "platform_globe_visible": False,
        "region": "North America",
        "company_size": "1-10",
        "preferred_language": "fr",
        "currency_code": "USD",
        "subscription_plan": "professional",
        "status": "ACTIVE",
    }
    if "ai_analysis_mode" in columns:
        values["ai_analysis_mode"] = "proactive"
    keys = [key for key in values if key in columns]
    col_sql = ", ".join(keys)
    param_sql = ", ".join(f":{key}" for key in keys)
    session.execute(text(f"INSERT INTO companies ({col_sql}) VALUES ({param_sql})"), {k: values[k] for k in keys})
    session.flush()
    return SimpleNamespace(id=company_id)


def _seed_company(pg, label: str, *, evaluations: int = 1, connection_status: str = "READY") -> SimpleNamespace:
    """Insert one company with a connection, a dataset and due evaluations, as the table owner."""

    from backend.app.models import (
        CommerceConnection,
        ConnectorDatasetEvaluation,
        Dataset,
        DatasetEvaluationStatus,
    )

    with Session(pg.engine) as session:
        company = _new_company(session, label)
        connection = CommerceConnection(
            company_id=company.id,
            provider="shopify",
            external_account_id=f"{label}-{uuid4().hex[:8]}.myshopify.com",
            encrypted_credentials="encrypted",
            status=connection_status,
        )
        dataset = Dataset(company_id=company.id, name=f"ds-{label}", type="retail", source="/nonexistent.csv")
        session.add_all([connection, dataset])
        session.flush()
        ids = []
        for generation in range(1, evaluations + 1):
            evaluation = ConnectorDatasetEvaluation(
                company_id=company.id,
                connection_id=connection.id,
                dataset_id=dataset.id,
                dataset_generation=generation,
                changed_records=1,
                status=DatasetEvaluationStatus.PENDING,
                due_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            )
            session.add(evaluation)
            session.flush()
            ids.append(evaluation.id)
        session.commit()
        return SimpleNamespace(
            company_id=company.id, connection_id=connection.id, dataset_id=dataset.id, evaluation_ids=ids
        )


@pytest.fixture()
def clean_work(pg):
    """Each test starts from an empty scheduler workload (owner-level cleanup of test data only)."""

    with pg.engine.begin() as connection:
        connection.execute(text("DELETE FROM connector_dataset_evaluations"))
        connection.execute(text("DELETE FROM normalized_commerce_records"))
        connection.execute(text("DELETE FROM commerce_connections"))
        connection.execute(text("DELETE FROM datasets"))
        connection.execute(text("DELETE FROM companies"))
    yield


class _Dispatcher:
    """Records every call and reads the evaluation table the way the real dispatcher does."""

    def __init__(self, factory, *, fail_for: set | None = None) -> None:
        self.factory = factory
        self.fail_for = fail_for or set()
        self.calls: list[dict] = []
        self.lock = threading.Lock()

    def evaluate_connector_dataset(self, tenant, dataset_id, generation, connection_id):
        from backend.app.services.tenant_rls import apply_tenant_rls

        with self.factory() as session:
            apply_tenant_rls(session, tenant.company_id)
            visible = session.execute(
                text("SELECT DISTINCT company_id FROM connector_dataset_evaluations")
            ).scalars().all()
            dataset_company = session.execute(
                text("SELECT company_id FROM datasets WHERE id = :d"), {"d": dataset_id}
            ).scalar_one_or_none()
        with self.lock:
            self.calls.append(
                {
                    "company_id": tenant.company_id,
                    "dataset_id": dataset_id,
                    "generation": generation,
                    "visible_companies": set(visible),
                    "dataset_company": dataset_company,
                }
            )
        if tenant.company_id in self.fail_for:
            raise RuntimeError("synthetic evaluation failure")
        return {"decision": "no_action", "reason": "policy_threshold_not_met", "drift": {}, "ai_job_ids": []}


def _settings(**overrides):
    from backend.app.config.settings import Settings

    values = {
        "ENVIRONMENT": "sandbox",
        "AUTH_JWT_SECRET": SAFE_JWT,
        "CONNECTOR_AI_SCHEDULER_TOKEN": SCHEDULER_TOKEN,
    }
    values.update(overrides)
    return Settings(**values)


def _build_app(factory, dispatcher, monkeypatch, settings) -> FastAPI:
    from backend.app.database.session import get_session_factory
    from backend.app.dependencies import internal
    from backend.app.dependencies.training import get_training_dispatcher
    from backend.app.routers import internal_commerce, internal_connector_ai

    monkeypatch.setattr(internal, "get_settings", lambda: settings)
    monkeypatch.setattr(internal_connector_ai, "get_settings", lambda: settings)
    monkeypatch.setattr("backend.app.config.settings.get_settings", lambda: settings)
    app = FastAPI()

    # This minimal historical-schema integration app serves the readiness wire
    # contract the Cron now requires. Probe the real isolated PostgreSQL app
    # role and temporary storage, never an external service. Connector
    # compatibility at revision 0112 is distinct from the global /ready
    # migration-head check in the deployed API.
    @app.get("/api/v1/health")
    def _health():
        return {"status": "healthy", "environment": settings.environment}

    @app.get("/api/v1/ready")
    def _ready():
        from backend.app.services.artifact_storage_health import ArtifactStorageHealth

        with factory() as session:
            assert session.execute(text("SELECT 1")).scalar_one() == 1
        with TemporaryDirectory(prefix="cron-rls-readiness-") as storage:
            storage_result = ArtifactStorageHealth().check(Path(storage))
        return {
            "status": "ready" if storage_result.status == "ok" else "degraded",
            "database": "ok",
            "artifact_storage": storage_result.status,
        }

    app.include_router(internal_connector_ai.router, prefix="/internal")
    app.include_router(internal_commerce.router, prefix="/internal")
    app.dependency_overrides[get_session_factory] = lambda: factory
    app.dependency_overrides[get_training_dispatcher] = lambda: dispatcher
    return app


class _Server:
    def __init__(self, app: FastAPI) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.monotonic() + 15
        while not self.server.started:
            assert time.monotonic() < deadline, "uvicorn did not start"
            time.sleep(0.05)
        return self

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join(timeout=10)


def _run_connector_cron(monkeypatch, capsys, port: int, token: str = SCHEDULER_TOKEN) -> str:
    """Execute the Railway cron module exactly as the service does (stdlib HTTP POST) and return its result line."""

    from backend.app.services import connector_ai_cron_trigger

    monkeypatch.setenv("ENVIRONMENT", "sandbox")
    monkeypatch.setenv("CONNECTOR_AI_SCHEDULER_URL", f"http://127.0.0.1:{port}/internal/connector-ai/evaluate")
    monkeypatch.setenv("CONNECTOR_AI_SCHEDULER_TOKEN", token)
    monkeypatch.delenv("CRON_DRY_RUN", raising=False)
    capsys.readouterr()
    connector_ai_cron_trigger.main([])
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("AVENQO_CRON_RESULT")]
    assert len(lines) == 1, lines
    return lines[0]


def _evaluation_states(pg) -> dict:
    with pg.engine.connect() as connection:
        rows = connection.execute(
            text("SELECT company_id, status::text, decision, attempt_count FROM connector_dataset_evaluations")
        ).all()
    return {row[0]: (row[1], row[2], row[3]) for row in rows}


# ---------------------------------------------------------------------------------------------------
# Reproduction of the audit finding: why the Sandbox Connector AI cron answers claimed=0
# ---------------------------------------------------------------------------------------------------


def test_repro_without_tenant_context_avenqo_app_sees_no_due_work(pg, app_factory, clean_work):
    """(b) RLS-blind claim query: rows ARE due, but a session without tenant context sees none of them."""

    seeded = [_seed_company(pg, label) for label in ("a", "b", "c")]
    with pg.engine.connect() as owner:
        assert owner.execute(text("SELECT count(*) FROM connector_dataset_evaluations WHERE due_at <= now()")).scalar_one() == 3
    with app_factory() as session:
        assert session.execute(text("SELECT current_user")).scalar_one() == "avenqo_app"
        assert session.execute(text("SELECT count(*) FROM connector_dataset_evaluations")).scalar_one() == 0
    assert len({item.company_id for item in seeded}) == 3


def test_repro_cron_flow_claims_due_work_of_every_company(pg, app_factory, clean_work, monkeypatch, capsys):
    """Exact cron flow (HTTP POST with the scheduler token) under avenqo_app, data due for 3 companies."""

    seeded = [_seed_company(pg, label) for label in ("a", "b", "c")]
    dispatcher = _Dispatcher(app_factory)
    app = _build_app(app_factory, dispatcher, monkeypatch, _settings())
    with _Server(app) as server:
        line = _run_connector_cron(monkeypatch, capsys, server.port)
    assert "status=ok" in line and "http_status=200" in line, line
    assert "claimed=3" in line, line
    states = _evaluation_states(pg)
    assert {item.company_id for item in seeded} == set(states)
    assert all(state[0] == "COMPLETED" for state in states.values()), states


class _ReserveOnlyService:
    """Real lease (`CommerceSyncService.reserve`, FOR UPDATE) with a synchronize that never calls a provider."""

    synchronized: list = []
    delay: float = 0.0

    def __init__(self, session) -> None:
        from backend.app.services.commerce_sync_service import CommerceSyncService

        self._real = CommerceSyncService(session, None, None, None)
        self._session = session

    def reserve(self, tenant, connection_id) -> None:
        self._real.reserve(tenant, connection_id)

    async def synchronize(self, tenant, connection_id, *, reserved=False, max_pages_per_entity=None):
        from backend.app.models import CommerceConnection

        assert reserved is True
        type(self).synchronized.append((tenant.company_id, connection_id))
        await asyncio.sleep(type(self).delay)
        connection = self._session.get(CommerceConnection, connection_id)
        assert connection.company_id == tenant.company_id
        connection.status = "READY"
        connection.sync_started_at = None
        connection.error_category = None
        self._session.commit()


def _runner(factory, *, delay: float = 0.0):
    from backend.app.services.commerce_sync_runner import CommerceSyncRunner

    _ReserveOnlyService.synchronized = []
    _ReserveOnlyService.delay = delay
    return CommerceSyncRunner(factory, _ReserveOnlyService)


def test_repro_commerce_reconcile_is_rls_blind_without_tenant_context(pg, app_factory, clean_work, monkeypatch):
    """`reconcile_active` enumerates connections with `app.bypass_rls=on`, which no policy honours any more."""

    seeded = [_seed_company(pg, label) for label in ("a", "b")]
    settings = _settings(ENVIRONMENT="development")
    monkeypatch.setattr("backend.app.config.settings.get_settings", lambda: settings)
    claimed = asyncio.run(_runner(app_factory).reconcile_active())
    assert claimed == len(seeded), "reconciliation claimed nothing although two companies have a READY connection"


# ---------------------------------------------------------------------------------------------------
# Fixed behaviour: Connector AI
# ---------------------------------------------------------------------------------------------------


def _service(factory, dispatcher, **kwargs):
    from backend.app.services.connector_ai_evaluation_service import ConnectorAIEvaluationService

    kwargs.setdefault("backoff_seconds", 0)
    return ConnectorAIEvaluationService(factory, dispatcher, **kwargs)


def test_claim_works_as_cron_role_for_every_company_under_its_own_tenant(pg, app_factory, clean_work):
    seeded = [_seed_company(pg, label) for label in ("a", "b", "c")]
    dispatcher = _Dispatcher(app_factory)

    assert _service(app_factory, dispatcher).run_due() == 3

    assert {call["company_id"] for call in dispatcher.calls} == {item.company_id for item in seeded}
    for call in dispatcher.calls:
        assert call["visible_companies"] == {call["company_id"]}, "a tenant session must only see its own rows"
        assert call["dataset_company"] == call["company_id"]
    assert all(state[0] == "COMPLETED" for state in _evaluation_states(pg).values())


def test_tenant_a_failure_never_touches_tenant_b(pg, app_factory, clean_work):
    a, b = _seed_company(pg, "a"), _seed_company(pg, "b")
    dispatcher = _Dispatcher(app_factory, fail_for={a.company_id})

    assert _service(app_factory, dispatcher, backoff_seconds=3600).run_due() == 2

    states = _evaluation_states(pg)
    assert states[b.company_id][0] == "COMPLETED"
    assert states[a.company_id][0] == "FAILED" and states[a.company_id][2] == 1
    for call in dispatcher.calls:
        assert call["visible_companies"] == {call["company_id"]}


def test_double_run_never_duplicates_work(pg, app_factory, clean_work):
    _seed_company(pg, "a"), _seed_company(pg, "b")
    dispatcher = _Dispatcher(app_factory)
    service = _service(app_factory, dispatcher)

    assert service.run_due() == 2
    assert service.run_due() == 0
    assert len(dispatcher.calls) == 2


def test_concurrent_cron_runs_claim_each_evaluation_once(pg, app_factory, clean_work):
    for label in ("a", "b", "c", "d"):
        _seed_company(pg, label, evaluations=1)
    dispatcher = _Dispatcher(app_factory)
    results: list[int] = []
    barrier = threading.Barrier(4)

    def worker() -> None:
        barrier.wait()
        results.append(_service(app_factory, dispatcher).run_due())

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert sum(results) == 4, results
    assert len(dispatcher.calls) == 4
    assert len({(call["company_id"], call["dataset_id"], call["generation"]) for call in dispatcher.calls}) == 4


def test_generations_of_one_source_coalesce_to_a_single_evaluation(pg, app_factory, clean_work):
    item = _seed_company(pg, "a", evaluations=3)
    dispatcher = _Dispatcher(app_factory)

    assert _service(app_factory, dispatcher).run_due() == 1

    assert [call["generation"] for call in dispatcher.calls] == [3]
    with pg.engine.connect() as connection:
        statuses = sorted(
            connection.execute(
                text("SELECT status::text FROM connector_dataset_evaluations WHERE company_id = :c"),
                {"c": item.company_id},
            ).scalars()
        )
    assert statuses == ["COALESCED", "COALESCED", "COMPLETED"]


def test_failing_evaluation_is_retried_with_backoff_then_dead_lettered(pg, app_factory, clean_work):
    item = _seed_company(pg, "a")
    dispatcher = _Dispatcher(app_factory, fail_for={item.company_id})
    service = _service(app_factory, dispatcher, max_attempts=2, backoff_seconds=0)

    assert service.run_due() == 1
    assert service.run_due() == 1
    state = _evaluation_states(pg)[item.company_id]
    assert state == ("FAILED", "dead_letter", 2)

    assert service.run_due() == 0
    assert len(dispatcher.calls) == 2


def test_backoff_delays_the_retry_of_a_failed_evaluation(pg, app_factory, clean_work):
    item = _seed_company(pg, "a")
    dispatcher = _Dispatcher(app_factory, fail_for={item.company_id})
    service = _service(app_factory, dispatcher, max_attempts=5, backoff_seconds=3600)

    assert service.run_due() == 1
    assert service.run_due() == 0, "the retry must wait for its backoff"
    assert _evaluation_states(pg)[item.company_id][2] == 1


def test_connector_kill_switch_stops_the_route_and_the_cron(pg, app_factory, clean_work, monkeypatch, capsys):
    _seed_company(pg, "a")
    dispatcher = _Dispatcher(app_factory)
    settings = _settings(CONNECTOR_AI_SCHEDULER_ENABLED="false")
    app = _build_app(app_factory, dispatcher, monkeypatch, settings)
    with _Server(app) as server:
        with TestClient(app) as client:
            response = client.post(
                "/internal/connector-ai/evaluate", headers={"X-Avenqo-Scheduler-Token": SCHEDULER_TOKEN}
            )
        assert response.status_code == 200
        assert response.json() == {"claimed": 0, "status": "disabled"}

        monkeypatch.setenv("CONNECTOR_AI_SCHEDULER_ENABLED", "false")
        line = _run_connector_cron(monkeypatch, capsys, server.port)
    assert "status=disabled" in line and "reason=kill_switch" in line, line
    assert dispatcher.calls == []
    assert all(state[0] == "PENDING" for state in _evaluation_states(pg).values())


def test_non_ascii_and_sentinel_tokens_are_rejected_without_500(pg, app_factory, clean_work, monkeypatch):
    dispatcher = _Dispatcher(app_factory)
    app = _build_app(app_factory, dispatcher, monkeypatch, _settings())
    with TestClient(app, raise_server_exceptions=False) as client:
        for value in ("tökén-é".encode("latin-1"), "DISABLED_BY_AUDIT", "x" * 400):
            response = client.post("/internal/connector-ai/evaluate", headers={"X-Avenqo-Scheduler-Token": value})
            assert response.status_code == 401, (value, response.status_code)
        response = client.post("/internal/connector-ai/evaluate")
        assert response.status_code == 401

    sentinel_app = _build_app(app_factory, dispatcher, monkeypatch, _settings(CONNECTOR_AI_SCHEDULER_TOKEN="DISABLED_BY_AUDIT"))
    with TestClient(sentinel_app, raise_server_exceptions=False) as client:
        response = client.post(
            "/internal/connector-ai/evaluate", headers={"X-Avenqo-Scheduler-Token": "DISABLED_BY_AUDIT"}
        )
        assert response.status_code == 503


# ---------------------------------------------------------------------------------------------------
# Fixed behaviour: Commerce reconciliation
# ---------------------------------------------------------------------------------------------------


def _opt_in(pg, company_id) -> None:
    """Operator action: an owner-level session binds the tenant then inserts the opt-in row (FORCE RLS)."""

    with Session(pg.engine) as session:
        session.execute(text("SELECT set_config('app.current_company_id', :c, true)"), {"c": str(company_id)})
        session.execute(
            text("INSERT INTO company_scheduler_opt_ins (company_id, job) VALUES (:c, 'commerce_reconciliation')"),
            {"c": company_id},
        )
        session.commit()


def _connection_state(pg, connection_id):
    with pg.engine.connect() as connection:
        return connection.execute(
            text("SELECT status, reconcile_failure_count FROM commerce_connections WHERE id = :i"),
            {"i": connection_id},
        ).one()


def _sandbox_commerce(monkeypatch, **overrides):
    settings = _settings(SANDBOX_COMMERCE_SYNC_ENABLED="true", **overrides)
    monkeypatch.setattr("backend.app.config.settings.get_settings", lambda: settings)
    return settings


def test_commerce_only_opted_in_companies_are_reconciled_in_sandbox(pg, app_factory, clean_work, monkeypatch):
    a, b, c = (_seed_company(pg, label) for label in ("a", "b", "c"))
    _opt_in(pg, a.company_id)
    settings = _sandbox_commerce(monkeypatch)
    assert settings.commerce_reconciliation_requires_company_opt_in is True

    report = asyncio.run(_runner(app_factory).reconcile_report())

    assert report.claimed == 1 and report.companies == 1
    assert _ReserveOnlyService.synchronized == [(a.company_id, a.connection_id)]
    assert _connection_state(pg, b.connection_id)[0] == "READY"
    assert _connection_state(pg, c.connection_id)[0] == "READY"


def test_commerce_without_any_opt_in_does_nothing_in_sandbox(pg, app_factory, clean_work, monkeypatch):
    _seed_company(pg, "a"), _seed_company(pg, "b")
    _sandbox_commerce(monkeypatch)

    report = asyncio.run(_runner(app_factory).reconcile_report())

    assert report.claimed == 0 and report.companies == 0
    assert _ReserveOnlyService.synchronized == []


def test_commerce_dry_run_lists_candidates_and_changes_nothing(pg, app_factory, clean_work, monkeypatch):
    a, _b = _seed_company(pg, "a"), _seed_company(pg, "b")
    _opt_in(pg, a.company_id)
    _sandbox_commerce(monkeypatch)

    report = asyncio.run(_runner(app_factory).reconcile_report(dry_run=True))

    assert (report.dry_run, report.candidates, report.claimed) == (True, 1, 0)
    assert _ReserveOnlyService.synchronized == []
    assert _connection_state(pg, a.connection_id) == ("READY", 0)


def test_commerce_overlapping_runs_synchronize_a_connection_once(pg, app_factory, clean_work, monkeypatch):
    a = _seed_company(pg, "a")
    _opt_in(pg, a.company_id)
    _sandbox_commerce(monkeypatch)
    _ReserveOnlyService.synchronized = []
    reports: list = []
    barrier = threading.Barrier(2)

    def worker() -> None:
        runner = _runner(app_factory, delay=1.5)
        _ReserveOnlyService.synchronized = shared
        barrier.wait()
        reports.append(asyncio.run(runner.reconcile_report()))

    shared: list = []
    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert len(shared) == 1, shared
    assert sorted(report.claimed for report in reports) == [0, 1]
    assert sum(report.skipped for report in reports) == 1


def test_commerce_kill_switch_claims_nothing(pg, app_factory, clean_work, monkeypatch):
    a = _seed_company(pg, "a")
    _opt_in(pg, a.company_id)
    _sandbox_commerce(monkeypatch, COMMERCE_RECONCILIATION_ENABLED="false")

    report = asyncio.run(_runner(app_factory).reconcile_report())

    assert report.status == "disabled" and report.claimed == 0
    assert _ReserveOnlyService.synchronized == []


def test_commerce_sandbox_guard_still_blocks_without_the_sync_flag(pg, app_factory, clean_work, monkeypatch):
    a = _seed_company(pg, "a")
    _opt_in(pg, a.company_id)
    settings = _settings()
    monkeypatch.setattr("backend.app.config.settings.get_settings", lambda: settings)

    report = asyncio.run(_runner(app_factory).reconcile_report())

    assert report.status == "sandbox_guard" and report.claimed == 0


def test_commerce_failed_connection_backs_off_then_is_dead_lettered(pg, app_factory, clean_work, monkeypatch):
    a = _seed_company(pg, "a", connection_status="FAILED")
    _opt_in(pg, a.company_id)
    _sandbox_commerce(monkeypatch, COMMERCE_RECONCILIATION_MAX_ATTEMPTS="3", COMMERCE_RECONCILIATION_BACKOFF_SECONDS="3600")
    with pg.engine.begin() as connection:
        connection.execute(
            text("UPDATE commerce_connections SET error_category='provider_error', reconcile_failure_count=1, sync_failed_at=now() WHERE id=:i"),
            {"i": a.connection_id},
        )

    report = asyncio.run(_runner(app_factory).reconcile_report())
    assert report.claimed == 0 and report.skipped == 1, "still inside its backoff window"

    with pg.engine.begin() as connection:
        connection.execute(
            text("UPDATE commerce_connections SET reconcile_failure_count=3 WHERE id=:i"), {"i": a.connection_id}
        )
    report = asyncio.run(_runner(app_factory).reconcile_report())
    assert report.claimed == 0 and report.dead_lettered == 1
    assert _ReserveOnlyService.synchronized == []


def test_commerce_route_dry_run_over_http(pg, app_factory, clean_work, monkeypatch):
    from backend.app.dependencies.commerce import get_commerce_sync_runner

    a = _seed_company(pg, "a")
    _opt_in(pg, a.company_id)
    settings = _sandbox_commerce(monkeypatch)
    app = _build_app(app_factory, _Dispatcher(app_factory), monkeypatch, settings)
    app.dependency_overrides[get_commerce_sync_runner] = lambda: _runner(app_factory)
    with TestClient(app) as client:
        response = client.post(
            "/internal/commerce/reconcile?dry_run=true", headers={"X-Avenqo-Scheduler-Token": SCHEDULER_TOKEN}
        )
    body = response.json()
    assert response.status_code == 200, body
    assert body["dry_run"] is True and body["candidates"] == 1 and body["claimed"] == 0
    assert _ReserveOnlyService.synchronized == []


# ---------------------------------------------------------------------------------------------------
# Migration 0113: grants, FORCE RLS and non-weakening downgrade
# ---------------------------------------------------------------------------------------------------


def test_0113_opt_in_table_is_force_rls_with_minimal_grants(pg, app_factory, clean_work):
    with pg.engine.connect() as connection:
        flags = connection.execute(
            text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'company_scheduler_opt_ins'")
        ).one()
        policies = set(
            connection.execute(
                text("SELECT policyname FROM pg_policies WHERE tablename = 'company_scheduler_opt_ins'")
            ).scalars()
        )
        privileges = {
            privilege
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE")
            if connection.execute(
                text("SELECT has_table_privilege('avenqo_app', 'company_scheduler_opt_ins', :p)"), {"p": privilege}
            ).scalar_one()
        }
        platform = connection.execute(
            text("SELECT has_table_privilege('avenqo_platform', 'company_scheduler_opt_ins', 'SELECT')")
        ).scalar_one()
    assert tuple(flags) == (True, True)
    assert {"company_scheduler_opt_ins_tenant_isolation", "platform_business_deny"} <= policies
    assert privileges == {"SELECT"}
    assert platform is False


def test_0113_tenant_sees_only_its_own_opt_in_and_cannot_write(pg, app_factory, clean_work):
    from sqlalchemy.exc import ProgrammingError

    from backend.app.services.tenant_rls import apply_tenant_rls

    a, b = _seed_company(pg, "a"), _seed_company(pg, "b")
    _opt_in(pg, a.company_id)
    _opt_in(pg, b.company_id)
    with app_factory() as session:
        apply_tenant_rls(session, a.company_id)
        visible = set(session.execute(text("SELECT company_id FROM company_scheduler_opt_ins")).scalars())
    assert visible == {a.company_id}
    with app_factory() as session:
        assert session.execute(text("SELECT count(*) FROM company_scheduler_opt_ins")).scalar_one() == 0
    with app_factory() as session:
        apply_tenant_rls(session, a.company_id)
        with pytest.raises(ProgrammingError):
            session.execute(
                text("INSERT INTO company_scheduler_opt_ins (company_id, job) VALUES (:c, 'other')"),
                {"c": a.company_id},
            )


def test_0113_downgrade_keeps_isolation_and_data(pg, clean_work):
    a = _seed_company(pg, "a")
    _opt_in(pg, a.company_id)
    command.downgrade(pg.config, "0112_crm_reservation_tables")
    try:
        with pg.engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0112_crm_reservation_tables"
            flags = connection.execute(
                text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'company_scheduler_opt_ins'")
            ).one()
            assert tuple(flags) == (True, True)
            assert connection.execute(
                text("SELECT has_table_privilege('avenqo_app', 'company_scheduler_opt_ins', 'INSERT')")
            ).scalar_one() is False
            assert connection.execute(text("SELECT count(*) FROM company_scheduler_opt_ins")).scalar_one() == 1
    finally:
        command.upgrade(pg.config, "head")
    with pg.engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM company_scheduler_opt_ins")).scalar_one() == 1


def test_commerce_cron_module_dry_run_reports_candidates_through_the_result_line(
    pg, app_factory, clean_work, monkeypatch, capsys
):
    from backend.app.dependencies.commerce import get_commerce_sync_runner
    from backend.app.services import commerce_reconciliation_cron_trigger

    a = _seed_company(pg, "a")
    _opt_in(pg, a.company_id)
    settings = _sandbox_commerce(monkeypatch)
    app = _build_app(app_factory, _Dispatcher(app_factory), monkeypatch, settings)
    app.dependency_overrides[get_commerce_sync_runner] = lambda: _runner(app_factory)
    with _Server(app) as server:
        monkeypatch.setenv("ENVIRONMENT", "sandbox")
        monkeypatch.setenv("SANDBOX_COMMERCE_SYNC_ENABLED", "true")
        monkeypatch.setenv(
            "COMMERCE_RECONCILIATION_SCHEDULER_URL",
            f"http://127.0.0.1:{server.port}/internal/commerce/reconcile?dry_run=true",
        )
        monkeypatch.setenv("CONNECTOR_AI_SCHEDULER_TOKEN", SCHEDULER_TOKEN)
        capsys.readouterr()
        commerce_reconciliation_cron_trigger.main([])
        lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("AVENQO_CRON_RESULT")]
    assert len(lines) == 1, lines
    assert "status=ok" in lines[0] and "claimed=0" in lines[0] and "candidates=1" in lines[0], lines[0]
    assert "dry_run=true" in lines[0] and "http_status=200" in lines[0], lines[0]
    assert "dry_run=true" not in lines[0].split("target_path=")[1].split()[0]
    assert _ReserveOnlyService.synchronized == []


# ---------------------------------------------------------------------------------------------------
# Deploy-order safety: the code at tip must run on a database still at 0112 (0113 NOT applied)
# ---------------------------------------------------------------------------------------------------

REVISION_0112 = "0112_crm_reservation_tables"


@pytest.fixture(scope="module")
def pg0112():
    database = Database()
    try:
        command.upgrade(database.config, REVISION_0112)
        yield database
    finally:
        database.close()


@pytest.fixture(scope="module")
def app0112(pg0112):
    engine = pg0112.app_engine()
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture()
def clean_work0112(pg0112):
    with pg0112.engine.begin() as connection:
        connection.execute(text("DELETE FROM connector_dataset_evaluations"))
        connection.execute(text("DELETE FROM normalized_commerce_records"))
        connection.execute(text("DELETE FROM commerce_connections"))
        connection.execute(text("DELETE FROM datasets"))
        connection.execute(text("DELETE FROM companies"))
    yield


def _no_0113_objects(pg) -> None:
    with pg.engine.connect() as connection:
        assert connection.execute(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name = 'commerce_connections' AND column_name = 'reconcile_failure_count'"
            )
        ).scalar_one() == 0
        assert connection.execute(text("SELECT to_regclass('public.company_scheduler_opt_ins')")).scalar_one() is None


def test_0112_database_really_lacks_the_0113_objects(pg0112):
    _no_0113_objects(pg0112)


def test_0112_commerce_orm_reads_and_writes_never_mention_the_0113_column(pg0112, app0112, clean_work0112):
    """Every ordinary ORM statement on CommerceConnection (select/insert/update/refresh) keeps working."""

    from backend.app.models import CommerceConnection
    from backend.app.services.tenant_rls import apply_tenant_rls

    a = _seed_company(pg0112, "a")
    _seed_company(pg0112, "b")
    statements: list[str] = []
    engine = app0112.kw["bind"]
    listener = lambda conn, cursor, statement, params, context, many: statements.append(statement)  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        with app0112() as session:
            apply_tenant_rls(session, a.company_id)
            rows = session.scalars(select(CommerceConnection)).all()
            assert [row.id for row in rows] == [a.connection_id], "tenant scoping must still hold"
            rows[0].status = "SYNCING"
            session.commit()
            session.refresh(rows[0])
            created = CommerceConnection(
                company_id=a.company_id,
                provider="woocommerce",
                external_account_id=f"added-{uuid4().hex[:6]}.example.test",
                encrypted_credentials="encrypted",
                status="READY",
            )
            session.add(created)
            session.commit()
            assert created.created_at is not None and created.updated_at is not None
            assert len(session.scalars(select(CommerceConnection)).all()) == 2
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert statements and not [s for s in statements if "reconcile_failure_count" in s]


def test_0112_commerce_service_and_central_ai_reads_work(pg0112, app0112, clean_work0112):
    from backend.app.services.commerce_connection_service import CommerceConnectionService
    from backend.app.services.tenant_rls import apply_tenant_rls
    from shared.ai_engine.contracts import TenantContext

    a = _seed_company(pg0112, "a")
    with app0112() as session:
        apply_tenant_rls(session, a.company_id)
        service = CommerceConnectionService(session, None, None, audit=SimpleNamespace())
        tenant = TenantContext(company_id=a.company_id)
        assert [row.id for row in service.list_connections(tenant)] == [a.connection_id]
        assert service.get_connection(tenant, a.connection_id).company_id == a.company_id
    from backend.app.models import CommerceConnection

    with app0112() as session:
        apply_tenant_rls(session, a.company_id)
        # Same statement shape as the Central AI commerce/platform/voice tools.
        found = session.scalars(select(CommerceConnection).where(CommerceConnection.id.in_({a.connection_id}))).all()
        assert [row.id for row in found] == [a.connection_id]


def test_0112_reconcile_reports_migration_pending_and_touches_nothing(pg0112, app0112, clean_work0112, monkeypatch):
    a = _seed_company(pg0112, "a")
    _sandbox_commerce(monkeypatch)

    for dry_run in (False, True):
        report = asyncio.run(_runner(app0112).reconcile_report(dry_run=dry_run))
        assert report.status == "migration_pending"
        assert (report.companies, report.candidates, report.claimed, report.failed) == (0, 0, 0, 0)
    assert _ReserveOnlyService.synchronized == []
    assert _connection_state_0112(pg0112, a.connection_id) == "READY"
    _no_0113_objects(pg0112)


def test_0112_reconcile_is_migration_pending_even_without_company_opt_in_requirement(
    pg0112, app0112, clean_work0112, monkeypatch
):
    _seed_company(pg0112, "a")
    _sandbox_commerce(monkeypatch, COMMERCE_RECONCILIATION_COMPANY_OPT_IN="false")

    report = asyncio.run(_runner(app0112).reconcile_report())

    assert report.status == "migration_pending" and report.claimed == 0


def test_0112_reconcile_route_answers_200_migration_pending(pg0112, app0112, clean_work0112, monkeypatch):
    from backend.app.dependencies.commerce import get_commerce_sync_runner

    _seed_company(pg0112, "a")
    settings = _sandbox_commerce(monkeypatch)
    app = _build_app(app0112, _Dispatcher(app0112), monkeypatch, settings)
    app.dependency_overrides[get_commerce_sync_runner] = lambda: _runner(app0112)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post("/internal/commerce/reconcile", headers={"X-Avenqo-Scheduler-Token": SCHEDULER_TOKEN})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "migration_pending" and response.json()["claimed"] == 0


def test_0112_connector_ai_cron_does_not_depend_on_0113(pg0112, app0112, clean_work0112, monkeypatch, capsys):
    seeded = [_seed_company(pg0112, label) for label in ("a", "b")]
    dispatcher = _Dispatcher(app0112)
    app = _build_app(app0112, dispatcher, monkeypatch, _settings())
    with _Server(app) as server:
        line = _run_connector_cron(monkeypatch, capsys, server.port)
    assert "status=ok" in line and "claimed=2" in line, line
    with pg0112.engine.connect() as connection:
        states = connection.execute(text("SELECT company_id, status::text FROM connector_dataset_evaluations")).all()
    assert {row[0] for row in states} == {item.company_id for item in seeded}
    assert {row[1] for row in states} == {"COMPLETED"}


def test_0112_missing_opt_in_table_mid_run_degrades_to_nothing_processed(pg0112, app0112, clean_work0112, monkeypatch):
    """Even if the readiness check were bypassed (schema changed under the run), the candidate query's
    failure is contained: nothing is processed and the report says migration_pending."""

    from backend.app.services.commerce_sync_runner import CommerceSyncRunner

    _seed_company(pg0112, "a")
    _sandbox_commerce(monkeypatch)
    runner = _runner(app0112)
    monkeypatch.setattr(CommerceSyncRunner, "_scheduler_schema_ready", lambda self, required: True)

    report = asyncio.run(runner.reconcile_report())

    assert report.status == "migration_pending" and report.claimed == 0
    assert _ReserveOnlyService.synchronized == []


def test_0112_applying_0113_afterwards_enables_reconciliation_without_redeploy(
    pg0112, app0112, clean_work0112, monkeypatch
):
    a = _seed_company(pg0112, "a")
    _sandbox_commerce(monkeypatch)
    runner = _runner(app0112)
    assert asyncio.run(runner.reconcile_report()).status == "migration_pending"

    command.upgrade(pg0112.config, "head")
    _opt_in(pg0112, a.company_id)
    report = asyncio.run(runner.reconcile_report())

    assert report.status == "ok" and report.claimed == 1
    assert _ReserveOnlyService.synchronized == [(a.company_id, a.connection_id)]


def _connection_state_0112(pg, connection_id):
    with pg.engine.connect() as connection:
        return connection.execute(
            text("SELECT status FROM commerce_connections WHERE id = :i"), {"i": connection_id}
        ).scalar_one()


def _verify_report(database) -> dict:
    from scripts import sandbox_db_verify as verify

    engine = create_engine(database.url)
    try:
        return verify.run_checks(engine, database.config).as_dict()
    finally:
        engine.dispose()


def _structural_failures(report: dict) -> list[dict]:
    return [c for c in report["checks"] if c["status"] == "fail" and not c["name"].startswith("data.")]


def _check(report: dict, name: str) -> dict:
    matches = [item for item in report["checks"] if item["name"] == name]
    assert matches, f"{name} missing from {[item['name'] for item in report['checks']]}"
    return matches[0]


def test_sandbox_db_verify_reports_0113_pending_as_warning_not_failure():
    database = Database()
    try:
        command.upgrade(database.config, REVISION_0112)
        report = _verify_report(database)
    finally:
        database.close()
    assert not _structural_failures(report), _structural_failures(report)
    assert _check(report, "alembic.applied.0113_scheduler_opt_in_retry")["status"] == "warn"
    assert not [c for c in report["checks"] if "company_scheduler_opt_ins" in c["name"] and c["status"] == "fail"]


def test_sandbox_db_verify_confirms_0113_objects_and_grants(pg):
    report = _verify_report(pg)
    assert not _structural_failures(report), _structural_failures(report)
    for name in (
        "alembic.applied.0113_scheduler_opt_in_retry",
        "schema.commerce_connections.reconcile_failure_count",
        "schema.company_scheduler_opt_ins",
        "rls.company_scheduler_opt_ins",
        "grants.avenqo_app.select.company_scheduler_opt_ins",
        "grants.avenqo_app.insert.company_scheduler_opt_ins",
        "grants.avenqo_platform.select.company_scheduler_opt_ins",
    ):
        assert _check(report, name)["status"] == "pass", name
