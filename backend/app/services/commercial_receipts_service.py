"""Phase 5B: Universal White-Label Commercial Receipts Service.

INVARIANTS:
- Monetary values strictly stored in integer minor units (never floats in persistence).
- Idempotent upsert on (company_id, source_provider, external_sale_id) prevents duplicates under concurrency.
- NEVER stores full PAN, CVV, PIN, or track data — strictly card_last4 only.
- Freezes company identity snapshot on issuance (later logo/address updates never rewrite old receipts).
- Generating or reprinting PDF copies NEVER creates extra accounting entries or consumes AI credits.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models.commercial_documents import (
    CommercialSale,
    CommercialSalePayment,
    CompanyVaultDocument,
)
from backend.app.models.company import Company
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.models.company_onboarding import CompanyOnboarding
from backend.app.services.commercial_receipt_pdf_service import generate_commercial_pdf
from backend.app.services.document_vault_service import DocumentVaultService

_PAN_PATTERN = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def to_minor(amount: Decimal | int | str, currency: str) -> int:
    cur = (currency or "").strip().upper()
    dec = Decimal(str(amount))
    if cur in {"JPY", "KRW", "VND", "CLP", "ISK"}:
        return int(dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return int((dec * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _sanitize_card_last4(value: str | None) -> str | None:
    if not value:
        return None
    raw = str(value).strip()
    digits = re.sub(r"\D", "", raw)
    if len(digits) > 4:
        raise ValueError("Seuls les 4 derniers chiffres de la carte (card_last4) sont autorisés — jamais le numéro complet.")
    return digits or None


def _reject_sensitive_payment_fields(payment: dict[str, Any]) -> None:
    forbidden = {"card_number", "pan", "cvv", "cvc", "pin", "track1", "track2"}
    for key in payment.keys():
        if str(key).lower() in forbidden:
            raise ValueError(f"Champ bancaire sensible interdit : {key}")
    for val in payment.values():
        if isinstance(val, str) and _PAN_PATTERN.search(val):
            raise ValueError("Numéro complet de carte bancaire détecté et refusé.")


class CommercialReceiptsService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def resolve_company_identity(self, company_id: UUID) -> dict[str, Any]:
        company = self._db.get(Company, company_id)
        if company is None:
            raise ValueError("Entreprise introuvable.")
        legal = self._db.scalar(
            select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == company_id)
        )
        onboarding = self._db.scalar(
            select(CompanyOnboarding).where(CompanyOnboarding.company_id == company_id)
        )
        draft = (onboarding.draft_payload if onboarding and isinstance(onboarding.draft_payload, dict) else {}) or {}
        raw_loc = draft.get("company_location")
        loc: dict[str, Any] = raw_loc if isinstance(raw_loc, dict) else {}
        tax_numbers: dict[str, str] = {}
        if legal is not None:
            for attr, label in (
                ("tax_number_federal", "Taxe fédérale"),
                ("tax_number_provincial", "Taxe provinciale"),
                ("registration_number", "N° d'enregistrement"),
            ):
                val = getattr(legal, attr, None)
                if val:
                    tax_numbers[label] = str(val)
        logo_url = company.logo_url or draft.get("company_logo_url") or None
        return {
            "legal_name": (legal.legal_name if legal and getattr(legal, "legal_name", None) else company.name),
            "trade_name": (loc.get("trade_name") or company.name),
            "logo_data_url": logo_url if (isinstance(logo_url, str) and logo_url.startswith("data:image/")) else None,
            "address_street": (getattr(legal, "address_line1", None) if legal else None) or loc.get("street") or "",
            "city": (getattr(legal, "city", None) if legal else None) or company.city or loc.get("city") or "",
            "province_state": (getattr(legal, "province_state", None) if legal else None) or loc.get("province_state") or "",
            "postal_code": (getattr(legal, "postal_code", None) if legal else None) or loc.get("postal_code") or "",
            "country": (getattr(legal, "country", None) if legal else None) or company.country or "",
            "phone": company.phone or "",
            "email": company.email or "",
            "timezone": company.timezone or "UTC",
            "tax_numbers": tax_numbers,
            "thank_you_message": str(draft.get("receipt_thank_you") or "Merci pour votre visite !"),
            "terms": str(draft.get("receipt_terms") or ""),
        }

    def ingest_sale(
        self,
        *,
        company_id: UUID,
        source_provider: str,
        external_sale_id: str,
        invoice_number: str,
        currency: str,
        items: list[dict[str, Any]],
        payments: list[dict[str, Any]],
        source_mode: str = "realtime",
        channel: str = "pos",
        establishment_name: str | None = None,
        cashier_register: str | None = None,
        customer_name: str | None = None,
        customer_email: str | None = None,
        subtotal_minor: int = 0,
        discount_minor: int = 0,
        shipping_minor: int = 0,
        tax_total_minor: int = 0,
        tip_minor: int = 0,
        total_minor: int = 0,
        taxes: list[dict[str, Any]] | None = None,
        occurred_at: datetime | None = None,
        original_document_ref: str | None = None,
        identity_override: dict[str, Any] | None = None,
    ) -> tuple[CommercialSale, bool]:
        """Atomically record a commercial sale (returns (sale, created))."""
        for pay in payments:
            _reject_sensitive_payment_fields(pay)
            _sanitize_card_last4(pay.get("card_last4"))

        existing = self._db.scalar(
            select(CommercialSale).where(
                CommercialSale.company_id == company_id,
                CommercialSale.source_provider == source_provider,
                CommercialSale.external_sale_id == external_sale_id,
            )
        )
        if existing is not None:
            return existing, False

        company = self._db.get(Company, company_id)
        snapshot = dict(identity_override) if identity_override else self.resolve_company_identity(company_id)
        cur = currency.strip().upper()
        when = occurred_at or datetime.now(timezone.utc)

        computed_total = total_minor if total_minor > 0 else (
            subtotal_minor - discount_minor + shipping_minor + tax_total_minor + tip_minor
        )
        paid_sum = sum(
            int(p["amount_minor"]) for p in payments
            if str(p.get("payment_status") or "received") in {"approved", "received", "bank_settled"}
        )
        status = "paid" if paid_sum >= computed_total else ("partially_paid" if paid_sum > 0 else "pending")

        sale = CommercialSale(
            company_id=company_id,
            source_provider=source_provider.strip(),
            external_sale_id=external_sale_id.strip(),
            invoice_number=invoice_number.strip(),
            source_mode=source_mode if source_mode in {"realtime", "historical", "demo"} else "realtime",
            channel=channel,
            establishment_name=establishment_name,
            cashier_register=cashier_register,
            customer_name=customer_name,
            customer_email=customer_email,
            currency=cur,
            subtotal_minor=int(subtotal_minor),
            discount_minor=int(discount_minor),
            shipping_minor=int(shipping_minor),
            tax_total_minor=int(tax_total_minor),
            tip_minor=int(tip_minor),
            total_minor=int(computed_total),
            refunded_minor=0,
            status=status,
            sector_code=(company.sector_code if company else None),
            items_json=list(items),
            taxes_json=list(taxes or []),
            company_identity_snapshot_json=snapshot,
            template_version="wl_v1",
            original_document_ref=original_document_ref,
            occurred_at=when,
        )
        try:
            self._db.add(sale)
            self._db.flush()
            for pay in payments:
                self._db.add(
                    CommercialSalePayment(
                        company_id=company_id,
                        sale_id=sale.id,
                        method=str(pay.get("method") or "other").strip().lower(),
                        amount_minor=int(pay["amount_minor"]),
                        currency=str(pay.get("currency") or cur).strip().upper(),
                        payment_status=str(pay.get("payment_status") or "received"),
                        card_last4=_sanitize_card_last4(pay.get("card_last4")),
                        card_brand=pay.get("card_brand"),
                        auth_code=pay.get("auth_code"),
                        terminal_ref=pay.get("terminal_ref"),
                        receipt_reference=pay.get("receipt_reference"),
                        paid_at=pay.get("paid_at") or when,
                    )
                )
            self._db.commit()
            self._db.refresh(sale)
            return sale, True
        except IntegrityError:
            # Concurrent duplicate webhook caught by DB unique constraint — idempotent return!
            self._db.rollback()
            existing_after = self._db.scalar(
                select(CommercialSale).where(
                    CommercialSale.company_id == company_id,
                    CommercialSale.source_provider == source_provider,
                    CommercialSale.external_sale_id == external_sale_id,
                )
            )
            if existing_after is not None:
                return existing_after, False
            raise

    def apply_refund(
        self,
        *,
        company_id: UUID,
        sale_id: UUID,
        refund_minor: int,
        method: str = "refund",
    ) -> dict[str, Any]:
        sale = self._db.scalar(
            select(CommercialSale).where(
                CommercialSale.id == sale_id,
                CommercialSale.company_id == company_id,
            )
        )
        if sale is None:
            raise ValueError("Vente introuvable.")
        if refund_minor <= 0 or sale.refunded_minor + refund_minor > sale.total_minor:
            raise ValueError("Montant de remboursement invalide.")
        sale.refunded_minor = int(sale.refunded_minor) + int(refund_minor)
        sale.status = "refunded" if sale.refunded_minor >= sale.total_minor else "partially_refunded"
        self._db.add(
            CommercialSalePayment(
                company_id=company_id,
                sale_id=sale.id,
                method=method,
                amount_minor=-int(refund_minor),
                currency=sale.currency,
                payment_status="refunded",
                paid_at=datetime.now(timezone.utc),
            )
        )
        self._db.commit()
        return self.serialize_sale(sale)

    def list_sales(
        self,
        *,
        company_id: UUID,
        source_mode: str | None = None,
        source_provider: str | None = None,
        search: str | None = None,
        status: str | None = None,
        tx_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        from sqlalchemy import func

        stmt = select(CommercialSale).where(CommercialSale.company_id == company_id)
        if source_mode in {"realtime", "historical", "demo"}:
            stmt = stmt.where(CommercialSale.source_mode == source_mode)
        if source_provider and source_provider != "all":
            stmt = stmt.where(CommercialSale.source_provider == source_provider)
        if status and status != "all":
            stmt = stmt.where(CommercialSale.status == status)
        if tx_type == "sale":
            stmt = stmt.where(CommercialSale.refunded_minor == 0)
        elif tx_type == "refund":
            stmt = stmt.where(CommercialSale.refunded_minor > 0)
        elif tx_type == "exchange":
            stmt = stmt.where(CommercialSale.status == "exchanged")
        if search and search.strip():
            term = f"%{search.strip()}%"
            stmt = stmt.where(
                CommercialSale.invoice_number.ilike(term)
                | CommercialSale.external_sale_id.ilike(term)
                | CommercialSale.customer_name.ilike(term)
            )
        total = int(
            self._db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        )
        effective_limit = min(500, max(1, limit))
        effective_offset = max(0, offset)
        sales = self._db.scalars(
            stmt.order_by(CommercialSale.occurred_at.desc())
            .offset(effective_offset)
            .limit(effective_limit)
        ).all()
        return {
            "items": [self.serialize_sale(s) for s in sales],
            "count": len(sales),
            "total": total,
            "limit": effective_limit,
            "offset": effective_offset,
            "ai_credits_consumed": 0,
        }

    def serialize_sale(self, sale: CommercialSale) -> dict[str, Any]:
        payments = self._db.scalars(
            select(CommercialSalePayment)
            .where(
                CommercialSalePayment.company_id == sale.company_id,
                CommercialSalePayment.sale_id == sale.id,
            )
            .order_by(CommercialSalePayment.paid_at.asc())
        ).all()
        return {
            "id": str(sale.id),
            "company_id": str(sale.company_id),
            "source_provider": sale.source_provider,
            "external_sale_id": sale.external_sale_id,
            "invoice_number": sale.invoice_number,
            "source_mode": sale.source_mode,
            "channel": sale.channel,
            "establishment_name": sale.establishment_name,
            "cashier_register": sale.cashier_register,
            "customer_name": sale.customer_name,
            "customer_email": sale.customer_email,
            "currency": sale.currency,
            "subtotal_minor": int(sale.subtotal_minor),
            "discount_minor": int(sale.discount_minor),
            "shipping_minor": int(sale.shipping_minor),
            "tax_total_minor": int(sale.tax_total_minor),
            "tip_minor": int(sale.tip_minor),
            "total_minor": int(sale.total_minor),
            "refunded_minor": int(sale.refunded_minor),
            "status": sale.status,
            "sector_code": sale.sector_code,
            "items": list(sale.items_json or []),
            "taxes": list(sale.taxes_json or []),
            "company_identity_snapshot": dict(sale.company_identity_snapshot_json or {}),
            "template_version": sale.template_version,
            "original_document_ref": sale.original_document_ref,
            "receipt_available": bool(sale.original_document_ref or payments),
            "occurred_at": sale.occurred_at.isoformat() if sale.occurred_at else None,
            "payments": [
                {
                    "id": str(p.id),
                    "method": p.method,
                    "amount_minor": int(p.amount_minor),
                    "currency": p.currency,
                    "payment_status": p.payment_status,
                    "card_last4": p.card_last4,
                    "card_brand": p.card_brand,
                    "auth_code": p.auth_code,
                    "terminal_ref": p.terminal_ref,
                    "receipt_reference": p.receipt_reference,
                    "paid_at": p.paid_at.isoformat() if p.paid_at else None,
                }
                for p in payments
            ],
        }

    def render_and_archive_pdf(
        self,
        *,
        company_id: UUID,
        sale_id: UUID,
        document_kind: str = "invoice_client",
        page_format: str = "thermal_80mm",
        payment_id: UUID | None = None,
        archive_to_vault: bool = True,
        actor_user_id: UUID | None = None,
    ) -> tuple[bytes, str, CompanyVaultDocument | None]:
        """Generate a 100% white-label PDF copy (NEVER creates accounting entries or consumes AI credits)."""
        sale = self._db.scalar(
            select(CommercialSale).where(
                CommercialSale.id == sale_id,
                CommercialSale.company_id == company_id,
            )
        )
        if sale is None:
            raise FileNotFoundError("Transaction introuvable.")
        serialized = self.serialize_sale(sale)
        payment_dict: dict[str, Any] | None = None
        if document_kind.startswith("payment_slip_"):
            pays = serialized["payments"]
            if payment_id:
                payment_dict = next((p for p in pays if p["id"] == str(payment_id)), None)
            elif pays:
                payment_dict = pays[0]

        pdf_bytes = generate_commercial_pdf(
            sale=serialized,
            document_kind=document_kind,
            page_format=page_format,
            payment=payment_dict,
        )
        filename = f"{sale.invoice_number}_{document_kind}_{page_format}.pdf"
        vault_doc: CompanyVaultDocument | None = None
        if archive_to_vault:
            vault_doc = DocumentVaultService(self._db).store_document(
                company_id=company_id,
                source_module="receipts",
                category="payment_slip" if document_kind.startswith("payment_slip_") else "invoice",
                title=f"{sale.invoice_number} — {document_kind}",
                filename=filename,
                content=pdf_bytes,
                mime_type="application/pdf",
                document_kind=document_kind,
                linked_sale_id=sale.id,
                linked_payment_id=UUID(payment_dict["id"]) if payment_dict else None,
                is_original=False,
                uploaded_by_user_id=actor_user_id,
                skip_upload_scan=True,
            )
        return pdf_bytes, filename, vault_doc
