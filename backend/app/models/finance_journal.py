"""Persistent Finance journal; amounts are integer minor units, never floats."""
from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Date, ForeignKey, ForeignKeyConstraint, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin


class FinanceJournalAccount(TimestampMixin, Base):
    __tablename__ = "finance_journal_accounts"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_finance_account_tenant_id"),
        UniqueConstraint("company_id", "code", name="uq_finance_account_code"),
        CheckConstraint("kind IN ('asset','liability','equity','revenue','expense')", name="ck_finance_account_kind"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class FinanceJournalPeriod(TimestampMixin, Base):
    __tablename__ = "finance_journal_periods"
    __table_args__ = (
        UniqueConstraint("company_id", "period_start", name="uq_finance_period_start"),
        UniqueConstraint("company_id", "id", name="uq_finance_period_tenant_id"),
        CheckConstraint("period_end >= period_start", name="ck_finance_period_dates"),
        CheckConstraint("minor_unit BETWEEN 0 AND 4", name="ck_finance_period_minor_unit"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    minor_unit: Mapped[int] = mapped_column(Integer, nullable=False)


class FinanceJournalEntry(TimestampMixin, Base):
    __tablename__ = "finance_journal_entries"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_finance_entry_tenant_id"),
        UniqueConstraint("company_id", "idempotency_key", name="uq_finance_entry_idempotent"),
        UniqueConstraint("company_id", "reversal_of_id", name="uq_finance_entry_reversal"),
        ForeignKeyConstraint(["company_id", "period_id"], ["finance_journal_periods.company_id", "finance_journal_periods.id"]),
        ForeignKeyConstraint(["company_id", "reversal_of_id"], ["finance_journal_entries.company_id", "finance_journal_entries.id"]),
        CheckConstraint("total_minor > 0", name="ck_finance_entry_total"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    period_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    posted_by_user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    reversal_of_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)


class FinanceJournalLine(Base):
    __tablename__ = "finance_journal_lines"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_finance_line_tenant_id"),
        UniqueConstraint("company_id", "entry_id", "position", name="uq_finance_line_position"),
        ForeignKeyConstraint(["company_id", "entry_id"], ["finance_journal_entries.company_id", "finance_journal_entries.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["company_id", "account_id"], ["finance_journal_accounts.company_id", "finance_journal_accounts.id"]),
        CheckConstraint("(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)", name="ck_finance_line_single_side"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    entry_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    account_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    debit_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    credit_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)


class FinanceBankReview(TimestampMixin, Base):
    """Append-only manual review of an explicitly unverified statement row."""
    __tablename__ = "finance_bank_reviews"
    __table_args__ = (
        UniqueConstraint("company_id", "id", name="uq_finance_bank_review_tenant_id"),
        UniqueConstraint("company_id", "idempotency_key", name="uq_finance_bank_review_replay"),
        UniqueConstraint("company_id", "prior_id", name="uq_finance_bank_review_withdrawal"),
        ForeignKeyConstraint(["company_id", "line_id"], ["finance_journal_lines.company_id", "finance_journal_lines.id"]),
        ForeignKeyConstraint(["company_id", "prior_id"], ["finance_bank_reviews.company_id", "finance_bank_reviews.id"]),
        CheckConstraint("(decision = 'accepted' AND prior_id IS NULL) OR (decision = 'withdrawn' AND prior_id IS NOT NULL)", name="ck_finance_bank_review_decision"),
        CheckConstraint("signed_minor <> 0", name="ck_finance_bank_review_amount"),
        CheckConstraint("minor_unit BETWEEN 0 AND 4", name="ck_finance_bank_review_minor_unit"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    line_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    statement_reference: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    row_id: Mapped[str] = mapped_column(String(128), nullable=False)
    statement_day: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    minor_unit: Mapped[int] = mapped_column(Integer, nullable=False)
    signed_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    prior_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
