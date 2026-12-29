"""Phase 9.3: Super Admin 4-provider AI controls, backup grants & reconciliation audit policy.

Revision ID: 0133_phase93_ai_provider_controls_and_backup_grants
Revises: 0132_phase92c_classification_and_ai_circuits
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0133_phase93_ai_provider_controls_and_backup_grants"
down_revision = "0132_phase92c_classification_and_ai_circuits"
branch_labels = depends_on = None

APP_ROLE = "avenqo_app"
READER_ROLE = "avenqo_platform_reader"
BACKUP_ROLE = "avenqo_backup"
PLATFORM_ROLE = "avenqo_platform"


def _is_postgres(bind) -> bool:
    dialect = getattr(bind, "dialect", None)
    return dialect is not None and getattr(dialect, "name", None) == "postgresql"


def _role_exists(bind, role_name: str) -> bool:
    return bool(
        bind.execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
            {"r": role_name},
        ).scalar()
    )


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = _is_postgres(bind)

    approved_models_type = postgresql.JSONB(astext_type=sa.Text()) if is_pg else sa.JSON()

    op.create_table(
        "platform_ai_provider_controls",
        sa.Column("provider", sa.String(length=32), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("priority_rank", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("approved_models", approved_models_type, nullable=True),
        sa.Column("monthly_usd_cap", sa.Numeric(12, 4), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )

    # Idempotent default rows for the 4 commercial AI providers.
    for provider, rank in (("openai", 10), ("anthropic", 20), ("gemini", 30), ("xai", 40)):
        if is_pg:
            bind.execute(
                sa.text(
                    "INSERT INTO public.platform_ai_provider_controls "
                    "(provider, enabled, priority_rank, approved_models) "
                    "VALUES (:p, true, :r, '[]'::jsonb) "
                    "ON CONFLICT (provider) DO NOTHING"
                ),
                {"p": provider, "r": rank},
            )
        else:
            bind.execute(
                sa.text(
                    "INSERT OR IGNORE INTO platform_ai_provider_controls "
                    "(provider, enabled, priority_rank, approved_models) "
                    "VALUES (:p, 1, :r, '[]')"
                ),
                {"p": provider, "r": rank},
            )

    if is_pg:
        if _role_exists(bind, APP_ROLE):
            bind.execute(
                sa.text(
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.platform_ai_provider_controls TO {APP_ROLE}"
                )
            )
            # Narrow permissive INSERT policy for the hourly Sandbox reconciliation
            # audit summary row (no tenant data, company_id IS NULL, fixed action).
            bind.execute(
                sa.text(
                    "DROP POLICY IF EXISTS audit_log_platform_reconciliation_insert ON public.audit_log_entries"
                )
            )
            bind.execute(
                sa.text(
                    f"""
                    CREATE POLICY audit_log_platform_reconciliation_insert ON public.audit_log_entries
                    FOR INSERT TO {APP_ROLE}
                    WITH CHECK (
                        company_id IS NULL
                        AND actor_user_id IS NULL
                        AND action = 'platform_hourly_reconciliation'
                        AND target_type = 'sandbox_platform'
                    )
                    """
                )
            )
        if _role_exists(bind, READER_ROLE):
            bind.execute(
                sa.text(
                    f"GRANT SELECT ON TABLE public.platform_ai_provider_controls TO {READER_ROLE}"
                )
            )
        if _role_exists(bind, PLATFORM_ROLE):
            # Super Admin requests run under SET LOCAL ROLE avenqo_platform.
            bind.execute(
                sa.text(
                    f"GRANT SELECT, INSERT, UPDATE ON TABLE public.platform_ai_provider_controls TO {PLATFORM_ROLE}"
                )
            )
            bind.execute(
                sa.text(
                    f"GRANT SELECT ON TABLE public.platform_ai_provider_circuits TO {PLATFORM_ROLE}"
                )
            )
        if _role_exists(bind, BACKUP_ROLE):
            # Fixes pg_dump insufficient_privileges introduced when 0132 omitted BACKUP_ROLE.
            bind.execute(
                sa.text(
                    f"GRANT SELECT ON TABLE public.platform_ai_provider_controls TO {BACKUP_ROLE}"
                )
            )
            bind.execute(
                sa.text(
                    f"GRANT SELECT ON TABLE public.platform_ai_provider_circuits TO {BACKUP_ROLE}"
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = _is_postgres(bind)

    if is_pg and _role_exists(bind, APP_ROLE):
        bind.execute(
            sa.text(
                "DROP POLICY IF EXISTS audit_log_platform_reconciliation_insert ON public.audit_log_entries"
            )
        )
    op.drop_table("platform_ai_provider_controls")
