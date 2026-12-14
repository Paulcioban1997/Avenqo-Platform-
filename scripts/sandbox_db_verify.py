#!/usr/bin/env python3
"""Verify (and optionally apply) Alembic migrations 0103-0107 on a Sandbox database.

Safe by construction:
- Default mode is ``check``: every statement runs in a READ ONLY transaction.
- ``apply`` only runs ``alembic upgrade head``, which executes the missing
  *additive* revisions and nothing else. It is idempotent: on an up-to-date
  database it is a no-op. No data is deleted, no RLS policy is bypassed, no
  role is created, altered or granted outside the migrations themselves.
- ``apply`` refuses to run unless the operator passes ``--confirm-sandbox`` and
  ``ENVIRONMENT`` is ``sandbox`` (or ``test``/``development`` for rehearsals).
  Production-like values are always refused.
- Tenant tables are read per company by binding that company's own context
  (``app.current_company_id``), exactly like the application does. Only counts
  are produced: no row content, no PII, no connection string, no secret.

Usage (the URL comes from the environment, never from argv):

    DATABASE_URL=... ENVIRONMENT=sandbox python scripts/sandbox_db_verify.py check
    DATABASE_URL=... ENVIRONMENT=sandbox python scripts/sandbox_db_verify.py apply --confirm-sandbox

Exit code: 0 = every check passed (warnings allowed), 1 = a check failed,
2 = refused / misconfigured.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from alembic.script import ScriptDirectory  # noqa: E402
from sqlalchemy import create_engine, inspect, text  # noqa: E402
from sqlalchemy.engine import Connection, Engine, make_url  # noqa: E402

TARGET_REVISIONS = (
    "0103_platform_company_account_status",
    "0104_company_sector_profile",
    "0105_user_ui_preferences",
    "0106_platform_self_ui_preferences",
    "0107_users_platform_self_row_rls",
    "0113_scheduler_opt_in_retry",
)
ALLOWED_APPLY_ENVIRONMENTS = {"sandbox", "test", "development", "dev"}
FORBIDDEN_ENVIRONMENTS = {"production", "prod", "live"}
MAX_COMPANIES_SCANNED = 5000
_ADVISORY_LOCK_KEY = 7_302_106_001

# (table, column, privilege, expected). Expected values are what the migrations
# grant to / withhold from avenqo_platform.
PLATFORM_COLUMN_EXPECTATIONS = (
    ("companies", "status", "SELECT", True, "0103_platform_company_account_status"),
    ("companies", "sector_code", "SELECT", True, "0104_company_sector_profile"),
    ("users", "ui_preferences", "SELECT", False, "0105_user_ui_preferences"),
    ("users", "ui_preferences", "UPDATE", True, "0106_platform_self_ui_preferences"),
    ("companies", "email", "SELECT", False, None),
    ("users", "email", "UPDATE", False, None),
    ("users", "password_hash", "SELECT", False, None),
    ("users", "password_hash", "UPDATE", False, None),
)


class Report:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []
        self.facts: dict[str, Any] = {}

    def add(self, name: str, status: str, detail: str = "") -> None:
        assert status in {"pass", "fail", "warn", "skip"}
        self.checks.append({"name": name, "status": status, "detail": detail})

    @property
    def failed(self) -> bool:
        return any(item["status"] == "fail" for item in self.checks)

    def summary(self) -> dict[str, int]:
        counts = {"pass": 0, "fail": 0, "warn": 0, "skip": 0}
        for item in self.checks:
            counts[item["status"]] += 1
        return counts

    def as_dict(self) -> dict[str, Any]:
        return {"summary": self.summary(), "facts": self.facts, "checks": self.checks}


def resolve_database_url(environ: dict[str, str] | None = None) -> str:
    values = os.environ if environ is None else environ
    value = (values.get("ALEMBIC_DATABASE_URL") or values.get("DATABASE_URL") or values.get("DATABASE_PUBLIC_URL") or "").strip()
    if not value:
        raise RuntimeError("DATABASE_URL (or ALEMBIC_DATABASE_URL) is required; no fallback credentials exist.")
    if value.startswith("postgres://"):
        value = "postgresql://" + value[len("postgres://"):]
    backend = make_url(value).get_backend_name()
    if backend not in {"postgresql", "sqlite"}:
        raise RuntimeError("Unsupported database backend.")
    return value


def assert_apply_allowed(environment: str, confirmed: bool) -> None:
    env = (environment or "").strip().lower()
    if env in FORBIDDEN_ENVIRONMENTS or env not in ALLOWED_APPLY_ENVIRONMENTS:
        raise PermissionError(f"Refusing to apply migrations with ENVIRONMENT={env or '<unset>'!r}; Sandbox only.")
    if not confirmed:
        raise PermissionError("Refusing to apply without --confirm-sandbox.")


def _alembic_config(url: str) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    # This command prints one JSON document on stdout: Alembic's INFO lines must stay on stderr (alembic.ini).
    config.attributes["avenqo_keep_ini_logging"] = True
    os.environ["ALEMBIC_DATABASE_URL"] = url
    return config


def _ancestors(script: ScriptDirectory, revisions: tuple[str, ...]) -> set[str]:
    seen: set[str] = set()
    pending = list(revisions)
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        node = script.get_revision(current)
        if node is None:
            continue
        down = node.down_revision
        if isinstance(down, (tuple, list)):
            pending.extend(down)
        elif down:
            pending.append(down)
    return seen


def check_alembic(connection: Connection, config: Config, report: Report) -> set[str]:
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    report.facts["alembic_heads"] = heads
    if len(heads) != 1:
        report.add("alembic.single_head", "fail", f"{len(heads)} heads in code: {heads}")
    else:
        report.add("alembic.single_head", "pass", heads[0])
    inspector = inspect(connection)
    if not inspector.has_table("alembic_version"):
        report.add("alembic.version_table", "fail", "alembic_version table missing")
        return set()
    rows = [row[0] for row in connection.execute(text("SELECT version_num FROM alembic_version")).all()]
    report.facts["alembic_current"] = rows
    if len(rows) != 1:
        report.add("alembic.version_rows", "fail", f"expected exactly 1 row, found {len(rows)}: {rows}")
    else:
        report.add("alembic.version_rows", "pass", rows[0])
    unknown = [row for row in rows if script.get_revision(row) is None]
    if unknown:
        report.add("alembic.known_revision", "fail", f"database revision unknown to this code: {unknown}")
        return set()
    applied = _ancestors(script, tuple(rows))
    for revision in TARGET_REVISIONS:
        report.add(f"alembic.applied.{revision}", "pass" if revision in applied else "warn",
                   "applied" if revision in applied else "pending: run `apply`")
    if rows and heads and rows[0] == heads[0]:
        report.add("alembic.at_head", "pass", heads[0])
    else:
        report.add("alembic.at_head", "warn", f"current={rows} head={heads}")
    if connection.dialect.name == "postgresql":
        width = connection.execute(text(
            "SELECT character_maximum_length FROM information_schema.columns "
            "WHERE table_name = 'alembic_version' AND column_name = 'version_num'"
        )).scalar()
        report.add("alembic.version_column_width", "pass" if (width or 0) >= 64 else "fail", f"varchar({width})")
    return applied


def check_schema(connection: Connection, applied: set[str], report: Report) -> None:
    inspector = inspect(connection)
    expectations = (
        ("0104_company_sector_profile", "companies", "sector_code"),
        ("0104_company_sector_profile", "live_industry_profiles", "industry_code"),
        ("0104_company_sector_profile", "live_industry_profiles", "declared_source"),
        ("0105_user_ui_preferences", "users", "ui_preferences"),
    )
    for revision, table, column in expectations:
        name = f"schema.{table}.{column}"
        if revision not in applied:
            report.add(name, "skip", f"{revision} not applied yet")
            continue
        present = inspector.has_table(table) and column in {c["name"] for c in inspector.get_columns(table)}
        report.add(name, "pass" if present else "fail", "present" if present else "MISSING")
    if "0113_scheduler_opt_in_retry" in applied:
        has_column = inspector.has_table("commerce_connections") and "reconcile_failure_count" in {
            c["name"] for c in inspector.get_columns("commerce_connections")
        }
        report.add("schema.commerce_connections.reconcile_failure_count", "pass" if has_column else "fail",
                   "present" if has_column else "MISSING")
        has_table = inspector.has_table("company_scheduler_opt_ins")
        report.add("schema.company_scheduler_opt_ins", "pass" if has_table else "fail",
                   "present" if has_table else "MISSING")
    if "0104_company_sector_profile" in applied:
        present = inspector.has_table("company_sector_evidence")
        report.add("schema.company_sector_evidence", "pass" if present else "fail", "present" if present else "MISSING")


def check_grants(connection: Connection, applied: set[str], report: Report) -> None:
    if connection.dialect.name != "postgresql":
        report.add("grants", "skip", "PostgreSQL only")
        return
    if not connection.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_platform'")).scalar():
        report.add("grants.platform_role", "fail", "role avenqo_platform missing")
        return
    for table, column, privilege, expected, revision in PLATFORM_COLUMN_EXPECTATIONS:
        name = f"grants.avenqo_platform.{privilege.lower()}.{table}.{column}"
        if revision and revision not in applied:
            report.add(name, "skip", f"{revision} not applied yet")
            continue
        actual = bool(connection.execute(
            text("SELECT has_column_privilege('avenqo_platform', :t, :c, :p)"),
            {"t": f"public.{table}", "c": column, "p": privilege},
        ).scalar())
        report.add(name, "pass" if actual == expected else "fail", f"has={actual} expected={expected}")
    if "0104_company_sector_profile" in applied:
        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            actual = bool(connection.execute(
                text("SELECT has_table_privilege('avenqo_platform', 'public.company_sector_evidence', :p)"), {"p": privilege}
            ).scalar())
            report.add(f"grants.avenqo_platform.{privilege.lower()}.company_sector_evidence", "pass" if not actual else "fail",
                       "denied" if not actual else "PLATFORM CAN ACCESS TENANT TABLE")


def check_opt_in_grants(connection: Connection, applied: set[str], report: Report) -> None:
    if connection.dialect.name != "postgresql" or "0113_scheduler_opt_in_retry" not in applied:
        return
    table = "public.company_scheduler_opt_ins"
    if not connection.execute(text("SELECT to_regclass(:t)"), {"t": table}).scalar():
        return
    expected = {"avenqo_app": {"SELECT": True, "INSERT": False, "UPDATE": False, "DELETE": False},
                "avenqo_platform": {"SELECT": False, "INSERT": False, "UPDATE": False, "DELETE": False}}
    for role, privileges in expected.items():
        if not connection.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).scalar():
            continue
        for privilege, want in privileges.items():
            actual = bool(connection.execute(
                text("SELECT has_table_privilege(:r, :t, :p)"), {"r": role, "t": table, "p": privilege}
            ).scalar())
            report.add(f"grants.{role}.{privilege.lower()}.company_scheduler_opt_ins",
                       "pass" if actual == want else "fail", f"has={actual} expected={want}")


def check_rls(connection: Connection, applied: set[str], report: Report) -> None:
    if connection.dialect.name != "postgresql":
        report.add("rls", "skip", "PostgreSQL only")
        return
    from backend.app.services.tenant_rls import DATASET_CHILD_TABLES, TENANT_SCOPED_TABLES

    tables = tuple(dict.fromkeys(TENANT_SCOPED_TABLES + DATASET_CHILD_TABLES))
    flags = {
        row.relname: (row.relrowsecurity, row.relforcerowsecurity)
        for row in connection.execute(text(
            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r'"
        )).all()
    }
    policies = {
        (row.tablename, row.policyname)
        for row in connection.execute(text("SELECT tablename, policyname FROM pg_policies WHERE schemaname = 'public'")).all()
    }
    absent, unprotected = [], []
    for table in tables:
        if table not in flags:
            absent.append(table)
            continue
        enabled, forced = flags[table]
        if not (enabled and forced and (table, f"{table}_tenant_isolation") in policies):
            unprotected.append(table)
    report.facts["rls_tables_expected"] = len(tables)
    report.facts["rls_tables_absent_in_database"] = absent
    report.add("rls.tenant_tables_forced_with_policy", "fail" if unprotected else "pass",
               f"unprotected={unprotected}" if unprotected else f"{len(tables) - len(absent)} tables enabled+forced+policy")
    if absent:
        report.add("rls.tables_absent", "warn", f"not created in this database: {absent}")
    if ("company_sector_evidence", "platform_business_deny") in policies:
        report.add("rls.company_sector_evidence.platform_deny", "pass", "restrictive policy present")
    elif "company_sector_evidence" in flags:
        report.add("rls.company_sector_evidence.platform_deny", "fail", "restrictive platform_business_deny policy missing")
    opt_in = "company_scheduler_opt_ins"
    if "0113_scheduler_opt_in_retry" not in applied:
        report.add("rls.company_scheduler_opt_ins", "warn",
                   "0113 pending: commerce reconciliation reports migration_pending until it is applied")
    elif opt_in not in flags:
        report.add("rls.company_scheduler_opt_ins", "fail", "table missing although 0113 is recorded as applied")
    else:
        enabled, forced = flags[opt_in]
        ok = enabled and forced and all(
            (opt_in, name) in policies for name in (f"{opt_in}_tenant_isolation", "platform_business_deny")
        )
        report.add("rls.company_scheduler_opt_ins", "pass" if ok else "fail",
                   "enabled+forced+tenant policy+platform deny" if ok else f"rls={enabled} forced={forced} policies incomplete")
    if "users" in flags:
        users_rls = flags["users"][0]
        users_policy = ("users", "users_non_platform_access") in policies
        if "0107_users_platform_self_row_rls" not in applied:
            report.add("rls.users.self_row_policies_effective", "warn",
                       f"0107 pending: users RLS enabled={users_rls}; platform self-row policies are inert until applied")
        elif users_rls and users_policy:
            report.add("rls.users.self_row_policies_effective", "pass", "RLS enabled + users_non_platform_access")
        else:
            report.add("rls.users.self_row_policies_effective", "fail", f"rls={users_rls} policy={users_policy}")
    for policy_table in ("users", "audit_log_entries"):
        has = (policy_table, "platform_business_deny") in policies
        report.add(f"rls.{policy_table}.platform_business_deny", "pass" if has else "fail", "present" if has else "MISSING")
    not_validated = connection.execute(text(
        "SELECT count(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace "
        "WHERE n.nspname = 'public' AND NOT c.convalidated"
    )).scalar()
    report.add("integrity.constraints_validated", "pass" if not not_validated else "warn",
               f"{not_validated} NOT VALID constraint(s)")


def check_roles(connection: Connection, report: Report) -> None:
    if connection.dialect.name != "postgresql":
        return
    rows = connection.execute(text(
        "SELECT rolname, rolsuper, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname LIKE 'avenqo\\_%'"
    )).all()
    by_name = {row.rolname: row for row in rows}
    report.facts["avenqo_roles"] = sorted(by_name)
    for role in ("avenqo_app", "avenqo_platform", "avenqo_owner", "avenqo_migrate"):
        row = by_name.get(role)
        if row is None:
            report.add(f"roles.{role}", "fail", "missing")
        elif row.rolsuper or row.rolbypassrls:
            report.add(f"roles.{role}", "fail", f"superuser={row.rolsuper} bypassrls={row.rolbypassrls}")
        else:
            report.add(f"roles.{role}", "pass", f"nosuperuser nobypassrls login={row.rolcanlogin}")
    platform = by_name.get("avenqo_platform")
    if platform is not None:
        report.add("roles.avenqo_platform.nologin", "pass" if not platform.rolcanlogin else "fail",
                   "NOLOGIN" if not platform.rolcanlogin else "platform role can log in directly")


def _bind_company(connection: Connection, company_id: Any) -> None:
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT set_config('app.current_company_id', :cid, true)"), {"cid": str(company_id)})


def check_data(connection: Connection, applied: set[str], report: Report) -> dict[str, int]:
    inspector = inspect(connection)
    counts: dict[str, int] = {}
    if inspector.has_table("companies"):
        counts["companies"] = connection.execute(text("SELECT count(*) FROM companies")).scalar() or 0
    if inspector.has_table("users"):
        counts["users"] = connection.execute(text("SELECT count(*) FROM users")).scalar() or 0
    report.facts["row_counts"] = dict(counts)

    if "0105_user_ui_preferences" in applied and inspector.has_table("users"):
        invalid = 0
        stored = 0
        for (raw,) in connection.execute(text("SELECT ui_preferences FROM users WHERE ui_preferences IS NOT NULL")).all():
            stored += 1
            try:
                if not isinstance(json.loads(raw), dict):
                    invalid += 1
            except (TypeError, ValueError):
                invalid += 1
        report.facts["users_with_ui_preferences"] = stored
        report.add("data.users.ui_preferences_json", "pass" if not invalid else "warn",
                   f"{invalid} unparsable of {stored} (service ignores them and falls back to the default theme)")

    if "0104_company_sector_profile" in applied and inspector.has_table("companies"):
        missing_sector = connection.execute(text("SELECT count(*) FROM companies WHERE sector_code IS NULL")).scalar() or 0
        report.add("data.companies.sector_code_backfilled", "pass" if not missing_sector else "fail",
                   f"{missing_sector} compan(ies) without sector_code")
        company_ids = [row[0] for row in connection.execute(
            text("SELECT id FROM companies ORDER BY created_at LIMIT :n"), {"n": MAX_COMPANIES_SCANNED}
        ).all()]
        no_industry = no_active = multi_primary = evidence = 0
        for company_id in company_ids:
            _bind_company(connection, company_id)
            no_industry += connection.execute(text(
                "SELECT count(*) FROM live_industry_profiles WHERE company_id = :c AND industry_code IS NULL"), {"c": company_id}).scalar() or 0
            active = connection.execute(text(
                "SELECT count(*) FROM live_industry_profiles WHERE company_id = :c AND is_active"), {"c": company_id}).scalar() or 0
            primary = connection.execute(text(
                "SELECT count(*) FROM live_industry_profiles WHERE company_id = :c AND is_active AND is_primary"), {"c": company_id}).scalar() or 0
            no_active += 1 if active == 0 else 0
            multi_primary += 1 if primary > 1 else 0
            evidence += connection.execute(text(
                "SELECT count(*) FROM company_sector_evidence WHERE company_id = :c"), {"c": company_id}).scalar() or 0
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT set_config('app.current_company_id', '', true)"))
        report.facts["companies_scanned"] = len(company_ids)
        report.facts["company_sector_evidence_rows"] = evidence
        report.add("data.live_industry_profiles.industry_code_backfilled", "pass" if not no_industry else "fail",
                   f"{no_industry} profile(s) without industry_code")
        report.add("data.live_industry_profiles.active_profile_per_company", "pass" if not no_active else "warn",
                   f"{no_active} compan(ies) without an active profile")
        report.add("data.live_industry_profiles.single_primary", "pass" if not multi_primary else "warn",
                   f"{multi_primary} compan(ies) with several active primary profiles")
    return counts


def run_checks(engine: Engine, config: Config, *, read_only: bool = True) -> Report:
    report = Report()
    with engine.connect() as connection:
        report.facts["dialect"] = connection.dialect.name
        if connection.dialect.name == "postgresql":
            if read_only:
                connection.execute(text("SET TRANSACTION READ ONLY"))
            report.facts["server_version"] = connection.execute(text("SHOW server_version")).scalar()
            report.facts["database"] = connection.execute(text("SELECT current_database()")).scalar()
            report.facts["connected_role"] = connection.execute(text("SELECT current_user")).scalar()
        applied = check_alembic(connection, config, report)
        if not applied:
            report.add("verification", "skip", "no recognised Alembic revision: nothing further to verify")
            connection.rollback()
            return report
        check_schema(connection, applied, report)
        check_grants(connection, applied, report)
        check_opt_in_grants(connection, applied, report)
        check_rls(connection, applied, report)
        check_roles(connection, report)
        check_data(connection, applied, report)
        connection.rollback()
    return report


def apply_migrations(engine: Engine, config: Config, url: str) -> Report:
    """Run ``alembic upgrade head`` under an advisory lock; verify before and after."""

    before = run_checks(engine, config)
    report = Report()
    report.facts["before"] = before.as_dict()
    lock_conn = engine.connect() if engine.dialect.name == "postgresql" else None
    try:
        if lock_conn is not None:
            if not lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": _ADVISORY_LOCK_KEY}).scalar():
                report.add("apply.lock", "fail", "another migration run holds the advisory lock")
                return report
        command.upgrade(config, "head")
        report.add("apply.alembic_upgrade_head", "pass", "completed (no-op when already at head)")
    except Exception as exc:  # report the class only: messages may embed SQL parameters
        report.add("apply.alembic_upgrade_head", "fail", type(exc).__name__)
        return report
    finally:
        if lock_conn is not None:
            lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _ADVISORY_LOCK_KEY})
            lock_conn.close()
    after = run_checks(engine, config)
    report.facts["after"] = after.as_dict()
    before_counts = before.facts.get("row_counts", {})
    after_counts = after.facts.get("row_counts", {})
    lost = {k: (before_counts[k], after_counts.get(k, 0)) for k in before_counts if after_counts.get(k, 0) < before_counts[k]}
    report.add("apply.no_row_loss", "fail" if lost else "pass", f"lost={lost}" if lost else f"counts preserved: {after_counts}")
    report.add("apply.post_verification", "fail" if after.failed else "pass", json.dumps(after.summary()))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("check", "apply"))
    parser.add_argument("--confirm-sandbox", action="store_true", help="required for apply")
    args = parser.parse_args(argv)
    try:
        url = resolve_database_url()
        if args.mode == "apply":
            assert_apply_allowed(os.environ.get("ENVIRONMENT", ""), args.confirm_sandbox)
    except (RuntimeError, PermissionError) as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2
    config = _alembic_config(url)
    engine = create_engine(url, pool_pre_ping=True)
    try:
        report = apply_migrations(engine, config, url) if args.mode == "apply" else run_checks(engine, config)
    finally:
        engine.dispose()
    print(json.dumps(report.as_dict(), indent=2, default=str))
    return 1 if report.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
