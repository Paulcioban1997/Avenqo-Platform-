"""Phase 8.4: SECURITY DEFINER AI Financial Intelligence RPC & Budget Audit Log.

Revision ID: 0128_phase84_ai_financial_intelligence_rpc
Revises: 0127_fix_phase82_force_rls

Additive and reversible:
1. Creates ``platform_ai_budget_audit_logs`` for immutable audit trail of
   changes to ``platform_ai_budgets`` (no tenant business content).
2. Creates ``public.avenqo_platform_monthly_ai_spend_usd()`` (SECURITY DEFINER,
   locked ``search_path``, revoked from ``PUBLIC``) returning only the scalar
   UTC month-to-date provider spend so server-side platform caps ($15 Sandbox /
   $30 Production) enforce accurately across all tenants despite FORCE RLS.
3. Creates ``public.avenqo_platform_ai_financial_summary(p_days integer)``
   (SECURITY DEFINER, locked ``search_path``, revoked from ``PUBLIC``, granted
   exclusively to ``avenqo_platform``) guarded internally by
   ``app.platform_operator = 'on'`` returning strictly anonymized aggregate
   metrics (no prompts, no secrets, no tenant emails/PII), with transparent
   reclassification audit for legacy ``gemini-*`` rows logged under ``openai``.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.services.postgres_app_role import APP_ROLE

revision = "0128_phase84_ai_financial_intelligence_rpc"
down_revision = "0127_fix_phase82_force_rls"
branch_labels = depends_on = None

PLATFORM_ROLE = "avenqo_platform"

_MONTHLY_SPEND_FN_SQL = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_monthly_ai_spend_usd()
RETURNS numeric
LANGUAGE sql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
    SELECT COALESCE(SUM(provider_cost_usd), 0)::numeric
    FROM public.tenant_ai_provider_attempts
    WHERE created_at >= date_trunc('month', NOW() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
$$;
"""

