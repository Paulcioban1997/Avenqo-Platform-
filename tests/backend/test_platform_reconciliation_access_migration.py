from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone


class _Dialect:
    name = "postgresql"


class _Bind:
    dialect = _Dialect()

    def __init__(self) -> None:
        self.statements: list[str] = []

    def execute(self, statement):
        self.statements.append(str(statement))


def _migration_module():
    path = (
        Path(__file__).resolve().parents[2]
        / "alembic"
        / "versions"
        / "0101_platform_reconciliation_proof.py"
    )
    spec = importlib.util.spec_from_file_location("migration_0101", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reconciliation_status_grants_only_safe_platform_columns(monkeypatch):
    module = _migration_module()
    bind = _Bind()
    monkeypatch.setattr(module.op, "get_bind", lambda: bind)
    monkeypatch.setattr(module.sa, "inspect", lambda _: SimpleNamespace(get_table_names=lambda: []))
    monkeypatch.setattr(module.op, "create_table", lambda *args, **kwargs: None)

    module.upgrade()

    sql = "\n".join(bind.statements)
    assert "platform_reconciliation_status" in sql
    assert "last_reconciliation_at" in sql
    assert "SELECT (id, last_reconciliation_at, checked, updated, failed)" in sql
    assert "WHERE action = 'platform_hourly_reconciliation'" in sql
    assert "REVOKE ALL" in sql
    assert "TO avenqo_platform" in sql
    assert "safe_metadata" not in sql
    assert "SECURITY DEFINER" not in sql


def test_postgres_overview_reads_only_reconciliation_status_table():
    from backend.app.services.platform_overview_stats import _last_reconciliation_at

    expected = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)

    class _Session:
        def __init__(self):
            self.statement = ""

        def get_bind(self):
            return SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

        def scalar(self, statement):
            self.statement = str(statement)
            return expected

    db = _Session()
    assert _last_reconciliation_at(db) == expected
    assert "platform_reconciliation_status" in db.statement
    assert "audit_log_entries" not in db.statement
