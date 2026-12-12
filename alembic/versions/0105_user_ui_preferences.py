"""Add per-user UI preferences (premium theme + favorites).

Additive only: users.ui_preferences JSON text. No RLS — preferences are
scoped to the authenticated user id in the API layer (same as login-scoped
columns on users). Platform operators may read/write only their own row.

Revision ID: 0105_user_ui_preferences
Revises: 0104_company_sector_profile
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0105_user_ui_preferences"
down_revision = "0104_company_sector_profile"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("users")}
    if "ui_preferences" not in columns:
        op.add_column("users", sa.Column("ui_preferences", sa.Text(), nullable=True))


def downgrade() -> None:
    # The column and every saved preference are kept: rolling back never
    # discards user data (same policy as 0104). An unused nullable column is
    # harmless to the previous application version.
    return None
