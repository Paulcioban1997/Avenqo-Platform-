"""PMC availability evidence: persisted health probes and derived incidents.

Additive only (SQLite and PostgreSQL).

* ``platform_health_probes``: one row per real measurement of one component
  (api, database, artifact_storage). A component that is not measured has no
  rows and is reported as "not evaluated"; nothing is ever back-filled.
  Rows are purged by the recorder after the retention window.
* ``platform_incidents``: incidents derived from failed probes (opened at the
  first failed probe, resolved after consecutive healthy probes). Never purged.

No company_id and no tenant content. PostgreSQL: the platform SQL role is
confined to both tables by the ``platform_operator_only`` FORCE RLS policy
(the recorder binds the platform context); PUBLIC and the tenant application
role get nothing. Downgrade keeps tables and rows (operational evidence).

Revision ID: 0110_platform_health_probes
Revises: 0109_platform_mrr_snapshots
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0110_platform_health_probes"
down_revision = "0109_platform_mrr_snapshots"
branch_labels = depends_on = None

_PROBES = "platform_health_probes"
_INCIDENTS = "platform_incidents"


def _ensure_index(bind, table: str, name: str, columns: list[str]) -> None:
    if name not in {item["name"] for item in sa.inspect(bind).get_indexes(table)}:
        op.create_index(name, table, columns)


def _lock_down(bind, table: str, grants: str) -> None:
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
    bind.execute(sa.text(f"GRANT {grants} ON {table} TO avenqo_platform"))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(_PROBES):
        op.create_table(
            _PROBES,
            sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("component", sa.String(length=40), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False),
            sa.Column("latency_ms", sa.Integer(), nullable=True),
            sa.Column("error_code", sa.String(length=64), nullable=True),
            sa.Column("source", sa.String(length=32), nullable=False),
            sa.Column(
                "probed_at", sa.DateTime(timezone=True), nullable=False,
                server_default=sa.func.now(),
            ),
            sa.CheckConstraint(
                "status IN ('ok', 'degraded', 'down')", name="ck_platform_health_probe_status",
            ),
        )
    _ensure_index(bind, _PROBES, "ix_platform_health_probes_probed_at", ["probed_at"])
    _ensure_index(
        bind, _PROBES, "ix_platform_health_probes_component_time", ["component", "probed_at"],
    )

    if not inspector.has_table(_INCIDENTS):
        op.create_table(
            _INCIDENTS,
            sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("component", sa.String(length=40), nullable=False),
            sa.Column("severity", sa.String(length=16), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("failed_probes", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("consecutive_ok", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_error_code", sa.String(length=64), nullable=True),
            sa.Column(
                "derived_from", sa.String(length=32), nullable=False,
                server_default="failed_probes",
            ),
            sa.CheckConstraint("severity IN ('minor', 'major')", name="ck_platform_incident_severity"),
            sa.CheckConstraint("status IN ('open', 'resolved')", name="ck_platform_incident_status"),
        )
    _ensure_index(bind, _INCIDENTS, "ix_platform_incidents_started_at", ["started_at"])
    _ensure_index(
        bind, _INCIDENTS, "ix_platform_incidents_component_status", ["component", "status"],
    )

    if bind.dialect.name != "postgresql":
        return
    _lock_down(bind, _PROBES, "SELECT, INSERT, DELETE")
    _lock_down(bind, _INCIDENTS, "SELECT, INSERT, UPDATE")


def downgrade() -> None:
    # Keep probes, incidents and grants: they are the availability evidence.
    pass
