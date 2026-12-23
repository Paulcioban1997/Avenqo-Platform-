"""PMC recurring revenue history: monthly MRR roll-forward and AI credit snapshots.

Additive only (SQLite and PostgreSQL). Two aggregate tables without company_id
or any tenant content:

* ``platform_mrr_snapshots``: frozen monthly MRR roll-forward (opening, new,
  reactivation, expansion, contraction, churn, closing) per provenance
  (commercial / test) and per currency. Currencies are never converted.
* ``platform_ai_credit_snapshots``: monthly aggregate of AI credit consumption
  per provenance, so consumption history exists beyond the current period.

PostgreSQL: the platform SQL role reads and writes them under the same
``platform_operator_only`` FORCE RLS policy as ``platform_infrastructure_costs``;
PUBLIC and the tenant application role get nothing. No existing grant, policy,
column or row is modified. Downgrade keeps the tables and their rows (finance
evidence), like 0103-0108, so a rollback of application code is data-safe.

Revision ID: 0109_platform_mrr_snapshots
Revises: 0108_platform_statistics_provenance
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0109_platform_mrr_snapshots"
down_revision = "0108_platform_statistics_provenance"
branch_labels = depends_on = None

_MRR = "platform_mrr_snapshots"
_AI = "platform_ai_credit_snapshots"


def _created_at(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def _bigint(name: str) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), nullable=False, server_default="0")


def _integer(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=False, server_default="0")


def _ensure_index(bind, table: str, name: str, columns: list[str]) -> None:
    if name not in {item["name"] for item in sa.inspect(bind).get_indexes(table)}:
        op.create_index(name, table, columns)


def _lock_down(bind, table: str) -> None:
    bind.execute(sa.text(f"REVOKE ALL ON TABLE {table} FROM PUBLIC, avenqo_app"))
    bind.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
    bind.execute(sa.text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
    bind.execute(sa.text(f"DROP POLICY IF EXISTS platform_operator_only ON {table}"))
    bind.execute(sa.text(
        f"CREATE POLICY platform_operator_only ON {table} "
        "FOR ALL TO avenqo_platform "
        "USING (current_setting('app.platform_operator', true) = 'on') "
        "WITH CHECK (current_setting('app.platform_operator', true) = 'on')"
    ))
    bind.execute(sa.text(f"GRANT SELECT, INSERT, UPDATE ON {table} TO avenqo_platform"))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(_MRR):
        op.create_table(
            _MRR,
            sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("period", sa.String(length=7), nullable=False),
            sa.Column("provenance", sa.String(length=16), nullable=False),
            sa.Column("currency", sa.String(length=8), nullable=False),
            _bigint("opening_mrr_minor"),
            _bigint("new_mrr_minor"),
            _bigint("reactivation_mrr_minor"),
            _bigint("expansion_mrr_minor"),
            _bigint("contraction_mrr_minor"),
            _bigint("churn_mrr_minor"),
            _bigint("closing_mrr_minor"),
            _bigint("arr_minor"),
            _integer("active_subscriptions"),
            _integer("new_count"),
            _integer("reactivation_count"),
            _integer("expansion_count"),
            _integer("contraction_count"),
            _integer("churn_count"),
            sa.Column("by_plan", sa.JSON(), nullable=False),
            sa.Column("basis", sa.String(length=64), nullable=False),
            _created_at("computed_at"),
            sa.UniqueConstraint("period", "provenance", "currency", name="uq_platform_mrr_snapshot"),
            sa.CheckConstraint("closing_mrr_minor >= 0", name="ck_platform_mrr_closing_nonnegative"),
        )
    _ensure_index(bind, _MRR, "ix_platform_mrr_snapshots_period", ["period"])

    if not inspector.has_table(_AI):
        op.create_table(
            _AI,
            sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("period", sa.String(length=7), nullable=False),
            sa.Column("provenance", sa.String(length=16), nullable=False),
            _integer("companies_with_balance"),
            _bigint("credits_used"),
            sa.Column("included_allowance_observed", sa.BigInteger(), nullable=True),
            _created_at("recorded_at"),
            sa.UniqueConstraint("period", "provenance", name="uq_platform_ai_credit_snapshot"),
            sa.CheckConstraint("credits_used >= 0", name="ck_platform_ai_snapshot_used_nonnegative"),
        )
    _ensure_index(bind, _AI, "ix_platform_ai_credit_snapshots_period", ["period"])

    if bind.dialect.name != "postgresql":
        return
    _lock_down(bind, _MRR)
    _lock_down(bind, _AI)


def downgrade() -> None:
    # Keep snapshots and grants: removing them would erase frozen MRR history.
    pass
