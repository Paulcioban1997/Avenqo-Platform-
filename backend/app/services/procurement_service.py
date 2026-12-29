"""Procurement (Approvisionnement) domain service — tenant-isolated & idempotent."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.erp_modules import (
    ErpGoodsReceipt,
    ErpPurchaseOrder,
    ErpPurchaseOrderLine,
    ErpSupplier,
)
from shared.ai_engine.contracts import TenantContext

ALLOWED_PO_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"pending_approval", "cancelled"},
    "pending_approval": {"approved", "draft", "cancelled"},
    "approved": {"ordered", "partially_received", "received", "cancelled"},
    "ordered": {"partially_received", "received", "cancelled"},
    "partially_received": {"partially_received", "received"},
    "received": set(),
    "cancelled": set(),
}


class ProcurementError(ValueError):
    pass


def _money_cents(val: int | Decimal | float) -> int:
    return int(round(float(val)))


class ProcurementService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def overview(self, tenant: TenantContext) -> dict[str, Any]:
        suppliers_count = int(self._db.scalar(
            select(func.count(ErpSupplier.id)).where(ErpSupplier.company_id == tenant.company_id)
        ) or 0)
        po_rows = self._db.execute(
            select(ErpPurchaseOrder.status, ErpPurchaseOrder.currency, func.count(ErpPurchaseOrder.id), func.coalesce(func.sum(ErpPurchaseOrder.total_cents), 0))
            .where(ErpPurchaseOrder.company_id == tenant.company_id)
            .group_by(ErpPurchaseOrder.status, ErpPurchaseOrder.currency)
        ).all()
        by_status: dict[str, int] = {}
        spend_by_currency: dict[str, int] = {}
        for status_val, currency, cnt, total_c in po_rows:
            by_status[str(status_val)] = by_status.get(str(status_val), 0) + int(cnt)
            if status_val != "cancelled":
                cur = str(currency).upper()
                spend_by_currency[cur] = spend_by_currency.get(cur, 0) + int(total_c)
        receipts_count = int(self._db.scalar(
            select(func.count(ErpGoodsReceipt.id)).where(ErpGoodsReceipt.company_id == tenant.company_id)
        ) or 0)
        return {
            "suppliers_count": suppliers_count,
            "purchase_orders_count": sum(by_status.values()),
            "purchase_orders_by_status": by_status,
            "committed_spend_cents_by_currency": spend_by_currency,
            "goods_receipts_count": receipts_count,
        }

    # --- Suppliers

    def list_suppliers(self, tenant: TenantContext) -> list[dict[str, Any]]:
        rows = self._db.scalars(
            select(ErpSupplier)
            .where(ErpSupplier.company_id == tenant.company_id)
            .order_by(ErpSupplier.name)
        ).all()
        return [self._serialize_supplier(r) for r in rows]

    def create_supplier(self, tenant: TenantContext, data: dict[str, Any]) -> dict[str, Any]:
        code = str(data.get("code") or f"SUP-{uuid4().hex[:6].upper()}").strip().upper()[:40]
        name = str(data.get("name") or "").strip()[:180]
        if not name:
            raise ProcurementError("Nom du fournisseur requis.")
        exists = self._db.scalar(
            select(ErpSupplier).where(ErpSupplier.company_id == tenant.company_id, ErpSupplier.code == code)
        )
        if exists is not None:
            raise ProcurementError(f"Code fournisseur déjà utilisé : {code}")
        row = ErpSupplier(
            company_id=tenant.company_id,
            code=code,
            name=name,
            contact_name=(str(data.get("contact_name") or "").strip()[:140] or None),
            email=(str(data.get("email") or "").strip()[:200] or None),
            phone=(str(data.get("phone") or "").strip()[:60] or None),
            currency=str(data.get("currency") or "CAD").strip().upper()[:3],
            payment_terms_days=max(0, int(data.get("payment_terms_days") or 30)),
            lead_time_days=max(0, int(data.get("lead_time_days") or 7)),
            status=str(data.get("status") or "active").strip().lower()[:24],
            notes=(str(data.get("notes") or "").strip() or None),
        )
        self._db.add(row)
        self._db.commit()
        self._db.refresh(row)
        return self._serialize_supplier(row)

    # --- Purchase Orders

    def list_purchase_orders(self, tenant: TenantContext) -> list[dict[str, Any]]:
        rows = self._db.scalars(
            select(ErpPurchaseOrder)
            .where(ErpPurchaseOrder.company_id == tenant.company_id)
            .order_by(ErpPurchaseOrder.created_at.desc())
        ).all()
        supplier_map = {
            s.id: s.name for s in self._db.scalars(
                select(ErpSupplier).where(ErpSupplier.company_id == tenant.company_id)
            ).all()
        }
        return [self._serialize_po(r, supplier_map.get(r.supplier_id)) for r in rows]

    def get_purchase_order(self, tenant: TenantContext, po_id: UUID) -> dict[str, Any]:
        po = self._db.scalar(
            select(ErpPurchaseOrder).where(
                ErpPurchaseOrder.id == po_id, ErpPurchaseOrder.company_id == tenant.company_id
            )
        )
        if po is None:
            raise LookupError("Bon de commande introuvable.")
        supplier = self._db.scalar(
            select(ErpSupplier).where(ErpSupplier.id == po.supplier_id, ErpSupplier.company_id == tenant.company_id)
        )
        lines = self._db.scalars(
            select(ErpPurchaseOrderLine).where(
                ErpPurchaseOrderLine.purchase_order_id == po.id,
                ErpPurchaseOrderLine.company_id == tenant.company_id,
            )
        ).all()
        receipts = self._db.scalars(
            select(ErpGoodsReceipt)
            .where(ErpGoodsReceipt.purchase_order_id == po.id, ErpGoodsReceipt.company_id == tenant.company_id)
            .order_by(ErpGoodsReceipt.received_at.desc())
        ).all()
        payload = self._serialize_po(po, supplier.name if supplier else None)
        payload["lines"] = [
            {
                "id": str(ln.id),
                "sku": ln.sku,
                "description": ln.description,
                "quantity_ordered": float(ln.quantity_ordered),
                "quantity_received": float(ln.quantity_received),
                "unit_cost_cents": int(ln.unit_cost_cents),
                "line_total_cents": int(ln.line_total_cents),
            }
            for ln in lines
        ]
        payload["receipts"] = [
            {
                "id": str(gr.id),
                "receipt_number": gr.receipt_number,
                "warehouse_location": gr.warehouse_location,
                "received_at": gr.received_at.isoformat(),
                "accounting_entry_ref": gr.accounting_entry_ref,
                "notes": gr.notes,
            }
            for gr in receipts
        ]
        return payload

    def create_purchase_order(self, tenant: TenantContext, actor_user_id: UUID, data: dict[str, Any]) -> dict[str, Any]:
        try:
            supplier_id = UUID(str(data.get("supplier_id")))
        except (TypeError, ValueError) as exc:
            raise ProcurementError("Fournisseur invalide.") from exc
        supplier = self._db.scalar(
            select(ErpSupplier).where(ErpSupplier.id == supplier_id, ErpSupplier.company_id == tenant.company_id)
        )
        if supplier is None:
            raise LookupError("Fournisseur introuvable dans cette entreprise.")
        raw_lines = data.get("lines") or []
        if not isinstance(raw_lines, list) or not raw_lines:
            raise ProcurementError("Au moins une ligne de commande est requise.")

        po_number = str(data.get("po_number") or f"PO-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid4().hex[:5].upper()}").strip()[:60]
        currency = str(data.get("currency") or supplier.currency or "CAD").strip().upper()[:3]
        tax_cents = max(0, int(data.get("tax_cents") or 0))
        expected_raw = data.get("expected_delivery_date")
        expected_dt = date.fromisoformat(str(expected_raw)) if expected_raw else None

        subtotal = 0
        line_models: list[ErpPurchaseOrderLine] = []
        po_id = uuid4()
        for item in raw_lines:
            qty = Decimal(str(item.get("quantity_ordered") or 0))
            unit_cost = int(item.get("unit_cost_cents") or 0)
            if qty <= 0 or unit_cost < 0:
                raise ProcurementError("Quantité positive et coût unitaire positif ou nul requis.")
            line_total = _money_cents(qty * Decimal(unit_cost))
            subtotal += line_total
            line_models.append(ErpPurchaseOrderLine(
                company_id=tenant.company_id,
                purchase_order_id=po_id,
                sku=str(item.get("sku") or "SKU").strip()[:80],
                description=str(item.get("description") or "").strip()[:240] or "Article",
                quantity_ordered=qty,
                quantity_received=Decimal("0"),
                unit_cost_cents=unit_cost,
                line_total_cents=line_total,
            ))

        po = ErpPurchaseOrder(
            id=po_id,
            company_id=tenant.company_id,
            supplier_id=supplier.id,
            po_number=po_number,
            status="draft",
            currency=currency,
            subtotal_cents=subtotal,
            tax_cents=tax_cents,
            total_cents=subtotal + tax_cents,
            expected_delivery_date=expected_dt,
            notes=(str(data.get("notes") or "").strip() or None),
            created_by_user_id=actor_user_id,
        )
        self._db.add(po)
        for ln in line_models:
            self._db.add(ln)
        self._db.commit()
        return self.get_purchase_order(tenant, po.id)

    def transition_po(
        self,
        tenant: TenantContext,
        po_id: UUID,
        target_status: str,
        *,
        actor_user_id: UUID,
    ) -> dict[str, Any]:
        po = self._db.scalar(
            select(ErpPurchaseOrder).where(
                ErpPurchaseOrder.id == po_id, ErpPurchaseOrder.company_id == tenant.company_id
            )
        )
        if po is None:
            raise LookupError("Bon de commande introuvable.")
        target = target_status.strip().lower()
        if target not in ALLOWED_PO_TRANSITIONS.get(po.status, set()):
            raise ProcurementError(f"Transition interdite : {po.status} -> {target}.")
        po.status = target
        if target == "approved":
            po.approved_by_user_id = actor_user_id
            po.approved_at = datetime.now(timezone.utc)
        self._db.commit()
        return self.get_purchase_order(tenant, po.id)

    def receive_goods(
        self,
        tenant: TenantContext,
        po_id: UUID,
        actor_user_id: UUID,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        idem_key = str(data.get("idempotency_key") or "").strip()[:120]
        if not idem_key:
            raise ProcurementError("idempotency_key requis pour enregistrer une réception.")
        existing_gr = self._db.scalar(
            select(ErpGoodsReceipt).where(
                ErpGoodsReceipt.company_id == tenant.company_id,
                ErpGoodsReceipt.idempotency_key == idem_key,
            )
        )
        if existing_gr is not None:
            return {"idempotent_replay": True, "receipt_number": existing_gr.receipt_number, "purchase_order": self.get_purchase_order(tenant, po_id)}

        po = self._db.scalar(
            select(ErpPurchaseOrder).where(
                ErpPurchaseOrder.id == po_id, ErpPurchaseOrder.company_id == tenant.company_id
            )
        )
        if po is None:
            raise LookupError("Bon de commande introuvable.")
        if po.status not in {"approved", "ordered", "partially_received"}:
            raise ProcurementError("Le bon de commande doit être approuvé ou commandé avant réception.")

        lines = {
            str(ln.id): ln for ln in self._db.scalars(
                select(ErpPurchaseOrderLine).where(
                    ErpPurchaseOrderLine.purchase_order_id == po.id,
                    ErpPurchaseOrderLine.company_id == tenant.company_id,
                )
            ).all()
        }
        receipt_lines = data.get("lines") or []
        if receipt_lines:
            for item in receipt_lines:
                ln = lines.get(str(item.get("line_id")))
                if ln is None:
                    raise ProcurementError("Ligne de commande introuvable.")
                delta = Decimal(str(item.get("quantity_received") or 0))
                if delta <= 0:
                    raise ProcurementError("La quantité reçue doit être positive.")
                if ln.quantity_received + delta > ln.quantity_ordered:
                    raise ProcurementError(f"Réception supérieure à la quantité commandée pour {ln.sku}.")
                ln.quantity_received = ln.quantity_received + delta
        else:
            # Receive all remaining ordered quantities atomically
            for ln in lines.values():
                ln.quantity_received = ln.quantity_ordered

        all_received = all(ln.quantity_received >= ln.quantity_ordered for ln in lines.values())
        po.status = "received" if all_received else "partially_received"
        receipt_number = f"GR-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid4().hex[:5].upper()}"
        gr = ErpGoodsReceipt(
            company_id=tenant.company_id,
            purchase_order_id=po.id,
            receipt_number=receipt_number,
            received_by_user_id=actor_user_id,
            warehouse_location=(str(data.get("warehouse_location") or "").strip()[:120] or None),
            notes=(str(data.get("notes") or "").strip() or None),
            accounting_entry_ref=f"AP-PENDING:{po.po_number}:{receipt_number}",
            idempotency_key=idem_key,
        )
        self._db.add(gr)
        self._db.commit()
        return {"idempotent_replay": False, "receipt_number": receipt_number, "purchase_order": self.get_purchase_order(tenant, po.id)}

    @staticmethod
    def _serialize_supplier(r: ErpSupplier) -> dict[str, Any]:
        return {
            "id": str(r.id),
            "code": r.code,
            "name": r.name,
            "contact_name": r.contact_name,
            "email": r.email,
            "phone": r.phone,
            "currency": r.currency,
            "payment_terms_days": r.payment_terms_days,
            "lead_time_days": r.lead_time_days,
            "status": r.status,
            "notes": r.notes,
        }

    @staticmethod
    def _serialize_po(po: ErpPurchaseOrder, supplier_name: str | None) -> dict[str, Any]:
        return {
            "id": str(po.id),
            "supplier_id": str(po.supplier_id),
            "supplier_name": supplier_name,
            "po_number": po.po_number,
            "status": po.status,
            "currency": po.currency,
            "subtotal_cents": int(po.subtotal_cents),
            "tax_cents": int(po.tax_cents),
            "total_cents": int(po.total_cents),
            "expected_delivery_date": po.expected_delivery_date.isoformat() if po.expected_delivery_date else None,
            "approved_at": po.approved_at.isoformat() if po.approved_at else None,
            "notes": po.notes,
            "created_at": po.created_at.isoformat() if po.created_at else None,
        }
