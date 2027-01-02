"""Tenant Finance journal API, mounted exclusively under the existing Accounting guard."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.models.base import UserRole
from backend.app.models.accounting import AccountingInvoice
from backend.app.models.finance_journal import FinanceBankReview, FinanceJournalAccount, FinanceJournalEntry, FinanceJournalLine, FinanceJournalPeriod
from backend.app.services.finance_journal import (
    JournalError, MAX_MINOR, PostingLine, close_period, create_account, open_period, post_entry, trial_balance,
)
from backend.app.services.finance_journal_reports import financial_movements, general_ledger
from backend.app.services.finance_invoice_preview import preview_invoice
from backend.app.services.finance_cash_forecast import OpeningBalance
from backend.app.services.finance_forecast_evidence import invoice_cash_scenario
from backend.app.services.finance_bank_matching import BankEvidence, LedgerEvidence, propose_matches
from backend.app.services.finance_bank_review import accept_review, active_reviews, withdraw_review
from backend.app.services.finance_savings import savings_scenario
from backend.app.services.finance_currency_units import CURRENCY_MINOR_UNITS, CURRENCY_UNIT_SNAPSHOT, currency_minor_unit
from backend.app.services.accounting_source_scope import apply_dataset_scope, resolve_accounting_dataset_scope
from payments.master_local_catalog import COUNTRY_CURRENCY
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/journal")
AccountingCurrency = frozenset(COUNTRY_CURRENCY.values()) & CURRENCY_MINOR_UNITS.keys()


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


Minor = Annotated[int, Field(strict=True, ge=0, le=MAX_MINOR)]


class AccountRequest(StrictRequest):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["asset", "liability", "equity", "revenue", "expense"]


class PeriodRequest(StrictRequest):
    start: date
    end: date
    currency: str = Field(min_length=3, max_length=3)


class LineRequest(StrictRequest):
    account_id: UUID
    debit_minor: Minor = 0
    credit_minor: Minor = 0


class EntryRequest(StrictRequest):
    day: date
    currency: str = Field(min_length=3, max_length=3)
    description: str = Field(min_length=1, max_length=255)
    idempotency_key: str = Field(min_length=1, max_length=128)
    lines: list[LineRequest] = Field(min_length=2, max_length=500)
    reversal_of_id: UUID | None = None


def require_finance_administration(identity: CurrentIdentity = Depends(get_current_identity)) -> None:
    if identity.user.role not in {UserRole.OWNER, UserRole.ADMIN}:
        raise HTTPException(status_code=403, detail="finance_administration_required")


def _currency(code: str) -> str:
    if code not in AccountingCurrency:
        raise HTTPException(status_code=422, detail="unsupported_accounting_currency")
    return code


def _error(exc: JournalError) -> HTTPException:
    message = str(exc)
    status_code = 404 if message in {"period_not_found", "account_not_found", "invoice_not_found", "bank_review_line_not_found", "bank_review_not_active"} else (
        409 if message in {"idempotency_conflict", "account_code_conflict", "overlapping_period",
                           "period_missing_ambiguous_or_closed", "already_reversed", "bank_review_already_active",
                           "bank_review_withdrawal_required"} else 422)
    return HTTPException(status_code=status_code, detail=message)


def _account(row: FinanceJournalAccount) -> dict:
    return {"id": str(row.id), "code": row.code, "name": row.name, "kind": row.kind, "active": row.active}


def _period(row: FinanceJournalPeriod) -> dict:
    return {"id": str(row.id), "start": row.period_start.isoformat(), "end": row.period_end.isoformat(),
            "currency": row.currency, "minor_unit": row.minor_unit, "closed": row.closed}


def _entry(row: FinanceJournalEntry) -> dict:
    return {"id": str(row.id), "period_id": str(row.period_id), "day": row.entry_date.isoformat(),
            "currency": row.currency, "description": row.description, "total_minor": str(row.total_minor),
            "posted_by_user_id": str(row.posted_by_user_id),
            "reversal_of_id": str(row.reversal_of_id) if row.reversal_of_id else None}


@router.get("/accounts")
def accounts(tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db),
             limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)) -> list[dict]:
    return [_account(row) for row in db.scalars(select(FinanceJournalAccount).where(
        FinanceJournalAccount.company_id == tenant.company_id).order_by(FinanceJournalAccount.code).offset(offset).limit(limit))]


@router.post("/accounts", dependencies=[Depends(require_finance_administration)])
def add_account(payload: AccountRequest, tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    try:
        result = _account(create_account(db, company_id=tenant.company_id, code=payload.code, name=payload.name, kind=payload.kind))
        db.commit()
        return result
    except JournalError as exc:
        db.rollback()
        raise _error(exc) from exc


@router.get("/periods")
def periods(tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db),
            limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)) -> list[dict]:
    return [_period(row) for row in db.scalars(select(FinanceJournalPeriod).where(
        FinanceJournalPeriod.company_id == tenant.company_id).order_by(FinanceJournalPeriod.period_start.desc()).offset(offset).limit(limit))]


@router.post("/periods", dependencies=[Depends(require_finance_administration)])
def add_period(payload: PeriodRequest, tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    try:
        result = _period(open_period(db, company_id=tenant.company_id, start=payload.start, end=payload.end,
                                      currency=_currency(payload.currency)))
        db.commit()
        return result
    except JournalError as exc:
        db.rollback()
        raise _error(exc) from exc


@router.post("/periods/{period_id}/close", dependencies=[Depends(require_finance_administration)])
def close(period_id: UUID, tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    try:
        result = _period(close_period(db, company_id=tenant.company_id, period_id=period_id))
        db.commit()
        return result
    except JournalError as exc:
        db.rollback()
        raise _error(exc) from exc


@router.get("/periods/{period_id}/trial-balance")
def balance(period_id: UUID, tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    try:
        return trial_balance(db, company_id=tenant.company_id, period_id=period_id)
    except JournalError as exc:
        raise _error(exc) from exc


@router.get("/entries")
def entries(tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db),
            period_id: UUID | None = None, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)) -> list[dict]:
    statement = select(FinanceJournalEntry).where(FinanceJournalEntry.company_id == tenant.company_id)
    if period_id is not None:
        statement = statement.where(FinanceJournalEntry.period_id == period_id)
    return [_entry(row) for row in db.scalars(statement.order_by(
        FinanceJournalEntry.entry_date.desc(), FinanceJournalEntry.id).offset(offset).limit(limit))]


@router.get("/entries/{entry_id}")
def read_entry(entry_id: UUID, tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    row = db.scalar(select(FinanceJournalEntry).where(
        FinanceJournalEntry.company_id == tenant.company_id, FinanceJournalEntry.id == entry_id))
    if row is None:
        raise HTTPException(status_code=404, detail="entry_not_found")
    lines = db.scalars(select(FinanceJournalLine).where(FinanceJournalLine.company_id == tenant.company_id,
        FinanceJournalLine.entry_id == entry_id).order_by(FinanceJournalLine.position))
    return {**_entry(row), "lines": [{"line_id": str(line.id), "account_id": str(line.account_id), "debit_minor": str(line.debit_minor),
                                     "credit_minor": str(line.credit_minor)} for line in lines]}


@router.post("/entries")
def add_entry(payload: EntryRequest, tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    if tenant.user_id is None:
        raise HTTPException(status_code=403, detail="authenticated_actor_required")
    try:
        result = _entry(post_entry(db, company_id=tenant.company_id, actor_id=tenant.user_id,
            day=payload.day, currency=_currency(payload.currency), description=payload.description,
            idempotency_key=payload.idempotency_key, reversal_of_id=payload.reversal_of_id,
            lines=tuple(PostingLine(line.account_id, line.debit_minor, line.credit_minor) for line in payload.lines)))
        db.commit()
        return result
    except JournalError as exc:
        db.rollback()
        raise _error(exc) from exc



@router.get("/periods/{period_id}/accounts/{account_id}/ledger")
def account_ledger(period_id: UUID, account_id: UUID, tenant: TenantContext = Depends(get_tenant_context),
                   db: Session = Depends(get_db), limit: int = Query(100, ge=1, le=500),
                   offset: int = Query(0, ge=0)) -> dict:
    try:
        return general_ledger(db, company_id=tenant.company_id, period_id=period_id, account_id=account_id,
                              limit=limit, offset=offset)
    except JournalError as exc:
        raise _error(exc) from exc


@router.get("/periods/{period_id}/financial-movements")
def movements(period_id: UUID, tenant: TenantContext = Depends(get_tenant_context),
              db: Session = Depends(get_db)) -> dict:
    try:
        return financial_movements(db, company_id=tenant.company_id, period_id=period_id)
    except JournalError as exc:
        raise _error(exc) from exc


@router.get("/cash-scenarios/{account_id}", dependencies=[Depends(require_finance_administration)])
def cash_scenario(account_id: UUID, currency: str = Query(min_length=3, max_length=3),
                  horizon_days: int = Query(90, ge=1, le=365),
                  tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    currency = _currency(currency)
    now = datetime.now(timezone.utc)
    account = db.scalar(select(FinanceJournalAccount).where(
        FinanceJournalAccount.company_id == tenant.company_id, FinanceJournalAccount.id == account_id,
        FinanceJournalAccount.kind == "asset", FinanceJournalAccount.active.is_(True)))
    if account is None:
        raise HTTPException(status_code=404, detail="account_not_found")
    exponent = currency_minor_unit(currency)
    incompatible = db.scalar(select(FinanceJournalLine.id).join(FinanceJournalEntry, and_(
        FinanceJournalLine.entry_id == FinanceJournalEntry.id,
        FinanceJournalLine.company_id == FinanceJournalEntry.company_id)).join(FinanceJournalPeriod, and_(
        FinanceJournalEntry.period_id == FinanceJournalPeriod.id,
        FinanceJournalEntry.company_id == FinanceJournalPeriod.company_id)).where(
        FinanceJournalLine.company_id == tenant.company_id, FinanceJournalLine.account_id == account_id,
        FinanceJournalEntry.currency == currency, FinanceJournalEntry.entry_date <= now.date(),
        FinanceJournalPeriod.minor_unit != exponent).limit(1))
    if incompatible is not None:
        raise HTTPException(status_code=422, detail="currency_unit_basis_mismatch")
    # A selected accounting asset account is NOT a certified bank account.
    # Require existing posted lines rather than inventing a zero opening balance.
    count, amount = db.execute(select(func.count(), func.sum(FinanceJournalLine.debit_minor - FinanceJournalLine.credit_minor))
        .select_from(FinanceJournalLine).join(FinanceJournalEntry, and_(
            FinanceJournalLine.entry_id == FinanceJournalEntry.id,
            FinanceJournalLine.company_id == FinanceJournalEntry.company_id)).where(
            FinanceJournalLine.company_id == tenant.company_id, FinanceJournalLine.account_id == account_id,
            FinanceJournalEntry.currency == currency, FinanceJournalEntry.entry_date <= now.date())).one()
    opening = OpeningBalance(tenant.company_id, account_id, currency, now.date(), int(amount)) if count and amount is not None else None
    source_scope, _ = resolve_accounting_dataset_scope(db, tenant)
    invoices = db.scalars(select(AccountingInvoice).where(
        AccountingInvoice.company_id == tenant.company_id, AccountingInvoice.issue_date <= now,
        AccountingInvoice.status.in_(("unpaid", "partial", "overdue")),
        apply_dataset_scope(AccountingInvoice, source_scope)).order_by(AccountingInvoice.id).limit(100_001)).all()
    try:
        return {**invoice_cash_scenario(company_id=tenant.company_id, opening=opening,
                                       invoices=list(invoices), horizon_days=horizon_days),
                "minor_unit": exponent, "currency_unit_snapshot": CURRENCY_UNIT_SNAPSHOT}
    except (JournalError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc



class InvoicePreviewRequest(StrictRequest):
    accounting_day: date
    control_account_id: UUID
    operation_account_id: UUID
    tax_account_id: UUID | None = None


class StatementRow(StrictRequest):
    row_id: str = Field(min_length=1, max_length=128)
    day: date
    signed_minor: Annotated[int, Field(strict=True, ge=-MAX_MINOR, le=MAX_MINOR)]
    reference: str | None = Field(default=None, max_length=128)


class BankPreviewRequest(StrictRequest):
    statement_reference: UUID
    currency: str = Field(min_length=3, max_length=3)
    rows: list[StatementRow] = Field(min_length=1, max_length=1000)
    date_tolerance_days: int = Field(default=3, ge=0, le=7)


class BankReviewRequest(StrictRequest):
    account_id: UUID
    line_id: UUID
    statement_reference: UUID
    row_id: str = Field(min_length=1, max_length=128)
    day: date
    signed_minor: Annotated[int, Field(strict=True, ge=-MAX_MINOR, le=MAX_MINOR)]
    currency: str = Field(min_length=3, max_length=3)
    idempotency_key: str = Field(min_length=1, max_length=128)
    confirmed_manual_review: StrictBool


class BankReviewWithdrawal(StrictRequest):
    idempotency_key: str = Field(min_length=1, max_length=128)
    confirmed_manual_review: StrictBool


def _bank_review(row: FinanceBankReview) -> dict:
    return {"id": str(row.id), "line_id": str(row.line_id), "statement_reference": str(row.statement_reference),
            "row_id": row.row_id, "statement_day": row.statement_day.isoformat(), "currency": row.currency, "minor_unit": row.minor_unit,
            "signed_minor": str(row.signed_minor), "decision": row.decision,
            "prior_id": str(row.prior_id) if row.prior_id else None, "actor_id": str(row.actor_id),
            "created_at": row.created_at.isoformat(), "source": "user_attested_unverified_statement",
            "bank_connection_verified": False, "bank_payment_verified": False, "journal_mutations": 0}


@router.get("/bank-reviews", dependencies=[Depends(require_finance_administration)])
def bank_reviews(tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db),
                 include_history: bool = False, limit: int = Query(100, ge=1, le=500),
                 offset: int = Query(0, ge=0)) -> list[dict]:
    if include_history:
        rows = list(db.scalars(select(FinanceBankReview).where(
            FinanceBankReview.company_id == tenant.company_id).order_by(
            FinanceBankReview.created_at.desc(), FinanceBankReview.id).offset(offset).limit(limit)))
    else:
        rows = active_reviews(db, company_id=tenant.company_id, limit=limit, offset=offset)
    return [_bank_review(row) for row in rows]


@router.post("/bank-reviews", dependencies=[Depends(require_finance_administration)])
def approve_bank_review(payload: BankReviewRequest, tenant: TenantContext = Depends(get_tenant_context),
                        db: Session = Depends(get_db)) -> dict:
    if tenant.user_id is None:
        raise HTTPException(status_code=403, detail="authenticated_actor_required")
    try:
        row = accept_review(db, company_id=tenant.company_id, actor_id=tenant.user_id, account_id=payload.account_id,
            line_id=payload.line_id, statement_reference=payload.statement_reference, row_id=payload.row_id,
            statement_day=payload.day, currency=_currency(payload.currency), signed_minor=payload.signed_minor,
            idempotency_key=payload.idempotency_key, confirmed_manual_review=payload.confirmed_manual_review)
        result = _bank_review(row)
        db.commit()
        return result
    except JournalError as exc:
        db.rollback()
        raise _error(exc) from exc


@router.post("/bank-reviews/{review_id}/withdraw", dependencies=[Depends(require_finance_administration)])
def revoke_bank_review(review_id: UUID, payload: BankReviewWithdrawal,
                       tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    if tenant.user_id is None:
        raise HTTPException(status_code=403, detail="authenticated_actor_required")
    try:
        row = withdraw_review(db, company_id=tenant.company_id, actor_id=tenant.user_id, review_id=review_id,
            idempotency_key=payload.idempotency_key, confirmed_manual_review=payload.confirmed_manual_review)
        result = _bank_review(row)
        db.commit()
        return result
    except JournalError as exc:
        db.rollback()
        raise _error(exc) from exc


class SavingsRequest(StrictRequest):
    currency: str = Field(min_length=3, max_length=3)
    monthly_tasks: Annotated[int, Field(strict=True, ge=0, le=1_000_000)]
    baseline_minutes: Annotated[int, Field(strict=True, ge=0, le=10_080)]
    assisted_minutes: Annotated[int, Field(strict=True, ge=0, le=10_080)]
    hourly_cost_minor: Minor
    monthly_platform_cost_minor: Minor
    monthly_other_cost_minor: Minor = 0


@router.post("/savings-scenario", dependencies=[Depends(require_finance_administration)])
def preview_savings(payload: SavingsRequest) -> dict:
    try:
        currency = _currency(payload.currency)
        return {**savings_scenario(currency=currency, monthly_tasks=payload.monthly_tasks,
            baseline_minutes=payload.baseline_minutes, assisted_minutes=payload.assisted_minutes,
            hourly_cost_minor=payload.hourly_cost_minor, monthly_platform_cost_minor=payload.monthly_platform_cost_minor,
            monthly_other_cost_minor=payload.monthly_other_cost_minor),
                "minor_unit": currency_minor_unit(currency), "currency_unit_snapshot": CURRENCY_UNIT_SNAPSHOT}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/bank-previews/{account_id}", dependencies=[Depends(require_finance_administration)])
def bank_preview(account_id: UUID, payload: BankPreviewRequest, tenant: TenantContext = Depends(get_tenant_context),
                 db: Session = Depends(get_db)) -> dict:
    """Unverified statement rows compared only to the server's posted ledger.

    No bank credentials, posting, linked transaction or approval is accepted.
    A caller's statement reference is not evidence of a connected bank source.
    """
    currency = _currency(payload.currency)
    account = db.scalar(select(FinanceJournalAccount).where(
        FinanceJournalAccount.company_id == tenant.company_id, FinanceJournalAccount.id == account_id,
        FinanceJournalAccount.kind == "asset", FinanceJournalAccount.active.is_(True)))
    if account is None:
        raise HTTPException(status_code=404, detail="account_not_found")
    start, end = min(row.day for row in payload.rows), max(row.day for row in payload.rows)
    if (end - start).days > 366 or start < date(1900, 1, 8) or end > date(9999, 12, 24):
        raise HTTPException(status_code=422, detail="invalid_statement_window")
    tolerance = timedelta(days=payload.date_tolerance_days)
    rows = db.execute(select(FinanceJournalLine.id, FinanceJournalEntry.entry_date,
        FinanceJournalLine.debit_minor - FinanceJournalLine.credit_minor, FinanceJournalPeriod.minor_unit).select_from(FinanceJournalLine)
        .join(FinanceJournalEntry, and_(FinanceJournalLine.entry_id == FinanceJournalEntry.id,
                                      FinanceJournalLine.company_id == FinanceJournalEntry.company_id))
        .join(FinanceJournalPeriod, and_(FinanceJournalEntry.period_id == FinanceJournalPeriod.id,
                                       FinanceJournalEntry.company_id == FinanceJournalPeriod.company_id))
        .where(FinanceJournalLine.company_id == tenant.company_id, FinanceJournalLine.account_id == account_id,
               FinanceJournalEntry.currency == currency, FinanceJournalEntry.entry_date >= start-tolerance,
               FinanceJournalEntry.entry_date <= end+tolerance).order_by(FinanceJournalLine.id).limit(100_001)).all()
    exponent = currency_minor_unit(currency)
    if any(unit != exponent for _, _, _, unit in rows):
        raise HTTPException(status_code=422, detail="currency_unit_basis_mismatch")
    try:
        result = propose_matches(company_id=tenant.company_id, date_tolerance_days=payload.date_tolerance_days,
            bank_rows=[BankEvidence(tenant.company_id, payload.statement_reference, row.row_id, row.day,
                                    currency, row.signed_minor, row.reference) for row in payload.rows],
            journal_lines=[LedgerEvidence(tenant.company_id, line_id, day, currency, int(amount))
                           for line_id, day, amount, _ in rows])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"account_id": str(account_id), "currency": currency, "minor_unit": exponent, "source": "unverified_user_statement_rows",
            "proposals": result, "bank_connection_verified": False, "persisted": False,
            "requires_human_approval": True, "journal_mutations": 0}


@router.post("/invoice-previews/{invoice_id}", dependencies=[Depends(require_finance_administration)])
def invoice_preview(invoice_id: UUID, payload: InvoicePreviewRequest,
                    tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    # Explicit accounting administration and the parent's write guard are
    # required. Source selection remains enforced, including empty selections.
    source_scope, _ = resolve_accounting_dataset_scope(db, tenant)
    invoice = db.scalar(select(AccountingInvoice).where(AccountingInvoice.company_id == tenant.company_id,
        AccountingInvoice.id == invoice_id, apply_dataset_scope(AccountingInvoice, source_scope)))
    if invoice is None:
        raise HTTPException(status_code=404, detail="invoice_not_found")
    requested = {payload.control_account_id, payload.operation_account_id}
    if payload.tax_account_id is not None:
        requested.add(payload.tax_account_id)
    accounts = db.scalars(select(FinanceJournalAccount).where(FinanceJournalAccount.company_id == tenant.company_id,
        FinanceJournalAccount.id.in_(requested), FinanceJournalAccount.active.is_(True))).all()
    if {account.id for account in accounts} != requested:
        raise HTTPException(status_code=404, detail="account_not_found")
    try:
        return preview_invoice(company_id=tenant.company_id, invoice=invoice, accounting_day=payload.accounting_day,
            control_account_id=payload.control_account_id, operation_account_id=payload.operation_account_id,
            tax_account_id=payload.tax_account_id, account_kinds={account.id:account.kind for account in accounts})
    except JournalError as exc:
        raise _error(exc) from exc
