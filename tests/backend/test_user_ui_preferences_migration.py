"""Migration 0105 adds users.ui_preferences additively and keeps existing rows."""
import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def _load_migration():
    path = Path(__file__).resolve().parents[2] / "alembic/versions/0105_user_ui_preferences.py"
    spec = importlib.util.spec_from_file_location("user_ui_preferences_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_is_additive_idempotent_and_preserves_users(tmp_path):
    migration = _load_migration()
    assert migration.down_revision == "0104_company_sector_profile"
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'users.db'}")
    metadata = sa.MetaData()
    sa.Table("users", metadata, sa.Column("id", sa.Integer, primary_key=True), sa.Column("email", sa.String(120)))
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(sa.text("INSERT INTO users (id, email) VALUES (1, 'kept@example.com')"))

    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()
        columns = {column["name"]: column for column in sa.inspect(connection).get_columns("users")}
        assert "ui_preferences" in columns
        assert columns["ui_preferences"]["nullable"] is True
        row = connection.execute(sa.text("SELECT email, ui_preferences FROM users WHERE id = 1")).one()
        assert row.email == "kept@example.com"
        assert row.ui_preferences is None

    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        # Downgrade keeps the column so saved preferences are never discarded.
        assert "ui_preferences" in {column["name"] for column in sa.inspect(connection).get_columns("users")}
        row = connection.execute(sa.text("SELECT email, ui_preferences FROM users WHERE id = 1")).one()
        assert row.email == "kept@example.com"
