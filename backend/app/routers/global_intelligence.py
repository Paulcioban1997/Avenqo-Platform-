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
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config.settings import get_settings
from backend.app.core.permission_grants import effective_permissions
from backend.app.database import SessionLocal, get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.company import Company
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.models.live_intelligence import LiveBusinessEvent
from backend.app.services.city_geocoding_service import CityGeocodingError, CityGeocodingService
from backend.app.services.geo_resolver import infer_timezone_for_coords
from backend.app.services.world_place_search import PlaceSearchUnavailable, search_world_places
from backend.app.services.global_intelligence_service import (
    ALLOWED_LAYERS,
    ALLOWED_MODES,
    ALLOWED_PERIODS,
    GlobalIntelligenceService,
    crm_layer_allowed,
)
from backend.app.services.tenant_rls import apply_tenant_rls
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/global-intelligence", tags=["global-intelligence"])


class CompanyLocationPayload(BaseModel):
    company_name: str | None = Field(default=None, min_length=1, max_length=255)
    street: str | None = Field(default=None, max_length=255)
    city: str = Field(min_length=1, max_length=120)
    province_state: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=32)
    country: str = Field(min_length=1, max_length=100)


def _require_global_read(identity: CurrentIdentity) -> None:
    permissions = set(effective_permissions(identity.user))
    if "data:read" not in permissions and "live:read" not in permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")


def _require_location_write(identity: CurrentIdentity) -> None:
    user_role = getattr(identity.user.role, "value", identity.user.role) if identity.user.role is not None else ""
    if str(user_role or "").lower() not in ("owner", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Seuls les propriétaires ou administrateurs peuvent modifier la localisation de l'entreprise.",
        )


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


def _location_response(company: Company, legal: CompanyLegalProfile | None) -> dict[str, Any]:
    hq_meta = (company.business_hours or {}).get("_hq_address") if isinstance(company.business_hours, dict) else {}
    if not isinstance(hq_meta, dict):
        hq_meta = {}
    has_coords = company.latitude is not None and company.longitude is not None
    if has_coords:
        geo_status = "geocoded"
    elif (company.city or "").strip() and (company.country or "").strip():
        geo_status = "pending_geocoding"
    else:
        geo_status = "saved"
    return {
        "company_name": company.name,
        "street": (legal.registered_address_street if legal is not None else None) or hq_meta.get("street"),
        "city": company.city or (legal.registered_address_city if legal is not None else None),
        "province_state": (
            ((legal.registered_address_state_province or legal.province_state) if legal is not None else None)
            or hq_meta.get("province_state")
        ),
        "postal_code": (legal.registered_address_postal_code if legal is not None else None) or hq_meta.get("postal_code"),
        "country": company.country or (legal.registered_address_country if legal is not None else None),
        "latitude": company.latitude,
        "longitude": company.longitude,
        "timezone": company.timezone,
        "location_precision": company.location_precision,
        "geocoding_source": company.geocoding_source,
        "geolocation_status": geo_status,
        "platform_globe_visible": bool(company.platform_globe_visible),
    }


class WorldPlaceQuery(BaseModel):
    query: str = Field(min_length=2, max_length=200)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)


@router.post("/places/search")
def search_places(
    payload: WorldPlaceQuery,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, no-store"
    _require_global_read(identity)
    try:
        return {"places": search_world_places(get_settings(), payload.query, payload.country_code)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="invalid_place_query") from exc
    except PlaceSearchUnavailable as exc:
        raise HTTPException(status_code=503, detail="world_place_search_unavailable") from exc


@router.get("/company-location")
def get_company_location(
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, no-store"
    _require_global_read(identity)
    company = db.get(Company, tenant.company_id)
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="company_not_found")
    legal = db.scalar(select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == company.id))
    return _location_response(company, legal)


