"""Routes API — AVENQO Phase 9.2B Adaptive « Mon activité » / « My Business »."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.ai.usage.exceptions import AIQuotaExceededError, AIRequestBudgetExceededError
from backend.app.core.permission_grants import effective_permissions
from backend.app.database import get_db
from backend.app.dependencies.ai_chat import get_ai_usage_service
from backend.app.dependencies.auth import (
    CurrentIdentity,
    get_current_identity,
    get_tenant_context,
    require_permission,
)
from backend.app.dependencies.tenant_business import get_tenant_analytics_service
from backend.app.services.my_business_sector_service import MyBusinessSectorService
from backend.app.services.tenant_analytics_service import TenantAnalyticsService
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/my-business", tags=["my-business"])


class SwitchSectorRequest(BaseModel):
    sector_code: str = Field(min_length=2, max_length=64)
    subsector_code: str | None = Field(default=None, max_length=80)
    custom_label: str | None = Field(default=None, max_length=120)


class GenerateSectorProfileRequest(BaseModel):
    sector_description: str = Field(min_length=4, max_length=500)
    locale: str = Field(default="fr", max_length=12)
    persist: bool = Field(default=True)


@router.get("/workspace")
def get_my_business_workspace(
    data_mode: str = Query(default="auto", pattern="^(auto|history|live)$"),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    analytics: TenantAnalyticsService = Depends(get_tenant_analytics_service),
) -> dict[str, Any]:
    """Return the adaptive « Mon activité » workspace tailored to sector, role & permissions (0 AI credits).

    Accessible to every authenticated member of the active company; tabs, financial KPIs,
    daily processes, and proactive alerts are strictly filtered server-side by the user's
    role lens and effective permissions (never escalating privileges).
    """
    return MyBusinessSectorService(db, analytics=analytics).build_workspace(
        tenant,
        identity.user,
        set(effective_permissions(identity.user)),
        data_mode=data_mode,
    )


@router.get("/sectors")
def list_my_business_sectors(
    _: object = Depends(require_permission("data:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List canonical adaptive sector templates and honest connector statuses."""
    sectors = MyBusinessSectorService(db).list_sector_catalog()
    return {"sectors": sectors, "count": len(sectors)}


@router.put("/sector-profile")
def switch_my_business_sector(
    payload: SwitchSectorRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    _: object = Depends(require_permission("company:manage")),
    db: Session = Depends(get_db),
    analytics: TenantAnalyticsService = Depends(get_tenant_analytics_service),
) -> dict[str, Any]:
    """Deterministically switch or customize the company's sector profile (owner/admin only, 0 AI credits)."""
    return MyBusinessSectorService(db, analytics=analytics).switch_sector(
        tenant,
        identity.user,
        set(effective_permissions(identity.user)),
        sector_code=payload.sector_code,
        subsector_code=payload.subsector_code,
        custom_label=payload.custom_label,
    )


@router.post("/sector-profile/generate")
async def generate_my_business_sector_profile(
    payload: GenerateSectorProfileRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    _: object = Depends(require_permission("company:manage")),
    db: Session = Depends(get_db),
    analytics: TenantAnalyticsService = Depends(get_tenant_analytics_service),
    usage_service: Any = Depends(get_ai_usage_service),
) -> dict[str, Any]:
    """Generate a validated adaptive profile for a free-text custom sector via AvenqoAIGateway."""
    try:
        return await MyBusinessSectorService(db, analytics=analytics).generate_custom_sector_profile(
            tenant,
            identity.user,
            set(effective_permissions(identity.user)),
            sector_description=payload.sector_description,
            locale=payload.locale,
            persist=payload.persist,
            usage_service=usage_service,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except (AIQuotaExceededError, AIRequestBudgetExceededError) as exc:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Custom sector generation failed for company %s", tenant.company_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Génération de profil sectoriel temporairement indisponible.",
        ) from exc
