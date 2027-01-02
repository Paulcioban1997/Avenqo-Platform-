"""Migrate an existing cost table without rewriting legacy finance evidence."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def test_0140_adds_provenance_idempotently_and_preserves_legacy():
    path = Path(__file__).resolve().parents[2] / "alembic/versions/0140_vendor_invoice_provenance.py"
    spec = spec_from_file_location("migration0140", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE platform_infrastructure_costs ("
            "id TEXT PRIMARY KEY, amount_minor BIGINT NOT NULL, note TEXT)"
        ))
        conn.execute(text(
            "INSERT INTO platform_infrastructure_costs VALUES ('old', 123, 'legacy')"
        ))
        migration.op = Operations(MigrationContext.configure(conn))
        migration.upgrade()
        migration.upgrade()
        migration.downgrade()
        columns = {column["name"] for column in inspect(conn).get_columns("platform_infrastructure_costs")}
        assert columns >= {
            "product_center", "invoice_reference", "invoice_line_reference",
            "cost_basis", "import_key", "import_payload_hash",
        }
        indexes = {index["name"]: index for index in inspect(conn).get_indexes("platform_infrastructure_costs")}
        assert indexes["ux_platform_infra_cost_import_key"]["unique"]
        assert conn.execute(text(
            "SELECT amount_minor, note, import_key FROM platform_infrastructure_costs WHERE id='old'"
        )).one() == (123, "legacy", None)
    engine.dispose()

