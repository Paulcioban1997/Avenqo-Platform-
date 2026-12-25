"""Routes for Universal Adaptive Business Engine (30 sectors & org positions)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.rate_limit import rate_limit
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.models.base import UserRole
from backend.app.services.adaptive_business_engine_service import AdaptiveBusinessEngineService
from backend.app.services.sector_intelligence_ai_service import (
    HEADCOUNT_BRACKETS,
    SectorIntelligenceAIService,
)
from backend.app.services.tenant_rls import apply_tenant_rls
from shared.worldwide_catalogs import (
    get_catalog_manifest,
    search_countries,
    search_economic_activities,
    search_occupations,
)

router = APIRouter(prefix="/sector-engine", tags=["sector-engine"])
public_worldwide_router = APIRouter(prefix="/sector-engine/worldwide", tags=["sector-engine-public"])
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


# --- Phase 8: Worldwide Catalogs, Hybrid Sector Intelligence AI & Internal Demonstrator ---


class ClassifyActivityRequest(BaseModel):
    description: str = Field(min_length=2, max_length=1500)
    country_code: str | None = Field(default=None, max_length=8)
    locale: str = Field(default="fr", max_length=16)
    allow_ai: bool = True


class RecommendWorkspaceRequest(BaseModel):
    description: str = Field(default="", max_length=2000)
    country_code: str | None = Field(default=None, max_length=8)
    headcount_bracket: str | None = Field(default=None, max_length=32)
    exact_headcount: int | None = Field(default=None, ge=1)
    site_count: int | None = Field(default=1, ge=1)
    org_geography: str | None = Field(default="single_site", max_length=32)
    sector_code: str = Field(default="custom", max_length=64)
    economic_activity_code: str | None = Field(default=None, max_length=32)
    classification_system: str | None = Field(default=None, max_length=32)
    locale: str = Field(default="fr", max_length=16)
    allow_ai: bool = True


class ApplyWorkspaceConfigRequest(BaseModel):
    config_id: UUID | None = None
    departments: list[str] | None = None
    roles: list[dict[str, Any]] | None = None
    headcount_bracket: str | None = Field(default=None, max_length=32)
    exact_headcount: int | None = Field(default=None, ge=1)
    site_count: int | None = Field(default=None, ge=1)
    org_geography: str | None = Field(default=None, max_length=32)
    primary_activity_code: str | None = Field(default=None, max_length=32)
    primary_classification_system: str | None = Field(default=None, max_length=32)
    secondary_activity_codes: list[str] | None = None
    business_description: str | None = Field(default=None, max_length=2000)
    config_mode: str = Field(default="manual", pattern="^(ai_recommended|manual)$")


@public_worldwide_router.get("/manifest")
def worldwide_manifest() -> dict[str, Any]:
    """Return official versioned catalog provenance, counts, and headcount brackets."""
    return {
        **get_catalog_manifest(),
        "headcount_brackets": list(HEADCOUNT_BRACKETS),
    }


@public_worldwide_router.get("/countries")
def worldwide_countries(
    q: str = Query(default="", max_length=120),
    locale: str = Query(default="fr", max_length=16),
    limit: int = Query(default=250, ge=1, le=300),
) -> dict[str, Any]:
    items = search_countries(q, locale=locale, limit=limit)
    return {"count": len(items), "countries": items}


@public_worldwide_router.get("/activities")
def worldwide_activities(
    q: str = Query(default="", max_length=160),
    country: str | None = Query(default=None, max_length=8),
    system: str | None = Query(default=None, max_length=32),
    avenqo_sector: str | None = Query(default=None, max_length=64),
    locale: str = Query(default="fr", max_length=16),
    limit: int = Query(default=40, ge=1, le=200),
) -> dict[str, Any]:
    items = search_economic_activities(
        q,
        country_code=country,
        system=system,
        avenqo_sector=avenqo_sector,
        locale=locale,
        limit=limit,
    )
    return {"count": len(items), "activities": items}


@public_worldwide_router.get("/occupations")
def worldwide_occupations(
    q: str = Query(default="", max_length=160),
    department: str | None = Query(default=None, max_length=64),
    system: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=40, ge=1, le=200),
) -> dict[str, Any]:
    items = search_occupations(q, department=department, system=system, limit=limit)
    return {"count": len(items), "occupations": items}


@router.post(
    "/ai/classify-activity",
    dependencies=[Depends(rate_limit("sector_ai_classify", "rate_limit_ai_per_minute"))],
)
async def ai_classify_activity(
    payload: ClassifyActivityRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return await SectorIntelligenceAIService(db).classify_activity(
        description=payload.description,
        country_code=payload.country_code,
        locale=payload.locale,
        allow_ai=payload.allow_ai,
    )


@router.post(
    "/ai/recommend-workspace",
    dependencies=[Depends(rate_limit("sector_ai_recommend", "rate_limit_ai_per_minute"))],
)
async def ai_recommend_workspace(
    payload: RecommendWorkspaceRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _EDITORS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    return await SectorIntelligenceAIService(db).recommend_workspace(
        company_id=identity.user.company_id,
        description=payload.description,
        country_code=payload.country_code,
        headcount_bracket=payload.headcount_bracket,
        exact_headcount=payload.exact_headcount,
        site_count=payload.site_count,
        org_geography=payload.org_geography,
        sector_code=payload.sector_code,
        economic_activity_code=payload.economic_activity_code,
        classification_system=payload.classification_system,
        locale=payload.locale,
        allow_ai=payload.allow_ai,
        persist_draft=True,
    )


@router.post("/workspace-config/apply")
def apply_workspace_config_route(
    payload: ApplyWorkspaceConfigRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _EDITORS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return SectorIntelligenceAIService(db).apply_workspace_config(
            identity.user.company_id,
            actor_user_id=identity.user.id,
            config_id=payload.config_id,
            departments=payload.departments,
            roles=payload.roles,
            headcount_bracket=payload.headcount_bracket,
            exact_headcount=payload.exact_headcount,
            site_count=payload.site_count,
            org_geography=payload.org_geography,
            primary_activity_code=payload.primary_activity_code,
            primary_classification_system=payload.primary_classification_system,
            secondary_activity_codes=payload.secondary_activity_codes,
            business_description=payload.business_description,
            config_mode=payload.config_mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/workspace-config/rollback/{version}")
def rollback_workspace_config_route(
    version: int,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _EDITORS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return SectorIntelligenceAIService(db).rollback_workspace_config(
            identity.user.company_id,
            version,
            actor_user_id=identity.user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/simulator/preview")
async def simulator_preview_route(
    payload: RecommendWorkspaceRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Stateless internal Sector Demonstrator preview — zero DB mutations & zero tenant side effects."""
    is_platform = bool(getattr(identity.user, "is_platform_admin", False))
    if identity.user.role not in _EDITORS and not is_platform:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    result = await SectorIntelligenceAIService(db).recommend_workspace(
        company_id=None,
        description=payload.description,
        country_code=payload.country_code,
        headcount_bracket=payload.headcount_bracket,
        exact_headcount=payload.exact_headcount,
        site_count=payload.site_count,
        org_geography=payload.org_geography,
        sector_code=payload.sector_code,
        economic_activity_code=payload.economic_activity_code,
        classification_system=payload.classification_system,
        locale=payload.locale,
        allow_ai=payload.allow_ai,
        persist_draft=False,
    )
    result["synthetic_demo"] = True
    return result
