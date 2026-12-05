"""Persist a safe platform reconciliation status row for Super Admin."""

from alembic import op
import sqlalchemy as sa

revision = "0101_platform_reconciliation_proof"
down_revision = "0100_platform_notifications"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "platform_reconciliation_status" not in inspector.get_table_names():
        op.create_table(
            "platform_reconciliation_status",
            sa.Column("id", sa.SmallInteger(), nullable=False),
            sa.Column("last_reconciliation_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("checked", sa.Integer(), nullable=False),
            sa.Column("updated", sa.Integer(), nullable=False),
            sa.Column("failed", sa.Integer(), nullable=False),
            sa.CheckConstraint("id = 1", name="ck_platform_reconciliation_status_singleton"),
            sa.PrimaryKeyConstraint("id"),
        )
    if bind.dialect.name != "postgresql":
        return
    bind.execute(sa.text("REVOKE ALL ON platform_reconciliation_status FROM PUBLIC"))
    bind.execute(sa.text(
        "GRANT SELECT (id, last_reconciliation_at, checked, updated, failed) "
        "ON platform_reconciliation_status TO avenqo_platform"
    ))
    bind.execute(sa.text(
        "GRANT SELECT, INSERT, UPDATE ON platform_reconciliation_status TO avenqo_app"
    ))
    bind.execute(sa.text("""
        INSERT INTO platform_reconciliation_status
            (id, last_reconciliation_at, checked, updated, failed)
        SELECT 1, max(created_at), 0, 0, 0
        FROM audit_log_entries
        WHERE action = 'platform_hourly_reconciliation'
        HAVING max(created_at) IS NOT NULL
        ON CONFLICT (id) DO NOTHING
    """))


def downgrade() -> None:
    op.drop_table("platform_reconciliation_status")
