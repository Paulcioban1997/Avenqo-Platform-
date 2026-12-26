"""Phase 9: Commercial Product Recovery, Adaptive Workforce Intelligence, Trash & Dual Billing Mode.

Revision ID: 0129_phase9_recovery_workforce_trash_billing_mode
Revises: 0128_phase84_ai_financial_intelligence_rpc

Additive, idempotent migration:
1. billing_accounts: billing_mode ('live'|'test'), stripe_test_customer_id, stripe_test_subscription_id
2. company_vault_documents & tenant_documents: deleted_at, deleted_by_user_id (Trash / Restore)
3. users: must_change_password
4. employee_invitations: richer workforce onboarding payload columns
5. company_branding_assets (FORCE RLS) for private durable company logo/emblem storage
6. employee_workspace_profiles (FORCE RLS) for Adaptive Workforce Intelligence per-employee workspace
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from backend.app.services.tenant_rls import apply_force_rls_policies, revoke_force_rls_policies

revision = "0129_phase9_recovery_workforce_trash_billing_mode"
down_revision = "0128_phase84_ai_financial_intelligence_rpc"
branch_labels = depends_on = None

NEW_TENANT_TABLES = (
    "company_branding_assets",
    "employee_workspace_profiles",
)


def _uuid_col():
    return postgresql.UUID(as_uuid=True)


def _has_col(inspector: sa.Inspector, table: str, col: str) -> bool:
    if not inspector.has_table(table):
        return False
    return any(c["name"] == col for c in inspector.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    inspector = sa.inspect(bind)
    json_type = postgresql.JSONB if is_pg else sa.JSON

    # 1. billing_accounts: isolated per-tenant billing_mode ('live' | 'test')
    if inspector.has_table("billing_accounts"):
        if not _has_col(inspector, "billing_accounts", "billing_mode"):
            op.add_column(
                "billing_accounts",
                sa.Column("billing_mode", sa.String(length=16), nullable=False, server_default="live"),
            )
        if not _has_col(inspector, "billing_accounts", "stripe_test_customer_id"):
            op.add_column(
                "billing_accounts",
                sa.Column("stripe_test_customer_id", sa.String(length=255), nullable=True),
            )
            op.create_index(
                "uq_billing_accounts_stripe_test_customer_id",
                "billing_accounts",
                ["stripe_test_customer_id"],
                unique=True,
            )
        if not _has_col(inspector, "billing_accounts", "stripe_test_subscription_id"):
            op.add_column(
                "billing_accounts",
                sa.Column("stripe_test_subscription_id", sa.String(length=255), nullable=True),
            )
            op.create_index(
                "uq_billing_accounts_stripe_test_subscription_id",
                "billing_accounts",
                ["stripe_test_subscription_id"],
                unique=True,
            )

    # 2. Documents soft-delete trash support
    for tbl in ("company_vault_documents", "tenant_documents"):
        if inspector.has_table(tbl):
            if not _has_col(inspector, tbl, "deleted_at"):
                op.add_column(tbl, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
                op.create_index(f"ix_{tbl}_deleted_at", tbl, ["deleted_at"])
            if not _has_col(inspector, tbl, "deleted_by_user_id"):
                op.add_column(tbl, sa.Column("deleted_by_user_id", _uuid_col() if is_pg else sa.String(36), nullable=True))

    # 3. users.must_change_password
    if inspector.has_table("users") and not _has_col(inspector, "users", "must_change_password"):
        op.add_column(
            "users",
            sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        )

    # 4. employee_invitations: richer workforce onboarding payload
    if inspector.has_table("employee_invitations"):
        extra_cols = [
            ("first_name", sa.String(length=100)),
            ("last_name", sa.String(length=100)),
            ("occupation_code", sa.String(length=64)),
            ("workplace", sa.String(length=180)),
            ("manager_user_id", _uuid_col() if is_pg else sa.String(36)),
            ("responsibilities_json", json_type),
            ("recurring_missions_json", json_type),
            ("work_schedule_json", json_type),
            ("data_scope_json", json_type),
            ("workspace_profile_json", json_type),
        ]
        for col_name, col_type in extra_cols:
            if not _has_col(inspector, "employee_invitations", col_name):
                op.add_column("employee_invitations", sa.Column(col_name, col_type, nullable=True))

    # 5. company_branding_assets
    if not inspector.has_table("company_branding_assets"):
        op.create_table(
            "company_branding_assets",
            sa.Column("id", _uuid_col() if is_pg else sa.String(36), primary_key=True),
            sa.Column(
                "company_id",
                _uuid_col() if is_pg else sa.String(36),
                sa.ForeignKey("companies.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("asset_kind", sa.String(length=32), nullable=False, server_default="logo"),
            sa.Column("filename", sa.String(length=255), nullable=False),
            sa.Column("content_type", sa.String(length=80), nullable=False, server_default="image/png"),
            sa.Column("byte_size", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("sha256_hex", sa.String(length=64), nullable=False),
            sa.Column("storage_backend", sa.String(length=24), nullable=False, server_default="db"),
            sa.Column("storage_key", sa.Text(), nullable=True),
            sa.Column("data_b64", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_company_branding_assets_company_kind", "company_branding_assets", ["company_id", "asset_kind"])

    # 6. employee_workspace_profiles
    if not inspector.has_table("employee_workspace_profiles"):
        op.create_table(
            "employee_workspace_profiles",
            sa.Column("id", _uuid_col() if is_pg else sa.String(36), primary_key=True),
            sa.Column(
                "company_id",
                _uuid_col() if is_pg else sa.String(36),
                sa.ForeignKey("companies.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                _uuid_col() if is_pg else sa.String(36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
                unique=True,
            ),
            sa.Column("job_title", sa.String(length=160), nullable=False),
            sa.Column("occupation_code", sa.String(length=64), nullable=True),
            sa.Column("department", sa.String(length=120), nullable=True),
            sa.Column("workplace", sa.String(length=180), nullable=True),
            sa.Column("manager_user_id", _uuid_col() if is_pg else sa.String(36), nullable=True),
            sa.Column("responsibilities_json", json_type, nullable=True),
            sa.Column("recurring_missions_json", json_type, nullable=True),
            sa.Column("work_schedule_json", json_type, nullable=True),
            sa.Column("data_scope_json", json_type, nullable=True),
            sa.Column("workspace_layout_json", json_type, nullable=True),
            sa.Column("ai_proposed_json", json_type, nullable=True),
            sa.Column("approved_by_user_id", _uuid_col() if is_pg else sa.String(36), nullable=True),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_employee_workspace_profiles_company_id", "employee_workspace_profiles", ["company_id"])

    if is_pg:
        inspector = sa.inspect(bind)
        existing_new = tuple(t for t in NEW_TENANT_TABLES if inspector.has_table(t))
        if existing_new:
            apply_force_rls_policies(bind, existing_new)
        has_app_role = bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_app'")).scalar()
        if has_app_role:
            for tbl in existing_new:
                bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {tbl} TO avenqo_app"))


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    inspector = sa.inspect(bind)

    if is_pg:
        existing_new = tuple(t for t in NEW_TENANT_TABLES if inspector.has_table(t))
        if existing_new:
            revoke_force_rls_policies(bind, existing_new)

    for tbl in NEW_TENANT_TABLES:
        if inspector.has_table(tbl):
            op.drop_table(tbl)

    if inspector.has_table("employee_invitations"):
        for col_name in (
            "workspace_profile_json",
            "data_scope_json",
            "work_schedule_json",
            "recurring_missions_json",
            "responsibilities_json",
            "manager_user_id",
            "workplace",
            "occupation_code",
            "last_name",
            "first_name",
        ):
            if _has_col(inspector, "employee_invitations", col_name):
                op.drop_column("employee_invitations", col_name)

    if inspector.has_table("users") and _has_col(inspector, "users", "must_change_password"):
        op.drop_column("users", "must_change_password")

    for tbl in ("company_vault_documents", "tenant_documents"):
        if inspector.has_table(tbl):
            if _has_col(inspector, tbl, "deleted_by_user_id"):
                op.drop_column(tbl, "deleted_by_user_id")
            if _has_col(inspector, tbl, "deleted_at"):
                op.drop_index(f"ix_{tbl}_deleted_at", table_name=tbl)
                op.drop_column(tbl, "deleted_at")

    if inspector.has_table("billing_accounts"):
        if _has_col(inspector, "billing_accounts", "stripe_test_subscription_id"):
            op.drop_index("uq_billing_accounts_stripe_test_subscription_id", table_name="billing_accounts")
            op.drop_column("billing_accounts", "stripe_test_subscription_id")
        if _has_col(inspector, "billing_accounts", "stripe_test_customer_id"):
            op.drop_index("uq_billing_accounts_stripe_test_customer_id", table_name="billing_accounts")
            op.drop_column("billing_accounts", "stripe_test_customer_id")
        if _has_col(inspector, "billing_accounts", "billing_mode"):
            op.drop_column("billing_accounts", "billing_mode")
