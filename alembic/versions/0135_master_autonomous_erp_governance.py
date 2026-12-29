"""Autonomous ERP supervisory agent policies, approvals, and immutable audit logs (FORCE RLS).

Revision ID: 0135_master_autonomous_erp_governance
Revises: 0134_master_erp_procurement_projects_manufacturing
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0135_master_autonomous_erp_governance"
down_revision = "0134_master_erp_procurement_projects_manufacturing"
branch_labels = depends_on = None

APP_ROLE = "avenqo_app"
READER_ROLE = "avenqo_platform_reader"
BACKUP_ROLE = "avenqo_backup"

_TABLES = (
    "erp_agent_policies",
    "erp_agent_approvals",
    "erp_agent_audit_logs",
)


def _is_pg(bind) -> bool:
    return getattr(getattr(bind, "dialect", None), "name", None) == "postgresql"


def _role_exists(bind, role_name: str) -> bool:
    return bool(bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role_name}).scalar())


def _uuid_type(is_pg: bool):
    return postgresql.UUID(as_uuid=True) if is_pg else sa.String(length=36)


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = _is_pg(bind)
    uid = _uuid_type(is_pg)
    json_type = postgresql.JSONB(astext_type=sa.Text()) if is_pg else sa.JSON()
    inspector = sa.inspect(bind)

    if not inspector.has_table("erp_agent_policies"):
        op.create_table(
            "erp_agent_policies",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("agent_slug", sa.String(length=80), nullable=False),
            sa.Column("execution_level", sa.String(length=32), nullable=False, server_default="recommendation"),
            sa.Column("allowlisted_tools", json_type, nullable=True),
            sa.Column("max_credits_per_day", sa.Integer(), nullable=True),
            sa.Column("emergency_stopped", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("updated_by_user_id", uid, nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "agent_slug", name="uq_erp_agent_policy_company_slug"),
        )

    if not inspector.has_table("erp_agent_approvals"):
        op.create_table(
            "erp_agent_approvals",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("agent_slug", sa.String(length=80), nullable=False),
            sa.Column("requested_by_user_id", uid, nullable=True),
            sa.Column("operation_name", sa.String(length=120), nullable=False),
            sa.Column("module_code", sa.String(length=60), nullable=False),
            sa.Column("payload_json", json_type, nullable=False),
            sa.Column("payload_sha256", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("decided_by_user_id", uid, nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("decision_note", sa.Text(), nullable=True),
            sa.Column("execution_result_json", json_type, nullable=True),
            sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("idempotency_key", sa.String(length=120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "idempotency_key", name="uq_erp_agent_approval_idem"),
        )

    if not inspector.has_table("erp_agent_audit_logs"):
        op.create_table(
            "erp_agent_audit_logs",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("agent_slug", sa.String(length=80), nullable=False, index=True),
            sa.Column("actor_user_id", uid, nullable=True),
            sa.Column("action", sa.String(length=120), nullable=False),
            sa.Column("execution_level", sa.String(length=32), nullable=True),
            sa.Column("tool_name", sa.String(length=120), nullable=True),
            sa.Column("provider", sa.String(length=32), nullable=True),
            sa.Column("model", sa.String(length=80), nullable=True),
            sa.Column("credits_charged", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("safe_metadata", json_type, nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        )

    if is_pg:
        for table in _TABLES:
            bind.execute(sa.text(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY"))
            bind.execute(sa.text(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY"))
            bind.execute(sa.text(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON public.{table}"))
            bind.execute(
                sa.text(
                    f"""
                    CREATE POLICY {table}_tenant_isolation ON public.{table}
                    USING (
                        current_setting('app.bypass_rls', true) = 'on'
                        OR company_id = avenqo_tenant_id()
                    )
                    WITH CHECK (
                        current_setting('app.bypass_rls', true) = 'on'
                        OR company_id = avenqo_tenant_id()
                    )
                    """
                )
            )
            if _role_exists(bind, APP_ROLE):
                grants = "SELECT, INSERT" if table == "erp_agent_audit_logs" else "SELECT, INSERT, UPDATE, DELETE"
                bind.execute(sa.text(f"GRANT {grants} ON TABLE public.{table} TO {APP_ROLE}"))
            if _role_exists(bind, READER_ROLE):
                bind.execute(sa.text(f"GRANT SELECT ON TABLE public.{table} TO {READER_ROLE}"))
            if _role_exists(bind, BACKUP_ROLE):
                bind.execute(sa.text(f"GRANT SELECT ON TABLE public.{table} TO {BACKUP_ROLE}"))


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_table(table)
