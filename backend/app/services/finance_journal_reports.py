"""Exact read-only reports from the persistent Finance journal.

These are posted-ledger views, not statutory financial statements. No inferred
opening balances, conversion, tax opinion, or unposted document evidence.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import and_, func, select, true
from sqlalchemy.orm import Session

from backend.app.models.finance_journal import FinanceJournalAccount as Account
from backend.app.models.finance_journal import FinanceJournalEntry as Entry
from backend.app.models.finance_journal import FinanceJournalLine as Line
from backend.app.models.finance_journal import FinanceJournalPeriod as Period
from backend.app.services.finance_journal import JournalError, trial_balance


def _period(db: Session, company_id: UUID, period_id: UUID) -> Period:
    result = db.scalar(select(Period).where(Period.company_id == company_id, Period.id == period_id))
    if result is None:
        raise JournalError("period_not_found")
    return result


def _line_join():
    return and_(Entry.company_id == Line.company_id, Entry.id == Line.entry_id)


def general_ledger(db: Session, *, company_id: UUID, period_id: UUID, account_id: UUID,
                   limit: int = 100, offset: int = 0) -> dict:
    if not 1 <= limit <= 500 or offset < 0:
        raise JournalError("invalid_pagination")
    period = _period(db, company_id, period_id)
    account = db.scalar(select(Account).where(Account.company_id == company_id, Account.id == account_id))
    if account is None:
        raise JournalError("account_not_found")
    incompatible = db.scalar(select(Entry.id).join(Period, and_(Entry.company_id == Period.company_id,
        Entry.period_id == Period.id)).join(Line, _line_join()).where(
        Entry.company_id == company_id, Line.account_id == account_id, Entry.currency == period.currency,
        Entry.entry_date < period.period_start, Period.minor_unit != period.minor_unit).limit(1))
    if incompatible is not None:
        raise JournalError("currency_unit_basis_mismatch")
    net = Line.debit_minor - Line.credit_minor
    scope = (Line.company_id == company_id, Entry.company_id == company_id, Line.account_id == account_id,
             Entry.currency == period.currency)
    # Opening, page, running balance and totals must share one SQL statement;
    # concurrent postings cannot make totals disagree with the page snapshot.
    opening_cte = select(func.coalesce(func.sum(net), 0).label("opening")).select_from(Line).join(Entry, _line_join()
        ).where(*scope, Entry.entry_date < period.period_start).cte("opening")
    period_scope = (*scope, Entry.period_id == period_id)
    ordered = (Entry.entry_date, Entry.id, Line.position)
    running = select(
        Line.id.label("line_id"), Entry.id.label("entry_id"), Entry.entry_date.label("day"), Entry.description,
        Line.position, Line.debit_minor, Line.credit_minor,
        func.sum(net).over(order_by=ordered, rows=(None, 0)).label("running_net"),
    ).select_from(Line).join(Entry, _line_join()).where(*period_scope).cte("running")
    totals = select(func.count().label("line_count"), func.coalesce(func.sum(running.c.debit_minor), 0).label("debit"),
                    func.coalesce(func.sum(running.c.credit_minor), 0).label("credit")).select_from(running).cte("totals")
    page_cte = select(running).order_by(running.c.day, running.c.entry_id, running.c.position
                                   ).offset(offset).limit(limit).cte("page")
    result = db.execute(select(opening_cte.c.opening, totals.c.line_count, totals.c.debit, totals.c.credit, page_cte)
                        .select_from(opening_cte.join(totals, true()).outerjoin(page_cte, true()))
                        .order_by(page_cte.c.day, page_cte.c.entry_id, page_cte.c.position)).mappings().all()
    opening, count, debit, credit = (int(result[0][key]) for key in ("opening", "line_count", "debit", "credit"))
    page = [row for row in result if row["entry_id"] is not None]
    return {"period_id": str(period_id), "account_id": str(account_id), "account_code": account.code,
            "account_name": account.name, "currency": period.currency, "minor_unit": period.minor_unit, "closed": period.closed,
            "basis": "posted_same_currency_journal_only", "opening_minor": str(opening),
            "opening_balance_verified": False, "closing_minor": str(opening + debit - credit),
            "total_debit_minor": str(debit), "total_credit_minor": str(credit), "total_lines": count,
            "offset": offset, "limit": limit,
            "rows": [{"line_id": str(row["line_id"]), "entry_id": str(row["entry_id"]), "date": row["day"].isoformat(),
                      "description": row["description"], "position": row["position"],
                      "debit_minor": str(row["debit_minor"]), "credit_minor": str(row["credit_minor"]),
                      "running_net_debit_minor": str(opening + int(row["running_net"]))} for row in page]}


def financial_movements(db: Session, *, company_id: UUID, period_id: UUID) -> dict:
    """Revenue, expense and balance-sheet movements; no cross-currency aggregation."""
    report = trial_balance(db, company_id=company_id, period_id=period_id)
    kinds = {kind: 0 for kind in ("asset", "liability", "equity", "revenue", "expense")}
    for row in report["rows"]:
        kinds[row["kind"]] += int(row["net_debit_minor"])
    revenue = -kinds["revenue"]
    expense = kinds["expense"]
    net_income = revenue - expense
    return {"period_id": str(period_id), "currency": report["currency"], "minor_unit": report["minor_unit"], "closed": report["closed"],
            "basis": "posted_period_movements", "statutory_statement": False,
            "historical_completeness_verified": False,
            "revenue_minor": str(revenue), "expenses_minor": str(expense), "net_income_minor": str(net_income),
            "asset_movement_minor": str(kinds["asset"]), "liability_movement_minor": str(-kinds["liability"]),
            "equity_movement_excluding_income_minor": str(-kinds["equity"]),
            "accounting_equation_balanced": kinds["asset"] == -kinds["liability"] - kinds["equity"] + net_income,
            "debit_minor": report["debit_minor"], "credit_minor": report["credit_minor"],
            "accounts": report["rows"]}

