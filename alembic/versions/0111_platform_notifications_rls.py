"""FORCE RLS on platform_notifications (platform-only inbox of safe events).

Additive and idempotent. SQLite is a no-op (no roles, no RLS).

``platform_notifications`` carries a ``company_id`` but is read only by the
Super Admin console (``avenqo_platform``). Before this revision it had no RLS
and the tenant application role could read and rewrite every company's rows.

PostgreSQL after this revision:

* ``REVOKE ALL`` from PUBLIC and ``avenqo_app``; FORCE ROW LEVEL SECURITY.
* ``avenqo_platform``: column-level SELECT (unchanged from 0100) and a single
  SELECT policy that requires the platform operator context.
* ``avenqo_app``: INSERT only, and only for the company bound in the server
  side tenant context (``avenqo_tenant_id()``) or the transient webhook bypass.
  It can no longer SELECT, UPDATE or DELETE a notification.

Downgrade keeps policies and grants (a rollback never weakens isolation).

Revision ID: 0111_platform_notifications_rls
Revises: 0110_platform_health_probes
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0111_platform_notifications_rls"
down_revision = "0110_platform_health_probes"
branch_labels = depends_on = None

_TABLE = "platform_notifications"
_COLUMNS = "id, event_key, event_type, company_id, safe_metadata, created_at"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    if not sa.inspect(bind).has_table(_TABLE):
        return

    bind.execute(sa.text(f"REVOKE ALL ON TABLE {_TABLE} FROM PUBLIC, avenqo_app"))
    bind.execute(sa.text(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY"))
    bind.execute(sa.text(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY"))

    bind.execute(sa.text(f"DROP POLICY IF EXISTS platform_operator_read ON {_TABLE}"))
    bind.execute(sa.text(
        f"CREATE POLICY platform_operator_read ON {_TABLE} "
        "FOR SELECT TO avenqo_platform "
        "USING (current_setting('app.platform_operator', true) = 'on')"
    ))
    bind.execute(sa.text(f"DROP POLICY IF EXISTS tenant_insert_own_company ON {_TABLE}"))
    bind.execute(sa.text(
        f"CREATE POLICY tenant_insert_own_company ON {_TABLE} "
        "FOR INSERT TO avenqo_app "
        "WITH CHECK ("
        "coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' "
        "AND (current_setting('app.bypass_rls', true) = 'on' OR company_id = avenqo_tenant_id())"
        ")"
    ))

    bind.execute(sa.text(f"GRANT SELECT ({_COLUMNS}) ON {_TABLE} TO avenqo_platform"))
    bind.execute(sa.text(f"GRANT INSERT ON {_TABLE} TO avenqo_app"))


def downgrade() -> None:
    # Keep FORCE RLS, policies and grants: a rollback must never weaken isolation.
    pass
