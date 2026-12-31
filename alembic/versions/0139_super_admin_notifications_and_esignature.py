"""Super Admin Commercial Notification Center & E-Signature OTP Separation.

Revision ID: 0139_super_admin_notifications_and_esignature
Revises: 0138_platform_contract_review_and_academy

Extends ``platform_notifications`` (keeping ENABLE + FORCE ROW LEVEL SECURITY) with:
- nullable ``company_id`` (for public ``/contact`` inquiries & unmatched email bounces)
- ``category``, ``priority``, ``environment_mode`` (``test`` / ``live``)
- ``read_at``, ``read_by_user_id`` (UPDATE-only grant to ``avenqo_platform``)
- email delivery tracking: ``email_delivery_status``, ``email_provider_message_id``,
  ``email_delivery_attempts``, ``email_last_error``, ``email_sent_at``

Adds narrow SECURITY DEFINER RPCs owned by ``avenqo_platform_reader`` (grant-before-owner
for NOINHERIT compatibility):
- ``avenqo_platform_record_email_delivery``
- ``avenqo_platform_update_delivery_by_provider_id``
- upgraded ``avenqo_platform_list_company_contracts`` (includes ``has_pdf``, ``pdf_sha256``,
  ``signature_method``, ``otp_verified_at``)
- ``avenqo_platform_get_company_contract_pdf`` (metadata + ``storage_path`` + ``pdf_sha256``)

Extends ``contract_signing_challenges`` with ``verified_at`` so OTP verification is
strictly separated from the voluntary contract-signing action (``used_at``).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision = "0139_super_admin_notifications_and_esignature"
down_revision = "0138_platform_contract_review_and_academy"
branch_labels = depends_on = None

PLATFORM_ROLE = "avenqo_platform"
APP_ROLE = "avenqo_app"
READER_ROLE = "avenqo_platform_reader"
BACKUP_ROLE = "avenqo_backup"

_ALL_PN_COLUMNS = (
    "id, event_key, event_type, company_id, safe_metadata, created_at, "
    "category, priority, environment_mode, read_at, read_by_user_id, "
    "email_delivery_status, email_provider_message_id, email_delivery_attempts, "
    "email_last_error, email_sent_at"
)

_MARK_READ_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_mark_notifications_read(
    p_notification_id uuid,
    p_user_id uuid
)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
VOLATILE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_count integer;
BEGIN
    IF coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' THEN
        RAISE EXCEPTION 'platform_operator_required' USING ERRCODE = '42501';
    END IF;

    IF p_notification_id IS NOT NULL THEN
        UPDATE public.platform_notifications
        SET read_at = now(), read_by_user_id = p_user_id
        WHERE id = p_notification_id
          AND read_at IS NULL;
    ELSE
        UPDATE public.platform_notifications
        SET read_at = now(), read_by_user_id = p_user_id
        WHERE read_at IS NULL;
    END IF;

    GET DIAGNOSTICS v_count = ROW_COUNT;
    RETURN v_count;
END;
$$;
"""

