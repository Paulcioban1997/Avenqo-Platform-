from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.app.services.finance_invoice_preview import exact_minor, preview_invoice
from backend.app.services.finance_journal import JournalError


def fixture(**overrides):
    company, invoice, control, revenue, tax = [uuid4() for _ in range(5)]
    source = dict(id=invoice,company_id=company,invoice_number="INV-1",invoice_type="receivable",
                  document_nature="customer_invoice",direction="revenue",company_role="issuer_supplier",
                  is_confirmed=True,verification_status="approved",accounting_status="posted",status="unpaid",
                  duplicate_warning=False,currency="CAD",total_amount=115.00,tax_amount=15.00,subtotal_amount=100.00)
    source.update(overrides)
    return dict(company_id=company,invoice=SimpleNamespace(**source),accounting_day=date(2027,1,1),
                account_kinds={control:"asset",revenue:"revenue",tax:"liability"},control_account_id=control,
                operation_account_id=revenue,tax_account_id=tax)


def test_invoice_mapping_exact_balance_and_idempotent_preview():
    data=fixture()
    report=preview_invoice(**data)
    assert report["gross_minor"]=="11500" and report["tax_minor"]=="1500"
    assert [x["debit_minor"] for x in report["lines"]]==["11500","0","0"]
    assert [x["credit_minor"] for x in report["lines"]]==["0","10000","1500"]
    assert report["source_fingerprint"]==preview_invoice(**data)["source_fingerprint"]
    assert report["requires_human_approval"] and not report["cash_movement_created"]
    data["invoice"].invoice_number="INV-2"
    assert report["source_fingerprint"]!=preview_invoice(**data)["source_fingerprint"]
    assert report["suggested_idempotency_key"]==preview_invoice(**data)["suggested_idempotency_key"]


def test_payable_tax_mapped_without_assuming_recoverability():
    data=fixture(invoice_type="payable",document_nature="supplier_invoice",direction="expense",company_role="customer_buyer")
    data["account_kinds"]={data["control_account_id"]:"liability",data["operation_account_id"]:"expense",data["tax_account_id"]:"asset"}
    report=preview_invoice(**data)
    assert [x["credit_minor"] for x in report["lines"]]==["11500","0","0"]
    assert [x["debit_minor"] for x in report["lines"]]==["0","10000","1500"]
    assert not report["tax_recoverability_verified"]


def test_bad_evidence_and_mapping_fail_closed():
    for override,error in [
        ({"duplicate_warning":True},"invoice_requires_review"),
        ({"is_confirmed":False},"invoice_requires_review"),
        ({"document_nature":"receipt"},"invoice_nature_requires_review"),
        ({"direction":"expense"},"invoice_nature_requires_review"),
        ({"subtotal_amount":99.9},"invoice_subtotal_mismatch"),
        ({"total_amount":115.001},"legacy_amount_requires_review"),
    ]:
        with pytest.raises(JournalError,match=error):
            preview_invoice(**fixture(**override))
    data=fixture()
    data["company_id"]=uuid4()
    with pytest.raises(JournalError,match="invoice_not_found"):
        preview_invoice(**data)
    data=fixture()
    data["tax_account_id"]=None
    with pytest.raises(JournalError,match="invoice_tax_account_requires_review"):
        preview_invoice(**data)


def test_explicit_exponent_never_silently_rounds():
    assert exact_minor("1.25","CAD")==125
    assert exact_minor("100","JPY")==100
    assert exact_minor("1.125","KWD")==1125
    for value in ["NaN","Infinity","-1","1.001"]:
        with pytest.raises(JournalError):
            exact_minor(value,"CAD")
    with pytest.raises(JournalError,match="unverified"):
        exact_minor("10","ZZZ")
