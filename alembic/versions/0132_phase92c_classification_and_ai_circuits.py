"""Phase 9.2C: Add 'internal' company classification and shared AI circuit breaker table.

Revision ID: 0132_phase92c_classification_and_ai_circuits
Revises: 0131_phase91_invitation_resolver_rpc
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0132_phase92c_classification_and_ai_circuits"
down_revision = "0131_phase91_invitation_resolver_rpc"
branch_labels = depends_on = None

APP_ROLE = "avenqo_app"
READER_ROLE = "avenqo_platform_reader"
_ALLOWED = "('commercial', 'test', 'demo', 'internal', 'to_verify')"
_OLD_ALLOWED = "('commercial', 'test', 'demo', 'to_verify')"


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

    if is_pg:
        # 1. Expand CHECK constraints on platform classification tables to include 'internal'
        bind.execute(
            sa.text(
                "ALTER TABLE public.platform_company_classifications "
                "DROP CONSTRAINT IF EXISTS ck_platform_company_classification"
            )
        )
        bind.execute(
            sa.text(
                f"ALTER TABLE public.platform_company_classifications "
                f"ADD CONSTRAINT ck_platform_company_classification CHECK (classification IN {_ALLOWED})"
            )
        )

        bind.execute(
            sa.text(
                "ALTER TABLE public.platform_company_classification_events "
                "DROP CONSTRAINT IF EXISTS ck_platform_classification_event_previous"
            )
        )
        bind.execute(
            sa.text(
                f"ALTER TABLE public.platform_company_classification_events "
                f"ADD CONSTRAINT ck_platform_classification_event_previous CHECK (previous_classification IN {_ALLOWED})"
            )
        )

        bind.execute(
            sa.text(
                "ALTER TABLE public.platform_company_classification_events "
                "DROP CONSTRAINT IF EXISTS ck_platform_classification_event_current"
            )
        )
        bind.execute(
            sa.text(
                f"ALTER TABLE public.platform_company_classification_events "
                f"ADD CONSTRAINT ck_platform_classification_event_current CHECK (classification IN {_ALLOWED})"
            )
        )

    # 2. Shared multi-worker AI provider circuit breaker state (platform-level, no tenant PII)
    op.create_table(
        "platform_ai_provider_circuits",
        sa.Column("candidate_id", sa.String(length=128), primary_key=True),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("opened_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_category", sa.String(length=64), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )

    if is_pg:
        if _role_exists(bind, APP_ROLE):
            bind.execute(
                sa.text(
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.platform_ai_provider_circuits TO {APP_ROLE}"
                )
            )
        if _role_exists(bind, READER_ROLE):
            bind.execute(
                sa.text(
                    f"GRANT SELECT ON TABLE public.platform_ai_provider_circuits TO {READER_ROLE}"
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = _is_postgres(bind)

    op.drop_table("platform_ai_provider_circuits")

    if is_pg:
        bind.execute(
            sa.text(
                "UPDATE public.platform_company_classifications "
                "SET classification = 'to_verify' WHERE classification = 'internal'"
            )
        )
        bind.execute(
            sa.text(
                "UPDATE public.platform_company_classification_events "
                "SET previous_classification = 'to_verify' WHERE previous_classification = 'internal'"
            )
        )
        bind.execute(
            sa.text(
                "UPDATE public.platform_company_classification_events "
                "SET classification = 'to_verify' WHERE classification = 'internal'"
            )
        )
        for tbl, cname, col in (
            ("platform_company_classifications", "ck_platform_company_classification", "classification"),
            ("platform_company_classification_events", "ck_platform_classification_event_previous", "previous_classification"),
            ("platform_company_classification_events", "ck_platform_classification_event_current", "classification"),
        ):
            bind.execute(sa.text(f"ALTER TABLE public.{tbl} DROP CONSTRAINT IF EXISTS {cname}"))
            bind.execute(
                sa.text(f"ALTER TABLE public.{tbl} ADD CONSTRAINT {cname} CHECK ({col} IN {_OLD_ALLOWED})")
            )
