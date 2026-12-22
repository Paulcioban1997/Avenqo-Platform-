"""Store the declared company subsector. Existing companies stay unset.

Revision ID: 0119_company_subsector_code
Revises: 0118_company_ai_analysis_mode

Additive. Does not assign a subsector to companies that have none.
Downgrade leaves the column so a declared subsector is not dropped.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0119_company_subsector_code"
down_revision = "0118_company_ai_analysis_mode"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("companies"):
        return
    columns = {column["name"] for column in inspector.get_columns("companies")}
    if "subsector_code" not in columns:
        op.add_column(
            "companies",
            sa.Column("subsector_code", sa.String(80), nullable=True),
        )


def downgrade() -> None:
    return
