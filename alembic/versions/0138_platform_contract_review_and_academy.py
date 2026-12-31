"""Platform contract legal approval RPC, read-only contract list RPC & Academy progress table.

Revision ID: 0138_platform_contract_review_and_academy
Revises: 0137_platform_company_metrics_and_grants

Fixes PermissionError in POST /api/v1/contracts/{type}/approve-legal-version
WITHOUT weakening PostgreSQL RLS or letting platform sessions bind a business
tenant: introduces two narrow SECURITY DEFINER RPCs owned by
``avenqo_platform_reader`` (grant-before-owner for NOINHERIT compatibility):
  - ``avenqo_platform_approve_contract_version(...)``: updates ONLY legal review
    metadata fields on ``company_contracts``.
  - ``avenqo_platform_list_company_contracts(p_company_id uuid)``: returns ONLY
    contract metadata (never contract content_text or tenant business tables).

Also adds ``user_academy_progress`` with ENABLE + FORCE ROW LEVEL SECURITY for
per-user interactive tour progress across AVENQO Academy.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision = "0138_platform_contract_review_and_academy"
down_revision = "0137_platform_company_metrics_and_grants"
branch_labels = depends_on = None

PLATFORM_ROLE = "avenqo_platform"
READER_ROLE = "avenqo_platform_reader"
BACKUP_ROLE = "avenqo_backup"

_APPROVE_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_approve_contract_version(
    p_company_id uuid,
    p_contract_type text,
    p_reviewer_id uuid,
    p_reviewer_email text,
    p_reviewer_name text,
    p_notes text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
VOLATILE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_row public.company_contracts%ROWTYPE;
    v_now text := to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"');
    v_meta jsonb;
    v_hash text;
BEGIN
    IF coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' THEN
        RAISE EXCEPTION 'platform_operator_required' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_row
    FROM public.company_contracts
    WHERE company_id = p_company_id
      AND upper(contract_type) = upper(p_contract_type)
    ORDER BY created_at DESC
    LIMIT 1
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN jsonb_build_object('found', false);
    END IF;

    IF v_row.status IN ('SIGNED', 'CUSTOMER_SIGNED', 'FULLY_EXECUTED') THEN
        RETURN jsonb_build_object('found', true, 'already_signed', true, 'status', v_row.status);
    END IF;

    v_hash := COALESCE(v_row.sha256_hash, encode(sha256(convert_to(COALESCE(v_row.content_text, ''), 'UTF8')), 'hex'));
    v_meta := COALESCE(v_row.metadata_json::jsonb, '{}'::jsonb) || jsonb_build_object(
        'approval_status', 'APPROVED_FOR_CUSTOMER_SIGNING',
        'legal_approved_by_user_id', p_reviewer_id::text,
        'legal_approved_by_email', p_reviewer_email,
        'legal_approved_by_name', p_reviewer_name,
        'legal_approved_at', v_now,
        'legal_approved_version', v_row.version,
        'legal_approved_content_hash', v_hash,
        'legal_review_notes', COALESCE(NULLIF(trim(p_notes), ''), 'Approved by authorized platform legal reviewer')
    );

    UPDATE public.company_contracts
    SET metadata_json = v_meta
    WHERE id = v_row.id;

    RETURN jsonb_build_object(
        'found', true,
        'already_signed', false,
        'contract_id', v_row.id::text,
        'company_id', v_row.company_id::text,
        'contract_type', v_row.contract_type,
        'version', v_row.version,
        'approval_status', 'APPROVED_FOR_CUSTOMER_SIGNING',
        'legal_approved_by_email', p_reviewer_email,
        'legal_approved_at', v_now,
        'legal_approved_version', v_row.version,
        'legal_approved_content_hash', v_hash
    );
END;
$$;
"""

_LIST_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_list_company_contracts(
    p_company_id uuid
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_result jsonb;
BEGIN
    IF coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' THEN
        RAISE EXCEPTION 'platform_operator_required' USING ERRCODE = '42501';
    END IF;

    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'id', id::text,
                'company_id', company_id::text,
                'contract_type', contract_type,
                'title', title,
                'status', status,
                'execution_state', execution_state,
                'version', version,
                'language', language,
                'signature_mode', signature_mode,
                'signatory_name', signatory_name,
                'signatory_title', signatory_title,
                'signatory_email', signatory_email,
                'signed_at', signed_at,
                'provider_signed_at', provider_signed_at,
                'sha256_hash', sha256_hash,
                'approval_status', COALESCE(metadata_json::jsonb ->> 'approval_status', 'NOT_LEGALLY_FINAL'),
                'legal_approved_at', metadata_json::jsonb ->> 'legal_approved_at',
                'legal_approved_by_email', metadata_json::jsonb ->> 'legal_approved_by_email'
            )
            ORDER BY contract_type
        ),
        '[]'::jsonb
    )
    INTO v_result
    FROM public.company_contracts
    WHERE company_id = p_company_id;

    RETURN COALESCE(v_result, '[]'::jsonb);
