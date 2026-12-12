"""Super Admin endpoints under the real PostgreSQL avenqo_platform role.

SQLite tests cannot see column grants or RLS policies, so every allowlisted
platform route is exercised here against an isolated database at Alembic head.
"""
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
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.skipif(
    not os.getenv("AVENQO_TEST_POSTGRES_URL"), reason="Isolated PostgreSQL required"
)


@pytest.fixture(scope="module")
def platform_pg():
    from backend.app.models.crm import CRMClient
    from backend.app.models import (
        BillingAccount,
        BillingInvoice,
        Company,
        CompanyModule,
        Module,
        PlatformCompanyClassification,
        TenantAICreditBalance,
        User,
        UserRole,
    )

    admin_url = make_url(os.environ["AVENQO_TEST_POSTGRES_URL"])
    assert admin_url.host in {"127.0.0.1", "localhost"}, "Never target a deployed database"
    name = "avenqo_platform_admin_" + uuid4().hex[:12]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    target = admin_url.set(database=name)
    previous = os.environ.get("ALEMBIC_DATABASE_URL")
    os.environ["ALEMBIC_DATABASE_URL"] = target.render_as_string(hide_password=False)
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    engine = create_engine(target)
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(64) PRIMARY KEY)"))
        command.upgrade(config, "head")
        now = datetime.now(timezone.utc)
        with Session(engine) as db:
            companies = []
            for suffix, plan in (("alpha", "base"), ("beta", "professional")):
                company = Company(
                    name="Fixture " + suffix, slug=suffix, email=f"private-{suffix}@example.test",
                    country="CA", city="Montréal", latitude=45.5, longitude=-73.56,
                    platform_globe_visible=True, timezone="America/Montreal",
                    industry="Garage", subscription_plan=plan,
                )
                db.add(company)
                db.flush()
                companies.append(company)
                db.add(User(
                    company_id=company.id, first_name="Owner", last_name=suffix,
                    email=f"owner-{suffix}@example.test", password_hash=secrets.token_hex(32),
                    last_login=now - timedelta(days=1),
                ))
                db.add(BillingAccount(company_id=company.id, plan_code=plan, status="active"))
                db.add(TenantAICreditBalance(
                    company_id=company.id, monthly_period=now.strftime("%Y-%m"), monthly_used=1200,
                ))
                db.add(CRMClient(
                    company_id=company.id, first_name="Private", last_name="Customer-" + suffix,
                    email=f"customer-{suffix}@example.test",
                ))
            module = db.query(Module).filter_by(code="crm").one_or_none()
            if module is None:
                module = Module(code="crm", name="CRM fixture")
                db.add(module)
                db.flush()
            db.add(CompanyModule(
                company_id=companies[1].id, module_id=module.id, status="active", activated_at=now,
            ))
            db.add(PlatformCompanyClassification(company_id=companies[1].id, classification="commercial"))
            db.add(BillingInvoice(
                company_id=companies[1].id, stripe_invoice_id="private-provider-id", status="paid",
                currency="cad", subtotal=4999, total=4999, amount_due=0, amount_paid=4999,
                paid_at=now, stripe_livemode=True, issued_at=now,
            ))
            operator = User(
                company_id=companies[0].id, first_name="Platform", last_name="Owner",
                email="platform-owner@example.test", password_hash=secrets.token_hex(32),
                role=UserRole.OWNER, is_active=True, is_platform_admin=True,
                platform_role="PLATFORM_SUPER_ADMIN",
            )
            db.add(operator)
            db.commit()
            operator_id = operator.id
            company_ids = [company.id for company in companies]
        yield engine, operator_id, company_ids
    finally:
        engine.dispose()
        if previous is None:
            os.environ.pop("ALEMBIC_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL"] = previous
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def platform_client(platform_pg):
    from backend.app.database import get_db
    from backend.app.dependencies.auth import get_auth_service
    from backend.app.models import User
    from backend.app.routers import auth, platform_admin

    engine, operator_id, company_ids = platform_pg
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(platform_admin.router, prefix="/api/v1")

    def database():
        session = Session(engine, expire_on_commit=False)
        try:
            yield session
        finally:
            session.rollback()
            session.close()

    with Session(engine, expire_on_commit=False) as loader:
        operator = loader.get(User, operator_id)
        loader.expunge(operator)
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_auth_service] = lambda: SimpleNamespace(
        authenticate=lambda token: (SimpleNamespace(), operator)
    )
    with TestClient(app, raise_server_exceptions=True) as client:
        client.headers["Authorization"] = "Bearer test-only"
        yield client, company_ids


