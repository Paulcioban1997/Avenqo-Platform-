"""Make the platform self-row policies on users effective (ENABLE ROW LEVEL SECURITY).

Since 0102 the platform SQL role holds column grants on users (id, company_id,
email, MFA material) and two policies that confine it to the operator's own
row (platform_self_mfa, platform_business_deny). users never had RLS enabled
(0094 skips it because authentication runs before role binding), so those
policies were inert and avenqo_platform could read every user's email and
encrypted MFA columns. Verified on PostgreSQL before this revision.

This revision enables RLS on users with one permissive policy that keeps the
exact previous behaviour for every non-platform context:

    users_non_platform_access  FOR ALL TO PUBLIC
        USING / WITH CHECK (app.platform_operator is not 'on')

- Not FORCE: the table owner keeps its normal access, as before.
- Tenant/auth traffic (avenqo_app, avenqo_migrate, login before role binding)
  never sets app.platform_operator, so it is unaffected.
- When app.platform_operator = 'on', only the existing self-row policies match.
- Additive: no column, grant, row or existing policy is modified or removed.
- Downgrade restores the previous state (policy dropped, RLS disabled).

Revision ID: 0107_users_platform_self_row_rls
Revises: 0106_platform_self_ui_preferences
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0107_users_platform_self_row_rls"
down_revision = "0106_platform_self_ui_preferences"
branch_labels = depends_on = None

_POLICY = (
    "CREATE POLICY users_non_platform_access ON users FOR ALL TO PUBLIC "
    "USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') "
    "WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    bind.execute(sa.text("DROP POLICY IF EXISTS users_non_platform_access ON users"))
    bind.execute(sa.text(_POLICY))
    bind.execute(sa.text("ALTER TABLE users ENABLE ROW LEVEL SECURITY"))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    bind.execute(sa.text("ALTER TABLE users DISABLE ROW LEVEL SECURITY"))
    bind.execute(sa.text("DROP POLICY IF EXISTS users_non_platform_access ON users"))
