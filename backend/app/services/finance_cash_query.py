"""Shared read-only cash scenario query for authenticated Finance routes and agents."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from backend.app.models.accounting import AccountingInvoice
from backend.app.models.finance_journal import (
    FinanceJournalAccount as Account, FinanceJournalEntry as Entry,
    FinanceJournalLine as Line, FinanceJournalPeriod as Period,
)
from backend.app.services.accounting_source_scope import apply_dataset_scope, resolve_accounting_dataset_scope
from backend.app.services.finance_cash_forecast import OpeningBalance
from backend.app.services.finance_currency_units import CURRENCY_MINOR_UNITS, CURRENCY_UNIT_SNAPSHOT, currency_minor_unit
from backend.app.services.finance_forecast_evidence import invoice_cash_scenario
from backend.app.services.finance_journal import JournalError
from shared.ai_engine.contracts import TenantContext
from payments.master_local_catalog import COUNTRY_CURRENCY

ACCOUNTING_CURRENCIES = frozenset(COUNTRY_CURRENCY.values()) & CURRENCY_MINOR_UNITS.keys()


def cash_scenario_for_account(
    db: Session, tenant: TenantContext, account_id: UUID, currency: str, horizon_days: int,
    *, now: datetime | None = None,
) -> dict:
    """Tenant-bound query. Caller must first enforce Finance administration rights."""
    if not 1 <= horizon_days <= 365:
        raise JournalError("invalid_forecast_horizon")
    now = now or datetime.now(timezone.utc)
    if currency not in ACCOUNTING_CURRENCIES:
        raise JournalError("unsupported_accounting_currency")
    exponent = currency_minor_unit(currency)
    account = db.scalar(select(Account).where(
        Account.company_id == tenant.company_id, Account.id == account_id,
        Account.kind == "asset", Account.active.is_(True),
    ))
    if account is None:
        raise JournalError("account_not_found")
    # One joined statement checks incompatible currency exponent and sums
    # the same set of authoritative posted lines; no unverified opening balance.
    count, amount, incompatible = db.execute(select(
        func.count(), func.sum(Line.debit_minor - Line.credit_minor),
        func.count().filter(Period.minor_unit != exponent),
    ).select_from(Line).join(Entry, and_(
        Line.entry_id == Entry.id, Line.company_id == Entry.company_id,
    )).join(Period, and_(
        Entry.period_id == Period.id, Entry.company_id == Period.company_id,
    )).where(
        Line.company_id == tenant.company_id, Line.account_id == account_id,
        Entry.currency == currency, Entry.entry_date <= now.date(),
    )).one()
    if incompatible:
        raise JournalError("currency_unit_basis_mismatch")
    opening = OpeningBalance(tenant.company_id, account_id, currency, now.date(), int(amount)) if count and amount is not None else None
    source_scope, source_context = resolve_accounting_dataset_scope(db, tenant)
    if isinstance(source_scope, frozenset) and not source_scope:
        result = invoice_cash_scenario(company_id=tenant.company_id, opening=opening,
                                       invoices=[], horizon_days=horizon_days)
        return {**result, "status": "invoice_source_unavailable", "projection": [],
                "ending_minor": None, "minimum_minor": None, "source_invoice_count": None,
                "included_count": None, "invoice_basis": "source_unavailable",
                "source_state": source_context.get("state"), "minor_unit": exponent,
                "currency_unit_snapshot": CURRENCY_UNIT_SNAPSHOT}
    invoices = db.scalars(select(AccountingInvoice).where(
        AccountingInvoice.company_id == tenant.company_id,
        AccountingInvoice.issue_date <= now,
        AccountingInvoice.status.in_(("unpaid", "partial", "overdue")),
        apply_dataset_scope(AccountingInvoice, source_scope),
    ).order_by(AccountingInvoice.id).limit(100_001)).all()
    return {**invoice_cash_scenario(company_id=tenant.company_id, opening=opening,
                                    invoices=list(invoices), horizon_days=horizon_days),
            "minor_unit": exponent, "currency_unit_snapshot": CURRENCY_UNIT_SNAPSHOT}

