"""Create tax intelligence tables with FORCE RLS and avenqo_app grants.

Revision ID: 0091_tax_intelligence_tables
Revises: 0090_rls_post_0060_tenant_tables
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import (
    RLS_EXPANSION_0091,
    apply_force_rls_policies,
    revoke_force_rls_policies,
)

revision = "0091_tax_intelligence_tables"
down_revision = "0090_rls_post_0060_tenant_tables"
branch_labels = depends_on = None


def _uuid_type(dialect_name: str):
    return postgresql.UUID(as_uuid=True) if dialect_name == "postgresql" else sa.String(36)


def upgrade() -> None:
    bind = op.get_bind()
    dialect_name = bind.dialect.name
    uuid_t = _uuid_type(dialect_name)
    existing = set(inspect(bind).get_table_names())

    if "tax_establishments" not in existing:
        op.create_table(
            "tax_establishments",
            sa.Column("id", uuid_t, primary_key=True, nullable=False),
            sa.Column("company_id", uuid_t, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("label", sa.String(180), nullable=False),
            sa.Column("country_code", sa.String(8), nullable=False, server_default="CA"),
            sa.Column("subdivision_code", sa.String(24), nullable=True),
            sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("business_number_encrypted", sa.Text(), nullable=True),
            sa.Column("provincial_id_encrypted", sa.Text(), nullable=True),
            sa.Column("gst_hst_registered", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("qst_registered", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("employer_account_active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("fiscal_year_end_month", sa.Integer(), nullable=False, server_default="12"),
            sa.Column("fiscal_year_end_day", sa.Integer(), nullable=False, server_default="31"),
            sa.Column("legal_form", sa.String(80), nullable=False, server_default="Corporation"),
            sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_tax_establishments_company_id", "tax_establishments", ["company_id"])

    if "tax_preparations" not in existing:
        op.create_table(
            "tax_preparations",
            sa.Column("id", uuid_t, primary_key=True, nullable=False),
            sa.Column("company_id", uuid_t, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("establishment_id", uuid_t, sa.ForeignKey("tax_establishments.id", ondelete="SET NULL"), nullable=True),
            sa.Column("fiscal_year", sa.Integer(), nullable=False),
            sa.Column("country_code", sa.String(8), nullable=False, server_default="CA"),
            sa.Column("subdivision_code", sa.String(24), nullable=True),
            sa.Column("authority", sa.String(64), nullable=False, server_default="CRA"),
            sa.Column("form_code", sa.String(32), nullable=False),
            sa.Column("form_category", sa.String(32), nullable=False, server_default="federal"),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("parent_preparation_id", uuid_t, sa.ForeignKey("tax_preparations.id", ondelete="SET NULL"), nullable=True),
            sa.Column("status", sa.String(32), nullable=False, server_default="draft_generated"),
            sa.Column("rule_version", sa.String(48), nullable=False, server_default="CA-QC-2026.1"),
            sa.Column("currency_code", sa.String(8), nullable=False, server_default="CAD"),
            sa.Column("source_hash", sa.String(128), nullable=False, server_default=""),
            sa.Column("summary_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("payload_encrypted", sa.Text(), nullable=True),
            sa.Column("missing_fields_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
            sa.Column("anomalies_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
            sa.Column("reconciliation_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("justifications_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
            sa.Column("approved_by_user_id", uuid_t, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_tax_preparations_company_id", "tax_preparations", ["company_id"])
        op.create_index("ix_tax_preparations_establishment_id", "tax_preparations", ["establishment_id"])
        op.create_index("ix_tax_preparations_fiscal_year", "tax_preparations", ["fiscal_year"])
        op.create_index("ix_tax_preparations_form_code", "tax_preparations", ["form_code"])
        op.create_index("ix_tax_preparations_status", "tax_preparations", ["status"])

    if "tax_audit_events" not in existing:
        op.create_table(
            "tax_audit_events",
            sa.Column("id", uuid_t, primary_key=True, nullable=False),
            sa.Column("company_id", uuid_t, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("preparation_id", uuid_t, sa.ForeignKey("tax_preparations.id", ondelete="SET NULL"), nullable=True),
            sa.Column("actor_user_id", uuid_t, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("event_type", sa.String(48), nullable=False),
            sa.Column("rule_version", sa.String(48), nullable=False, server_default=""),
            sa.Column("safe_metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_tax_audit_events_company_id", "tax_audit_events", ["company_id"])
        op.create_index("ix_tax_audit_events_preparation_id", "tax_audit_events", ["preparation_id"])
        op.create_index("ix_tax_audit_events_event_type", "tax_audit_events", ["event_type"])

    apply_force_rls_policies(bind, RLS_EXPANSION_0091)
    if dialect_name == "postgresql":
        has_app_role = bind.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}
        ).scalar()
        if has_app_role:
            existing_after = set(inspect(bind).get_table_names())
            for table in RLS_EXPANSION_0091:
                if table in existing_after:
                    bind.execute(
                        text(
                            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO {APP_ROLE}"
                        )
                    )


def downgrade() -> None:
    bind = op.get_bind()
    revoke_force_rls_policies(bind, RLS_EXPANSION_0091)
    existing = set(inspect(bind).get_table_names())
    for table in ("tax_audit_events", "tax_preparations", "tax_establishments"):
        if table in existing:
            op.drop_table(table)
