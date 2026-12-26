"""Phase 9.1: Least-privilege SECURITY DEFINER RPCs for CEO Command Center & Stripe TEST webhook RLS.

Revision ID: 0130_phase91_platform_ceo_rpcs_and_test_webhook_rls
Revises: 0129_phase9_recovery_workforce_trash_billing_mode

Root causes fixed:
1. ``avenqo_migrate`` has no ``BYPASSRLS``. Under ``FORCE ROW LEVEL SECURITY`` +
   RESTRICTIVE ``platform_business_deny``, ``SECURITY DEFINER`` functions owned
   by ``avenqo_migrate`` returned empty sets on ``tenant_ai_provider_attempts``
   (hiding 1,187 real Production rows / $1.94 USD spend). Transferring narrow,
   operator-gated summary functions to the dedicated ``NOLOGIN`` ``BYPASSRLS``
   role ``avenqo_platform_reader`` (same repository pattern as ``0077_voice_resolver_bypass_rls``)
   restores accurate platform visibility without loosening any RLS policy or
   widening ``avenqo_app`` / ``avenqo_platform`` table privileges.
2. ``GET /api/v1/ceo/overview`` (and sibling ``/ceo/*`` routes) failed with
   ``42501 permission denied`` under ``avenqo_platform``. Dedicated aggregated
   RPCs guarded by ``app.platform_operator = 'on'`` return strictly non-sensitive
   operational metadata and separate ``billing_mode = 'test'`` from ``live``.
3. ``POST /api/v1/billing/webhook/test`` could not locate ``billing_mode = 'test'``
   accounts under Production ``avenqo_app`` + ``FORCE RLS``.
   ``public.avenqo_resolve_test_billing_company_id(text, text)`` returns ONLY the
   UUID of a ``billing_mode = 'test'`` tenant matching the Stripe TEST IDs.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0130_phase91_platform_ceo_rpcs_and_test_webhook_rls"
down_revision = "0129_phase9_recovery_workforce_trash_billing_mode"
branch_labels = depends_on = None

PLATFORM_ROLE = "avenqo_platform"
APP_ROLE = "avenqo_app"
READER_ROLE = "avenqo_platform_reader"

_RESOLVE_TEST_BILLING_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_resolve_test_billing_company_id(
    p_sub_id text,
    p_cus_id text
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_company_id uuid;
    v_sub text := NULLIF(btrim(COALESCE(p_sub_id, '')), '');
    v_cus text := NULLIF(btrim(COALESCE(p_cus_id, '')), '');
BEGIN
    IF v_sub IS NULL AND v_cus IS NULL THEN
        RETURN NULL;
    END IF;

    IF v_sub IS NOT NULL THEN
        SELECT ba.company_id INTO v_company_id
        FROM public.billing_accounts ba
        WHERE ba.billing_mode = 'test'
          AND ba.stripe_test_subscription_id = v_sub
        LIMIT 1;
        IF v_company_id IS NOT NULL THEN
            RETURN v_company_id;
        END IF;
    END IF;

    IF v_cus IS NOT NULL THEN
        SELECT ba.company_id INTO v_company_id
        FROM public.billing_accounts ba
        WHERE ba.billing_mode = 'test'
          AND ba.stripe_test_customer_id = v_cus
        LIMIT 1;
        IF v_company_id IS NOT NULL THEN
            RETURN v_company_id;
        END IF;
    END IF;

    RETURN NULL;
END;
$$;
"""

_EXEC_OVERVIEW_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_executive_overview(p_days integer DEFAULT 30)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_days integer := GREATEST(1, LEAST(COALESCE(p_days, 30), 365));
    v_cutoff timestamptz := NOW() - make_interval(days => v_days);
    v_total_companies integer;
    v_total_users integer;
    v_new_signups integer;
    v_active_paid integer;
    v_active_test integer;
    v_trials integer;
    v_failed_payments integer;
    v_outstanding_contracts integer;
    v_security_alerts integer;
