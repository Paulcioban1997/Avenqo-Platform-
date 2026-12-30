"""Universal POS & Restaurant Intelligence tables (FORCE RLS, zero card PAN/CVV).

Revision ID: 0136_universal_pos_restaurant_engine
Revises: 0135_master_autonomous_erp_governance
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0136_universal_pos_restaurant_engine"
down_revision = "0135_master_autonomous_erp_governance"
branch_labels = depends_on = None

APP_ROLE = "avenqo_app"
READER_ROLE = "avenqo_platform_reader"
BACKUP_ROLE = "avenqo_backup"

_TABLES = (
    "pos_connections",
    "pos_locations",
    "pos_staff_mappings",
    "pos_orders",
    "pos_payments",
    "pos_sync_logs",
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

    if not inspector.has_table("pos_connections"):
        op.create_table(
            "pos_connections",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("provider", sa.String(length=64), nullable=False, index=True),
            sa.Column("display_name", sa.String(length=160), nullable=False),
            sa.Column("environment", sa.String(length=24), nullable=False, server_default="sandbox"),
            sa.Column("auth_mode", sa.String(length=32), nullable=False, server_default="oauth2"),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
            sa.Column("external_merchant_id", sa.String(length=160), nullable=True),
            sa.Column("encrypted_credentials", sa.Text(), nullable=True),
            sa.Column("scopes_json", json_type, nullable=True),
            sa.Column("read_only", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("records_synced", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_by_user_id", uid, nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "provider", "external_merchant_id", name="uq_pos_conn_company_prov_merchant"),
        )

    if not inspector.has_table("pos_locations"):
        op.create_table(
            "pos_locations",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("connection_id", uid, sa.ForeignKey("pos_connections.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("external_location_id", sa.String(length=160), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("address", sa.String(length=300), nullable=True),
            sa.Column("city", sa.String(length=120), nullable=True),
            sa.Column("region", sa.String(length=120), nullable=True),
            sa.Column("country_code", sa.String(length=2), nullable=True),
            sa.Column("timezone", sa.String(length=64), nullable=False, server_default="UTC"),
            sa.Column("currency", sa.String(length=3), nullable=False, server_default="CAD"),
            sa.Column("latitude", sa.Float(), nullable=True),
            sa.Column("longitude", sa.Float(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("metadata_json", json_type, nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "connection_id", "external_location_id", name="uq_pos_loc_ext"),
        )

    if not inspector.has_table("pos_staff_mappings"):
        op.create_table(
            "pos_staff_mappings",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("connection_id", uid, sa.ForeignKey("pos_connections.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("external_staff_id", sa.String(length=160), nullable=False),
            sa.Column("display_name", sa.String(length=160), nullable=False),
            sa.Column("pos_role", sa.String(length=64), nullable=False, server_default="server"),
            sa.Column("location_ids_json", json_type, nullable=True),
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "connection_id", "external_staff_id", name="uq_pos_staff_ext"),
        )

    if not inspector.has_table("pos_orders"):
        op.create_table(
            "pos_orders",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("connection_id", uid, sa.ForeignKey("pos_connections.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("location_id", uid, sa.ForeignKey("pos_locations.id", ondelete="SET NULL"), nullable=True, index=True),
            sa.Column("provider", sa.String(length=64), nullable=False, index=True),
            sa.Column("external_order_id", sa.String(length=160), nullable=False),
            sa.Column("source_mode", sa.String(length=24), nullable=False, server_default="sandbox"),
            sa.Column("channel", sa.String(length=32), nullable=False, server_default="pos"),
            sa.Column("order_state", sa.String(length=32), nullable=False, server_default="completed"),
            sa.Column("table_label", sa.String(length=64), nullable=True),
            sa.Column("register_id", sa.String(length=80), nullable=True),
            sa.Column("external_staff_id", sa.String(length=160), nullable=True, index=True),
            sa.Column("customer_name", sa.String(length=160), nullable=True),
            sa.Column("currency", sa.String(length=3), nullable=False),
            sa.Column("gross_sales_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("discount_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("tax_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("tip_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("refunded_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("net_sales_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("total_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("ingredient_cost_minor", sa.BigInteger(), nullable=True),
            sa.Column("items_json", json_type, nullable=True),
            sa.Column("taxes_json", json_type, nullable=True),
            sa.Column("commercial_sale_id", uid, nullable=True, index=True),
            sa.Column("reconciled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, index=True),
            sa.Column("timezone", sa.String(length=64), nullable=False, server_default="UTC"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "provider", "external_order_id", name="uq_pos_order_idem"),
        )

    if not inspector.has_table("pos_payments"):
        op.create_table(
            "pos_payments",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("connection_id", uid, sa.ForeignKey("pos_connections.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("order_id", uid, sa.ForeignKey("pos_orders.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("provider", sa.String(length=64), nullable=False),
            sa.Column("external_payment_id", sa.String(length=160), nullable=False),
            sa.Column("payment_type", sa.String(length=32), nullable=False, server_default="card"),
            sa.Column("entry_kind", sa.String(length=24), nullable=False, server_default="payment"),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
            sa.Column("currency", sa.String(length=3), nullable=False),
            sa.Column("amount_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("tip_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("provider_fee_minor", sa.BigInteger(), nullable=True),
            sa.Column("card_brand", sa.String(length=32), nullable=True),
            sa.Column("card_last4", sa.String(length=4), nullable=True),
            sa.Column("payout_reference", sa.String(length=160), nullable=True),
            sa.Column("paid_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "provider", "external_payment_id", name="uq_pos_payment_idem"),
        )

    if not inspector.has_table("pos_sync_logs"):
        op.create_table(
            "pos_sync_logs",
            sa.Column("id", uid, primary_key=True),
            sa.Column("company_id", uid, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("connection_id", uid, sa.ForeignKey("pos_connections.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("provider", sa.String(length=64), nullable=False),
            sa.Column("event_kind", sa.String(length=32), nullable=False),
            sa.Column("idempotency_key", sa.String(length=160), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="ok"),
            sa.Column("records_ingested", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("duplicates_skipped", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("safe_metadata", json_type, nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("company_id", "provider", "idempotency_key", name="uq_pos_sync_idem"),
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
                grants = "SELECT, INSERT" if table == "pos_sync_logs" else "SELECT, INSERT, UPDATE, DELETE"
                bind.execute(sa.text(f"GRANT {grants} ON TABLE public.{table} TO {APP_ROLE}"))
            if _role_exists(bind, READER_ROLE):
                bind.execute(sa.text(f"GRANT SELECT ON TABLE public.{table} TO {READER_ROLE}"))
            if _role_exists(bind, BACKUP_ROLE):
                bind.execute(sa.text(f"GRANT SELECT ON TABLE public.{table} TO {BACKUP_ROLE}"))


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_table(table)
