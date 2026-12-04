"""Join the independently published additive accounting repairs.

Both parents preserve existing accounting rows. Their shared final state has
the accounting tables and the tenant/platform RLS guards; no data operation
is needed at this merge point.
"""

revision = "0096_merge_accounting_repairs"
down_revision = (
    "0095_accounting_base_tables",
    "0095_accounting_core_tables_fresh_db",
)
branch_labels = depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
