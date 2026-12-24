"""Routes for Transport & Logistics Intelligence (AVENQO Driver & Fleet Dispatch Center)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.models.base import UserRole
from backend.app.services.tenant_rls import apply_tenant_rls
from backend.app.services.transport_intelligence_service import TransportIntelligenceService

router = APIRouter(prefix="/transport", tags=["transport"])
_DISPATCHERS = frozenset({UserRole.OWNER, UserRole.ADMIN, UserRole.MANAGER})


class EldSnapshotRequest(BaseModel):
    driver_user_id: UUID | None = None
    driver_name: str = Field(min_length=2, max_length=160)
    vehicle_code: str = Field(min_length=1, max_length=64)
    duty_status: str = Field(default="OFF", pattern="^(OFF|SB|D|ON|off|sb|d|on)$")
    driving_remaining_minutes: int | None = Field(default=None, ge=0, le=1200)
    on_duty_remaining_minutes: int | None = Field(default=None, ge=0, le=1200)
    break_remaining_minutes: int | None = Field(default=None, ge=0, le=1200)
    cycle_remaining_minutes: int | None = Field(default=None, ge=0, le=5000)
    rest_period_minutes: int | None = Field(default=None, ge=0, le=3000)
    regulatory_regime: str = Field(default="CA_SOUTH_70H_7D", max_length=64)
    source_provider: str = Field(default="manual_snapshot", max_length=64)
    synced_at: datetime | None = None


class DispatchCreateRequest(BaseModel):
    reference: str = Field(min_length=2, max_length=64)
    vehicle_code: str = Field(min_length=1, max_length=64)
    origin_city: str = Field(min_length=2, max_length=120)
    destination_city: str = Field(min_length=2, max_length=120)
    driver_user_id: UUID | None = None
    driver_name: str | None = Field(default=None, max_length=160)
    trailer_code: str | None = Field(default=None, max_length=64)
    origin_lat: float | None = None
    origin_lng: float | None = None
    destination_lat: float | None = None
    destination_lng: float | None = None
    instructions: str | None = Field(default=None, max_length=2000)


class TransportDocumentRequest(BaseModel):
    dispatch_id: UUID
    doc_type: str = Field(pattern="^(BOL|POD|bol|pod)$")
    file_name: str = Field(min_length=2, max_length=255)
    signed_by: str | None = Field(default=None, max_length=160)
    accounting_entry_ref: str | None = Field(default=None, max_length=120)


@router.get("/driver/me")
def driver_me(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Driver sees ONLY their own HOS snapshot, missions, and linked BOL/POD documents."""
    apply_tenant_rls(db, identity.user.company_id)
    return TransportIntelligenceService(db).driver_self_view(identity.user.company_id, identity.user.id)


@router.get("/dispatch/board")
def fleet_dispatch_board(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _DISPATCHERS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Accès réservé au dispatch et à la direction")
    apply_tenant_rls(db, identity.user.company_id)
    return TransportIntelligenceService(db).list_fleet_board(identity.user.company_id)


@router.post("/eld/snapshots", status_code=status.HTTP_201_CREATED)
def ingest_eld_snapshot(
    payload: EldSnapshotRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _DISPATCHERS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    return TransportIntelligenceService(db).upsert_eld_snapshot(
        identity.user.company_id,
        driver_user_id=payload.driver_user_id,
        driver_name=payload.driver_name,
        vehicle_code=payload.vehicle_code,
        duty_status=payload.duty_status,
        driving_remaining_minutes=payload.driving_remaining_minutes,
        on_duty_remaining_minutes=payload.on_duty_remaining_minutes,
        break_remaining_minutes=payload.break_remaining_minutes,
        cycle_remaining_minutes=payload.cycle_remaining_minutes,
        rest_period_minutes=payload.rest_period_minutes,
        regulatory_regime=payload.regulatory_regime,
        source_provider=payload.source_provider,
        synced_at=payload.synced_at,
    )


@router.post("/dispatch", status_code=status.HTTP_201_CREATED)
def create_dispatch(
    payload: DispatchCreateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _DISPATCHERS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    return TransportIntelligenceService(db).create_dispatch(
        identity.user.company_id,
        actor_user_id=identity.user.id,
        reference=payload.reference,
        vehicle_code=payload.vehicle_code,
        origin_city=payload.origin_city,
        destination_city=payload.destination_city,
        driver_user_id=payload.driver_user_id,
        driver_name=payload.driver_name,
        trailer_code=payload.trailer_code,
        origin_lat=payload.origin_lat,
        origin_lng=payload.origin_lng,
        destination_lat=payload.destination_lat,
        destination_lng=payload.destination_lng,
        instructions=payload.instructions,
    )


class DispatchAssignRequest(BaseModel):
    driver_user_id: UUID | None = None
    driver_name: str = Field(min_length=2, max_length=160)
    vehicle_code: str | None = Field(default=None, max_length=64)


@router.post("/dispatch/{dispatch_id}/assign")
def assign_dispatch(
    dispatch_id: UUID,
    payload: DispatchAssignRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Assignation humaine manuelle d'un chauffeur à un chargement (0 crédit IA)."""
    from sqlalchemy import select
    from backend.app.models.sector_engine import TransportDispatch

    if identity.user.role not in _DISPATCHERS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    row = db.scalar(
        select(TransportDispatch).where(
            TransportDispatch.id == dispatch_id,
            TransportDispatch.company_id == identity.user.company_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chargement introuvable")
    if payload.driver_user_id is not None:
        row.driver_user_id = payload.driver_user_id
    if payload.vehicle_code:
        row.vehicle_code = payload.vehicle_code.strip()
    row.status = "assigned"
    note = f"Assigné à {payload.driver_name.strip()}"
    row.instructions = f"{row.instructions} · {note}" if row.instructions else note
    db.commit()
    return {
        "id": str(row.id),
        "reference": row.reference,
        "vehicle_code": row.vehicle_code,
        "status": row.status,
        "driver_name": payload.driver_name.strip(),
        "ai_credits_consumed": 0,
    }


@router.post("/documents", status_code=status.HTTP_201_CREATED)
def attach_transport_document(
    payload: TransportDocumentRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if identity.user.role not in _DISPATCHERS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return TransportIntelligenceService(db).attach_document(
            identity.user.company_id,
            dispatch_id=payload.dispatch_id,
            doc_type=payload.doc_type,
            file_name=payload.file_name,
            signed_by=payload.signed_by,
            accounting_entry_ref=payload.accounting_entry_ref,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
