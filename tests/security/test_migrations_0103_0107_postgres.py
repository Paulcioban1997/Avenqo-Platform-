"""Alembic 0103-0107 on real PostgreSQL: upgrade paths, downgrade safety, grants and RLS.

Every test builds its own throw-away database on the isolated test server
(never a deployed one). SQLite cannot see column grants, FORCE RLS or policies,
so these are the proofs that the migrations leave the Sandbox schema correct:

- fresh database: base -> head, and head applied twice (idempotent);
- existing database: 0102 -> head with legacy rows preserved, step by step;
- downgrade is data-safe (columns and rows survive) and re-upgrade works;
- platform role column grants are exactly the intended ones;
- tenant tables keep FORCE RLS; the verification script detects regressions;
- the verification script is read-only in check mode and refuses production.
"""
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.skipif(
    not os.getenv("AVENQO_TEST_POSTGRES_URL"), reason="Isolated PostgreSQL required"
)

ROOT = Path(__file__).resolve().parents[2]
R0102 = "0102_platform_self_mfa"
R0103 = "0103_platform_company_account_status"
R0104 = "0104_company_sector_profile"
R0105 = "0105_user_ui_preferences"
R0106 = "0106_platform_self_ui_preferences"
R0107 = "0107_users_platform_self_row_rls"
R_HEAD = "0130_phase91_platform_ceo_rpcs_and_test_webhook_rls"

_COMPANY = text(
    "INSERT INTO companies (id, name, slug, email, billing_email, country, timezone, business_hours, industry, "
    "region, company_size, preferred_language, currency_code, subscription_plan, status, created_at, updated_at) "
    "VALUES (:id, :name, :slug, :email, :email, 'CA', 'America/Montreal', '{}', :industry, 'North America', "
    "'1-10', 'fr', 'CAD', 'base', 'ACTIVE', now(), now())"
)
_USER = text(
    "INSERT INTO users (id, company_id, first_name, last_name, email, password_hash, role, is_active, "
    "is_platform_admin, created_at, updated_at) VALUES (:id, :cid, 'Legacy', :last, :email, :pw, 'OWNER', true, "
    ":platform, now(), now())"
)


class Rehearsal:
    def __init__(self) -> None:
        admin_url = make_url(os.environ["AVENQO_TEST_POSTGRES_URL"])
        assert admin_url.host in {"127.0.0.1", "localhost"}, "Never target a deployed database"
        self.name = "avenqo_mig_0103_0106_" + uuid4().hex[:12]
        self.admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with self.admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{self.name}"'))
        self.url = admin_url.set(database=self.name)
        self.rendered = self.url.render_as_string(hide_password=False)
        self.engine = create_engine(self.url)
        self.config = Config(str(ROOT / "alembic.ini"))
        self.config.set_main_option("script_location", str(ROOT / "alembic"))
        self._previous = os.environ.get("ALEMBIC_DATABASE_URL")
        os.environ["ALEMBIC_DATABASE_URL"] = self.rendered

    def upgrade(self, revision: str) -> None:
        command.upgrade(self.config, revision)

    def downgrade(self, revision: str) -> None:
        command.downgrade(self.config, revision)

    def current(self) -> str:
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


@pytest.fixture
def rehearsal():
    value = Rehearsal()
    try:
        yield value
    finally:
        value.close()


def _verify(rehearsal: Rehearsal) -> dict:
    from scripts import sandbox_db_verify as verify

    engine = create_engine(rehearsal.url)
    try:
        return verify.run_checks(engine, rehearsal.config).as_dict()
    finally:
        engine.dispose()


def _failures(report: dict) -> list[dict]:
    return [check for check in report["checks"] if check["status"] == "fail"]


def _seed_legacy(rehearsal: Rehearsal) -> dict:
    ids = {key: uuid4() for key in ("garage", "salon", "operator_company")}
    with rehearsal.engine.begin() as connection:
        connection.execute(_COMPANY, {"id": ids["garage"], "name": "Legacy garage", "slug": "legacy-garage", "email": "g@example.test", "industry": "Automobile"})
        connection.execute(_COMPANY, {"id": ids["salon"], "name": "Legacy salon", "slug": "legacy-salon", "email": "s@example.test", "industry": "Salon de coiffure"})
        for key, company in (("garage_user", "garage"), ("salon_user", "salon")):
            ids[key] = uuid4()
            connection.execute(_USER, {"id": ids[key], "cid": ids[company], "last": key, "email": f"{key}@example.test", "pw": "x" * 64, "platform": False})
    return ids


