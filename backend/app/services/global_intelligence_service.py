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
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.models.commerce_connection import NormalizedCommerceRecord
from backend.app.models.crm import CRMAddress, CRMAppointment, CRMClient, CRMLead
from backend.app.models.tax_intelligence import TaxEstablishment
from backend.app.services.data_freshness_service import DataFreshnessService
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.retail_source_service import RetailSourceService
from shared.ai_engine.contracts import TenantContext

CRM_LAYERS = ("clients", "prospects", "appointments")
COMMERCE_LAYERS = ("orders", "deliveries")
COORDINATE_LAYERS = ("branches", "employees", "warehouses", "suppliers")
ALLOWED_LAYERS = (
    "sites",
    *CRM_LAYERS,
    *COMMERCE_LAYERS,
    *COORDINATE_LAYERS,
)
ALLOWED_MODES = ("global", "live", "history")
_DELIVERY_STATUSES = {
    "fulfilled",
    "partial",
    "partially_fulfilled",
    "shipped",
    "in_transit",
    "delivered",
    "completed",
}


def _finite_coord(latitude: Any, longitude: Any) -> tuple[float, float] | None:
    try:
        lat = float(latitude)
        lng = float(longitude)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    return lat, lng


def stored_coords_from_mapping(payload: Any) -> tuple[float, float] | None:
    if not isinstance(payload, dict):
        return None
    for lat_key, lng_key in (
        ("latitude", "longitude"),
        ("lat", "lng"),
        ("customer_latitude", "customer_longitude"),
        ("shipping_latitude", "shipping_longitude"),
    ):
        coords = _finite_coord(payload.get(lat_key), payload.get(lng_key))
        if coords is not None:
            return coords
    nested = payload.get("shipping") if isinstance(payload.get("shipping"), dict) else None
    if nested:
        return stored_coords_from_mapping(nested)
    return None


def _stored_region(*values: object) -> str | None:
    for value in values:
        if isinstance(value, str):
            text = value.strip()
            if text:
                return text
    return None


def stored_company_site_marker(company: Company, region: str | None = None) -> dict[str, Any] | None:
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
        "region": region,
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
        "region": _stored_region(address.state_province),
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
        "region": _stored_region(extra.get("region"), extra.get("state"), extra.get("province"), extra.get("state_province")),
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


