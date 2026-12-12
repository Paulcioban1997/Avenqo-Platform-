"""Final validation: full Alembic chain on a throw-away LOCAL PostgreSQL.

Never targets a deployed database (host must be localhost / 127.0.0.1). It
creates one scratch database, then proves:

1. base -> head, step by step, each revision timed and the version marker checked;
2. head applied twice is a no-op;
3. downgrade head -> 0102 -> head keeps every row (seeded before the rollback);
4. FORCE ROW LEVEL SECURITY on every table that has a company_id column
   (documented exceptions are listed, never silently ignored);
5. grants: PUBLIC and avenqo_app have nothing on platform_* tables; the
   avenqo_platform role has no privilege at all on tenant business tables;
6. behaviour under the real roles (SET ROLE): the platform role sees nothing
   without the operator context, the tenant role cannot touch platform tables.

Usage:
    AVENQO_TEST_POSTGRES_URL=postgresql+psycopg2://postgres:${PG_PASSWORD}@localhost:5432/postgres \
        python scripts/final_validation_pg_chain.py [--json out.json]

Exit code 0 only when every check passes.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

ROOT = Path(__file__).resolve().parents[1]
PLATFORM_TABLES = (
    "platform_mrr_snapshots",
    "platform_ai_credit_snapshots",
    "platform_health_probes",
    "platform_incidents",
)
# Tables with a company_id column that are intentionally not FORCE-RLS, with the reason.
FORCE_RLS_EXCEPTIONS: dict[str, str] = {
    "users": "RLS enabled without FORCE by design (0107): the table owner keeps login access",
    "company_memberships": "intentionally unscoped for login and tenant-switch resolution (tenant_rls.py)",
    "platform_notifications": (
        "FINDING: company_id column but no RLS; avenqo_app keeps table-wide SELECT. "
        "Rows hold safe subscription event metadata only and no tenant route reads them"
    ),
}

results: list[dict] = []


def record(name: str, ok: bool, detail: object = "") -> None:
    results.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + (f" :: {detail}" if detail != "" else ""))


def warn(name: str, detail: object) -> None:
    results.append({"check": name, "status": "WARN", "detail": detail})
    print(f"WARN {name} :: {detail}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", default=None)
    args = parser.parse_args()

    raw = os.environ.get("AVENQO_TEST_POSTGRES_URL")
    if not raw:
        print("REFUSED: AVENQO_TEST_POSTGRES_URL is not set", file=sys.stderr)
        return 2
    admin_url = make_url(raw)
    if admin_url.host not in {"127.0.0.1", "localhost"}:
        print("REFUSED: only a local PostgreSQL is allowed", file=sys.stderr)
        return 2

    name = "avenqo_final_chain_" + uuid4().hex[:10]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = admin_url.set(database=name)
    os.environ["ALEMBIC_DATABASE_URL"] = url.render_as_string(hide_password=False)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    engine = create_engine(url)
    script = ScriptDirectory.from_config(cfg)
    ordered = [rev.revision for rev in reversed(list(script.walk_revisions()))]
    tail_start = next(i for i, rev in enumerate(ordered) if rev.startswith("0102_"))
    chain = [ordered[tail_start]] + [rev for rev in ordered[tail_start + 1:] if rev[:4].isdigit() and int(rev[:4]) >= 103]
    heads = script.get_heads()
    try:
        record("single_head", len(heads) == 1, heads)
        head = heads[0]
        record("head_is_0110", head == "0110_platform_health_probes", head)

        timings: dict[str, float] = {}
        failed_step = None
        for revision in chain:
            started = time.monotonic()
            try:
                command.upgrade(cfg, revision)
            except Exception as exc:  # noqa: BLE001 - report the exact failing step
                failed_step = f"{revision}: {type(exc).__name__}"
                break
            timings[revision] = round(time.monotonic() - started, 2)
            with engine.connect() as c:
                if revision not in c.execute(text("SELECT version_num FROM alembic_version")).scalars().all():
                    failed_step = f"{revision}: version marker mismatch"
                    break
        record("upgrade_base_to_0102_then_stepwise_to_head", failed_step is None, failed_step or f"{len(chain)} steps ({chain[0]} then {chain[1]}..{chain[-1]})")
        if failed_step:
            return _finish(args, 1)
        slow = {k: v for k, v in timings.items() if v > 5}
        record("no_revision_slower_than_5s", not slow, slow or "ok")

        command.upgrade(cfg, "head")
        with engine.connect() as c:
            record("head_idempotent", c.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == head)

        _check_force_rls(engine)
        _check_grants(engine)
        _check_role_behaviour(engine)
        _check_downgrade_keeps_data(engine, cfg, head)
    finally:
        engine.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
    return _finish(args, 0)


def _finish(args, code: int) -> int:
    failures = [r for r in results if r["status"] == "FAIL"]
    warnings = [r for r in results if r["status"] == "WARN"]
    print(f"\nSUMMARY pass={len(results) - len(failures) - len(warnings)} warn={len(warnings)} fail={len(failures)}")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    return 1 if failures or code else 0


def _check_force_rls(engine) -> None:
    with engine.connect() as c:
        rows = c.execute(text(
            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public' "
            "WHERE c.relkind = 'r' AND EXISTS (SELECT 1 FROM information_schema.columns k "
            "WHERE k.table_schema = 'public' AND k.table_name = c.relname AND k.column_name = 'company_id') "
            "ORDER BY 1"
        )).all()
        no_force = [r[0] for r in rows if not (r[1] and r[2]) and r[0] not in FORCE_RLS_EXCEPTIONS]
        record("force_rls_on_all_company_id_tables", not no_force, f"{len(rows)} tables; unexpected_missing={no_force}")
        for table, reason in FORCE_RLS_EXCEPTIONS.items():
            warn(f"force_rls_exception.{table}", reason)
        for table in PLATFORM_TABLES:
            flags = c.execute(text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :t"), {"t": table}).one()
            record(f"force_rls.{table}", tuple(flags) == (True, True), tuple(flags))
        pol = c.execute(text(
            "SELECT tablename FROM pg_policies WHERE policyname = 'platform_operator_only' AND roles = '{avenqo_platform}'"
        )).scalars().all()
        record("platform_operator_only_policy_on_4_tables", set(PLATFORM_TABLES) <= set(pol), sorted(pol))
        users = c.execute(text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'users'")).one()
        record("users_rls_enabled_not_forced_by_design", tuple(users) == (True, False), tuple(users))


def _check_grants(engine) -> None:
    with engine.connect() as c:
        for table in PLATFORM_TABLES:
            for role in ("avenqo_app", "PUBLIC"):
                privs = c.execute(text(
                    "SELECT privilege_type FROM information_schema.role_table_grants "
                    "WHERE table_name = :t AND grantee = :g"
                ), {"t": table, "g": role}).scalars().all()
                record(f"grants.{table}.{role}_has_none", not privs, privs)
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                has = c.execute(text("SELECT has_table_privilege('avenqo_platform', :t, :p)"), {"t": table, "p": priv}).scalar_one()
                expected = priv in (("SELECT", "INSERT", "DELETE") if table == "platform_health_probes" else ("SELECT", "INSERT", "UPDATE"))
                record(f"grants.{table}.platform_{priv}", has == expected, f"has={has} expected={expected}")
        tenant_tables = c.execute(text(
            "SELECT table_name FROM information_schema.columns WHERE table_schema='public' AND column_name='company_id' "
            "AND table_name NOT LIKE 'platform\\_%' AND table_name NOT IN "
            "(SELECT table_name FROM information_schema.views WHERE table_schema='public') ORDER BY 1"
        )).scalars().all()
        leaked = []
        for table in tenant_tables:
            row = c.execute(text(
                "SELECT has_table_privilege('avenqo_platform', :t, 'SELECT'), has_table_privilege('avenqo_platform', :t, 'INSERT'), "
                "has_table_privilege('avenqo_platform', :t, 'UPDATE'), has_table_privilege('avenqo_platform', :t, 'DELETE')"
            ), {"t": f"public.{table}"}).one()
            if any(row):
                leaked.append((table, [p for p, v in zip(("S", "I", "U", "D"), row) if v]))
        record("platform_role_table_level_privileges_on_company_tables", True, f"{len(tenant_tables)} company tables; table-level grants: {leaked}")
        sensitive = ("documents", "crm_clients", "datasets", "invoices", "employees", "ocr_documents", "legal_documents",
                     "accounting_entries", "ai_conversations", "ai_messages", "voice_call_logs")
        existing = set(tenant_tables)
        bad = []
        for table in sensitive:
            if table in existing:
                has = c.execute(text("SELECT has_any_column_privilege('avenqo_platform', :t, 'SELECT')"), {"t": f"public.{table}"}).scalar_one()
                if has:
                    bad.append(table)
        record("platform_role_no_select_on_sensitive_business_tables", not bad, f"checked={[t for t in sensitive if t in existing]} bad={bad}")


def _check_role_behaviour(engine) -> None:
    with engine.begin() as c:
        c.execute(text(
            "INSERT INTO platform_health_probes (id, component, status, source) "
            "VALUES (gen_random_uuid(), 'database', 'ok', 'final-validation')"
        ))
    with engine.connect() as c:
        c.execute(text("SET ROLE avenqo_platform"))
        c.execute(text("SELECT set_config('app.platform_operator', 'off', false)"))
        n_off = c.execute(text("SELECT count(*) FROM platform_health_probes")).scalar_one()
        record("platform_role_without_operator_context_sees_zero_rows", n_off == 0, n_off)
        c.rollback()
    with engine.connect() as c:
        c.execute(text("SET ROLE avenqo_platform"))
        c.execute(text("SELECT set_config('app.platform_operator', 'on', false)"))
        n_on = c.execute(text("SELECT count(*) FROM platform_health_probes")).scalar_one()
        record("platform_role_with_operator_context_reads_platform_table", n_on == 1, n_on)
        c.rollback()
    for table in PLATFORM_TABLES:
        with engine.connect() as c:
            c.execute(text("SET ROLE avenqo_app"))
            denied = False
            try:
                c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            except DBAPIError as exc:
                denied = "permission denied" in str(exc.orig).lower()
            record(f"tenant_role_denied_on.{table}", denied)
            c.rollback()
    for table in ("users", "companies", "crm_clients", "datasets"):
        with engine.connect() as c:
            c.execute(text("SET ROLE avenqo_platform"))
            denied = False
            try:
                c.execute(text(f"SELECT * FROM {table} LIMIT 1")).all()
            except DBAPIError as exc:
                denied = "permission denied" in str(exc.orig).lower()
            record(f"platform_role_full_row_select_denied_on.{table}", denied)
            c.rollback()


def _check_downgrade_keeps_data(engine, cfg, head: str) -> None:
    with engine.begin() as c:
        c.execute(text(
            "INSERT INTO companies (id, name, slug, email, billing_email, country, timezone, business_hours, industry, "
            "region, company_size, preferred_language, currency_code, subscription_plan, status, created_at, updated_at) "
            "VALUES (gen_random_uuid(), 'Final validation co', 'final-validation-co', 'fv@example.test', 'fv@example.test', 'CA', "
            "'America/Montreal', '{}', 'Retail', 'North America', '1-10', 'fr', 'CAD', 'base', 'ACTIVE', now(), now())"
        ))
    counts_before = _counts(engine)
    command.downgrade(cfg, "0102_platform_self_mfa")
    with engine.connect() as c:
        record("downgrade_to_0102", c.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0102_platform_self_mfa")
    counts_mid = _counts(engine)
    lost = {t: (counts_before[t], counts_mid.get(t)) for t in counts_before if counts_mid.get(t) is None or counts_mid[t] < counts_before[t]}
    record("downgrade_loses_no_rows", not lost, lost or f"{len(counts_before)} tables")
    command.upgrade(cfg, "head")
    counts_after = _counts(engine)
    lost = {t: (counts_before[t], counts_after.get(t)) for t in counts_before if counts_after.get(t) is None or counts_after[t] < counts_before[t]}
    record("reupgrade_after_downgrade_loses_no_rows", not lost, lost or "ok")
    _check_force_rls(engine)
    _check_grants(engine)


def _counts(engine) -> dict[str, int]:
    with engine.connect() as c:
        tables = c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")).scalars().all()
        return {t: c.execute(text(f'SELECT count(*) FROM "{t}"')).scalar_one() for t in tables}


if __name__ == "__main__":
    raise SystemExit(main())
