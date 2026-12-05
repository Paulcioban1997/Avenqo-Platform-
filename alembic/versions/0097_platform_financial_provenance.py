"""Track Stripe mode and explicit SaaS-only company classifications."""

from alembic import op
import sqlalchemy as sa

revision = "0097_platform_financial_provenance"
down_revision = "0096_merge_accounting_repairs"
branch_labels = depends_on = None

def _add_column_if_missing(table: str, column: sa.Column) -> None:
    if column.name not in {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}:
        op.add_column(table, column)


def upgrade() -> None:
    # Older Sandbox databases can already contain ORM-created tables/columns.
    bind = op.get_bind()
    _add_column_if_missing(
        "billing_invoices",
        sa.Column("stripe_livemode", sa.Boolean(), nullable=True),
    )
    _add_column_if_missing(
        "ai_credit_purchases",
        sa.Column("stripe_livemode", sa.Boolean(), nullable=True),
    )
    _add_column_if_missing(
        "ai_credit_purchases",
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
    )
    if not sa.inspect(bind).has_table("platform_company_classifications"):
        op.create_table(
            "platform_company_classifications",
            sa.Column(
                "company_id",
                sa.UUID(),
                sa.ForeignKey("companies.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("classification", sa.String(length=20), nullable=False),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.CheckConstraint(
                "classification IN ('commercial', 'test', 'demo', 'to_verify')",
                name="ck_platform_company_classification",
            ),
        )
    if not sa.inspect(bind).has_table("platform_company_classification_events"):
        op.create_table(
            "platform_company_classification_events",
            sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column(
                "company_id",
                sa.UUID(),
                sa.ForeignKey("companies.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("actor_user_id", sa.UUID(), nullable=False),
            sa.Column("previous_classification", sa.String(length=20), nullable=False),
            sa.Column("classification", sa.String(length=20), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.CheckConstraint(
                "previous_classification IN ('commercial', 'test', 'demo', 'to_verify')",
                name="ck_platform_classification_event_previous",
            ),
            sa.CheckConstraint(
                "classification IN ('commercial', 'test', 'demo', 'to_verify')",
                name="ck_platform_classification_event_current",
            ),
        )
    if "ix_platform_company_classification_events_company_id" not in {
        item["name"] for item in sa.inspect(bind).get_indexes("platform_company_classification_events")
    }:
        op.create_index(
            "ix_platform_company_classification_events_company_id",
            "platform_company_classification_events",
            ["company_id"],
        )

    if bind.dialect.name != "postgresql":
        return

    bind.execute(
        sa.text(
            "GRANT SELECT (company_id, stripe_livemode) "
            "ON billing_invoices TO avenqo_platform"
        )
    )
    bind.execute(
        sa.text(
            "GRANT SELECT (company_id, amount_paid, refunded_amount, currency, status, stripe_livemode, paid_at) "
            "ON ai_credit_purchases TO avenqo_platform"
        )
    )
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_business_deny ON ai_credit_purchases"))
    bind.execute(sa.text("ALTER TABLE ai_credit_purchases ENABLE ROW LEVEL SECURITY"))
    bind.execute(sa.text("ALTER TABLE ai_credit_purchases FORCE ROW LEVEL SECURITY"))
    bind.execute(sa.text("DROP POLICY IF EXISTS platform_financial_metadata_read ON ai_credit_purchases"))
    bind.execute(
        sa.text(
            "CREATE POLICY platform_financial_metadata_read ON ai_credit_purchases "
            "FOR SELECT TO avenqo_platform "
            "USING (current_setting('app.platform_operator', true) = 'on')"
        )
    )

    for table in (
        "platform_company_classifications",
        "platform_company_classification_events",
    ):
        bind.execute(sa.text(f"REVOKE ALL ON TABLE {table} FROM PUBLIC, avenqo_app"))
        bind.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        bind.execute(sa.text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        bind.execute(sa.text(f"DROP POLICY IF EXISTS platform_operator_only ON {table}"))
        bind.execute(
            sa.text(
                f"CREATE POLICY platform_operator_only ON {table} "
                "FOR ALL TO avenqo_platform "
                "USING (current_setting('app.platform_operator', true) = 'on') "
                "WITH CHECK (current_setting('app.platform_operator', true) = 'on')"
            )
        )
    bind.execute(
        sa.text(
            "GRANT SELECT, INSERT, UPDATE ON platform_company_classifications "
            "TO avenqo_platform"
        )
    )
    bind.execute(
        sa.text(
            "GRANT SELECT, INSERT ON platform_company_classification_events "
            "TO avenqo_platform"
        )
    )


def downgrade() -> None:
    # Keep classifications and provenance intact if this additive revision is
    # rolled back; removing them would make prior financial records ambiguous.
    pass
