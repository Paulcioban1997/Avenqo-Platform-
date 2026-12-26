"""Routes API — AVENQO Phase 9.2 Proactive Business Intelligence."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.ai.usage.exceptions import AIQuotaExceededError, AIRequestBudgetExceededError
from backend.app.database import get_db
from backend.app.dependencies.ai_chat import get_ai_usage_service
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context, require_permission
from backend.app.dependencies.tenant_business import get_tenant_analytics_service
from backend.app.services.proactive_intelligence_service import ProactiveIntelligenceService
from backend.app.services.tenant_analytics_service import TenantAnalyticsService
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/intelligence/proactive", tags=["proactive-intelligence"])


@router.get("")
def get_proactive_briefing(
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    _: object = Depends(require_permission("data:read")),
    db: Session = Depends(get_db),
    analytics: TenantAnalyticsService = Depends(get_tenant_analytics_service),
) -> dict[str, Any]:
    """Deterministic proactive briefing (0 AI credits consumed)."""
    try:
        return ProactiveIntelligenceService(db, analytics=analytics).build_briefing(tenant, identity.user)
    except Exception as exc:
        logger.exception("Proactive briefing failed for company %s", tenant.company_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Proactive intelligence temporarily unavailable",
        ) from exc


@router.post("/synthesize")
async def synthesize_proactive_briefing(
    locale: str = Query(default="fr", max_length=12),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    _: object = Depends(require_permission("data:read")),
    db: Session = Depends(get_db),
    analytics: TenantAnalyticsService = Depends(get_tenant_analytics_service),
    usage_service=Depends(get_ai_usage_service),
) -> dict[str, Any]:
    """Opt-in generative synthesis via AvenqoAIGateway (metered & budgeted)."""
    try:
        return await ProactiveIntelligenceService(db, analytics=analytics).synthesize_briefing(
            tenant,
            identity.user,
            locale=locale,
            usage_service=usage_service,
        )
    except (AIQuotaExceededError, AIRequestBudgetExceededError) as exc:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("Proactive AI synthesis failed for company %s", tenant.company_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Synthèse IA temporairement indisponible.",
        ) from exc
