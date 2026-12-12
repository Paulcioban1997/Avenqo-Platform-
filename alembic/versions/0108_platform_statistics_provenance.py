"""Platform statistics: invoice period columns and manual infrastructure costs.

Additive only. Grants the platform SQL role the minimum extra SaaS billing
metadata needed for commercial MRR/ARR (net of tax, billing interval) and
creates an append-only table of infrastructure costs typed by finance operators.
No tenant document, customer, line item, tax identifier or provider id is exposed.

Revision ID: 0108_platform_statistics_provenance
Revises: 0107_users_platform_self_row_rls
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0108_platform_statistics_provenance"
down_revision = "0107_users_platform_self_row_rls"
branch_labels = depends_on = None

_TABLE = "platform_infrastructure_costs"


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(_TABLE):
        op.create_table(
            _TABLE,
            sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("period", sa.String(length=7), nullable=False),
            sa.Column("provider", sa.String(length=80), nullable=False),
            sa.Column("category", sa.String(length=80), nullable=False),
            sa.Column("currency", sa.String(length=8), nullable=False),
            sa.Column("amount_minor", sa.BigInteger(), nullable=False),
            sa.Column("note", sa.String(length=240), nullable=True),
            sa.Column("recorded_by", sa.UUID(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.CheckConstraint("amount_minor >= 0", name="ck_platform_infra_cost_amount_nonnegative"),
        )
    if "ix_platform_infrastructure_costs_period" not in {
        item["name"] for item in sa.inspect(bind).get_indexes(_TABLE)
    }:
        op.create_index("ix_platform_infrastructure_costs_period", _TABLE, ["period"])

    if bind.dialect.name != "postgresql":
        return

    bind.execute(sa.text(
        "GRANT SELECT (period_start, period_end, tax_total, plan_code) "
        "ON billing_invoices TO avenqo_platform"
    ))
    bind.execute(sa.text(f"REVOKE ALL ON TABLE {_TABLE} FROM PUBLIC, avenqo_app"))
    bind.execute(sa.text(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY"))
    bind.execute(sa.text(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY"))
    bind.execute(sa.text(f"DROP POLICY IF EXISTS platform_operator_only ON {_TABLE}"))
    bind.execute(sa.text(
        f"CREATE POLICY platform_operator_only ON {_TABLE} "
        "FOR ALL TO avenqo_platform "
        "USING (current_setting('app.platform_operator', true) = 'on') "
        "WITH CHECK (current_setting('app.platform_operator', true) = 'on')"
    ))
    bind.execute(sa.text(f"GRANT SELECT, INSERT ON {_TABLE} TO avenqo_platform"))


def downgrade() -> None:
    # Keep recorded costs and grants; removing them would erase finance evidence.
    pass
