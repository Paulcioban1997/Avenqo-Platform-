"""Persistent human review of user-supplied bank statement data.

This is not a confirmed bank feed, an accounting posting, or proof of payment.
Decisions and withdrawals are append-only, with tenant/line scope and replay safety.
"""
from __future__ import annotations

from datetime import date
from hashlib import sha256
import json
from uuid import UUID

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session, aliased

from backend.app.models.finance_journal import (
    FinanceBankReview, FinanceJournalAccount, FinanceJournalEntry, FinanceJournalLine, FinanceJournalPeriod,
)
from backend.app.services.finance_journal import JournalError, MAX_MINOR, _lock_company
from backend.app.services.finance_currency_units import currency_minor_unit


def _digest(values: list) -> str:
    return sha256(json.dumps(values, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def _resolve_replay(db: Session, company_id: UUID, key: str, payload_hash: str) -> FinanceBankReview | None:
    if not 1 <= len(key.strip()) <= 128:
        raise JournalError("invalid_review_idempotency_key")
    previous = db.scalar(select(FinanceBankReview).where(
        FinanceBankReview.company_id == company_id, FinanceBankReview.idempotency_key == key))
    if previous is not None and previous.payload_hash != payload_hash:
        raise JournalError("idempotency_conflict")
    return previous


def _active_reviews():
    withdrawal = aliased(FinanceBankReview)
    return (FinanceBankReview.decision == "accepted", ~exists(select(withdrawal.id).where(
        withdrawal.company_id == FinanceBankReview.company_id,
        withdrawal.prior_id == FinanceBankReview.id, withdrawal.decision == "withdrawn")))


def accept_review(db: Session, *, company_id: UUID, actor_id: UUID, account_id: UUID,
                  line_id: UUID, statement_reference: UUID, row_id: str, statement_day: date,
                  currency: str, signed_minor: int, idempotency_key: str,
                  confirmed_manual_review: bool) -> FinanceBankReview:
    if confirmed_manual_review is not True:
        raise JournalError("explicit_human_review_required")
    if not 1 <= len(row_id.strip()) <= 128 or row_id != row_id.strip():
        raise JournalError("invalid_statement_row_id")
    if type(signed_minor) is not int or not 0 < abs(signed_minor) <= MAX_MINOR:
        raise JournalError("invalid_bank_amount")
    if len(currency) != 3 or not currency.isascii() or not currency.isalpha() or not currency.isupper() or currency in {"XXX", "XTS"}:
        raise JournalError("invalid_bank_currency")
    try:
        exponent = currency_minor_unit(currency)
    except ValueError as exc:
        raise JournalError(str(exc)) from exc
    digest = _digest(["accepted", str(actor_id), str(account_id), str(line_id), str(statement_reference),
                      row_id, statement_day.isoformat(), currency, signed_minor])
    _lock_company(db, company_id)
    previous = _resolve_replay(db, company_id, idempotency_key, digest)
    if previous is not None:
        return previous
    evidence = db.execute(select(FinanceJournalLine, FinanceJournalEntry, FinanceJournalPeriod).join(
        FinanceJournalEntry, and_(FinanceJournalLine.company_id == FinanceJournalEntry.company_id,
                                 FinanceJournalLine.entry_id == FinanceJournalEntry.id)).join(
        FinanceJournalAccount, and_(FinanceJournalLine.company_id == FinanceJournalAccount.company_id,
                                   FinanceJournalLine.account_id == FinanceJournalAccount.id)).join(
        FinanceJournalPeriod, and_(FinanceJournalEntry.company_id == FinanceJournalPeriod.company_id,
                                  FinanceJournalEntry.period_id == FinanceJournalPeriod.id)).where(
        FinanceJournalLine.company_id == company_id, FinanceJournalLine.id == line_id,
        FinanceJournalAccount.id == account_id, FinanceJournalAccount.kind == "asset",
        FinanceJournalAccount.active.is_(True))).one_or_none()
    if evidence is None:
        raise JournalError("bank_review_line_not_found")
    line, entry, period = evidence
    if (entry.currency != currency or period.minor_unit != exponent or line.debit_minor-line.credit_minor != signed_minor
            or abs((entry.entry_date-statement_day).days) > 7):
        raise JournalError("bank_review_evidence_mismatch")
    if entry.reversal_of_id is not None or db.scalar(select(FinanceJournalEntry.id).where(
            FinanceJournalEntry.company_id == company_id, FinanceJournalEntry.reversal_of_id == entry.id)) is not None:
        raise JournalError("bank_review_reversal_requires_resolution")
    existing = db.scalar(select(FinanceBankReview.id).where(
        FinanceBankReview.company_id == company_id, *_active_reviews(), or_(
            FinanceBankReview.line_id == line_id,
            and_(FinanceBankReview.statement_reference == statement_reference, FinanceBankReview.row_id == row_id))))
    if existing is not None:
        raise JournalError("bank_review_already_active")
    review = FinanceBankReview(company_id=company_id, actor_id=actor_id, line_id=line_id,
        statement_reference=statement_reference, row_id=row_id, statement_day=statement_day,
        currency=currency, minor_unit=exponent, signed_minor=signed_minor, decision="accepted", prior_id=None,
        idempotency_key=idempotency_key, payload_hash=digest)
    db.add(review)
    db.flush()
    return review


def withdraw_review(db: Session, *, company_id: UUID, actor_id: UUID, review_id: UUID,
                    idempotency_key: str, confirmed_manual_review: bool) -> FinanceBankReview:
    if confirmed_manual_review is not True:
        raise JournalError("explicit_human_review_required")
    digest = _digest(["withdrawn", str(actor_id), str(review_id)])
    _lock_company(db, company_id)
    previous = _resolve_replay(db, company_id, idempotency_key, digest)
    if previous is not None:
        return previous
    review = db.scalar(select(FinanceBankReview).where(
        FinanceBankReview.company_id == company_id, FinanceBankReview.id == review_id, *_active_reviews()))
    if review is None:
        raise JournalError("bank_review_not_active")
    result = FinanceBankReview(company_id=company_id, actor_id=actor_id, line_id=review.line_id,
        statement_reference=review.statement_reference, row_id=review.row_id, statement_day=review.statement_day,
        currency=review.currency, minor_unit=review.minor_unit, signed_minor=review.signed_minor, decision="withdrawn", prior_id=review.id,
        idempotency_key=idempotency_key, payload_hash=digest)
    db.add(result)
    db.flush()
    return result


def active_reviews(db: Session, *, company_id: UUID, limit: int = 100, offset: int = 0) -> list[FinanceBankReview]:
    if not 1 <= limit <= 500 or offset < 0:
        raise JournalError("invalid_pagination")
    return list(db.scalars(select(FinanceBankReview).where(
        FinanceBankReview.company_id == company_id, *_active_reviews()).order_by(
        FinanceBankReview.created_at.desc(), FinanceBankReview.id).offset(offset).limit(limit)))

