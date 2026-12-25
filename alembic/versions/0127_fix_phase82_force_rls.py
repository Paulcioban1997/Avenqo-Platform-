"""Fix FORCE RLS policies and least-privilege platform grants for Phase 8.2 tables.

Revision ID: 0127_fix_phase82_force_rls
Revises: 0126_phase82_eligibility_and_ai_budgets

Revision 0126 passed bare table-name strings to ``apply_force_rls_policies``
(which iterates over a tuple of table names), leaving
``company_ai_budget_limits`` and ``age_eligibility_applications`` without
ENABLE/FORCE ROW LEVEL SECURITY on PostgreSQL. This additive, idempotent
migration enforces FORCE RLS on both tenant-bearing tables and grants
explicit least-privilege access to ``avenqo_platform`` (guarded by
``app.platform_operator = 'on'``) so CEO Command Center endpoints remain
functional without superuser privileges or RLS bypass.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.tenant_rls import apply_force_rls_policies, revoke_force_rls_policies

revision = "0127_fix_phase82_force_rls"
down_revision = "0126_phase82_eligibility_and_ai_budgets"
branch_labels = depends_on = None

TENANT_TABLES = (
    "company_ai_budget_limits",
    "age_eligibility_applications",
)
PLATFORM_ROLE = "avenqo_platform"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    inspector = sa.inspect(bind)
    existing_tenant_tables = tuple(t for t in TENANT_TABLES if inspector.has_table(t))
    if existing_tenant_tables:
        apply_force_rls_policies(bind, existing_tenant_tables)

    has_platform_role = bind.execute(
        sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
        {"r": PLATFORM_ROLE},
    ).scalar()
    if not has_platform_role:
        return

    if inspector.has_table("platform_ai_budgets"):
        bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE ON TABLE platform_ai_budgets TO {PLATFORM_ROLE}"))
    if inspector.has_table("age_eligibility_audit_logs"):
        bind.execute(sa.text(f"GRANT SELECT, INSERT ON TABLE age_eligibility_audit_logs TO {PLATFORM_ROLE}"))

    for table in existing_tenant_tables:
        bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE ON TABLE {table} TO {PLATFORM_ROLE}"))
        bind.execute(sa.text(f"DROP POLICY IF EXISTS {table}_platform_operator ON {table}"))
        bind.execute(
            sa.text(
                f"CREATE POLICY {table}_platform_operator ON {table} "
                f"FOR ALL TO {PLATFORM_ROLE} "
                "USING (coalesce(current_setting('app.platform_operator', true), 'off') = 'on') "
                "WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') = 'on')"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    inspector = sa.inspect(bind)
    existing_tenant_tables = tuple(t for t in TENANT_TABLES if inspector.has_table(t))
    for table in existing_tenant_tables:
        bind.execute(sa.text(f"DROP POLICY IF EXISTS {table}_platform_operator ON {table}"))
    if existing_tenant_tables:
        revoke_force_rls_policies(bind, existing_tenant_tables)
