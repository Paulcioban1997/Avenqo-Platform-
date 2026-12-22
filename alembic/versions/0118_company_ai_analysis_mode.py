"""Add per-company AI analysis mode. New companies and unconsented companies stay classic.

Revision ID: 0118_company_ai_analysis_mode
Revises: 0117_acquired_monthly_ai_credits

Additive. New rows and existing companies without an explicit scheduler opt-in
default to ``classic``. Only companies with an explicit
``company_scheduler_opt_ins`` row for ``connector_ai_evaluation`` keep
``proactive`` mode. Downgrade leaves the column so the recorded mode is not
dropped.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0118_company_ai_analysis_mode"
down_revision = "0117_acquired_monthly_ai_credits"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("companies"):
        return
    columns = {column["name"] for column in inspector.get_columns("companies")}
    if "ai_analysis_mode" not in columns:
        op.add_column(
            "companies",
            sa.Column(
                "ai_analysis_mode",
                sa.String(32),
                nullable=False,
                server_default="classic",
            ),
        )
        if inspector.has_table("company_scheduler_opt_ins"):
            op.execute(
                "UPDATE companies SET ai_analysis_mode = 'proactive' "
                "WHERE id IN ("
                "SELECT company_id FROM company_scheduler_opt_ins "
                "WHERE job = 'connector_ai_evaluation'"
                ")"
            )
    if bind.dialect.name == "postgresql":
        existing = {constraint["name"] for constraint in inspector.get_check_constraints("companies")}
        if "ck_company_ai_analysis_mode" not in existing:
            op.create_check_constraint(
                "ck_company_ai_analysis_mode",
                "companies",
                "ai_analysis_mode IN ('classic', 'on_demand', 'proactive')",
            )


def downgrade() -> None:
    pass
