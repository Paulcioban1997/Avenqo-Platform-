"""Pure White-Label Commercial Invoice & Payment Slip PDF Generator (Phase 5B).

STRICT WHITE-LABEL & SECURITY GUARANTEES:
- NEVER imports contract_pdf_generator.py or any platform branding.
- ZERO mention of the platform name, ZERO platform logo, ZERO watermark.
- ZERO hardcoded merchant name, city, address, currency, tax rate, or payment method.
- Exact Decimal minor-unit arithmetic for every monetary figure.
- Supports 4 document kinds:
    * invoice_client
    * invoice_merchant
    * payment_slip_client
    * payment_slip_merchant
- Supports 3 formats:
    * thermal_58mm (58 mm roll)
    * thermal_80mm (80 mm roll)
    * a4 (standard full-page commercial invoice)
"""

from __future__ import annotations

import base64
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from typing import Any

from reportlab.graphics.barcode import code128
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ZERO_DECIMAL_CURRENCIES = frozenset({"JPY", "KRW", "VND", "CLP", "ISK"})


def format_minor(amount_minor: int, currency: str) -> str:
    cur = (currency or "").strip().upper()
    if cur in ZERO_DECIMAL_CURRENCIES:
        val = Decimal(amount_minor)
        return f"{val:.0f} {cur}"
    val = (Decimal(amount_minor) / Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{val:.2f} {cur}".replace(".", ",")


def _decode_logo_image(data_url: str | None) -> ImageReader | None:
    if not data_url or not data_url.startswith("data:image/"):
        return None
    if ";base64," not in data_url:
        return None
    try:
        _, b64 = data_url.split(";base64,", 1)
        raw = base64.b64decode(b64, validate=False)
        if not raw or len(raw) > 2_500_000:
            return None
        return ImageReader(BytesIO(raw))
    except Exception:
        return None


def _draw_hr(c: canvas.Canvas, x1: float, x2: float, y: float, dashed: bool = True) -> None:
    c.saveState()
    c.setStrokeColor(colors.HexColor("#94a3b8"))
    c.setLineWidth(0.5)
    if dashed:
        c.setDash(2, 2)
    c.line(x1, y, x2, y)
    c.restoreState()


def _render_thermal(
    *,
    sale: dict[str, Any],
    payment: dict[str, Any] | None,
    document_kind: str,
    width_mm: float,
) -> bytes:
    buf = BytesIO()
    width = width_mm * mm
    margin = (3.5 if width_mm <= 60 else 5.0) * mm
    items: list[dict[str, Any]] = list(sale.get("items") or [])
    taxes: list[dict[str, Any]] = list(sale.get("taxes") or [])
    payments: list[dict[str, Any]] = list(sale.get("payments") or [])
    identity: dict[str, Any] = dict(sale.get("company_identity_snapshot") or {})

    # Estimate dynamic roll height so nothing ever clips
    est_lines = 18 + len(items) * 2 + len(taxes) + len(payments) * 2
    if identity.get("logo_data_url"):
        est_lines += 5
    height = max(135.0, est_lines * 4.7) * mm
    c = canvas.Canvas(buf, pagesize=(width, height))
    c.setTitle(f"{sale.get('invoice_number', '')} - {document_kind}")
    c.setAuthor(str(identity.get("trade_name") or identity.get("legal_name") or ""))
    c.setCreator(str(identity.get("trade_name") or identity.get("legal_name") or ""))

    y = height - margin - 2 * mm
    cx = width / 2
    font_sm = 6.2 if width_mm <= 60 else 7.4
    font_md = 7.4 if width_mm <= 60 else 8.8
    font_lg = 8.8 if width_mm <= 60 else 10.6

    # Optional company logo
    logo = _decode_logo_image(identity.get("logo_data_url"))
    if logo is not None:
        logo_w = min(22 * mm, width - 2 * margin)
        logo_h = 11 * mm
        c.drawImage(logo, cx - logo_w / 2, y - logo_h, width=logo_w, height=logo_h, preserveAspectRatio=True, mask="auto")
        y -= logo_h + 3 * mm

    # Merchant identity (100% dynamic from snapshot)
    display_name = str(identity.get("trade_name") or identity.get("legal_name") or "").strip()
    if display_name:
        c.setFont("Helvetica-Bold", font_lg)
        c.setFillColor(colors.black)
        c.drawCentredString(cx, y, display_name[:40])
        y -= 4.2 * mm

    addr_parts = [p for p in [identity.get("address_street"), identity.get("city"), identity.get("province_state"), identity.get("postal_code"), identity.get("country")] if p]
    if addr_parts:
        c.setFont("Helvetica", font_sm)
        line1 = ", ".join(str(p) for p in addr_parts[:2])
        c.drawCentredString(cx, y, line1[:52])
        y -= 3.2 * mm
        if len(addr_parts) > 2:
            line2 = ", ".join(str(p) for p in addr_parts[2:])
            c.drawCentredString(cx, y, line2[:52])
            y -= 3.2 * mm

    if identity.get("phone"):
        c.setFont("Helvetica", font_sm)
        c.drawCentredString(cx, y, str(identity["phone"])[:40])
        y -= 3.2 * mm

    for tax_label, tax_val in (identity.get("tax_numbers") or {}).items():
        if tax_val:
            c.setFont("Helvetica", font_sm - 0.3)
            c.drawCentredString(cx, y, f"{tax_label}: {tax_val}"[:52])
            y -= 3.0 * mm

    y -= 1.0 * mm
    _draw_hr(c, margin, width - margin, y)
    y -= 4.0 * mm

    titles = {
        "invoice_client": ("FACTURE", "COPIE CLIENT"),
        "invoice_merchant": ("FACTURE", "COPIE DÉTAILLANT"),
        "payment_slip_client": ("RELEVÉ DE TRANSACTION", "COPIE CLIENT"),
        "payment_slip_merchant": ("RELEVÉ DE TRANSACTION", "COPIE DÉTAILLANT"),
        "order_summary": ("RÉCAPITULATIF DE COMMANDE", "IMPORTÉE — NON FISCALE"),
    }
    main_title, copy_label = titles.get(document_kind, ("DOCUMENT", "COPIE"))
    c.setFont("Helvetica-Bold", font_md)
    c.drawCentredString(cx, y, main_title)
    y -= 3.5 * mm
    c.setFont("Helvetica", font_sm)
    c.drawCentredString(cx, y, copy_label)
    y -= 3.5 * mm
    _draw_hr(c, margin, width - margin, y)
    y -= 4.0 * mm

    currency = str(sale.get("currency") or "")
    occurred = str(sale.get("occurred_at") or "")[:16].replace("T", " ")

    if document_kind.startswith("payment_slip_") and payment is not None:
        method_label = str(payment.get("method") or "").upper()
        c.setFont("Helvetica-Bold", font_md)
        c.drawCentredString(cx, y, method_label)
        y -= 4.5 * mm
        c.setFont("Helvetica", font_sm)
        c.drawString(margin, y, "Montant")
        c.drawRightString(width - margin, y, format_minor(int(payment["amount_minor"]), str(payment.get("currency") or currency)))
        y -= 4.0 * mm
        status_label = str(payment.get("payment_status") or "").upper()
        if status_label == "RECEIVED":
            status_label = "APPROUVÉ / REÇU"
        elif status_label == "BANK_SETTLED":
            status_label = "ENCAISSÉ BANQUE"
        elif status_label == "REFUNDED":
            status_label = "REMBOURSÉ"
        c.setFont("Helvetica-Bold", font_md)
        c.drawCentredString(cx, y, status_label)
        y -= 4.2 * mm
        c.setFont("Helvetica", font_sm)
        if payment.get("card_last4"):
            c.drawCentredString(cx, y, f"•••• {payment['card_last4']}")
            y -= 3.4 * mm
        if payment.get("auth_code"):
            c.drawString(margin, y, f"Autor.: {payment['auth_code']}")
            y -= 3.2 * mm
        if payment.get("terminal_ref"):
            c.drawString(margin, y, f"Term.: {payment['terminal_ref']}")
            y -= 3.2 * mm
        c.drawString(margin, y, f"Réf.: {sale.get('invoice_number', '')}")
        y -= 3.2 * mm
        c.drawString(margin, y, occurred)
        y -= 4.2 * mm
    else:
        c.setFont("Helvetica", font_sm)
        c.drawString(margin, y, str(sale.get("invoice_number") or ""))
        c.drawRightString(width - margin, y, occurred)
        y -= 4.0 * mm
        for item in items:
            qty = item.get("quantity", 1)
            desc = str(item.get("name") or item.get("description") or "")[:30]
            line_total = int(item.get("total_minor", 0))
            c.setFont("Helvetica", font_sm)
            c.drawString(margin, y, f"{desc} × {qty}")
            c.drawRightString(width - margin, y, format_minor(line_total, currency))
            y -= 3.6 * mm
        _draw_hr(c, margin, width - margin, y)
        y -= 3.8 * mm

        def _row(lbl: str, amt: int, bold: bool = False, payment_currency: str | None = None) -> None:
            nonlocal y
            c.setFont("Helvetica-Bold" if bold else "Helvetica", font_md if bold else font_sm)
            c.drawString(margin, y, lbl)
            c.drawRightString(width - margin, y, format_minor(amt, payment_currency or currency))
            y -= (4.3 if bold else 3.4) * mm

        _row("Sous-total", int(sale.get("subtotal_minor", 0)))
        if int(sale.get("discount_minor", 0)):
            _row("Remise", -int(sale["discount_minor"]))
        if int(sale.get("shipping_minor", 0)):
            _row("Livraison", int(sale["shipping_minor"]))
        for tax in taxes:
            _row(str(tax.get("name") or "Taxe"), int(tax.get("amount_minor", 0)))
        if not taxes:
            _row("Taxes", int(sale.get("tax_total_minor", 0)))
        if int(sale.get("tip_minor", 0)):
            _row("Pourboire", int(sale["tip_minor"]))
        _draw_hr(c, margin, width - margin, y, dashed=False)
        y -= 4.0 * mm
        _row("TOTAL", int(sale.get("total_minor", 0)), bold=True)
        if int(sale.get("refunded_minor", 0)):
            _row("Remboursé", -int(sale["refunded_minor"]))

        if payments:
            y -= 1.0 * mm
            for pay in payments:
                p_label = str(pay.get("method") or "").capitalize()
                if pay.get("card_last4"):
                    p_label = f"{p_label} ••••{pay['card_last4']}"
                _row(p_label, int(pay.get("amount_minor", 0)), payment_currency=str(pay.get("currency") or currency))

        if document_kind == "invoice_merchant":
            y -= 1.2 * mm
            c.setFont("Helvetica", font_sm - 0.3)
            if sale.get("cashier_register"):
                c.drawString(margin, y, str(sale["cashier_register"]))
                y -= 3.0 * mm
            if sale.get("establishment_name"):
                c.drawString(margin, y, str(sale["establishment_name"]))
                y -= 3.0 * mm
            c.drawString(margin, y, f"Réf.: {sale.get('external_sale_id', '')}"[:46])
            y -= 3.4 * mm

    thank_you = str(identity.get("thank_you_message") or "").strip()
    if thank_you and document_kind == "invoice_client":
        y -= 1.5 * mm
        c.setFont("Helvetica-Oblique", font_sm)
        c.drawCentredString(cx, y, thank_you[:52])
        y -= 3.8 * mm

    terms = str(identity.get("terms") or "").strip()
    if terms and document_kind.startswith("invoice_"):
        c.setFont("Helvetica", font_sm - 0.5)
        c.drawCentredString(cx, y, terms[:56])
        y -= 3.4 * mm

    # Code128 barcode for fast scanner lookup
    code_val = str(sale.get("invoice_number") or sale.get("external_sale_id") or "").strip()
    if code_val:
        try:
            bc = code128.Code128(code_val[:24], barHeight=8.5 * mm, barWidth=0.22 * mm if width_mm <= 60 else 0.28 * mm)
            bc_x = max(margin, cx - bc.width / 2)
            bc.drawOn(c, bc_x, max(margin, y - 9.5 * mm))
        except Exception:
            pass

    c.showPage()
    c.save()
    return buf.getvalue()


def _render_a4(*, sale: dict[str, Any], payment: dict[str, Any] | None, document_kind: str, pagesize: Any = A4) -> bytes:
    buf = BytesIO()
    width, height = pagesize
    margin = 18 * mm
    identity: dict[str, Any] = dict(sale.get("company_identity_snapshot") or {})
    currency = str(sale.get("currency") or "")
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"{sale.get('invoice_number', '')} - {document_kind}")
    c.setAuthor(str(identity.get("trade_name") or identity.get("legal_name") or ""))
    c.setCreator(str(identity.get("trade_name") or identity.get("legal_name") or ""))

    y = height - margin
    logo = _decode_logo_image(identity.get("logo_data_url"))
    if logo is not None:
        c.drawImage(logo, margin, y - 16 * mm, width=40 * mm, height=16 * mm, preserveAspectRatio=True, mask="auto")
    display_name = str(identity.get("trade_name") or identity.get("legal_name") or "").strip()
    c.setFont("Helvetica-Bold", 16)
    c.setFillColor(colors.HexColor("#0f172a"))
    c.drawRightString(width - margin, y - 4 * mm, display_name)

    copy_titles = {
        "invoice_client": "FACTURE — COPIE CLIENT",
        "invoice_merchant": "FACTURE — COPIE DÉTAILLANT",
        "payment_slip_client": "RELEVÉ DE TRANSACTION — COPIE CLIENT",
        "payment_slip_merchant": "RELEVÉ DE TRANSACTION — COPIE DÉTAILLANT",
        "order_summary": "RÉCAPITULATIF DE COMMANDE IMPORTÉE",
    }
    c.setFont("Helvetica-Bold", 10)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawRightString(width - margin, y - 11 * mm, copy_titles.get(document_kind, "DOCUMENT"))
    if document_kind == "order_summary":
        c.setFont("Helvetica-Oblique", 7.8)
        c.setFillColor(colors.HexColor("#b45309"))
        c.drawRightString(width - margin, y - 16 * mm, "Ne constitue pas une facture fiscale ni une preuve de paiement.")

    y -= 24 * mm
    addr_lines = [p for p in [identity.get("address_street"), ", ".join(x for x in [identity.get("city"), identity.get("province_state"), identity.get("postal_code")] if x), identity.get("country"), identity.get("phone"), identity.get("email")] if p]
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.HexColor("#334155"))
    for line in addr_lines:
        c.drawString(margin, y, str(line))
        y -= 4.2 * mm
    for tax_label, tax_val in (identity.get("tax_numbers") or {}).items():
        if tax_val:
            c.drawString(margin, y, f"{tax_label} : {tax_val}")
            y -= 4.2 * mm

    y -= 4 * mm
    _draw_hr(c, margin, width - margin, y, dashed=False)
    y -= 8 * mm

    c.setFont("Helvetica-Bold", 10)
    c.drawString(margin, y, f"N° : {sale.get('invoice_number', '')}")
    c.drawRightString(width - margin, y, f"Date : {str(sale.get('occurred_at') or '')[:16].replace('T', ' ')}")
    y -= 6 * mm
    if sale.get("customer_name"):
        c.setFont("Helvetica", 9)
        c.drawString(margin, y, f"Client : {sale['customer_name']}")
        y -= 5 * mm
    if sale.get("establishment_name"):
        c.setFont("Helvetica", 9)
        c.drawString(margin, y, f"Établissement : {sale['establishment_name']}")
        y -= 6 * mm

    if document_kind.startswith("payment_slip_") and payment is not None:
        y -= 4 * mm
        c.setFont("Helvetica-Bold", 12)
        c.drawString(margin, y, f"Paiement : {str(payment.get('method') or '').upper()}")
        c.drawRightString(width - margin, y, format_minor(int(payment["amount_minor"]), str(payment.get("currency") or currency)))
        y -= 7 * mm
        c.setFont("Helvetica", 10)
        c.drawString(margin, y, f"Statut : {payment.get('payment_status')}")
        if payment.get("card_last4"):
            c.drawRightString(width - margin, y, f"Carte : •••• {payment['card_last4']}")
        y -= 6 * mm
        if payment.get("auth_code"):
            c.drawString(margin, y, f"Code d'autorisation : {payment['auth_code']}")
            y -= 6 * mm
    else:
        c.setFillColor(colors.HexColor("#f1f5f9"))
        c.rect(margin, y - 6 * mm, width - 2 * margin, 7 * mm, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0f172a"))
        c.setFont("Helvetica-Bold", 9)
        c.drawString(margin + 2 * mm, y - 4 * mm, "Description")
        c.drawRightString(width - margin - 35 * mm, y - 4 * mm, "Qté")
        c.drawRightString(width - margin - 2 * mm, y - 4 * mm, "Total")
        y -= 10 * mm
        for item in list(sale.get("items") or []):
            c.setFont("Helvetica", 9)
            c.drawString(margin + 2 * mm, y, str(item.get("name") or item.get("description") or "")[:65])
            c.drawRightString(width - margin - 35 * mm, y, str(item.get("quantity", 1)))
            c.drawRightString(width - margin - 2 * mm, y, format_minor(int(item.get("total_minor", 0)), currency))
            y -= 5.8 * mm
        y -= 3 * mm
        _draw_hr(c, margin, width - margin, y, dashed=False)
        y -= 7 * mm

        tx_x = width - margin - 60 * mm

        def _tot_row(lbl: str, val: int, bold: bool = False) -> None:
            nonlocal y
            c.setFont("Helvetica-Bold" if bold else "Helvetica", 11 if bold else 9.5)
            c.drawString(tx_x, y, lbl)
            c.drawRightString(width - margin, y, format_minor(val, currency))
            y -= (6.5 if bold else 5.0) * mm

        _tot_row("Sous-total", int(sale.get("subtotal_minor", 0)))
        if int(sale.get("discount_minor", 0)):
            _tot_row("Remise", -int(sale["discount_minor"]))
        if int(sale.get("shipping_minor", 0)):
            _tot_row("Livraison", int(sale["shipping_minor"]))
        for tax in list(sale.get("taxes") or []):
            _tot_row(str(tax.get("name") or "Taxe"), int(tax.get("amount_minor", 0)))
        if not sale.get("taxes"):
            _tot_row("Taxes", int(sale.get("tax_total_minor", 0)))
        if int(sale.get("tip_minor", 0)):
            _tot_row("Pourboire", int(sale["tip_minor"]))
        _tot_row("TOTAL", int(sale.get("total_minor", 0)), bold=True)
        if int(sale.get("refunded_minor", 0)):
            _tot_row("Remboursé", -int(sale["refunded_minor"]))

        payments = list(sale.get("payments") or [])
        if payments:
            y -= 4 * mm
            c.setFont("Helvetica-Bold", 9.5)
            c.drawString(margin, y, "Paiements associés")
            y -= 5.0 * mm
            for pay in payments:
                label = f"{str(pay.get('method') or '').capitalize()} ({pay.get('payment_status')})"
                if pay.get("card_last4"):
                    label += f" ••••{pay['card_last4']}"
                c.setFont("Helvetica", 9)
                c.drawString(margin, y, label)
                c.drawRightString(margin + 90 * mm, y, format_minor(int(pay["amount_minor"]), str(pay.get("currency") or currency)))
                y -= 4.8 * mm

    thank_you = str(identity.get("thank_you_message") or "").strip()
    if thank_you:
        c.setFont("Helvetica-Oblique", 9.5)
        c.setFillColor(colors.HexColor("#334155"))
        c.drawCentredString(width / 2, margin + 12 * mm, thank_you[:110])
    terms = str(identity.get("terms") or "").strip()
    if terms:
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.HexColor("#64748b"))
        c.drawCentredString(width / 2, margin + 6 * mm, terms[:130])

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_commercial_pdf(
    *,
    sale: dict[str, Any],
    document_kind: str = "invoice_client",
    page_format: str = "thermal_80mm",
    payment: dict[str, Any] | None = None,
) -> bytes:
    """Generate a 100% white-label PDF receipt/invoice/order summary (zero platform branding, zero AI credits)."""
    if document_kind not in {"invoice_client", "invoice_merchant", "payment_slip_client", "payment_slip_merchant", "order_summary"}:
        raise ValueError(f"Unsupported document kind: {document_kind}")
    if page_format == "thermal_58mm":
        return _render_thermal(sale=sale, payment=payment, document_kind=document_kind, width_mm=58.0)
    if page_format == "thermal_80mm":
        return _render_thermal(sale=sale, payment=payment, document_kind=document_kind, width_mm=80.0)
    if page_format == "a4":
        return _render_a4(sale=sale, payment=payment, document_kind=document_kind, pagesize=A4)
    if page_format == "letter":
        return _render_a4(sale=sale, payment=payment, document_kind=document_kind, pagesize=LETTER)
    raise ValueError(f"Unsupported format: {page_format}")
