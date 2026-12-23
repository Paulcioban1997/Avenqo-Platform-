"""Scheduler hardening: per-company opt-in table and reconciliation failure counter.

Revision ID: 0113_scheduler_opt_in_retry
Revises: 0112_crm_reservation_tables

Additive and idempotent (SQLite for tests, PostgreSQL for Sandbox/Production):

* ``company_scheduler_opt_ins(company_id, job, enabled_at)``: one row = one company explicitly
  enabled for one scheduler job (``commerce_reconciliation``). It holds no business data.
  PostgreSQL: FORCE RLS with the standard ``company_id = avenqo_tenant_id()`` policy and the
  ``platform_business_deny`` guard. ``avenqo_app`` is limited to SELECT (a tenant session can only
  read its own row and can never enable itself); rows are written by an operator with the owner role.
* ``commerce_connections.reconcile_failure_count`` (default 0): consecutive failed scheduled
  reconciliations, used for the bounded retry / dead-letter of the reconciliation cron.

No existing policy, grant or table is touched. Downgrade keeps the table, the column, FORCE RLS and
the grants: a rollback never weakens isolation nor drops data.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import RLS_EXPANSION_0113, apply_force_rls_policies

revision = "0113_scheduler_opt_in_retry"
down_revision = "0112_crm_reservation_tables"
branch_labels = depends_on = None

_TABLE = "company_scheduler_opt_ins"


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table(_TABLE):
        op.create_table(
            _TABLE,
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("job", sa.String(64), nullable=False),
            sa.Column("enabled_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("company_id", "job"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        )

    columns = {column["name"] for column in inspector.get_columns("commerce_connections")}
    if "reconcile_failure_count" not in columns:
        op.add_column(
            "commerce_connections",
            sa.Column("reconcile_failure_count", sa.Integer(), nullable=False, server_default="0"),
        )

    if bind.dialect.name != "postgresql":
        return

    apply_force_rls_policies(bind, RLS_EXPANSION_0113)
    bind.execute(sa.text(f"REVOKE ALL ON TABLE {_TABLE} FROM PUBLIC"))
    has_app_role = bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    if has_app_role:
        bind.execute(sa.text(f"REVOKE ALL ON TABLE {_TABLE} FROM {APP_ROLE}"))
        bind.execute(sa.text(f"GRANT SELECT ON TABLE {_TABLE} TO {APP_ROLE}"))
    bind.execute(sa.text(f"DROP POLICY IF EXISTS platform_business_deny ON {_TABLE}"))
    bind.execute(sa.text(
        f"CREATE POLICY platform_business_deny ON {_TABLE} AS RESTRICTIVE FOR ALL TO PUBLIC "
        "USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') "
        "WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"
    ))


def downgrade() -> None:
    # Keep the table, the counter, FORCE RLS and the minimal grants: a rollback never weakens
    # isolation and never drops operator decisions or retry state.
    pass