_SUMMARY_FN_SQL = """
CREATE OR REPLACE FUNCTION public.avenqo_platform_ai_financial_summary(p_days integer DEFAULT 30)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
STABLE
SET search_path = public, pg_temp
AS $$
DECLARE
    v_days integer := GREATEST(1, LEAST(COALESCE(p_days, 30), 365));
    v_cutoff timestamptz := NOW() - make_interval(days => v_days);
    v_month_start timestamptz := date_trunc('month', NOW() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
    v_result jsonb;
BEGIN
    IF coalesce(current_setting('app.platform_operator', true), 'off') <> 'on' THEN
        RAISE EXCEPTION 'platform_operator_required' USING ERRCODE = '42501';
    END IF;

    SELECT jsonb_build_object(
        'time_window_days', v_days,
        'monthly_spend_usd', COALESCE((
            SELECT SUM(provider_cost_usd)
            FROM public.tenant_ai_provider_attempts
            WHERE created_at >= v_month_start
        ), 0)::numeric(14, 6),
        'by_provider', COALESCE((
            SELECT jsonb_agg(row_to_json(t) ORDER BY t.provider_cost_usd DESC, t.attempts DESC)
            FROM (
                SELECT
                    CASE WHEN lower(model) LIKE 'gemini-%' THEN 'gemini' ELSE lower(provider) END AS provider,
                    COUNT(*)::int AS attempts,
                    SUM(CASE WHEN success THEN 1 ELSE 0 END)::int AS succeeded,
                    SUM(CASE WHEN NOT success THEN 1 ELSE 0 END)::int AS failed,
                    ROUND(
                        CASE WHEN COUNT(*) > 0
                            THEN (SUM(CASE WHEN NOT success THEN 1 ELSE 0 END)::numeric * 100.0) / COUNT(*)
                            ELSE 0
                        END, 2
                    ) AS error_rate_pct,
                    ROUND(COALESCE(AVG(NULLIF(latency_ms, 0)), 0)::numeric, 1) AS avg_latency_ms,
                    COALESCE(SUM(input_tokens), 0)::bigint AS input_tokens,
                    COALESCE(SUM(output_tokens), 0)::bigint AS output_tokens,
                    COALESCE(SUM(reasoning_tokens), 0)::bigint AS reasoning_tokens,
                    COALESCE(SUM(provider_cost_usd), 0)::numeric(14, 6) AS provider_cost_usd,
                    COALESCE(SUM(avenqo_credits_charged), 0)::bigint AS credits_charged,
                    COALESCE(SUM(avenqo_credits_released), 0)::bigint AS credits_released
                FROM public.tenant_ai_provider_attempts
                WHERE created_at >= v_cutoff
                GROUP BY 1
            ) t
        ), '[]'::jsonb),
        'by_model', COALESCE((
            SELECT jsonb_agg(row_to_json(t) ORDER BY t.provider_cost_usd DESC, t.attempts DESC)
            FROM (
                SELECT
                    CASE WHEN lower(model) LIKE 'gemini-%' THEN 'gemini' ELSE lower(provider) END AS effective_provider,
                    lower(provider) AS raw_provider,
                    model,
                    (lower(model) LIKE 'gemini-%' AND lower(provider) <> 'gemini') AS reclassified_from_raw,
                    COUNT(*)::int AS attempts,
                    SUM(CASE WHEN success THEN 1 ELSE 0 END)::int AS succeeded,
                    SUM(CASE WHEN NOT success THEN 1 ELSE 0 END)::int AS failed,
                    ROUND(COALESCE(AVG(NULLIF(latency_ms, 0)), 0)::numeric, 1) AS avg_latency_ms,
                    COALESCE(SUM(input_tokens), 0)::bigint AS input_tokens,
                    COALESCE(SUM(output_tokens), 0)::bigint AS output_tokens,
                    COALESCE(SUM(reasoning_tokens), 0)::bigint AS reasoning_tokens,
                    COALESCE(SUM(provider_cost_usd), 0)::numeric(14, 6) AS provider_cost_usd,
                    COALESCE(SUM(avenqo_credits_charged), 0)::bigint AS credits_charged
                FROM public.tenant_ai_provider_attempts
                WHERE created_at >= v_cutoff
                GROUP BY 1, 2, 3, 4
            ) t
        ), '[]'::jsonb),
        'by_module', COALESCE((
            SELECT jsonb_agg(row_to_json(t) ORDER BY t.provider_cost_usd DESC, t.attempts DESC)
            FROM (
                SELECT
                    COALESCE(module_id, 'central_ai') AS module_id,
                    COUNT(*)::int AS attempts,
                    COALESCE(SUM(provider_cost_usd), 0)::numeric(14, 6) AS provider_cost_usd,
                    COALESCE(SUM(avenqo_credits_charged), 0)::bigint AS credits_charged
                FROM public.tenant_ai_provider_attempts
                WHERE created_at >= v_cutoff
                GROUP BY 1
            ) t
        ), '[]'::jsonb),
        'by_company', COALESCE((
            SELECT jsonb_agg(row_to_json(t) ORDER BY t.provider_cost_usd DESC)
            FROM (
                SELECT
                    company_id::text AS company_id,
                    COUNT(*)::int AS attempts,
                    COALESCE(SUM(provider_cost_usd), 0)::numeric(14, 6) AS provider_cost_usd,
                    COALESCE(SUM(avenqo_credits_charged), 0)::bigint AS credits_charged
                FROM public.tenant_ai_provider_attempts
                WHERE created_at >= v_cutoff
                GROUP BY company_id
                ORDER BY COALESCE(SUM(provider_cost_usd), 0) DESC
                LIMIT 25
            ) t
        ), '[]'::jsonb),
        'daily_trend', COALESCE((
            SELECT jsonb_agg(row_to_json(t) ORDER BY t.day ASC)
            FROM (
                SELECT
                    to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS day,
                    COUNT(*)::int AS attempts,
                    SUM(CASE WHEN NOT success THEN 1 ELSE 0 END)::int AS failed,
                    COALESCE(SUM(provider_cost_usd), 0)::numeric(14, 6) AS provider_cost_usd,
                    COALESCE(SUM(avenqo_credits_charged), 0)::bigint AS credits_charged
                FROM public.tenant_ai_provider_attempts
                WHERE created_at >= v_cutoff
                GROUP BY 1
            ) t
        ), '[]'::jsonb),
        'credit_balances', (
            SELECT jsonb_build_object(
                'monthly_used_total', COALESCE(SUM(monthly_used), 0)::bigint,
                'included_reserved_total', COALESCE(SUM(included_reserved), 0)::bigint,
                'purchased_remaining_total', COALESCE(SUM(purchased_balance), 0)::bigint,
                'purchased_reserved_total', COALESCE(SUM(purchased_reserved), 0)::bigint
            )
            FROM public.tenant_ai_credit_balances
        ),
        'historical_reclassifications', (
            SELECT jsonb_build_object(
                'count', COUNT(*)::int,
                'provider_cost_usd', COALESCE(SUM(provider_cost_usd), 0)::numeric(14, 6),
                'raw_rows_preserved', true,
                'rule', 'model ILIKE gemini-% grouped under effective_provider=gemini'
            )
            FROM public.tenant_ai_provider_attempts
            WHERE lower(model) LIKE 'gemini-%' AND lower(provider) <> 'gemini'
        )
    ) INTO v_result;

    RETURN v_result;
END;
$$;
"""


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    is_pg = bind.dialect.name == "postgresql"

    if not inspector.has_table("platform_ai_budget_audit_logs"):
        op.create_table(
            "platform_ai_budget_audit_logs",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("environment", sa.String(24), nullable=False),
            sa.Column("provider", sa.String(32), nullable=False),
            sa.Column("previous_usd_cap", sa.Numeric(12, 4), nullable=True),
            sa.Column("new_usd_cap", sa.Numeric(12, 4), nullable=True),
            sa.Column("hard_stop_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("alerts_json", sa.JSON(), nullable=False),
            sa.Column("actor_user_id", sa.Uuid(), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_plat_ai_budget_audit_env_created", "platform_ai_budget_audit_logs", ["environment", "created_at"])

    if not is_pg:
        return

    bind.execute(sa.text(_MONTHLY_SPEND_FN_SQL))
    bind.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_platform_monthly_ai_spend_usd() FROM PUBLIC"))

    bind.execute(sa.text(_SUMMARY_FN_SQL))
    bind.execute(sa.text("REVOKE ALL ON FUNCTION public.avenqo_platform_ai_financial_summary(integer) FROM PUBLIC"))

    has_app = bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    has_plat = bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": PLATFORM_ROLE}).scalar()

    if has_app:
        bind.execute(sa.text(f"GRANT SELECT, INSERT ON TABLE platform_ai_budget_audit_logs TO {APP_ROLE}"))
        bind.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_monthly_ai_spend_usd() TO {APP_ROLE}"))
    if has_plat:
        bind.execute(sa.text(f"GRANT SELECT, INSERT ON TABLE platform_ai_budget_audit_logs TO {PLATFORM_ROLE}"))
        bind.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_monthly_ai_spend_usd() TO {PLATFORM_ROLE}"))
        bind.execute(sa.text(f"GRANT EXECUTE ON FUNCTION public.avenqo_platform_ai_financial_summary(integer) TO {PLATFORM_ROLE}"))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if bind.dialect.name == "postgresql":
        bind.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_platform_ai_financial_summary(integer)"))
        bind.execute(sa.text("DROP FUNCTION IF EXISTS public.avenqo_platform_monthly_ai_spend_usd()"))
    if inspector.has_table("platform_ai_budget_audit_logs"):
        op.drop_table("platform_ai_budget_audit_logs")
