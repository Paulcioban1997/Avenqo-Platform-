"""Create accounting ledger tables on fresh databases with tenant RLS.

Revision ID: 0095_accounting_core_tables_fresh_db
Revises: 0094_platform_zero_access
Create Date: 2026-12-04

Databases historically built through create_all() already own these tables and
are left untouched. Fresh Alembic-only databases never received them.
"""
from alembic import op
from sqlalchemy import inspect, text

from backend.app.models import Base
from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0095_accounting_core_tables_fresh_db"
down_revision = "0094_platform_zero_access"
branch_labels = depends_on = None

# Invoices first: transactions reference them.
TABLES = ("accounting_invoices", "accounting_transactions")


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    created = [name for name in TABLES if not inspector.has_table(name)]
    for name in created:
        Base.metadata.tables[name].create(bind, checkfirst=True)
    if not created or bind.dialect.name != "postgresql":
        return

    apply_force_rls_policies(bind, tuple(created))
    has_app_role = bind.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    for table in created:
        if has_app_role:
            bind.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO {APP_ROLE}"))
        # Same platform zero-access guard as 0094.
        bind.execute(text(f"DROP POLICY IF EXISTS platform_business_deny ON {table}"))
        bind.execute(text(
            f"CREATE POLICY platform_business_deny ON {table} AS RESTRICTIVE FOR ALL TO PUBLIC "
            "USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') "
            "WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"
        ))


def downgrade() -> None:
    # Never drop ledger tables that may hold accounting data.
    pass
