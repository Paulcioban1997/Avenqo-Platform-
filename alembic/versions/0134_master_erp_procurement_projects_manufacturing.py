"""Master ERP core modules: Procurement, Projects, and Manufacturing (with FORCE RLS).

Revision ID: 0134_master_erp_procurement_projects_manufacturing
Revises: 0133_phase93_ai_provider_controls_and_backup_grants
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0134_master_erp_procurement_projects_manufacturing"
down_revision = "0133_phase93_ai_provider_controls_and_backup_grants"
branch_labels = depends_on = None

APP_ROLE = "avenqo_app"
READER_ROLE = "avenqo_platform_reader"
BACKUP_ROLE = "avenqo_backup"

_ERP_TABLES = (
    "erp_suppliers",
    "erp_purchase_orders",
    "erp_purchase_order_lines",
    "erp_goods_receipts",
    "erp_projects",
    "erp_project_tasks",
    "erp_project_time_entries",
    "erp_boms",
    "erp_bom_components",
    "erp_work_orders",
    "erp_quality_checks",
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
    inspector = sa.inspect(bind)

    # 1. Procurement (Approvisionnement)
    if not inspector.has_table("erp_suppliers"):
        op.create_table(
            "erp_suppliers",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("code", sa.String(length=40), nullable=False),
            sa.Column("name", sa.String(length=180), nullable=False),
            sa.Column("contact_name", sa.String(length=140), nullable=True),
            sa.Column("email", sa.String(length=200), nullable=True),
            sa.Column("phone", sa.String(length=60), nullable=True),
            sa.Column("currency", sa.String(length=3), nullable=False, server_default="CAD"),
            sa.Column("payment_terms_days", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("lead_time_days", sa.Integer(), nullable=False, server_default="7"),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "code", name="uq_erp_suppliers_company_code"),
        )

    if not inspector.has_table("erp_purchase_orders"):
        op.create_table(
            "erp_purchase_orders",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("supplier_id", uid, sa.ForeignKey("erp_suppliers.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("po_number", sa.String(length=60), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
            sa.Column("currency", sa.String(length=3), nullable=False, server_default="CAD"),
            sa.Column("subtotal_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("tax_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("total_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("expected_delivery_date", sa.Date(), nullable=True),
            sa.Column("approved_by_user_id", uid, nullable=True),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", uid, nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "po_number", name="uq_erp_po_company_number"),
        )

    if not inspector.has_table("erp_purchase_order_lines"):
        op.create_table(
            "erp_purchase_order_lines",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("purchase_order_id", uid, sa.ForeignKey("erp_purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("sku", sa.String(length=80), nullable=False),
            sa.Column("description", sa.String(length=240), nullable=False),
            sa.Column("quantity_ordered", sa.Numeric(14, 3), nullable=False),
            sa.Column("quantity_received", sa.Numeric(14, 3), nullable=False, server_default="0"),
            sa.Column("unit_cost_cents", sa.BigInteger(), nullable=False),
            sa.Column("line_total_cents", sa.BigInteger(), nullable=False),
        )

    if not inspector.has_table("erp_goods_receipts"):
        op.create_table(
            "erp_goods_receipts",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("purchase_order_id", uid, sa.ForeignKey("erp_purchase_orders.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("receipt_number", sa.String(length=60), nullable=False),
            sa.Column("received_by_user_id", uid, nullable=True),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("warehouse_location", sa.String(length=120), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("accounting_entry_ref", sa.String(length=120), nullable=True),
            sa.Column("idempotency_key", sa.String(length=120), nullable=False),
            sa.UniqueConstraint("company_id", "idempotency_key", name="uq_erp_gr_company_idem"),
        )

    # 2. Projects (Projets)
    if not inspector.has_table("erp_projects"):
        op.create_table(
            "erp_projects",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("code", sa.String(length=40), nullable=False),
            sa.Column("name", sa.String(length=180), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("crm_client_id", uid, nullable=True),
            sa.Column("manager_user_id", uid, nullable=True),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="planning"),
            sa.Column("currency", sa.String(length=3), nullable=False, server_default="CAD"),
            sa.Column("budget_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("actual_cost_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("start_date", sa.Date(), nullable=True),
            sa.Column("target_end_date", sa.Date(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "code", name="uq_erp_projects_company_code"),
        )

    if not inspector.has_table("erp_project_tasks"):
        op.create_table(
            "erp_project_tasks",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("project_id", uid, sa.ForeignKey("erp_projects.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="todo"),
            sa.Column("priority", sa.String(length=16), nullable=False, server_default="medium"),
            sa.Column("assignee_user_id", uid, nullable=True),
            sa.Column("estimated_hours", sa.Numeric(10, 2), nullable=False, server_default="0"),
            sa.Column("logged_hours", sa.Numeric(10, 2), nullable=False, server_default="0"),
            sa.Column("due_date", sa.Date(), nullable=True),
            sa.Column("position_order", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        )

    if not inspector.has_table("erp_project_time_entries"):
        op.create_table(
            "erp_project_time_entries",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("project_id", uid, sa.ForeignKey("erp_projects.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("task_id", uid, sa.ForeignKey("erp_project_tasks.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("user_id", uid, nullable=False),
            sa.Column("work_date", sa.Date(), nullable=False),
            sa.Column("hours", sa.Numeric(8, 2), nullable=False),
            sa.Column("billable", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("hourly_rate_cents", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("currency", sa.String(length=3), nullable=False, server_default="CAD"),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        )

    # 3. Manufacturing (Fabrication)
    if not inspector.has_table("erp_boms"):
        op.create_table(
            "erp_boms",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("code", sa.String(length=40), nullable=False),
            sa.Column("product_name", sa.String(length=180), nullable=False),
            sa.Column("sku", sa.String(length=80), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
            sa.Column("yield_quantity", sa.Numeric(14, 3), nullable=False, server_default="1"),
            sa.Column("unit", sa.String(length=32), nullable=False, server_default="unit"),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "code", "version", name="uq_erp_boms_company_code_ver"),
        )

    if not inspector.has_table("erp_bom_components"):
        op.create_table(
            "erp_bom_components",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("bom_id", uid, sa.ForeignKey("erp_boms.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("component_sku", sa.String(length=80), nullable=False),
            sa.Column("component_name", sa.String(length=180), nullable=False),
            sa.Column("quantity_required", sa.Numeric(14, 3), nullable=False),
            sa.Column("unit", sa.String(length=32), nullable=False, server_default="unit"),
            sa.Column("unit_cost_cents", sa.BigInteger(), nullable=False, server_default="0"),
        )

    if not inspector.has_table("erp_work_orders"):
        op.create_table(
            "erp_work_orders",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("wo_number", sa.String(length=60), nullable=False),
            sa.Column("bom_id", uid, sa.ForeignKey("erp_boms.id", ondelete="RESTRICT"), nullable=False, index=True),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="planned"),
            sa.Column("quantity_planned", sa.Numeric(14, 3), nullable=False),
            sa.Column("quantity_produced", sa.Numeric(14, 3), nullable=False, server_default="0"),
            sa.Column("quantity_scrapped", sa.Numeric(14, 3), nullable=False, server_default="0"),
            sa.Column("scheduled_start", sa.Date(), nullable=True),
            sa.Column("scheduled_end", sa.Date(), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("assigned_user_id", uid, nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "wo_number", name="uq_erp_wo_company_number"),
        )

    if not inspector.has_table("erp_quality_checks"):
        op.create_table(
            "erp_quality_checks",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("work_order_id", uid, sa.ForeignKey("erp_work_orders.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("checkpoint_name", sa.String(length=180), nullable=False),
            sa.Column("result", sa.String(length=24), nullable=False, server_default="pending"),
            sa.Column("measured_value", sa.String(length=120), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("inspector_user_id", uid, nullable=True),
            sa.Column("inspected_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        )

    if is_pg:
        for table in _ERP_TABLES:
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
                bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table} TO {APP_ROLE}"))
            if _role_exists(bind, READER_ROLE):
                bind.execute(sa.text(f"GRANT SELECT ON TABLE public.{table} TO {READER_ROLE}"))
            if _role_exists(bind, BACKUP_ROLE):
                bind.execute(sa.text(f"GRANT SELECT ON TABLE public.{table} TO {BACKUP_ROLE}"))


def downgrade() -> None:
    for table in reversed(_ERP_TABLES):
        op.drop_table(table)
