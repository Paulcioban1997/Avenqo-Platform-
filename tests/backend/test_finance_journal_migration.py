"""Rehearse the additive schema and non-destructive rollback on actual SQLite."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect


def test_upgrade_replay_preserves_tables():
    path = Path(__file__).resolve().parents[2] / "alembic/versions/0141_finance_journal.py"
    spec = spec_from_file_location("journal_migration", path)
    assert spec and spec.loader
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE companies (id CHAR(32) PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()
            migration.downgrade()
        i = inspect(connection)
        for table in (migration.ACCOUNTS, migration.PERIODS, migration.ENTRIES, migration.LINES, migration.BANK_REVIEWS):
            assert table in i.get_table_names()
            assert any(x["column_names"] == ["company_id"] for x in i.get_indexes(table))
        assert len(i.get_foreign_keys(migration.LINES)) == 2
        assert any(x["name"] == "ck_finance_line_single_side" for x in i.get_check_constraints(migration.LINES))
        assert len(i.get_foreign_keys(migration.BANK_REVIEWS)) == 3
        assert any(x["name"] == "uq_finance_bank_review_withdrawal" for x in i.get_unique_constraints(migration.BANK_REVIEWS))
    engine.dispose()
