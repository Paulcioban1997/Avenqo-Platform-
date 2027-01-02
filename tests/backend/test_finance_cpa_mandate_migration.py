from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def test_additive_migration_real_sqlite_and_non_destructive_downgrade():
    root=Path(__file__).resolve().parents[2]
    spec=spec_from_file_location("cpa_mandate_revision", root/"alembic/versions/0143_finance_cpa_mandates.py")
    assert spec is not None and spec.loader is not None
    migration=module_from_spec(spec); spec.loader.exec_module(migration)
    engine=create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE company_memberships (user_id CHAR(32) NOT NULL, company_id CHAR(32) NOT NULL, UNIQUE(user_id, company_id))"))
        conn.execute(text("INSERT INTO company_memberships VALUES ('user-fixture','company-fixture')"))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            migration.upgrade()
            migration.downgrade()
        inspection=inspect(conn)
        assert {"finance_accountant_mandates","finance_cpa_events"} <= set(inspection.get_table_names())
        assert {x["name"] for x in inspection.get_columns("finance_accountant_mandates")} >= {"accepted_at", "revoked_at", "revoked_by", "permissions_json"}
        assert inspection.get_foreign_keys("finance_accountant_mandates")[0]["options"].get("ondelete") == "CASCADE"
        assert conn.execute(text("SELECT count(*) FROM company_memberships")).scalar_one() == 1
        assert conn.execute(text("SELECT is_external_accountant FROM company_memberships")).scalar_one() == 0
    engine.dispose()
