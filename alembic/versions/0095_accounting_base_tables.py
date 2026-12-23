"""Create missing accounting base tables on fresh databases; retain existing rows.

0089 extended these tables only when they already existed from historic startup
create_all. A clean Alembic install must also create them and enforce tenant RLS.
Schema below is frozen at this revision, not imported from mutable ORM models.
"""
from alembic import op
import sqlalchemy as sa
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0095_accounting_base_tables"
down_revision = "0094_platform_zero_access"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    if 'accounting_invoices' not in existing:
        op.create_table('accounting_invoices',
            sa.Column('id', sa.UUID(), nullable=False, primary_key=True),
            sa.Column('company_id', sa.UUID(), nullable=False),
            sa.Column('invoice_number', sa.String(length=100), nullable=False),
            sa.Column('invoice_type', sa.String(length=50), nullable=False),
            sa.Column('document_nature', sa.String(length=50), nullable=False),
            sa.Column('direction', sa.String(length=32), nullable=True),
            sa.Column('company_role', sa.String(length=50), nullable=True),
            sa.Column('party_name', sa.String(length=255), nullable=False),
            sa.Column('issuer_name', sa.String(length=255), nullable=True),
            sa.Column('recipient_name', sa.String(length=255), nullable=True),
            sa.Column('issue_date', sa.DateTime(timezone=True), nullable=False),
            sa.Column('due_date', sa.DateTime(timezone=True), nullable=False),
            sa.Column('subtotal_amount', sa.Float(), nullable=True),
            sa.Column('tax_amount', sa.Float(), nullable=False),
            sa.Column('tax_breakdown', sa.JSON(), nullable=False),
            sa.Column('total_amount', sa.Float(), nullable=False),
            sa.Column('paid_amount', sa.Float(), nullable=False),
            sa.Column('currency', sa.String(length=10), nullable=False),
            sa.Column('status', sa.String(length=50), nullable=False),
            sa.Column('is_confirmed', sa.Boolean(), nullable=False),
            sa.Column('notes', sa.Text(), nullable=True),
            sa.Column('line_items', sa.JSON(), nullable=False),
            sa.Column('source_module', sa.String(length=50), nullable=False),
            sa.Column('external_id', sa.String(length=255), nullable=True),
            sa.Column('idempotency_key', sa.String(length=255), nullable=True),
            sa.Column('document_id', sa.UUID(), nullable=True),
            sa.Column('dataset_id', sa.UUID(), nullable=True),
            sa.Column('file_sha256', sa.String(length=64), nullable=True),
            sa.Column('duplicate_fingerprint', sa.String(length=128), nullable=True),
            sa.Column('duplicate_warning', sa.Boolean(), nullable=False),
            sa.Column('duplicate_candidates', sa.JSON(), nullable=False),
            sa.Column('verification_status', sa.String(length=50), nullable=False),
            sa.Column('accounting_status', sa.String(length=50), nullable=False),
            sa.Column('confidence_score', sa.Float(), nullable=True),
            sa.Column('classification_rationale', sa.Text(), nullable=True),
            sa.Column('revision_history', sa.JSON(), nullable=False),
            sa.Column('extra_data', sa.JSON(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(['document_id'], ['tenant_documents.id'], ondelete='SET NULL'),
            sa.ForeignKeyConstraint(['dataset_id'], ['datasets.id'], ondelete='SET NULL'),
            sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ondelete='CASCADE'),
            sa.UniqueConstraint('company_id', 'idempotency_key', name='uq_accounting_inv_company_idempotency'),
        )
        op.create_index('ix_accounting_invoices_accounting_status', 'accounting_invoices', ['accounting_status'], unique=False)
        op.create_index('ix_accounting_invoices_company_id', 'accounting_invoices', ['company_id'], unique=False)
        op.create_index('ix_accounting_invoices_dataset_id', 'accounting_invoices', ['dataset_id'], unique=False)
        op.create_index('ix_accounting_invoices_direction', 'accounting_invoices', ['direction'], unique=False)
        op.create_index('ix_accounting_invoices_document_id', 'accounting_invoices', ['document_id'], unique=False)
        op.create_index('ix_accounting_invoices_document_nature', 'accounting_invoices', ['document_nature'], unique=False)
        op.create_index('ix_accounting_invoices_due_date', 'accounting_invoices', ['due_date'], unique=False)
        op.create_index('ix_accounting_invoices_duplicate_fingerprint', 'accounting_invoices', ['duplicate_fingerprint'], unique=False)
        op.create_index('ix_accounting_invoices_external_id', 'accounting_invoices', ['external_id'], unique=False)
        op.create_index('ix_accounting_invoices_file_sha256', 'accounting_invoices', ['file_sha256'], unique=False)
        op.create_index('ix_accounting_invoices_idempotency_key', 'accounting_invoices', ['idempotency_key'], unique=False)
        op.create_index('ix_accounting_invoices_invoice_number', 'accounting_invoices', ['invoice_number'], unique=False)
        op.create_index('ix_accounting_invoices_invoice_type', 'accounting_invoices', ['invoice_type'], unique=False)
        op.create_index('ix_accounting_invoices_source_module', 'accounting_invoices', ['source_module'], unique=False)
        op.create_index('ix_accounting_invoices_status', 'accounting_invoices', ['status'], unique=False)
        op.create_index('ix_accounting_invoices_verification_status', 'accounting_invoices', ['verification_status'], unique=False)
    if 'accounting_transactions' not in existing:
        op.create_table('accounting_transactions',
            sa.Column('id', sa.UUID(), nullable=False, primary_key=True),
            sa.Column('company_id', sa.UUID(), nullable=False),
            sa.Column('transaction_date', sa.DateTime(timezone=True), nullable=False),
            sa.Column('transaction_type', sa.String(length=50), nullable=False),
            sa.Column('entry_kind', sa.String(length=50), nullable=False),
            sa.Column('category', sa.String(length=100), nullable=False),
            sa.Column('description', sa.String(length=255), nullable=False),
            sa.Column('amount', sa.Float(), nullable=False),
            sa.Column('subtotal_amount', sa.Float(), nullable=True),
            sa.Column('currency', sa.String(length=10), nullable=False),
            sa.Column('status', sa.String(length=50), nullable=False),
            sa.Column('is_confirmed', sa.Boolean(), nullable=False),
            sa.Column('tax_amount', sa.Float(), nullable=False),
            sa.Column('reference_id', sa.String(length=100), nullable=True),
            sa.Column('source_module', sa.String(length=50), nullable=False),
            sa.Column('external_id', sa.String(length=255), nullable=True),
            sa.Column('idempotency_key', sa.String(length=255), nullable=True),
            sa.Column('document_id', sa.UUID(), nullable=True),
            sa.Column('dataset_id', sa.UUID(), nullable=True),
            sa.Column('invoice_id', sa.UUID(), nullable=True),
            sa.Column('verification_status', sa.String(length=50), nullable=False),
            sa.Column('accounting_status', sa.String(length=50), nullable=False),
            sa.Column('confidence_score', sa.Float(), nullable=True),
            sa.Column('classification_rationale', sa.Text(), nullable=True),
            sa.Column('duplicate_fingerprint', sa.String(length=128), nullable=True),
            sa.Column('revision_history', sa.JSON(), nullable=False),
            sa.Column('extra_data', sa.JSON(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(['invoice_id'], ['accounting_invoices.id'], ondelete='SET NULL'),
            sa.ForeignKeyConstraint(['document_id'], ['tenant_documents.id'], ondelete='SET NULL'),
            sa.ForeignKeyConstraint(['dataset_id'], ['datasets.id'], ondelete='SET NULL'),
            sa.ForeignKeyConstraint(['company_id'], ['companies.id'], ondelete='CASCADE'),
            sa.UniqueConstraint('company_id', 'idempotency_key', name='uq_accounting_tx_company_idempotency'),
        )
        op.create_index('ix_accounting_transactions_accounting_status', 'accounting_transactions', ['accounting_status'], unique=False)
        op.create_index('ix_accounting_transactions_category', 'accounting_transactions', ['category'], unique=False)
        op.create_index('ix_accounting_transactions_company_id', 'accounting_transactions', ['company_id'], unique=False)
        op.create_index('ix_accounting_transactions_dataset_id', 'accounting_transactions', ['dataset_id'], unique=False)
        op.create_index('ix_accounting_transactions_document_id', 'accounting_transactions', ['document_id'], unique=False)
        op.create_index('ix_accounting_transactions_duplicate_fingerprint', 'accounting_transactions', ['duplicate_fingerprint'], unique=False)
        op.create_index('ix_accounting_transactions_entry_kind', 'accounting_transactions', ['entry_kind'], unique=False)
        op.create_index('ix_accounting_transactions_external_id', 'accounting_transactions', ['external_id'], unique=False)
        op.create_index('ix_accounting_transactions_idempotency_key', 'accounting_transactions', ['idempotency_key'], unique=False)
        op.create_index('ix_accounting_transactions_invoice_id', 'accounting_transactions', ['invoice_id'], unique=False)
        op.create_index('ix_accounting_transactions_reference_id', 'accounting_transactions', ['reference_id'], unique=False)
        op.create_index('ix_accounting_transactions_source_module', 'accounting_transactions', ['source_module'], unique=False)
        op.create_index('ix_accounting_transactions_status', 'accounting_transactions', ['status'], unique=False)
        op.create_index('ix_accounting_transactions_transaction_date', 'accounting_transactions', ['transaction_date'], unique=False)
        op.create_index('ix_accounting_transactions_transaction_type', 'accounting_transactions', ['transaction_type'], unique=False)
        op.create_index('ix_accounting_transactions_verification_status', 'accounting_transactions', ['verification_status'], unique=False)
    tables = ("accounting_invoices", "accounting_transactions")
    apply_force_rls_policies(bind, tables)
    if bind.dialect.name == "postgresql":
        for table in tables:
            bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO avenqo_app"))
            # No platform SQL grants, even if a database had legacy public grants.
            bind.execute(sa.text(f"REVOKE ALL ON TABLE {table} FROM PUBLIC, avenqo_platform"))
            present = bind.execute(sa.text("SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename=:table AND policyname='platform_business_deny'"), {"table": table}).scalar()
            if not present:
                bind.execute(sa.text(f"CREATE POLICY platform_business_deny ON {table} AS RESTRICTIVE FOR ALL TO PUBLIC USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"))


def downgrade() -> None:
    # Financial rows and their isolation policies must survive rollback.
    pass
