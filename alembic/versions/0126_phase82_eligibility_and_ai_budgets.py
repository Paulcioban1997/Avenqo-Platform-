"""Phase 8.2: AI Server Budgets, 18+ Age Eligibility & Minor Entrepreneur Compliance.

Revision ID: 0126_phase82_eligibility_and_ai_budgets
Revises: 0125_phase8_worldwide_catalogs_and_trial_lifecycle

Additive only and fully idempotent. Preserves all existing companies, users,
paid subscriptions, acquired rights, and FORCE RLS policies.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0126_phase82_eligibility_and_ai_budgets"
down_revision = "0125_phase8_worldwide_catalogs_and_trial_lifecycle"
branch_labels = depends_on = None


def _has_column(inspector: sa.Inspector, table: str, column: str) -> bool:
    return any(col["name"] == column for col in inspector.get_columns(table))


def _add_col_if_missing(inspector: sa.Inspector, table: str, col: sa.Column) -> None:
    if not _has_column(inspector, table, col.name):
        op.add_column(table, col)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    is_pg = bind.dialect.name == "postgresql"

    # 1. Additive age-eligibility columns on users (existing adults stay unaffected!)
    _add_col_if_missing(
        inspector,
        "users",
        sa.Column("age_eligibility_status", sa.String(40), nullable=False, server_default="adult_18_plus"),
    )
    _add_col_if_missing(
        inspector,
        "users",
        sa.Column("is_minor_restricted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    _add_col_if_missing(
        inspector,
        "users",
        sa.Column("minor_ai_blocked", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    _add_col_if_missing(inspector, "users", sa.Column("birth_year", sa.Integer(), nullable=True))
    _add_col_if_missing(inspector, "users", sa.Column("age_verified_at", sa.DateTime(timezone=True), nullable=True))

    # 2. Platform-level AI budgets (server-side hard caps by environment & provider)
    if not inspector.has_table("platform_ai_budgets"):
        op.create_table(
            "platform_ai_budgets",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("environment", sa.String(24), nullable=False),
            sa.Column("provider", sa.String(32), nullable=False),
            sa.Column("monthly_usd_cap", sa.Numeric(12, 4), nullable=True),
            sa.Column("alert_50_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("alert_75_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("alert_90_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("alert_100_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("hard_stop_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("environment", "provider", name="uq_platform_ai_budgets_env_provider"),
        )
        if is_pg:
            op.execute(f"GRANT SELECT, INSERT, UPDATE ON TABLE platform_ai_budgets TO {APP_ROLE}")

    # 3. Tenant-level AI budget limits (FORCE RLS)
    if not inspector.has_table("company_ai_budget_limits"):
        op.create_table(
            "company_ai_budget_limits",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("monthly_credit_cap", sa.Integer(), nullable=True),
            sa.Column("monthly_usd_cap", sa.Numeric(12, 4), nullable=True),
            sa.Column("hard_stop_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("company_id", name="uq_company_ai_budget_limits_company"),
        )
        if is_pg:
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE company_ai_budget_limits TO {APP_ROLE}")
            apply_force_rls_policies(bind, ("company_ai_budget_limits",))

    # 4. Minor entrepreneur exception applications (data-minimized, human Super Admin review required)
    if not inspector.has_table("age_eligibility_applications"):
        op.create_table(
            "age_eligibility_applications",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=True),
            sa.Column("user_id", sa.Uuid(), nullable=True),
            sa.Column("applicant_email", sa.String(255), nullable=False),
            sa.Column("country_code", sa.String(8), nullable=False),
            sa.Column("birth_year", sa.Integer(), nullable=False),
            sa.Column("business_registry_ref", sa.String(128), nullable=False),
            sa.Column("ownership_proof_status", sa.String(32), nullable=False, server_default="pending"),
            sa.Column("guardian_consent_status", sa.String(32), nullable=False, server_default="required"),
            sa.Column("guardian_name", sa.String(160), nullable=True),
            sa.Column("guardian_email", sa.String(255), nullable=True),
            sa.Column("status", sa.String(32), nullable=False, server_default="pending_human_review"),
            sa.Column("ai_access_permitted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("restricted_modules_json", sa.JSON(), nullable=False),
            sa.Column("review_note", sa.Text(), nullable=True),
            sa.Column("reviewed_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_age_elig_apps_email_status", "age_eligibility_applications", ["applicant_email", "status"])
        if is_pg:
            op.execute(f"GRANT SELECT, INSERT, UPDATE ON TABLE age_eligibility_applications TO {APP_ROLE}")
            apply_force_rls_policies(bind, ("age_eligibility_applications",))

    # 5. Immutable audit log for eligibility decisions
    if not inspector.has_table("age_eligibility_audit_logs"):
        op.create_table(
            "age_eligibility_audit_logs",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("application_id", sa.Uuid(), nullable=True),
            sa.Column("actor_user_id", sa.Uuid(), nullable=True),
            sa.Column("action", sa.String(64), nullable=False),
            sa.Column("details_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["application_id"], ["age_eligibility_applications.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        if is_pg:
            op.execute(f"GRANT SELECT, INSERT ON TABLE age_eligibility_audit_logs TO {APP_ROLE}")


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for tbl in (
        "age_eligibility_audit_logs",
        "age_eligibility_applications",
        "company_ai_budget_limits",
        "platform_ai_budgets",
    ):
        if inspector.has_table(tbl):
            op.drop_table(tbl)
    for col in ("age_verified_at", "birth_year", "minor_ai_blocked", "is_minor_restricted", "age_eligibility_status"):
        if _has_column(inspector, "users", col):
            op.drop_column("users", col)