@pytest.mark.parametrize("path", [
    "/api/v1/platform/overview",
    "/api/v1/platform/command",
    "/api/v1/platform/catalog",
    "/api/v1/platform/notifications",
])
def test_every_super_admin_read_route_loads_under_platform_role(platform_client, path):
    client, _ = platform_client
    response = client.get(path)
    assert response.status_code == 200, (path, response.text)
    assert response.headers["cache-control"] == "no-store"


def test_overview_returns_saas_metadata_without_private_fields(platform_client):
    client, company_ids = platform_client
    body = client.get("/api/v1/platform/overview").json()
    assert body["companies_count"] == 2
    assert body["company_classifications"]["commercial"] == 1
    assert body["avenqo_collected_revenue"] == [{"currency": "CAD", "amount_minor": 4999}]
    rows = {row["id"]: row for row in body["companies"]}
    assert set(rows) == {str(company_id) for company_id in company_ids}
    assert rows[str(company_ids[1])]["enabled_modules"] == ["crm"]
    assert all(row["account_status"] for row in rows.values())
    assert all(row["globe_visible"] is True for row in rows.values())
    assert all(row["ai_credits_used"] == 1200 for row in rows.values())
    serialized = str(body)
    for private in ("private-", "owner-", "Customer-", "private-provider-id"):
        assert private not in serialized


def test_overview_reports_unsourced_company_fields_as_unavailable(platform_client):
    client, _ = platform_client
    body = client.get("/api/v1/platform/overview").json()
    assert body["financial_data_limits"]["last_activity"] == "not_connected"
    assert body["financial_data_limits"]["account_status"] == "connected"
    assert body["financial_data_limits"]["sector_code"] == "connected"
    assert all("sector_code" in row for row in body["companies"])
    assert all(row["last_activity_at"] is None for row in body["companies"])


def test_overview_still_loads_before_account_status_grant_is_applied(platform_pg, platform_client):
    engine, _, _ = platform_pg
    client, _ = platform_client
    with engine.begin() as connection:
        connection.execute(text("REVOKE SELECT (status) ON companies FROM avenqo_platform"))
    try:
        response = client.get("/api/v1/platform/overview")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["financial_data_limits"]["account_status"] == "not_granted"
        assert all(row["account_status"] is None for row in body["companies"])
    finally:
        with engine.begin() as connection:
            connection.execute(text("GRANT SELECT (status) ON companies TO avenqo_platform"))


def test_overview_still_loads_before_sector_code_grant_is_applied(platform_pg, platform_client):
    engine, _, _ = platform_pg
    client, _ = platform_client
    with engine.begin() as connection:
        connection.execute(text("REVOKE SELECT (sector_code) ON companies FROM avenqo_platform"))
    try:
        response = client.get("/api/v1/platform/overview")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["financial_data_limits"]["sector_code"] == "not_granted"
        assert all(row["sector_code"] is None for row in body["companies"])
    finally:
        with engine.begin() as connection:
            connection.execute(text("GRANT SELECT (sector_code) ON companies TO avenqo_platform"))


