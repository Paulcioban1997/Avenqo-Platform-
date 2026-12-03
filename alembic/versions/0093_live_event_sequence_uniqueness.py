"""Enforce tenant replay cursor uniqueness; duplicates fail visibly for manual audit."""
from alembic import op
revision = "0093_live_event_sequence_uniqueness"
down_revision = "0092_live_business_intelligence_engine"
branch_labels = depends_on = None

def upgrade():
    op.create_index("uq_live_events_company_seq", "live_business_events", ["company_id", "seq_id"], unique=True)

def downgrade():
    op.drop_index("uq_live_events_company_seq", table_name="live_business_events")
