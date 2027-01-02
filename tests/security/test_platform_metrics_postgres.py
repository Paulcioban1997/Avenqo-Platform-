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
    assert pg.version() == "0143_finance_cpa_mandates"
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



# Finance journal uses the same isolated PostgreSQL fixture (no network DB).
from datetime import date
from sqlalchemy import select
from backend.app.models.company import Company
from backend.app.models.finance_journal import FinanceBankReview, FinanceJournalAccount, FinanceJournalEntry, FinanceJournalLine, FinanceJournalPeriod
from backend.app.services.finance_journal import PostingLine, post_entry
def tenant(db, company_id):
    db.execute(text("SET LOCAL ROLE avenqo_app"))
    db.execute(text("SELECT set_config('app.current_company_id', :company, true), set_config('app.current_tenant_id', :company, true)"), {"company": str(company_id)})


def test_journal_database_isolation_balance_and_immutability(pg):
    with Session(pg.engine) as seed:
        companies = []
        for _ in range(2):
            slug = "finance-journal-" + uuid4().hex
            company = Company(name=slug, slug=slug, email=slug+"@example.test", country="CA", industry="Retail",
                timezone="UTC", subscription_plan="enterprise")
            seed.add(company)
            seed.flush()
            companies.append(company.id)
        seed.commit()
    first, second = companies
    cash, revenue, period, actor = [uuid4() for _ in range(4)]
    with Session(pg.engine) as db:
        tenant(db, first)
        db.add_all([FinanceJournalAccount(id=cash, company_id=first, code="1000", name="Cash", kind="asset", active=True),
            FinanceJournalAccount(id=revenue, company_id=first, code="4000", name="Revenue", kind="revenue", active=True),
            FinanceJournalPeriod(id=period, company_id=first, period_start=date(2027,1,1), period_end=date(2027,1,31),
                currency="CAD", minor_unit=2, closed=False)])
        db.commit()
        tenant(db, first)
        entry = post_entry(db, company_id=first, actor_id=actor, day=date(2027,1,2), currency="CAD", description="Fixture sale",
            idempotency_key="isolated-sale", lines=(PostingLine(cash, 100), PostingLine(revenue, credit_minor=100)))
        entry_id = entry.id
        db.commit()
        tenant(db, second)
        assert db.scalar(select(FinanceJournalEntry).where(FinanceJournalEntry.id == entry_id)) is None
        db.rollback()
        tenant(db, first)
        with pytest.raises(DBAPIError):
            db.execute(text("UPDATE finance_journal_entries SET description='tampered' WHERE id=:id"), {"id": entry_id})
        db.rollback()
        tenant(db, first)
        # Bypass the Python service in the isolated test only, to prove that
        # the database itself rejects an entry without its balanced lines.
        db.add(FinanceJournalEntry(company_id=first, period_id=period, entry_date=date(2027,1,2), currency="CAD",
            total_minor=100, idempotency_key="unbalanced-fixture", payload_hash="0"*64, description="Fixture only", posted_by_user_id=actor))
        with pytest.raises(DBAPIError, match="finance_journal_unbalanced"):
            db.commit()
        db.rollback()
        tenant(db, first)
        assert db.scalar(select(FinanceJournalEntry).where(FinanceJournalEntry.idempotency_key == "unbalanced-fixture")) is None
        from backend.app.services.finance_bank_review import accept_review
        line = db.scalar(select(FinanceJournalLine).where(FinanceJournalLine.entry_id == entry_id,
                                                        FinanceJournalLine.account_id == cash))
        assert line is not None
        line_id = line.id
        with pytest.raises(DBAPIError, match="finance_bank_review_evidence_mismatch"):
            db.add(FinanceBankReview(company_id=first, line_id=line_id, statement_reference=uuid4(),
                row_id="invalid", statement_day=date(2027,1,2), currency="CAD", minor_unit=2, signed_minor=99, actor_id=actor,
                decision="accepted", idempotency_key="invalid", payload_hash="0"*64))
            db.flush()
        db.rollback()
        tenant(db, first)
        review = accept_review(db, company_id=first, actor_id=actor, account_id=cash, line_id=line_id,
            statement_reference=uuid4(), row_id="valid", statement_day=date(2027,1,2), currency="CAD",
            signed_minor=100, idempotency_key="valid-review", confirmed_manual_review=True)
        review_id = review.id
        db.commit()
        tenant(db, second)
        assert db.scalar(select(FinanceBankReview).where(FinanceBankReview.id == review_id)) is None
        db.rollback()
        tenant(db, first)
        with pytest.raises(DBAPIError):
            db.execute(text("UPDATE finance_bank_reviews SET signed_minor=999 WHERE id=:id"), {"id": review_id})
        db.rollback()
        tenant(db, first)
        with pytest.raises(DBAPIError):
            db.execute(text("DELETE FROM finance_bank_reviews WHERE id=:id"), {"id": review_id})
        db.rollback()
        tenant(db, first)
        assert db.scalar(select(FinanceBankReview.signed_minor).where(FinanceBankReview.id == review_id)) == 100


