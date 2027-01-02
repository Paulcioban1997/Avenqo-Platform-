"""Additive schema must not infer legacy secondary memberships' permissions."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect


def test_permission_scope_migration_is_replay_safe_and_preserves_existing_rows():
    path = Path(__file__).resolve().parents[2] / 'alembic/versions/0142_membership_permission_scope.py'
    spec = spec_from_file_location('membership_scope_migration', path)
    assert spec and spec.loader
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine('sqlite://')
    with engine.begin() as connection:
        connection.exec_driver_sql('CREATE TABLE company_memberships (id INTEGER PRIMARY KEY, role TEXT, is_active BOOLEAN)')
        connection.exec_driver_sql("INSERT INTO company_memberships VALUES (1,'viewer',1), (2,'owner',0)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()
            assert connection.exec_driver_sql('SELECT id, role, is_active, permission_grants, permission_scope_initialized FROM company_memberships ORDER BY id').all() == [(1,'viewer',1,None,0), (2,'owner',0,None,0)]
            connection.exec_driver_sql("UPDATE company_memberships SET permission_grants='[]',permission_scope_initialized=1 WHERE id=1")
            migration.downgrade()
        assert 'permission_grants' in {row['name'] for row in inspect(connection).get_columns('company_memberships')}
        assert connection.exec_driver_sql('SELECT permission_grants FROM company_memberships WHERE id=1').scalar() == '[]'
    engine.dispose()
