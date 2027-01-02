"""Tenant-specific permission projection for safe workspace switching.

Revision ID: 0142_membership_permission_scope
Revises: 0141_finance_journal
"""
import sqlalchemy as sa
from alembic import op

revision = "0142_membership_permission_scope"
down_revision = "0141_finance_journal"
branch_labels = depends_on = None


def upgrade() -> None:
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('company_memberships')}
    if 'permission_grants' not in columns:
        op.add_column('company_memberships', sa.Column('permission_grants', sa.Text(), nullable=True))
    if 'permission_scope_initialized' not in columns:
        op.add_column('company_memberships', sa.Column('permission_scope_initialized', sa.Boolean(), nullable=False, server_default=sa.false()))
    # Do not copy global user grants to any secondary company, nor infer grants
    # for legacy memberships. Actual active source scope is recorded on switch.


def downgrade() -> None:
    # Preserve tenant-specific authorization state during a schema rollback.
    # An older application binary is not a safe rollback for this security fix.
    pass
