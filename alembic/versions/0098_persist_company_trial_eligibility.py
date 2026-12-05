"""Persist one-time trial eligibility per company."""

from alembic import op
import sqlalchemy as sa

revision = "0098_company_trial_eligibility"
down_revision = "0097_platform_financial_provenance"
branch_labels = depends_on = None


def upgrade() -> None:
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("billing_accounts")}
    if "trial_started_at" not in columns:
        op.add_column(
            "billing_accounts",
            sa.Column("trial_started_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    # Keep trial eligibility evidence intact when rolling back application code.
    pass
