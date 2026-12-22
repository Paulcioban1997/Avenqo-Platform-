"""Transversal Global Data API. Not a commercial module."""

from __future__ import annotations

import asyncio
import csv
import io
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.services.global_intelligence_service import (
    ALLOWED_LAYERS,
    ALLOWED_MODES,
    GlobalIntelligenceService,
    crm_layer_allowed,
)
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/global-intelligence", tags=["global-intelligence"])


def _require_global_read(identity: CurrentIdentity) -> None:
    permissions = set(effective_permissions(identity.user))
    if "data:read" not in permissions and "live:read" not in permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")


def _parse_layers(raw: str | None) -> list[str]:
    if not raw:
        return list(ALLOWED_LAYERS)
    layers = [item.strip() for item in raw.split(",") if item.strip()]
    unknown = [item for item in layers if item not in ALLOWED_LAYERS]
    if unknown:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="unknown_layer")
    return layers


@router.get("/snapshot")
def global_intelligence_snapshot(
    response: Response,
    mode: str = Query(default="global"),
    layers: str | None = Query(default=None),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, no-store"
    _require_global_read(identity)
    if mode not in ALLOWED_MODES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="unknown_mode")
    parsed_layers = _parse_layers(layers)
    permissions = set(effective_permissions(identity.user))
    try:
        return GlobalIntelligenceService(db).snapshot(
            tenant,
            mode=mode,
            layers=parsed_layers,
            crm_allowed=crm_layer_allowed(db, tenant, permissions),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="company_not_found") from exc


@router.get("/export")
def export_global_intelligence(
    mode: str = Query(default="global"),
    layers: str | None = Query(default=None),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    payload = global_intelligence_snapshot(
        response=Response(),
        mode=mode,
        layers=layers,
        identity=identity,
        tenant=tenant,
        db=db,
    )
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=["id", "layer", "name", "city", "country", "latitude", "longitude", "precision"],
    )
    writer.writeheader()
    for marker in payload["markers"]:
        writer.writerow({
            "id": marker["id"],
            "layer": marker["layer"],
            "name": marker["name"],
            "city": marker.get("city") or "",
            "country": marker.get("country") or "",
            "latitude": marker["latitude"],
            "longitude": marker["longitude"],
            "precision": marker.get("precision") or "",
        })
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=avenqo-global-data.csv",
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/stream")
async def stream_global_intelligence(
    mode: str = Query(default="global"),
    layers: str | None = Query(default=None),
    once: bool = Query(default=True),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    from backend.app.services.live_event_bus import LIVE_EVENT_BUS

    payload = global_intelligence_snapshot(
        response=Response(),
        mode=mode,
        layers=layers,
        identity=identity,
        tenant=tenant,
        db=db,
    )
    company_id = tenant.company_id

    async def _gen():
        yield f"event: snapshot\ndata: {json.dumps(payload, default=str)}\n\n"
        if once:
            return
        queue = LIVE_EVENT_BUS.subscribe(company_id)
        try:
            while True:
                try:
                    activity = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield f"event: heartbeat\ndata: {json.dumps({'connected': True})}\n\n"
                    continue
                if isinstance(activity, dict):
                    ev_company = activity.get("company_id")
                    if ev_company and str(ev_company) != str(company_id):
                        continue
                yield f"event: activity\ndata: {json.dumps(activity, default=str)}\n\n"
        finally:
            LIVE_EVENT_BUS.unsubscribe(company_id, queue)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"},
    )
