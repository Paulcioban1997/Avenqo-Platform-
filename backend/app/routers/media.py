from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.dependencies.subscription import require_active_subscription
from backend.app.services.media_generation_service import MediaGenerationService, MediaUnavailableError, MediaQuotaError, generation_kind
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/media", tags=["media"])


def _require_module_permission(db: Session, tenant: TenantContext, identity: CurrentIdentity, module: str, *, generate: bool = False) -> None:
    if not ModuleEntitlementService(db).can_use_module(tenant, module):
        raise HTTPException(403, {"code": "module_inactive", "module": module})
    required = {f"{module}:read"}
    if generate:
        required.add("ai:use")
    if not required.issubset(effective_permissions(identity.user)):
        raise HTTPException(403, {"code": "permission_denied", "module": module})


class GenerateRequest(BaseModel):
    prompt: str = Field(min_length=8, max_length=4000)
    kind: str = "marketing_text"
    period: str = Field(default="all", max_length=32)
    date_from: date | None = None
    date_to: date | None = None


def _service(db: Session = Depends(get_db)) -> MediaGenerationService:
    return MediaGenerationService(db)


@router.get("/generations")
def history(
    module: Literal["marketing", "media"],
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: MediaGenerationService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> list[dict]:
    _require_module_permission(db, tenant, identity, module)
    return [
        {
            "id": str(row.id),
            "kind": generation_kind(row.kind),
            "module": module,
            "prompt": row.prompt,
            "output_text": row.output_text,
            "provider": row.provider,
            "credits_used": row.credits_used,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in service.history(identity.user, module=module)
    ]


@router.post("/generations", status_code=201)
def generate(
    payload: GenerateRequest,
    module: Literal["marketing", "media"],
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: MediaGenerationService = Depends(_service),
    _: None = Depends(require_active_subscription),
) -> dict:
    _require_module_permission(db, tenant, identity, module, generate=True)
    try:
        row = service.generate(identity.user, payload.prompt, payload.kind, module=module, period_key=payload.period, date_from=payload.date_from, date_to=payload.date_to)
    except MediaQuotaError as exc:
        raise HTTPException(402, str(exc)) from exc
    except MediaUnavailableError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {
        "id": str(row.id),
        "output_text": row.output_text,
        "provider": row.provider,
        "credits_used": row.credits_used,
    }
