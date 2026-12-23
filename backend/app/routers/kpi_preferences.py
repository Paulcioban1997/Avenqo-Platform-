"""Routes API de personnalisation des KPI (Tableau de bord & Comptabilité)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.cache import tenant_cache
from backend.app.core.permission_grants import effective_permissions
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.services.dynamic_kpi_engine import KPIPreferencesService
from backend.app.services.kpi_intelligence_service import KPIIntelligenceService
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/kpi-preferences", tags=["kpi-preferences"])

SupportedModule = Literal[
    "dashboard",
    "global",
    "live",
    "retail",
    "accounting",
    "hr",
    "crm",
    "marketing",
    "voice",
    "ocr",
    "team",
    "contracts",
    "connections",
]


class UpdateKPIPreferencesRequest(BaseModel):
    preset: str | None = None
    enabled_keys: list[str] | None = None
    disabled_keys: list[str] | None = None
    order: list[str] | None = Field(default=None, max_length=60)
    apply_to_organization: bool = False


def _ensure_module_access(identity: CurrentIdentity, module_name: SupportedModule, *, write: bool) -> None:
    held = set(effective_permissions(identity.user))
    is_admin = bool(getattr(identity.user, "is_platform_admin", False))
    if is_admin:
        return
    if module_name == "accounting":
        if not ({"accounting:read", "accounting:write"} & held):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission comptabilité requise")
    elif module_name in {"dashboard", "global", "live", "retail", "connections"}:
        if "data:read" not in held and str(getattr(identity.user.role, "value", identity.user.role)).lower() not in {"owner", "admin"}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission lecture requise")
    # Personal layout updates are allowed for authorized module viewers.
    _ = write


@router.get("/{module_name}/snapshot")
def get_kpi_snapshot(
    module_name: SupportedModule,
    period: Literal["7d", "30d", "90d", "all"] = Query(default="30d"),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _ensure_module_access(identity, module_name, write=False)
    return KPIIntelligenceService(db).build_snapshot(
        tenant.company_id,
        identity.user.id,
        module_name,
        period=period,
    )


@router.get("/{module_name}")
def get_kpi_preferences(
    module_name: SupportedModule,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _ensure_module_access(identity, module_name, write=False)
    return KPIPreferencesService(db).get_preferences(
        tenant.company_id,
        identity.user.id,
        module_name,
    )


@router.put("/{module_name}")
def update_kpi_preferences(
    module_name: SupportedModule,
    payload: UpdateKPIPreferencesRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _ensure_module_access(identity, module_name, write=True)
    held = set(effective_permissions(identity.user))
    can_org_wide = bool(
        getattr(identity.user, "is_platform_admin", False)
        or "modules:manage" in held
        or "accounting:write" in held
        or str(getattr(identity.user.role, "value", identity.user.role)).lower() in {"owner", "admin"}
    )
    if payload.apply_to_organization and not can_org_wide:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Seul un administrateur peut modifier la configuration KPI par défaut de l'organisation.",
        )
    saved = KPIPreferencesService(db).save_preferences(
        tenant.company_id,
        identity.user.id,
        module_name,
        preset=payload.preset,
        enabled_keys=payload.enabled_keys,
        disabled_keys=payload.disabled_keys,
        order=payload.order,
        apply_to_organization=payload.apply_to_organization,
    )
    tenant_cache.invalidate_tenant(tenant.company_id)
    return saved
