"""Expose only the latest platform reconciliation timestamp to Super Admin."""

from alembic import op
import sqlalchemy as sa

revision = "0101_platform_reconciliation_proof"
down_revision = "0100_platform_notifications"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    bind.execute(sa.text("""
        CREATE OR REPLACE FUNCTION public.platform_last_reconciliation_at()
        RETURNS timestamptz
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
          SELECT max(created_at)
          FROM public.audit_log_entries
          WHERE action = 'platform_hourly_reconciliation'
        $$
    """))
    bind.execute(sa.text(
        "REVOKE ALL ON FUNCTION public.platform_last_reconciliation_at() FROM PUBLIC"
    ))
    bind.execute(sa.text(
        "GRANT EXECUTE ON FUNCTION public.platform_last_reconciliation_at() TO avenqo_platform"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    bind.execute(sa.text(
        "REVOKE ALL ON FUNCTION public.platform_last_reconciliation_at() FROM avenqo_platform"
    ))
    bind.execute(sa.text(
        "DROP FUNCTION IF EXISTS public.platform_last_reconciliation_at()"
    ))
