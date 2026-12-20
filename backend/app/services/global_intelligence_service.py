"""Tenant Global Data markers from stored coordinates only.

No GPS, no invented positions, no cross-tenant rows. Company id always comes
from the authenticated tenant context.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.company import Company
from backend.app.models.crm import CRMAddress, CRMAppointment, CRMClient, CRMLead
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from shared.ai_engine.contracts import TenantContext

ALLOWED_LAYERS = (
    "sites",
    "clients",
    "prospects",
    "appointments",
)
ALLOWED_MODES = ("global", "live", "history")


def _finite_coord(latitude: Any, longitude: Any) -> tuple[float, float] | None:
    try:
        lat = float(latitude)
        lng = float(longitude)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    return lat, lng


def stored_company_site_marker(company: Company) -> dict[str, Any] | None:
    coords = _finite_coord(company.latitude, company.longitude)
    if coords is None:
        return None
    latitude, longitude = coords
    return {
        "id": str(company.id),
        "layer": "sites",
        "name": company.name,
        "city": company.city,
        "country": company.country,
        "timezone": company.timezone,
        "latitude": latitude,
        "longitude": longitude,
        "precision": company.location_precision or "city_center",
        "street": None,
    }


def _address_marker(
    *,
    marker_id: str,
    layer: str,
    name: str,
    address: CRMAddress,
    timezone_name: str | None,
) -> dict[str, Any] | None:
    coords = _finite_coord(address.latitude, address.longitude)
    if coords is None:
        return None
    latitude, longitude = coords
    return {
        "id": marker_id,
        "layer": layer,
        "name": name,
        "city": address.city,
        "country": address.country,
        "timezone": timezone_name,
        "latitude": latitude,
        "longitude": longitude,
        "precision": "stored_address",
        "street": address.street,
    }


def _lead_marker(lead: CRMLead, timezone_name: str | None) -> dict[str, Any] | None:
    extra = lead.extra_data if isinstance(lead.extra_data, dict) else {}
    coords = _finite_coord(extra.get("latitude"), extra.get("longitude"))
    if coords is None:
        return None
    latitude, longitude = coords
    city = extra.get("city")
    country = extra.get("country")
    return {
        "id": f"lead:{lead.id}",
        "layer": "prospects",
        "name": lead.full_name,
        "city": city if isinstance(city, str) else None,
        "country": country if isinstance(country, str) else None,
        "timezone": timezone_name,
        "latitude": latitude,
        "longitude": longitude,
        "precision": "stored_address",
        "street": extra.get("street") if isinstance(extra.get("street"), str) else None,
    }


def suggest_scale(markers: list[dict[str, Any]]) -> dict[str, Any]:
    if not markers:
        return {"scale": "world", "center": None, "bounds": None}
    lats = [float(item["latitude"]) for item in markers]
    lngs = [float(item["longitude"]) for item in markers]
    min_lat, max_lat = min(lats), max(lats)
    min_lng, max_lng = min(lngs), max(lngs)
    lat_span = max_lat - min_lat
    lng_span = max_lng - min_lng
    span = max(lat_span, lng_span)
    if span < 0.08:
        scale = "address"
    elif span < 0.45:
        scale = "city"
    elif span < 1.8:
        scale = "metro"
    elif span < 8:
        scale = "regional"
    elif span < 25:
        scale = "national"
    else:
        scale = "world"
    return {
        "scale": scale,
        "center": {
            "latitude": (min_lat + max_lat) / 2,
            "longitude": (min_lng + max_lng) / 2,
        },
        "bounds": {
            "min_latitude": min_lat,
            "max_latitude": max_lat,
            "min_longitude": min_lng,
            "max_longitude": max_lng,
        },
    }


class GlobalIntelligenceService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def snapshot(
        self,
        tenant: TenantContext,
        *,
        mode: str = "global",
        layers: list[str] | None = None,
        crm_allowed: bool = False,
    ) -> dict[str, Any]:
        normalized_mode = mode if mode in ALLOWED_MODES else "global"
        requested = [layer for layer in (layers or list(ALLOWED_LAYERS)) if layer in ALLOWED_LAYERS]
        if not requested:
            requested = ["sites"]

        company = self._session.scalar(select(Company).where(Company.id == tenant.company_id))
        if company is None:
            raise LookupError("company_not_found")

        markers: list[dict[str, Any]] = []
        unavailable: dict[str, str] = {}

        if "sites" in requested:
            site = stored_company_site_marker(company)
            if site:
                markers.append(site)

        crm_layers = [layer for layer in requested if layer != "sites"]
        if crm_layers and not crm_allowed:
            for layer in crm_layers:
                unavailable[layer] = "crm_module_or_permission_required"
        elif crm_layers:
            markers.extend(self._crm_markers(tenant.company_id, company, crm_layers, normalized_mode))

        # Never accept caller GPS or fabricate a point for an empty tenant.
        view = suggest_scale(markers)
        return {
            "scope": "tenant_authorized_geography",
            "mode": normalized_mode,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "workspace": {
                "industry": company.industry,
                "timezone": company.timezone,
                "city": company.city,
                "country": company.country,
            },
            "layers": requested,
            "unavailable_layers": unavailable,
            "view": view,
            "markers": markers,
            "kpis": {
                "marker_count": len(markers),
                "site_count": sum(1 for item in markers if item["layer"] == "sites"),
                "client_count": sum(1 for item in markers if item["layer"] == "clients"),
                "prospect_count": sum(1 for item in markers if item["layer"] == "prospects"),
                "appointment_count": sum(1 for item in markers if item["layer"] == "appointments"),
                "countries": len({item.get("country") for item in markers if item.get("country")}),
            },
        }

    def _crm_markers(
        self,
        company_id: UUID,
        company: Company,
        layers: list[str],
        mode: str,
    ) -> list[dict[str, Any]]:
        markers: list[dict[str, Any]] = []
        addresses = list(
            self._session.scalars(
                select(CRMAddress).where(CRMAddress.company_id == company_id)
            )
        )
        clients = {
            client.id: client
            for client in self._session.scalars(
                select(CRMClient).where(
                    CRMClient.company_id == company_id,
                    CRMClient.is_deleted.is_(False),
                    CRMClient.is_synthetic.is_(False),
                )
            )
        }
        addresses_by_client: dict[UUID, list[CRMAddress]] = {}
        for address in addresses:
            addresses_by_client.setdefault(address.client_id, []).append(address)

        if "clients" in layers:
            for client_id, client in clients.items():
                if client.status == "lead":
                    continue
                for address in addresses_by_client.get(client_id, []):
                    marker = _address_marker(
                        marker_id=f"client:{client.id}:{address.id}",
                        layer="clients",
                        name=client.full_name,
                        address=address,
                        timezone_name=company.timezone,
                    )
                    if marker:
                        markers.append(marker)

        if "prospects" in layers:
            leads = self._session.scalars(
                select(CRMLead).where(CRMLead.company_id == company_id)
            )
            for lead in leads:
                marker = _lead_marker(lead, company.timezone)
                if marker:
                    markers.append(marker)
            for client_id, client in clients.items():
                if client.status != "lead":
                    continue
                for address in addresses_by_client.get(client_id, []):
                    marker = _address_marker(
                        marker_id=f"prospect:{client.id}:{address.id}",
                        layer="prospects",
                        name=client.full_name,
                        address=address,
                        timezone_name=company.timezone,
                    )
                    if marker:
                        markers.append(marker)

        if "appointments" in layers:
            now = datetime.now(timezone.utc)
            appointments = self._session.scalars(
                select(CRMAppointment).where(
                    CRMAppointment.company_id == company_id,
                    CRMAppointment.is_deleted.is_(False),
                )
            )
            for appointment in appointments:
                start = appointment.start_time
                if start.tzinfo is None:
                    start = start.replace(tzinfo=timezone.utc)
                if mode == "live" and start < now - timedelta(hours=12):
                    continue
                if mode == "history" and start >= now:
                    continue
                client = clients.get(appointment.client_id)
                if client is None:
                    continue
                for address in addresses_by_client.get(client.id, []):
                    marker = _address_marker(
                        marker_id=f"appointment:{appointment.id}:{address.id}",
                        layer="appointments",
                        name=appointment.title or client.full_name,
                        address=address,
                        timezone_name=company.timezone,
                    )
                    if marker:
                        markers.append(marker)
        return markers


def crm_layer_allowed(session: Session, tenant: TenantContext, permissions: set[str]) -> bool:
    if "crm:clients:read" not in permissions:
        return False
    return ModuleEntitlementService(session).can_use_module(tenant, "crm")
