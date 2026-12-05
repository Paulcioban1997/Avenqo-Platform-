from __future__ import annotations

import importlib.util
from pathlib import Path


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


def test_reconciliation_proof_function_exposes_only_the_safe_timestamp(monkeypatch):
    module = _migration_module()
    bind = _Bind()
    monkeypatch.setattr(module.op, "get_bind", lambda: bind)

    module.upgrade()

    sql = "\n".join(bind.statements)
    assert "RETURNS timestamptz" in sql
    assert "SELECT max(created_at)" in sql
    assert "WHERE action = 'platform_hourly_reconciliation'" in sql
    assert "SECURITY DEFINER" in sql
    assert "SET search_path = pg_catalog, public" in sql
    assert "REVOKE ALL" in sql
    assert "TO avenqo_platform" in sql
    assert "safe_metadata" not in sql
