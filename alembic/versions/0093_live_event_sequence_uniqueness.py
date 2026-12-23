"""Enforce tenant replay cursor uniqueness; duplicates fail visibly for manual audit."""
from alembic import op
from sqlalchemy import inspect
revision = "0093_live_event_sequence_uniqueness"
down_revision = "0092_live_business_intelligence_engine"
branch_labels = depends_on = None

def upgrade():
    indexes = inspect(op.get_bind()).get_indexes("live_business_events")
    existing = next((index for index in indexes if index["name"] == "uq_live_events_company_seq"), None)
    if existing is not None:
        options = existing.get("dialect_options") or {}
        if (
            not existing.get("unique")
            or existing.get("column_names") != ["company_id", "seq_id"]
            or any(key.endswith("_where") and value is not None for key, value in options.items())
        ):
            raise RuntimeError("Existing uq_live_events_company_seq has an incompatible definition")
        return
    op.create_index("uq_live_events_company_seq", "live_business_events", ["company_id", "seq_id"], unique=True)

def downgrade():
    op.drop_index("uq_live_events_company_seq", table_name="live_business_events")
