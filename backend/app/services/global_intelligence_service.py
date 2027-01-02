"""Tenant Global Data markers & unified Historical/Live intelligence service.

Core guarantees:
- Strict multi-tenant isolation on every query (tenant.company_id).
- NEVER mixes multiple datasets: history mode queries EXCLUSIVELY the selected
  dataset_id (or the tenant's active/latest single dataset).
- NEVER caps row aggregation at 200 clusters: aggregates 100% of rows in the
  selected dataset and groups markers cleanly by (country, city).
- NEVER assigns the company HQ country or timezone to dataset operations:
  resolves real coordinates/places via `geo_resolver`, emitting
  "Localisation non déterminée" and timezone=None when unverifiable.
- NEVER labels historical imports as Live or fabricates revenue/sales/routes.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.base import DatasetStatus
from backend.app.models.commerce_connection import CommerceConnection, NormalizedCommerceRecord
from backend.app.models.company import Company
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.models.crm import CRMAddress, CRMAppointment, CRMClient, CRMLead
from backend.app.models.dataset import Dataset
from backend.app.models.live_intelligence import LiveBusinessEvent
from backend.app.models.tax_intelligence import TaxEstablishment
from backend.app.services.data_freshness_service import DataFreshnessService
from backend.app.services.geo_resolver import (
    UNKNOWN_LOCATION_LABEL,
    ResolvedGeo,
    StoredCoordinateLocation,
    preserve_stored_coordinates,
    country_label_fr,
    resolve_coordinates,
    resolve_place,
    season_for_date_and_lat,
)
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.retail_source_service import RetailSourceService
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_ingestion.type_inference import _ISO_CURRENCY_CODES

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
ALLOWED_PERIODS = ("today", "24h", "7d", "30d", "all")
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
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    if abs(lat) < 1e-6 and abs(lng) < 1e-6:
        return None
    return lat, lng


def _safe_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        f = float(value)
        return f if math.isfinite(f) else None
    text = str(value).strip().replace("$", "").replace(",", "").replace(" ", "")
    if not text:
        return None
    try:
        f = float(text)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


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
    geo = resolve_coordinates(latitude, longitude)
    tz = company.timezone or (geo.timezone if geo else None)
    return {
        "id": str(company.id),
        "layer": "sites",
        "name": company.name,
        "city": company.city or (geo.city if geo else None),
        "country": country_label_fr(company.country) if company.country else (geo.country if geo else UNKNOWN_LOCATION_LABEL),
        "country_code": geo.country_code if geo else None,
        "timezone": tz,
        "latitude": latitude,
        "longitude": longitude,
        "precision": company.location_precision or "city_center",
        "street": None,
        "region": region or (geo.region if geo else None),
        "continent": geo.continent if geo else None,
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
    geo = resolve_coordinates(latitude, longitude)
    return {
        "id": marker_id,
        "layer": layer,
        "name": name,
        "city": address.city or (geo.city if geo else None),
        "country": address.country or (geo.country if geo else UNKNOWN_LOCATION_LABEL),
        "country_code": geo.country_code if geo else None,
        "timezone": (geo.timezone if geo else None) or timezone_name,
        "latitude": latitude,
        "longitude": longitude,
        "precision": "stored_address",
        "street": address.street,
        "region": _stored_region(address.state_province, geo.region if geo else None),
        "continent": geo.continent if geo else None,
    }



def _lead_marker(lead: CRMLead, timezone_name: str | None) -> dict[str, Any] | None:
    extra = lead.extra_data if isinstance(lead.extra_data, dict) else {}
    coords = _finite_coord(extra.get("latitude"), extra.get("longitude"))
    if coords is None:
        return None
    latitude, longitude = coords
    geo = resolve_coordinates(latitude, longitude)
    city = extra.get("city")
    country = extra.get("country")
    return {
        "id": f"lead:{lead.id}",
        "layer": "prospects",
        "name": lead.full_name,
        "city": (city if isinstance(city, str) else None) or (geo.city if geo else None),
        "country": (country if isinstance(country, str) else None) or (geo.country if geo else UNKNOWN_LOCATION_LABEL),
        "country_code": geo.country_code if geo else None,
        "timezone": (geo.timezone if geo else None) or timezone_name,
        "latitude": latitude,
        "longitude": longitude,
        "precision": "stored_address",
        "street": extra.get("street") if isinstance(extra.get("street"), str) else None,
        "region": _stored_region(
            extra.get("region"),
            extra.get("state"),
            extra.get("province"),
            extra.get("state_province"),
            geo.region if geo else None,
        ),
        "continent": geo.continent if geo else None,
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
        raw = value.strip()
        try:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            stamp = None
            for fmt in (
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d",
                "%m/%d/%Y",
                "%d/%m/%Y",
                "%m-%d-%Y",
                "%d-%m-%Y",
                "%Y/%m/%d",
                "%Y/%m/%d %H:%M:%S",
            ):
                try:
                    stamp = datetime.strptime(raw.split(".")[0], fmt)
                    break
                except ValueError:
                    continue
            if stamp is None:
                return None
    else:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp


def _period_cutoff(period: str | None) -> datetime | None:
    if not period or period == "all":
        return None
    now = datetime.now(timezone.utc)
    if period == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "24h":
        return now - timedelta(hours=24)
    if period == "7d":
        return now - timedelta(days=7)
    if period == "30d":
        return now - timedelta(days=30)
    return None


def _is_historical_event(ev: LiveBusinessEvent) -> bool:
    if str(ev.source_mode or "").lower() == "file_import":
        return True
    prov = str(ev.provenance or "").lower()
    return "historical_import" in prov or prov.startswith("dataset:") or "live_demo" in prov or "demo_simulation" in prov


def _event_wave_kind(event_type: str, status: str) -> str:
    et = (event_type or "").lower()
    st = (status or "").lower()
    if any(tok in st for tok in ("fail", "error", "cancel", "reject")):
        return "error"
    if any(tok in st for tok in ("warn", "delay", "pending", "attention")):
        return "warning"
    if "payment" in et or "paiement" in et or "settled" in et:
        return "payment"
    if any(tok in et for tok in ("delivery", "livraison", "ship", "route", "dispatch", "transit")):
        return "delivery"
    return "sale"


def _find_col(lower_map: dict[str, str], exact: tuple[str, ...], substrings: tuple[str, ...] = ()) -> str | None:
    for cand in exact:
        if cand in lower_map:
            return lower_map[cand]
    for sub in substrings:
        found = next((orig for kl, orig in lower_map.items() if sub in kl), None)
        if found:
            return found
    return None


class GlobalIntelligenceService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_available_datasets(self, company_id: UUID) -> list[dict[str, Any]]:
        rows = list(
            self._session.scalars(
                select(Dataset)
                .where(
                    Dataset.company_id == company_id,
                    Dataset.status == DatasetStatus.READY,
                )
                .order_by(Dataset.uploaded_at.desc())
            ).all()
        )
        return [
            {
                "id": str(ds.id),
                "name": ds.name,
                "rows_count": int(ds.rows_count or 0),
                "columns_count": int(ds.columns_count or 0),
                "uploaded_at": ds.uploaded_at.isoformat() if ds.uploaded_at else None,
                "status": ds.status.value if hasattr(ds.status, "value") else str(ds.status),
                "dataset_kind": self._classify_dataset_kind(ds.name, tuple(str(item.get("name")) for item in ((ds.profile.schema_json or {}).get("columns") or []) if isinstance(item, dict) and item.get("name")) if ds.profile is not None else ()),
            }
            for ds in rows
        ]

    @staticmethod
    def _classify_dataset_kind(name: str | None, columns: tuple[str, ...] = ()) -> str:
        # Content wins over filename. A filename is not evidence of a business domain.

        from shared.ai_engine.dataset_ingestion.quality_requirements import detect_source_quality_type

        normalized = {str(column).strip().lower().replace(" ", "_") for column in columns}
        source_type = detect_source_quality_type(columns=columns)
        if source_type == "transport_delivery" or normalized & {"delivery_id", "delivery_number", "shipment_id", "tracking_number", "dispatch_id"}:
            return "delivery"
        if source_type in {"retail_commerce", "accounting_invoice"}:
            return "commerce"
        return "operations"

    def list_available_connectors(self, company_id: UUID) -> list[dict[str, Any]]:
        conns = list(
            self._session.scalars(
                select(CommerceConnection)
                .where(CommerceConnection.company_id == company_id)
                .order_by(CommerceConnection.updated_at.desc())
            ).all()
        )
        result: list[dict[str, Any]] = []
        for conn in conns:
            st = str(conn.status or "").upper()
            is_demo = bool(getattr(conn, "is_demo", False))
            has_creds = bool(getattr(conn, "encrypted_credentials", None))
            is_live_ready = (not is_demo) and has_creds and st in {"CONNECTED", "SYNCING", "READY", "COMPLETED"}
            result.append({
                "id": str(conn.id),
                "provider": conn.provider,
                "display_name": conn.display_name or conn.external_account_id or conn.provider,
                "status": st,
                "connection_status": "DEMO" if is_demo else ("CONNECTED" if is_live_ready else st),
                "is_live": is_live_ready,
                "is_demo": is_demo,
                "last_successful_sync": conn.last_successful_sync.isoformat() if conn.last_successful_sync else None,
                "records_processed": int(conn.records_processed or 0),
            })
        return result

    def snapshot(
        self,
        tenant: TenantContext,
        *,
        mode: str = "global",
        layers: list[str] | None = None,
        crm_allowed: bool = False,
        dataset_id: UUID | None = None,
        connector_id: str | None = None,
        period: str = "all",
        reporting_currency: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """Single-flight wrapper (non-live modes) around the Global Intelligence snapshot."""
        from backend.app.core.cache import tenant_cache

        kwargs: dict[str, Any] = dict(
            mode=mode, layers=layers, crm_allowed=crm_allowed, dataset_id=dataset_id,
            connector_id=connector_id, period=period, reporting_currency=reporting_currency,
            page=page, page_size=page_size,
        )
        if mode == "live":
            return self._snapshot_impl(tenant, **kwargs)
        coalesce_key = (
            f"{tenant.user_id or ''}:{mode}:{period}:{','.join(sorted(layers or []))}:{int(bool(crm_allowed))}:"
            f"{dataset_id or ''}:{connector_id or ''}:{reporting_currency or ''}:{page}:{page_size}"
        )
        with tenant_cache.coalesce("global_intel_sf", tenant.company_id, coalesce_key):
            return self._snapshot_impl(tenant, **kwargs)

    def _snapshot_impl(
        self,
        tenant: TenantContext,
        *,
        mode: str = "global",
        layers: list[str] | None = None,
        crm_allowed: bool = False,
        dataset_id: UUID | None = None,
        connector_id: str | None = None,
        period: str = "all",
        reporting_currency: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        import copy
        from backend.app.core.cache import tenant_cache

        normalized_mode = mode if mode in ALLOWED_MODES else "global"
        normalized_period = period if period in ALLOWED_PERIODS else "all"
        requested = [layer for layer in (layers or list(ALLOWED_LAYERS)) if layer in ALLOWED_LAYERS]
        if not requested:
            requested = ["sites"]

        gi_cache_key = f"{tenant.user_id or ''}:{normalized_mode}:{normalized_period}:{','.join(sorted(requested))}:{int(bool(crm_allowed))}:{dataset_id or ''}:{connector_id or ''}:{reporting_currency or ''}:{page}:{page_size}"
        if normalized_mode != "live":
            cached_gi = tenant_cache.get("global_intel_snapshot", tenant.company_id, gi_cache_key)
            if cached_gi is not None:
                return copy.deepcopy(cached_gi)

        company = self._session.scalar(select(Company).where(Company.id == tenant.company_id))
        if company is None:
            raise LookupError("company_not_found")

        legal = self._session.scalar(
            select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == company.id)
        )
        company_site = stored_company_site_marker(
            company,
            _stored_region(
                legal.registered_address_state_province if legal is not None else None,
                legal.province_state if legal is not None else None,
            ),
        )

        available_datasets = self.list_available_datasets(tenant.company_id)
        available_connectors = self.list_available_connectors(tenant.company_id)
        source_state = self._source_state(tenant)
        live_fresh = source_state.get("freshness") in {"LIVE", "NEAR_REALTIME", "SYNCED"}

        markers: list[dict[str, Any]] = []
        unavailable: dict[str, str] = {}
        arcs: list[dict[str, Any]] = []
        selected_dataset_meta: dict[str, Any] | None = None
        summary_kpis: list[dict[str, Any]] = []
        operations_page: dict[str, Any] = {"items": [], "total": 0, "page": page, "page_size": page_size, "has_more": False}

        # Historical mode OR explicit dataset_id: EXCLUSIVELY selected dataset when datasets exist!
        if normalized_mode == "history" or (normalized_mode == "global" and dataset_id is not None):
            target_ds_id = dataset_id or self._resolve_default_dataset_id(tenant, available_datasets)
            if target_ds_id is not None:
                ds_result = self._build_single_dataset_view(
                    tenant,
                    target_ds_id,
                    period=normalized_period,
                    reporting_currency=reporting_currency,
                    company_currency=getattr(company, "currency_code", None),
                    company_site=company_site,
                    page=page,
                    page_size=page_size,
                )
                markers = ds_result["markers"]
                arcs = ds_result.get("arcs", [])
                selected_dataset_meta = ds_result["selected_dataset"]
                summary_kpis = ds_result["summary_kpis"]
                operations_page = ds_result["operations"]
            else:
                # No imported dataset yet: expose tenant's authorized historical records (CRM / commerce / sites)
                if "sites" in requested and company_site is not None:
                    markers.append(company_site)
                crm_layers = [layer for layer in requested if layer in CRM_LAYERS]
                if crm_layers and not crm_allowed:
                    for layer in crm_layers:
                        unavailable[layer] = "crm_module_or_permission_required"
                elif crm_layers:
                    markers.extend(self._crm_markers(tenant.company_id, company, crm_layers, normalized_mode))
                commerce_layers = [layer for layer in requested if layer in COMMERCE_LAYERS]
                if commerce_layers:
                    markers.extend(self._commerce_markers(tenant.company_id, company, commerce_layers, normalized_mode))
                if "branches" in requested:
                    markers.extend(self._branch_markers(tenant.company_id, company))
            for layer in ("orders", "deliveries"):
                if layer in requested and not any(m.get("layer") == layer for m in markers):
                    unavailable[layer] = "no_stored_coordinates"
        elif normalized_mode == "live":
            live_result = self._build_live_view(
                tenant,
                company=company,
                connector_id=connector_id,
                period=normalized_period,
                page=page,
                page_size=page_size,
                live_fresh=live_fresh,
                requested=requested,
            )
            markers = list(live_result["markers"])
            arcs = live_result["arcs"]
            summary_kpis = live_result["summary_kpis"]
            operations_page = live_result["operations"]
            live_fresh = live_result["is_live"]
            if live_fresh:
                # Also include fresh authorized sites, CRM & commerce markers when Live freshness is verified
                if "sites" in requested and company_site is not None:

                    markers.append(company_site)
                crm_layers = [layer for layer in requested if layer in CRM_LAYERS]
                if crm_layers and not crm_allowed:
                    for layer in crm_layers:
                        unavailable[layer] = "crm_module_or_permission_required"
                elif crm_layers:
                    markers.extend(self._crm_markers(tenant.company_id, company, crm_layers, normalized_mode))
                commerce_layers = [layer for layer in requested if layer in COMMERCE_LAYERS]
                if commerce_layers:
                    markers.extend(self._commerce_markers(tenant.company_id, company, commerce_layers, normalized_mode))
                if "branches" in requested:
                    markers.extend(self._branch_markers(tenant.company_id, company))
            if not live_fresh:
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
                    "workspace": self._workspace_payload(company, legal, company_site),
                    "layers": requested,
                    "unavailable_layers": unavailable,
                    "overlays": overlays,
                    "source_state": {**source_state, "is_live": False},
                    "view": view,
                    "markers": [],
                    "arcs": [],
                    "available_datasets": available_datasets,
                    "selected_dataset": None,
                    "available_connectors": available_connectors,
                    "selected_connector_id": connector_id or "all",
                    "summary_kpis": summary_kpis,
                    "operations": operations_page,
                    "kpis": self._legacy_kpis([]),
                }
        else:
            # Global mode without explicit dataset_id: authorized stored sites + CRM + commerce + optional single active dataset
            if "sites" in requested and company_site is not None:
                markers.append(company_site)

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

            # Attach ONLY the single active/latest dataset (never mix 3 datasets!)
            if commerce_layers and available_datasets:
                default_ds_id = self._resolve_default_dataset_id(tenant, available_datasets)
                if default_ds_id is not None:
                    ds_result = self._build_single_dataset_view(
                        tenant,
                        default_ds_id,
                        period=normalized_period,
                        reporting_currency=reporting_currency,
                        company_currency=getattr(company, "currency_code", None),
                        company_site=company_site,
                        page=page,
                        page_size=page_size,
                    )
                    if ds_result["markers"]:
                        markers.extend(ds_result["markers"])
                        for layer in {item["layer"] for item in ds_result["markers"]}:
                            unavailable.pop(layer, None)
                    arcs = ds_result.get("arcs", [])
                    selected_dataset_meta = ds_result["selected_dataset"]
                    summary_kpis = ds_result["summary_kpis"]
                    operations_page = ds_result["operations"]

            for layer in ("employees", "warehouses", "suppliers"):
                if layer in requested:
                    unavailable[layer] = "no_stored_coordinates"

        view = suggest_scale(markers)
        overlays = self._overlays(tenant.company_id, company, markers, normalized_mode, crm_allowed)
        payload = {
            "scope": "tenant_authorized_geography",
            "mode": normalized_mode,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "workspace": self._workspace_payload(company, legal, company_site),
            "layers": requested,
            "unavailable_layers": unavailable,
            "overlays": overlays,
            "source_state": {**source_state, "is_live": live_fresh if normalized_mode == "live" else False},
            "view": view,
            "markers": markers,
            "arcs": arcs,
            "available_datasets": available_datasets,
            "selected_dataset": selected_dataset_meta,
            "available_connectors": available_connectors,
            "selected_connector_id": connector_id or "all",
            "summary_kpis": summary_kpis,
            "operations": operations_page,
            "kpis": self._legacy_kpis(markers),
        }
        if normalized_mode != "live":
            tenant_cache.set("global_intel_snapshot", tenant.company_id, gi_cache_key, copy.deepcopy(payload), ttl_seconds=45)
        return payload

    def _workspace_payload(
        self,
        company: Company,
        legal: CompanyLegalProfile | None,
        company_site: dict[str, Any] | None,
    ) -> dict[str, Any]:
        if company_site is not None:
            geo_status = "geocoded"
        elif company.city and company.country:
            geo_status = "pending_geocoding"
        else:
            geo_status = "saved"
        return {
            "company_name": company.name,
            "industry": company.industry,
            "sector_code": company.sector_code,
            "timezone": company.timezone,
            "city": company.city,
            "country": company.country,
            "street": legal.registered_address_street if legal is not None else None,
            "province_state": (
                (legal.registered_address_state_province or legal.province_state)
                if legal is not None
                else None
            ),
            "postal_code": legal.registered_address_postal_code if legal is not None else None,
            "latitude": company.latitude,
            "longitude": company.longitude,
            "location_precision": company.location_precision,
            "geocoding_source": company.geocoding_source,
            "geolocation_status": geo_status,
        }

    @staticmethod
    def _legacy_kpis(markers: list[dict[str, Any]]) -> dict[str, int]:
        return {
            "marker_count": len(markers),
            "site_count": sum(1 for item in markers if item["layer"] == "sites"),
            "client_count": sum(1 for item in markers if item["layer"] == "clients"),
            "prospect_count": sum(1 for item in markers if item["layer"] == "prospects"),
            "appointment_count": sum(1 for item in markers if item["layer"] == "appointments"),
            "order_count": sum(1 for item in markers if item["layer"] == "orders"),
            "delivery_count": sum(1 for item in markers if item["layer"] == "deliveries"),
            "branch_count": sum(1 for item in markers if item["layer"] == "branches"),
            "countries": len({item.get("country") for item in markers if item.get("country") and item.get("country") != UNKNOWN_LOCATION_LABEL}),
        }

    def _resolve_default_dataset_id(
        self,
        tenant: TenantContext,
        available_datasets: list[dict[str, Any]],
    ) -> UUID | None:
        try:
            ctx = RetailSourceService(self._session).context(tenant)
            active_id = ctx.get("source_id")
            if ctx.get("source_type") == "dataset" and active_id:

                active_str = str(active_id)
                if any(item["id"] == active_str for item in available_datasets):
                    return UUID(active_str)
        except Exception:
            pass
        return None

    def _build_single_dataset_view(
        self,
        tenant: TenantContext,
        dataset_id: UUID,
        *,
        period: str = "all",
        reporting_currency: str | None = None,
        company_currency: str | None = None,
        company_site: dict[str, Any] | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """Analyze EXCLUSIVELY one dataset over 100% of its rows (no 200-cluster cap, no HQ fallback)."""
        from backend.app.services.dataset_currency import get_dataset_declared_currency, normalize_currency_code
        from backend.app.services.fx_rates import convert_amount

        ds = self._session.scalar(
            select(Dataset).where(
                Dataset.id == dataset_id,
                Dataset.company_id == tenant.company_id,
                Dataset.status == DatasetStatus.READY,
            )
        )
        if ds is None:
            return {
                "markers": [],
                "arcs": [],
                "selected_dataset": None,
                "summary_kpis": [],
                "operations": {"items": [], "total": 0, "page": page, "page_size": page_size, "has_more": False},
            }

        declared_currency = get_dataset_declared_currency(self._session, ds.id)

        # Release open read transaction BEFORE parsing large cleaned CSV/Excel files on disk
        # so PostgreSQL idle_in_transaction_session_timeout never kills concurrent Globe 3D calls.
        if ds.mapping is not None and not ds.mapping.approved:
            return {"markers": [], "arcs": [], "selected_dataset": None, "summary_kpis": [], "operations": {"items": [], "total": 0, "page": page, "page_size": page_size, "has_more": False}}
        accepted_mapping = dict(ds.mapping.mapping_json.get("accepted") or {}) if ds.mapping is not None else None
        ds_id_val = ds.id
        ds_name_val = ds.name
        ds_rows_val = int(ds.rows_count or 0)
        ds_uploaded_val = ds.uploaded_at.isoformat() if ds.uploaded_at else None
        try:
            in_tx = getattr(self._session, "in_transaction", None)
            if callable(in_tx) and in_tx():
                # tenant_rls.after_begin restores the saved authenticated context
                # on the next transaction; do not reopen one just to bind RLS.
                self._session.commit()
        except Exception:
            pass

        try:
            from backend.app.dependencies.datasets import build_company_dataset_ingestion_service
            ingestion = build_company_dataset_ingestion_service(self._session)
            rows = list(ingestion.get_cleaned_rows(tenant, ds_id_val))
        except Exception:
            rows = []

        dataset_kind = self._classify_dataset_kind(ds_name_val, tuple(str(key) for key in rows[0]) if rows else ())
        target_layer = "deliveries" if dataset_kind == "delivery" else "orders"
        if not rows:
            return {
                "markers": [],
                "selected_dataset": {
                    "id": str(ds_id_val),
                    "name": ds_name_val,
                    "rows_count": ds_rows_val,
                    "valid_coords_count": 0,
                    "distinct_orders": 0,
                    "total_revenue": None,
                    "period_start": None,
                    "period_end": None,
                    "dataset_kind": dataset_kind,
                    "uploaded_at": ds_uploaded_val,
                },
                "summary_kpis": [],
                "operations": {"items": [], "total": 0, "page": page, "page_size": page_size, "has_more": False},
            }

        sample_keys = [str(k) for k in rows[0].keys()]
        lower_map = {k.strip().lower(): k for k in sample_keys}
        lat_key = _find_col(lower_map, ("latitude", "lat", "delivery_lat", "dest_lat", "customer_latitude"), ("latitude", "_lat"))
        lng_key = _find_col(lower_map, ("longitude", "lng", "lon", "delivery_lng", "delivery_lon", "dest_lng", "customer_longitude"), ("longitude", "_lng", "_lon"))
        origin_lat_key = _find_col(lower_map, ("origin_latitude", "origin_lat", "pickup_latitude", "pickup_lat", "from_latitude", "from_lat"))
        origin_lng_key = _find_col(lower_map, ("origin_longitude", "origin_lng", "origin_lon", "pickup_longitude", "pickup_lng", "pickup_lon", "from_longitude", "from_lng"))
        city_key = _find_col(lower_map, ("city", "ville", "customer_city", "delivery_city"))
        region_key = _find_col(lower_map, ("state", "province", "state_province", "customer_state", "region"))
        country_key = _find_col(lower_map, ("country", "pays", "customer_country", "country_code"))
        date_key = _find_col(
            lower_map,
            ("order date", "order_date", "delivery_date", "accept_time", "delivered_at", "date", "timestamp", "created_at", "ship date", "ship_date"),
            ("accept_time", "delivery_time", "date", "time"),
        )
        ship_date_key = _find_col(lower_map, ("ship date", "ship_date", "delivery_time"))
        ref_key = _find_col(
            lower_map,
            ("order id", "order_id", "delivery_id", "reference", "ref", "tracking_id", "id"),
            ("order_id", "order id", "delivery_id"),
        )
        amount_key = _find_col(lower_map, ("sales", "total", "total_amount", "amount", "revenue", "montant", "price"))
        status_key = _find_col(lower_map, ("status", "statut", "state_label", "delivery_status", "fulfillment_status"))
        currency_key = _find_col(lower_map, ("currency", "devise"))
        customer_key = _find_col(lower_map, ("customer name", "customer_name", "customer id", "customer_id", "client"))

        if accepted_mapping is not None:
            # A confirmed semantic mapping takes precedence over header guesses.
            # If a mapped business field is absent, report it as unavailable.
            canonical_to_column = {
                canonical: column
                for column, canonical in accepted_mapping.items()
                if column in sample_keys
            }
            ref_key = canonical_to_column.get("order_id")
            amount_key = canonical_to_column.get("total_amount")
            currency_key = canonical_to_column.get("currency")
            customer_key = canonical_to_column.get("customer_id")
            date_key = canonical_to_column.get("order_timestamp") or canonical_to_column.get("delivery_timestamp")
            ship_date_key = canonical_to_column.get("delivery_timestamp")
            country_key = canonical_to_column.get("customer_country") or country_key
            status_key = canonical_to_column.get("order_status") or canonical_to_column.get("fulfillment_status") or status_key


        cutoff = _period_cutoff(period)
        # Group by (country_code or country, city_norm) -> ZERO duplicate markers with the same city name!
        clusters: dict[tuple[str, str, str], dict[str, Any]] = {}
        distinct_orders: set[str] = set()
        distinct_customers: set[str] = set()
        distinct_cities: set[tuple[str, str, str]] = set()
        source_localities: set[tuple[str, str, str]] = set()
        total_revenue = 0.0
        revenue_by_currency: dict[str, float] = {}
        unknown_currency_revenue = 0.0
        currency_values: set[str | None] = set()
        valid_coords_count = 0
        min_dt: datetime | None = None
        max_dt: datetime | None = None
        source_arcs: list[dict[str, Any]] = []
        total_rows_in_period = 0
        # Keep only the page window rows in memory to stay fast on 31,415+ row files
        page_start = (page - 1) * page_size
        page_end = page_start + page_size
        sampled_ops: list[dict[str, Any]] = []
        # Memoize repeated place/coord resolutions for speed on 31k+ rows
        coord_cache: dict[tuple[float, float], ResolvedGeo | None] = {}
        place_cache: dict[tuple[str, str, str], ResolvedGeo | None] = {}

        for idx, row in enumerate(rows):
            dt = _parse_timestamp(row.get(date_key)) if date_key else None
            if dt is None and ship_date_key and ship_date_key != date_key:
                dt = _parse_timestamp(row.get(ship_date_key))
            if cutoff is not None and dt is not None and dt < cutoff:
                continue
            if dt is not None:
                if min_dt is None or dt < min_dt:
                    min_dt = dt
                if max_dt is None or dt > max_dt:
                    max_dt = dt

            geo: ResolvedGeo | StoredCoordinateLocation | None = None
            raw_lat_lng = _finite_coord(row.get(lat_key), row.get(lng_key)) if (lat_key and lng_key) else None
            if raw_lat_lng is not None:
                key_c = (round(raw_lat_lng[0], 2), round(raw_lat_lng[1], 2))
                if key_c not in coord_cache:
                    coord_cache[key_c] = resolve_coordinates(raw_lat_lng[0], raw_lat_lng[1])
                geo = coord_cache[key_c]
                if geo is None:
                    geo = preserve_stored_coordinates(
                        *raw_lat_lng,
                        city=str(row.get(city_key) or "") if city_key else None,
                        region=str(row.get(region_key) or "") if region_key else None,
                        country=str(row.get(country_key) or "") if country_key else None,
                    )
            elif city_key or region_key or country_key:
                c_val = str(row.get(city_key) or "").strip() if city_key else ""
                r_val = str(row.get(region_key) or "").strip() if region_key else ""
                co_val = str(row.get(country_key) or "").strip() if country_key else ""
                pkey = (c_val.lower(), r_val.lower(), co_val.lower())
                if pkey not in place_cache:
                    place_cache[pkey] = resolve_place(c_val or None, r_val or None, co_val or None)
                geo = place_cache[pkey]

            row_amount = _safe_float(row.get(amount_key)) if amount_key else None

            raw_currency = str(row.get(currency_key) or "").strip().upper() if currency_key else ""
            explicit_currency = raw_currency if raw_currency in _ISO_CURRENCY_CODES and raw_currency != "XXX" else None
            row_currency = explicit_currency or declared_currency
            if row_amount is not None:
                total_revenue += row_amount
                currency_values.add(row_currency)
                if row_currency:
                    revenue_by_currency[row_currency] = revenue_by_currency.get(row_currency, 0.0) + row_amount
                else:
                    unknown_currency_revenue += row_amount

            ref_val = str(row.get(ref_key) or "").strip() if ref_key else ""
            # An arc is a documented relation between two source coordinates,
            # never a guessed delivery route from HQ or the first marker.
            if (len(source_arcs) < 16 and raw_lat_lng is not None and origin_lat_key
                    and origin_lng_key and origin_lat_key != lat_key and origin_lng_key != lng_key):
                origin = _finite_coord(row.get(origin_lat_key), row.get(origin_lng_key))
                if origin is not None and origin != raw_lat_lng:
                    source_arcs.append({
                        "id": f"arc:{ds.id}:{idx}",
                        "fromLat": origin[0], "fromLng": origin[1],
                        "toLat": raw_lat_lng[0], "toLng": raw_lat_lng[1],
                        "kind": "delivery" if dataset_kind == "delivery" else "relation",
                        "label": ref_val or "Source coordinates",
                        "color": "#a855f7" if dataset_kind == "delivery" else "#22d3ee",
                    })

            if ref_val:
                distinct_orders.add(ref_val)
            if customer_key:
                cust_val = str(row.get(customer_key) or "").strip()
                if cust_val:
                    distinct_customers.add(cust_val)

            source_city = str(row.get(city_key) or "").strip().casefold() if city_key else ""
            if source_city:
                source_country = str(row.get(country_key) or "").strip().casefold() if country_key else ""
                source_region = str(row.get(region_key) or "").strip().casefold() if region_key else ""
                source_localities.add((source_country, source_region, source_city))

            if geo is not None:
                valid_coords_count += 1
                city_disp = (str(row.get(city_key)).strip() if city_key and row.get(city_key) not in (None, "") else None) or geo.city
                country_disp = geo.country
                region_disp = geo.region or (str(row.get(region_key)).strip() if region_key and row.get(region_key) not in (None, "") else None)
                tz_disp: str | None = geo.timezone
                locality_key = (city_disp or region_disp or geo.country).strip().lower()
                if isinstance(geo, StoredCoordinateLocation):
                    # Do not merge unnamed or unverified localities across the world.
                    locality_key += f":{geo.latitude:.2f}:{geo.longitude:.2f}"
                cluster_key = (geo.country_code or country_disp.casefold(), (region_disp or "").strip().lower(), locality_key)
                if city_disp:
                    distinct_cities.add((cluster_key[0], cluster_key[1], city_disp.casefold()))
                existing = clusters.get(cluster_key)
                lat_val = raw_lat_lng[0] if raw_lat_lng else geo.latitude
                lng_val = raw_lat_lng[1] if raw_lat_lng else geo.longitude
                if existing is not None:
                    existing["marker_count"] += 1
                    existing["operations_count"] += 1
                    if row_amount is not None:
                        existing["revenue_total"] = (existing.get("revenue_total") or 0.0) + row_amount
                        existing["_currencies"].add(row_currency)
                    if ref_val and len(existing["_order_set"]) < 50000:
                        existing["_order_set"].add(ref_val)
                    # Running centroid for exact lat/lng datasets
                    if raw_lat_lng:
                        n = existing["marker_count"]
                        existing["latitude"] = existing["latitude"] + (lat_val - existing["latitude"]) / n
                        existing["longitude"] = existing["longitude"] + (lng_val - existing["longitude"]) / n
                else:
                    label_name = city_disp or region_disp or country_disp
                    clusters[cluster_key] = {
                        "id": f"ds:{ds.id}:{target_layer}:{geo.country_code}:{cluster_key[1]}:{cluster_key[2]}",
                        "layer": target_layer,
                        "name": label_name,
                        "city": city_disp,
                        "country": country_disp,
                        "country_code": geo.country_code,
                        "region": region_disp,
                        "continent": geo.continent,
                        "timezone": tz_disp,
                        "latitude": lat_val,
                        "longitude": lng_val,
                        "precision": geo.precision,
                        "street": None,
                        "source_dataset": ds.name,
                        "source_dataset_id": str(ds.id),
                        "marker_count": 1,
                        "operations_count": 1,
                        "revenue_total": row_amount,
                        "currency": row_currency,
                        "_currencies": {row_currency} if row_amount is not None else set(),
                        "last_occurred_at": dt.isoformat() if dt else None,
                        "_order_set": {ref_val} if ref_val else set(),
                    }
            else:
                city_disp = str(row.get(city_key)).strip() if city_key and row.get(city_key) not in (None, "") else None
                country_disp = UNKNOWN_LOCATION_LABEL
                region_disp = str(row.get(region_key)).strip() if region_key and row.get(region_key) not in (None, "") else None
                tz_disp = None
                lat_val = None
                lng_val = None

            if page_start <= total_rows_in_period < page_end:
                status_raw = str(row.get(status_key) or "").strip() if status_key else ""
                if not status_raw:
                    status_raw = "Non renseigné"
                sampled_ops.append({
                    "id": f"{ds.id}:{idx}",
                    "reference": ref_val or f"OP-{idx + 1:06d}",
                    "occurred_at": dt.isoformat() if dt else None,
                    "city": city_disp,
                    "country": country_disp,
                    "region": region_disp,
                    "timezone": tz_disp,
                    "status": status_raw,
                    "operation_type": "Livraison (historique)" if dataset_kind == "delivery" else "Commande (historique)" if dataset_kind == "commerce" else "Opération (historique)",
                    "amount": round(row_amount, 2) if row_amount is not None else None,
                    "currency": row_currency,
                    "latitude": lat_val,
                    "longitude": lng_val,
                    "season": season_for_date_and_lat(dt, lat_val) if (dt and lat_val is not None) else None,
                    "has_receipt": False,
                    "receipt_id": None,
                    "source_name": ds.name,
                })
            total_rows_in_period += 1

        markers: list[dict[str, Any]] = []
        for cluster in sorted(clusters.values(), key=lambda c: c["marker_count"], reverse=True):
            order_set = cluster.pop("_order_set", set())
            cluster["distinct_orders"] = len(order_set)
            currencies = cluster.pop("_currencies", set())
            cluster["currency"] = next(iter(currencies)) if len(currencies) == 1 else None
            if len(currencies) > 1:
                cluster["revenue_total"] = None
            revenue_total = cluster.get("revenue_total")
            if revenue_total is not None:
                cluster["revenue_total"] = round(revenue_total, 2)
                cluster["amount"] = f"{cluster['revenue_total']:,.2f} {cluster.get('currency') or ''}".strip()
            markers.append(cluster)

        period_label = (
            f"{min_dt.strftime('%d %b %Y')} — {max_dt.strftime('%d %b %Y')}"
            if (min_dt and max_dt)
            else "À confirmer"
        )
        # Authoritative currency resolution: NEVER sum disparate currencies raw, NEVER invent a currency.
        known_currencies = sorted(revenue_by_currency.keys())
        rounded_by_currency = {k: round(v, 2) for k, v in sorted(revenue_by_currency.items())}
        fx_rates_used: list[dict[str, Any]] = []
        currency_needs_selection = False
        active_reporting_currency: str | None = None

        if len(known_currencies) == 1 and unknown_currency_revenue == 0.0:
            revenue_currency: str | None = known_currencies[0]
            rounded_revenue: float | None = rounded_by_currency[known_currencies[0]]
            active_reporting_currency = revenue_currency
        elif len(known_currencies) > 1:
            # Option A: never silently sum or convert disparate currencies on default snapshots.
            # Convert via timestamped ECB/Frankfurter FX ONLY when user explicitly supplies reporting_currency.
            req_cur = normalize_currency_code(reporting_currency)
            if req_cur is None:
                revenue_currency = None
                rounded_revenue = None
                active_reporting_currency = None
            else:
                active_reporting_currency = req_cur
                converted_sum = 0.0
                all_converted = (unknown_currency_revenue == 0.0)
                for src_cur, src_total in rounded_by_currency.items():
                    if src_cur == req_cur:
                        converted_sum += src_total
                        continue
                    quote = convert_amount(src_total, src_cur, req_cur)
                    if quote.get("unavailable"):
                        all_converted = False
                        break
                    converted_sum += float(quote["amount"])
                    fx_rates_used.append({
                        "from": src_cur,
                        "to": req_cur,
                        "rate": quote.get("rate"),
                        "rate_date": quote.get("rate_date"),
                        "source": quote.get("source"),
                        "original_amount": src_total,
                    })
                revenue_currency = req_cur if all_converted else None
                rounded_revenue = round(converted_sum, 2) if all_converted else None
        elif unknown_currency_revenue > 0.0 or total_revenue > 0.0:
            # Numeric amounts exist without any explicit or user-confirmed currency.
            revenue_currency = None
            rounded_revenue = round(total_revenue, 2)
            currency_needs_selection = True
        else:
            revenue_currency = declared_currency
            rounded_revenue = None

        arcs = source_arcs

        if dataset_kind == "delivery":
            summary_kpis = [
                {"key": "rows_imported", "label": "Lignes importées", "value": total_rows_in_period, "kind": "count"},
                {"key": "valid_coords", "label": "Coordonnées valides", "value": valid_coords_count, "kind": "count"},
                {"key": "source_type", "label": "Source", "value": "Fichier importé", "kind": "text"},
                {"key": "period_span", "label": "Période", "value": period_label, "kind": "text"},
            ]
        elif dataset_kind == "commerce":
            summary_kpis = [
                {"key": "rows_imported", "label": "Lignes importées", "value": total_rows_in_period, "kind": "count"},
                {"key": "distinct_orders", "label": "Commandes", "value": len(distinct_orders) if ref_key else None, "kind": "count"},
                {"key": "revenue", "label": "Chiffre d'affaires", "value": rounded_revenue, "kind": "currency", "currency": revenue_currency},
                {"key": "cities_covered", "label": "Villes géolocalisées", "value": len(distinct_cities), "kind": "count"},
            ]
        else:
            summary_kpis = [
                {"key": "rows_imported", "label": "Lignes importées", "value": total_rows_in_period, "kind": "count"},
                {"key": "valid_coords", "label": "Coordonnées valides", "value": valid_coords_count, "kind": "count"},
                {"key": "cities_covered", "label": "Villes géolocalisées", "value": len(distinct_cities), "kind": "count"},
                {"key": "period_span", "label": "Période", "value": period_label, "kind": "text"},
            ]

        return {
            "markers": markers,
            "arcs": arcs,
            "selected_dataset": {
                "id": str(ds.id),
                "name": ds.name,
                "rows_count": total_rows_in_period,
                "valid_coords_count": valid_coords_count,
                "distinct_orders": len(distinct_orders),
                "distinct_customers": len(distinct_customers),
                "distinct_source_localities": len(source_localities),
                "distinct_geocoded_localities": len(distinct_cities),
                "total_revenue": rounded_revenue,
                "currency": revenue_currency,
                "currency_confirmed": revenue_currency is not None,
                "currency_needs_selection": currency_needs_selection,
                "declared_currency": declared_currency,
                "reporting_currency": active_reporting_currency,
                "available_currencies": known_currencies,
                "revenue_by_currency": rounded_by_currency,
                "fx_rates_used": fx_rates_used,
                "mixed_currencies": len(known_currencies) > 1,
                "period_start": min_dt.isoformat() if min_dt else None,
                "period_end": max_dt.isoformat() if max_dt else None,
                "dataset_kind": dataset_kind,
                "uploaded_at": ds.uploaded_at.isoformat() if ds.uploaded_at else None,
            },
            "summary_kpis": summary_kpis,
            "operations": {
                "items": sampled_ops,
                "total": total_rows_in_period,
                "page": page,
                "page_size": page_size,
                "has_more": page_end < total_rows_in_period,
            },
        }

    def _build_live_view(
        self,
        tenant: TenantContext,
        *,
        company: Company,
        connector_id: str | None,
        period: str,
        page: int,
        page_size: int,
        live_fresh: bool,
        requested: list[str],
    ) -> dict[str, Any]:
        """Build strictly real-time connector view — NEVER mixes historical file imports."""
        cutoff = _period_cutoff(period if period != "all" else "today")
        stmt = select(LiveBusinessEvent).where(LiveBusinessEvent.company_id == tenant.company_id)
        if cutoff is not None:
            stmt = stmt.where(LiveBusinessEvent.occurred_at >= cutoff)
        if connector_id and connector_id != "all":
            try:
                conn_uuid = UUID(connector_id)
                conn_row = self._session.scalar(
                    select(CommerceConnection).where(
                        CommerceConnection.id == conn_uuid,
                        CommerceConnection.company_id == tenant.company_id,
                    )
                )
                if conn_row is not None:
                    stmt = stmt.where(LiveBusinessEvent.provenance.ilike(f"%{conn_row.provider}%"))
            except ValueError:
                stmt = stmt.where(LiveBusinessEvent.provenance.ilike(f"%{connector_id}%"))
        events = [
            ev
            for ev in self._session.scalars(stmt.order_by(LiveBusinessEvent.occurred_at.desc()).limit(500)).all()
            if not _is_historical_event(ev)
        ]

        # If real non-historical events arrived recently, mark stream genuinely live!
        has_recent_real_event = bool(events) and any(
            (ev.occurred_at.replace(tzinfo=timezone.utc) if ev.occurred_at.tzinfo is None else ev.occurred_at)
            >= datetime.now(timezone.utc) - timedelta(hours=24)
            for ev in events
        )
        effective_live = live_fresh or has_recent_real_event

        orders_count = 0
        deliveries_count = 0
        payments_count = 0
        clusters: dict[tuple[str, str], dict[str, Any]] = {}
        ops_items: list[dict[str, Any]] = []

        for ev in events:
            et = str(ev.event_type or "")
            low = et.lower()
            if any(t in low for t in ("order", "sale", "commande", "vente")):
                orders_count += 1
            if any(t in low for t in ("delivery", "livraison", "ship", "transit")):
                deliveries_count += 1
            if any(t in low for t in ("payment", "paiement", "settled")):
                payments_count += 1

            payload = ev.payload_json if isinstance(ev.payload_json, dict) else {}
            coords = stored_coords_from_mapping(payload)
            if coords is None:
                coords = stored_coords_from_mapping(payload.get("geo"))
            nested_geo = payload.get("geo")
            if not isinstance(nested_geo, dict):
                nested_geo = {}
            source_city = str(payload.get("city") or nested_geo.get("city") or "") or None
            source_region = str(payload.get("region") or payload.get("state") or nested_geo.get("region") or "") or None
            source_country = str(payload.get("country") or nested_geo.get("country") or "") or None
            geo: ResolvedGeo | StoredCoordinateLocation | None = resolve_coordinates(*coords) if coords is not None else None
            if geo is None and coords is not None:
                geo = preserve_stored_coordinates(*coords, city=source_city, region=source_region, country=source_country)
            elif geo is None:
                geo = resolve_place(source_city, source_region, source_country)

            occ = ev.occurred_at.replace(tzinfo=timezone.utc) if ev.occurred_at.tzinfo is None else ev.occurred_at
            city_disp = source_city or (geo.city if geo else None)
            country_disp = geo.country if geo else UNKNOWN_LOCATION_LABEL
            tz_disp = geo.timezone if geo else None
            lat_val = coords[0] if coords else (geo.latitude if geo else None)
            lng_val = coords[1] if coords else (geo.longitude if geo else None)
            wave_kind = _event_wave_kind(et, str(ev.status or ""))

            if geo is not None and lat_val is not None and lng_val is not None:
                locality_key = (city_disp or geo.country).strip().lower()
                if isinstance(geo, StoredCoordinateLocation):
                    locality_key += f":{lat_val:.2f}:{lng_val:.2f}"
                ckey = (geo.country_code or country_disp.casefold(), f"{(geo.region or '').casefold()}:{locality_key}")
                if ckey not in clusters:
                    clusters[ckey] = {
                        "id": f"live:{geo.country_code}:{ckey[1]}",
                        "layer": "deliveries" if wave_kind == "delivery" else "orders",
                        "name": city_disp or geo.country,
                        "city": city_disp,
                        "country": country_disp,
                        "country_code": geo.country_code,
                        "region": geo.region,
                        "continent": geo.continent,
                        "timezone": tz_disp,
                        "latitude": lat_val,
                        "longitude": lng_val,
                        "precision": geo.precision,

                        "marker_count": 1,
                        "operations_count": 1,
                        "wave_kind": wave_kind,
                        "last_occurred_at": occ.isoformat(),
                    }
                else:
                    clusters[ckey]["marker_count"] += 1
                    clusters[ckey]["operations_count"] += 1

            ops_items.append({
                "id": str(ev.id),
                "reference": str(payload.get("reference") or payload.get("order_id") or ev.idempotency_key or str(ev.id)[:8]),
                "occurred_at": occ.isoformat(),
                "city": city_disp,
                "country": country_disp,
                "region": geo.region if geo else None,
                "timezone": tz_disp,
                "status": str(ev.status or "received"),
                "operation_type": et,
                "wave_kind": wave_kind,
                "amount": float(ev.amount) if ev.amount is not None else None,
                "currency": ev.currency if ev.currency in _ISO_CURRENCY_CODES and ev.currency != "XXX" else None,
                "latitude": lat_val,
                "longitude": lng_val,
                "season": season_for_date_and_lat(occ, lat_val) if lat_val is not None else None,
                "has_receipt": bool(payload.get("receipt_id") or payload.get("document_ref")),
                "receipt_id": payload.get("receipt_id") or payload.get("document_ref"),
                "source_name": str(ev.provenance or "live"),
            })

        last_event_at = events[0].occurred_at.isoformat() if events else None
        summary_kpis = [
            {"key": "orders", "label": "Commandes", "value": orders_count, "kind": "count"},
            {"key": "deliveries", "label": "Livraisons en cours", "value": deliveries_count, "kind": "count"},
            {"key": "payments", "label": "Paiements confirmés", "value": payments_count, "kind": "count"},
            {"key": "last_event", "label": "Dernier événement", "value": last_event_at, "kind": "timestamp"},
        ]

        start = (page - 1) * page_size
        end = start + page_size
        return {
            "is_live": effective_live,
            "markers": list(clusters.values()) if effective_live else [],
            "arcs": [],
            "summary_kpis": summary_kpis,
            "operations": {
                "items": ops_items[start:end] if effective_live else [],
                "total": len(ops_items) if effective_live else 0,
                "page": page,
                "page_size": page_size,
                "has_more": effective_live and end < len(ops_items),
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
            geo = resolve_coordinates(latitude, longitude)
            name = str(data.get("order_id") or record.source_record_id)
            raw_country = data.get("customer_country")
            country = (
                raw_country
                if isinstance(raw_country, str) and raw_country.strip()
                else (geo.country if geo else UNKNOWN_LOCATION_LABEL)
            )
            raw_city = data.get("customer_city")
            city = (
                raw_city
                if isinstance(raw_city, str) and raw_city.strip()
                else (geo.city if geo else None)
            )
            tz = geo.timezone if geo else None
            amount = data.get("total_amount")
            stored_amount = str(amount) if amount not in (None, "") else None
            region = _stored_region(
                data.get("customer_province"),
                data.get("customer_state"),
                data.get("shipping_province"),
                data.get("shipping_state"),
                geo.region if geo else None,
            )
            if "orders" in layers:
                markers.append({
                    "id": f"order:{record.id}",
                    "layer": "orders",
                    "name": name,
                    "city": city,
                    "country": country,
                    "country_code": geo.country_code if geo else None,
                    "timezone": tz,
                    "latitude": latitude,
                    "longitude": longitude,
                    "precision": "stored_provider_coordinates",
                    "street": data.get("customer_street") if isinstance(data.get("customer_street"), str) else None,
                    "amount": stored_amount,
                    "region": region,
                    "continent": geo.continent if geo else None,
                })
            status = str(data.get("fulfillment_status") or "").strip().lower()
            if "deliveries" in layers and status in _DELIVERY_STATUSES:
                markers.append({
                    "id": f"delivery:{record.id}",
                    "layer": "deliveries",
                    "name": name,
                    "city": city,
                    "country": country,
                    "country_code": geo.country_code if geo else None,
                    "timezone": tz,
                    "latitude": latitude,
                    "longitude": longitude,
                    "precision": "stored_provider_coordinates",
                    "street": data.get("customer_street") if isinstance(data.get("customer_street"), str) else None,
                    "amount": stored_amount,
                    "region": region,
                    "continent": geo.continent if geo else None,
                })
        return markers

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
            geo = resolve_coordinates(latitude, longitude)
            markers.append({
                "id": f"branch:{establishment.id}",
                "layer": "branches",
                "name": establishment.label,
                "city": (metadata.get("city") if isinstance(metadata.get("city"), str) else None) or (geo.city if geo else None),
                "country": establishment.country_code or (geo.country if geo else UNKNOWN_LOCATION_LABEL),
                "country_code": geo.country_code if geo else None,
                "timezone": (geo.timezone if geo else None) or company.timezone,
                "latitude": latitude,
                "longitude": longitude,
                "precision": "stored_address",
                "street": metadata.get("street") if isinstance(metadata.get("street"), str) else None,
                "region": _stored_region(
                    metadata.get("region"),
                    metadata.get("state"),
                    metadata.get("province"),
                    metadata.get("state_province"),
                    geo.region if geo else None,
                ),
                "continent": geo.continent if geo else None,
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
            country = str(marker.get("country") or "").strip() or UNKNOWN_LOCATION_LABEL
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

