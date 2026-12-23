"""Create Global Real-Time Business Intelligence Engine tables with FORCE RLS and avenqo_app grants.

Revision ID: 0092_live_business_intelligence_engine
Revises: 0091_tax_intelligence_tables
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import (
    RLS_EXPANSION_0092,
    apply_force_rls_policies,
    revoke_force_rls_policies,
)

revision = "0092_live_business_intelligence_engine"
down_revision = "0091_tax_intelligence_tables"
branch_labels = depends_on = None


def _uuid_type(dialect_name: str):
    return postgresql.UUID(as_uuid=True) if dialect_name == "postgresql" else sa.String(36)


def upgrade() -> None:
    bind = op.get_bind()
    dialect_name = bind.dialect.name
    uuid_t = _uuid_type(dialect_name)
    seq_t = sa.BigInteger() if dialect_name == "postgresql" else sa.Integer()
    existing = set(inspect(bind).get_table_names())

    if "live_industry_profiles" not in existing:
        op.create_table(
            "live_industry_profiles",
            sa.Column("id", uuid_t, primary_key=True, nullable=False),
            sa.Column("company_id", uuid_t, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("sector_code", sa.String(64), nullable=False),
            sa.Column("custom_name", sa.String(180), nullable=True),
            sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("kpi_config_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
            sa.Column("workflow_config_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
            sa.Column("operational_form_schema_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("company_id", "sector_code", name="uq_live_industry_company_sector"),
        )
        op.create_index("ix_live_industry_profiles_company_id", "live_industry_profiles", ["company_id"])
        op.create_index("ix_live_industry_profiles_sector_code", "live_industry_profiles", ["sector_code"])

    if "live_data_sources" not in existing:
        op.create_table(
            "live_data_sources",
            sa.Column("id", uuid_t, primary_key=True, nullable=False),
            sa.Column("company_id", uuid_t, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(180), nullable=False),
            sa.Column("mode", sa.String(32), nullable=False),
            sa.Column("provider", sa.String(64), nullable=False, server_default="avenqo_direct"),
            sa.Column("establishment_id", uuid_t, nullable=True),
            sa.Column("connection_status", sa.String(32), nullable=False, server_default="configured"),
            sa.Column("refresh_frequency_sec", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("webhook_secret_encrypted", sa.Text(), nullable=True),
            sa.Column("webhook_secret_prefix", sa.String(16), nullable=True),
            sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_event_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("events_processed_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_error", sa.String(500), nullable=True),
            sa.Column("rate_limit_per_min", sa.Integer(), nullable=False, server_default="240"),
            sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_live_data_sources_company_id", "live_data_sources", ["company_id"])
        op.create_index("ix_live_data_sources_mode", "live_data_sources", ["mode"])
        op.create_index("ix_live_data_sources_establishment_id", "live_data_sources", ["establishment_id"])

    if "live_business_events" not in existing:
        op.create_table(
            "live_business_events",
            sa.Column("id", uuid_t, primary_key=True, nullable=False),
            sa.Column("seq_id", seq_t, nullable=False),
            sa.Column("company_id", uuid_t, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("source_id", uuid_t, sa.ForeignKey("live_data_sources.id", ondelete="SET NULL"), nullable=True),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("sector_code", sa.String(64), nullable=False, server_default="retail"),
            sa.Column("source_mode", sa.String(32), nullable=False, server_default="direct_entry"),
            sa.Column("external_id", sa.String(180), nullable=True),
            sa.Column("idempotency_key", sa.String(180), nullable=False),
            sa.Column("employee_user_id", uuid_t, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("establishment_id", uuid_t, nullable=True),
            sa.Column("product_or_service", sa.String(180), nullable=True),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("amount", sa.Float(), nullable=True),
            sa.Column("currency", sa.String(8), nullable=False, server_default="CAD"),
            sa.Column("status", sa.String(32), nullable=False, server_default="validated"),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("parent_event_id", uuid_t, sa.ForeignKey("live_business_events.id", ondelete="SET NULL"), nullable=True),
            sa.Column("out_of_order", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("provenance", sa.String(120), nullable=False, server_default="direct_entry"),
            sa.Column("validation_info_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("payload_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("accounting_transaction_id", uuid_t, nullable=True),
            sa.UniqueConstraint("company_id", "idempotency_key", name="uq_live_event_company_idem"),
        )
        op.create_index("ix_live_business_events_seq_id", "live_business_events", ["seq_id"])
        op.create_index("ix_live_business_events_company_id", "live_business_events", ["company_id"])
        op.create_index("ix_live_business_events_source_id", "live_business_events", ["source_id"])
        op.create_index("ix_live_business_events_event_type", "live_business_events", ["event_type"])
        op.create_index("ix_live_business_events_sector_code", "live_business_events", ["sector_code"])
        op.create_index("ix_live_business_events_employee_user_id", "live_business_events", ["employee_user_id"])
        op.create_index("ix_live_business_events_establishment_id", "live_business_events", ["establishment_id"])
        op.create_index("ix_live_business_events_product_or_service", "live_business_events", ["product_or_service"])
        op.create_index("ix_live_business_events_status", "live_business_events", ["status"])
        op.create_index("ix_live_business_events_parent_event_id", "live_business_events", ["parent_event_id"])
        op.create_index("ix_live_events_company_seq", "live_business_events", ["company_id", "seq_id"])
        op.create_index("ix_live_events_company_occurred", "live_business_events", ["company_id", "occurred_at"])
        op.create_index(
            "ix_live_events_company_src_ext_unique",
            "live_business_events",
            ["company_id", "source_id", "external_id"],
            unique=True,
            postgresql_where=sa.text("external_id IS NOT NULL"),
            sqlite_where=sa.text("external_id IS NOT NULL"),
        )

    if "live_event_outbox" not in existing:
        op.create_table(
            "live_event_outbox",
            sa.Column("id", uuid_t, primary_key=True, nullable=False),
            sa.Column("company_id", uuid_t, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("event_id", uuid_t, sa.ForeignKey("live_business_events.id", ondelete="CASCADE"), nullable=False),
            sa.Column("topic", sa.String(64), nullable=False, server_default="live.dashboard"),
            sa.Column("payload_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("last_error", sa.String(500), nullable=True),
            sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_live_event_outbox_company_id", "live_event_outbox", ["company_id"])
        op.create_index("ix_live_event_outbox_event_id", "live_event_outbox", ["event_id"])
        op.create_index("ix_live_event_outbox_status", "live_event_outbox", ["status"])
        op.create_index("ix_live_outbox_company_status", "live_event_outbox", ["company_id", "status"])

    if "live_event_dead_letters" not in existing:
        op.create_table(
            "live_event_dead_letters",
            sa.Column("id", uuid_t, primary_key=True, nullable=False),
            sa.Column("company_id", uuid_t, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("source_id", uuid_t, sa.ForeignKey("live_data_sources.id", ondelete="SET NULL"), nullable=True),
            sa.Column("event_id", uuid_t, nullable=True),
            sa.Column("error_code", sa.String(64), nullable=False, server_default="processing_error"),
            sa.Column("error_message", sa.String(500), nullable=False, server_default=""),
            sa.Column("raw_payload_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("status", sa.String(24), nullable=False, server_default="failed"),
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_live_event_dead_letters_company_id", "live_event_dead_letters", ["company_id"])
        op.create_index("ix_live_event_dead_letters_source_id", "live_event_dead_letters", ["source_id"])
        op.create_index("ix_live_event_dead_letters_status", "live_event_dead_letters", ["status"])

    if "live_alert_rules" not in existing:
        op.create_table(
            "live_alert_rules",
            sa.Column("id", uuid_t, primary_key=True, nullable=False),
            sa.Column("company_id", uuid_t, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("metric_key", sa.String(64), nullable=False),
            sa.Column("operator", sa.String(8), nullable=False, server_default="gt"),
            sa.Column("threshold", sa.Float(), nullable=False),
            sa.Column("severity", sa.String(24), nullable=False, server_default="warning"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_live_alert_rules_company_id", "live_alert_rules", ["company_id"])

    apply_force_rls_policies(bind, RLS_EXPANSION_0092)
    if dialect_name == "postgresql":
        has_app_role = bind.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}
        ).scalar()
        if has_app_role:
            existing_after = set(inspect(bind).get_table_names())
            for table in RLS_EXPANSION_0092:
                if table in existing_after:
                    bind.execute(
                        text(
                            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO {APP_ROLE}"
                        )
                    )


def downgrade() -> None:
    bind = op.get_bind()
    revoke_force_rls_policies(bind, RLS_EXPANSION_0092)
    existing = set(inspect(bind).get_table_names())
    for table in (
        "live_alert_rules",
        "live_event_dead_letters",
        "live_event_outbox",
        "live_business_events",
        "live_data_sources",
        "live_industry_profiles",
    ):
        if table in existing:
            op.drop_table(table)
