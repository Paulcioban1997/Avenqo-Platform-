"""Transversal Global Data API. Not a commercial module."""

from __future__ import annotations

import asyncio
import csv
import io
import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.database import SessionLocal, get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.models.live_intelligence import LiveBusinessEvent
from backend.app.services.global_intelligence_service import (
    ALLOWED_LAYERS,
    ALLOWED_MODES,
    GlobalIntelligenceService,
    crm_layer_allowed,
)
from backend.app.services.tenant_rls import apply_tenant_rls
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


def _fetch_global_catchup(company_id: UUID, since_seq: int) -> list[dict[str, Any]]:
    """Short-lived DB catch-up query for cross-worker & post-restart SSE durability."""
    from backend.app.services.live_intelligence_engine import LiveIntelligenceEngine

    with SessionLocal() as session:
        apply_tenant_rls(session, company_id)
        rows = list(
            session.scalars(
                select(LiveBusinessEvent)
                .where(
                    LiveBusinessEvent.company_id == company_id,
                    LiveBusinessEvent.seq_id > since_seq,
                )
                .order_by(LiveBusinessEvent.seq_id.asc())
                .limit(100)
            ).all()
        )
        if not rows:
            return []
        engine = LiveIntelligenceEngine(session)
        return [engine._serialize_event(ev) for ev in rows]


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
    after_seq_id: int | None = Query(default=None, ge=0),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    from backend.app.services.live_event_bus import LIVE_EVENT_BUS

    company_id = tenant.company_id
    payload = global_intelligence_snapshot(
        response=Response(),
        mode=mode,
        layers=layers,
        identity=identity,
        tenant=tenant,
        db=db,
    )
    is_reconnect = False
    if after_seq_id is not None:
        cursor_seq = int(after_seq_id)
        is_reconnect = True
    elif last_event_id and last_event_id.strip().isdigit():
        cursor_seq = int(last_event_id.strip())
        is_reconnect = True
    else:
        cursor_seq = int(
            db.scalar(
                select(func.coalesce(func.max(LiveBusinessEvent.seq_id), 0)).where(
                    LiveBusinessEvent.company_id == company_id
                )
            )
            or 0
        )
    payload["latest_seq_id"] = cursor_seq

    async def _gen():
        nonlocal cursor_seq
        # Subscribe BEFORE yielding snapshot so no event is dropped between snapshot and stream.
        queue = None if once else LIVE_EVENT_BUS.subscribe(company_id)
        seen_ids: set[str] = set()
        try:
            yield f"event: snapshot\ndata: {json.dumps(payload, default=str)}\n\n"
            if once or queue is None:
                return

            if is_reconnect:
                missed = await asyncio.to_thread(_fetch_global_catchup, company_id, cursor_seq)
                if missed:
                    LIVE_EVENT_BUS.record_reconnect_replay(company_id, len(missed))
                for ev in missed:
                    ev_id = str(ev.get("id") or "")
                    ev_seq = int(ev.get("seq_id") or 0)
                    if ev_id and ev_id in seen_ids:
                        continue
                    if ev_id:
                        seen_ids.add(ev_id)
                    if ev_seq > cursor_seq:
                        cursor_seq = ev_seq
                    yield f"id: {cursor_seq}\nevent: activity\ndata: {json.dumps(ev, default=str)}\n\n"

            idle_ticks = 0
            while True:
                try:
                    activity = await asyncio.wait_for(queue.get(), timeout=2.5)
                    idle_ticks = 0
                    if isinstance(activity, dict):
                        ev_company = activity.get("company_id")
                        if ev_company and str(ev_company) != str(company_id):
                            continue
                        ev_id = str(activity.get("id") or "")
                        ev_seq = int(activity.get("seq_id") or 0)
                        if (ev_id and ev_id in seen_ids) or (ev_seq and ev_seq <= cursor_seq):
                            continue
                        if ev_id:
                            seen_ids.add(ev_id)
                        if ev_seq > cursor_seq:
                            cursor_seq = ev_seq
                    yield f"id: {cursor_seq}\nevent: activity\ndata: {json.dumps(activity, default=str)}\n\n"
                except asyncio.TimeoutError:
                    # Durable DB catch-up guarantees delivery across workers or restarts
                    try:
                        missed = await asyncio.to_thread(_fetch_global_catchup, company_id, cursor_seq)
                    except Exception:
                        missed = []
                    for ev in missed:
                        ev_id = str(ev.get("id") or "")
                        ev_seq = int(ev.get("seq_id") or 0)
                        if ev_id and ev_id in seen_ids:
                            continue
                        if ev_id:
                            seen_ids.add(ev_id)
                        if ev_seq > cursor_seq:
                            cursor_seq = ev_seq
                        yield f"id: {cursor_seq}\nevent: activity\ndata: {json.dumps(ev, default=str)}\n\n"
                    idle_ticks += 1
                    if idle_ticks >= 6:
                        idle_ticks = 0
                        yield f"event: heartbeat\ndata: {json.dumps({'connected': True, 'latest_seq_id': cursor_seq})}\n\n"
        finally:
            if queue is not None:
                LIVE_EVENT_BUS.unsubscribe(company_id, queue)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