def test_fresh_database_reaches_head_and_head_is_idempotent(rehearsal):
    rehearsal.upgrade("head")
    first = rehearsal.current()
    assert first == R_HEAD
    rehearsal.upgrade("head")
    assert rehearsal.current() == first
    report = _verify(rehearsal)
    assert not _failures(report), _failures(report)
    names = {check["name"]: check["status"] for check in report["checks"]}
    for revision in (R0103, R0104, R0105, R0106, R0107):
        assert names[f"alembic.applied.{revision}"] == "pass"
    assert names["alembic.at_head"] == "pass"


def test_upgrade_from_previous_head_preserves_data_step_by_step(rehearsal):
    rehearsal.upgrade(R0102)
    ids = _seed_legacy(rehearsal)
    with rehearsal.engine.connect() as connection:
        before = {
            "companies": connection.execute(text("SELECT count(*) FROM companies")).scalar_one(),
            "users": connection.execute(text("SELECT count(*) FROM users")).scalar_one(),
        }
    for revision in (R0103, R0104, R0105, R0106, R0107):
        rehearsal.upgrade(revision)
        assert rehearsal.current() == revision
        with rehearsal.engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM companies")).scalar_one() == before["companies"]
            assert connection.execute(text("SELECT count(*) FROM users")).scalar_one() == before["users"]
    with rehearsal.engine.connect() as connection:
        rows = dict(connection.execute(text("SELECT id, sector_code FROM companies")).all())
        assert rows[ids["garage"]] == "auto" and rows[ids["salon"]] == "beauty"
        emails = {row[0] for row in connection.execute(text("SELECT email FROM users")).all()}
        assert emails == {"garage_user@example.test", "salon_user@example.test"}
        assert connection.execute(text("SELECT count(*) FROM users WHERE ui_preferences IS NOT NULL")).scalar_one() == 0
    report = _verify(rehearsal)
    assert not _failures(report), _failures(report)
    assert report["facts"]["row_counts"] == before


def test_pending_revisions_are_reported_not_failed_before_apply(rehearsal):
    rehearsal.upgrade(R0103)
    report = _verify(rehearsal)
    assert not _failures(report), _failures(report)
    status = {check["name"]: check["status"] for check in report["checks"]}
    assert status[f"alembic.applied.{R0103}"] == "pass"
    for pending in (R0104, R0105, R0106, R0107):
        assert status[f"alembic.applied.{pending}"] == "warn"
    assert status["alembic.at_head"] == "warn"


def test_downgrade_is_data_safe_and_reupgrade_works(rehearsal):
    rehearsal.upgrade(R0102)
    ids = _seed_legacy(rehearsal)
    rehearsal.upgrade("head")
    with rehearsal.engine.begin() as connection:
        connection.execute(
            text("UPDATE users SET ui_preferences = :value WHERE id = :id"),
            {"value": '{"theme_id":"avenqo_obsidian"}', "id": ids["garage_user"]},
        )
    rehearsal.downgrade(R0102)
    assert rehearsal.current() == R0102
    with rehearsal.engine.connect() as connection:
        # Nothing is dropped by a rollback: declared sectors and saved themes survive.
        assert connection.execute(text("SELECT sector_code FROM companies WHERE id = :id"), {"id": ids["garage"]}).scalar_one() == "auto"
        assert connection.execute(text("SELECT ui_preferences FROM users WHERE id = :id"), {"id": ids["garage_user"]}).scalar_one() == '{"theme_id":"avenqo_obsidian"}'
        assert connection.execute(text("SELECT count(*) FROM company_sector_evidence")).scalar_one() == 0
        assert connection.execute(
            text("SELECT has_column_privilege('avenqo_platform', 'public.users', 'ui_preferences', 'UPDATE')")
        ).scalar_one() is False
        assert connection.execute(text("SELECT relrowsecurity FROM pg_class WHERE relname = 'users'")).scalar_one() is False
    rehearsal.upgrade("head")
    assert rehearsal.current() == R_HEAD
    with rehearsal.engine.connect() as connection:
        assert connection.execute(text("SELECT ui_preferences FROM users WHERE id = :id"), {"id": ids["garage_user"]}).scalar_one() == '{"theme_id":"avenqo_obsidian"}'
    report = _verify(rehearsal)
    assert not _failures(report), _failures(report)


