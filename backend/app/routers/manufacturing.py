"""Manufacturing (Fabrication) API router — module entitlement + RBAC + mandatory human QC."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.services.manufacturing_service import ManufacturingError, ManufacturingService
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/manufacturing", tags=["manufacturing"])


def _require(perm: str):
    def dep(
        identity: CurrentIdentity = Depends(get_current_identity),
        db: Session = Depends(get_db),
    ) -> CurrentIdentity:
        if perm not in effective_permissions(identity.user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
        if not ModuleEntitlementService(db).can_use_module(TenantContext(identity.user.company_id), "manufacturing"):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Module Fabrication non activé")
        return identity
    return dep


@router.get("/overview")
def manufacturing_overview(identity: CurrentIdentity = Depends(_require("manufacturing:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    return ManufacturingService(db).overview(TenantContext(identity.user.company_id))


@router.get("/boms")
def list_boms(identity: CurrentIdentity = Depends(_require("manufacturing:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"boms": ManufacturingService(db).list_boms(TenantContext(identity.user.company_id))}


@router.post("/boms", status_code=201)
def create_bom(payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("manufacturing:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ManufacturingService(db).create_bom(TenantContext(identity.user.company_id), payload)
    except ManufacturingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/work-orders")
def list_work_orders(identity: CurrentIdentity = Depends(_require("manufacturing:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"work_orders": ManufacturingService(db).list_work_orders(TenantContext(identity.user.company_id))}


@router.get("/work-orders/{wo_id}")
def get_work_order(wo_id: UUID, identity: CurrentIdentity = Depends(_require("manufacturing:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ManufacturingService(db).get_work_order(TenantContext(identity.user.company_id), wo_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/work-orders", status_code=201)
def create_work_order(payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("manufacturing:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ManufacturingService(db).create_work_order(TenantContext(identity.user.company_id), payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ManufacturingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/work-orders/{wo_id}/output")
def record_work_order_output(wo_id: UUID, payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("manufacturing:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ManufacturingService(db).record_output(TenantContext(identity.user.company_id), wo_id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ManufacturingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/work-orders/{wo_id}/transition")
def transition_work_order(wo_id: UUID, payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("manufacturing:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ManufacturingService(db).transition_wo(TenantContext(identity.user.company_id), wo_id, str(payload.get("status") or ""))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ManufacturingError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/work-orders/{wo_id}/quality-checks", status_code=201)
def add_quality_check(wo_id: UUID, payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("manufacturing:qc")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ManufacturingService(db).add_quality_check(TenantContext(identity.user.company_id), wo_id, identity.user.id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ManufacturingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
