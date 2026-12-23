"""Routes for Pharmacy Synthetic Prototype (administrative workflow & vision-count review gate)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.models.base import UserRole
from backend.app.services.pharmacy_prototype_service import PharmacyPrototypeService
from backend.app.services.tenant_rls import apply_tenant_rls

router = APIRouter(prefix="/pharmacy", tags=["pharmacy-prototype"])
_PHARMACIST_ROLES = frozenset({UserRole.OWNER, UserRole.ADMIN})


class InventoryItemRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=2, max_length=160)
    on_hand_units: int = Field(ge=0, le=100_000)
    lot_code: str | None = Field(default=None, max_length=64)


class CountRequest(BaseModel):
    units: int = Field(ge=0, le=100_000)


class PrepTaskRequest(BaseModel):
    reference: str = Field(min_length=2, max_length=64)
    notes_admin: str | None = Field(default=None, max_length=1000)


class PrepAdvanceRequest(BaseModel):
    next_stage: str = Field(pattern="^(received|tech_prep|pharmacist_review_required|ready_for_pickup)$")


@router.get("/overview")
def pharmacy_overview(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return PharmacyPrototypeService(db).overview(identity.user.company_id)


@router.post("/inventory", status_code=status.HTTP_201_CREATED)
def create_inventory_item(
    payload: InventoryItemRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return PharmacyPrototypeService(db).create_inventory_item(
        identity.user.company_id,
        sku=payload.sku,
        label=payload.label,
        on_hand_units=payload.on_hand_units,
        lot_code=payload.lot_code,
    )


@router.post("/inventory/{item_id}/vision-proposal")
def propose_vision_count(
    item_id: UUID,
    payload: CountRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return PharmacyPrototypeService(db).propose_vision_count(identity.user.company_id, item_id, payload.units)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/inventory/{item_id}/confirm-count")
def confirm_human_count(
    item_id: UUID,
    payload: CountRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return PharmacyPrototypeService(db).confirm_human_count(
            identity.user.company_id, item_id, identity.user.id, payload.units
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/prep-tasks", status_code=status.HTTP_201_CREATED)
def create_prep_task(
    payload: PrepTaskRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return PharmacyPrototypeService(db).create_prep_task(
        identity.user.company_id, reference=payload.reference, notes_admin=payload.notes_admin
    )


@router.post("/prep-tasks/{task_id}/advance")
def advance_prep_task(
    task_id: UUID,
    payload: PrepAdvanceRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    is_pharmacist = identity.user.role in _PHARMACIST_ROLES
    try:
        return PharmacyPrototypeService(db).advance_prep_task(
            identity.user.company_id,
            task_id,
            next_stage=payload.next_stage,
            actor_user_id=identity.user.id,
            is_authorized_pharmacist=is_pharmacist,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
