"""Conservative monetary validation for the existing derived financial statements.

Only explicitly recorded FX rates are accepted. This is not a journal storage
engine or a source of rates; an excluded row requires a human reconciliation.
"""
from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


class StatementAmountError(ValueError):
    """An amount cannot be safely included in the reporting currency."""


def _decimal(value: Any) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise StatementAmountError("invalid_amount") from exc
    if not result.is_finite():
        raise StatementAmountError("invalid_amount")
    return result


def reporting_components(
    amount: Any,
    tax: Any,
    source_currency: str | None,
    reporting_currency: str,
    metadata: Mapping[str, Any],
) -> tuple[Decimal, Decimal, Decimal]:
    """Return gross, net and tax using one rate and a balanced rounding residual."""
    source = (source_currency or "").strip().upper()
    target = reporting_currency.strip().upper()
    if not source or not target:
        raise StatementAmountError("missing_currency")
    gross, tax_amount = abs(_decimal(amount)), _decimal(tax)
    if tax_amount < 0 or tax_amount > gross:
        raise StatementAmountError("invalid_tax")
    rate = Decimal("1")
    if source != target:
        rate_target = str(
            metadata.get("exchange_rate_currency") or metadata.get("target_currency") or ""
        ).strip().upper()
        if rate_target != target or metadata.get("exchange_rate") is None:
            raise StatementAmountError("missing_fx_rate")
        rate = _decimal(metadata["exchange_rate"])
        if rate <= 0:
            raise StatementAmountError("invalid_fx_rate")
    try:
        gross = (gross * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        tax_amount = (tax_amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise StatementAmountError("invalid_amount") from exc
    return gross, gross - tax_amount, tax_amount


def linked_invoice_posting_matches(invoice: Any, transaction: Any) -> bool:
    """Only match confirmed full invoice journal postings, never payment movements."""
    expected = {
        "receivable": {"revenue", "sale", "income"},
        "payable": {"expense", "purchase"},
    }.get(invoice.invoice_type, set())
    if (
        transaction.invoice_id != invoice.id
        or transaction.entry_kind != "journal_entry"
        or transaction.transaction_type not in expected
        or not invoice.currency
        or invoice.currency.upper() != (transaction.currency or "").upper()
    ):
        return False
    try:
        return abs(_decimal(transaction.amount)) == _decimal(invoice.total_amount)
    except StatementAmountError:
        return False
