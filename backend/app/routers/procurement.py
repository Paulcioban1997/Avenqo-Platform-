"""Procurement (Approvisionnement) API router — module entitlement + RBAC + tenant RLS."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.procurement_service import ProcurementError, ProcurementService
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/procurement", tags=["procurement"])


def _require(perm: str):
    def dep(
        identity: CurrentIdentity = Depends(get_current_identity),
        db: Session = Depends(get_db),
    ) -> CurrentIdentity:
        if perm not in effective_permissions(identity.user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
        if not ModuleEntitlementService(db).can_use_module(TenantContext(identity.user.company_id), "procurement"):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Module Approvisionnement non activé")
        return identity
    return dep


@router.get("/overview")
def procurement_overview(identity: CurrentIdentity = Depends(_require("procurement:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    return ProcurementService(db).overview(TenantContext(identity.user.company_id))


@router.get("/suppliers")
def list_suppliers(identity: CurrentIdentity = Depends(_require("procurement:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"suppliers": ProcurementService(db).list_suppliers(TenantContext(identity.user.company_id))}


@router.post("/suppliers", status_code=201)
def create_supplier(payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("procurement:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ProcurementService(db).create_supplier(TenantContext(identity.user.company_id), payload)
    except ProcurementError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/purchase-orders")
def list_purchase_orders(identity: CurrentIdentity = Depends(_require("procurement:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"purchase_orders": ProcurementService(db).list_purchase_orders(TenantContext(identity.user.company_id))}


@router.get("/purchase-orders/{po_id}")
def get_purchase_order(po_id: UUID, identity: CurrentIdentity = Depends(_require("procurement:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ProcurementService(db).get_purchase_order(TenantContext(identity.user.company_id), po_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/purchase-orders", status_code=201)
def create_purchase_order(payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("procurement:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ProcurementService(db).create_purchase_order(TenantContext(identity.user.company_id), identity.user.id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProcurementError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/purchase-orders/{po_id}/transition")
def transition_purchase_order(po_id: UUID, payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("procurement:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    target = str(payload.get("status") or "").strip().lower()
    if target == "approved" and "procurement:approve" not in effective_permissions(identity.user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission d'approbation requise")
    try:
        return ProcurementService(db).transition_po(TenantContext(identity.user.company_id), po_id, target, actor_user_id=identity.user.id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProcurementError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/purchase-orders/{po_id}/receive")
def receive_purchase_order(po_id: UUID, payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("procurement:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ProcurementService(db).receive_goods(TenantContext(identity.user.company_id), po_id, identity.user.id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProcurementError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
