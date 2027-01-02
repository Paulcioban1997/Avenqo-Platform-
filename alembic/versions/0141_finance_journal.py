"""Tenant-scoped append-only double-entry journal (candidate after 0140).

Revision ID: 0141_finance_journal
Revises: 0140_vendor_invoice_provenance
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0141_finance_journal"
down_revision = "0140_vendor_invoice_provenance"
branch_labels = depends_on = None

ACCOUNTS = "finance_journal_accounts"
PERIODS = "finance_journal_periods"
ENTRIES = "finance_journal_entries"
LINES = "finance_journal_lines"
BANK_REVIEWS = "finance_bank_reviews"


def _id() -> sa.Column:
    return sa.Column("id", UUID(as_uuid=True), primary_key=True)


def _company(*, foreign_key: bool = True) -> sa.Column:
    args = [sa.ForeignKey("companies.id", ondelete="CASCADE")] if foreign_key else []
    return sa.Column("company_id", UUID(as_uuid=True), *args, nullable=False)


def _timestamps() -> list[sa.Column]:
    return [sa.Column(n, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False) for n in ("created_at", "updated_at")]


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if ACCOUNTS not in tables:
        op.create_table(ACCOUNTS, _id(), _company(), *_timestamps(),
            sa.Column("code", sa.String(32), nullable=False), sa.Column("name", sa.String(200), nullable=False),
            sa.Column("kind", sa.String(16), nullable=False), sa.Column("active", sa.Boolean, nullable=False),
            sa.UniqueConstraint("company_id", "id", name="uq_finance_account_tenant_id"),
            sa.UniqueConstraint("company_id", "code", name="uq_finance_account_code"),
            sa.CheckConstraint("kind IN ('asset','liability','equity','revenue','expense')", name="ck_finance_account_kind"))
    if PERIODS not in tables:
        op.create_table(PERIODS, _id(), _company(), *_timestamps(),
            sa.Column("period_start", sa.Date, nullable=False), sa.Column("period_end", sa.Date, nullable=False),
            sa.Column("closed", sa.Boolean, nullable=False), sa.Column("currency", sa.String(3), nullable=False),
            sa.Column("minor_unit", sa.Integer, nullable=False),
            sa.UniqueConstraint("company_id", "period_start", name="uq_finance_period_start"),
            sa.UniqueConstraint("company_id", "id", name="uq_finance_period_tenant_id"),
            sa.CheckConstraint("period_end >= period_start", name="ck_finance_period_dates"),
            sa.CheckConstraint("minor_unit BETWEEN 0 AND 4", name="ck_finance_period_minor_unit"))
    if ENTRIES not in tables:
        op.create_table(ENTRIES, _id(), _company(), *_timestamps(),
            sa.Column("period_id", UUID(as_uuid=True), nullable=False), sa.Column("entry_date", sa.Date, nullable=False),
            sa.Column("currency", sa.String(3), nullable=False), sa.Column("total_minor", sa.BigInteger, nullable=False),
            sa.Column("idempotency_key", sa.String(128), nullable=False), sa.Column("payload_hash", sa.String(64), nullable=False),
            sa.Column("description", sa.String(255), nullable=False), sa.Column("posted_by_user_id", UUID(as_uuid=True), nullable=False),
            sa.Column("reversal_of_id", UUID(as_uuid=True), nullable=True),
            sa.UniqueConstraint("company_id", "id", name="uq_finance_entry_tenant_id"),
            sa.UniqueConstraint("company_id", "idempotency_key", name="uq_finance_entry_idempotent"),
            sa.UniqueConstraint("company_id", "reversal_of_id", name="uq_finance_entry_reversal"),
            sa.ForeignKeyConstraint(["company_id", "period_id"], [f"{PERIODS}.company_id", f"{PERIODS}.id"]),
            sa.ForeignKeyConstraint(["company_id", "reversal_of_id"], [f"{ENTRIES}.company_id", f"{ENTRIES}.id"]),
            sa.CheckConstraint("total_minor > 0", name="ck_finance_entry_total"))
    if LINES not in tables:
        op.create_table(LINES, _id(), _company(foreign_key=False),
            sa.Column("entry_id", UUID(as_uuid=True), nullable=False), sa.Column("account_id", UUID(as_uuid=True), nullable=False),
            sa.Column("position", sa.Integer, nullable=False), sa.Column("debit_minor", sa.BigInteger, nullable=False),
            sa.Column("credit_minor", sa.BigInteger, nullable=False),
            sa.UniqueConstraint("company_id", "id", name="uq_finance_line_tenant_id"),
            sa.UniqueConstraint("company_id", "entry_id", "position", name="uq_finance_line_position"),
            sa.ForeignKeyConstraint(["company_id", "entry_id"], [f"{ENTRIES}.company_id", f"{ENTRIES}.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["company_id", "account_id"], [f"{ACCOUNTS}.company_id", f"{ACCOUNTS}.id"]),
            sa.CheckConstraint("(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)", name="ck_finance_line_single_side"))
    if BANK_REVIEWS not in tables:
        op.create_table(BANK_REVIEWS, _id(), _company(), *_timestamps(),
            sa.Column("line_id", UUID(as_uuid=True), nullable=False),
            sa.Column("statement_reference", UUID(as_uuid=True), nullable=False),
            sa.Column("row_id", sa.String(128), nullable=False),
            sa.Column("statement_day", sa.Date, nullable=False),
            sa.Column("currency", sa.String(3), nullable=False),
            sa.Column("minor_unit", sa.Integer, nullable=False),
            sa.Column("signed_minor", sa.BigInteger, nullable=False),
            sa.Column("actor_id", UUID(as_uuid=True), nullable=False),
            sa.Column("decision", sa.String(16), nullable=False),
            sa.Column("prior_id", UUID(as_uuid=True), nullable=True),
            sa.Column("idempotency_key", sa.String(128), nullable=False),
            sa.Column("payload_hash", sa.String(64), nullable=False),
            sa.UniqueConstraint("company_id", "id", name="uq_finance_bank_review_tenant_id"),
            sa.UniqueConstraint("company_id", "idempotency_key", name="uq_finance_bank_review_replay"),
            sa.UniqueConstraint("company_id", "prior_id", name="uq_finance_bank_review_withdrawal"),
            sa.ForeignKeyConstraint(["company_id", "line_id"], [f"{LINES}.company_id", f"{LINES}.id"]),
            sa.ForeignKeyConstraint(["company_id", "prior_id"], [f"{BANK_REVIEWS}.company_id", f"{BANK_REVIEWS}.id"]),
            sa.CheckConstraint("(decision = 'accepted' AND prior_id IS NULL) OR (decision = 'withdrawn' AND prior_id IS NOT NULL)", name="ck_finance_bank_review_decision"),
            sa.CheckConstraint("signed_minor <> 0", name="ck_finance_bank_review_amount"),
            sa.CheckConstraint("minor_unit BETWEEN 0 AND 4", name="ck_finance_bank_review_minor_unit"))
    for table in (ACCOUNTS, PERIODS, ENTRIES, LINES, BANK_REVIEWS):
        name = f"ix_{table}_company_id"
        if name not in {x["name"] for x in sa.inspect(bind).get_indexes(table)}:
            op.create_index(name, table, ["company_id"])
    if bind.dialect.name != "postgresql":
        return
    for table in (ACCOUNTS, PERIODS, ENTRIES, LINES, BANK_REVIEWS):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant ON public.{table}")
        op.execute(f"""CREATE POLICY {table}_tenant ON public.{table}
            USING (company_id = avenqo_tenant_id())
            WITH CHECK (company_id = avenqo_tenant_id())""")
        op.execute(f"REVOKE ALL ON public.{table} FROM PUBLIC")
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_app') THEN
            REVOKE ALL ON public.{table} FROM avenqo_app;
            GRANT SELECT, INSERT ON public.{table} TO avenqo_app;
            END IF; IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'avenqo_backup') THEN
            GRANT SELECT ON public.{table} TO avenqo_backup;
            END IF; END $$""")
    # PostgreSQL row locks require UPDATE privilege on at least one column.
    # Only state columns are mutable; posted entries and lines remain insert-only.
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='avenqo_app') THEN
        GRANT UPDATE (closed, updated_at) ON public.finance_journal_periods TO avenqo_app;
        GRANT UPDATE (active, updated_at) ON public.finance_journal_accounts TO avenqo_app;
        END IF; END $$""")
    op.execute("""CREATE OR REPLACE FUNCTION public.avenqo_finance_prevent_period_reopen()
        RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
        BEGIN
            IF OLD.closed AND NOT NEW.closed THEN
                RAISE EXCEPTION 'finance_journal_period_closed' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("DROP TRIGGER IF EXISTS finance_journal_period_no_reopen ON public.finance_journal_periods")
    op.execute("CREATE TRIGGER finance_journal_period_no_reopen BEFORE UPDATE ON public.finance_journal_periods FOR EACH ROW EXECUTE FUNCTION public.avenqo_finance_prevent_period_reopen()")
    op.execute("""CREATE OR REPLACE FUNCTION public.avenqo_finance_validate_entry_period()
        RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
        DECLARE p public.finance_journal_periods%ROWTYPE;
        BEGIN
            SELECT * INTO p FROM public.finance_journal_periods
                WHERE company_id=NEW.company_id AND id=NEW.period_id FOR SHARE;
            IF NOT FOUND OR p.closed OR p.currency <> NEW.currency OR NEW.entry_date < p.period_start OR NEW.entry_date > p.period_end THEN
                RAISE EXCEPTION 'finance_journal_invalid_period' USING ERRCODE='23514';
            END IF;
            IF NEW.reversal_of_id IS NOT NULL THEN
                IF NOT EXISTS (SELECT 1 FROM public.finance_journal_entries e
                    JOIN public.finance_journal_periods original_period ON original_period.company_id=e.company_id AND original_period.id=e.period_id
                    WHERE e.company_id=NEW.company_id AND e.id=NEW.reversal_of_id AND e.currency=NEW.currency
                      AND original_period.minor_unit=p.minor_unit AND e.entry_date<=NEW.entry_date AND e.reversal_of_id IS NULL) THEN
                    RAISE EXCEPTION 'finance_journal_invalid_reversal_basis' USING ERRCODE='23514';
                END IF;
                PERFORM pg_advisory_xact_lock(hashtextextended('finance-bank-review:' || NEW.company_id::text, 0));
                IF EXISTS (SELECT 1 FROM public.finance_bank_reviews r JOIN public.finance_journal_lines l
                    ON l.company_id=r.company_id AND l.id=r.line_id
                    WHERE r.company_id=NEW.company_id AND l.entry_id=NEW.reversal_of_id AND r.decision='accepted'
                    AND NOT EXISTS (SELECT 1 FROM public.finance_bank_reviews w
                        WHERE w.company_id=r.company_id AND w.prior_id=r.id AND w.decision='withdrawn')) THEN
                    RAISE EXCEPTION 'finance_bank_review_withdrawal_required' USING ERRCODE='23514';
                END IF;
            END IF;
            RETURN NEW;
        END $$""")
    op.execute(f"DROP TRIGGER IF EXISTS finance_journal_entry_period ON public.{ENTRIES}")
    op.execute(f"CREATE TRIGGER finance_journal_entry_period BEFORE INSERT ON public.{ENTRIES} FOR EACH ROW EXECUTE FUNCTION public.avenqo_finance_validate_entry_period()")
    # The user-facing API and grants for controlled period closure are a later,
    # separately tested integration. The journal is not yet commercially enabled.
    op.execute("""CREATE OR REPLACE FUNCTION public.avenqo_finance_check_balance()
        RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
        DECLARE e uuid; c uuid; expected bigint; d numeric; cr numeric; n bigint;
        BEGIN
            c := NEW.company_id;
            IF TG_TABLE_NAME = 'finance_journal_entries' THEN e := NEW.id; ELSE e := NEW.entry_id; END IF;
            SELECT total_minor INTO expected FROM public.finance_journal_entries WHERE company_id=c AND id=e;
            SELECT coalesce(sum(debit_minor),0), coalesce(sum(credit_minor),0), count(*) INTO d,cr,n
                FROM public.finance_journal_lines WHERE company_id=c AND entry_id=e;
            IF expected IS NULL OR n < 2 OR d <> cr OR d <> expected THEN
                RAISE EXCEPTION 'finance_journal_unbalanced' USING ERRCODE='23514';
            END IF;
            RETURN NULL;
        END $$""")
    for table in (ENTRIES, LINES):
        trigger = f"{table}_check_balance"
        op.execute(f"DROP TRIGGER IF EXISTS {trigger} ON public.{table}")
        op.execute(f"CREATE CONSTRAINT TRIGGER {trigger} AFTER INSERT ON public.{table} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.avenqo_finance_check_balance()")
    op.execute("""CREATE OR REPLACE FUNCTION public.avenqo_finance_validate_bank_review()
        RETURNS trigger LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
        DECLARE prior public.finance_bank_reviews%ROWTYPE;
        BEGIN
            PERFORM pg_advisory_xact_lock(hashtextextended('finance-bank-review:' || NEW.company_id::text, 0));
            IF NEW.decision = 'withdrawn' THEN
                SELECT * INTO prior FROM public.finance_bank_reviews
                  WHERE company_id=NEW.company_id AND id=NEW.prior_id AND decision='accepted';
                IF NOT FOUND OR prior.line_id<>NEW.line_id OR prior.statement_reference<>NEW.statement_reference
                  OR prior.row_id<>NEW.row_id OR prior.statement_day<>NEW.statement_day
                  OR prior.currency<>NEW.currency OR prior.minor_unit<>NEW.minor_unit OR prior.signed_minor<>NEW.signed_minor THEN
                    RAISE EXCEPTION 'finance_bank_review_invalid_withdrawal' USING ERRCODE='23514';
                END IF;
            ELSE
                IF NOT EXISTS (SELECT 1 FROM public.finance_journal_lines l
                    JOIN public.finance_journal_entries e ON e.company_id=l.company_id AND e.id=l.entry_id
                    JOIN public.finance_journal_accounts a ON a.company_id=l.company_id AND a.id=l.account_id
                    JOIN public.finance_journal_periods p ON p.company_id=e.company_id AND p.id=e.period_id
                    WHERE l.company_id=NEW.company_id AND l.id=NEW.line_id AND a.kind='asset' AND a.active
                    AND e.currency=NEW.currency AND p.minor_unit=NEW.minor_unit AND l.debit_minor-l.credit_minor=NEW.signed_minor
                    AND abs(e.entry_date-NEW.statement_day)<=7 AND e.reversal_of_id IS NULL
                    AND NOT EXISTS (SELECT 1 FROM public.finance_journal_entries r
                        WHERE r.company_id=e.company_id AND r.reversal_of_id=e.id)) THEN
                    RAISE EXCEPTION 'finance_bank_review_evidence_mismatch' USING ERRCODE='23514';
                END IF;
                IF EXISTS (SELECT 1 FROM public.finance_bank_reviews r
                    WHERE r.company_id=NEW.company_id AND r.decision='accepted'
                    AND (r.line_id=NEW.line_id OR (r.statement_reference=NEW.statement_reference AND r.row_id=NEW.row_id))
                    AND NOT EXISTS (SELECT 1 FROM public.finance_bank_reviews w
                        WHERE w.company_id=r.company_id AND w.prior_id=r.id AND w.decision='withdrawn')) THEN
                    RAISE EXCEPTION 'finance_bank_review_already_active' USING ERRCODE='23514';
                END IF;
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("DROP TRIGGER IF EXISTS finance_bank_review_validate ON public.finance_bank_reviews")
    op.execute("CREATE TRIGGER finance_bank_review_validate BEFORE INSERT ON public.finance_bank_reviews FOR EACH ROW EXECUTE FUNCTION public.avenqo_finance_validate_bank_review()")


def downgrade() -> None:
    # A rollback must never erase accounting evidence.
    pass