BEGIN
    IF coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' THEN
        RAISE EXCEPTION 'platform_operator_required' USING ERRCODE = '42501';
    END IF;

    SELECT COUNT(*)::int INTO v_total_companies FROM public.companies;
    SELECT COUNT(*)::int INTO v_total_users FROM public.users;
    SELECT COUNT(*)::int INTO v_new_signups FROM public.companies WHERE created_at >= v_cutoff;

    SELECT COUNT(*)::int INTO v_active_paid
    FROM public.companies c
    JOIN public.billing_accounts ba ON ba.company_id = c.id
    WHERE lower(c.status::text) = 'active'
      AND ba.status = 'active'
      AND COALESCE(ba.billing_mode, 'live') <> 'test'
      AND ba.stripe_subscription_id IS NOT NULL
      AND ba.plan_code IN ('base', 'professional', 'enterprise');

    SELECT COUNT(*)::int INTO v_active_test
    FROM public.billing_accounts ba
    WHERE ba.billing_mode = 'test' AND ba.status = 'active';

    SELECT COUNT(*)::int INTO v_trials
    FROM public.billing_accounts ba
    WHERE ba.status = 'trialing'
      AND COALESCE(ba.billing_mode, 'live') <> 'test';

    SELECT COUNT(*)::int INTO v_failed_payments
    FROM public.billing_invoices bi
    WHERE bi.status IN ('unpaid', 'past_due', 'payment_failed')
      AND COALESCE(bi.stripe_livemode, true) = true;

    SELECT COUNT(*)::int INTO v_outstanding_contracts
    FROM public.company_contracts cc
    WHERE cc.status IN ('PENDING_SIGNATURE', 'PENDING_VERIFICATION', 'CUSTOMER_SIGNED', 'UPLOADED_FOR_REVIEW');

    SELECT COUNT(*)::int INTO v_security_alerts
    FROM public.audit_log_entries ale
    WHERE ale.created_at >= v_cutoff
      AND ale.action ILIKE '%security%';

    RETURN jsonb_build_object(
        'time_window_days', v_days,
        'total_companies', v_total_companies,
        'total_users', v_total_users,
        'new_signups', v_new_signups,
        'active_paid_customers', v_active_paid,
        'active_test_customers', v_active_test,
        'trials_count', v_trials,
        'failed_payments', v_failed_payments,
        'outstanding_contracts', v_outstanding_contracts,
        'security_alerts', v_security_alerts
    );
END;
$$;
"""

_ORGS_SUMMARY_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_organizations_summary(
    p_page integer DEFAULT 1,
    p_page_size integer DEFAULT 20,
    p_search text DEFAULT NULL,
    p_plan_filter text DEFAULT NULL
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_page integer := GREATEST(1, COALESCE(p_page, 1));
    v_size integer := GREATEST(1, LEAST(COALESCE(p_page_size, 20), 100));
    v_offset integer := (v_page - 1) * v_size;
    v_search text := NULLIF(btrim(COALESCE(p_search, '')), '');
    v_plan text := NULLIF(btrim(COALESCE(p_plan_filter, '')), '');
    v_total integer;
    v_items jsonb;
BEGIN
    IF coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' THEN
        RAISE EXCEPTION 'platform_operator_required' USING ERRCODE = '42501';
    END IF;

    SELECT COUNT(*)::int INTO v_total
    FROM public.companies c
    WHERE (v_search IS NULL OR c.name ILIKE '%' || v_search || '%' OR c.email ILIKE '%' || v_search || '%')
      AND (v_plan IS NULL OR c.subscription_plan = v_plan);

    SELECT COALESCE(jsonb_agg(row_to_json(t)), '[]'::jsonb) INTO v_items
    FROM (
        SELECT
            c.id::text AS company_id,
            c.name,
            c.slug,
            c.country,
            c.subscription_plan,
            c.status::text AS status,
            c.created_at,
            COALESCE(ba.billing_mode, 'live') AS billing_mode,
            ba.status AS billing_status,
            ba.plan_code AS billing_plan_code,
            COALESCE(lp.authorized_representative_authority_confirmed, false) AS legal_profile_completed,
            COALESCE(lp.legal_name, c.name) AS legal_name,
            lp.registration_number,
            CASE
                WHEN EXISTS (SELECT 1 FROM public.company_contracts cc WHERE cc.company_id = c.id AND cc.status = 'FULLY_EXECUTED') THEN 'FULLY_EXECUTED'
                WHEN EXISTS (SELECT 1 FROM public.company_contracts cc WHERE cc.company_id = c.id AND cc.status IN ('CUSTOMER_SIGNED', 'SIGNED')) THEN 'CUSTOMER_SIGNED'
                WHEN EXISTS (SELECT 1 FROM public.company_contracts cc WHERE cc.company_id = c.id AND cc.status = 'PENDING_VERIFICATION') THEN 'PENDING_VERIFICATION'
                WHEN EXISTS (SELECT 1 FROM public.company_contracts cc WHERE cc.company_id = c.id) THEN 'PENDING_SIGNATURE'
                ELSE 'NOT_PROVISIONED'
            END AS contracts_status,
            (SELECT COUNT(*)::int FROM public.users u WHERE u.company_id = c.id) AS users_count,
            (SELECT COUNT(*)::int FROM public.company_modules cm WHERE cm.company_id = c.id AND upper(cm.status::text) = 'ACTIVE') AS active_modules_count
        FROM public.companies c
        LEFT JOIN public.billing_accounts ba ON ba.company_id = c.id
        LEFT JOIN public.company_legal_profiles lp ON lp.company_id = c.id
        WHERE (v_search IS NULL OR c.name ILIKE '%' || v_search || '%' OR c.email ILIKE '%' || v_search || '%')
          AND (v_plan IS NULL OR c.subscription_plan = v_plan)
        ORDER BY c.created_at DESC
        LIMIT v_size OFFSET v_offset
    ) t;

    RETURN jsonb_build_object(
        'page', v_page,
        'page_size', v_size,
        'total', v_total,
        'total_pages', GREATEST(1, CEIL(v_total::numeric / v_size)::int),
        'items', v_items
    );
END;
$$;
"""

