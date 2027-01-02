"""Internal journal posting primitives; callers must enforce Finance write permission.

This module does not accept synthetic exchange rates, initiate payments or allow
an agent to approve its own financial action. Each post uses one currency and
integer minor units. The caller owns commit/rollback and tenant RLS binding.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json
from uuid import UUID, uuid4

from sqlalchemy import exists, select, text
from sqlalchemy.orm import Session, aliased

from backend.app.models.finance_journal import FinanceBankReview, FinanceJournalAccount, FinanceJournalEntry, FinanceJournalLine, FinanceJournalPeriod
from backend.app.services.finance_currency_units import currency_minor_unit

MAX_MINOR = 10**15


class JournalError(ValueError):
    pass


@dataclass(frozen=True)
class PostingLine:
    account_id: UUID
    debit_minor: int = 0
    credit_minor: int = 0


def _lock_company(db: Session, company_id: UUID) -> None:
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        key = int.from_bytes(sha256(b"finance-journal:" + company_id.bytes).digest()[:8], "big", signed=True)
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
    elif dialect != "sqlite":
        raise JournalError("unsupported_database")


def _validate_lines(lines: tuple[PostingLine, ...]) -> int:
    if not 2 <= len(lines) <= 500:
        raise JournalError("invalid_line_count")
    for item in lines:
        if type(item.debit_minor) is not int or type(item.credit_minor) is not int:
            raise JournalError("integer_minor_units_required")
        if not ((0 < item.debit_minor <= MAX_MINOR and item.credit_minor == 0) or
                (0 < item.credit_minor <= MAX_MINOR and item.debit_minor == 0)):
            raise JournalError("invalid_line_amount")
    debit, credit = sum(x.debit_minor for x in lines), sum(x.credit_minor for x in lines)
    if debit != credit or debit > MAX_MINOR:
        raise JournalError("unbalanced_entry")
    return debit


def post_entry(db: Session, *, company_id: UUID, actor_id: UUID, day: date,
               currency: str, description: str, idempotency_key: str,
               lines: tuple[PostingLine, ...], reversal_of_id: UUID | None = None) -> FinanceJournalEntry:
    total = _validate_lines(lines)
    if not (len(currency) == 3 and currency.isascii() and currency.isalpha() and currency.isupper()):
        raise JournalError("invalid_currency")
    if not (1 <= len(idempotency_key.strip()) <= 128 and 1 <= len(description.strip()) <= 255):
        raise JournalError("invalid_posting_metadata")
    payload = [day.isoformat(), currency, description, str(reversal_of_id) if reversal_of_id else None,
               [[str(x.account_id), x.debit_minor, x.credit_minor] for x in lines]]
    digest = sha256(json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()
    _lock_company(db, company_id)
    previous = db.scalar(select(FinanceJournalEntry).where(
        FinanceJournalEntry.company_id == company_id, FinanceJournalEntry.idempotency_key == idempotency_key))
    if previous is not None:
        if previous.payload_hash != digest:
            raise JournalError("idempotency_conflict")
        return previous
    periods = db.scalars(select(FinanceJournalPeriod).where(
        FinanceJournalPeriod.company_id == company_id,
        FinanceJournalPeriod.period_start <= day, FinanceJournalPeriod.period_end >= day).with_for_update()).all()
    if len(periods) != 1 or periods[0].closed:
        raise JournalError("period_missing_ambiguous_or_closed")
    period = periods[0]
    if period.currency != currency:
        raise JournalError("period_currency_mismatch")
    ids = {x.account_id for x in lines}
    accounts = db.scalars(select(FinanceJournalAccount).where(
        FinanceJournalAccount.company_id == company_id, FinanceJournalAccount.id.in_(ids)).with_for_update()).all()
    if {x.id for x in accounts} != ids or (reversal_of_id is None and not all(x.active for x in accounts)):
        raise JournalError("account_missing_or_inactive")
    if reversal_of_id is not None:
        original = db.scalar(select(FinanceJournalEntry).where(FinanceJournalEntry.company_id == company_id,
            FinanceJournalEntry.id == reversal_of_id))
        if original is None or original.currency != currency or original.reversal_of_id is not None:
            raise JournalError("invalid_reversal_source")
        original_period = db.scalar(select(FinanceJournalPeriod).where(
            FinanceJournalPeriod.company_id == company_id, FinanceJournalPeriod.id == original.period_id))
        if original_period is None or original_period.minor_unit != period.minor_unit:
            raise JournalError("currency_unit_basis_mismatch")
        if day < original.entry_date:
            raise JournalError("reversal_before_original")
        existing = db.scalar(select(FinanceJournalEntry.id).where(FinanceJournalEntry.company_id == company_id,
            FinanceJournalEntry.reversal_of_id == reversal_of_id))
        if existing is not None:
            raise JournalError("already_reversed")
        withdrawal = aliased(FinanceBankReview)
        reviewed = db.scalar(select(FinanceBankReview.id).join(FinanceJournalLine,
            (FinanceBankReview.company_id == FinanceJournalLine.company_id) &
            (FinanceBankReview.line_id == FinanceJournalLine.id)).where(
            FinanceBankReview.company_id == company_id, FinanceJournalLine.entry_id == original.id,
            FinanceBankReview.decision == "accepted", ~exists(select(withdrawal.id).where(
                withdrawal.company_id == company_id, withdrawal.prior_id == FinanceBankReview.id,
                withdrawal.decision == "withdrawn"))).limit(1))
        if reviewed is not None:
            raise JournalError("bank_review_withdrawal_required")
        original_lines = db.scalars(select(FinanceJournalLine).where(FinanceJournalLine.company_id == company_id,
            FinanceJournalLine.entry_id == reversal_of_id).order_by(FinanceJournalLine.position)).all()
        if lines != tuple(PostingLine(x.account_id, x.credit_minor, x.debit_minor) for x in original_lines):
            raise JournalError("reversal_lines_must_exactly_offset_original")
    entry = FinanceJournalEntry(id=uuid4(), company_id=company_id, period_id=period.id, entry_date=day,
        currency=currency, total_minor=total, idempotency_key=idempotency_key, payload_hash=digest,
        description=description, posted_by_user_id=actor_id, reversal_of_id=reversal_of_id)
    db.add(entry)
    db.flush()
    db.add_all([FinanceJournalLine(company_id=company_id, entry_id=entry.id, account_id=x.account_id,
        position=i, debit_minor=x.debit_minor, credit_minor=x.credit_minor) for i, x in enumerate(lines)])
    db.flush()
    return entry
    
def create_account(db: Session, *, company_id: UUID, code: str, name: str, kind: str) -> FinanceJournalAccount:
    code, name = code.strip(), name.strip()
    if not (1 <= len(code) <= 32 and 1 <= len(name) <= 200) or kind not in {"asset", "liability", "equity", "revenue", "expense"}:
        raise JournalError("invalid_account")
    _lock_company(db, company_id)
    existing = db.scalar(select(FinanceJournalAccount).where(
        FinanceJournalAccount.company_id == company_id, FinanceJournalAccount.code == code))
    if existing is not None:
        if existing.name != name or existing.kind != kind:
            raise JournalError("account_code_conflict")
        return existing
    account = FinanceJournalAccount(company_id=company_id, code=code, name=name, kind=kind, active=True)
    db.add(account)
    db.flush()
    return account


def open_period(db: Session, *, company_id: UUID, start: date, end: date, currency: str) -> FinanceJournalPeriod:
    if end < start:
        raise JournalError("invalid_period_dates")
    if len(currency) != 3 or not currency.isascii() or not currency.isalpha() or not currency.isupper() or currency == "XXX":
        raise JournalError("invalid_currency")
    try:
        exponent = currency_minor_unit(currency)
    except ValueError as exc:
        raise JournalError(str(exc)) from exc
    _lock_company(db, company_id)
    periods = db.scalars(select(FinanceJournalPeriod).where(
        FinanceJournalPeriod.company_id == company_id, FinanceJournalPeriod.period_start <= end,
        FinanceJournalPeriod.period_end >= start).with_for_update()).all()
    if periods:
        if len(periods) == 1 and periods[0].period_start == start and periods[0].period_end == end and periods[0].currency == currency:
            return periods[0]
        raise JournalError("overlapping_period")
    period = FinanceJournalPeriod(company_id=company_id, period_start=start, period_end=end, currency=currency,
                                  minor_unit=exponent, closed=False)
    db.add(period)
    db.flush()
    return period


def close_period(db: Session, *, company_id: UUID, period_id: UUID) -> FinanceJournalPeriod:
    _lock_company(db, company_id)
    period = db.scalar(select(FinanceJournalPeriod).where(
        FinanceJournalPeriod.company_id == company_id, FinanceJournalPeriod.id == period_id).with_for_update())
    if period is None:
        raise JournalError("period_not_found")
    period.closed = True
    db.flush()
    return period


def trial_balance(db: Session, *, company_id: UUID, period_id: UUID) -> dict:
    """Period movements in one currency; not a cumulative or certified statutory balance."""
    from sqlalchemy import func
    period = db.scalar(select(FinanceJournalPeriod).where(
        FinanceJournalPeriod.company_id == company_id, FinanceJournalPeriod.id == period_id))
    if period is None:
        raise JournalError("period_not_found")
    rows = db.execute(select(FinanceJournalAccount.id, FinanceJournalAccount.code, FinanceJournalAccount.name,
        FinanceJournalAccount.kind, func.sum(FinanceJournalLine.debit_minor), func.sum(FinanceJournalLine.credit_minor))
        .join(FinanceJournalLine, (FinanceJournalAccount.id == FinanceJournalLine.account_id) &
              (FinanceJournalAccount.company_id == FinanceJournalLine.company_id))
        .join(FinanceJournalEntry, (FinanceJournalEntry.id == FinanceJournalLine.entry_id) &
              (FinanceJournalEntry.company_id == FinanceJournalLine.company_id))
        .where(FinanceJournalAccount.company_id == company_id, FinanceJournalLine.company_id == company_id,
               FinanceJournalEntry.company_id == company_id, FinanceJournalEntry.period_id == period_id)
        .group_by(FinanceJournalAccount.id, FinanceJournalAccount.code, FinanceJournalAccount.name, FinanceJournalAccount.kind)
        .order_by(FinanceJournalAccount.code)).all()
    data = [{"account_id": str(i), "code": code, "name": name, "kind": kind,
             "debit_minor": str(int(d)), "credit_minor": str(int(c)), "net_debit_minor": str(int(d)-int(c))}
            for i, code, name, kind, d, c in rows]
    debit, credit = sum(int(x["debit_minor"]) for x in data), sum(int(x["credit_minor"]) for x in data)
    return {"period_id": str(period_id), "currency": period.currency, "minor_unit": period.minor_unit, "closed": period.closed,
            "basis": "posted_period_movements", "rows": data, "debit_minor": str(debit), "credit_minor": str(credit),
            "balanced": debit == credit}

