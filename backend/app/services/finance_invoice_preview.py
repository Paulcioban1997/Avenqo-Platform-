"""Conservative pre-posting mapping of confirmed existing invoices.

The output is a proposal, not a post or an assertion that an invoice was paid.
Legacy floating values must exactly represent integer minor units. Never round
an ambiguous legacy amount or infer tax recoverability from its description.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
from typing import Any
from uuid import UUID

from backend.app.services.finance_journal import MAX_MINOR, JournalError

# Explicitly supported conversion scope for this first legacy bridge. Other
# currencies are rejected, not silently interpreted as two-decimal amounts.
MINOR_EXPONENT = {"CAD": 2, "USD": 2, "EUR": 2, "GBP": 2, "TRY": 2, "RON": 2,
                  "AUD": 2, "CHF": 2, "CNY": 2, "MXN": 2, "JPY": 0, "KRW": 0,
                  "VND": 0, "KWD": 3, "BHD": 3, "JOD": 3}


def exact_minor(value: Any, currency: str) -> int:
    exponent = MINOR_EXPONENT.get(currency)
    if exponent is None:
        raise JournalError("legacy_currency_minor_units_unverified")
    if value is None or isinstance(value, bool):
        raise JournalError("legacy_amount_missing")
    try:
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


def preview_invoice(*, company_id: UUID, invoice: Any, accounting_day: date,
                    account_kinds: dict[UUID, str], control_account_id: UUID,
                    operation_account_id: UUID, tax_account_id: UUID | None) -> dict:
    if invoice.company_id != company_id:
        raise JournalError("invoice_not_found")
    if (not invoice.is_confirmed or invoice.verification_status not in {"confirmed","approved","verified_connector"}
            or invoice.accounting_status not in {"posted","reconciled"}
            or invoice.status not in {"paid","unpaid","overdue","partial"} or invoice.duplicate_warning):
        raise JournalError("invoice_requires_review")
    invoice_type = invoice.invoice_type
    expected = {"receivable":("customer_invoice","revenue","asset",{"revenue"},"liability"),
                "payable":("supplier_invoice","expense","liability",{"expense","asset"},"asset")}.get(invoice_type)
    if expected is None:
        raise JournalError("invoice_nature_requires_review")
    nature, direction, control_kind, operation_kinds, tax_kind = expected
    if invoice.document_nature != nature or invoice.direction not in {None,direction} or invoice.company_role in {"ambiguous","unknown","internal_transfer"}:
        raise JournalError("invoice_nature_requires_review")
    currency = invoice.currency
    gross = exact_minor(invoice.total_amount,currency)
    tax = exact_minor(invoice.tax_amount,currency)
    if gross <= 0 or tax >= gross:
        raise JournalError("invoice_total_or_tax_invalid")
    net = gross-tax
    if invoice.subtotal_amount is not None and exact_minor(invoice.subtotal_amount,currency) != net:
        raise JournalError("invoice_subtotal_mismatch")
    if account_kinds.get(control_account_id) != control_kind or account_kinds.get(operation_account_id) not in operation_kinds:
        raise JournalError("invoice_account_mapping_invalid")
    ids = [control_account_id,operation_account_id] + ([tax_account_id] if tax_account_id else [])
    if len(set(ids)) != len(ids):
        raise JournalError("invoice_accounts_must_be_distinct")
    if tax and (tax_account_id is None or account_kinds.get(tax_account_id) != tax_kind):
        raise JournalError("invoice_tax_account_requires_review")
    if not tax and tax_account_id is not None:
        raise JournalError("invoice_tax_account_not_needed")
    debit_control = invoice_type == "receivable"
    sides = [(control_account_id,gross,debit_control),(operation_account_id,net,not debit_control)]
    if tax and tax_account_id is not None:
        sides.append((tax_account_id,tax,not debit_control))
    lines = [{"account_id":str(uid),"debit_minor":str(amount if debit else 0),
              "credit_minor":str(0 if debit else amount)} for uid,amount,debit in sides]
    payload = {"source_type":"existing_accounting_invoice","source_id":str(invoice.id),
               "invoice_type":invoice_type,"currency":currency,"accounting_day":accounting_day.isoformat(),
               "invoice_number":invoice.invoice_number,"gross_minor":str(gross),"net_minor":str(net),"tax_minor":str(tax),
               "lines":lines}
    fingerprint=sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
    return {**payload,"source_fingerprint":fingerprint,"suggested_idempotency_key":"legacy-invoice:"+str(invoice.id),
            "posting_status":"proposal_only","requires_human_approval":True,
            "cash_movement_created":False,"tax_recoverability_verified":False}
