"""Pharmacy Synthetic Prototype Service.

STRICT REGULATORY SAFEGUARDS:
- Uses ONLY synthetic prototype data (`is_synthetic_prototype = True`).
- NO medical diagnosis, drug selection, dosage calculation, or automatic dispensing authorization.
- Vision-assisted inventory count proposes a value requiring MANDATORY human confirmation.
- Prescription prep queue strictly requires human pharmacist validation before `ready_for_pickup`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.sector_engine import PharmacyInventoryItem, PharmacyPrepTask

REGULATORY_NOTICE = (
    "Prototype strictement synthétique et administratif. Aucun diagnostic, choix de médicament, "
    "calcul de posologie ni autorisation automatique de délivrance."
)

ALLOWED_STAGES = ("received", "tech_prep", "pharmacist_review_required", "ready_for_pickup")


class PharmacyPrototypeService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def overview(self, company_id: UUID) -> dict[str, Any]:
        items = list(
            self._db.scalars(
                select(PharmacyInventoryItem)
                .where(PharmacyInventoryItem.company_id == company_id)
                .order_by(PharmacyInventoryItem.sku)
            ).all()
        )
        tasks = list(
            self._db.scalars(
                select(PharmacyPrepTask)
                .where(PharmacyPrepTask.company_id == company_id)
                .order_by(PharmacyPrepTask.created_at.desc())
            ).all()
        )
        return {
            "is_synthetic_prototype": True,
            "regulatory_notice": REGULATORY_NOTICE,
            "summary": {
                "inventory_items": len(items),
                "pending_human_counts": sum(1 for i in items if i.vision_count_status == "pending_human_review"),
                "prep_tasks_open": sum(1 for t in tasks if t.workflow_stage != "ready_for_pickup"),
                "awaiting_pharmacist_review": sum(1 for t in tasks if t.workflow_stage == "pharmacist_review_required"),
            },
            "inventory": [self._serialize_item(i) for i in items],
            "prep_queue": [self._serialize_task(t) for t in tasks],
        }

    def propose_vision_count(self, company_id: UUID, item_id: UUID, proposed_count: int) -> dict[str, Any]:
        item = self._db.scalar(
            select(PharmacyInventoryItem).where(PharmacyInventoryItem.id == item_id, PharmacyInventoryItem.company_id == company_id)
        )
        if item is None:
            raise ValueError("Article introuvable")
        # NEVER auto-adjust on_hand_units without explicit human confirmation!
        item.proposed_vision_count = max(0, int(proposed_count))
        item.vision_count_status = "pending_human_review"
        self._db.commit()
        return self._serialize_item(item)

    def confirm_human_count(self, company_id: UUID, item_id: UUID, actor_user_id: UUID, confirmed_units: int) -> dict[str, Any]:
        item = self._db.scalar(
            select(PharmacyInventoryItem).where(PharmacyInventoryItem.id == item_id, PharmacyInventoryItem.company_id == company_id)
        )
        if item is None:
            raise ValueError("Article introuvable")
        item.on_hand_units = max(0, int(confirmed_units))
        item.proposed_vision_count = None
        item.vision_count_status = "confirmed"
        item.last_confirmed_by_user_id = actor_user_id
        self._db.commit()
        return self._serialize_item(item)

    def create_inventory_item(self, company_id: UUID, *, sku: str, label: str, on_hand_units: int, lot_code: str | None = None) -> dict[str, Any]:
        item = PharmacyInventoryItem(
            company_id=company_id,
            sku=sku.strip(),
            label=label.strip(),
            lot_code=lot_code.strip() if lot_code else None,
            on_hand_units=max(0, int(on_hand_units)),
            is_synthetic_prototype=True,
        )
        self._db.add(item)
        self._db.commit()
        return self._serialize_item(item)

    def create_prep_task(self, company_id: UUID, *, reference: str, notes_admin: str | None = None) -> dict[str, Any]:
        task = PharmacyPrepTask(
            company_id=company_id,
            reference=reference.strip(),
            workflow_stage="received",
            notes_admin=notes_admin,
            is_synthetic_prototype=True,
        )
        self._db.add(task)
        self._db.commit()
        return self._serialize_task(task)

    def advance_prep_task(
        self,
        company_id: UUID,
        task_id: UUID,
        *,
        next_stage: str,
        actor_user_id: UUID,
        is_authorized_pharmacist: bool,
    ) -> dict[str, Any]:
        if next_stage not in ALLOWED_STAGES:
            raise ValueError("Étape administrative invalide")
        task = self._db.scalar(
            select(PharmacyPrepTask).where(PharmacyPrepTask.id == task_id, PharmacyPrepTask.company_id == company_id)
        )
        if task is None:
            raise ValueError("Tâche introuvable")
        if next_stage == "ready_for_pickup" and not is_authorized_pharmacist:
            raise PermissionError("La validation humaine finale requiert un pharmacien autorisé")
        task.workflow_stage = next_stage
        if next_stage == "ready_for_pickup":
            task.reviewed_by_pharmacist_user_id = actor_user_id
            task.reviewed_at = datetime.now(timezone.utc)
        self._db.commit()
        return self._serialize_task(task)

    @staticmethod
    def _serialize_item(item: PharmacyInventoryItem) -> dict[str, Any]:
        return {
            "id": str(item.id),
            "sku": item.sku,
            "label": item.label,
            "lot_code": item.lot_code,
            "on_hand_units": item.on_hand_units,
            "proposed_vision_count": item.proposed_vision_count,
            "vision_count_status": item.vision_count_status,
            "is_synthetic_prototype": True,
        }

    @staticmethod
    def _serialize_task(task: PharmacyPrepTask) -> dict[str, Any]:
        return {
            "id": str(task.id),
            "reference": task.reference,
            "workflow_stage": task.workflow_stage,
            "notes_admin": task.notes_admin,
            "is_synthetic_prototype": True,
            "reviewed_at": task.reviewed_at.isoformat() if task.reviewed_at else None,
        }
