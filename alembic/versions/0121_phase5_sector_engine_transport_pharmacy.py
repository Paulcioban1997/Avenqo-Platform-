"""Phase 5 tables: Universal Adaptive Business Engine, Transport ELD/Dispatch/BOL/POD & Pharmacy Prototype.

Revision ID: 0121_phase5_sector_engine_transport_pharmacy
Revises: 0120_align_ai_credit_pack_offers

Additive only. All 7 tenant-scoped tables get forced PostgreSQL RLS and
restrictive platform_business_deny policies matching revision 0116.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0121_phase5_sector_engine_transport_pharmacy"
down_revision = "0120_align_ai_credit_pack_offers"
branch_labels = depends_on = None

TABLES = (
    "company_sector_configurations",
    "company_org_positions",
    "transport_eld_snapshots",
    "transport_dispatches",
    "transport_documents",
    "pharmacy_inventory_items",
    "pharmacy_prep_tasks",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("company_sector_configurations"):
        op.create_table(
            "company_sector_configurations",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("sector_code", sa.String(64), nullable=False),
            sa.Column("subsector_code", sa.String(80), nullable=True),
            sa.Column("engine_version", sa.String(16), nullable=False, server_default="v1"),
            sa.Column("enabled_features_json", sa.JSON(), nullable=False),
            sa.Column("kpi_keys_json", sa.JSON(), nullable=False),
            sa.Column("procedures_json", sa.JSON(), nullable=False),
            sa.Column("ai_context_notes", sa.Text(), nullable=True),
            sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.UniqueConstraint("company_id", "sector_code", name="uq_company_sector_cfg_company_sector"),
        )
        op.create_index("ix_company_sector_configurations_company_id", "company_sector_configurations", ["company_id"])

    if not inspector.has_table("company_org_positions"):
        op.create_table(
            "company_org_positions",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("department", sa.String(120), nullable=True),
            sa.Column("site_name", sa.String(120), nullable=True),
            sa.Column("reports_to_position_id", sa.Uuid(), nullable=True),
            sa.Column("missions_json", sa.JSON(), nullable=False),
            sa.Column("scoped_permissions_json", sa.JSON(), nullable=False),
            sa.Column("assigned_user_id", sa.Uuid(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["reports_to_position_id"], ["company_org_positions.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["assigned_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_company_org_positions_company_id", "company_org_positions", ["company_id"])
        op.create_index("ix_company_org_positions_assigned_user_id", "company_org_positions", ["assigned_user_id"])

    if not inspector.has_table("transport_eld_snapshots"):
        op.create_table(
            "transport_eld_snapshots",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("driver_user_id", sa.Uuid(), nullable=True),
            sa.Column("driver_name", sa.String(160), nullable=False),
            sa.Column("vehicle_code", sa.String(64), nullable=False),
            sa.Column("duty_status", sa.String(16), nullable=False, server_default="OFF"),
            sa.Column("driving_remaining_minutes", sa.Integer(), nullable=True),
            sa.Column("on_duty_remaining_minutes", sa.Integer(), nullable=True),
            sa.Column("break_remaining_minutes", sa.Integer(), nullable=True),
            sa.Column("cycle_remaining_minutes", sa.Integer(), nullable=True),
            sa.Column("rest_period_minutes", sa.Integer(), nullable=True),
            sa.Column("next_available_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("regulatory_regime", sa.String(64), nullable=False, server_default="CA_SOUTH_70H_7D"),
            sa.Column("source_provider", sa.String(64), nullable=False, server_default="manual_snapshot"),
            sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("daily_history_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["driver_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_transport_eld_snapshots_company_id", "transport_eld_snapshots", ["company_id"])
        op.create_index("ix_transport_eld_snapshots_driver_user_id", "transport_eld_snapshots", ["driver_user_id"])

    if not inspector.has_table("transport_dispatches"):
        op.create_table(
            "transport_dispatches",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("reference", sa.String(64), nullable=False),
            sa.Column("driver_user_id", sa.Uuid(), nullable=True),
            sa.Column("driver_name", sa.String(160), nullable=True),
            sa.Column("vehicle_code", sa.String(64), nullable=False),
            sa.Column("trailer_code", sa.String(64), nullable=True),
            sa.Column("origin_city", sa.String(120), nullable=False),
            sa.Column("origin_lat", sa.Float(), nullable=True),
            sa.Column("origin_lng", sa.Float(), nullable=True),
            sa.Column("destination_city", sa.String(120), nullable=False),
            sa.Column("destination_lat", sa.Float(), nullable=True),
            sa.Column("destination_lng", sa.Float(), nullable=True),
            sa.Column("status", sa.String(32), nullable=False, server_default="planned"),
            sa.Column("eta_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("instructions", sa.Text(), nullable=True),
            sa.Column("assigned_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["driver_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["assigned_by_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_transport_dispatches_company_id", "transport_dispatches", ["company_id"])
        op.create_index("ix_transport_dispatches_driver_user_id", "transport_dispatches", ["driver_user_id"])
        op.create_index("ix_transport_dispatches_reference", "transport_dispatches", ["reference"])

    if not inspector.has_table("transport_documents"):
        op.create_table(
            "transport_documents",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("dispatch_id", sa.Uuid(), nullable=False),
            sa.Column("doc_type", sa.String(16), nullable=False),
            sa.Column("file_name", sa.String(255), nullable=False),
            sa.Column("signed_by", sa.String(160), nullable=True),
            sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("ocr_status", sa.String(32), nullable=False, server_default="pending"),
            sa.Column("ocr_extracted_json", sa.JSON(), nullable=False),
            sa.Column("accounting_reconciled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("accounting_entry_ref", sa.String(120), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["dispatch_id"], ["transport_dispatches.id"], ondelete="CASCADE"),
        )
        op.create_index("ix_transport_documents_company_id", "transport_documents", ["company_id"])
        op.create_index("ix_transport_documents_dispatch_id", "transport_documents", ["dispatch_id"])

    if not inspector.has_table("pharmacy_inventory_items"):
        op.create_table(
            "pharmacy_inventory_items",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("sku", sa.String(64), nullable=False),
            sa.Column("label", sa.String(160), nullable=False),
            sa.Column("lot_code", sa.String(64), nullable=True),
            sa.Column("on_hand_units", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("proposed_vision_count", sa.Integer(), nullable=True),
            sa.Column("vision_count_status", sa.String(32), nullable=False, server_default="none"),
            sa.Column("is_synthetic_prototype", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("last_confirmed_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["last_confirmed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_pharmacy_inventory_items_company_id", "pharmacy_inventory_items", ["company_id"])

    if not inspector.has_table("pharmacy_prep_tasks"):
        op.create_table(
            "pharmacy_prep_tasks",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("reference", sa.String(64), nullable=False),
            sa.Column("workflow_stage", sa.String(48), nullable=False, server_default="received"),
            sa.Column("notes_admin", sa.Text(), nullable=True),
            sa.Column("is_synthetic_prototype", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("reviewed_by_pharmacist_user_id", sa.Uuid(), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["reviewed_by_pharmacist_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_pharmacy_prep_tasks_company_id", "pharmacy_prep_tasks", ["company_id"])
        op.create_index("ix_pharmacy_prep_tasks_reference", "pharmacy_prep_tasks", ["reference"])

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
