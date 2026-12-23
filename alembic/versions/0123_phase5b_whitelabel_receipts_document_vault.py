"""Phase 5B & 5B.1 tables: White-Label Commercial Sales, Payments & Universal Document Vault.

Revision ID: 0123_phase5b_whitelabel_receipts_document_vault
Revises: 0122_phase5a_enterprise_config_my_day

Additive only. All 3 tenant-scoped tables get forced PostgreSQL RLS,
GRANT to avenqo_app, and restrictive platform_business_deny policies.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0123_phase5b_whitelabel_receipts_document_vault"
down_revision = "0122_phase5a_enterprise_config_my_day"
branch_labels = depends_on = None

TABLES = (
    "commercial_sales",
    "commercial_sale_payments",
    "company_vault_documents",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("commercial_sales"):
        op.create_table(
            "commercial_sales",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("source_provider", sa.String(64), nullable=False),
            sa.Column("external_sale_id", sa.String(160), nullable=False),
            sa.Column("invoice_number", sa.String(80), nullable=False),
            sa.Column("source_mode", sa.String(24), nullable=False, server_default="realtime"),
            sa.Column("channel", sa.String(32), nullable=False, server_default="pos"),
            sa.Column("establishment_name", sa.String(160), nullable=True),
            sa.Column("cashier_register", sa.String(80), nullable=True),
            sa.Column("customer_email", sa.String(255), nullable=True),
            sa.Column("customer_name", sa.String(160), nullable=True),
            sa.Column("currency", sa.String(8), nullable=False),
            sa.Column("subtotal_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("discount_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("shipping_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("tax_total_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("tip_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("total_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("refunded_minor", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(32), nullable=False, server_default="paid"),
            sa.Column("sector_code", sa.String(64), nullable=True),
            sa.Column("items_json", sa.JSON(), nullable=False),
            sa.Column("taxes_json", sa.JSON(), nullable=False),
            sa.Column("company_identity_snapshot_json", sa.JSON(), nullable=False),
            sa.Column("template_version", sa.String(16), nullable=False, server_default="wl_v1"),
            sa.Column("original_document_ref", sa.String(255), nullable=True),
            sa.Column("accounting_transaction_id", sa.Uuid(), nullable=True),
            sa.Column("accounting_invoice_id", sa.Uuid(), nullable=True),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.UniqueConstraint(
                "company_id",
                "source_provider",
                "external_sale_id",
                name="uq_commercial_sales_company_source_ext",
            ),
        )
        op.create_index("ix_commercial_sales_company_id", "commercial_sales", ["company_id"])
        op.create_index("ix_commercial_sales_source_provider", "commercial_sales", ["source_provider"])
        op.create_index("ix_commercial_sales_external_sale_id", "commercial_sales", ["external_sale_id"])
        op.create_index("ix_commercial_sales_invoice_number", "commercial_sales", ["invoice_number"])
        op.create_index("ix_commercial_sales_occurred_at", "commercial_sales", ["occurred_at"])

    if not inspector.has_table("commercial_sale_payments"):
        op.create_table(
            "commercial_sale_payments",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("sale_id", sa.Uuid(), nullable=False),
            sa.Column("method", sa.String(48), nullable=False),
            sa.Column("amount_minor", sa.BigInteger(), nullable=False),
            sa.Column("currency", sa.String(8), nullable=False),
            sa.Column("payment_status", sa.String(32), nullable=False, server_default="received"),
            sa.Column("card_last4", sa.String(4), nullable=True),
            sa.Column("card_brand", sa.String(32), nullable=True),
            sa.Column("auth_code", sa.String(64), nullable=True),
            sa.Column("terminal_ref", sa.String(80), nullable=True),
            sa.Column("receipt_reference", sa.String(120), nullable=True),
            sa.Column("paid_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["sale_id"], ["commercial_sales.id"], ondelete="CASCADE"),
        )
        op.create_index("ix_commercial_sale_payments_company_id", "commercial_sale_payments", ["company_id"])
        op.create_index("ix_commercial_sale_payments_sale_id", "commercial_sale_payments", ["sale_id"])

    if not inspector.has_table("company_vault_documents"):
        op.create_table(
            "company_vault_documents",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("company_id", sa.Uuid(), nullable=False),
            sa.Column("source_module", sa.String(48), nullable=False),
            sa.Column("category", sa.String(48), nullable=False),
            sa.Column("document_kind", sa.String(48), nullable=True),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("filename", sa.String(255), nullable=False),
            sa.Column("mime_type", sa.String(120), nullable=False, server_default="application/pdf"),
            sa.Column("byte_size", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("sha256_hex", sa.String(64), nullable=False),
            sa.Column("storage_backend", sa.String(24), nullable=False, server_default="local_volume"),
            sa.Column("storage_key", sa.Text(), nullable=False),
            sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("parent_document_id", sa.Uuid(), nullable=True),
            sa.Column("linked_sale_id", sa.Uuid(), nullable=True),
            sa.Column("linked_payment_id", sa.Uuid(), nullable=True),
            sa.Column("linked_entity_type", sa.String(64), nullable=True),
            sa.Column("linked_entity_id", sa.String(120), nullable=True),
            sa.Column("is_original", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("visibility_roles_json", sa.JSON(), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("uploaded_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("retention_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["parent_document_id"], ["company_vault_documents.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["linked_sale_id"], ["commercial_sales.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["linked_payment_id"], ["commercial_sale_payments.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], ondelete="SET NULL"),
        )
        op.create_index("ix_company_vault_documents_company_id", "company_vault_documents", ["company_id"])
        op.create_index("ix_company_vault_documents_source_module", "company_vault_documents", ["source_module"])
        op.create_index("ix_company_vault_documents_category", "company_vault_documents", ["category"])
        op.create_index("ix_company_vault_documents_sha256_hex", "company_vault_documents", ["sha256_hex"])
        op.create_index("ix_company_vault_documents_linked_sale_id", "company_vault_documents", ["linked_sale_id"])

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
