"""Company AI analysis mode, bound to the JWT tenant.

GET/PUT /api/v1/company/ai-analysis never read a company id from the request.
Automatic connector evaluation runs only in proactive mode. On-demand
evaluation is an explicit owner or admin action.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config.settings import get_settings
from backend.app.database import get_db
from backend.app.database.session import get_session_factory
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.dependencies.training import get_training_dispatcher
from backend.app.models.base import UserRole
from backend.app.models.company import Company
from backend.app.services.ai_analysis_mode import (
    AIAnalysisModeError,
    ai_analysis_profile,
    company_allows_manual_ai_analysis,
    set_ai_analysis_mode,
)
from backend.app.services.connector_ai_evaluation_service import ConnectorAIEvaluationService
from backend.app.services.training_dispatcher import TrainingDispatcher
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/company", tags=["company-ai-analysis"])
_EDITORS = frozenset({UserRole.OWNER, UserRole.ADMIN})


class AIAnalysisModeUpdate(BaseModel):
    mode: str = Field(min_length=4, max_length=32)


def _identity_for(tenant: TenantContext, identity: CurrentIdentity) -> CurrentIdentity:
    if tenant.company_id != identity.user.company_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Contexte tenant invalide")
    return identity


def _require_editor(identity: CurrentIdentity) -> None:
    if identity.user.role not in _EDITORS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")


def _payload(db: Session, tenant: TenantContext, identity: CurrentIdentity) -> dict[str, Any]:
    company = db.get(Company, tenant.company_id)
    payload = ai_analysis_profile(company)
    payload["can_edit"] = identity.user.role in _EDITORS
    return payload


@router.get("/ai-analysis")
def read_ai_analysis_mode(
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _payload(db, tenant, _identity_for(tenant, identity))


@router.put("/ai-analysis")
def write_ai_analysis_mode(
    payload: AIAnalysisModeUpdate,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    identity = _identity_for(tenant, identity)
    _require_editor(identity)
    try:
        set_ai_analysis_mode(
            db,
            tenant.company_id,
            payload.mode,
            actor_user_id=identity.user.id,
        )
        db.commit()
    except AIAnalysisModeError as exc:
        db.rollback()
        code = str(exc)
        status_code = status.HTTP_404_NOT_FOUND if code == "company_not_found" else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(status_code=status_code, detail=code) from exc
    return _payload(db, tenant, identity)


@router.post("/ai-analysis/evaluate")
def evaluate_ai_analysis_now(
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
    session_factory: sessionmaker = Depends(get_session_factory),
    dispatcher: TrainingDispatcher = Depends(get_training_dispatcher),
) -> dict[str, Any]:
    identity = _identity_for(tenant, identity)
    _require_editor(identity)
    company = db.get(Company, tenant.company_id)
    profile = ai_analysis_profile(company)
    if not company_allows_manual_ai_analysis(profile["mode"]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="ai_analysis_classic",
        )
    settings = get_settings()
    claimed = ConnectorAIEvaluationService(
        session_factory,
        dispatcher,
        lease_seconds=settings.connector_ai_evaluation_lease_seconds,
        batch_size=settings.connector_ai_evaluation_batch_size,
        max_attempts=settings.connector_ai_evaluation_max_attempts,
        backoff_seconds=settings.connector_ai_evaluation_backoff_seconds,
    ).run_due_for_company(tenant.company_id)
    return {"claimed": claimed, "status": "ok", "mode": profile["mode"]}