def test_platform_column_grants_are_exactly_the_intended_ones(rehearsal):
    rehearsal.upgrade("head")
    expected = {
        ("companies", "status", "SELECT"): True,
        ("companies", "sector_code", "SELECT"): True,
        ("companies", "subsector_code", "SELECT"): False,
        ("users", "ui_preferences", "SELECT"): False,
        ("users", "ui_preferences", "UPDATE"): True,
        ("companies", "email", "SELECT"): False,
        ("companies", "billing_email", "SELECT"): False,
        ("users", "password_hash", "SELECT"): False,
        ("users", "email", "UPDATE"): False,
        ("users", "role", "UPDATE"): False,
        ("users", "is_platform_admin", "UPDATE"): False,
    }
    with rehearsal.engine.connect() as connection:
        for (table, column, privilege), want in expected.items():
            got = connection.execute(
                text("SELECT has_column_privilege('avenqo_platform', :t, :c, :p)"),
                {"t": f"public.{table}", "c": column, "p": privilege},
            ).scalar_one()
            assert got is want, (table, column, privilege)
        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            assert connection.execute(
                text("SELECT has_table_privilege('avenqo_platform', 'public.company_sector_evidence', :p)"), {"p": privilege}
            ).scalar_one() is False
        # The new grant adds no table-wide privilege on users.
        assert connection.execute(text("SELECT has_table_privilege('avenqo_platform', 'public.users', 'UPDATE')")).scalar_one() is False


def test_platform_role_is_confined_to_its_own_user_row(rehearsal):
    from backend.app.services.tenant_rls import apply_platform_rls

    rehearsal.upgrade("head")
    ids = _seed_legacy(rehearsal)
    operator = uuid4()
    with rehearsal.engine.begin() as connection:
        connection.execute(_USER, {"id": operator, "cid": ids["garage"], "last": "operator", "email": "operator@example.test", "pw": "x" * 64, "platform": True})
        connection.execute(text("UPDATE users SET ui_preferences = '{\"theme_id\":\"private\"}' WHERE id = :id"), {"id": ids["salon_user"]})
    with Session(rehearsal.engine) as db:
        apply_platform_rls(db, operator)
        assert db.scalar(text("SELECT current_user")) == "avenqo_platform"
        # Without 0107 this returned every tenant user (RLS was disabled on users).
        assert db.scalar(text("SELECT count(*) FROM users")) == 1
        assert db.scalars(text("SELECT email FROM users")).all() == ["operator@example.test"]
        assert db.execute(text("UPDATE users SET ui_preferences = '{\"theme_id\":\"mine\"}' WHERE id = :id"), {"id": operator}).rowcount == 1
        assert db.execute(text("UPDATE users SET ui_preferences = 'x' WHERE id = :id"), {"id": ids["salon_user"]}).rowcount == 0
        db.rollback()
        apply_platform_rls(db, operator)
        for forbidden in (
            "SELECT ui_preferences FROM users",
            "SELECT password_hash FROM users",
            "UPDATE users SET role = 'OWNER'",
            "UPDATE users SET is_platform_admin = true",
            "UPDATE users SET email = 'x@example.test'",
        ):
            with pytest.raises(DBAPIError) as denied:
                db.execute(text(forbidden))
            assert getattr(denied.value.orig, "pgcode", None) == "42501", forbidden
            db.rollback()
            apply_platform_rls(db, operator)
    with rehearsal.engine.connect() as connection:
        assert connection.execute(text("SELECT ui_preferences FROM users WHERE id = :id"), {"id": ids["salon_user"]}).scalar_one() == '{"theme_id":"private"}'


def test_tenant_and_login_traffic_on_users_is_unchanged_by_rls(rehearsal):
    rehearsal.upgrade("head")
    ids = _seed_legacy(rehearsal)
    with rehearsal.engine.connect() as connection:
        connection.execute(text("SET ROLE avenqo_app"))
        # Login resolves a user by email before any tenant is bound.
        assert connection.execute(text("SELECT id FROM users WHERE email = 'garage_user@example.test'")).scalar_one() == ids["garage_user"]
        assert connection.execute(text("SELECT count(*) FROM users")).scalar_one() == 2
        connection.execute(text("SELECT set_config('app.current_company_id', :cid, false)"), {"cid": str(ids["garage"])})
        assert connection.execute(
            text("UPDATE users SET ui_preferences = '{}' WHERE id = :id"), {"id": ids["garage_user"]}
        ).rowcount == 1
        connection.execute(text(
            "INSERT INTO users (id, company_id, first_name, last_name, email, password_hash, role, is_active, is_platform_admin) "
            "VALUES (gen_random_uuid(), :cid, 'New', 'Member', 'new@example.test', :pw, 'OWNER', true, false)"
        ), {"cid": ids["garage"], "pw": "x" * 64})
        connection.rollback()


