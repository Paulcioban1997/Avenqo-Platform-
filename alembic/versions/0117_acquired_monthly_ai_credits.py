"""Keep credits already acquired by existing Stripe subscriptions.

Revision ID: 0117_acquired_monthly_ai_credits
Revises: 0116_billing_addons_and_price_schedule

Additive. New Professional subscriptions use the catalog allowance of 25,000.
Stripe-linked accounts keep the allowance they already acquired.
Downgrade leaves the column so acquired credits are not dropped.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0117_acquired_monthly_ai_credits"
down_revision = "0116_billing_addons_and_price_schedule"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("billing_accounts"):
        return
    columns = {column["name"] for column in inspector.get_columns("billing_accounts")}
    if "acquired_monthly_ai_credits" not in columns:
        op.add_column(
            "billing_accounts",
            sa.Column("acquired_monthly_ai_credits", sa.Integer(), nullable=True),
        )
    op.execute(
        "UPDATE billing_accounts SET acquired_monthly_ai_credits = 20000 "
        "WHERE stripe_subscription_id IS NOT NULL AND plan_code = 'professional' "
        "AND acquired_monthly_ai_credits IS NULL"
    )
    op.execute(
        "UPDATE billing_accounts SET acquired_monthly_ai_credits = 6500 "
        "WHERE stripe_subscription_id IS NOT NULL AND plan_code IN ('base', 'demo') "
        "AND acquired_monthly_ai_credits IS NULL"
    )


def downgrade() -> None:
    pass
