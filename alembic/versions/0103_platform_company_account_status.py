"""Expose only the company account status column to the platform SQL role."""

from alembic import op
import sqlalchemy as sa

revision = "0103_platform_company_account_status"
down_revision = "0102_platform_self_mfa"
branch_labels = depends_on = None


def _platform_role_exists(bind) -> bool:
    return bool(bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_platform'")).scalar())


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql" or not _platform_role_exists(bind):
        return
    bind.execute(sa.text("GRANT SELECT (status) ON companies TO avenqo_platform"))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql" or not _platform_role_exists(bind):
        return
    bind.execute(sa.text("REVOKE SELECT (status) ON companies FROM avenqo_platform"))