def _parse_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        stamp = value
    elif isinstance(value, str) and value.strip():
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp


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
            legal = self._session.scalar(
                select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == company.id)
            )
            site = stored_company_site_marker(
                company,
                _stored_region(
                    legal.registered_address_state_province if legal is not None else None,
                    legal.province_state if legal is not None else None,
                ),
            )
            if site:
                markers.append(site)

        crm_layers = [layer for layer in requested if layer in CRM_LAYERS]
        if crm_layers and not crm_allowed:
            for layer in crm_layers:
                unavailable[layer] = "crm_module_or_permission_required"
        elif crm_layers:
            markers.extend(self._crm_markers(tenant.company_id, company, crm_layers, normalized_mode))

        commerce_layers = [layer for layer in requested if layer in COMMERCE_LAYERS]
        if commerce_layers:
            commerce_markers = self._commerce_markers(tenant.company_id, company, commerce_layers, normalized_mode)
            markers.extend(commerce_markers)
            plotted = {item["layer"] for item in commerce_markers}
            for layer in commerce_layers:
                if layer not in plotted:
                    unavailable[layer] = "no_stored_coordinates"

        if "branches" in requested:
            branch_markers = self._branch_markers(tenant.company_id, company)
            markers.extend(branch_markers)
            if not branch_markers:
                unavailable["branches"] = "no_stored_coordinates"

        # Historical dataset coordinates (e.g., delivery_jl.csv) feed global/history ONLY — never Live!
        if normalized_mode in {"global", "history"} and commerce_layers:
            dataset_markers = self._dataset_geo_markers(tenant, company, commerce_layers)
            if dataset_markers:
                markers.extend(dataset_markers)
                for layer in {item["layer"] for item in dataset_markers}:
                    unavailable.pop(layer, None)

        for layer in ("employees", "warehouses", "suppliers"):
            if layer in requested:
                unavailable[layer] = "no_stored_coordinates"

        source_state = self._source_state(tenant)
        live_fresh = source_state.get("freshness") in {"LIVE", "NEAR_REALTIME", "SYNCED"}
        if normalized_mode == "live" and not live_fresh:
            markers = []
            overlays = {
                "revenue": [],
                "sales": [],
                "zones": [],
                "unavailable": {
                    "revenue": "live_connection_not_fresh",
                    "sales": "live_connection_not_fresh",
                    "zones": "live_connection_not_fresh",
                },
            }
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
                "overlays": overlays,
                "source_state": source_state,
                "view": view,
                "markers": markers,
                "kpis": {
                    "marker_count": 0,
                    "site_count": 0,
                    "client_count": 0,
                    "prospect_count": 0,
                    "appointment_count": 0,
                    "order_count": 0,
                    "delivery_count": 0,
                    "branch_count": 0,
                    "countries": 0,
                },
            }
        view = suggest_scale(markers)
        overlays = self._overlays(tenant.company_id, company, markers, normalized_mode, crm_allowed)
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
            "overlays": overlays,
            "source_state": source_state,
            "view": view,
            "markers": markers,
            "kpis": {
                "marker_count": len(markers),
                "site_count": sum(1 for item in markers if item["layer"] == "sites"),
                "client_count": sum(1 for item in markers if item["layer"] == "clients"),
                "prospect_count": sum(1 for item in markers if item["layer"] == "prospects"),
                "appointment_count": sum(1 for item in markers if item["layer"] == "appointments"),
                "order_count": sum(1 for item in markers if item["layer"] == "orders"),
                "delivery_count": sum(1 for item in markers if item["layer"] == "deliveries"),
                "branch_count": sum(1 for item in markers if item["layer"] == "branches"),
                "countries": len({item.get("country") for item in markers if item.get("country")}),
            },
        }

    def _source_state(self, tenant: TenantContext) -> dict[str, Any]:
        try:
            context = RetailSourceService(self._session).context(tenant)
        except Exception:
            return {
                "state": "SOURCE_UNAVAILABLE",
                "source_type": None,
                "source_id": None,
                "freshness": "UNAVAILABLE",
                "last_synchronized_at": None,
            }
        selected_ids = {str(item) for item in (context.get("selected_source_ids") or []) if item}
        if context.get("source_id"):
            selected_ids.add(str(context["source_id"]))
        stamps: list[datetime] = []
        for source in context.get("sources") or ():
            source_id = str(getattr(source, "source_id", "") or "")
            if selected_ids and source_id not in selected_ids:
                continue
            stamp = _parse_timestamp(getattr(source, "last_synchronized_at", None))
            if stamp is not None:
                stamps.append(stamp)
        last_sync = max(stamps) if stamps else None
        freshness = DataFreshnessService().evaluate(
            source=str(context.get("source_type") or "") or None,
            last_updated_at=last_sync,
            source_available=context.get("state") == "READY",
        )
        return {
            "state": context.get("state"),
            "source_type": context.get("source_type"),
            "source_id": str(context["source_id"]) if context.get("source_id") else None,
            "freshness": freshness.freshness_status,
            "last_synchronized_at": last_sync.isoformat() if last_sync else None,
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

    def _commerce_markers(
        self,
        company_id: UUID,
        company: Company,
        layers: list[str],
        mode: str,
    ) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        records = self._session.scalars(
            select(NormalizedCommerceRecord).where(
                NormalizedCommerceRecord.company_id == company_id,
                NormalizedCommerceRecord.deleted.is_(False),
                NormalizedCommerceRecord.is_demo.is_(False),
                NormalizedCommerceRecord.entity_type.in_(("order", "orders")),
            )
        )
        markers: list[dict[str, Any]] = []
        for record in records:
            data = record.normalized_data if isinstance(record.normalized_data, dict) else {}
            coords = stored_coords_from_mapping(data)
            if coords is None:
                continue
            stamp = _parse_timestamp(data.get("order_timestamp") or data.get("updated_at")) or record.source_updated_at
            if stamp is not None and stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if mode == "live" and stamp is not None and stamp < now - timedelta(hours=24):
                continue
            if mode == "history" and stamp is not None and stamp >= now - timedelta(hours=24):
                continue
            latitude, longitude = coords
            name = str(data.get("order_id") or record.source_record_id)
            country = data.get("customer_country") if isinstance(data.get("customer_country"), str) else company.country
            city = data.get("customer_city") if isinstance(data.get("customer_city"), str) else None
            amount = data.get("total_amount")
            stored_amount = str(amount) if amount not in (None, "") else None
            if "orders" in layers:
                markers.append({
                    "id": f"order:{record.id}",
                    "layer": "orders",
                    "name": name,
                    "city": city,
                    "country": country,
                    "timezone": company.timezone,
                    "latitude": latitude,
                    "longitude": longitude,
                    "precision": "stored_provider_coordinates",
                    "street": data.get("customer_street") if isinstance(data.get("customer_street"), str) else None,
                    "amount": stored_amount,
                    "region": _stored_region(
                        data.get("customer_province"),
                        data.get("customer_state"),
                        data.get("shipping_province"),
                        data.get("shipping_state"),
                    ),
                })
            status = str(data.get("fulfillment_status") or "").strip().lower()
            if "deliveries" in layers and status in _DELIVERY_STATUSES:
                markers.append({
                    "id": f"delivery:{record.id}",
                    "layer": "deliveries",
                    "name": name,
                    "city": city,
                    "country": country,
                    "timezone": company.timezone,
                    "latitude": latitude,
                    "longitude": longitude,
                    "precision": "stored_provider_coordinates",
                    "street": data.get("customer_street") if isinstance(data.get("customer_street"), str) else None,
                    "amount": stored_amount,
                    "region": _stored_region(
                        data.get("customer_province"),
                        data.get("customer_state"),
                        data.get("shipping_province"),
                        data.get("shipping_state"),
                    ),
                })
        return markers

    def _dataset_geo_markers(
        self,
        tenant: TenantContext,
        company: Company,
        commerce_layers: list[str],
    ) -> list[dict[str, Any]]:
        """Extract real clustered coordinates from ready imported datasets (historical only, never Live)."""
        try:
            from backend.app.dependencies.datasets import build_company_dataset_ingestion_service
            from backend.app.models.dataset import Dataset
        except Exception:
            return []

        datasets = list(
            self._session.scalars(
                select(Dataset)
                .where(Dataset.company_id == tenant.company_id, Dataset.status == "ready")
                .order_by(Dataset.uploaded_at.desc())
                .limit(3)
            ).all()
        )
        if not datasets:
            return []

        ingestion = build_company_dataset_ingestion_service(self._session)
        clusters: dict[tuple[str, float, float], dict[str, Any]] = {}
        for ds in datasets:
            name_lower = str(ds.name or "").lower()
            is_delivery = any(tok in name_lower for tok in ("delivery", "livraison", "ship", "route", "fleet"))
            target_layer = "deliveries" if (is_delivery and "deliveries" in commerce_layers) else (
                "orders" if "orders" in commerce_layers else ("deliveries" if "deliveries" in commerce_layers else None)
            )
            if target_layer is None:
                continue
            try:
                rows = list(ingestion.get_cleaned_rows(tenant, ds.id))
            except Exception:
                continue
            if not rows:
                continue
            sample_keys = [str(k) for k in rows[0].keys()]
            lower_map = {k.strip().lower(): k for k in sample_keys}
            lat_key = next((lower_map[c] for c in ("latitude", "lat", "delivery_lat", "dest_lat", "customer_latitude") if c in lower_map), None)
            lng_key = next((lower_map[c] for c in ("longitude", "lng", "lon", "delivery_lng", "delivery_lon", "dest_lng", "customer_longitude") if c in lower_map), None)
            if not lat_key or not lng_key:
                # Fallback fuzzy match
                lat_key = next((k for kl, k in lower_map.items() if "latitude" in kl or kl.endswith("_lat")), None)
                lng_key = next((k for kl, k in lower_map.items() if "longitude" in kl or kl.endswith("_lng") or kl.endswith("_lon")), None)
            if not lat_key or not lng_key:
                continue
            city_key = next((lower_map[c] for c in ("city", "ville", "customer_city", "delivery_city") if c in lower_map), None)
            country_key = next((lower_map[c] for c in ("country", "pays", "customer_country", "country_code") if c in lower_map), None)
            region_key = next((lower_map[c] for c in ("region", "state", "province") if c in lower_map), None)

            for row in rows:
                coords = _finite_coord(row.get(lat_key), row.get(lng_key))
                if coords is None:
                    continue
                lat_r, lng_r = round(coords[0], 3), round(coords[1], 3)
                if lat_r == 0.0 and lng_r == 0.0:
                    continue
                ckey = (target_layer, lat_r, lng_r)
                existing = clusters.get(ckey)
                if existing is not None:
                    existing["marker_count"] += 1
                    continue
                if len(clusters) >= 200:
                    break
                city = str(row.get(city_key)).strip() if city_key and row.get(city_key) not in (None, "") else None
                country = str(row.get(country_key)).strip() if country_key and row.get(country_key) not in (None, "") else company.country
                region = str(row.get(region_key)).strip() if region_key and row.get(region_key) not in (None, "") else None
                clusters[ckey] = {
                    "id": f"ds:{ds.id}:{target_layer}:{lat_r}:{lng_r}",
                    "layer": target_layer,
                    "name": city or f"{ds.name} ({lat_r}, {lng_r})",
                    "city": city,
                    "country": country,
                    "timezone": company.timezone,
                    "latitude": lat_r,
                    "longitude": lng_r,
                    "precision": "stored_dataset_coordinates",
                    "street": None,
                    "region": region,
                    "source_dataset": ds.name,
                    "marker_count": 1,
                }
        return list(clusters.values())

    def _branch_markers(self, company_id: UUID, company: Company) -> list[dict[str, Any]]:
        markers: list[dict[str, Any]] = []
        establishments = self._session.scalars(
            select(TaxEstablishment).where(TaxEstablishment.company_id == company_id)
        )
        for establishment in establishments:
            metadata = establishment.metadata_json if isinstance(establishment.metadata_json, dict) else {}
            coords = stored_coords_from_mapping(metadata)
            if coords is None:
                continue
            latitude, longitude = coords
            markers.append({
                "id": f"branch:{establishment.id}",
                "layer": "branches",
                "name": establishment.label,
                "city": metadata.get("city") if isinstance(metadata.get("city"), str) else None,
                "country": establishment.country_code or company.country,
                "timezone": company.timezone,
                "latitude": latitude,
                "longitude": longitude,
                "precision": "stored_address",
                "street": metadata.get("street") if isinstance(metadata.get("street"), str) else None,
                "region": _stored_region(
                    metadata.get("region"),
                    metadata.get("state"),
                    metadata.get("province"),
                    metadata.get("state_province"),
                ),
            })
        return markers

    def _overlays(
        self,
        company_id: UUID,
        company: Company,
        markers: list[dict[str, Any]],
        mode: str,
        crm_allowed: bool,
    ) -> dict[str, Any]:
        order_markers = self._commerce_markers(company_id, company, ["orders"], mode)
        revenue = []
        sales = []
        for marker in order_markers:
            sales.append({**marker, "id": f"sale:{marker['id']}", "layer": "sales"})
            amount = marker.get("amount")
            if amount not in (None, ""):
                revenue.append({**marker, "id": f"revenue:{marker['id']}", "layer": "revenue"})
        zone_source = list(markers)
        if crm_allowed:
            zone_source.extend(self._crm_markers(company_id, company, list(CRM_LAYERS), mode))
        zone_source.extend(order_markers)
        zones = self._zones_from_stored_markers(zone_source)
        unavailable: dict[str, str] = {}
        if not revenue:
            unavailable["revenue"] = "no_stored_coordinates_or_amounts"
        if not sales:
            unavailable["sales"] = "no_stored_coordinates"
        if not zones:
            unavailable["zones"] = "no_stored_coordinates"
        return {
            "revenue": revenue,
            "sales": sales,
            "zones": zones,
            "unavailable": unavailable,
        }

    def _zones_from_stored_markers(self, markers: list[dict[str, Any]]) -> list[dict[str, Any]]:
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for marker in markers:
            coords = _finite_coord(marker.get("latitude"), marker.get("longitude"))
            if coords is None:
                continue
            country = str(marker.get("country") or "").strip() or "unknown"
            city = str(marker.get("city") or "").strip()
            groups.setdefault((country, city), []).append({**marker, "latitude": coords[0], "longitude": coords[1]})
        zones: list[dict[str, Any]] = []
        for (country, city), members in groups.items():
            latitude = sum(item["latitude"] for item in members) / len(members)
            longitude = sum(item["longitude"] for item in members) / len(members)
            zones.append({
                "id": f"zone:{country}:{city or 'unspecified'}",
                "layer": "zones",
                "name": city or country,
                "city": city or None,
                "country": country,
                "latitude": latitude,
                "longitude": longitude,
                "precision": "stored_coordinate_centroid",
                "marker_count": len(members),
            })
        return zones


def crm_layer_allowed(session: Session, tenant: TenantContext, permissions: set[str]) -> bool:
    if "crm:clients:read" not in permissions:
        return False
    return ModuleEntitlementService(session).can_use_module(tenant, "crm")
