"""Create the CRM prospect and in-store reservation tables that never had a migration.

Revision ID: 0112_crm_reservation_tables
Revises: 0111_platform_notifications_rls

``crm_leads``, ``crm_opportunities``, ``crm_activities``, ``crm_contacts`` and
``product_reservations`` are used by production code (CRM routers/services,
dashboard KPIs, retail reservations) but were only ever created by
``Base.metadata.create_all``. Alembic-only databases (fresh Sandbox, CI,
restores) therefore lacked them, and the 0056/0060/0090 RLS loops skipped them.

Additive and idempotent:

* a missing table is created (``company_id`` NOT NULL, FK to ``companies``,
  the model indexes); an existing table (historic ``create_all`` databases) is
  left untouched except for missing indexes;
* PostgreSQL: FORCE RLS with the standard ``<table>_tenant_isolation`` policy
  (``company_id = avenqo_tenant_id()``), the ``platform_business_deny``
  restrictive guard and the ``avenqo_app`` grants, for new and existing tables.

Downgrade keeps tables, rows and policies (never drop business data).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import apply_force_rls_policies

revision = "0112_crm_reservation_tables"
down_revision = "0111_platform_notifications_rls"
branch_labels = depends_on = None

TABLES = (
    "crm_leads",
    "crm_contacts",
    "crm_opportunities",
    "crm_activities",
    "product_reservations",
)

_INDEXES = {
    "crm_leads": (
        ("ix_crm_leads_company_id", ["company_id"]),
        ("ix_crm_leads_email", ["email"]),
        ("ix_crm_leads_status", ["status"]),
    ),
    "crm_contacts": (
        ("ix_crm_contacts_company_id", ["company_id"]),
        ("ix_crm_contacts_churn_risk", ["churn_risk"]),
        ("ix_crm_contacts_email", ["email"]),
    ),
    "crm_opportunities": (
        ("ix_crm_opportunities_company_id", ["company_id"]),
        ("ix_crm_opportunities_pipeline_id", ["pipeline_id"]),
        ("ix_crm_opportunities_lead_id", ["lead_id"]),
        ("ix_crm_opportunities_client_id", ["client_id"]),
        ("ix_crm_opportunities_stage_id", ["stage_id"]),
        ("ix_crm_opportunities_stage", ["stage"]),
    ),
    "crm_activities": (
        ("ix_crm_activities_company_id", ["company_id"]),
        ("ix_crm_activities_lead_id", ["lead_id"]),
        ("ix_crm_activities_client_id", ["client_id"]),
        ("ix_crm_activities_status", ["status"]),
    ),
    "product_reservations": (
        ("ix_product_reservations_company_id", ["company_id"]),
        ("ix_product_reservations_status", ["status"]),
        ("ix_product_reservations_reference_code", ["reference_code"]),
        ("ix_product_reservations_product_id", ["product_id"]),
    ),
}


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _key_columns() -> list:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
    ]


def _create_crm_leads() -> None:
    op.create_table(
        "crm_leads",
        *_key_columns(),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(50), nullable=True),
        sa.Column("company_name", sa.String(255), nullable=True),
        sa.Column("job_title", sa.String(150), nullable=True),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("estimated_value", sa.Float(), nullable=False),
        sa.Column("conversion_probability", sa.Float(), nullable=False),
        sa.Column("next_step", sa.String(255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("extra_data", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
    )


def _create_crm_contacts() -> None:
    op.create_table(
        "crm_contacts",
        *_key_columns(),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(50), nullable=True),
        sa.Column("company_name", sa.String(255), nullable=True),
        sa.Column("customer_lifetime_value", sa.Float(), nullable=False),
        sa.Column("churn_risk", sa.String(50), nullable=False),
        sa.Column("churn_risk_score", sa.Float(), nullable=False),
        sa.Column("churn_reason", sa.String(255), nullable=True),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
    )


def _create_crm_opportunities() -> None:
    op.create_table(
        "crm_opportunities",
        *_key_columns(),
        sa.Column("pipeline_id", sa.Uuid(), nullable=True),
        sa.Column("stage_id", sa.Uuid(), nullable=True),
        sa.Column("client_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=True),
        sa.Column("company_name", sa.String(255), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("currency", sa.String(10), nullable=False),
        sa.Column("stage", sa.String(50), nullable=False),
        sa.Column("probability", sa.Float(), nullable=False),
        sa.Column("expected_close_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pipeline_id"], ["crm_pipelines.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["stage_id"], ["crm_pipeline_stages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["client_id"], ["crm_clients.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["lead_id"], ["crm_leads.id"], ondelete="SET NULL"),
    )


def _create_crm_activities() -> None:
    op.create_table(
        "crm_activities",
        *_key_columns(),
        sa.Column("lead_id", sa.Uuid(), nullable=True),
        sa.Column("client_id", sa.Uuid(), nullable=True),
        sa.Column("activity_type", sa.String(50), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("priority", sa.String(50), nullable=False),
        sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("recommendation_reason", sa.String(255), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["lead_id"], ["crm_leads.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["client_id"], ["crm_clients.id"], ondelete="CASCADE"),
    )


def _create_product_reservations() -> None:
    op.create_table(
        "product_reservations",
        *_key_columns(),
        sa.Column("reference_code", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("product_id", sa.String(255), nullable=True),
        sa.Column("product_name", sa.String(255), nullable=False),
        sa.Column("sku", sa.String(120), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("client_name", sa.String(180), nullable=False),
        sa.Column("client_phone", sa.String(32), nullable=True),
        sa.Column("client_email", sa.String(255), nullable=True),
        sa.Column("pickup_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pickup_date_text", sa.String(100), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("source_connection_id", sa.Uuid(), nullable=True),
        sa.Column("source_provider", sa.String(32), nullable=True),
        sa.Column("source_freshness", sa.String(32), nullable=False),
        sa.Column("electronic_stock_locked", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancellation_reason", sa.String(255), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "reference_code", name="uq_reservation_company_reference"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
    )


_CREATORS = {
    "crm_leads": _create_crm_leads,
    "crm_contacts": _create_crm_contacts,
    "crm_opportunities": _create_crm_opportunities,
    "crm_activities": _create_crm_activities,
    "product_reservations": _create_product_reservations,
}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in TABLES:
        if not inspector.has_table(table):
            _CREATORS[table]()
    inspector = sa.inspect(bind)
    for table in TABLES:
        existing = {item["name"] for item in inspector.get_indexes(table)}
        for name, columns in _INDEXES[table]:
            if name not in existing:
                op.create_index(name, table, columns)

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
    # Business data (leads, contacts, reservations): never dropped by a rollback.
    pass