END;
$$;
"""


def _is_pg(bind) -> bool:
    return getattr(getattr(bind, "dialect", None), "name", None) == "postgresql"


def _role_exists(bind, role_name: str) -> bool:
    return bool(
        bind.execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
            {"r": role_name},
        ).scalar()
    )


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = _is_pg(bind)

    # 1. user_academy_progress table (both SQLite & PostgreSQL)
    inspector = sa.inspect(bind)
    if "user_academy_progress" not in inspector.get_table_names():
        op.create_table(
            "user_academy_progress",
            sa.Column("id", PGUUID(as_uuid=True) if is_pg else sa.String(36), primary_key=True),
            sa.Column("company_id", PGUUID(as_uuid=True) if is_pg else sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", PGUUID(as_uuid=True) if is_pg else sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("guide_slug", sa.String(120), nullable=False),
            sa.Column("tour_step", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("completed", sa.Boolean(), nullable=False, server_default=sa.text("false") if is_pg else sa.text("0")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("company_id", "user_id", "guide_slug", name="uq_user_academy_progress_key"),
        )
        op.create_index("ix_user_academy_progress_company_id", "user_academy_progress", ["company_id"])
        op.create_index("ix_user_academy_progress_user_id", "user_academy_progress", ["user_id"])

    if not is_pg:
        return

    # 2. Enforce tenant isolation (ENABLE + FORCE RLS) on user_academy_progress
    op.execute(sa.text("ALTER TABLE public.user_academy_progress ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE public.user_academy_progress FORCE ROW LEVEL SECURITY"))
    op.execute(sa.text("DROP POLICY IF EXISTS user_academy_progress_tenant_isolation ON public.user_academy_progress"))
    op.execute(sa.text("""
        CREATE POLICY user_academy_progress_tenant_isolation ON public.user_academy_progress
        USING (company_id = nullif(current_setting('app.current_company_id', true), '')::uuid)
        WITH CHECK (company_id = nullif(current_setting('app.current_company_id', true), '')::uuid)
    """))
    if _role_exists(bind, BACKUP_ROLE):
        op.execute(sa.text(f"""
            DO $$
            BEGIN
                GRANT SELECT ON public.user_academy_progress TO {BACKUP_ROLE};
            EXCEPTION WHEN insufficient_privilege THEN
                NULL;
            END $$;
        """))

    # 3. Narrow platform SECURITY DEFINER RPCs for contract legal review & metadata list
    op.execute(sa.text(_APPROVE_FN))
    op.execute(sa.text(_LIST_FN))
    op.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_platform_approve_contract_version(uuid, text, uuid, text, text, text) FROM PUBLIC"))
    op.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_platform_list_company_contracts(uuid) FROM PUBLIC"))

    if _role_exists(bind, PLATFORM_ROLE):
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_approve_contract_version(uuid, text, uuid, text, text, text) TO {PLATFORM_ROLE}"))
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_list_company_contracts(uuid) TO {PLATFORM_ROLE}"))

    reader_ready = bind.execute(
        sa.text("""
            SELECT EXISTS (
              SELECT 1 FROM pg_roles
              WHERE rolname = 'avenqo_platform_reader'
                AND NOT rolsuper AND rolbypassrls AND NOT rolcreaterole
                AND NOT rolcreatedb AND NOT rolcanlogin
                AND pg_has_role(current_user, oid, 'MEMBER')
            )
        """)
    ).scalar()
    if reader_ready:
        for stmt in (
            f"GRANT SELECT, UPDATE (metadata_json) ON public.company_contracts TO {READER_ROLE}",
        ):
            op.execute(sa.text(f"""
                DO $$
                BEGIN
                    {stmt};
                EXCEPTION WHEN insufficient_privilege THEN
                    NULL;
                END $$;
            """))
        op.execute(sa.text(f"ALTER FUNCTION public.avenqo_platform_approve_contract_version(uuid, text, uuid, text, text, text) OWNER TO {READER_ROLE}"))
        op.execute(sa.text(f"ALTER FUNCTION public.avenqo_platform_list_company_contracts(uuid) OWNER TO {READER_ROLE}"))


def downgrade() -> None:
    bind = op.get_bind()
    if _is_pg(bind):
        op.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_platform_approve_contract_version(uuid, text, uuid, text, text, text)"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_platform_list_company_contracts(uuid)"))
    op.drop_table("user_academy_progress")
