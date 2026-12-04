"""Fresh-install accounting schema and non-destructive re-application."""
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa
import pytest

from backend.app.models import AccountingInvoice, AccountingTransaction


@pytest.mark.parametrize("repair_order", [
    ("0095_accounting_base_tables", "0095_accounting_core_tables_fresh_db"),
    ("0095_accounting_core_tables_fresh_db", "0095_accounting_base_tables"),
])
def test_missing_accounting_tables_created_and_existing_financial_rows_preserved(tmp_path, repair_order):
    path = Path(__file__).resolve().parents[2] / "alembic/versions/0095_accounting_base_tables.py"
    spec = importlib.util.spec_from_file_location("accounting_base_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    repairs = []
    for revision in repair_order:
        repair_path = path.with_name(f"{revision}.py")
        repair_spec = importlib.util.spec_from_file_location(revision, repair_path)
        repair = importlib.util.module_from_spec(repair_spec)
        repair_spec.loader.exec_module(repair)
        repairs.append(repair)
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    refs = sa.MetaData()
    for name in ("companies", "datasets", "tenant_documents"):
        sa.Table(name, refs, sa.Column("id", sa.UUID(), primary_key=True))
    refs.create_all(engine)
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            repairs[0].upgrade()
        inspector = sa.inspect(connection)
        for model in (AccountingInvoice, AccountingTransaction):
            assert {column["name"] for column in inspector.get_columns(model.__tablename__)} == set(model.__table__.columns.keys())
            assert {index["name"] for index in inspector.get_indexes(model.__tablename__)} == {index.name for index in model.__table__.indexes}
        company_id = uuid4()
        connection.execute(refs.tables["companies"].insert().values(id=company_id))
        now = datetime.now(timezone.utc)
        invoice_id = uuid4()
        connection.execute(AccountingInvoice.__table__.insert().values(id=invoice_id,
            company_id=company_id, invoice_number="SYNTHETIC-MIGRATION", invoice_type="payable",
            party_name="Synthetic", issue_date=now, due_date=now, total_amount=12.50))
        with Operations.context(MigrationContext.configure(connection)):
            repairs[1].upgrade()
            migration.upgrade()
            migration.downgrade()
            repairs[1].downgrade()
        assert connection.scalar(sa.select(AccountingInvoice.total_amount).where(AccountingInvoice.id == invoice_id)) == 12.50
    engine.dispose()
