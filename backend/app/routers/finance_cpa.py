"""CPA portal contract; intentionally not mounted until RLS + consent tests pass."""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.core.platform_privacy import require_business_identity
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.models.finance_accountant_mandate import FinanceAccountantMandate
from backend.app.services.finance_cpa_mandate import invite_existing_accountant, accept_portal_invitation, read_portal_movements, revoke_mandate, list_portal_mandates, list_portal_periods, list_owner_mandates
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/finance-cpa", tags=["finance-cpa"])


class InviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accountant_id: UUID
    duration_days: int = Field(strict=True,ge=1,le=365)
    request_key: str = Field(min_length=1,max_length=128)


class InvitationRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company_id: UUID
    mandate_id: UUID


class ReportRequest(InvitationRef):
    period_id: UUID


def _identity(identity: CurrentIdentity) -> None:
    require_business_identity(identity.user)
    if identity.auth_session is None or identity.user.email_verified_at is None:
        raise HTTPException(status_code=403, detail="cpa_access_denied")


def _mandate_response(row: FinanceAccountantMandate) -> dict:
    return {"mandate_id":str(row.id),"company_id":str(row.company_id),"starts_at":row.starts_at.isoformat(),
        "expires_at":row.expires_at.isoformat(),"accepted":row.accepted_at is not None,"revoked":row.revoked_at is not None}


def _deny(db: Session, exc: ValueError) -> HTTPException:
    db.rollback()
    # Do not expose whether a foreign account, mandate, company or period exists.
    return HTTPException(status_code=409 if str(exc)=="mandate_idempotency_conflict" else 403, detail="cpa_access_denied")


@router.post("/mandates", status_code=201)
def invite(payload: InviteRequest, identity: CurrentIdentity = Depends(get_current_identity), db: Session = Depends(get_db)) -> dict:
    _identity(identity)
    now=datetime.now(timezone.utc)
    if not ModuleEntitlementService(db).can_use_module(TenantContext(company_id=identity.company_id,user_id=identity.user_id),"accounting"):
        raise HTTPException(status_code=403,detail="cpa_access_denied")
    try:
        # The acceptance window is bounded and computed by the server. The
        # service must preserve the original expiry for identical retry input.
        row=invite_existing_accountant(db,company_id=identity.company_id,owner_id=identity.user_id,
            accountant_id=payload.accountant_id,duration_days=payload.duration_days,request_key=payload.request_key,now=now)
        response=_mandate_response(row);db.commit();return response
    except ValueError as exc:
        raise _deny(db,exc) from exc


@router.post("/accept")
def accept(payload: InvitationRef, identity: CurrentIdentity = Depends(get_current_identity), db: Session = Depends(get_db)) -> dict:
    _identity(identity)
    try:
        row=accept_portal_invitation(db,source_company_id=identity.company_id,company_id=payload.company_id,
            actor_id=identity.user_id,mandate_id=payload.mandate_id,now=datetime.now(timezone.utc))
        response=_mandate_response(row);db.commit();return response
    except ValueError as exc:
        raise _deny(db,exc) from exc


@router.get("/mandates")
def owner_mandates(offset: int = Query(default=0, ge=0), limit: int = Query(default=25, ge=1, le=50),
                   identity: CurrentIdentity = Depends(get_current_identity), db: Session = Depends(get_db)) -> dict:
    _identity(identity)
    try:
        return list_owner_mandates(db, company_id=identity.company_id, owner_id=identity.user_id,
                                   now=datetime.now(timezone.utc), offset=offset, limit=limit)
    except ValueError as exc:
        raise _deny(db,exc) from exc


@router.post("/reports/financial-movements")
def report(payload: ReportRequest, identity: CurrentIdentity = Depends(get_current_identity), db: Session = Depends(get_db)) -> dict:
    _identity(identity)
    try:
        response=read_portal_movements(db,source_company_id=identity.company_id,company_id=payload.company_id,
            actor_id=identity.user_id,mandate_id=payload.mandate_id,period_id=payload.period_id,now=datetime.now(timezone.utc))
        db.commit();return response
    except ValueError as exc:
        raise _deny(db,exc) from exc


@router.post("/mandates/{mandate_id}/revoke")
def revoke(mandate_id: UUID, identity: CurrentIdentity = Depends(get_current_identity), db: Session = Depends(get_db)) -> dict:
    _identity(identity)
    try:
        row=revoke_mandate(db,company_id=identity.company_id,mandate_id=mandate_id,owner_id=identity.user_id,now=datetime.now(timezone.utc))
        response=_mandate_response(row);db.commit();return response
    except ValueError as exc:
        raise _deny(db,exc) from exc


@router.get("/my-mandates")
def my_mandates(offset: int=Query(default=0,ge=0),limit: int=Query(default=25,ge=1,le=50),
                identity: CurrentIdentity=Depends(get_current_identity),db: Session=Depends(get_db)) -> dict:
    _identity(identity)
    try:
        return list_portal_mandates(db,source_company_id=identity.company_id,actor_id=identity.user_id,
            now=datetime.now(timezone.utc),offset=offset,limit=limit)
    except ValueError as exc:
        raise _deny(db,exc) from exc


@router.post("/periods")
def periods(payload: InvitationRef, offset: int=Query(default=0,ge=0),limit: int=Query(default=25,ge=1,le=50),
            identity: CurrentIdentity=Depends(get_current_identity),db: Session=Depends(get_db)) -> dict:
    _identity(identity)
    try:
        response=list_portal_periods(db,source_company_id=identity.company_id,company_id=payload.company_id,
            actor_id=identity.user_id,mandate_id=payload.mandate_id,now=datetime.now(timezone.utc),offset=offset,limit=limit)
        db.commit();return response
    except ValueError as exc:
        raise _deny(db,exc) from exc
