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


class EnterpriseConfigUpdateRequest(BaseModel):
    org_structure: str | None = Field(
        default=None,
        pattern="^(solo|team_manager|hierarchical_departments|multidivisional)$",
    )
    departments: list[str] | None = None
    divisions: list[str] | None = None
    sites: list[dict[str, Any]] | None = None
    site_organization: str | None = Field(
        default=None,
        pattern="^(single_site|multi_site|international)$",
    )
    work_mode: str | None = Field(
        default=None,
        pattern="^(onsite|remote|hybrid_mobile)$",
    )
    approval_workflows: list[dict[str, Any]] | None = None
    business_processes: list[str] | None = None
    deferred_setup: bool | None = None
    customizations_locked: bool | None = None


@router.get("/templates")
def list_sector_templates_route(db: Session = Depends(get_db)) -> dict[str, Any]:
    return AdaptiveBusinessEngineService(db).list_templates()


@router.get("/templates/{sector_code}")
def get_sector_template_route(sector_code: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    return AdaptiveBusinessEngineService(db).get_template(sector_code)


@router.get("/enterprise-config")
def get_enterprise_config_route(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return AdaptiveBusinessEngineService(db).get_enterprise_config(identity.user.company_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put("/enterprise-config")
def update_enterprise_config_route(
    payload: EnterpriseConfigUpdateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _EDITORS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return AdaptiveBusinessEngineService(db).save_enterprise_config(
            identity.user.company_id,
            actor_user_id=identity.user.id,
            org_structure=payload.org_structure,
            departments=payload.departments,
            divisions=payload.divisions,
            sites=payload.sites,
            site_organization=payload.site_organization,
            work_mode=payload.work_mode,
            approval_workflows=payload.approval_workflows,
            business_processes=payload.business_processes,
            deferred_setup=payload.deferred_setup,
            customizations_locked=payload.customizations_locked,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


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
