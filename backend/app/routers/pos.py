"""FastAPI router for Universal POS & Restaurant Intelligence (no 12th module)."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.connectors.pos.square import SquarePosAdapter
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.models.pos_connector import PosConnection
from backend.app.services.pos_intelligence_service import PosIntelligenceService

router = APIRouter(prefix="/pos", tags=["pos"])


class CreatePosConnectionRequest(BaseModel):
    provider: str = Field(..., min_length=2, max_length=64)
    display_name: str = Field(..., min_length=2, max_length=160)
    environment: str = Field(default="sandbox", pattern="^(sandbox|production)$")
    external_merchant_id: str | None = Field(default=None, max_length=160)


class ReconcileRequest(BaseModel):
    connection_id: UUID | None = None


def _require_company(identity: CurrentIdentity) -> UUID:
    if not identity.user.company_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Company context required")
    return identity.user.company_id


@router.get("/catalog")
def get_pos_catalog(identity: CurrentIdentity = Depends(get_current_identity), db: Session = Depends(get_db)):
    _require_company(identity)
    return {"providers": PosIntelligenceService(db).catalog()}


@router.get("/connections")
def list_pos_connections(identity: CurrentIdentity = Depends(get_current_identity), db: Session = Depends(get_db)):
    company_id = _require_company(identity)
    return {"connections": PosIntelligenceService(db).list_connections(company_id)}


@router.post("/connections", status_code=status.HTTP_201_CREATED)
def create_pos_connection(
    body: CreatePosConnectionRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    company_id = _require_company(identity)
    try:
        return PosIntelligenceService(db).create_connection(
            company_id=company_id,
            provider=body.provider,
            display_name=body.display_name,
            environment=body.environment,
            external_merchant_id=body.external_merchant_id,
            created_by_user_id=identity.user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/oauth/{provider}/start")
def start_pos_oauth(
    provider: str,
    redirect_uri: str = Query(..., min_length=10),
    environment: str = Query(default="sandbox", pattern="^(sandbox|production)$"),
    identity: CurrentIdentity = Depends(get_current_identity),
):
    _require_company(identity)
    if provider.lower() != "square":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OAuth live self-serve is currently MVP 1 for Square POS only (got: {provider}).",
        )
    adapter = SquarePosAdapter()
    if not adapter.is_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Square Developer credentials (SQUARE_APPLICATION_ID / SQUARE_APPLICATION_SECRET) are not configured.",
        )
    state = secrets.token_urlsafe(24)
    return {
        "provider": "square",
        "environment": environment,
        "state": state,
        "authorize_url": adapter.build_oauth_authorize_url(state=state, redirect_uri=redirect_uri, environment=environment),
    }


@router.post("/connections/{connection_id}/import")
async def import_pos_file(
    connection_id: UUID,
    file: UploadFile = File(...),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    company_id = _require_company(identity)
    content = await file.read()
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="POS import exceeds 25 MB limit")
    try:
        return PosIntelligenceService(db).import_file(
            company_id=company_id,
            connection_id=connection_id,
            filename=file.filename or "pos_import.csv",
            content=content,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/webhooks/{provider}")
async def receive_pos_webhook(
    provider: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Receive signed POS webhooks (HMAC-SHA256 verified before any mutation)."""
    if provider.lower() != "square":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported webhook provider")
    webhook_key = os.environ.get("SQUARE_WEBHOOK_SIGNATURE_KEY", "")
    if not webhook_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SQUARE_WEBHOOK_SIGNATURE_KEY is not configured",
        )
    raw = await request.body()
    sig = request.headers.get("x-square-hmacsha256-signature")
    notification_url = os.environ.get("SQUARE_WEBHOOK_NOTIFICATION_URL") or str(request.url)
    adapter = SquarePosAdapter()
    if not adapter.verify_webhook_signature(
        raw_body=raw,
        signature_header=sig,
        notification_url=notification_url,
        webhook_key=webhook_key,
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Square webhook signature")

    payload = json.loads(raw.decode("utf-8"))
    merchant_id = str(payload.get("merchant_id") or "")
    conn = db.scalar(
        select(PosConnection).where(
            PosConnection.provider == "square",
            PosConnection.external_merchant_id == merchant_id,
        )
    )
    if conn is None:
        return {"accepted": False, "reason": "unknown_merchant"}
    orders, payments = adapter.normalize_webhook_event(payload)
    event_id = str(payload.get("event_id") or hashlib.sha256(raw).hexdigest()[:32])
    return PosIntelligenceService(db).ingest_normalized_batch(
        company_id=conn.company_id,
        connection=conn,
        orders=orders,
        payments=payments,
        event_kind="webhook",
        idempotency_key=f"wh:{event_id}",
        source_mode=conn.environment,
    )


@router.get("/dashboard")
def get_restaurant_dashboard(
    location_id: UUID | None = Query(default=None),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    days: int = Query(default=30, ge=1, le=365),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    company_id = _require_company(identity)
    role_val = str(getattr(identity.user.role, "value", identity.user.role) or "owner")
    return PosIntelligenceService(db).restaurant_dashboard(
        company_id=company_id,
        user_id=identity.user.id,
        user_role=role_val,
        location_id=location_id,
        currency=currency,
        days=days,
    )


@router.post("/reconcile")
def reconcile_pos_orders(
    body: ReconcileRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    company_id = _require_company(identity)
    return PosIntelligenceService(db).reconcile_to_commercial_sales(
        company_id=company_id,
        connection_id=body.connection_id,
    )
