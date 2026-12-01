"""FORCE RLS on post-0060 company_id tenant tables and sync avenqo_app grants.

Revision ID: 0090_rls_post_0060_tenant_tables
Revises: 0089_accounting_unified_ledger_and_proposals
Create Date: 2026-12-01
"""

from alembic import op
from sqlalchemy import inspect, text

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import (
    RLS_EXPANSION_0090,
    apply_force_rls_policies,
    revoke_force_rls_policies,
)

revision = "0090_rls_post_0060_tenant_tables"
down_revision = "0089_accounting_unified_ledger_and_proposals"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    apply_force_rls_policies(bind, RLS_EXPANSION_0090)
    if bind.dialect.name == "postgresql":
        has_app_role = bind.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}
        ).scalar()
        if has_app_role:
            existing_tables = set(inspect(bind).get_table_names())
            for table in RLS_EXPANSION_0090:
                if table in existing_tables:
                    bind.execute(
                        text(
                            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO {APP_ROLE}"
                        )
                    )


def downgrade() -> None:
    bind = op.get_bind()
    revoke_force_rls_policies(bind, RLS_EXPANSION_0090)
