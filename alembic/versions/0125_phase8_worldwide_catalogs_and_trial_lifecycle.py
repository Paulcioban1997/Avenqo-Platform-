"""Phase 8: Worldwide Catalogs / AI Workspace Configs & Exact Trial Lifecycle Engine.

Revision ID: 0125_phase8_worldwide_catalogs_and_trial_lifecycle
Revises: 0124_phase7_workforce_tasks_and_skills

Additive only. Preserves all existing companies, users, paid subscriptions,
and RLS policies. New tenant-scoped table `company_workspace_configs` gets
FORCE RLS, GRANT to `avenqo_app`, and restrictive `platform_business_deny`.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0125_phase8_worldwide_catalogs_and_trial_lifecycle"
down_revision = "0124_phase7_workforce_tasks_and_skills"
branch_labels = depends_on = None


def _has_column(inspector: sa.Inspector, table: str, column: str) -> bool:
    return any(col["name"] == column for col in inspector.get_columns(table))


def _add_col_if_missing(inspector: sa.Inspector, table: str, col: sa.Column) -> None:
    if not _has_column(inspector, table, col.name):
        op.add_column(table, col)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. Company organizational profile & worldwide activity classification (additive nullable)
    company_cols = (
        sa.Column("headcount_bracket", sa.String(32), nullable=True),
        sa.Column("exact_headcount", sa.Integer(), nullable=True),
        sa.Column("site_count", sa.Integer(), nullable=True),
        sa.Column("org_geography", sa.String(32), nullable=True),
        sa.Column("primary_activity_code", sa.String(32), nullable=True),
        sa.Column("primary_classification_system", sa.String(32), nullable=True),
        sa.Column("secondary_activity_codes_json", sa.JSON(), nullable=True),
        sa.Column("business_description", sa.Text(), nullable=True),
        sa.Column("config_mode", sa.String(24), nullable=True),
    )
    for col in company_cols:
        _add_col_if_missing(inspector, "companies", col)

    # 2. BillingAccount exact Trial Lifecycle Engine timestamps (additive nullable, UTC)
    billing_cols = (
        sa.Column("lifecycle_state", sa.String(40), nullable=True),
        sa.Column("onboarding_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trial_timezone", sa.String(100), nullable=True),
        sa.Column("trial_reminder_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trial_cutoff_exclusive_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("grace_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("grace_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("grace_cutoff_exclusive_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("access_expired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("subscription_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_payment_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("billing_period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("billing_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_renewal_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("subscription_cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trial_notifications_json", sa.JSON(), nullable=True),
    )
    for col in billing_cols:
        _add_col_if_missing(inspector, "billing_accounts", col)

    # 3. Versioned AI / Manual Workspace Configurations table
    if not inspector.has_table("company_workspace_configs"):
        op.create_table(
            "company_workspace_configs",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("source_mode", sa.String(24), nullable=False, server_default="manual"),
            sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
            sa.Column("economic_activity_code", sa.String(32), nullable=True),
            sa.Column("classification_system", sa.String(32), nullable=True),
            sa.Column("secondary_activity_codes_json", sa.JSON(), nullable=False),
            sa.Column("headcount_bracket", sa.String(32), nullable=True),
            sa.Column("exact_headcount", sa.Integer(), nullable=True),
            sa.Column("site_count", sa.Integer(), nullable=True),
            sa.Column("org_geography", sa.String(32), nullable=True),
            sa.Column("departments_json", sa.JSON(), nullable=False),
            sa.Column("roles_json", sa.JSON(), nullable=False),
            sa.Column("recommended_modules_json", sa.JSON(), nullable=False),
            sa.Column("recommended_kpis_json", sa.JSON(), nullable=False),
            sa.Column("recommended_tasks_json", sa.JSON(), nullable=False),
            sa.Column("recommended_connectors_json", sa.JSON(), nullable=False),
            sa.Column("ai_justifications_json", sa.JSON(), nullable=False),
            sa.Column("missing_capabilities_json", sa.JSON(), nullable=False),
            sa.Column("confidence_score", sa.Float(), nullable=True),
            sa.Column("ai_provider", sa.String(40), nullable=True),
            sa.Column("ai_model", sa.String(80), nullable=True),
            sa.Column("request_id", sa.String(128), nullable=True),
            sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.UniqueConstraint("company_id", "version", name="uq_company_workspace_configs_company_version"),
        )
        op.create_index("ix_company_workspace_configs_company_id", "company_workspace_configs", ["company_id"])

    if bind.dialect.name != "postgresql":
        return

    apply_force_rls_policies(bind, ("company_workspace_configs",))
    has_app_role = bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    if has_app_role:
        bind.execute(sa.text(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE company_workspace_configs TO {APP_ROLE}"
        ))
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_business_deny ON company_workspace_configs"))
    bind.execute(sa.text(
        "CREATE POLICY platform_business_deny ON company_workspace_configs AS RESTRICTIVE FOR ALL TO PUBLIC "
        "USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') "
        "WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"
    ))


def downgrade() -> None:
    pass