def test_every_tenant_table_keeps_force_rls_and_script_catches_regressions(rehearsal):
    rehearsal.upgrade("head")
    assert not _failures(_verify(rehearsal))
    with rehearsal.engine.begin() as connection:
        connection.execute(text("ALTER TABLE crm_clients NO FORCE ROW LEVEL SECURITY"))
    failures = _failures(_verify(rehearsal))
    assert [item["name"] for item in failures] == ["rls.tenant_tables_forced_with_policy"]
    assert "crm_clients" in failures[0]["detail"]
    with rehearsal.engine.begin() as connection:
        connection.execute(text("ALTER TABLE crm_clients FORCE ROW LEVEL SECURITY"))
        connection.execute(text("DROP POLICY platform_business_deny ON company_sector_evidence"))
    assert [item["name"] for item in _failures(_verify(rehearsal))] == ["rls.company_sector_evidence.platform_deny"]
    with rehearsal.engine.begin() as connection:
        connection.execute(text("CREATE POLICY platform_business_deny ON company_sector_evidence AS RESTRICTIVE FOR ALL TO PUBLIC "
                                "USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"))
        connection.execute(text("ALTER TABLE users DISABLE ROW LEVEL SECURITY"))
    assert [item["name"] for item in _failures(_verify(rehearsal))] == ["rls.users.self_row_policies_effective"]


def test_script_detects_a_missing_or_excess_platform_grant(rehearsal):
    rehearsal.upgrade("head")
    with rehearsal.engine.begin() as connection:
        connection.execute(text("REVOKE UPDATE (ui_preferences, updated_at) ON users FROM avenqo_platform"))
    failed = {item["name"] for item in _failures(_verify(rehearsal))}
    assert failed == {"grants.avenqo_platform.update.users.ui_preferences"}
    with rehearsal.engine.begin() as connection:
        connection.execute(text("GRANT UPDATE (ui_preferences, updated_at) ON users TO avenqo_platform"))
        connection.execute(text("GRANT SELECT (password_hash) ON users TO avenqo_platform"))
    failed = {item["name"] for item in _failures(_verify(rehearsal))}
    assert failed == {"grants.avenqo_platform.select.users.password_hash"}


def test_check_mode_is_read_only_and_apply_is_guarded(rehearsal, monkeypatch, capsys):
    from scripts import sandbox_db_verify as verify

    rehearsal.upgrade(R0103)
    monkeypatch.setenv("DATABASE_URL", rehearsal.rendered)
    monkeypatch.setenv("ENVIRONMENT", "sandbox")
    assert verify.main(["check"]) == 0
    capsys.readouterr()
    assert rehearsal.current() == R0103, "check mode must never migrate"
    with rehearsal.engine.connect() as connection:
        assert "sector_code" not in {row[0] for row in connection.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'companies'")).all()}

    for environment in ("production", "prod", "live", ""):
        monkeypatch.setenv("ENVIRONMENT", environment)
        assert verify.main(["apply", "--confirm-sandbox"]) == 2
    monkeypatch.setenv("ENVIRONMENT", "sandbox")
    assert verify.main(["apply"]) == 2
    capsys.readouterr()
    assert rehearsal.current() == R0103

    assert verify.main(["apply", "--confirm-sandbox"]) == 0
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rehearsal.current() == R_HEAD
    assert {item["name"]: item["status"] for item in payload["checks"]}["apply.no_row_loss"] == "pass"
    assert rehearsal.rendered not in output and make_url(rehearsal.rendered).password not in output

    assert verify.main(["apply", "--confirm-sandbox"]) == 0
    capsys.readouterr()
    assert rehearsal.current() == R_HEAD


@pytest.mark.parametrize("filename", ["0103_platform_company_account_status.py", "0106_platform_self_ui_preferences.py"])
def test_grant_migrations_tolerate_a_missing_platform_role(filename):
    """A database where avenqo_platform does not exist must not abort 0103/0106."""
    import importlib.util

    class _Bind:
        dialect = type("Dialect", (), {"name": "postgresql"})()

        def __init__(self) -> None:
            self.executed: list[str] = []

        def execute(self, statement, *_args, **_kwargs):
            self.executed.append(str(statement))
            return type("Result", (), {"scalar": staticmethod(lambda: None)})()

    spec = importlib.util.spec_from_file_location("migration_under_test", ROOT / "alembic" / "versions" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    bind = _Bind()
    module.op = type("Op", (), {"get_bind": staticmethod(lambda: bind)})
    module.upgrade()
    module.downgrade()
    assert all("GRANT" not in sql and "REVOKE" not in sql for sql in bind.executed), filename