def test_finance_journal_routes_permission_and_scope(pg):
    from backend.app.dependencies.auth import get_auth_service
    from backend.app.database import get_db
    from backend.app.models import User, UserRole, Module, CompanyModule, CompanyModuleStatus
    from backend.app.models.accounting import AccountingInvoice
    from backend.app.routers.accounting import router
    from sqlalchemy import select
    import json

    with Session(pg.engine, expire_on_commit=False) as db:
        companies = []
        users = {}
        for i in range(2):
            slug = "finance-api-" + uuid4().hex
            company = Company(name=slug, slug=slug, email=slug+"@example.test", country="CA",
                              timezone="UTC", industry="Services", subscription_plan="enterprise")
            db.add(company)
            db.flush()
            companies.append(company.id)
        module = db.scalar(select(Module).where(Module.code=="accounting"))
        if module is None:
            module = Module(code="accounting", name="Finance", description="Finance fixture")
            db.add(module)
            db.flush()
        db.add(CompanyModule(company_id=companies[0], module_id=module.id, activated_at=datetime.now(timezone.utc), status=CompanyModuleStatus.ACTIVE))
        for name, company_id, role, grants in [
            ("owner",companies[0],UserRole.OWNER,["accounting:read","accounting:write","ai:use","data:read"]),
            ("owner_no_ai",companies[0],UserRole.OWNER,["accounting:read","accounting:write"]),
            ("writer",companies[0],UserRole.ANALYST,["accounting:read","accounting:write"]),
            ("reader",companies[0],UserRole.VIEWER,["accounting:read"]),
            ("unrelated",companies[0],UserRole.USER,["tasks:own"]),
            ("inactive",companies[1],UserRole.OWNER,["accounting:read","accounting:write"]),
        ]:
            user=User(company_id=company_id,first_name=name,last_name="Fixture",email=name+uuid4().hex+"@example.test",
                      password_hash=secrets.token_hex(32),role=role,is_active=True,permission_grants=json.dumps(grants))
            db.add(user)
            db.flush()
            users[name]=user
        invoice = AccountingInvoice(company_id=companies[0], invoice_number="FIN-QA-1", invoice_type="receivable",
            document_nature="customer_invoice",direction="revenue",company_role="issuer_supplier",
            party_name="Synthetic fixture",issue_date=datetime(2027,1,2,tzinfo=timezone.utc),
            due_date=datetime(2027,2,1,tzinfo=timezone.utc),subtotal_amount=100.0,total_amount=115.0,
            tax_amount=15.0,paid_amount=0.0,currency="CAD",status="unpaid",is_confirmed=True,
            verification_status="approved",accounting_status="posted")
        db.add(invoice)
        db.flush()
        invoice_id = invoice.id
        db.commit()
        for user in users.values():
            db.expunge(user)

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    def db_dependency():
        with Session(pg.engine, expire_on_commit=False) as db:
            db.execute(text("SET LOCAL ROLE avenqo_app"))
            yield db
    app.dependency_overrides[get_db] = db_dependency
    app.dependency_overrides[get_auth_service] = lambda: SimpleNamespace(authenticate=lambda token:(None,users[token]))
    with TestClient(app) as client:
        base="/api/v1/accounting/journal"
        def headers(name):
            return {"Authorization":"Bearer "+name}
        assert client.get(base+"/accounts",headers=headers("unrelated")).status_code==403
        assert client.get(base+"/accounts",headers=headers("inactive")).status_code==403
        for name in ("writer","reader"):
            assert client.post(base+"/accounts",headers=headers(name),json={"code":"1000","name":"Cash","kind":"asset"}).status_code==403
        cash=client.post(base+"/accounts",headers=headers("owner"),json={"code":"1000","name":"Cash","kind":"asset"})
        revenue=client.post(base+"/accounts",headers=headers("owner"),json={"code":"4000","name":"Sales","kind":"revenue"})
        period=client.post(base+"/periods",headers=headers("owner"),json={"start":"2027-01-01","end":"2027-01-31","currency":"CAD"})
        assert cash.status_code==revenue.status_code==period.status_code==200
        tax=client.post(base+"/accounts",headers=headers("owner"),json={"code":"2100","name":"Sales tax","kind":"liability"})
        assert tax.status_code==200
        preview_payload={"accounting_day":"2027-01-02","control_account_id":cash.json()["id"],
                         "operation_account_id":revenue.json()["id"],"tax_account_id":tax.json()["id"]}
        path=base+"/invoice-previews/"+str(invoice_id)
        assert client.post(path,headers=headers("writer"),json=preview_payload).status_code==403
        preview=client.post(path,headers=headers("owner"),json=preview_payload)
        assert preview.status_code==200, preview.text
        assert preview.json()["posting_status"]=="proposal_only" and preview.json()["gross_minor"]=="11500"
        assert client.get(base+"/entries",headers=headers("reader")).json()==[]
        cash_path=base+"/cash-scenarios/"+cash.json()["id"]+"?currency=CAD"
        assert client.get(cash_path,headers=headers("reader")).status_code==403
        assert client.get(cash_path,headers=headers("writer")).status_code==403
        empty_scenario=client.get(cash_path,headers=headers("owner"))
        assert empty_scenario.status_code==200, empty_scenario.text
        assert empty_scenario.json()["status"]=="opening_balance_missing"
        assert empty_scenario.json()["bank_balance_verified"] is False
        savings_payload={"currency":"CAD","monthly_tasks":100,"baseline_minutes":30,"assisted_minutes":15,
                         "hourly_cost_minor":4000,"monthly_platform_cost_minor":19999}
        assert client.post(base+"/savings-scenario",headers=headers("writer"),json=savings_payload).status_code==403
        savings=client.post(base+"/savings-scenario",headers=headers("owner"),json=savings_payload)
        assert savings.status_code==200, savings.text
        assert savings.json()["monthly_net_capacity_scenario_minor"]=="80001"
        assert savings.json()["actual_cash_savings_verified"] is False
        payload={"day":"2027-01-02","currency":"CAD","description":"Test sale","idempotency_key":"sale",
                 "lines":[{"account_id":cash.json()["id"],"debit_minor":100},{"account_id":revenue.json()["id"],"credit_minor":100}]}
        assert client.post(base+"/entries",headers=headers("reader"),json=payload).status_code==403
        written=client.post(base+"/entries",headers=headers("writer"),json=payload)
        assert written.status_code==200, written.text
        assert client.post(base+"/entries",headers=headers("writer"),json=payload).json()["id"]==written.json()["id"]
        assert client.get(base+"/entries/"+written.json()["id"],headers=headers("reader")).status_code==200
        balance=client.get(base+"/periods/"+period.json()["id"]+"/trial-balance",headers=headers("reader"))
        assert balance.status_code==200 and balance.json()["balanced"] and balance.json()["debit_minor"]=="100"
        ledger=client.get(base+"/periods/"+period.json()["id"]+"/accounts/"+cash.json()["id"]+"/ledger",headers=headers("reader"))
        assert ledger.status_code==200 and ledger.json()["closing_minor"]=="100"
        bank_path=base+"/bank-previews/"+cash.json()["id"]
        statement={"statement_reference":str(uuid4()),"currency":"CAD","rows":[{"row_id":"1","day":"2027-01-02","signed_minor":100}]}
        assert client.post(bank_path,headers=headers("writer"),json=statement).status_code==403
        bank=client.post(bank_path,headers=headers("owner"),json=statement)
        assert bank.status_code==200, bank.text
        assert bank.json()["proposals"][0]["status"]=="manual_review"
        assert bank.json()["bank_connection_verified"] is False and bank.json()["journal_mutations"]==0
        review_payload={"account_id":cash.json()["id"],"line_id":bank.json()["proposals"][0]["candidate_line_ids"][0],
                        "statement_reference":statement["statement_reference"],"row_id":"1","day":"2027-01-02",
                        "currency":"CAD","signed_minor":100,"idempotency_key":"review-1","confirmed_manual_review":True}
        for name in ("writer","reader","inactive","unrelated"):
            assert client.post(base+"/bank-reviews",headers=headers(name),json=review_payload).status_code==403
        assert client.post(base+"/bank-reviews",headers=headers("owner"),
                           json={**review_payload,"confirmed_manual_review":False}).status_code==422
        reviewed=client.post(base+"/bank-reviews",headers=headers("owner"),json=review_payload)
        assert reviewed.status_code==200, reviewed.text
        reviewed_data=reviewed.json()
        assert reviewed_data["decision"]=="accepted" and reviewed_data["bank_payment_verified"] is False
        assert reviewed_data["journal_mutations"]==0
        assert client.post(base+"/bank-reviews",headers=headers("owner"),json=review_payload).json()["id"]==reviewed_data["id"]
        assert client.post(base+"/bank-reviews",headers=headers("owner"),
                           json={**review_payload,"idempotency_key":"second-review"}).status_code==409
        assert len(client.get(base+"/bank-reviews",headers=headers("owner")).json())==1
        assert client.get(base+"/bank-reviews",headers=headers("reader")).status_code==403
        withdrawal=client.post(base+"/bank-reviews/"+reviewed_data["id"]+"/withdraw",headers=headers("owner"),
                               json={"idempotency_key":"withdraw-1","confirmed_manual_review":True})
        assert withdrawal.status_code==200, withdrawal.text
        assert withdrawal.json()["prior_id"]==reviewed_data["id"]
        assert client.get(base+"/bank-reviews",headers=headers("owner")).json()==[]
        assert len(client.get(base+"/bank-reviews?include_history=true",headers=headers("owner")).json())==2
        report=client.get(base+"/periods/"+period.json()["id"]+"/financial-movements",headers=headers("reader"))
        assert report.status_code==200 and report.json()["net_income_minor"]=="100"
        # Same deterministic report through the existing provider-neutral agent tool.
        import asyncio
        from dataclasses import replace
        from uuid import UUID
        from backend.app.ai.tools.business.finance_journal_tools import GetPostedJournalMovementsTool, JournalPeriodArgs
        from backend.app.ai.tools.contracts import ToolExecutionContext
        from backend.app.ai.tools.registry import ToolRegistry
        from shared.ai_engine.contracts import TenantContext
        with Session(pg.engine) as agent_db:
            tenant(agent_db, companies[0])
            owner_id = users["owner"].id
            tool = GetPostedJournalMovementsTool(agent_db)
            registry = ToolRegistry()
            registry.register(tool)
            context = ToolExecutionContext(TenantContext(companies[0], owner_id), owner_id,
                frozenset({"ai:use", "data:read", "accounting:read"}), "journal-agent-fixture")
            args = JournalPeriodArgs(period_id=UUID(period.json()["id"]))
            outcome = asyncio.run(tool.run(context, args))
            assert outcome.success and outcome.data["net_income_minor"]=="100"
            assert "accounts" not in outcome.data and outcome.metadata["read_only"] is True
            # Context claims are insufficient when the persisted user grants lack AI access.
            restricted_id = users["owner_no_ai"].id
            restricted_context = replace(context, tenant=TenantContext(companies[0], restricted_id),
                                         user_id=restricted_id)
            restricted = asyncio.run(tool.run(restricted_context, args))
            assert not restricted.success and restricted.error == "finance_access_denied"
            assert not asyncio.run(tool.run(replace(context, voice_path=True), args)).success
            assert not asyncio.run(tool.run(replace(context, permissions=frozenset({"ai:use"})), args)).success
            assert not asyncio.run(tool.run(context, JournalPeriodArgs(period_id=uuid4()))).success
        assert client.post(base+"/periods/"+period.json()["id"]+"/close",headers=headers("writer")).status_code==403
        assert client.post(base+"/periods/"+period.json()["id"]+"/close",headers=headers("owner")).status_code==200
        payload["idempotency_key"]="after-close"
        assert client.post(base+"/entries",headers=headers("writer"),json=payload).status_code==409






