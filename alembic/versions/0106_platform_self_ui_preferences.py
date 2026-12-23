"""Let a platform identity save its own theme preferences (column grants only).

0105 added users.ui_preferences, and /api/v1/theme-preferences is allowlisted
for Super Admin as personal chrome. On PostgreSQL the avenqo_platform role had
no privilege on that column, so a Super Admin theme save failed with 42501.

Additive and privilege-narrow:
- UPDATE (ui_preferences, updated_at) only. No SELECT is granted: the saved
  value is returned from memory and the stored preferences of other users are
  never readable by the platform role.
- Row access is limited to the operator's own row by the 0102 policies, made
  effective by 0107 (RLS on users); no policy is changed and RLS is never
  bypassed.
- No data is read, rewritten or deleted.

Revision ID: 0106_platform_self_ui_preferences
Revises: 0105_user_ui_preferences
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0106_platform_self_ui_preferences"
down_revision = "0105_user_ui_preferences"
branch_labels = depends_on = None


def _platform_role_exists(bind) -> bool:
    return bool(bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_platform'")).scalar())


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql" or not _platform_role_exists(bind):
        return
    bind.execute(sa.text("GRANT UPDATE (ui_preferences, updated_at) ON users TO avenqo_platform"))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql" or not _platform_role_exists(bind):
        return
    bind.execute(sa.text("REVOKE UPDATE (ui_preferences, updated_at) ON users FROM avenqo_platform"))
