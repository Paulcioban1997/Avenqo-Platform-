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
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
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
        logo_data_url = logo_url if (isinstance(logo_url, str) and logo_url.startswith("data:image/")) else None
        if not logo_data_url:
            try:
                import base64 as _b64
                from backend.app.models.workspace import CompanyBrandingAsset
                from backend.app.services.document_vault_service import DocumentVaultService
                asset = self._db.scalar(
                    select(CompanyBrandingAsset).where(
                        CompanyBrandingAsset.company_id == company_id,
                        CompanyBrandingAsset.asset_kind == "logo",
                    )
                )
                if asset is not None:
                    raw_logo: bytes | None = None
                    if asset.storage_backend == "s3" and asset.storage_key:
                        vault = DocumentVaultService(self._db)
                        s3_cfg = vault._s3_config()
                        if s3_cfg:
                            raw_logo = vault._s3_client(s3_cfg).get_object(Bucket=s3_cfg["bucket"], Key=asset.storage_key)["Body"].read()
                    if raw_logo is None and asset.data_b64:
                        raw_logo = _b64.b64decode(asset.data_b64)
                    if raw_logo:
                        mime = asset.content_type or "image/png"
                        logo_data_url = f"data:{mime};base64,{_b64.b64encode(raw_logo).decode('ascii')}"
            except Exception:
                logo_data_url = None
        return {
            "legal_name": (legal.legal_name if legal and getattr(legal, "legal_name", None) else company.name),
            "trade_name": (loc.get("trade_name") or company.name),
            "logo_data_url": logo_data_url,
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
        # Minor units are only comparable within the same currency. An omitted
        # payment currency is explicitly defined by this ingestion contract as
        # the sale currency; foreign payments need a reconciled FX settlement.
        currency_confirmed = bool(re.fullmatch(r"[A-Z]{3}", cur)) and cur != "XXX"
        paid_sum = sum(
            int(p["amount_minor"]) for p in payments
            if currency_confirmed
            and str(p.get("payment_status") or "received") in {"approved", "received", "bank_settled"}
            and str(p.get("currency") or cur).strip().upper() == cur
            and int(p["amount_minor"]) > 0
        )
        status = "paid" if currency_confirmed and paid_sum >= computed_total else ("partially_paid" if paid_sum > 0 else "pending")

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

    def _resolve_active_historical_dataset(self, company_id: UUID, user_id: UUID | None = None):
        from backend.app.models.dataset import Dataset
        from backend.app.models.base import DatasetStatus
        from backend.app.models.retail_active_source import RetailActiveSource
        from backend.app.models.user_source_selection import UserSourceSelection

        selection = None
        if user_id is not None:
            selection = self._db.scalar(select(UserSourceSelection).where(
                UserSourceSelection.company_id == company_id,
                UserSourceSelection.user_id == user_id,
            ))
        if selection is None:
            selection = self._db.scalar(select(RetailActiveSource).where(
                RetailActiveSource.company_id == company_id,
            ))
        # No implicit largest-file, connector, or filename fallback.
        if selection is None or selection.source_type != "dataset" or not selection.dataset_id:
            return None
        return self._db.scalar(select(Dataset).where(
            Dataset.id == selection.dataset_id,
            Dataset.company_id == company_id,
            Dataset.status == DatasetStatus.READY,
        ))

    def _load_dataset_orders(
        self,
        *,
        company_id: UUID,
        identity_snapshot: dict[str, Any],
        dataset_id_filter: str | None = None,
        user_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        from backend.app.models.dataset import Dataset
        from backend.app.models.base import DatasetStatus
        from backend.app.dependencies.datasets import build_company_dataset_ingestion_service
        from shared.ai_engine.contracts import TenantContext
        from shared.ai_engine.dataset_ingestion.exceptions import DatasetIngestionError
        from shared.ai_engine.dataset_ingestion.type_inference import _ISO_CURRENCY_CODES

        if dataset_id_filter is not None:
            try:
                requested_id = UUID(dataset_id_filter)
            except ValueError:
                return []
            ds = self._db.scalar(select(Dataset).where(
                Dataset.id == requested_id,
                Dataset.company_id == company_id,
                Dataset.status == DatasetStatus.READY,
            ))
        else:
            ds = self._resolve_active_historical_dataset(company_id, user_id)
        if ds is None:
            return []

        try:
            prepared = build_company_dataset_ingestion_service(self._db).get_prepared_dataset(
                TenantContext(company_id=company_id, user_id=user_id), ds.id
            )
        except (DatasetIngestionError, OSError):
            return []
        if prepared.company_id != company_id or prepared.dataset_id != ds.id:
            return []
        # Use the accepted semantic mapping, never a filename or generic "id".
        roles: dict[str, list[str]] = {}
        for column, role in prepared.canonical_columns.items():
            roles.setdefault(role, []).append(column)
        if any(len(roles.get(role, [])) != 1 for role in ("order_id", "total_amount", "currency")):
            return []

        def _value(row: dict[str, Any], role: str) -> str:
            columns = roles.get(role, [])
            if len(columns) != 1:
                return ""
            value = row.get(columns[0])
            return "" if value is None else str(value).strip()

        grouped: dict[str, dict[str, Any]] = {}
        rejected_orders: set[str] = set()
        for row in prepared.rows:
            oid = _value(row, "order_id")
            if not oid:
                continue
            cur = _value(row, "currency").upper()
            try:
                line_dec = Decimal(_value(row, "total_amount"))
                if not line_dec.is_finite() or cur not in _ISO_CURRENCY_CODES:
                    raise InvalidOperation
                line_minor = to_minor(line_dec, cur)
            except (InvalidOperation, ValueError, OverflowError):
                rejected_orders.add(oid)
                continue
            if oid in grouped and grouped[oid]["currency"] != cur:
                rejected_orders.add(oid)
                continue
            qty_raw = _value(row, "quantity")
            try:
                qty_num = int(float(qty_raw)) if qty_raw else 1
            except (ValueError, OverflowError):
                qty_num = 1
            order_date = _value(row, "order_timestamp")
            customer = _value(row, "customer_id") or _value(row, "customer_email")
            city = ""
            state = _value(row, "customer_region")
            country = _value(row, "customer_country")
            prod = _value(row, "product_name") or _value(row, "sku") or f"Article ({oid})"

            entry = grouped.get(oid)
            if entry is None:
                entry = {
                    "id": f"ds:{ds.id}:{oid}",
                    "company_id": str(company_id),
                    "source_provider": ds.name or "dataset_import",
                    "external_sale_id": oid,
                    "invoice_number": oid,
                    "source_mode": "historical",
                    "channel": "dataset_import",
                    "establishment_name": None,
                    "cashier_register": None,
                    "customer_name": customer or None,
                    "customer_email": None,
                    "shipping_location": ", ".join(p for p in [city, state, country] if p) or None,
                    "currency": cur,
                    "subtotal_minor": 0,
                    "discount_minor": 0,
                    "shipping_minor": 0,
                    "tax_total_minor": 0,
                    "tip_minor": 0,
                    "total_minor": 0,
                    "refunded_minor": 0,
                    "status": "imported_order",
                    "proof_status": "missing",
                    "document_kind_default": "order_summary",
                    "sector_code": None,
                    "items": [],
                    "taxes": [],
                    "payments": [],
                    "company_identity_snapshot": identity_snapshot,
                    "template_version": "order_summary_v1",
                    "original_document_ref": None,
                    "receipt_available": False,
                    "occurred_at": order_date or None,
                }
                grouped[oid] = entry
            entry["items"].append({
                "name": prod,
                "quantity": qty_num,
                "unit_price_minor": int(line_minor / max(1, qty_num)),
                "total_minor": line_minor,
            })
            entry["subtotal_minor"] += line_minor
            entry["total_minor"] += line_minor
        return sorted(
            (row for oid, row in grouped.items() if oid not in rejected_orders),
            key=lambda x: str(x.get("occurred_at") or ""), reverse=True,
        )

    def _load_accounting_order_rows(
        self,
        *,
        company_id: UUID,
        identity_snapshot: dict[str, Any],
        existing_refs: set[str],
    ) -> list[dict[str, Any]]:
        from backend.app.models.accounting import AccountingTransaction

        txs = self._db.scalars(
            select(AccountingTransaction)
            .where(
                AccountingTransaction.company_id == company_id,
                AccountingTransaction.transaction_type.in_(["order", "revenue"]),
                AccountingTransaction.source_module.in_(["retail", "commerce", "shopify", "woocommerce"]),
            )
            .order_by(AccountingTransaction.transaction_date.desc())
            .limit(200)
        ).all()
        out: list[dict[str, Any]] = []
        seen = set(existing_refs)
        for tx in txs:
            ref = str(tx.external_id or tx.reference_id or tx.id)
            if ref in seen:
                continue
            seen.add(ref)
            cur = (tx.currency or "XXX").strip().upper() or "XXX"
            amt_minor = to_minor(Decimal(str(tx.amount or 0)), cur)
            is_order = tx.entry_kind == "order"
            out.append({
                "id": f"tx:{tx.id}",
                "company_id": str(company_id),
                "source_provider": tx.source_module or "commerce",
                "external_sale_id": ref,
                "invoice_number": ref,
                "source_mode": "historical" if tx.dataset_id else "realtime",
                "channel": "ecommerce",
                "establishment_name": None,
                "cashier_register": None,
                "customer_name": tx.description,
                "customer_email": None,
                "currency": cur,
                "subtotal_minor": amt_minor,
                "discount_minor": 0,
                "shipping_minor": 0,
                "tax_total_minor": to_minor(Decimal(str(tx.tax_amount or 0)), cur),
                "tip_minor": 0,
                "total_minor": amt_minor,
                "refunded_minor": 0,
                "status": "imported_order" if is_order else "invoice_issued",
                "proof_status": "available" if tx.document_id else "missing",
                "document_kind_default": "order_summary" if is_order else "invoice_client",
                "sector_code": None,
                "items": [{"name": tx.description or ref, "quantity": 1, "unit_price_minor": amt_minor, "total_minor": amt_minor}],
                "taxes": [],
                "payments": [],
                "company_identity_snapshot": identity_snapshot,
                "template_version": "canonical_tx_v1",
                "original_document_ref": str(tx.document_id) if tx.document_id else None,
                "receipt_available": bool(tx.document_id),
                "occurred_at": tx.transaction_date.isoformat() if tx.transaction_date else None,
            })
        return out

    def list_sales(
        self,
        *,
        company_id: UUID,
        source_mode: str | None = None,
        source_provider: str | None = None,
        user_id: UUID | None = None,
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
        else:
            stmt = stmt.where(CommercialSale.source_mode != "demo")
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
        db_total = int(
            self._db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        )
        effective_limit = min(500, max(1, limit))
        effective_offset = max(0, offset)
        sales = self._db.scalars(
            stmt.order_by(CommercialSale.occurred_at.desc())
            .offset(effective_offset)
            .limit(effective_limit)
        ).all()
        db_items = [self.serialize_sale(s) for s in sales]
        for item in db_items:
            item.setdefault("proof_status", "available" if item.get("receipt_available") else "missing")
            item.setdefault("document_kind_default", "invoice_client")

        if db_total > 0 or tx_type in {"refund", "exchange"}:
            return {
                "items": db_items,
                "count": len(db_items),
                "total": db_total,
                "limit": effective_limit,
                "offset": effective_offset,
                "ai_credits_consumed": 0,
            }

        # Unified fallback to historical dataset orders + synced commerce accounting rows (0 fake invoices!)
        identity_snapshot = self.resolve_company_identity(company_id)
        unified: list[dict[str, Any]] = []
        seen_refs: set[str] = set()
        if source_mode in {None, "", "historical", "all"}:
            ds_orders = self._load_dataset_orders(company_id=company_id, identity_snapshot=identity_snapshot, user_id=user_id)
            for row in ds_orders:
                if row["external_sale_id"] not in seen_refs:
                    seen_refs.add(row["external_sale_id"])
                    unified.append(row)
        acct_orders = self._load_accounting_order_rows(
            company_id=company_id,
            identity_snapshot=identity_snapshot,
            existing_refs=seen_refs,
        )
        for row in acct_orders:
            if source_mode in {None, "", "all"} or row["source_mode"] == source_mode:
                unified.append(row)

        if source_provider and source_provider != "all":
            unified = [r for r in unified if r["source_provider"] == source_provider]
        if status and status != "all":
            unified = [r for r in unified if r["status"] == status]
        if search and search.strip():
            needle = search.strip().lower()
            unified = [
                r for r in unified
                if needle in str(r.get("invoice_number") or "").lower()
                or needle in str(r.get("external_sale_id") or "").lower()
                or needle in str(r.get("customer_name") or "").lower()
                or needle in str(r.get("shipping_location") or "").lower()
            ]
        total = len(unified)
        page = unified[effective_offset : effective_offset + effective_limit]
        return {
            "items": page,
            "count": len(page),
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

    def render_and_archive_pdf_by_ref(
        self,
        *,
        company_id: UUID,
        sale_ref: str,
        document_kind: str = "order_summary",
        page_format: str = "a4",
        payment_id: UUID | None = None,
        archive_to_vault: bool = False,
        actor_user_id: UUID | None = None,
    ) -> tuple[bytes, str, CompanyVaultDocument | None]:
        """Generate white-label PDF for either a CommercialSale UUID, ds:<dataset_id>:<order_id>, or tx:<tx_id>."""
        if sale_ref.startswith("ds:"):
            parts = sale_ref.split(":", 2)
            if len(parts) != 3:
                raise FileNotFoundError("Référence de commande invalide.")
            _, ds_id, order_id = parts
            identity_snapshot = self.resolve_company_identity(company_id)
            orders = self._load_dataset_orders(
                company_id=company_id,
                identity_snapshot=identity_snapshot,
                dataset_id_filter=ds_id,
            )
            match = next((o for o in orders if o["external_sale_id"] == order_id), None)
            if match is None:
                raise FileNotFoundError("Commande importée introuvable.")
            # NEVER fabricate a fiscal invoice for an imported row without original invoice
            safe_kind = "order_summary"
            pdf_bytes = generate_commercial_pdf(sale=match, document_kind=safe_kind, page_format=page_format, payment=None)
            return pdf_bytes, f"{order_id}_{safe_kind}_{page_format}.pdf", None

        if sale_ref.startswith("tx:"):
            tx_uuid = UUID(sale_ref.split(":", 1)[1])
            identity_snapshot = self.resolve_company_identity(company_id)
            rows = self._load_accounting_order_rows(company_id=company_id, identity_snapshot=identity_snapshot, existing_refs=set())
            match = next((r for r in rows if r["id"] == f"tx:{tx_uuid}"), None)
            if match is None:
                raise FileNotFoundError("Transaction introuvable.")
            safe_kind = document_kind if match.get("document_kind_default") != "order_summary" else "order_summary"
            pdf_bytes = generate_commercial_pdf(sale=match, document_kind=safe_kind, page_format=page_format, payment=None)
            return pdf_bytes, f"{match['invoice_number']}_{safe_kind}_{page_format}.pdf", None

        return self.render_and_archive_pdf(
            company_id=company_id,
            sale_id=UUID(sale_ref),
            document_kind=document_kind,
            page_format=page_format,
            payment_id=payment_id,
            archive_to_vault=archive_to_vault,
            actor_user_id=actor_user_id,
        )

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