_RECORD_DELIVERY_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_record_email_delivery(
    p_event_key text,
    p_status text,
    p_provider_message_id text,
    p_attempts integer,
    p_last_error text
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
VOLATILE
SET search_path = public, pg_temp
AS $$
BEGIN
    UPDATE public.platform_notifications
    SET
        email_delivery_status = left(COALESCE(NULLIF(trim(p_status), ''), 'pending'), 32),
        email_provider_message_id = CASE
            WHEN p_provider_message_id IS NOT NULL AND trim(p_provider_message_id) <> ''
            THEN left(trim(p_provider_message_id), 128)
            ELSE email_provider_message_id
        END,
        email_delivery_attempts = GREATEST(COALESCE(p_attempts, 0), COALESCE(email_delivery_attempts, 0)),
        email_last_error = CASE
            WHEN p_last_error IS NOT NULL AND trim(p_last_error) <> ''
            THEN left(trim(p_last_error), 240)
            ELSE NULL
        END,
        email_sent_at = CASE
            WHEN p_status IN ('sent', 'email_accepted', 'delivered', 'sandbox_internal_capture')
            THEN COALESCE(email_sent_at, now())
            ELSE email_sent_at
        END
    WHERE event_key = p_event_key;
END;
$$;
"""

_UPDATE_BY_PROVIDER_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_update_delivery_by_provider_id(
    p_provider_message_id text,
    p_status text,
    p_last_error text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
VOLATILE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_updated_id uuid;
    v_event_type text;
    v_company_id uuid;
BEGIN
    IF p_provider_message_id IS NULL OR trim(p_provider_message_id) = '' THEN
        RETURN jsonb_build_object('updated', false);
    END IF;

    UPDATE public.platform_notifications
    SET
        email_delivery_status = left(COALESCE(NULLIF(trim(p_status), ''), email_delivery_status), 32),
        email_last_error = CASE
            WHEN p_last_error IS NOT NULL AND trim(p_last_error) <> ''
            THEN left(trim(p_last_error), 240)
            ELSE email_last_error
        END
    WHERE email_provider_message_id = trim(p_provider_message_id)
    RETURNING id, event_type, company_id
    INTO v_updated_id, v_event_type, v_company_id;

    IF v_updated_id IS NULL THEN
        RETURN jsonb_build_object('updated', false);
    END IF;

    RETURN jsonb_build_object(
        'updated', true,
        'id', v_updated_id::text,
        'event_type', v_event_type,
        'company_id', CASE WHEN v_company_id IS NOT NULL THEN v_company_id::text ELSE NULL END
    );
END;
$$;
"""

_LIST_CONTRACTS_FN = """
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
                'pdf_sha256', pdf_sha256,
                'has_pdf', (storage_path IS NOT NULL AND trim(storage_path) <> ''),
                'signature_method', COALESCE(metadata_json::jsonb ->> 'signature_method', NULL),
                'otp_verified_at', COALESCE(metadata_json::jsonb ->> 'otp_verified_at', NULL),
                'signer_timezone', COALESCE(metadata_json::jsonb ->> 'signer_timezone', NULL),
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

_GET_CONTRACT_PDF_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_get_company_contract_pdf(
    p_company_id uuid,
    p_contract_type text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_row public.company_contracts%ROWTYPE;
BEGIN
    IF coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' THEN
        RAISE EXCEPTION 'platform_operator_required' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_row
    FROM public.company_contracts
    WHERE company_id = p_company_id
      AND upper(contract_type) = upper(p_contract_type)
    ORDER BY created_at DESC
    LIMIT 1;

    IF NOT FOUND THEN
        RETURN jsonb_build_object('found', false);
    END IF;

    RETURN jsonb_build_object(
        'found', true,
        'contract_id', v_row.id::text,
        'contract_type', v_row.contract_type,
        'version', v_row.version,
        'status', v_row.status,
        'storage_path', v_row.storage_path,
        'pdf_sha256', v_row.pdf_sha256
    );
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
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    # 1. Extend platform_notifications
    if "platform_notifications" in tables:
        cols = {c["name"] for c in inspector.get_columns("platform_notifications")}
        if is_pg:
            op.alter_column("platform_notifications", "company_id", existing_type=PGUUID(as_uuid=True), nullable=True)
        else:
            with op.batch_alter_table("platform_notifications") as batch_op:
                batch_op.alter_column("company_id", existing_type=sa.String(36), nullable=True)

        additions: list[sa.Column] = [
            sa.Column("category", sa.String(40), nullable=False, server_default="commercial"),
            sa.Column("priority", sa.String(24), nullable=False, server_default="info"),
            sa.Column("environment_mode", sa.String(12), nullable=False, server_default="test"),
            sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("read_by_user_id", PGUUID(as_uuid=True) if is_pg else sa.String(36), nullable=True),
            sa.Column("email_delivery_status", sa.String(32), nullable=False, server_default="pending"),
            sa.Column("email_provider_message_id", sa.String(128), nullable=True),
            sa.Column("email_delivery_attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("email_last_error", sa.String(240), nullable=True),
            sa.Column("email_sent_at", sa.DateTime(timezone=True), nullable=True),
        ]
        for col in additions:
            if col.name not in cols:
                op.add_column("platform_notifications", col)

        existing_indexes = {i["name"] for i in sa.inspect(bind).get_indexes("platform_notifications")}
        for idx_name, idx_cols in (
            ("ix_platform_notifications_category", ["category"]),
            ("ix_platform_notifications_environment_mode", ["environment_mode"]),
            ("ix_platform_notifications_read_at", ["read_at"]),
            ("ix_platform_notifications_email_provider_message_id", ["email_provider_message_id"]),
        ):
            if idx_name not in existing_indexes:
                op.create_index(idx_name, "platform_notifications", idx_cols)

    # 2. Extend contract_signing_challenges with verified_at (OTP separated from signing)
    if "contract_signing_challenges" in tables:
        ccols = {c["name"] for c in sa.inspect(bind).get_columns("contract_signing_challenges")}
        if "verified_at" not in ccols:
            op.add_column(
                "contract_signing_challenges",
                sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
            )

    if not is_pg:
        return

    # 3. Backfill environment_mode accurately from safe_metadata->>'livemode'
    op.execute(sa.text("""
        UPDATE public.platform_notifications
        SET environment_mode = CASE
            WHEN (safe_metadata::jsonb ->> 'livemode') = 'true' THEN 'live'
            ELSE 'test'
        END
        WHERE environment_mode = 'test'
          AND (safe_metadata::jsonb ->> 'livemode') = 'true'
    """))

    # 4. Keep ENABLE + FORCE RLS and tighten grants on platform_notifications
    op.execute(sa.text("ALTER TABLE public.platform_notifications ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text("ALTER TABLE public.platform_notifications FORCE ROW LEVEL SECURITY"))

    op.execute(sa.text("DROP POLICY IF EXISTS tenant_insert_own_company ON public.platform_notifications"))
    op.execute(sa.text("""
        CREATE POLICY tenant_insert_own_company ON public.platform_notifications
        FOR INSERT TO avenqo_app
        WITH CHECK (
            coalesce(current_setting('app.platform_operator', true), 'off') <> 'on'
            AND (
                current_setting('app.bypass_rls', true) = 'on'
                OR company_id IS NULL
                OR company_id = avenqo_tenant_id()
            )
        )
    """))

    op.execute(sa.text("DROP POLICY IF EXISTS platform_operator_mark_read ON public.platform_notifications"))
    op.execute(sa.text("DROP POLICY IF EXISTS platform_operator_insert_own ON public.platform_notifications"))
    if _role_exists(bind, PLATFORM_ROLE):
        op.execute(sa.text(f"GRANT SELECT ({_ALL_PN_COLUMNS}) ON public.platform_notifications TO {PLATFORM_ROLE}"))

    if _role_exists(bind, BACKUP_ROLE):
        op.execute(sa.text(f"""
            DO $$
            BEGIN
                GRANT SELECT ON public.platform_notifications TO {BACKUP_ROLE};
            EXCEPTION WHEN insufficient_privilege THEN
                NULL;
            END $$;
        """))

    # 5. SECURITY DEFINER RPCs (grant-before-owner for NOINHERIT compatibility)
    op.execute(sa.text(_MARK_READ_FN))
    op.execute(sa.text(_RECORD_DELIVERY_FN))
    op.execute(sa.text(_UPDATE_BY_PROVIDER_FN))
    op.execute(sa.text(_GET_CONTRACT_PDF_FN))

    op.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_platform_mark_notifications_read(uuid, uuid) FROM PUBLIC"))
    op.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_platform_record_email_delivery(text, text, text, integer, text) FROM PUBLIC"))
    op.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_platform_update_delivery_by_provider_id(text, text, text) FROM PUBLIC"))
    op.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_platform_get_company_contract_pdf(uuid, text) FROM PUBLIC"))

    if _role_exists(bind, APP_ROLE):
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_record_email_delivery(text, text, text, integer, text) TO {APP_ROLE}"))
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_update_delivery_by_provider_id(text, text, text) TO {APP_ROLE}"))

    if _role_exists(bind, PLATFORM_ROLE):
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_mark_notifications_read(uuid, uuid) TO {PLATFORM_ROLE}"))
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_record_email_delivery(text, text, text, integer, text) TO {PLATFORM_ROLE}"))
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_update_delivery_by_provider_id(text, text, text) TO {PLATFORM_ROLE}"))
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_get_company_contract_pdf(uuid, text) TO {PLATFORM_ROLE}"))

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

    # Existing avenqo_platform_list_company_contracts(uuid) may already be owned by
    # avenqo_platform_reader (created by 0138). Replace it under that role when needed.
    list_fn_owner = bind.execute(
        sa.text("""
            SELECT pg_get_userbyid(p.proowner)
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'public'
              AND p.proname = 'avenqo_platform_list_company_contracts'
              AND pg_get_function_identity_arguments(p.oid) = 'p_company_id uuid'
        """)
    ).scalar()
    if list_fn_owner == READER_ROLE and reader_ready:
        op.execute(sa.text(f"SET LOCAL ROLE {READER_ROLE}"))
        op.execute(sa.text(_LIST_CONTRACTS_FN))
        op.execute(sa.text("RESET ROLE"))
    else:
        op.execute(sa.text(_LIST_CONTRACTS_FN))
        op.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_platform_list_company_contracts(uuid) FROM PUBLIC"))
        if _role_exists(bind, PLATFORM_ROLE):
            op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_list_company_contracts(uuid) TO {PLATFORM_ROLE}"))

    if reader_ready:
        for stmt in (
            f"GRANT SELECT, UPDATE (read_at, read_by_user_id, email_delivery_status, email_provider_message_id, email_delivery_attempts, email_last_error, email_sent_at) ON public.platform_notifications TO {READER_ROLE}",
            f"GRANT SELECT ON public.company_contracts TO {READER_ROLE}",
        ):
            op.execute(sa.text(f"""
                DO $$
                BEGIN
                    {stmt};
                EXCEPTION WHEN insufficient_privilege THEN
                    NULL;
                END $$;
            """))
        op.execute(sa.text(f"ALTER FUNCTION public.avenqo_platform_mark_notifications_read(uuid, uuid) OWNER TO {READER_ROLE}"))
        op.execute(sa.text(f"ALTER FUNCTION public.avenqo_platform_record_email_delivery(text, text, text, integer, text) OWNER TO {READER_ROLE}"))
        op.execute(sa.text(f"ALTER FUNCTION public.avenqo_platform_update_delivery_by_provider_id(text, text, text) OWNER TO {READER_ROLE}"))
        op.execute(sa.text(f"ALTER FUNCTION public.avenqo_platform_get_company_contract_pdf(uuid, text) OWNER TO {READER_ROLE}"))
        if list_fn_owner != READER_ROLE:
            op.execute(sa.text(f"ALTER FUNCTION public.avenqo_platform_list_company_contracts(uuid) OWNER TO {READER_ROLE}"))


def downgrade() -> None:
    bind = op.get_bind()
    if _is_pg(bind):
        op.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_platform_mark_notifications_read(uuid, uuid)"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_platform_record_email_delivery(text, text, text, integer, text)"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_platform_update_delivery_by_provider_id(text, text, text)"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_platform_get_company_contract_pdf(uuid, text)"))
    # Keep FORCE RLS, policies and notification history intact on downgrade.
