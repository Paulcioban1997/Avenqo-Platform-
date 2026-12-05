"""Persist safe Super Admin subscription notifications."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0100_platform_notifications"
down_revision = "0099_global_intelligence_geography"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "platform_notifications" not in inspector.get_table_names():
        op.create_table(
            "platform_notifications",
            sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("event_key", sa.String(length=255), nullable=False),
            sa.Column("event_type", sa.String(length=80), nullable=False),
            sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("safe_metadata", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("event_key"),
        )
    else:
        expected = {"id", "event_key", "event_type", "company_id", "safe_metadata", "created_at"}
        existing = {column["name"] for column in inspector.get_columns("platform_notifications")}
        if not expected.issubset(existing):
            raise RuntimeError("Existing platform_notifications schema is incomplete")

    existing_indexes = {
        index["name"] for index in sa.inspect(bind).get_indexes("platform_notifications")
    }
    for name, columns in (
        ("ix_platform_notifications_event_type", ["event_type"]),
        ("ix_platform_notifications_company_id", ["company_id"]),
        ("ix_platform_notifications_created_at", ["created_at"]),
    ):
        if name not in existing_indexes:
            op.create_index(name, "platform_notifications", columns)

    if bind.dialect.name == "postgresql":
        bind.execute(sa.text("REVOKE ALL ON platform_notifications FROM PUBLIC"))
        bind.execute(sa.text(
            "GRANT SELECT (id, event_key, event_type, company_id, safe_metadata, created_at) "
            "ON platform_notifications TO avenqo_platform"
        ))


def downgrade() -> None:
    op.drop_index("ix_platform_notifications_created_at", table_name="platform_notifications")
    op.drop_index("ix_platform_notifications_company_id", table_name="platform_notifications")
    op.drop_index("ix_platform_notifications_event_type", table_name="platform_notifications")
    op.drop_table("platform_notifications")
