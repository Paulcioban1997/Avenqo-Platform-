"""Generic POS CSV / Excel / JSON importer with strict PCI hygiene & minor-unit precision."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
import json
from typing import Any

from backend.app.connectors.pos.base import (
    NormalizedPosOrder,
    NormalizedPosPayment,
    sanitize_pci_dict,
)

ZERO_DECIMAL_CURRENCIES = frozenset({
    "BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA",
    "PYG", "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF",
})


def _to_minor(val: Any, currency: str) -> int:
    if val is None or str(val).strip() == "":
        return 0
    try:
        dec = Decimal(str(val).strip().replace(",", "."))
    except InvalidOperation:
        return 0
    mult = Decimal(1) if currency.upper() in ZERO_DECIMAL_CURRENCIES else Decimal(100)
    return int((dec * mult).quantize(Decimal("1")))


def _parse_dt(val: Any) -> datetime:
    if not val:
        return datetime.now(timezone.utc)
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    s = str(val).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc)


def parse_pos_rows(rows: list[dict[str, Any]]) -> tuple[list[NormalizedPosOrder], list[NormalizedPosPayment]]:
    """Normalize CSV/Excel/JSON POS transaction rows into PCI-safe orders & payments."""
    orders: list[NormalizedPosOrder] = []
    payments: list[NormalizedPosPayment] = []
    for idx, raw in enumerate(rows):
        clean = sanitize_pci_dict({str(k).strip().lower(): v for k, v in raw.items() if k is not None})
        ext_order_id = str(clean.get("external_order_id") or clean.get("order_id") or clean.get("id") or f"row-{idx+1}").strip()
        currency = str(clean.get("currency") or "CAD").upper()[:3]
        gross = int(clean["gross_sales_minor"]) if clean.get("gross_sales_minor") is not None else _to_minor(clean.get("gross_sales") or clean.get("subtotal") or clean.get("amount"), currency)
        discount = int(clean["discount_minor"]) if clean.get("discount_minor") is not None else _to_minor(clean.get("discount"), currency)
        tax = int(clean["tax_minor"]) if clean.get("tax_minor") is not None else _to_minor(clean.get("tax"), currency)
        tip = int(clean["tip_minor"]) if clean.get("tip_minor") is not None else _to_minor(clean.get("tip"), currency)
        refunded = int(clean["refunded_minor"]) if clean.get("refunded_minor") is not None else _to_minor(clean.get("refunded") or clean.get("refund"), currency)
        total = int(clean["total_minor"]) if clean.get("total_minor") is not None else (max(gross - discount, 0) + tax + tip)
        ing_cost = (
            int(clean["ingredient_cost_minor"])
            if clean.get("ingredient_cost_minor") is not None
            else (_to_minor(clean.get("ingredient_cost"), currency) if clean.get("ingredient_cost") not in (None, "") else None)
        )
        occurred = _parse_dt(clean.get("occurred_at") or clean.get("created_at") or clean.get("date"))
        raw_items = clean.get("items")
        items: list[dict[str, Any]] = []
        if isinstance(raw_items, list):
            items = [sanitize_pci_dict(i) for i in raw_items if isinstance(i, dict)]
        elif clean.get("item_name"):
            items = [{
                "name": str(clean["item_name"]),
                "quantity": float(clean.get("quantity") or 1),
                "total_minor": gross,
            }]
        order = NormalizedPosOrder(
            external_order_id=ext_order_id,
            external_location_id=str(clean.get("external_location_id") or clean.get("location_id") or "") or None,
            currency=currency,
            gross_sales_minor=gross,
            discount_minor=discount,
            tax_minor=tax,
            tip_minor=tip,
            refunded_minor=refunded,
            total_minor=total,
            occurred_at=occurred,
            timezone=str(clean.get("timezone") or "UTC"),
            order_state=str(clean.get("status") or clean.get("order_state") or ("refunded" if refunded > 0 and refunded >= gross else "completed")).lower(),
            channel=str(clean.get("channel") or "pos").lower(),
            table_label=str(clean.get("table_label") or clean.get("table") or "") or None,
            register_id=str(clean.get("register_id") or clean.get("register") or "") or None,
            external_staff_id=str(clean.get("external_staff_id") or clean.get("staff_id") or "") or None,
            customer_name=str(clean.get("customer_name") or "") or None,
            ingredient_cost_minor=ing_cost,
            items=items,
            taxes=[{"name": "Tax", "amount_minor": tax}] if tax else [],
        )
        orders.append(order)
        ext_pay_id = str(clean.get("external_payment_id") or clean.get("payment_id") or f"pay-{ext_order_id}")
        payments.append(
            NormalizedPosPayment(
                external_payment_id=ext_pay_id,
                external_order_id=ext_order_id,
                currency=currency,
                amount_minor=max(total - refunded, 0) if refunded < total else total,
                tip_minor=tip,
                provider_fee_minor=int(clean["provider_fee_minor"]) if clean.get("provider_fee_minor") is not None else None,
                payment_type=str(clean.get("payment_type") or "card").lower(),
                entry_kind="refund" if str(clean.get("entry_kind") or "").lower() == "refund" else "payment",
                status="completed",
                card_brand=str(clean.get("card_brand") or "") or None,
                card_last4=str(clean.get("card_last4") or "")[:4] or None,
                payout_reference=str(clean.get("payout_reference") or "") or None,
                paid_at=occurred,
            )
        )
    return orders, payments


def parse_pos_upload(filename: str, content: bytes) -> tuple[list[NormalizedPosOrder], list[NormalizedPosPayment]]:
    lower = filename.lower()
    if lower.endswith(".json"):
        parsed = json.loads(content.decode("utf-8-sig"))
        rows = parsed if isinstance(parsed, list) else parsed.get("orders", parsed.get("transactions", []))
        return parse_pos_rows([r for r in rows if isinstance(r, dict)])
    if lower.endswith(".csv"):
        reader = csv.DictReader(StringIO(content.decode("utf-8-sig")))
        return parse_pos_rows(list(reader))
    if lower.endswith((".xlsx", ".xls")):
        import openpyxl

        wb = openpyxl.load_workbook(BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        if ws is None:
            wb.close()
            raise ValueError("Excel workbook has no active sheet")
        it = ws.iter_rows(values_only=True)
        headers = [str(h or "").strip() for h in next(it, ())]
        rows = [dict(zip(headers, r)) for r in it if any(c is not None for c in r)]
        wb.close()
        return parse_pos_rows(rows)
    raise ValueError("Unsupported POS file format (use .csv, .xlsx, or .json)")