_REVENUE_SUMMARY_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_revenue_summary()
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

    SELECT jsonb_build_object(
        'plan_distribution', jsonb_build_object(
            'base', (SELECT COUNT(*)::int FROM public.billing_accounts WHERE plan_code = 'base' AND status = 'active' AND COALESCE(billing_mode, 'live') <> 'test' AND stripe_subscription_id IS NOT NULL),
            'professional', (SELECT COUNT(*)::int FROM public.billing_accounts WHERE plan_code = 'professional' AND status = 'active' AND COALESCE(billing_mode, 'live') <> 'test' AND stripe_subscription_id IS NOT NULL),
            'enterprise', (SELECT COUNT(*)::int FROM public.billing_accounts WHERE plan_code = 'enterprise' AND status = 'active' AND COALESCE(billing_mode, 'live') <> 'test' AND stripe_subscription_id IS NOT NULL)
        ),
        'test_accounts_count', (SELECT COUNT(*)::int FROM public.billing_accounts WHERE billing_mode = 'test'),
        'recent_invoices', COALESCE((
            SELECT jsonb_agg(row_to_json(t))
            FROM (
                SELECT
                    bi.id::text AS id,
                    bi.company_id::text AS company_id,
                    (COALESCE(bi.total, 0)::numeric / 100.0) AS amount,
                    upper(COALESCE(bi.currency, 'CAD')) AS currency,
                    bi.status,
                    COALESCE(bi.stripe_livemode, true) AS livemode,
                    bi.period_start,
                    bi.issued_at AS created_at
                FROM public.billing_invoices bi
                ORDER BY bi.issued_at DESC, bi.id DESC
                LIMIT 20
            ) t
        ), '[]'::jsonb)
    ) INTO v_result;

    RETURN v_result;
END;
$$;
"""

_CONTRACTS_QUEUE_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_contracts_queue(p_limit integer DEFAULT 50)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_limit integer := GREATEST(1, LEAST(COALESCE(p_limit, 50), 200));
BEGIN
    IF coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' THEN
        RAISE EXCEPTION 'platform_operator_required' USING ERRCODE = '42501';
    END IF;

    RETURN COALESCE((
        SELECT jsonb_agg(row_to_json(t))
        FROM (
            SELECT
                cc.id::text AS contract_id,
                cc.company_id::text AS company_id,
                COALESCE(c.name, 'Locataire inconnu') AS company_name,
                cc.contract_type,
                cc.title,
                cc.version,
                cc.status,
                cc.execution_state,
                cc.signature_mode,
                cc.signatory_name,
                cc.signatory_title,
                cc.signed_at,
                cc.provider_signed_at,
                cc.sha256_hash,
                (cc.storage_path IS NOT NULL AND btrim(cc.storage_path) <> '') AS has_pdf,
                COALESCE(cc.metadata_json->>'approval_status', 'UNDER_REVIEW') AS approval_status
            FROM public.company_contracts cc
            LEFT JOIN public.companies c ON c.id = cc.company_id
            ORDER BY cc.updated_at DESC
            LIMIT v_limit
        ) t
    ), '[]'::jsonb);
END;
$$;
"""

