"""Routes for Universal Adaptive Business Engine (30 sectors & org positions)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.models.base import UserRole
from backend.app.services.adaptive_business_engine_service import AdaptiveBusinessEngineService
from backend.app.services.tenant_rls import apply_tenant_rls

router = APIRouter(prefix="/sector-engine", tags=["sector-engine"])
_EDITORS = frozenset({UserRole.OWNER, UserRole.ADMIN})


class ConfigUpdateRequest(BaseModel):
    enabled_features: list[str] | None = None
    kpi_keys: list[str] | None = None
    procedures: list[str] | None = None
    ai_context_notes: str | None = Field(default=None, max_length=2000)
    subsector_code: str | None = Field(default=None, max_length=80)


class PositionCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    site_name: str | None = Field(default=None, max_length=120)
    reports_to_position_id: UUID | None = None
    missions: list[str] = Field(default_factory=list)
    scoped_permissions: list[str] = Field(default_factory=list)
    assigned_user_id: UUID | None = None


@router.get("/catalog")
def get_sector_catalog(db: Session = Depends(get_db)) -> dict[str, Any]:
    return AdaptiveBusinessEngineService(db).catalog()


@router.get("/config")
def get_company_sector_config(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return AdaptiveBusinessEngineService(db).get_company_config(identity.user.company_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put("/config")
def update_company_sector_config(
    payload: ConfigUpdateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _EDITORS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    return AdaptiveBusinessEngineService(db).update_company_config(
        identity.user.company_id,
        actor_user_id=identity.user.id,
        enabled_features=payload.enabled_features,
        kpi_keys=payload.kpi_keys,
        procedures=payload.procedures,
        ai_context_notes=payload.ai_context_notes,
        subsector_code=payload.subsector_code,
    )


@router.get("/positions")
def list_org_positions(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return {"positions": AdaptiveBusinessEngineService(db).list_positions(identity.user.company_id)}


@router.post("/positions", status_code=status.HTTP_201_CREATED)
def create_org_position(
    payload: PositionCreateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _EDITORS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return AdaptiveBusinessEngineService(db).create_position(
            identity.user.company_id,
            title=payload.title,
            department=payload.department,
            site_name=payload.site_name,
            reports_to_position_id=payload.reports_to_position_id,
            missions=payload.missions,
            scoped_permissions=payload.scoped_permissions,
            assigned_user_id=payload.assigned_user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
