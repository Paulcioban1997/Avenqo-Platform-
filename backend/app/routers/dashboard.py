from datetime import date
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.app.dependencies.auth import get_tenant_context, require_permission
from backend.app.dependencies.dashboard import get_tenant_dashboard_service
from backend.app.schemas.tenant_dashboard import TenantDashboardResponse
from backend.app.services.tenant_dashboard_service import TenantDashboardService
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=TenantDashboardResponse)
def get_dashboard(
    tenant: TenantContext = Depends(get_tenant_context),
    _: object = Depends(require_permission("data:read")),
    service: TenantDashboardService = Depends(get_tenant_dashboard_service),
    period: Literal[
        "all",
        "last_7_days",
        "last_30_days",
        "current_quarter",
        "dataset_last_30_days",
        "custom",
    ] = "all",
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> TenantDashboardResponse:
    if period == "custom" and (date_from is None or date_to is None or date_from > date_to):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Une plage de dates personnalisée valide (date_from <= date_to) est requise.",
        )
    try:
        payload = (
            service.build(tenant, period)
            if date_from is None and date_to is None
            else service.build(tenant, period, date_from=date_from, date_to=date_to)
        )
        return TenantDashboardResponse.model_validate(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Tenant dashboard generation failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Dashboard temporarily unavailable",
        ) from exc