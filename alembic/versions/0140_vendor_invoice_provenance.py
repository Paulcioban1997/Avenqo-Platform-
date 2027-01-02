"""Structured, immutable invoice line provenance for platform finance costs.

Revision ID: 0140_vendor_invoice_provenance
Revises: 0139_super_admin_notifications_and_esignature
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0140_vendor_invoice_provenance"
down_revision = "0139_super_admin_notifications_and_esignature"
branch_labels = depends_on = None

_TABLE = "platform_infrastructure_costs"
_INDEX = "ux_platform_infra_cost_import_key"


def upgrade() -> None:
    bind = op.get_bind()
    existing = {column["name"] for column in sa.inspect(bind).get_columns(_TABLE)}
    for name, length in (
        ("product_center", 32),
        ("invoice_reference", 80),
        ("invoice_line_reference", 80),
        ("cost_basis", 32),
        ("import_key", 64),
        ("import_payload_hash", 64),
    ):
        if name not in existing:
            op.add_column(_TABLE, sa.Column(name, sa.String(length=length), nullable=True))
    if _INDEX not in {index["name"] for index in sa.inspect(bind).get_indexes(_TABLE)}:
        op.create_index(_INDEX, _TABLE, ["import_key"], unique=True)
    # Existing platform-only SELECT/INSERT and FORCE RLS remain unchanged.
    # Historical manual records are never rewritten or inferred.


def downgrade() -> None:
    # Retain finance provenance and idempotency evidence on rollback.
    pass