_CONNECTORS_SUMMARY_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_connectors_summary()
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
BEGIN
    IF coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' THEN
        RAISE EXCEPTION 'platform_operator_required' USING ERRCODE = '42501';
    END IF;

    RETURN COALESCE((
        SELECT jsonb_object_agg(provider, cnt)
        FROM (
            SELECT provider, COUNT(*)::int AS cnt
            FROM public.commerce_connections
            WHERE COALESCE(is_demo, false) = false
            GROUP BY provider
        ) t
    ), '{}'::jsonb);
END;
$$;
"""

_SECURITY_AUDIT_FN = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_security_audit(p_limit integer DEFAULT 25)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_limit integer := GREATEST(1, LEAST(COALESCE(p_limit, 25), 100));
BEGIN
    IF coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' THEN
        RAISE EXCEPTION 'platform_operator_required' USING ERRCODE = '42501';
    END IF;

    RETURN COALESCE((
        SELECT jsonb_agg(row_to_json(t))
        FROM (
            SELECT
                id::text AS id,
                actor_user_id::text AS actor_user_id,
                company_id::text AS company_id,
                action,
                target_type,
                target_id,
                created_at,
                safe_metadata AS metadata
            FROM public.audit_log_entries
            ORDER BY created_at DESC
            LIMIT v_limit
        ) t
    ), '[]'::jsonb);
END;
$$;
"""

_ALL_PLATFORM_FNS = (
    ("public.avenqo_platform_executive_overview(integer)", _EXEC_OVERVIEW_FN),
    ("public.avenqo_platform_organizations_summary(integer, integer, text, text)", _ORGS_SUMMARY_FN),
    ("public.avenqo_platform_revenue_summary()", _REVENUE_SUMMARY_FN),
    ("public.avenqo_platform_contracts_queue(integer)", _CONTRACTS_QUEUE_FN),
    ("public.avenqo_platform_connectors_summary()", _CONNECTORS_SUMMARY_FN),
    ("public.avenqo_platform_security_audit(integer)", _SECURITY_AUDIT_FN),
)


def _is_postgres(bind) -> bool:
    dialect = getattr(bind, "dialect", None)
    return dialect is not None and getattr(dialect, "name", None) == "postgresql"


def upgrade() -> None:
    bind = op.get_bind()
    if not _is_postgres(bind):
        return

    bind.execute(sa.text(_RESOLVE_TEST_BILLING_FN))
    bind.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_resolve_test_billing_company_id(text, text) FROM PUBLIC"))

    for _, sql_body in _ALL_PLATFORM_FNS:
        bind.execute(sa.text(sql_body))

    for sig, _ in _ALL_PLATFORM_FNS:
        bind.execute(sa.text(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC"))

    has_app = bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :r)"), {"r": APP_ROLE}).scalar()
    if has_app:
        bind.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_resolve_test_billing_company_id(text, text) TO {APP_ROLE}"))

    has_platform = bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :r)"), {"r": PLATFORM_ROLE}).scalar()
    if has_platform:
        for sig, _ in _ALL_PLATFORM_FNS:
            bind.execute(sa.text(f"GRANT EXECUTE ON FUNCTION {sig} TO {PLATFORM_ROLE}"))

    # Only transfer ownership to avenqo_platform_reader when the administrator has pre-provisioned it
    # (NOLOGIN, BYPASSRLS, NOSUPERUSER, member granted to avenqo_migrate — same pattern as 0077).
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
        bind.execute(sa.text(f"ALTER FUNCTION public.avenqo_resolve_test_billing_company_id(text, text) OWNER TO {READER_ROLE}"))
        for sig, _ in _ALL_PLATFORM_FNS:
            bind.execute(sa.text(f"ALTER FUNCTION {sig} OWNER TO {READER_ROLE}"))
        # Also re-own Phase 8.4 AI Financial Intelligence RPCs so RESTRICTIVE platform_business_deny
        # no longer hides real tenant_ai_provider_attempts rows from the aggregate summary!
        for legacy_sig in (
            "public.avenqo_platform_ai_financial_summary(integer)",
            "public.avenqo_platform_monthly_ai_spend_usd()",
        ):
            exists = bind.execute(
                sa.text("SELECT to_regprocedure(:sig) IS NOT NULL"), {"sig": legacy_sig}
            ).scalar()
            if exists:
                bind.execute(sa.text(f"ALTER FUNCTION {legacy_sig} OWNER TO {READER_ROLE}"))


def downgrade() -> None:
    bind = op.get_bind()
    if not _is_postgres(bind):
        return
    bind.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_resolve_test_billing_company_id(text, text)"))
    for sig, _ in _ALL_PLATFORM_FNS:
        bind.execute(sa.text(f"DROP FUNCTION IF EXISTS {sig}"))
