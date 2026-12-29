"""Manufacturing (Fabrication) domain service — BOMs, work orders & mandatory human QC sign-off."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.erp_modules import (
    ErpBom,
    ErpBomComponent,
    ErpQualityCheck,
    ErpWorkOrder,
)
from shared.ai_engine.contracts import TenantContext

ALLOWED_WO_TRANSITIONS: dict[str, set[str]] = {
    "planned": {"released", "in_progress", "cancelled"},
    "released": {"in_progress", "cancelled"},
    "in_progress": {"qc_pending", "cancelled"},
    "qc_pending": {"completed", "in_progress"},
    "completed": set(),
    "cancelled": set(),
}
ALLOWED_QC_RESULTS = frozenset({"pending", "pass", "fail", "rework"})


class ManufacturingError(ValueError):
    pass


class ManufacturingService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def overview(self, tenant: TenantContext) -> dict[str, Any]:
        boms_count = int(self._db.scalar(select(func.count(ErpBom.id)).where(ErpBom.company_id == tenant.company_id)) or 0)
        wo_rows = self._db.execute(
            select(ErpWorkOrder.status, func.count(ErpWorkOrder.id), func.coalesce(func.sum(ErpWorkOrder.quantity_produced), 0), func.coalesce(func.sum(ErpWorkOrder.quantity_scrapped), 0))
            .where(ErpWorkOrder.company_id == tenant.company_id)
            .group_by(ErpWorkOrder.status)
        ).all()
        qc_rows = self._db.execute(
            select(ErpQualityCheck.result, func.count(ErpQualityCheck.id))
            .where(ErpQualityCheck.company_id == tenant.company_id)
            .group_by(ErpQualityCheck.result)
        ).all()
        return {
            "boms_count": boms_count,
            "work_orders_count": sum(int(r[1]) for r in wo_rows),
            "work_orders_by_status": {str(r[0]): int(r[1]) for r in wo_rows},
            "total_produced": float(sum(Decimal(str(r[2])) for r in wo_rows)),
            "total_scrapped": float(sum(Decimal(str(r[3])) for r in wo_rows)),
            "quality_checks_by_result": {str(r[0]): int(r[1]) for r in qc_rows},
        }

    def list_boms(self, tenant: TenantContext) -> list[dict[str, Any]]:
        boms = self._db.scalars(
            select(ErpBom).where(ErpBom.company_id == tenant.company_id).order_by(ErpBom.code, ErpBom.version.desc())
        ).all()
        out = []
        for b in boms:
            comps = self._db.scalars(
                select(ErpBomComponent).where(ErpBomComponent.bom_id == b.id, ErpBomComponent.company_id == tenant.company_id)
            ).all()
            total_cost = sum(int(round(float(c.quantity_required * Decimal(c.unit_cost_cents)))) for c in comps)
            out.append({
                "id": str(b.id),
                "code": b.code,
                "product_name": b.product_name,
                "sku": b.sku,
                "version": b.version,
                "status": b.status,
                "yield_quantity": float(b.yield_quantity),
                "unit": b.unit,
                "estimated_component_cost_cents": total_cost,
                "components": [
                    {
                        "id": str(c.id),
                        "component_sku": c.component_sku,
                        "component_name": c.component_name,
                        "quantity_required": float(c.quantity_required),
                        "unit": c.unit,
                        "unit_cost_cents": int(c.unit_cost_cents),
                    }
                    for c in comps
                ],
            })
        return out

    def create_bom(self, tenant: TenantContext, data: dict[str, Any]) -> dict[str, Any]:
        product_name = str(data.get("product_name") or "").strip()[:180]
        if not product_name:
            raise ManufacturingError("Nom du produit fini requis.")
        code = str(data.get("code") or f"BOM-{uuid4().hex[:6].upper()}").strip().upper()[:40]
        version = max(1, int(data.get("version") or 1))
        if self._db.scalar(select(ErpBom).where(ErpBom.company_id == tenant.company_id, ErpBom.code == code, ErpBom.version == version)):
            raise ManufacturingError(f"Nomenclature déjà existante : {code} v{version}")
        bom_id = uuid4()
        bom = ErpBom(
            id=bom_id,
            company_id=tenant.company_id,
            code=code,
            product_name=product_name,
            sku=str(data.get("sku") or code).strip()[:80],
            version=version,
            status=str(data.get("status") or "active").strip().lower()[:24],
            yield_quantity=max(Decimal("0.001"), Decimal(str(data.get("yield_quantity") or 1))),
            unit=str(data.get("unit") or "unit").strip()[:32],
            notes=(str(data.get("notes") or "").strip() or None),
        )
        self._db.add(bom)
        for item in data.get("components") or []:
            qty = Decimal(str(item.get("quantity_required") or 0))
            if qty <= 0:
                raise ManufacturingError("Quantité de composant positive requise.")
            self._db.add(ErpBomComponent(
                company_id=tenant.company_id,
                bom_id=bom_id,
                component_sku=str(item.get("component_sku") or "COMP").strip()[:80],
                component_name=str(item.get("component_name") or "Composant").strip()[:180],
                quantity_required=qty,
                unit=str(item.get("unit") or "unit").strip()[:32],
                unit_cost_cents=max(0, int(item.get("unit_cost_cents") or 0)),
            ))
        self._db.commit()
        return next(b for b in self.list_boms(tenant) if b["id"] == str(bom_id))

    def list_work_orders(self, tenant: TenantContext) -> list[dict[str, Any]]:
        wos = self._db.scalars(
            select(ErpWorkOrder).where(ErpWorkOrder.company_id == tenant.company_id).order_by(ErpWorkOrder.created_at.desc())
        ).all()
        bom_map = {
            b.id: b.product_name for b in self._db.scalars(select(ErpBom).where(ErpBom.company_id == tenant.company_id)).all()
        }
        return [self._serialize_wo(w, bom_map.get(w.bom_id)) for w in wos]

    def get_work_order(self, tenant: TenantContext, wo_id: UUID) -> dict[str, Any]:
        wo = self._db.scalar(
            select(ErpWorkOrder).where(ErpWorkOrder.id == wo_id, ErpWorkOrder.company_id == tenant.company_id)
        )
        if wo is None:
            raise LookupError("Ordre de fabrication introuvable.")
        bom = self._db.scalar(select(ErpBom).where(ErpBom.id == wo.bom_id, ErpBom.company_id == tenant.company_id))
        checks = self._db.scalars(
            select(ErpQualityCheck)
            .where(ErpQualityCheck.work_order_id == wo.id, ErpQualityCheck.company_id == tenant.company_id)
            .order_by(ErpQualityCheck.created_at)
        ).all()
        out = self._serialize_wo(wo, bom.product_name if bom else None)
        out["quality_checks"] = [
            {
                "id": str(c.id),
                "checkpoint_name": c.checkpoint_name,
                "result": c.result,
                "measured_value": c.measured_value,
                "notes": c.notes,
                "inspector_user_id": str(c.inspector_user_id) if c.inspector_user_id else None,
                "inspected_at": c.inspected_at.isoformat() if c.inspected_at else None,
            }
            for c in checks
        ]
        return out

    def create_work_order(self, tenant: TenantContext, data: dict[str, Any]) -> dict[str, Any]:
        try:
            bom_id = UUID(str(data.get("bom_id")))
        except (TypeError, ValueError) as exc:
            raise ManufacturingError("Nomenclature (BOM) invalide.") from exc
        bom = self._db.scalar(select(ErpBom).where(ErpBom.id == bom_id, ErpBom.company_id == tenant.company_id))
        if bom is None:
            raise LookupError("Nomenclature introuvable dans cette entreprise.")
        qty = Decimal(str(data.get("quantity_planned") or 0))
        if qty <= 0:
            raise ManufacturingError("La quantité planifiée doit être positive.")
        wo = ErpWorkOrder(
            company_id=tenant.company_id,
            wo_number=str(data.get("wo_number") or f"WO-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid4().hex[:5].upper()}").strip()[:60],
            bom_id=bom.id,
            status="planned",
            quantity_planned=qty,
            quantity_produced=Decimal("0"),
            quantity_scrapped=Decimal("0"),
            scheduled_start=date.fromisoformat(str(data["scheduled_start"])) if data.get("scheduled_start") else None,
            scheduled_end=date.fromisoformat(str(data["scheduled_end"])) if data.get("scheduled_end") else None,
            assigned_user_id=UUID(str(data["assigned_user_id"])) if data.get("assigned_user_id") else None,
            notes=(str(data.get("notes") or "").strip() or None),
        )
        self._db.add(wo)
        self._db.commit()
        return self.get_work_order(tenant, wo.id)

    def record_output(self, tenant: TenantContext, wo_id: UUID, data: dict[str, Any]) -> dict[str, Any]:
        wo = self._db.scalar(select(ErpWorkOrder).where(ErpWorkOrder.id == wo_id, ErpWorkOrder.company_id == tenant.company_id))
        if wo is None:
            raise LookupError("Ordre de fabrication introuvable.")
        if wo.status not in {"released", "in_progress", "qc_pending"}:
            raise ManufacturingError("L'ordre doit être en production pour déclarer une sortie.")
        produced = Decimal(str(data.get("quantity_produced") or 0))
        scrapped = Decimal(str(data.get("quantity_scrapped") or 0))
        if produced < 0 or scrapped < 0 or (produced == 0 and scrapped == 0):
            raise ManufacturingError("Quantité produite ou rebutée invalide.")
        wo.quantity_produced = wo.quantity_produced + produced
        wo.quantity_scrapped = wo.quantity_scrapped + scrapped
        if wo.status == "released":
            wo.status = "in_progress"
        self._db.commit()
        return self.get_work_order(tenant, wo.id)

    def transition_wo(self, tenant: TenantContext, wo_id: UUID, target_status: str) -> dict[str, Any]:
        wo = self._db.scalar(select(ErpWorkOrder).where(ErpWorkOrder.id == wo_id, ErpWorkOrder.company_id == tenant.company_id))
        if wo is None:
            raise LookupError("Ordre de fabrication introuvable.")
        target = target_status.strip().lower()
        if target not in ALLOWED_WO_TRANSITIONS.get(wo.status, set()):
            raise ManufacturingError(f"Transition interdite : {wo.status} -> {target}.")
        if target == "completed":
            # Mandatory human QC gate: require at least one passed QC check and zero failed/pending checks.
            checks = self._db.scalars(
                select(ErpQualityCheck).where(ErpQualityCheck.work_order_id == wo.id, ErpQualityCheck.company_id == tenant.company_id)
            ).all()
            if not checks or any(c.result != "pass" for c in checks):
                raise ManufacturingError("Clôture bloquée : tous les contrôles qualité doivent être validés (« pass ») par un inspecteur humain.")
            wo.completed_at = datetime.now(timezone.utc)
        wo.status = target
        self._db.commit()
        return self.get_work_order(tenant, wo.id)

    def add_quality_check(self, tenant: TenantContext, wo_id: UUID, inspector_user_id: UUID, data: dict[str, Any]) -> dict[str, Any]:
        wo = self._db.scalar(select(ErpWorkOrder).where(ErpWorkOrder.id == wo_id, ErpWorkOrder.company_id == tenant.company_id))
        if wo is None:
            raise LookupError("Ordre de fabrication introuvable.")
        result_val = str(data.get("result") or "pending").strip().lower()
        if result_val not in ALLOWED_QC_RESULTS:
            raise ManufacturingError("Résultat qualité invalide.")
        name = str(data.get("checkpoint_name") or "").strip()[:180]
        if not name:
            raise ManufacturingError("Nom du point de contrôle requis.")
        check = ErpQualityCheck(
            company_id=tenant.company_id,
            work_order_id=wo.id,
            checkpoint_name=name,
            result=result_val,
            measured_value=(str(data.get("measured_value") or "").strip()[:120] or None),
            notes=(str(data.get("notes") or "").strip() or None),
            inspector_user_id=inspector_user_id if result_val != "pending" else None,
            inspected_at=datetime.now(timezone.utc) if result_val != "pending" else None,
        )
        self._db.add(check)
        self._db.commit()
        return self.get_work_order(tenant, wo.id)

    @staticmethod
    def _serialize_wo(wo: ErpWorkOrder, product_name: str | None) -> dict[str, Any]:
        return {
            "id": str(wo.id),
            "wo_number": wo.wo_number,
            "bom_id": str(wo.bom_id),
            "product_name": product_name,
            "status": wo.status,
            "quantity_planned": float(wo.quantity_planned),
            "quantity_produced": float(wo.quantity_produced),
            "quantity_scrapped": float(wo.quantity_scrapped),
            "scheduled_start": wo.scheduled_start.isoformat() if wo.scheduled_start else None,
            "scheduled_end": wo.scheduled_end.isoformat() if wo.scheduled_end else None,
            "completed_at": wo.completed_at.isoformat() if wo.completed_at else None,
            "notes": wo.notes,
        }
