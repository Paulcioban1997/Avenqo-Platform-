from datetime import date, datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.app.services.finance_cash_forecast import OpeningBalance
from backend.app.services.finance_forecast_evidence import invoice_cash_scenario
from backend.app.services.finance_journal import JournalError


def invoice(company, **changes):
    fields = dict(company_id=company, id=uuid4(), duplicate_fingerprint=None,
                  duplicate_warning=False, is_confirmed=True, verification_status="approved",
                  accounting_status="posted", status="partial", invoice_type="receivable",
                  document_nature="customer_invoice", direction="revenue", company_role="issuer_supplier",
                  total_amount=100.01, paid_amount=40.00, currency="CAD",
                  due_date=datetime(2027, 1, 3, tzinfo=timezone.utc))
    fields.update(changes)
    return SimpleNamespace(**fields)


def test_projection_uses_exact_partial_balances_and_marks_bank_unverified():
    company = uuid4()
    opening = OpeningBalance(company, uuid4(), "CAD", date(2027, 1, 1), 10000)
    rows = [invoice(company), invoice(company, invoice_type="payable", document_nature="supplier_invoice",
                                     direction="expense", company_role="customer_buyer", total_amount=25, paid_amount=0)]
    result = invoice_cash_scenario(company_id=company, opening=opening, invoices=rows, horizon_days=3)
    assert result["ending_minor"] == "13501"
    assert result["included_count"] == 2
    assert result["bank_balance_verified"] is False
    assert result["is_prediction"] is False


def test_duplicate_unverified_and_invalid_evidence_are_excluded():
    company = uuid4()
    opening = OpeningBalance(company, uuid4(), "CAD", date(2027, 1, 1), 10000)
    rows = [invoice(company, duplicate_fingerprint="same"), invoice(company, duplicate_fingerprint="same"),
            invoice(company, is_confirmed=False), invoice(company, total_amount=1.001),
            invoice(company, currency="USD"), invoice(company, status="paid")]
    result = invoice_cash_scenario(company_id=company, opening=opening, invoices=rows, horizon_days=3)
    assert result["ending_minor"] == "10000"
    assert result["status"] == "partial"
    assert result["invoice_exclusions"] == {"duplicate_review": 2, "unverified": 1, "amount_review": 1, "not_open": 1}
    assert result["excluded"]["currency_mismatch"] == 1


def test_no_opening_and_no_cross_tenant_data():
    company = uuid4()
    assert invoice_cash_scenario(company_id=company, opening=None, invoices=[], horizon_days=30)["status"] == "opening_balance_missing"
    with pytest.raises(JournalError, match="tenant_scope_mismatch"):
        invoice_cash_scenario(company_id=company, opening=None, invoices=[invoice(uuid4())], horizon_days=30)

def test_scenario_uses_pln_minor_units_without_widening_posting_preview():
    from backend.app.services.finance_invoice_preview import exact_minor
    company=uuid4()
    result=invoice_cash_scenario(company_id=company,opening=OpeningBalance(company,uuid4(),"PLN",date(2027,1,1),10000),
        invoices=[invoice(company,currency="PLN")],horizon_days=3)
    assert result["ending_minor"]=="16001" and result["included_count"]==1
    with pytest.raises(JournalError,match="legacy_currency_minor_units_unverified"):
        exact_minor(100.01,"PLN")