def test_command_projects_overview_and_keeps_unsourced_metrics_closed(platform_client):
    client, _ = platform_client
    body = client.get("/api/v1/platform/command").json()
    assert body["read_only"] is True and body["business_access"] is False
    assert body["revenue"]["status"] == "stored"
    assert body["mrr"]["status"] == "stored"
    assert body["mrr"]["amounts"] == [{"currency": "CAD", "amount_minor": 4999}]
    assert body["arr"]["amounts"] == [{"currency": "CAD", "amount_minor": 59988}]
    for slot in ("infrastructure_costs", "ai_model_costs"):
        assert body[slot]["amounts"] == []
        assert body[slot]["status"] != "stored"


def test_statistics_split_views_under_platform_role(platform_client):
    client, company_ids = platform_client
    statistics = client.get("/api/v1/platform/overview").json()["statistics"]
    assert statistics["schema"] == "platform_statistics_v2"
    assert set(statistics["views"]) == {"commercial", "test", "consolidated"}
    commercial = statistics["views"]["commercial"]
    assert commercial["money"]["revenue_commercial_live"] == [{"currency": "CAD", "amount_minor": 4999}]
    assert commercial["companies"]["total"] == 1
    assert statistics["recurring"]["mrr"]["amounts"] == [{"currency": "CAD", "amount_minor": 4999}]
    assert statistics["infrastructure_costs"]["status"] == "unavailable"
    unclassified = next(
        row for row in client.get("/api/v1/platform/overview").json()["companies"]
        if row["id"] == str(company_ids[0])
    )
    assert "unclassified_excluded_from_commercial" in unclassified["diagnostics"]


def test_infrastructure_costs_roundtrip_under_platform_role(platform_pg, platform_client):
    client, _ = platform_client
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    created = client.post("/api/v1/platform/infrastructure-costs", json={
        "period": period, "provider": "Railway", "category": "API", "currency": "cad", "amount_minor": 2500,
    })
    assert created.status_code == 201, created.text
    infra = client.get("/api/v1/platform/overview").json()["statistics"]["infrastructure_costs"]
    assert infra["status"] == "stored"
    assert {"currency": "CAD", "amount_minor": 2500} in infra["current_month"]
    exported = client.get("/api/v1/platform/reports/export?view=commercial&kind=summary")
    assert exported.status_code == 200
    assert "private-" not in exported.text


def test_statistics_degrade_before_migration_0106_grants(platform_pg, platform_client):
    engine, _, _ = platform_pg
    client, _ = platform_client
    with engine.begin() as connection:
        connection.execute(text(
            "REVOKE SELECT (period_start, period_end, tax_total, plan_code) "
            "ON billing_invoices FROM avenqo_platform"
        ))
        connection.execute(text("REVOKE SELECT ON platform_infrastructure_costs FROM avenqo_platform"))
    try:
        response = client.get("/api/v1/platform/overview")
        assert response.status_code == 200, response.text
        infra = response.json()["statistics"]["infrastructure_costs"]
        assert infra["status"] == "not_granted"
    finally:
        with engine.begin() as connection:
            connection.execute(text(
                "GRANT SELECT (period_start, period_end, tax_total, plan_code) "
                "ON billing_invoices TO avenqo_platform"
            ))
            connection.execute(text("GRANT SELECT ON platform_infrastructure_costs TO avenqo_platform"))


def test_platform_role_still_cannot_read_tenant_business_rows(platform_pg):
    from backend.app.services.tenant_rls import apply_platform_rls

    engine, operator_id, _ = platform_pg
    with Session(engine) as db:
        apply_platform_rls(db, operator_id)
        assert db.scalar(text("SELECT current_user")) == "avenqo_platform"
        for forbidden in (
            "SELECT * FROM companies",
            "SELECT email FROM companies",
            "SELECT last_login FROM users",
            "SELECT first_name FROM crm_clients",
            "SELECT stripe_invoice_id FROM billing_invoices",
            "SELECT * FROM accounting_invoices",
        ):
            with pytest.raises(DBAPIError) as denied:
                db.execute(text(forbidden))
            assert getattr(denied.value.orig, "pgcode", None) == "42501", forbidden
            db.rollback()
