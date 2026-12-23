"""Company sector profile API, bound to the JWT tenant.

GET/PUT /api/v1/company/sector-profile and the suggestion actions never read a
company id from the request: the tenant comes from the authenticated session.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.models.base import UserRole
from backend.app.services.company_sector_profile import (
    MAX_SECONDARY_SECTORS,
    CompanySectorError,
    company_sector_profile,
    declare_company_sectors,
    resolve_suggestion,
)
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/company", tags=["company-sector"])
_PROFILE_EDITORS = frozenset({UserRole.OWNER, UserRole.ADMIN})
_NOT_FOUND = {"suggestion_not_found", "company_not_found"}


class CompanySectorProfileUpdate(BaseModel):
    primary_code: str = Field(min_length=2, max_length=64)
    secondary_codes: list[str] = Field(default_factory=list, max_length=MAX_SECONDARY_SECTORS)
    custom_name: str | None = Field(default=None, max_length=120)
    subsector_code: str | None = Field(default=None, max_length=80)


def _identity_for(tenant: TenantContext, identity: CurrentIdentity) -> CurrentIdentity:
    if tenant.company_id != identity.user.company_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Contexte tenant invalide")
    return identity


def _require_editor(identity: CurrentIdentity) -> None:
    if identity.user.role not in _PROFILE_EDITORS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")


def _profile(db: Session, tenant: TenantContext, identity: CurrentIdentity) -> dict[str, Any]:
    payload = company_sector_profile(db, tenant.company_id)
    payload["can_edit"] = identity.user.role in _PROFILE_EDITORS
    return payload


def _error(exc: CompanySectorError) -> HTTPException:
    code = str(exc)
    if code in _NOT_FOUND:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=code)
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=code)


@router.get("/sector-profile")
def read_sector_profile(
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _profile(db, tenant, _identity_for(tenant, identity))


@router.put("/sector-profile")
def write_sector_profile(
    payload: CompanySectorProfileUpdate,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    identity = _identity_for(tenant, identity)
    _require_editor(identity)
    try:
        declare_company_sectors(
            db,
            tenant.company_id,
            primary_code=payload.primary_code,
            secondary_codes=payload.secondary_codes,
            source="settings",
            custom_name=payload.custom_name,
            actor_user_id=identity.user.id,
            subsector_code=payload.subsector_code,
        )
    except CompanySectorError as exc:
        db.rollback()
        raise _error(exc) from exc
    db.commit()
    return _profile(db, tenant, identity)


def _resolve(accept: bool, suggestion_id: UUID, tenant: TenantContext, identity: CurrentIdentity, db: Session) -> dict[str, Any]:
    identity = _identity_for(tenant, identity)
    _require_editor(identity)
    try:
        resolve_suggestion(db, tenant.company_id, suggestion_id, accept=accept, actor_user_id=identity.user.id)
    except CompanySectorError as exc:
        db.rollback()
        raise _error(exc) from exc
    db.commit()
    return _profile(db, tenant, identity)


@router.post("/sector-profile/suggestions/{suggestion_id}/accept")
def accept_sector_suggestion(
    suggestion_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _resolve(True, suggestion_id, tenant, identity, db)


@router.post("/sector-profile/suggestions/{suggestion_id}/dismiss")
def dismiss_sector_suggestion(
    suggestion_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _resolve(False, suggestion_id, tenant, identity, db)
