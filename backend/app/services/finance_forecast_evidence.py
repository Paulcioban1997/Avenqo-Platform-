"""Build a transparent cash scenario from current, authorized invoice evidence.

Never call a ledger balance a verified bank balance. Do not infer historical
payments from today's paid_amount or convert unverified legacy minor units.
"""
from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from backend.app.services.finance_cash_forecast import OpeningBalance, ScheduledCash, project_cash
from backend.app.services.finance_currency_units import currency_minor_unit
from backend.app.services.finance_journal import MAX_MINOR, JournalError


def _scenario_minor(value: Any, currency: str) -> int:
    # The read-only scenario shares the journal's ISO unit snapshot, not the
    # narrower legacy invoice-posting preview. No rounding or FX.
    if value is None or isinstance(value, bool):
        raise JournalError("legacy_amount_missing")
    try:
        exponent = currency_minor_unit(currency)
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0:
            raise JournalError("invalid_legacy_amount")
        scaled = amount.scaleb(exponent)
        if scaled != scaled.to_integral_value() or scaled > MAX_MINOR:
            raise JournalError("legacy_amount_requires_review")
        return int(scaled)
    except (InvalidOperation, OverflowError, TypeError, ValueError) as exc:
        if isinstance(exc, JournalError):
            raise
        raise JournalError("invalid_legacy_amount") from exc


def invoice_cash_scenario(*, company_id: UUID, opening: OpeningBalance | None,
                          invoices: list[Any], horizon_days: int) -> dict:
    if opening is not None and opening.company_id != company_id:
        raise JournalError("tenant_scope_mismatch")
    if any(row.company_id != company_id for row in invoices):
        raise JournalError("tenant_scope_mismatch")
    if len(invoices) > 100_000:
        raise JournalError("forecast_batch_too_large")
    fingerprints = Counter(row.duplicate_fingerprint for row in invoices if row.duplicate_fingerprint and row.status != "rejected")
    excluded: Counter[str] = Counter()
    schedule: list[ScheduledCash] = []
    seen: set[UUID] = set()
    for row in invoices:
        if row.id in seen:
            raise JournalError("duplicate_invoice_id")
        seen.add(row.id)
        if (row.duplicate_warning or (row.duplicate_fingerprint and fingerprints[row.duplicate_fingerprint] > 1)):
            excluded["duplicate_review"] += 1
            continue
        if (not row.is_confirmed or row.verification_status not in {"confirmed", "approved", "verified_connector"}
                or row.accounting_status not in {"posted", "reconciled"}):
            excluded["unverified"] += 1
            continue
        if row.status not in {"unpaid", "partial", "overdue"}:
            excluded["not_open"] += 1
            continue
        expected = {"receivable": ("customer_invoice", "revenue", 1),
                    "payable": ("supplier_invoice", "expense", -1)}.get(row.invoice_type)
        if (expected is None or row.document_nature != expected[0]
                or row.direction not in {None, expected[1]}
                or row.company_role in {"unknown", "ambiguous", "internal_transfer"}):
            excluded["nature_review"] += 1
            continue
        try:
            remaining = _scenario_minor(row.total_amount, row.currency) - _scenario_minor(row.paid_amount, row.currency)
        except JournalError:
            excluded["amount_review"] += 1
            continue
        if remaining <= 0:
            excluded["amount_review"] += 1
            continue
        if row.due_date is None:
            excluded["due_date_review"] += 1
            continue
        schedule.append(ScheduledCash(company_id, str(row.id), row.due_date.date(), row.currency,
                                      remaining * expected[2], True))
    result = project_cash(company_id=company_id, opening=opening, schedule=schedule, horizon_days=horizon_days)
    if excluded and result["status"] == "scheduled_scenario":
        result["status"] = "partial"
    return {**result, "invoice_exclusions": dict(excluded), "source_invoice_count": len(invoices),
            "balance_basis": "selected_asset_account_posted_journal", "bank_balance_verified": False,
            "invoice_basis": "current_authorized_open_invoice_balances", "historical_payment_reconstruction": False,
            "not_a_bank_forecast": True}
