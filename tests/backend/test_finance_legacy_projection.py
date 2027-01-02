from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.app.services.finance_legacy_projection import documented_cash_projection

NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)


def tx(amount=100, currency="CAD", kind="payment_collected", **kwargs):
    values = dict(amount=amount, currency=currency, entry_kind=kind, is_confirmed=True,
                  status="confirmed", verification_status="confirmed", accounting_status="posted",
                  transaction_date=NOW, extra_data={})
    return SimpleNamespace(**(values | kwargs))


def invoice(amount=20, currency="CAD", kind="receivable", **kwargs):
    values = dict(total_amount=amount, paid_amount=0, currency=currency, invoice_type=kind,
                  due_date=NOW + timedelta(days=10), is_confirmed=True, status="unpaid",
                  issue_date=NOW, verification_status="confirmed", accounting_status="posted",
                  duplicate_warning=False, duplicate_fingerprint=None, company_role="customer",
                  document_nature="customer_invoice" if kind == "receivable" else "supplier_invoice",
                  direction="revenue" if kind == "receivable" else "expense")
    return SimpleNamespace(**(values | kwargs))


def test_never_asserts_bank_balance():
    r = documented_cash_projection([tx(100), tx(15, kind="payment_disbursed")],
                                   [invoice(25), invoice(10, kind="payable")], NOW, 30)
    assert r["documented_net_movements"] == 85
    assert r["projected_documented_net_movements"] == 100
    assert r["projected_net_cash_flow"] == 15
    assert r["current_confirmed_balance"] is None
    assert r["projected_final_balance"] is None
    assert r["estimated_recurring_burn"] is None
    assert r["is_prediction"] is False
    assert r["amounts_minor"]["projected_net_cash_flow"] == "1500"


def test_currency_mismatch_refuses_totals():
    r = documented_cash_projection([tx(currency="USD")], [invoice(currency="CAD")], NOW, 30)
    assert r["forecast_status"] == "mixed_currency"
    assert r["currencies"] == ["CAD", "USD"]
    assert r["projected_net_cash_flow"] is None


def test_only_documented_evidence():
    r = documented_cash_projection([
        tx(kind="journal_entry"), tx(is_confirmed=False),
        tx(transaction_date=NOW + timedelta(days=1)),
        tx(extra_data={"uncollected_receivable": True}),
    ], [invoice(is_confirmed=False), invoice(due_date=NOW + timedelta(days=31))], NOW, 30)
    assert r["forecast_status"] == "insufficient_evidence"
    assert r["currency"] is None
    assert r["unconfirmed_proposals_excluded_count"] == 1


@pytest.mark.parametrize("currency,amount,expected", [("JPY", 13, 13), ("KWD", 12.345, 12.345)])
def test_minor_units(currency, amount, expected):
    r = documented_cash_projection([tx(amount, currency)], [], NOW, 30)
    assert r["documented_net_movements"] == expected
    assert r["amounts_minor"]["documented_net_movements"] == ("13" if currency == "JPY" else "12345")


def test_invoice_only_has_no_starting_movements():
    r = documented_cash_projection([], [invoice(15, "EUR")], NOW, 30)
    assert r["currency"] == "EUR"
    assert r["documented_net_movements"] is None
    assert r["projected_documented_net_movements"] is None
    assert r["projected_net_cash_flow"] == 15


@pytest.mark.parametrize("amount", [-1, float("nan"), float("inf")])
def test_invalid_amount_fails_closed(amount):
    r = documented_cash_projection([tx(amount)], [], NOW, 30)
    assert r["forecast_status"] == "invalid_amount"
    assert r["documented_net_movements"] is None


def test_fractional_yen_requires_review():
    r = documented_cash_projection([tx(12.5, "JPY")], [], NOW, 30)
    assert r["forecast_status"] == "invalid_amount"
    assert r["documented_net_movements"] is None


def test_invoice_duplicate_and_invalid_nature_excluded():
    r = documented_cash_projection([], [
        invoice(15, duplicate_fingerprint="same"),
        invoice(15, duplicate_fingerprint="same"),
        invoice(30, document_nature="refund"),
        invoice(40, duplicate_warning=True),
        invoice(10, paid_amount=5),
    ], NOW, 30)
    assert r["expected_incoming_receivables"] == 5


def test_fractional_invoice_parts_cannot_cancel_out():
    r = documented_cash_projection([], [invoice(12.5, "JPY", paid_amount=0.5)], NOW, 30)
    assert r["forecast_status"] == "invalid_amount"
    assert r["projected_net_cash_flow"] is None


def test_unknown_transaction_states_excluded():
    r = documented_cash_projection([
        tx(100, verification_status="unknown"),
        tx(100, accounting_status="unknown"),
        tx(5, verification_status="verified_connector", accounting_status="reconciled"),
    ], [], NOW, 30)
    assert r["documented_net_movements"] == 5

def test_aggregate_out_of_range_refuses_float_and_minor_values():
    r = documented_cash_projection([tx(6_000_000_000_000), tx(6_000_000_000_000)], [], NOW, 30)
    assert r["forecast_status"] == "amount_range_exceeded"
    assert r["documented_net_movements"] is None
    assert r["amounts_minor"] is None

def test_overdue_obligations_are_not_assumed_in_future_cash():
    r = documented_cash_projection([tx(100)], [
        invoice(30, due_date=NOW-timedelta(days=1)),
        invoice(25, kind="payable", due_date=NOW),
        invoice(10),
    ], NOW, 30)
    assert r["forecast_status"] == "partial_overdue_review"
    assert r["projected_net_cash_flow"] == 10
    assert r["overdue_or_due_now_excluded"] == 2
    assert r["amounts_minor"]["overdue_receivables_excluded"] == "3000"
    assert r["amounts_minor"]["overdue_payables_excluded"] == "2500"

def test_invalid_settlement_discards_other_evidence():
    r = documented_cash_projection([tx(100), tx(-1)], [invoice(20)], NOW, 30)
    assert r["forecast_status"] == "invalid_amount"
    assert r["currencies"] == []
    assert r["amounts_minor"] is None
    assert r["projected_net_cash_flow"] is None

def test_pending_settlement_is_not_a_cash_movement():
    r=documented_cash_projection([tx(100,status="pending"),tx(5)],[],NOW,30)
    assert r["documented_net_movements"]==5

def test_verified_credit_note_without_cash_proof_marks_net_partial():
    r=documented_cash_projection([tx(100),tx(80,kind="refund",verification_status="verified_connector",
        extra_data={"gross_refund_amount":100,"direction":"revenue_reversal"})],[],NOW,30)
    assert r["refund_review_excluded"]==1
    assert r["forecast_status"]=="partial_refund_or_invoice_review"

def test_rejected_duplicate_does_not_hide_valid_invoice():
    r=documented_cash_projection([], [invoice(25,duplicate_fingerprint="same"),
        invoice(25,status="rejected",duplicate_fingerprint="same")],NOW,30)
    assert r["expected_incoming_receivables"]==25

def test_unclassified_confirmed_invoice_is_reported_as_review_needed():
    r=documented_cash_projection([tx(100)],[invoice(document_nature="invoice")],NOW,30)
    assert r["unclassified_open_invoice_count"]==1
    assert r["forecast_status"]=="partial_refund_or_invoice_review"
