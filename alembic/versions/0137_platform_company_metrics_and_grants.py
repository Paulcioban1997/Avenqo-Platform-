"""Platform Super Admin per-company aggregate metrics RPC & missing read grants.

Revision ID: 0137_platform_company_metrics_and_grants
Revises: 0136_universal_pos_restaurant_engine

Exposes ONLY non-sensitive aggregate counters (users_count, storage_bytes_used)
to authenticated platform operators via SECURITY DEFINER RPC owned by
``avenqo_platform_reader``. Ensures ``avenqo_platform`` has least-privilege
SELECT grants on ``platform_notifications``, ``billing_accounts(billing_mode,
trial_ends_at)``, and EXECUTE on all ``avenqo_platform_*`` summary RPCs so
Sandbox and Production behave identically. Zero tenant business content exposed.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0137_platform_company_metrics_and_grants"
down_revision = "0136_universal_pos_restaurant_engine"
branch_labels = depends_on = None

PLATFORM_ROLE = "avenqo_platform"
READER_ROLE = "avenqo_platform_reader"

_METRICS_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_company_metrics()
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

    WITH user_counts AS (
        SELECT company_id, COUNT(*)::bigint AS cnt
        FROM public.users
        GROUP BY company_id
    ),
    doc_bytes AS (
        SELECT company_id, COALESCE(SUM(byte_size), 0)::bigint AS bytes
        FROM public.tenant_documents
        WHERE deleted_at IS NULL
        GROUP BY company_id
    ),
    vault_bytes AS (
        SELECT company_id, COALESCE(SUM(byte_size), 0)::bigint AS bytes
        FROM public.company_vault_documents
        WHERE deleted_at IS NULL
        GROUP BY company_id
    )
    SELECT COALESCE(
        jsonb_object_agg(
            c.id::text,
            jsonb_build_object(
                'users_count', COALESCE(uc.cnt, 0),
                'storage_bytes_used', (
                    COALESCE(db.bytes, 0)
                    + COALESCE(vb.bytes, 0)
                )
            )
        ),
        '{}'::jsonb
    )
    INTO v_result
    FROM public.companies c
    LEFT JOIN user_counts uc ON uc.company_id = c.id
    LEFT JOIN doc_bytes db ON db.company_id = c.id
    LEFT JOIN vault_bytes vb ON vb.company_id = c.id;

    RETURN COALESCE(v_result, '{}'::jsonb);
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
    if not _is_pg(bind):
        return

    op.execute(sa.text(_METRICS_FN))
    op.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_platform_company_metrics() FROM PUBLIC"))

    if _role_exists(bind, PLATFORM_ROLE):
        op.execute(sa.text(f"GRANT USAGE ON SCHEMA public TO {PLATFORM_ROLE}"))
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_company_metrics() TO {PLATFORM_ROLE}"))
        # Idempotent least-privilege read grants for Super Admin metadata only.
        for stmt in (
            f"GRANT SELECT (billing_mode, trial_ends_at) ON public.billing_accounts TO {PLATFORM_ROLE}",
            f"GRANT SELECT ON public.platform_notifications TO {PLATFORM_ROLE}",
            f"GRANT SELECT ON public.platform_company_classifications TO {PLATFORM_ROLE}",
            f"GRANT SELECT ON public.platform_company_classification_events TO {PLATFORM_ROLE}",
            f"GRANT SELECT ON public.platform_infrastructure_costs TO {PLATFORM_ROLE}",
        ):
            op.execute(sa.text(f"""
                DO $$
                BEGIN
                    {stmt};
                EXCEPTION WHEN insufficient_privilege THEN
                    NULL;
                END $$;
            """))
        # Ensure any functions owned by current_user are executable by avenqo_platform.
        op.execute(sa.text(f"""
            DO $$
            DECLARE r record;
            BEGIN
                FOR r IN
                    SELECT p.oid::regprocedure AS sig
                    FROM pg_proc p
                    JOIN pg_namespace n ON n.oid = p.pronamespace
                    WHERE n.nspname = 'public' AND p.proname LIKE 'avenqo_platform_%'
                LOOP
                    BEGIN
                        EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO {PLATFORM_ROLE}', r.sig);
                    EXCEPTION WHEN insufficient_privilege THEN
                        NULL;
                    END;
                END LOOP;
            END $$;
        """))

    # Transfer ownership AFTER granting EXECUTE (avenqo_migrate is NOINHERIT, matching 0130).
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
    # Grant column-scoped SELECT (zero content/filename exposure) to NOLOGIN reader role.
    if reader_ready:
        for stmt in (
            f"GRANT SELECT (company_id, byte_size, deleted_at) ON public.tenant_documents TO {READER_ROLE}",
            f"GRANT SELECT (company_id, byte_size, deleted_at) ON public.company_vault_documents TO {READER_ROLE}",
        ):
            op.execute(sa.text(f"""
                DO $$
                BEGIN
                    {stmt};
                EXCEPTION WHEN insufficient_privilege THEN
                    NULL;
                END $$;
            """))
        op.execute(sa.text(f"ALTER FUNCTION public.avenqo_platform_company_metrics() OWNER TO {READER_ROLE}"))


def downgrade() -> None:
    bind = op.get_bind()
    if not _is_pg(bind):
        return
    op.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_platform_company_metrics()"))
