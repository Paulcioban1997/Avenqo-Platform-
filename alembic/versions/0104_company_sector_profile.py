"""Canonical company sector profile, source sector evidence and Super Admin grant.

Additive only:
- live_industry_profiles.industry_code / declared_source
- companies.sector_code (canonical primary code; the only new column the
  platform role may read, through an explicit column grant)
- company_sector_evidence (tenant table, FORCE RLS + platform zero access)

Existing companies are backfilled from their engine sector rows, otherwise
from the free-text industry they declared. Nothing is deleted or overwritten:
backfill only fills NULL columns and only adds a primary row where none exists.

Revision ID: 0104_company_sector_profile
Revises: 0103_platform_company_account_status
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

from backend.app.services.postgres_app_role import APP_ROLE
from backend.app.services.tenant_rls import RLS_EXPANSION_0104, apply_force_rls_policies, revoke_force_rls_policies

revision = "0104_company_sector_profile"
down_revision = "0103_platform_company_account_status"
branch_labels = depends_on = None

_PLATFORM_DENY = (
    "CREATE POLICY platform_business_deny ON company_sector_evidence AS RESTRICTIVE FOR ALL TO PUBLIC "
    "USING (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on') "
    "WITH CHECK (coalesce(current_setting('app.platform_operator', true), 'off') <> 'on')"
)


def _columns(table: str) -> set[str]:
    return {column["name"] for column in inspect(op.get_bind()).get_columns(table)}


def _add_column_if_missing(table: str, column: sa.Column) -> None:
    if column.name not in _columns(table):
        op.add_column(table, column)


def _bind_tenant(bind, company_id) -> None:
    # Tenant tables use FORCE RLS, which also applies to the migration owner.
    if bind.dialect.name == "postgresql":
        bind.execute(text("SELECT set_config('app.current_company_id', :cid, true)"), {"cid": str(company_id or "")})


def _backfill(bind) -> None:
    from backend.app.services.company_sector_profile import engine_sector_for
    from shared.company_sectors import ENGINE_SECTOR_DEFAULT_CODE, resolve_company_sector_code

    uuid_is_native = bind.dialect.name == "postgresql"
    companies = bind.execute(text("SELECT id, industry FROM companies")).all()
    for company in companies:
        _bind_tenant(bind, company.id)
        for row in bind.execute(
            text("SELECT id, sector_code FROM live_industry_profiles WHERE company_id = :cid AND industry_code IS NULL"),
            {"cid": company.id},
        ).all():
            bind.execute(
                text(
                    "UPDATE live_industry_profiles SET industry_code = :code, "
                    "declared_source = coalesce(declared_source, 'backfill') WHERE id = :id"
                ),
                {"code": ENGINE_SECTOR_DEFAULT_CODE.get(row.sector_code, "custom"), "id": row.id},
            )
        primary = bind.execute(
            text(
                "SELECT industry_code FROM live_industry_profiles "
                "WHERE company_id = :cid AND is_active = :active "
                "ORDER BY is_primary DESC, sector_code LIMIT 1"
            ),
            {"cid": company.id, "active": True},
        ).first()
        if primary is not None:
            code = primary.industry_code or "custom"
        else:
            refined = bind.execute(
                text("SELECT refined_industry FROM company_onboarding WHERE company_id = :cid"),
                {"cid": company.id},
            ).scalar()
            code, _method = resolve_company_sector_code(refined or company.industry)
            engine = engine_sector_for(code, refined or company.industry)
            exists = bind.execute(
                text("SELECT 1 FROM live_industry_profiles WHERE company_id = :cid AND sector_code = :sector"),
                {"cid": company.id, "sector": engine},
            ).first()
            if exists is None:
                bind.execute(
                    text(
                        "INSERT INTO live_industry_profiles (id, company_id, sector_code, industry_code, declared_source, "
                        "custom_name, is_primary, is_active, kpi_config_json, workflow_config_json, "
                        "operational_form_schema_json, created_at, updated_at) VALUES (:id, :cid, :sector, :code, "
                        "'backfill', :custom, :primary, :active, '[]', '[]', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                    ),
                    {
                        "id": uuid.uuid4() if uuid_is_native else str(uuid.uuid4()),
                        "cid": company.id,
                        "sector": engine,
                        "code": code,
                        "custom": ((refined or company.industry) or None) if code == "custom" else None,
                        "primary": True,
                        "active": True,
                    },
                )
        bind.execute(
            text("UPDATE companies SET sector_code = :code WHERE id = :cid AND sector_code IS NULL"),
            {"code": code, "cid": company.id},
        )
    _bind_tenant(bind, "")


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    uuid_t = sa.dialects.postgresql.UUID(as_uuid=True) if is_pg else sa.String(36)

    _add_column_if_missing("live_industry_profiles", sa.Column("industry_code", sa.String(64), nullable=True))
    _add_column_if_missing("live_industry_profiles", sa.Column("declared_source", sa.String(32), nullable=True))
    _add_column_if_missing("companies", sa.Column("sector_code", sa.String(64), nullable=True))

    if not inspect(bind).has_table("company_sector_evidence"):
        op.create_table(
            "company_sector_evidence",
            sa.Column("id", uuid_t, primary_key=True, nullable=False),
            sa.Column("company_id", uuid_t, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("source_key", sa.String(128), nullable=False),
            sa.Column("source_name", sa.String(255), nullable=False, server_default=""),
            sa.Column("sector_code", sa.String(64), nullable=False),
            sa.Column("industry_code", sa.String(64), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
            sa.Column("provenance_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
            sa.Column("status", sa.String(16), nullable=False, server_default="suggested"),
            sa.Column("detected_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("company_id", "source_key", "sector_code", name="uq_company_sector_evidence_source"),
        )
        op.create_index("ix_company_sector_evidence_company_id", "company_sector_evidence", ["company_id"])

    _backfill(bind)

    if not is_pg:
        return
    apply_force_rls_policies(bind, RLS_EXPANSION_0104)
    if bind.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar():
        bind.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE company_sector_evidence TO {APP_ROLE}"))
    bind.execute(text("DROP POLICY IF EXISTS platform_business_deny ON company_sector_evidence"))
    bind.execute(text(_PLATFORM_DENY))
    if bind.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_platform'")).scalar():
        bind.execute(text("GRANT SELECT (sector_code) ON companies TO avenqo_platform"))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        if bind.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_platform'")).scalar():
            bind.execute(text("REVOKE SELECT (sector_code) ON companies FROM avenqo_platform"))
        bind.execute(text("DROP POLICY IF EXISTS platform_business_deny ON company_sector_evidence"))
        revoke_force_rls_policies(bind, RLS_EXPANSION_0104)
    # Columns and evidence rows are kept: rollback never discards declarations.
