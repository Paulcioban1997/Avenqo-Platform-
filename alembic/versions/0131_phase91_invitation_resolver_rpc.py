"""Phase 9.1: Least-privilege invitation tenant resolver RPC under FORCE RLS.

Revision ID: 0131_phase91_invitation_resolver_rpc
Revises: 0130_phase91_platform_ceo_rpcs_and_test_webhook_rls

Allows unauthenticated invitees on ``/accept-invite`` to resolve ONLY the
``company_id`` of an open (unaccepted, unrevoked) ``employee_invitations`` row
under ``avenqo_app`` + ``FORCE ROW LEVEL SECURITY``, then binds tenant RLS
strictly via ``apply_tenant_rls`` before loading or updating the invitation.
Granted EXCLUSIVELY to ``avenqo_app`` (never ``PUBLIC`` or ``avenqo_platform``).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0131_phase91_invitation_resolver_rpc"
down_revision = "0130_phase91_platform_ceo_rpcs_and_test_webhook_rls"
branch_labels = depends_on = None

APP_ROLE = "avenqo_app"
READER_ROLE = "avenqo_platform_reader"

_RESOLVE_INVITATION_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_resolve_invitation_company_id(
    p_token_hash text,
    p_email text
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_company_id uuid;
    v_hash text := NULLIF(btrim(COALESCE(p_token_hash, '')), '');
    v_email text := NULLIF(lower(btrim(COALESCE(p_email, ''))), '');
BEGIN
    IF v_hash IS NULL AND v_email IS NULL THEN
        RETURN NULL;
    END IF;

    IF v_hash IS NOT NULL THEN
        SELECT ei.company_id INTO v_company_id
        FROM public.employee_invitations ei
        WHERE ei.token_hash = v_hash
          AND ei.accepted_at IS NULL
          AND ei.revoked_at IS NULL
        ORDER BY ei.created_at DESC
        LIMIT 1;
        IF v_company_id IS NOT NULL THEN
            RETURN v_company_id;
        END IF;
    END IF;

    IF v_email IS NOT NULL THEN
        SELECT ei.company_id INTO v_company_id
        FROM public.employee_invitations ei
        WHERE lower(ei.email) = v_email
          AND ei.accepted_at IS NULL
          AND ei.revoked_at IS NULL
        ORDER BY ei.created_at DESC
        LIMIT 1;
        IF v_company_id IS NOT NULL THEN
            RETURN v_company_id;
        END IF;
    END IF;

    RETURN NULL;
END;
$$;
"""


def _is_postgres(bind) -> bool:
    dialect = getattr(bind, "dialect", None)
    return dialect is not None and getattr(dialect, "name", None) == "postgresql"


def upgrade() -> None:
    bind = op.get_bind()
    if not _is_postgres(bind):
        return

    bind.execute(sa.text(_RESOLVE_INVITATION_FN))
    bind.execute(
        sa.text("REVOKE ALL ON FUNCTION public.avenqo_resolve_invitation_company_id(text, text) FROM PUBLIC")
    )

    has_app = bind.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :r)"), {"r": APP_ROLE}
    ).scalar()
    if has_app:
        bind.execute(
            sa.text(
                f"GRANT EXECUTE ON FUNCTION public.avenqo_resolve_invitation_company_id(text, text) TO {APP_ROLE}"
            )
        )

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
        bind.execute(
            sa.text(
                f"ALTER FUNCTION public.avenqo_resolve_invitation_company_id(text, text) OWNER TO {READER_ROLE}"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if not _is_postgres(bind):
        return
    bind.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_resolve_invitation_company_id(text, text)"))
