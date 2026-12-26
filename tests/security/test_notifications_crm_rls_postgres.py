"""Migrations 0111 (platform_notifications RLS) and 0112 (CRM/reservation tables) on real PostgreSQL roles."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.skipif(
    not os.getenv("AVENQO_TEST_POSTGRES_URL"), reason="Isolated PostgreSQL required"
)

ROOT = Path(__file__).resolve().parents[2]
R0110 = "0110_platform_health_probes"
R0111 = "0111_platform_notifications_rls"
R0112 = "0112_crm_reservation_tables"
R_HEAD = "0130_phase91_platform_ceo_rpcs_and_test_webhook_rls"
CRM_TABLES = ("crm_leads", "crm_contacts", "crm_opportunities", "crm_activities", "product_reservations")
DENIED = (ProgrammingError, DBAPIError)

_COMPANY = text(
    "INSERT INTO companies (id, name, slug, email, billing_email, country, timezone, business_hours, industry, "
    "region, company_size, preferred_language, currency_code, subscription_plan, status, created_at, updated_at) "
    "VALUES (:id, :name, :slug, :email, :email, 'CA', 'America/Montreal', '{}', 'Retail', 'North America', "
    "'1-10', 'fr', 'CAD', 'base', 'ACTIVE', now(), now())"
)
_NOTIFICATION = text(
    "INSERT INTO platform_notifications (id, event_key, event_type, company_id, safe_metadata) "
    "VALUES (gen_random_uuid(), :key, 'subscription_created', :cid, CAST('{\"status\": \"active\"}' AS json))"
)
_LEAD = text(
    "INSERT INTO crm_leads (id, company_id, first_name, last_name, email, source, status, score, "
    "estimated_value, conversion_probability, extra_data) "
    "VALUES (gen_random_uuid(), :cid, 'A', 'B', 'a@example.test', 'web', 'new', 50, 0, 0.2, CAST('{}' AS json))"
)


class Database:
    def __init__(self) -> None:
        admin_url = make_url(os.environ["AVENQO_TEST_POSTGRES_URL"])
        assert admin_url.host in {"127.0.0.1", "localhost"}, "Never target a deployed database"
        self.name = "avenqo_rls_0111_" + uuid4().hex[:12]
        self.admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with self.admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{self.name}"'))
        self.url = admin_url.set(database=self.name)
        self.engine = create_engine(self.url)
        self.config = Config(str(ROOT / "alembic.ini"))
        self.config.set_main_option("script_location", str(ROOT / "alembic"))
        self._previous = os.environ.get("ALEMBIC_DATABASE_URL")
        os.environ["ALEMBIC_DATABASE_URL"] = self.url.render_as_string(hide_password=False)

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


@pytest.fixture(scope="module")
def tenants(pg):
    ids = {"a": uuid4(), "b": uuid4()}
    with pg.engine.begin() as connection:
        for key, company_id in ids.items():
            connection.execute(_COMPANY, {"id": company_id, "name": f"Co {key}", "slug": f"co-{key}-{company_id.hex[:6]}", "email": f"{key}@example.test"})
        connection.execute(_NOTIFICATION, {"key": "stripe_subscription:sub_a", "cid": ids["a"]})
        connection.execute(_NOTIFICATION, {"key": "stripe_subscription:sub_b", "cid": ids["b"]})
    return ids


def _as_role(connection, role: str, *, company_id=None, platform: bool = False, bypass: bool = False) -> None:
    connection.execute(text(f"SET LOCAL ROLE {role}"))
    connection.execute(
        text(
            "SELECT set_config('app.current_company_id', :cid, true), set_config('app.current_tenant_id', :cid, true), "
            "set_config('app.bypass_rls', :bypass, true), set_config('app.platform_operator', :platform, true)"
        ),
        {"cid": str(company_id or ""), "bypass": "on" if bypass else "off", "platform": "on" if platform else "off"},
    )


def _rolled_back(pg, role: str, **context):
    connection = pg.engine.connect()
    transaction = connection.begin()
    _as_role(connection, role, **context)
    return connection, transaction


def _privileges(connection, table: str, grantee: str) -> set[str]:
    return {
        row[0] for row in connection.execute(
            text("SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = :g AND table_name = :t"),
            {"g": grantee, "t": table},
        )
    }


def test_0111_forces_rls_with_minimal_grants_and_two_policies(pg):
    with pg.engine.connect() as connection:
        flags = connection.execute(
            text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'platform_notifications'")
        ).one()
        assert tuple(flags) == (True, True)
        policies = {
            row[0]: (row[1], row[2]) for row in connection.execute(
                text("SELECT policyname, cmd, roles::text FROM pg_policies WHERE tablename = 'platform_notifications'")
            )
        }
        assert set(policies) == {"platform_operator_read", "tenant_insert_own_company"}
        assert policies["platform_operator_read"][0] == "SELECT" and "avenqo_platform" in policies["platform_operator_read"][1]
        assert policies["tenant_insert_own_company"][0] == "INSERT" and "avenqo_app" in policies["tenant_insert_own_company"][1]
        assert _privileges(connection, "platform_notifications", "avenqo_app") == {"INSERT"}
        assert _privileges(connection, "platform_notifications", "PUBLIC") == set()
        columns = connection.execute(text(
            "SELECT DISTINCT privilege_type FROM information_schema.column_privileges "
            "WHERE grantee = 'avenqo_platform' AND table_name = 'platform_notifications'"
        )).scalars().all()
        assert columns == ["SELECT"]


@pytest.mark.parametrize("statement", [
    "SELECT count(*) FROM platform_notifications",
    "SELECT event_key FROM platform_notifications",
    "UPDATE platform_notifications SET event_type = 'tampered'",
    "DELETE FROM platform_notifications",
])
def test_tenant_role_cannot_read_rewrite_or_delete_notifications(pg, tenants, statement):
    connection, transaction = _rolled_back(pg, "avenqo_app", company_id=tenants["a"])
    try:
        with pytest.raises(DENIED) as denied:
            connection.execute(text(statement))
        assert "permission denied" in str(denied.value).lower()
    finally:
        transaction.rollback()
        connection.close()


def test_tenant_role_can_only_insert_for_its_own_bound_company(pg, tenants):
    connection, transaction = _rolled_back(pg, "avenqo_app", company_id=tenants["a"])
    try:
        connection.execute(_NOTIFICATION, {"key": "stripe_subscription:new_a", "cid": tenants["a"]})
        connection.execute(text("SAVEPOINT cross_tenant"))
        with pytest.raises(DENIED) as violation:
            connection.execute(_NOTIFICATION, {"key": "stripe_subscription:new_b", "cid": tenants["b"]})
        assert "row-level security" in str(violation.value).lower()
    finally:
        transaction.rollback()
        connection.close()

    connection, transaction = _rolled_back(pg, "avenqo_app")
    try:
        with pytest.raises(DENIED):
            connection.execute(_NOTIFICATION, {"key": "stripe_subscription:no_ctx", "cid": tenants["a"]})
    finally:
        transaction.rollback()
        connection.close()

    connection, transaction = _rolled_back(pg, "avenqo_app", company_id=tenants["a"], platform=True)
    try:
        with pytest.raises(DENIED):
            connection.execute(_NOTIFICATION, {"key": "stripe_subscription:plat_on_app", "cid": tenants["a"]})
    finally:
        transaction.rollback()
        connection.close()


def test_platform_role_reads_every_notification_only_in_operator_context(pg, tenants):
    connection, transaction = _rolled_back(pg, "avenqo_platform", platform=True)
    try:
        rows = connection.execute(text(
            "SELECT n.event_key, c.name FROM platform_notifications n JOIN companies c ON c.id = n.company_id "
            "ORDER BY n.event_key"
        )).all()
        assert [row[0] for row in rows] == ["stripe_subscription:sub_a", "stripe_subscription:sub_b"]
        for statement in (
            "UPDATE platform_notifications SET event_type = 'tampered'",
            "DELETE FROM platform_notifications",
        ):
            connection.execute(text("SAVEPOINT s"))
            with pytest.raises(DENIED):
                connection.execute(text(statement))
            connection.execute(text("ROLLBACK TO SAVEPOINT s"))
        with pytest.raises(DENIED):
            connection.execute(_NOTIFICATION, {"key": "stripe_subscription:plat", "cid": tenants["a"]})
    finally:
        transaction.rollback()
        connection.close()

    connection, transaction = _rolled_back(pg, "avenqo_platform", platform=False)
    try:
        assert connection.execute(text("SELECT count(*) FROM platform_notifications")).scalar_one() == 0
    finally:
        transaction.rollback()
        connection.close()


def test_billing_service_records_notifications_idempotently_as_the_tenant_role(pg, tenants):
    from backend.app.services.billing_service import BillingService
    from backend.app.services.tenant_rls import apply_tenant_rls

    session = Session(pg.engine)
    try:
        session.execute(text("SET LOCAL ROLE avenqo_app"))
        apply_tenant_rls(session, tenants["a"])
        service = SimpleNamespace(_session=session)
        for _ in range(2):
            BillingService._record_subscription_notification(
                service, company_id=tenants["a"], subscription_id="sub_idempotent", status="active", plan_code="base",
            )
        session.flush()
        session.execute(text("RESET ROLE"))
        count = session.execute(
            text("SELECT count(*) FROM platform_notifications WHERE event_key = 'stripe_subscription:sub_idempotent'")
        ).scalar_one()
        assert count == 1
    finally:
        session.rollback()
        session.close()


def test_0112_tables_have_company_id_force_rls_and_standard_policies(pg):
    with pg.engine.connect() as connection:
        for table in CRM_TABLES:
            assert connection.execute(text(
                "SELECT count(*) FROM information_schema.columns WHERE table_name = :t AND column_name = 'company_id' "
                "AND is_nullable = 'NO'"
            ), {"t": table}).scalar_one() == 1, table
            flags = connection.execute(
                text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :t"), {"t": table}
            ).one()
            assert tuple(flags) == (True, True), table
            policies = {row[0] for row in connection.execute(
                text("SELECT policyname FROM pg_policies WHERE tablename = :t"), {"t": table}
            )}
            assert policies == {f"{table}_tenant_isolation", "platform_business_deny"}, table
            assert _privileges(connection, table, "avenqo_app") == {"SELECT", "INSERT", "UPDATE", "DELETE"}, table
            assert _privileges(connection, table, "avenqo_platform") == set(), table
            assert _privileges(connection, table, "PUBLIC") == set(), table


def test_0112_tenant_rows_are_isolated_and_invisible_to_platform(pg, tenants):
    with pg.engine.begin() as connection:
        connection.execute(_LEAD, {"cid": tenants["a"]})

    connection, transaction = _rolled_back(pg, "avenqo_app", company_id=tenants["a"])
    try:
        assert connection.execute(text("SELECT count(*) FROM crm_leads")).scalar_one() == 1
        with pytest.raises(DENIED) as violation:
            connection.execute(_LEAD, {"cid": tenants["b"]})
        assert "row-level security" in str(violation.value).lower()
    finally:
        transaction.rollback()
        connection.close()

    connection, transaction = _rolled_back(pg, "avenqo_app", company_id=tenants["b"])
    try:
        assert connection.execute(text("SELECT count(*) FROM crm_leads")).scalar_one() == 0
        assert connection.execute(text("DELETE FROM crm_leads")).rowcount == 0
    finally:
        transaction.rollback()
        connection.close()

    connection, transaction = _rolled_back(pg, "avenqo_app")
    try:
        assert connection.execute(text("SELECT count(*) FROM crm_leads")).scalar_one() == 0
    finally:
        transaction.rollback()
        connection.close()

    connection, transaction = _rolled_back(pg, "avenqo_platform", platform=True)
    try:
        with pytest.raises(DENIED):
            connection.execute(text("SELECT count(*) FROM crm_leads"))
    finally:
        transaction.rollback()
        connection.close()


def test_0111_and_0112_downgrade_keep_isolation_and_data_and_reupgrade_is_idempotent(pg, tenants):
    command.downgrade(pg.config, R0110)
    assert pg.version() == R0110
    with pg.engine.connect() as connection:
        for table in ("platform_notifications", *CRM_TABLES):
            flags = connection.execute(
                text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :t"), {"t": table}
            ).one()
            assert tuple(flags) == (True, True), table
        assert connection.execute(text("SELECT count(*) FROM platform_notifications")).scalar_one() >= 2
        assert connection.execute(text("SELECT count(*) FROM crm_leads")).scalar_one() == 1
    command.upgrade(pg.config, "head")
    command.upgrade(pg.config, "head")
    assert pg.version() == R_HEAD
    with pg.engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM crm_leads")).scalar_one() == 1
        assert _privileges(connection, "platform_notifications", "avenqo_app") == {"INSERT"}


def test_0112_secures_tables_that_historic_create_all_already_made():
    from backend.app.models import Base

    database = Database()
    try:
        command.upgrade(database.config, R0111)
        company_id = uuid4()
        with database.engine.begin() as connection:
            connection.execute(_COMPANY, {"id": company_id, "name": "Legacy", "slug": "legacy", "email": "l@example.test"})
        for name in ("crm_leads", "product_reservations"):
            Base.metadata.tables[name].create(database.engine)
        with database.engine.begin() as connection:
            connection.execute(_LEAD, {"cid": company_id})
            assert connection.execute(text(
                "SELECT relforcerowsecurity FROM pg_class WHERE relname = 'crm_leads'"
            )).scalar_one() is False
        command.upgrade(database.config, "head")
        assert database.version() == R_HEAD
        with database.engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM crm_leads")).scalar_one() == 1
            for table in CRM_TABLES:
                assert connection.execute(
                    text("SELECT relforcerowsecurity FROM pg_class WHERE relname = :t"), {"t": table}
                ).scalar_one() is True, table
    finally:
        database.close()