def test_cpa_invitation_report_scope_and_audit_under_real_postgres(pg):
    """Isolated PG: mandate is not a tenant switch, no cross-tenant report or audit."""
    from datetime import date
    from sqlalchemy import select
    from backend.app.models import Company, CompanyMembership, CompanyModule, CompanyModuleStatus, Module, User, UserRole
    from backend.app.models.billing import BillingAccount
    from backend.app.models.finance_accountant_mandate import FinanceAccountantMandate, FinanceCPAEvent
    from backend.app.services.finance_cpa_mandate import invite_existing_accountant, accept_portal_invitation, read_portal_movements, revoke_mandate, list_owner_mandates
    from backend.app.services.finance_journal import create_account, open_period, post_entry, PostingLine, JournalError
    from backend.app.services.tenant_rls import apply_tenant_rls
    from backend.app.services.auth_service import AuthService, AuthenticationError
    import json

    now = datetime.now(timezone.utc)
    companies, actors, periods = [], [], []
    with Session(pg.engine) as seed:
        module = seed.scalar(select(Module).where(Module.code=="accounting"))
        if module is None:
            module=Module(code="accounting",name="Finance",description="CPA fixture");seed.add(module);seed.flush()
        for n, amount in enumerate((12345, 99999)):
            slug="cpa-pg-"+uuid4().hex
            company=Company(name=slug,slug=slug,email=slug+"@example.test",country="CA",timezone="UTC",industry="Services",subscription_plan="enterprise")
            seed.add(company);seed.flush()
            user=User(company_id=company.id,first_name="CPA",last_name="Fixture",email=slug+"@example.test",password_hash=secrets.token_hex(32),role=UserRole.OWNER,is_active=True,email_verified_at=now,
                      permission_grants=json.dumps(["users:manage","accounting:read","accounting:write"]))
            seed.add(user);seed.flush();companies.append(company.id);actors.append(user.id)
            seed.add(BillingAccount(company_id=company.id,plan_code="enterprise",status="active",billing_mode="test"))
            seed.add(CompanyModule(company_id=company.id,module_id=module.id,activated_at=now,status=CompanyModuleStatus.ACTIVE))
            apply_tenant_rls(seed,company.id,bypass=False)
            cash=create_account(seed,company_id=company.id,code="1000",name="Cash",kind="asset")
            sales=create_account(seed,company_id=company.id,code="4000",name="Sales",kind="revenue")
            periods.append(open_period(seed,company_id=company.id,start=date(2027,1,1),end=date(2027,1,31),currency="CAD").id)
            post_entry(seed,company_id=company.id,actor_id=user.id,day=date(2027,1,2),currency="CAD",description="Fixture sale",idempotency_key="sale",lines=(PostingLine(cash.id,amount),PostingLine(sales.id,credit_minor=amount)))
        seed.commit()

    client, source = companies; owner, accountant = actors
    with Session(pg.engine) as db:
        tenant(db,client);apply_tenant_rls(db,client,bypass=False)
        row=invite_existing_accountant(db,company_id=client,owner_id=owner,accountant_id=accountant,duration_days=30,request_key="cpa-issue",now=now)
        mandate_id=row.id;db.commit()
        # SET LOCAL ROLE expires on commit. Re-enter the app role before
        # asserting the read path; an administrative connection proves nothing.
        tenant(db,client);apply_tenant_rls(db,client,bypass=False)
        assert db.execute(text("SELECT current_user")).scalar_one()=="avenqo_app"
        assert list_owner_mandates(db,company_id=client,owner_id=owner,now=now)["items"][0]["mandate_id"]==str(mandate_id)
    args=dict(source_company_id=source,company_id=client,actor_id=accountant,mandate_id=mandate_id,period_id=periods[0],now=now)
    with Session(pg.engine) as db:
        tenant(db,source);apply_tenant_rls(db,source,bypass=False)
        assert list_owner_mandates(db,company_id=source,owner_id=accountant,now=now)["items"]==[]
        with pytest.raises(ValueError,match="access_denied"):
            list_owner_mandates(db,company_id=client,owner_id=accountant,now=now)
        assert db.scalar(select(FinanceAccountantMandate).where(FinanceAccountantMandate.id==mandate_id)) is None
        with pytest.raises(ValueError,match="access_denied"):
            read_portal_movements(db,**args)
        assert db.execute(text("SELECT avenqo_tenant_id()")).scalar_one()==source
        accept_portal_invitation(db,source_company_id=source,company_id=client,actor_id=accountant,mandate_id=mandate_id,now=now)
        db.commit()
    with Session(pg.engine) as db:
        tenant(db,source);apply_tenant_rls(db,source,bypass=False)
        report=read_portal_movements(db,**args)
        assert report["revenue_minor"]==report["net_income_minor"]=="12345"
        assert db.execute(text("SELECT avenqo_tenant_id()")).scalar_one()==source
        assert db.scalar(select(FinanceCPAEvent.id).where(FinanceCPAEvent.mandate_id==mandate_id)) is None
        with pytest.raises(JournalError,match="period_not_found"):
            read_portal_movements(db,**(args|{"period_id":periods[1]}))
        assert db.execute(text("SELECT avenqo_tenant_id()")).scalar_one()==source
        assert db.get(User,accountant).company_id==source
        db.commit()
    with Session(pg.engine) as db:
        tenant(db,client);apply_tenant_rls(db,client,bypass=False)
        events=db.scalars(select(FinanceCPAEvent).where(FinanceCPAEvent.mandate_id==mandate_id)).all()
        assert sorted(x.action for x in events)==["accepted","issued","report_read"]
        # Even a SQL statement under the legitimate tenant application role
        # must not edit the agreed terms or undo the accountant's acceptance.
        for statement in (
            "UPDATE finance_accountant_mandates SET expires_at=expires_at + interval '1 day' WHERE id=:id",
            "UPDATE finance_accountant_mandates SET accepted_at=NULL WHERE id=:id",
            "DELETE FROM finance_accountant_mandates WHERE id=:id",
        ):
            with pytest.raises(DBAPIError):
                with db.begin_nested():
                    db.execute(text(statement),{"id":mandate_id})
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                db.execute(text("UPDATE finance_cpa_events SET action='revoked' WHERE mandate_id=:id"),{"id":mandate_id})
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                db.execute(text("UPDATE company_memberships SET is_external_accountant=false WHERE company_id=:cid AND user_id=:uid"),{"cid":client,"uid":accountant})
        db.commit()
    with Session(pg.engine) as seed:
        seed.scalar(select(BillingAccount).where(BillingAccount.company_id==client)).status="past_due"
        seed.commit()
    with Session(pg.engine) as db:
        tenant(db,source);apply_tenant_rls(db,source,bypass=False)
        with pytest.raises(ValueError,match="subscription_inactive"):
            read_portal_movements(db,**args)
        assert db.execute(text("SELECT avenqo_tenant_id()")).scalar_one()==source
    with Session(pg.engine) as db:
        tenant(db,client);apply_tenant_rls(db,client,bypass=False)
        revoke_mandate(db,company_id=client,mandate_id=mandate_id,owner_id=owner,now=now+timedelta(seconds=1));db.commit()
        tenant(db,client);apply_tenant_rls(db,client,bypass=False)
        assert db.execute(text("SELECT current_user")).scalar_one()=="avenqo_app"
        assert list_owner_mandates(db,company_id=client,owner_id=owner,now=now+timedelta(seconds=1))["items"][0]["state"]=="revoked"
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                db.execute(text("UPDATE finance_accountant_mandates SET revoked_at=NULL, revoked_by=NULL WHERE id=:id"),{"id":mandate_id})
    with Session(pg.engine) as db:
        tenant(db,source);apply_tenant_rls(db,source,bypass=False)
        with pytest.raises(ValueError,match="access_denied"):
            read_portal_movements(db,**args)
        assert db.execute(text("SELECT avenqo_tenant_id()")).scalar_one()==source

