"""Phase 5A tables: Enterprise Configuration Engine & Audit Log.

Revision ID: 0122_phase5a_enterprise_config_my_day
Revises: 0121_phase5_sector_engine_transport_pharmacy

Additive only. Both tenant-scoped tables get forced PostgreSQL RLS,
GRANT to avenqo_app, and restrictive platform_business_deny policies.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0122_phase5a_enterprise_config_my_day"
down_revision = "0121_phase5_sector_engine_transport_pharmacy"
branch_labels = depends_on = None

TABLES = (
    "company_enterprise_configurations",
    "company_enterprise_config_audits",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("company_enterprise_configurations"):
        op.create_table(
            "company_enterprise_configurations",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("sector_code", sa.String(64), nullable=False),
            sa.Column("template_id", sa.String(80), nullable=False),
            sa.Column("template_version", sa.String(16), nullable=False, server_default="v1"),
            sa.Column("config_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("org_structure", sa.String(48), nullable=False, server_default="hierarchical_departments"),
            sa.Column("departments_json", sa.JSON(), nullable=False),
            sa.Column("divisions_json", sa.JSON(), nullable=False),
            sa.Column("sites_json", sa.JSON(), nullable=False),
            sa.Column("site_organization", sa.String(32), nullable=False, server_default="single_site"),
            sa.Column("work_mode", sa.String(32), nullable=False, server_default="hybrid_mobile"),
            sa.Column("approval_workflows_json", sa.JSON(), nullable=False),
            sa.Column("business_processes_json", sa.JSON(), nullable=False),
            sa.Column("deferred_setup", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("customizations_locked", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.UniqueConstraint("company_id", name="uq_company_enterprise_cfg_company"),
        )
        op.create_index("ix_company_enterprise_configurations_company_id", "company_enterprise_configurations", ["company_id"])

    if not inspector.has_table("company_enterprise_config_audits"):
        op.create_table(
            "company_enterprise_config_audits",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("config_id", sa.Uuid(), nullable=False),
            sa.Column("version_number", sa.Integer(), nullable=False),
            sa.Column("actor_user_id", sa.Uuid(), nullable=True),
            sa.Column("action", sa.String(32), nullable=False),
            sa.Column("changes_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["config_id"], ["company_enterprise_configurations.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_company_enterprise_config_audits_company_id", "company_enterprise_config_audits", ["company_id"])
        op.create_index("ix_company_enterprise_config_audits_config_id", "company_enterprise_config_audits", ["config_id"])

    if bind.dialect.name != "postgresql":
        return

    apply_force_rls_policies(bind, TABLES)
    has_app_role = bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    for table in TABLES:
        if has_app_role:
            bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO {APP_ROLE}"))
        bind.execute(sa.text(f"DROP POLICY IF EXISTS platform_business_deny ON {table}"))
        bind.execute(sa.text(
            f"CREATE POLICY platform_business_deny ON {table} AS RESTRICTIVE FOR ALL TO PUBLIC "
            "USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') "
            "WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"
        ))


def downgrade() -> None:
    pass
