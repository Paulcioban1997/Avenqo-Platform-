"""Add-on quantities and grandfathered price schedule.

Revision ID: 0116_billing_addons_and_price_schedule
Revises: 0115_ai_credit_internal_limits

Additive. Existing Stripe-linked accounts keep the previous catalog.
Downgrade leaves the column and table so acquired rights are not dropped.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0116_billing_addons_and_price_schedule"
down_revision = "0115_ai_credit_internal_limits"
branch_labels = depends_on = None

TABLE = "billing_addons"


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("billing_accounts")} if inspector.has_table("billing_accounts") else set()
    if inspector.has_table("billing_accounts") and "price_schedule" not in columns:
        op.add_column(
            "billing_accounts",
            sa.Column("price_schedule", sa.String(32), nullable=False, server_default="current"),
        )
        op.execute(
            "UPDATE billing_accounts SET price_schedule = 'legacy_2026' "
            "WHERE stripe_subscription_id IS NOT NULL"
        )

    if not inspector.has_table(TABLE):
        op.create_table(
            TABLE,
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("addon_code", sa.String(64), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("billing_interval", sa.String(16), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("company_id", "addon_code", name="uq_billing_addon_company_code"),
            sa.CheckConstraint("quantity >= 0", name="ck_billing_addon_quantity_nonnegative"),
        )
        op.create_index("ix_billing_addons_company_id", TABLE, ["company_id"])

    if bind.dialect.name != "postgresql":
        return

    apply_force_rls_policies(bind, (TABLE,))
    has_app_role = bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    if has_app_role:
        bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {TABLE} TO {APP_ROLE}"))
    bind.execute(sa.text(f"DROP POLICY IF EXISTS platform_business_deny ON {TABLE}"))
    bind.execute(sa.text(
        f"CREATE POLICY platform_business_deny ON {TABLE} AS RESTRICTIVE FOR ALL TO PUBLIC "
        "USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') "
        "WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"
    ))


def downgrade() -> None:
    pass
