"""Conservative projection of scoped cash evidence, not a bank balance."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.services.finance_currency_units import currency_minor_unit
from backend.app.services.finance_journal import MAX_MINOR


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def documented_cash_projection(
    transactions: list[AccountingTransaction],
    invoices: list[AccountingInvoice],
    now: datetime,
    horizon_days: int,
) -> dict[str, Any]:
    """Caller must supply only permitted tenant/source rows.

    Unverified accruals, future settlements and inferred recurring costs are
    excluded. No opening bank balance or FX rate is invented.
    """
    if not 1 <= horizon_days <= 365:
        raise ValueError("invalid_forecast_horizon")
    horizon = now + timedelta(days=horizon_days)
    # The ledger and open-invoice scopes are separate evidence sets. Repeated
    # invoice fingerprints or unresolved document classification must not
    # inflate the projected movement.
    fingerprints = Counter(i.duplicate_fingerprint for i in invoices if i.duplicate_fingerprint and i.status != "rejected")
    open_invoices = [
        i for i in invoices
        if i.is_confirmed and i.status in {"unpaid", "overdue", "partial"}
        and i.verification_status in {"confirmed", "approved", "verified_connector"}
        and i.accounting_status in {"posted", "reconciled"}
        and ((i.invoice_type == "receivable" and i.document_nature == "customer_invoice"
              and i.direction in {None, "revenue"})
             or (i.invoice_type == "payable" and i.document_nature == "supplier_invoice"
                 and i.direction in {None, "expense"}))
        and i.company_role not in {"unknown", "ambiguous", "internal_transfer"}
        and not i.duplicate_warning
        and (not i.duplicate_fingerprint or fingerprints[i.duplicate_fingerprint] == 1)
        and i.due_date is not None and _aware(i.due_date) <= horizon
        and i.issue_date is not None and _aware(i.issue_date) <= now
    ]
    classified_ids = {id(i) for i in open_invoices}
    unclassified_open = sum(
        1 for i in invoices
        if id(i) not in classified_ids and i.is_confirmed
        and i.invoice_type in {"receivable", "payable"}
        and i.status in {"unpaid", "overdue", "partial"}
        and i.verification_status in {"confirmed", "approved", "verified_connector"}
        and i.accounting_status in {"posted", "reconciled"}
        and i.due_date is not None and _aware(i.due_date) <= horizon
        and i.issue_date is not None and _aware(i.issue_date) <= now
        and (i.document_nature not in {"customer_invoice", "supplier_invoice"}
             or i.company_role in {"unknown", "ambiguous", "internal_transfer"}
             or (i.invoice_type == "receivable" and (i.document_nature != "customer_invoice" or i.direction not in {None, "revenue"}))
             or (i.invoice_type == "payable" and (i.document_nature != "supplier_invoice" or i.direction not in {None, "expense"})))
    )
    refunds_review = 0
    movements: list[tuple[str, Decimal]] = []
    due: list[tuple[str, str, Decimal]] = []
    invoice_components: list[Decimal] = []
    overdue: list[tuple[str, str, Decimal]] = []
    try:
        for t in transactions:
            if (not t.is_confirmed or t.status not in {"confirmed", "reconciled"}
                    or t.verification_status not in {"confirmed", "approved", "verified_connector"}
                    or t.accounting_status not in {"posted", "reconciled"}
                    or _aware(t.transaction_date) > now):
                continue
            extra = t.extra_data or {}
            if extra.get("uncollected_receivable") or extra.get("unpaid_payable"):
                continue
            kind = (t.entry_kind or "").lower()
            # Only explicit settlements; ambiguous reversals and transfers
            # require reconciliation before inclusion.
            if kind == "payment_collected":
                sign = 1
            elif kind == "payment_disbursed":
                sign = -1
            elif kind == "refund":
                # Connector credit notes alone do not prove a cash settlement.
                # Where no explicit disbursement evidence exists, mark the
                # aggregate incomplete rather than silently overstate it.
                refunds_review += 1
                continue
            else:
                continue
            amount = Decimal(str(t.amount))
            if not amount.is_finite() or amount < 0:
                raise ValueError("invalid_forecast_amount")
            movements.append((t.currency, amount * sign))
        for i in open_invoices:
            total, paid = Decimal(str(i.total_amount)), Decimal(str(i.paid_amount))
            if (not total.is_finite() or not paid.is_finite()
                    or total <= 0 or paid < 0 or paid >= total):
                raise ValueError("invalid_forecast_amount")
            invoice_components.extend((total, paid))
            target = overdue if _aware(i.due_date) <= now else due
            target.append((i.currency, i.invoice_type, total - paid))
    except (InvalidOperation, ValueError):
        movements, due, overdue = [], [], []
        invoice_components = []
        invalid = True
    else:
        invalid = False
    currencies = sorted({c for c, _ in movements} | {c for c, _, _ in due} | {c for c, _, _ in overdue})
    status = "invalid_amount" if invalid else (
        "mixed_currency" if len(currencies) > 1 else (
            "insufficient_evidence" if not currencies else "documented_movements"
        )
    )
    result: dict[str, Any] = {
        "data_type": "forecast", "is_projection": True, "confidence": "AI_ESTIMATED",
        "calculation_method": "deterministic_documented_cash_movements", "is_prediction": False,
        "amounts_minor": None, "minor_unit": None,
        "overdue_or_due_now_excluded": len(overdue),
        "refund_review_excluded": refunds_review,
        "unclassified_open_invoice_count": unclassified_open,
        "disclaimer": "Documented movements and scheduled invoices only; no verified opening or bank balance.",
        "horizon_days": horizon_days, "forecast_status": status,
        "currency": None, "currencies": currencies,
        "current_confirmed_balance": None, "projected_final_balance": None,
        "documented_net_movements": None, "projected_documented_net_movements": None,
        "expected_incoming_receivables": None, "expected_outgoing_payables": None,
        "estimated_recurring_burn": None, "projected_net_cash_flow": None,
        "risk_assessment": "not_assessed_without_verified_opening_balance",
        "unconfirmed_proposals_excluded_count": sum(
            1 for i in invoices if not i.is_confirmed and i.status != "rejected"
        ),
    }
    if status != "documented_movements":
        return result
    currency = currencies[0]
    try:
        exponent = currency_minor_unit(currency)
        quantum = Decimal(1).scaleb(-exponent)
    except ValueError:
        result["forecast_status"] = "unverified_currency"
        return result
    net = sum((amount for _, amount in movements), Decimal(0))
    incoming = sum((amount for _, kind, amount in due if kind == "receivable"), Decimal(0))
    outgoing = sum((amount for _, kind, amount in due if kind == "payable"), Decimal(0))
    overdue_in = sum((amount for _, kind, amount in overdue if kind == "receivable"), Decimal(0))
    overdue_out = sum((amount for _, kind, amount in overdue if kind == "payable"), Decimal(0))

    # Never silently reinterpret an amount which cannot be represented in the
    # source currency. No FX, no rounding of ambiguous legacy evidence.
    try:
        if any(amount != amount.quantize(quantum) for _, amount in movements) or any(
            amount != amount.quantize(quantum) for amount in invoice_components
        ):
            result["forecast_status"] = "invalid_amount"
            return result
    except InvalidOperation:
        result["forecast_status"] = "invalid_amount"
        return result

    # Cap individual and aggregate amounts to the journal's verified numeric
    # domain; otherwise legacy float serialization could obscure overflow.
    bounded = [amount for _, amount in movements] + invoice_components + [
        net, incoming, outgoing, net + incoming - outgoing, incoming - outgoing, overdue_in, overdue_out,
    ]
    if any(abs(amount.scaleb(exponent)) > MAX_MINOR for amount in bounded):
        result["forecast_status"] = "amount_range_exceeded"
        return result

    def money(amount: Decimal) -> float:
        return float(amount.quantize(quantum, rounding=ROUND_HALF_UP))

    result.update(
        currency=currency, minor_unit=exponent,
        forecast_status="partial_refund_or_invoice_review" if refunds_review or unclassified_open else "partial_overdue_review" if overdue else status,
        amounts_minor={
            "documented_net_movements": str(int(net.scaleb(exponent))) if movements else None,
            "projected_documented_net_movements": str(int((net + incoming - outgoing).scaleb(exponent))) if movements else None,
            "expected_incoming_receivables": str(int(incoming.scaleb(exponent))),
            "expected_outgoing_payables": str(int(outgoing.scaleb(exponent))),
            "projected_net_cash_flow": str(int((incoming - outgoing).scaleb(exponent))),
            "overdue_receivables_excluded": str(int(overdue_in.scaleb(exponent))),
            "overdue_payables_excluded": str(int(overdue_out.scaleb(exponent))),
        },
        documented_net_movements=money(net) if movements else None,
        projected_documented_net_movements=money(net + incoming - outgoing) if movements else None,
        expected_incoming_receivables=money(incoming),
        expected_outgoing_payables=money(outgoing),
        projected_net_cash_flow=money(incoming - outgoing),
    )
    return result
