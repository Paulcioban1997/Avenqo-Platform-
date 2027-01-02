"""Unit tests for statement currency integrity; no external services or fixtures."""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from backend.app.services.statement_money import (
    StatementAmountError,
    linked_invoice_posting_matches,
    reporting_components,
)


def test_same_currency_and_tax_balance():
    assert reporting_components("112.34", "12.34", "CAD", "CAD", {}) == (
        Decimal("112.34"), Decimal("100.00"), Decimal("12.34")
    )


def test_currency_conversion_uses_one_rate_and_balances():
    gross, net, tax = reporting_components(
        "10.01", "1.23", "USD", "CAD",
        {"exchange_rate": "1.4426", "exchange_rate_currency": "CAD"},
    )
    assert gross == Decimal("14.44")
    assert net + tax == gross
    assert tax == Decimal("1.77")


@pytest.mark.parametrize("metadata", [
    {},
    {"exchange_rate": "1.4", "exchange_rate_currency": "EUR"},
    {"exchange_rate": "0", "exchange_rate_currency": "CAD"},
    {"exchange_rate": "NaN", "exchange_rate_currency": "CAD"},
    {"converted_amount": "14.00", "converted_currency": "CAD"},
])
def test_missing_or_invalid_fx_is_not_silently_charged_as_cad(metadata):
    with pytest.raises(StatementAmountError):
        reporting_components("10", "1", "USD", "CAD", metadata)


@pytest.mark.parametrize("amount,tax", [("10", "11"), ("10", "-1"), ("NaN", "0")])
def test_invalid_amount_or_tax_fails_closed(amount, tax):
    with pytest.raises(StatementAmountError):
        reporting_components(amount, tax, "CAD", "CAD", {})


def test_full_journal_posting_only_is_deduplicated():
    invoice = SimpleNamespace(id="invoice", invoice_type="receivable", currency="CAD", total_amount="100.00")
    row = SimpleNamespace(invoice_id="invoice", entry_kind="journal_entry", transaction_type="revenue", currency="CAD", amount="100.00")
    assert linked_invoice_posting_matches(invoice, row)
    for key, val in [
        ("invoice_id", "other"), ("entry_kind", "payment_collected"),
        ("amount", "50"), ("currency", "USD"), ("transaction_type", "expense"),
    ]:
        assert not linked_invoice_posting_matches(invoice, SimpleNamespace(**{**vars(row), key: val}))
