"""MFA replay counter and tenant reports-to hierarchy.

Revision ID: 0114_mfa_replay_reports_to
Revises: 0113_scheduler_opt_in_retry

Additive and idempotent for SQLite tests and PostgreSQL:

* ``users.mfa_last_totp_counter`` stores the last accepted TOTP counter so a
  captured code cannot be reused.
* ``company_memberships.reports_to_user_id`` stores the manager inside the same
  tenant. Existing rows stay null.

Downgrade keeps the columns so a rollback never drops replay protection or
hierarchy assignments.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0114_mfa_replay_reports_to"
down_revision = "0113_scheduler_opt_in_retry"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    user_columns = {column["name"] for column in inspector.get_columns("users")}
    if "mfa_last_totp_counter" not in user_columns:
        op.add_column("users", sa.Column("mfa_last_totp_counter", sa.Integer(), nullable=True))

    membership_columns = {column["name"] for column in inspector.get_columns("company_memberships")}
    if "reports_to_user_id" not in membership_columns:
        op.add_column(
            "company_memberships",
            sa.Column("reports_to_user_id", sa.Uuid(), nullable=True),
        )
        op.create_index(
            "ix_company_memberships_reports_to_user_id",
            "company_memberships",
            ["reports_to_user_id"],
        )


def downgrade() -> None:
    # Keep replay protection and hierarchy columns: a rollback never drops them.
    pass
