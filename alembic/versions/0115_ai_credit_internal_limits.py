"""Owner-defined AI credit caps per employee or department.

Revision ID: 0115_ai_credit_internal_limits
Revises: 0114_mfa_replay_reports_to

Additive and idempotent for SQLite tests and PostgreSQL.
Downgrade keeps the table so a rollback never drops configured caps.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0115_ai_credit_internal_limits"
down_revision = "0114_mfa_replay_reports_to"
branch_labels = depends_on = None

TABLE = "tenant_ai_credit_internal_limits"
ALERT_TABLE = "tenant_ai_credit_alert_settings"


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(TABLE):
        op.create_table(
            TABLE,
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("scope_type", sa.String(32), nullable=False),
            sa.Column("scope_key", sa.String(100), nullable=False),
            sa.Column("monthly_cap", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("company_id", "scope_type", "scope_key", name="uq_ai_credit_internal_limit_scope"),
            sa.CheckConstraint("monthly_cap >= 0", name="ck_ai_credit_internal_limit_nonnegative"),
        )
        op.create_index("ix_tenant_ai_credit_internal_limits_company_id", TABLE, ["company_id"])

    inspector = sa.inspect(bind)
    if not inspector.has_table(ALERT_TABLE):
        op.create_table(
            ALERT_TABLE,
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("thresholds", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("company_id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        )

    if bind.dialect.name != "postgresql":
        return

    apply_force_rls_policies(bind, (TABLE, ALERT_TABLE))
    has_app_role = bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    if has_app_role:
        bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {TABLE} TO {APP_ROLE}"))
        bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {ALERT_TABLE} TO {APP_ROLE}"))
    for table_name in (TABLE, ALERT_TABLE):
        bind.execute(sa.text(f"DROP POLICY IF EXISTS platform_business_deny ON {table_name}"))
        bind.execute(sa.text(
            f"CREATE POLICY platform_business_deny ON {table_name} AS RESTRICTIVE FOR ALL TO PUBLIC "
            "USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') "
            "WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"
        ))


def downgrade() -> None:
    pass
