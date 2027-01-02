"""Staged tenant-only accountant mandate persistence (not deployable alone).

Revision ID: 0143_finance_cpa_mandates
Revises: 0142_membership_permission_scope
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0143_finance_cpa_mandates"
down_revision = "0142_membership_permission_scope"
branch_labels = None
depends_on = None
TABLE = "finance_accountant_mandates"


def upgrade() -> None:
    bind = op.get_bind()
    membership_columns = {col["name"] for col in sa.inspect(bind).get_columns("company_memberships")}
    if "is_external_accountant" not in membership_columns:
        op.add_column("company_memberships", sa.Column("is_external_accountant", sa.Boolean(), nullable=False, server_default=sa.false()))
    if TABLE not in sa.inspect(bind).get_table_names():
        op.create_table(TABLE,
            sa.Column("id", UUID(as_uuid=True), primary_key=True),
            sa.Column("company_id", UUID(as_uuid=True), nullable=False),
            sa.Column("user_id", UUID(as_uuid=True), nullable=False),
            sa.Column("owner_id", UUID(as_uuid=True), nullable=False),
            sa.Column("request_key", sa.String(128), nullable=False),
            sa.Column("permissions_json", sa.Text(), nullable=False),
            sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("accepted_at", sa.DateTime(timezone=True)),
            sa.Column("revoked_at", sa.DateTime(timezone=True)),
            sa.Column("revoked_by", UUID(as_uuid=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["user_id", "company_id"], ["company_memberships.user_id", "company_memberships.company_id"], ondelete="CASCADE"),
            sa.UniqueConstraint("company_id", "request_key", name="uq_cpa_mandate_request"),
            sa.CheckConstraint("expires_at > starts_at", name="ck_cpa_mandate_dates"),
            sa.CheckConstraint("owner_id <> user_id", name="ck_cpa_mandate_distinct_actor"),
            sa.CheckConstraint("accepted_at IS NULL OR (accepted_at >= starts_at AND accepted_at < expires_at)", name="ck_cpa_mandate_acceptance"),
            sa.CheckConstraint("(revoked_at IS NULL AND revoked_by IS NULL) OR (revoked_at IS NOT NULL AND revoked_by IS NOT NULL)", name="ck_cpa_mandate_revocation_actor"),
        )
        op.create_index(f"ix_{TABLE}_company_id", TABLE, ["company_id"])
        op.create_index(f"ix_{TABLE}_user_id", TABLE, ["user_id"])
    events = "finance_cpa_events"
    if events not in sa.inspect(bind).get_table_names():
        op.create_table(events,
            sa.Column("id", UUID(as_uuid=True), primary_key=True),
            sa.Column("company_id", UUID(as_uuid=True), nullable=False),
            sa.Column("mandate_id", UUID(as_uuid=True), nullable=False),
            sa.Column("actor_id", UUID(as_uuid=True), nullable=False),
            sa.Column("action", sa.String(32), nullable=False),
            sa.Column("period_id", UUID(as_uuid=True)),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("action IN ('issued','accepted','revoked','report_read','periods_read')", name="ck_cpa_event_action"),
        )
        op.create_index(f"ix_{events}_company_id", events, ["company_id"])
        op.create_index(f"ix_{events}_mandate_id", events, ["mandate_id"])
    if bind.dialect.name != "postgresql":
        return
    op.execute(f"ALTER TABLE public.{events} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE public.{events} FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS {events}_tenant ON public.{events}")
    op.execute(f"CREATE POLICY {events}_tenant ON public.{events} USING (company_id = avenqo_tenant_id()) WITH CHECK (company_id = avenqo_tenant_id())")
    op.execute(f"REVOKE ALL ON public.{events} FROM PUBLIC")
    op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_app') THEN
      REVOKE ALL ON public.{events} FROM avenqo_app;
      GRANT SELECT, INSERT ON public.{events} TO avenqo_app;
      END IF; IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_backup') THEN
      GRANT SELECT ON public.{events} TO avenqo_backup;
      END IF; END $$""")
    op.execute("""CREATE OR REPLACE FUNCTION public.avenqo_cpa_event_immutable()
      RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
      BEGIN RAISE EXCEPTION 'CPA audit events are immutable'; END $$""")
    op.execute(f"DROP TRIGGER IF EXISTS finance_cpa_event_immutable ON public.{events}")
    op.execute(f"CREATE TRIGGER finance_cpa_event_immutable BEFORE UPDATE OR DELETE ON public.{events} FOR EACH ROW EXECUTE FUNCTION public.avenqo_cpa_event_immutable()")
    # Classification is decided only when an affiliation is created. Ordinary
    # memberships cannot silently be converted or CPA restrictions cleared.
    op.execute("""CREATE OR REPLACE FUNCTION public.avenqo_cpa_membership_kind_immutable()
      RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
      BEGIN
        IF OLD.is_external_accountant IS DISTINCT FROM NEW.is_external_accountant THEN
          RAISE EXCEPTION 'CPA membership classification is immutable';
        END IF;
        RETURN NEW;
      END $$""")
    op.execute("DROP TRIGGER IF EXISTS cpa_membership_kind_immutable ON public.company_memberships")
    op.execute("CREATE TRIGGER cpa_membership_kind_immutable BEFORE UPDATE OF is_external_accountant ON public.company_memberships FOR EACH ROW EXECUTE FUNCTION public.avenqo_cpa_membership_kind_immutable()")
    op.execute(f"ALTER TABLE public.{TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE public.{TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS {TABLE}_tenant ON public.{TABLE}")
    op.execute(f"CREATE POLICY {TABLE}_tenant ON public.{TABLE} USING (company_id = avenqo_tenant_id()) WITH CHECK (company_id = avenqo_tenant_id())")
    op.execute(f"REVOKE ALL ON public.{TABLE} FROM PUBLIC")
    op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_app') THEN
        REVOKE ALL ON public.{TABLE} FROM avenqo_app;
        GRANT SELECT, INSERT ON public.{TABLE} TO avenqo_app;
        GRANT UPDATE (accepted_at, revoked_at, revoked_by, updated_at) ON public.{TABLE} TO avenqo_app;
        END IF; IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_backup') THEN
        GRANT SELECT ON public.{TABLE} TO avenqo_backup;
        END IF; END $$""")
    op.execute("""CREATE OR REPLACE FUNCTION public.avenqo_cpa_mandate_monotonic()
      RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
      BEGIN
        IF TG_OP = 'INSERT' THEN
          IF NEW.accepted_at IS NOT NULL OR NEW.revoked_at IS NOT NULL OR NEW.revoked_by IS NOT NULL THEN
            RAISE EXCEPTION 'CPA mandate must begin pending';
          END IF;
          RETURN NEW;
        END IF;
        IF OLD.company_id IS DISTINCT FROM NEW.company_id OR OLD.user_id IS DISTINCT FROM NEW.user_id
           OR OLD.owner_id IS DISTINCT FROM NEW.owner_id OR OLD.request_key IS DISTINCT FROM NEW.request_key
           OR OLD.permissions_json IS DISTINCT FROM NEW.permissions_json OR OLD.starts_at IS DISTINCT FROM NEW.starts_at
           OR OLD.expires_at IS DISTINCT FROM NEW.expires_at OR OLD.id IS DISTINCT FROM NEW.id
           OR OLD.created_at IS DISTINCT FROM NEW.created_at THEN
          RAISE EXCEPTION 'CPA mandate terms are immutable';
        END IF;
        IF OLD.accepted_at IS NOT NULL AND OLD.accepted_at IS DISTINCT FROM NEW.accepted_at THEN
          RAISE EXCEPTION 'CPA acceptance is immutable';
        END IF;
        IF OLD.revoked_at IS NOT NULL AND (OLD.revoked_at IS DISTINCT FROM NEW.revoked_at
           OR OLD.revoked_by IS DISTINCT FROM NEW.revoked_by OR OLD.accepted_at IS DISTINCT FROM NEW.accepted_at) THEN
          RAISE EXCEPTION 'CPA revocation is irreversible';
        END IF;
        IF OLD.accepted_at IS NULL AND NEW.accepted_at IS NOT NULL AND NEW.revoked_at IS NOT NULL THEN
          RAISE EXCEPTION 'Cannot accept revoked CPA mandate';
        END IF;
        RETURN NEW;
      END $$""")
    op.execute(f"DROP TRIGGER IF EXISTS finance_cpa_mandate_monotonic ON public.{TABLE}")
    op.execute(f"CREATE TRIGGER finance_cpa_mandate_monotonic BEFORE INSERT OR UPDATE ON public.{TABLE} FOR EACH ROW EXECUTE FUNCTION public.avenqo_cpa_mandate_monotonic()")


def downgrade() -> None:
    # Observed authorization history is not destroyed by a routine rollback.
    # Disable access at the application layer before any older binary is used.
    pass