@router.post("/company-location/verify")
def verify_company_location(
    payload: CompanyLocationPayload,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, no-store"
    _require_global_read(identity)
    settings = get_settings()
    try:
        coords = CityGeocodingService(settings).geocode(
            payload.city,
            payload.country,
            region=payload.province_state,
            street=payload.street,
            postal_code=payload.postal_code,
        )
    except CityGeocodingError as exc:
        return {
            "geolocation_status": "failed",
            "latitude": None,
            "longitude": None,
            "resolved_city": None,
            "resolved_country": None,
            "resolved_region": None,
            "timezone": None,
            "location_precision": None,
            "geocoding_source": None,
            "message": "Impossible de vérifier cette localisation. Précisez la ville, la région et le pays.",
            "error_code": str(exc),
        }
    return {
        "geolocation_status": "geocoded",
        "latitude": coords.latitude,
        "longitude": coords.longitude,
        "resolved_city": coords.resolved_city or payload.city.strip(),
        "resolved_country": coords.resolved_country or payload.country.strip(),
        "resolved_region": coords.resolved_region or (payload.province_state.strip() if payload.province_state else None),
        "timezone": coords.timezone or infer_timezone_for_coords(coords.latitude, coords.longitude),
        "location_precision": coords.precision,
        "geocoding_source": coords.source,
        "message": "Localisation vérifiée avec succès.",
    }


@router.put("/company-location")
def update_company_location(
    payload: CompanyLocationPayload,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, no-store"
    _require_location_write(identity)
    company = db.get(Company, tenant.company_id)
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="company_not_found")

    settings = get_settings()
    city_clean = payload.city.strip()
    country_clean = payload.country.strip()
    street_clean = (payload.street or "").strip() or None
    province_clean = (payload.province_state or "").strip() or None
    postal_clean = (payload.postal_code or "").strip() or None

    coords = None
    geo_error: str | None = None
    try:
        coords = CityGeocodingService(settings).geocode(
            city_clean,
            country_clean,
            region=province_clean,
            street=street_clean,
            postal_code=postal_clean,
        )
    except CityGeocodingError as exc:
        geo_error = str(exc)

    if payload.company_name and payload.company_name.strip():
        company.name = payload.company_name.strip()
    company.city = (coords.resolved_city if coords and coords.resolved_city else city_clean)
    company.country = country_clean

    # Persist street/province/postal inside business_hours["_hq_address"] when no legal profile exists yet
    bh = dict(company.business_hours) if isinstance(company.business_hours, dict) else {}
    bh["_hq_address"] = {
        "street": street_clean,
        "province_state": province_clean,
        "postal_code": postal_clean,
    }
    company.business_hours = bh

    if coords is not None:
        company.latitude = coords.latitude
        company.longitude = coords.longitude
        company.geocoding_source = coords.source
        company.location_precision = coords.precision
        company.platform_globe_visible = True
        if coords.timezone:
            company.timezone = coords.timezone
        geo_status = "geocoded"
    else:
        company.latitude = None
        company.longitude = None
        company.geocoding_source = None
        company.location_precision = None
        company.platform_globe_visible = False
        geo_status = "failed" if geo_error else "pending_geocoding"

    # Synchronize CompanyLegalProfile if it already exists
    legal = db.scalar(select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == company.id))
    if legal is not None:
        if street_clean:
            legal.registered_address_street = street_clean
        legal.registered_address_city = company.city or city_clean
        if province_clean:
            legal.registered_address_state_province = province_clean
        if postal_clean:
            legal.registered_address_postal_code = postal_clean
        legal.registered_address_country = country_clean

    db.add(
        AuditLogEntry(
            actor_user_id=identity.user.id,
            action="company_location.updated",
            target_type="company",
            target_id=str(company.id),
            company_id=company.id,
            safe_metadata={
                "geolocation_status": geo_status,
                "has_coordinates": coords is not None,
                "geocoding_source": coords.source if coords else None,
            },
        )
    )
    db.commit()
    db.refresh(company)
    if legal is not None:
        db.refresh(legal)
    result = _location_response(company, legal)
    result["geolocation_status"] = geo_status
    result["error_code"] = geo_error
    result["message"] = (
        "Localisation enregistrée et géolocalisée avec succès."
        if coords is not None
        else "Adresse enregistrée, mais la géolocalisation n'a pas pu être confirmée."
    )
    return result


@router.get("/snapshot")
def global_intelligence_snapshot(
    response: Response,
    mode: str = Query(default="global"),
    layers: str | None = Query(default=None),
    dataset_id: UUID | None = Query(default=None),
    connector_id: str | None = Query(default=None),
    period: str = Query(default="all"),
    reporting_currency: str | None = Query(default=None, max_length=3),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, no-store"
    _require_global_read(identity)
    if mode not in ALLOWED_MODES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="unknown_mode")
    normalized_period = period if period in ALLOWED_PERIODS else "all"
    parsed_layers = _parse_layers(layers)
    permissions = set(effective_permissions(identity.user))
    try:
        return GlobalIntelligenceService(db).snapshot(
            tenant,
            mode=mode,
            layers=parsed_layers,
            crm_allowed=crm_layer_allowed(db, tenant, permissions),
            dataset_id=dataset_id,
            connector_id=connector_id,
            period=normalized_period,
            reporting_currency=reporting_currency,
            page=page,
            page_size=page_size,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="company_not_found") from exc


@router.get("/export")
def export_global_intelligence(
    mode: str = Query(default="global"),
    layers: str | None = Query(default=None),
    dataset_id: UUID | None = Query(default=None),
    connector_id: str | None = Query(default=None),
    period: str = Query(default="all"),
    reporting_currency: str | None = Query(default=None, max_length=3),
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    payload = global_intelligence_snapshot(
        response=Response(),
        mode=mode,
        layers=layers,
        dataset_id=dataset_id,
        connector_id=connector_id,
        period=period,
        reporting_currency=reporting_currency,
        page=1,
        page_size=100,
        identity=identity,
        tenant=tenant,
        db=db,
    )
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=["id", "layer", "name", "city", "country", "timezone", "latitude", "longitude", "precision", "marker_count"],
    )
    writer.writeheader()
    for marker in payload["markers"]:
        writer.writerow({
            "id": marker["id"],
            "layer": marker["layer"],
            "name": marker["name"],
            "city": marker.get("city") or "",
            "country": marker.get("country") or "",
            "timezone": marker.get("timezone") or "",
            "latitude": marker["latitude"],
            "longitude": marker["longitude"],
            "precision": marker.get("precision") or "",
            "marker_count": marker.get("marker_count") or 1,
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
    dataset_id: UUID | None = Query(default=None),
    connector_id: str | None = Query(default=None),
    period: str = Query(default="all"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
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
        dataset_id=dataset_id,
        connector_id=connector_id,
        period=period,
        page=page,
        page_size=page_size,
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
            "Cache-Control": "private, no-store",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

