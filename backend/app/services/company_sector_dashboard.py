"""Sector-scoped company dashboard KPIs.

The signed-in company id comes only from the server tenant context.

When the dashboard knows which source is selected, the sector comes from the
selected source's own columns: a sales file shows commercial KPIs, a delivery
file shows delivery KPIs computed from its rows, and neither shows the other.
Company-wide module data (live events, CRM appointments, invoices) is only
added in the explicit "all active sources" mode. Without source information
the company sector decides, as before.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.accounting import AccountingInvoice
from backend.app.models.company import Company
from backend.app.models.company_module import CompanyModule
from backend.app.models.crm import CRMAppointment
from backend.app.models.live_intelligence import LiveBusinessEvent, LiveIndustryProfile
from backend.app.models.module import Module
from backend.app.services.industry_intelligence_catalog import (
    INDUSTRY_SECTOR_MAP,
    IndustrySectorDef,
    resolve_sector_from_text,
)
from shared.ai_engine.contracts import TenantContext

_log = logging.getLogger(__name__)

# Sectors that must not be shown a retail store dashboard.
NON_RETAIL_SECTORS = frozenset({
    "healthcare_services",
    "hair_barbershop",
    "wellness_beauty",
    "transport_logistics",
    "manufacturing_industry",
})

# Keys produced by the retail analytics pipeline (sales, orders, products).
RETAIL_DASHBOARD_KEYS = frozenset({
    "revenue",
    "orders",
    "customers",
    "average_order_value",
    "revenue_growth",
    "active_customers",
    "profit_total",
    "profit_margin",
    "repeat_purchase_rate",
    "ecommerce_conversion_rate",
    "new_customers",
    "returning_customers",
    "clv_historical",
    "top_profitable_products",
    "loss_making_products",
    "revenue_concentration",
    "return_rate",
    "inventory_turnover",
    "goals_vs_actuals",
    "sales_forecast",
    "ai_opportunities",
    "sales_count",
    "products",
})

_RETAIL_PRIORITY_TYPES = frozenset({
    "revenue_decline",
    "revenue_growth",
    "product_decline",
    "product_growth",
    "product_concentration",
    "cross_sell_opportunity",
})

_RETAIL_LABEL_TOKENS = (
    "sale",
    "sales",
    "order",
    "orders",
    "product",
    "products",
    "vente",
    "ventes",
    "commande",
    "commandes",
    "produit",
    "produits",
    "panier",
)

_SKIPPED_EVENT_TYPES = frozenset({"EventCancelled", "EventCorrected", "EventReconciled"})
_DRIVER_EVENT_TYPES = ("DeliveryCompleted", "ShipmentDispatched")


def retail_metrics_allowed(sector_code: str | None) -> bool:
    return (sector_code or "") not in NON_RETAIL_SECTORS


def is_retail_kpi_label(label_fr: str = "", label_en: str = "", key: str = "") -> bool:
    if key in RETAIL_DASHBOARD_KEYS:
        return True
    text = f"{label_fr} {label_en} {key}".lower()
    return any(token in text for token in _RETAIL_LABEL_TOKENS)


def kpi_allowed_for_sector(sector_code: str | None, definition: dict[str, str]) -> bool:
    if retail_metrics_allowed(sector_code):
        return True
    return not is_retail_kpi_label(
        definition.get("label_fr", ""),
        definition.get("label_en", ""),
        definition.get("key", ""),
    )


SOURCE_SCOPE_ALL = "all"
SOURCE_SCOPE_COMPANY = "company"
# Keys computed from company-wide module tables, never from a selected file.
COMPANY_WIDE_KPI_KEYS = frozenset({"lead_conversion_rate"})

_ROLE_TOKENS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("delivery_status", ("delivery_status", "statut_livraison", "shipping_status", "statut_expedition", "fulfillment_status")),
    ("delivery_date", ("delivery_date", "date_livraison", "date_de_livraison", "delivered_at", "delivery_timestamp")),
    ("driver", ("driver", "chauffeur", "livreur", "courier", "coursier", "conducteur")),
    ("vehicle", ("vehicle", "vehicule", "camion", "truck", "immatriculation", "plaque", "fleet", "flotte")),
    ("distance", ("distance", "km", "kilometrage", "kilometres", "kilometers", "mileage")),
    ("delivery_id", ("delivery_id", "delivery_number", "delivery_no", "livraison", "tracking", "shipment", "expedition", "colis", "parcel", "waybill", "consignment")),
    ("route", ("route", "tournee", "trajet", "itinerary", "itineraire")),
    ("status", ("status", "statut")),
)
_DELIVERY_CORE_ROLES = ("driver", "vehicle", "delivery_id", "route", "delivery_status")
_AMOUNT_TOKENS = ("montant", "amount", "prix", "price", "tarif", "fret", "freight")
_PRODUCT_CANONICALS = ("product_name", "product_id", "sku", "product_category")
_COMPLETED_STATUSES = frozenset({
    "livre", "livree", "livres", "livrees", "delivered", "complete", "completed", "completee",
    "termine", "terminee", "done", "effectue", "effectuee", "reussi", "reussie", "success",
    "succeeded", "fulfilled", "closed", "ok",
})
_FAILED_STATUSES = frozenset({
    "echec", "echoue", "echouee", "failed", "failure", "annule", "annulee", "cancelled", "canceled",
    "retour", "returned", "refuse", "refusee", "undelivered", "non_livre", "non_livree",
})


@dataclass(frozen=True, slots=True)
class SourceBusinessProfile:
    """What one prepared source contains, detected from its own columns and rows."""

    dataset_id: str
    source_name: str
    sector_code: str
    commerce: bool
    delivery: bool
    row_count: int
    roles: dict[str, str] = field(default_factory=dict)
    column_types: dict[str, str] = field(default_factory=dict)
    date_column: str | None = None
    min_date: datetime | None = None
    max_date: datetime | None = None
    business_indicators: tuple[str, ...] = ()
    compatible_modules: tuple[str, ...] = ()
    authorized_modules: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "source_name": self.source_name,
            "sector_code": self.sector_code,
            "domains": {"commerce": self.commerce, "delivery": self.delivery},
            "row_count": self.row_count,
            "columns": [
                {"name": name, "type": kind, "role": next((r for r, c in self.roles.items() if c == name), None)}
                for name, kind in self.column_types.items()
            ],
            "date_column": self.date_column,
            "date_range": {
                "min_date": self.min_date.date().isoformat() if self.min_date else None,
                "max_date": self.max_date.date().isoformat() if self.max_date else None,
            },
            "business_indicators": list(self.business_indicators),
            "compatible_modules": list(self.compatible_modules),
            "authorized_modules": list(self.authorized_modules),
        }


def dashboard_source_scope(snapshot: Any | None) -> str:
    """`all` for the explicit consolidated mode, otherwise the narrower selection kind."""
    if snapshot is None:
        return SOURCE_SCOPE_COMPANY
    source_type = str(getattr(snapshot, "active_source_type", None) or "").strip().lower()
    if source_type == "none":
        return "none"
    if source_type in {"", "all", "all_sources"}:
        return SOURCE_SCOPE_ALL
    if source_type in {"custom_set", "custom"}:
        return "custom_set"
    return "single"


def company_wide_kpis_allowed(snapshot: Any | None) -> bool:
    return dashboard_source_scope(snapshot) in {SOURCE_SCOPE_ALL, SOURCE_SCOPE_COMPANY}


def _token(name: Any) -> str:
    from backend.app.services.dynamic_kpi_engine import normalize_col_token

    return normalize_col_token(str(name or ""))


def _token_matches(column_token: str, needle: str) -> bool:
    if column_token == needle:
        return True
    parts = column_token.split("_")
    needle_parts = needle.split("_")
    width = len(needle_parts)
    if any(parts[i:i + width] == needle_parts for i in range(len(parts) - width + 1)):
        return True
    return len(needle) >= 6 and needle in column_token


def _infer_column_type(values: list[Any]) -> str:
    from backend.app.ai.tools.business.analytics import parse_business_datetime
    from backend.app.services.dynamic_kpi_engine import parse_decimal_amount

    sample = [value for value in values if value not in (None, "")][:200]
    if not sample:
        return "empty"
    if all(isinstance(value, (int, float, Decimal)) and not isinstance(value, bool) or parse_decimal_amount(value) is not None for value in sample):
        return "number"
    if all(parse_business_datetime(value) is not None for value in sample):
        return "date"
    return "text"


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def profile_prepared_source(
    prepared: Any,
    source_name: str,
    enabled_modules: list[str] | tuple[str, ...] = (),
) -> SourceBusinessProfile:
    """Detect schema, column types, dates and business domain of one prepared source."""
    from backend.app.ai.tools.business.analytics import parse_business_datetime

    rows = tuple(getattr(prepared, "rows", ()) or ())
    canonical_by_raw = dict(getattr(prepared, "canonical_columns", {}) or {})
    columns = list(rows[0].keys()) if rows else list(canonical_by_raw.keys())
    raw_by_canonical = {canonical: raw for raw, canonical in canonical_by_raw.items() if raw in columns or not rows}
    canonical_values = set(raw_by_canonical)

    roles: dict[str, str] = {}
    claimed: set[str] = set()
    for role, needles in _ROLE_TOKENS:
        for column in columns:
            if column in claimed:
                continue
            column_token = _token(column)
            if any(_token_matches(column_token, needle) for needle in needles):
                roles[role] = column
                claimed.add(column)
                break
    if "delivery_status" not in roles and "fulfillment_status" in raw_by_canonical:
        roles["delivery_status"] = raw_by_canonical["fulfillment_status"]
    if "delivery_date" not in roles and "delivery_timestamp" in raw_by_canonical:
        roles["delivery_date"] = raw_by_canonical["delivery_timestamp"]

    amount_column = raw_by_canonical.get("total_amount") or raw_by_canonical.get("freight_amount")
    if amount_column is None:
        amount_column = next(
            (c for c in columns if c not in claimed and any(_token_matches(_token(c), t) for t in _AMOUNT_TOKENS)),
            None,
        )
    if amount_column is not None:
        roles["amount"] = amount_column
    if "currency" in raw_by_canonical:
        roles["currency"] = raw_by_canonical["currency"]
    if "customer_id" in raw_by_canonical:
        roles["customer"] = raw_by_canonical["customer_id"]
    if "order_id" in raw_by_canonical:
        roles["order"] = raw_by_canonical["order_id"]
    product_column = next((raw_by_canonical[c] for c in _PRODUCT_CANONICALS if c in raw_by_canonical), None)
    if product_column is not None:
        roles["product"] = product_column

    has_amount = "total_amount" in canonical_values or {"quantity", "unit_price"} <= canonical_values
    has_order = "order_id" in canonical_values
    has_product = product_column is not None
    core_roles = [role for role in _DELIVERY_CORE_ROLES if role in roles]
    delivery = bool(core_roles) and ("driver" in roles or len(core_roles) + ("distance" in roles) + ("delivery_date" in roles) >= 2)
    commerce = (has_amount or has_order) and (not delivery or has_product)

    date_column = raw_by_canonical.get("order_timestamp") or roles.get("delivery_date")
    if date_column is None:
        date_column = next((c for c in columns if _token_matches(_token(c), "date")), None)
    timestamps = [
        _aware(ts)
        for row in rows
        if date_column and (ts := parse_business_datetime(row.get(date_column))) is not None
    ] if date_column else []

    column_types = {column: _infer_column_type([row.get(column) for row in rows]) for column in columns}

    indicators: list[str] = []
    if commerce:
        if has_amount:
            indicators.append("revenue")
        if has_order:
            indicators.append("orders")
        if "customer" in roles:
            indicators.append("active_customers")
        if has_amount and has_order:
            indicators.append("average_order_value")
    if delivery:
        indicators.append("deliveries_total")
        if "delivery_status" in roles or "status" in roles:
            indicators.extend(["deliveries_completed", "delivery_completion_rate", "deliveries_failed"])
        if "driver" in roles:
            indicators.append("active_drivers")
        if "distance" in roles:
            indicators.append("distance_total_km")
        if "amount" in roles:
            indicators.append("transport_revenue")

    compatible: list[str] = []
    if commerce:
        compatible.append("retail")
    if "customer" in roles:
        compatible.append("crm")
    if commerce and ("customer" in roles or has_product):
        compatible.append("marketing")
    if "amount" in roles:
        compatible.append("accounting")
    if delivery and "driver" in roles:
        compatible.append("hr")
    enabled = set(enabled_modules or ())

    if delivery and not commerce:
        sector_code = "transport_logistics"
    elif commerce:
        sector_code = "retail"
    else:
        sector_code = "unknown"
    return SourceBusinessProfile(
        dataset_id=str(getattr(prepared, "dataset_id", "")),
        source_name=source_name,
        sector_code=sector_code,
        commerce=commerce,
        delivery=delivery,
        row_count=len(rows),
        roles=roles,
        column_types=column_types,
        date_column=date_column,
        min_date=min(timestamps) if timestamps else None,
        max_date=max(timestamps) if timestamps else None,
        business_indicators=tuple(indicators),
        compatible_modules=tuple(compatible),
        authorized_modules=tuple(module for module in compatible if module in enabled),
    )


def snapshot_source_profiles(snapshot: Any, enabled_modules: list[str] | tuple[str, ...] = ()) -> list[SourceBusinessProfile]:
    names = {item.id: item.name for item in (getattr(snapshot, "datasets", ()) or ())}
    fallback = getattr(snapshot, "active_source_name", None) or "Source sélectionnée"
    return [
        profile_prepared_source(prepared, names.get(prepared.dataset_id) or fallback, enabled_modules)
        for prepared in (getattr(snapshot, "prepared", ()) or ())
    ]


def _status_bucket(raw: Any) -> str | None:
    value = _token(raw)
    if not value:
        return None
    if value in _COMPLETED_STATUSES:
        return "completed"
    if value in _FAILED_STATUSES:
        return "failed"
    return "other"


def _delivery_metrics(
    prepared: Any,
    profile: SourceBusinessProfile,
    period_start: datetime | None,
    period_end: datetime | None,
) -> dict[str, Any] | None:
    from backend.app.ai.tools.business.analytics import parse_business_datetime
    from backend.app.services.dynamic_kpi_engine import parse_decimal_amount

    rows = list(getattr(prepared, "rows", ()) or ())
    if period_start is not None or period_end is not None:
        if profile.date_column is None:
            return None
        kept = []
        for row in rows:
            ts = parse_business_datetime(row.get(profile.date_column))
            if ts is None:
                continue
            ts = _aware(ts)
            if period_start is not None and ts < period_start:
                continue
            if period_end is not None and ts > period_end:
                continue
            kept.append(row)
        rows = kept

    roles = profile.roles
    id_column = roles.get("delivery_id")
    if id_column:
        total = len({str(row.get(id_column)).strip() for row in rows if row.get(id_column) not in (None, "")})
    else:
        total = len(rows)
    metrics: dict[str, Any] = {"deliveries_total": total}
    status_column = roles.get("delivery_status") or roles.get("status")
    if status_column:
        buckets = [_status_bucket(row.get(status_column)) for row in rows]
        metrics["deliveries_completed"] = sum(1 for b in buckets if b == "completed")
        metrics["deliveries_failed"] = sum(1 for b in buckets if b == "failed")
        metrics["status_rows"] = sum(1 for b in buckets if b is not None)
    if roles.get("driver"):
        metrics["drivers"] = {
            str(row.get(roles["driver"])).strip().casefold()
            for row in rows
            if row.get(roles["driver"]) not in (None, "")
        }
    if roles.get("distance"):
        values = [parse_decimal_amount(row.get(roles["distance"])) for row in rows]
        metrics["distance_total_km"] = sum((v for v in values if v is not None), Decimal("0"))
    if roles.get("amount"):
        values = [parse_decimal_amount(row.get(roles["amount"])) for row in rows]
        metrics["transport_revenue"] = sum((v for v in values if v is not None), Decimal("0"))
        if roles.get("currency"):
            metrics["currencies"] = {
                str(row.get(roles["currency"])).strip().upper()
                for row in rows
                if row.get(roles["currency"]) not in (None, "")
            }
    return metrics


def _source_card(
    key: str,
    label_fr: str,
    label_en: str,
    unit: str,
    value: float | int,
    *,
    formula_fr: str,
    formula_en: str,
    profiles: list[SourceBusinessProfile],
    columns: list[str],
    scope: str,
    currency: str | None = None,
) -> dict[str, Any]:
    names = ", ".join(profile.source_name for profile in profiles)
    return {
        "key": key,
        "category": "operations",
        "epistemological_tier": "operational_metric",
        "label_fr": label_fr,
        "label_en": label_en,
        "unit": unit,
        "calculable": True,
        "visible": True,
        "enabled_by_user": True,
        "value": value,
        "previous_value": None,
        "change_percent": None,
        "currency": currency if unit == "currency" else None,
        "currency_confirmed": True,
        "currency_provenance": "company_default",
        "formula_fr": formula_fr,
        "formula_en": formula_en,
        "provenance_fr": f"Source « {names} »",
        "provenance_en": f"Source '{names}'",
        "provenance_details": {
            "adapter": "source_business_profile",
            "scope": scope,
            "dataset_ids": [profile.dataset_id for profile in profiles],
            "source_names": [profile.source_name for profile in profiles],
            "columns": columns,
        },
    }


def _delivery_source_cards(
    snapshot: Any,
    profiles: list[SourceBusinessProfile],
    *,
    period_start: datetime | None,
    period_end: datetime | None,
    currency: str | None,
    scope: str,
) -> list[dict[str, Any]]:
    prepared_by_id = {str(item.dataset_id): item for item in (getattr(snapshot, "prepared", ()) or ())}
    delivery_profiles = [p for p in profiles if p.delivery and p.dataset_id in prepared_by_id]
    if not delivery_profiles:
        return []
    per_source = []
    for profile in delivery_profiles:
        metrics = _delivery_metrics(prepared_by_id[profile.dataset_id], profile, period_start, period_end)
        if metrics is None:
            return []
        per_source.append((profile, metrics))

    def column(role: str) -> list[str]:
        return [p.roles[role] for p, _ in per_source if role in p.roles]

    def everyone_has(metric: str) -> bool:
        return all(metric in m for _, m in per_source)

    cards: list[dict[str, Any]] = []
    total = sum(int(m["deliveries_total"]) for _, m in per_source)
    cards.append(_source_card(
        "deliveries_total", "Livraisons", "Deliveries", "count", total,
        formula_fr="Nombre de livraisons distinctes (identifiant de livraison, sinon lignes) sur la période.",
        formula_en="Distinct deliveries (delivery identifier, otherwise rows) in the period.",
        profiles=delivery_profiles, columns=column("delivery_id"), scope=scope,
    ))
    if everyone_has("deliveries_completed") and sum(int(m["status_rows"]) for _, m in per_source) > 0:
        completed = sum(int(m["deliveries_completed"]) for _, m in per_source)
        failed = sum(int(m["deliveries_failed"]) for _, m in per_source)
        status_columns = column("delivery_status") + [c for c in column("status") if c not in column("delivery_status")]
        cards.append(_source_card(
            "deliveries_completed", "Livraisons complétées", "Completed Deliveries", "count", completed,
            formula_fr="Lignes dont le statut indique une livraison effectuée (livré, complété, terminé…).",
            formula_en="Rows whose status reports a completed delivery (delivered, completed, done…).",
            profiles=delivery_profiles, columns=status_columns, scope=scope,
        ))
        cards.append(_source_card(
            "deliveries_failed", "Livraisons en échec", "Failed Deliveries", "count", failed,
            formula_fr="Lignes dont le statut indique un échec, une annulation ou un retour.",
            formula_en="Rows whose status reports a failure, cancellation or return.",
            profiles=delivery_profiles, columns=status_columns, scope=scope,
        ))
        status_rows = sum(int(m["status_rows"]) for _, m in per_source)
        cards.append(_source_card(
            "delivery_completion_rate", "Taux de livraison réussie", "Delivery Success Rate", "percent",
            round(completed / status_rows * 100, 1),
            formula_fr="(Livraisons complétées ÷ Livraisons avec un statut renseigné) × 100",
            formula_en="(Completed deliveries ÷ Deliveries with a recorded status) × 100",
            profiles=delivery_profiles, columns=status_columns, scope=scope,
        ))
    if everyone_has("drivers"):
        drivers = set().union(*(m["drivers"] for _, m in per_source))
        cards.append(_source_card(
            "active_drivers", "Chauffeurs actifs", "Active Drivers", "count", len(drivers),
            formula_fr="Chauffeurs distincts présents dans la colonne chauffeur de la source sur la période.",
            formula_en="Distinct drivers in the source's driver column for the period.",
            profiles=delivery_profiles, columns=column("driver"), scope=scope,
        ))
    if everyone_has("distance_total_km"):
        distance = sum((m["distance_total_km"] for _, m in per_source), Decimal("0"))
        cards.append(_source_card(
            "distance_total_km", "Distance parcourue", "Distance Travelled", "km",
            float(round(distance, 1)),
            formula_fr="Somme de la colonne distance de la source sur la période.",
            formula_en="Sum of the source's distance column for the period.",
            profiles=delivery_profiles, columns=column("distance"), scope=scope,
        ))
    if everyone_has("transport_revenue") and not _mixed_currencies(per_source, currency):
        revenue = sum((m["transport_revenue"] for _, m in per_source), Decimal("0"))
        cards.append(_source_card(
            "transport_revenue", "Facturation transport (source)", "Transport Billing (source)", "currency",
            float(round(revenue, 2)),
            formula_fr="Somme de la colonne montant de la source de livraison sur la période.",
            formula_en="Sum of the delivery source's amount column for the period.",
            profiles=delivery_profiles, columns=column("amount"), scope=scope, currency=currency,
        ))
    return cards


def _mixed_currencies(per_source: list[tuple[SourceBusinessProfile, dict[str, Any]]], currency: str | None) -> bool:
    seen = set().union(*(m.get("currencies", set()) for _, m in per_source))
    return bool(seen - {str(currency or "").upper()})


def _effective_sector(commerce: bool, delivery: bool, company_sector: IndustrySectorDef) -> IndustrySectorDef:
    if delivery and not commerce:
        return INDUSTRY_SECTOR_MAP["transport_logistics"]
    if commerce and not delivery:
        return company_sector if retail_metrics_allowed(company_sector.sector_code) and company_sector.sector_code != "custom" else INDUSTRY_SECTOR_MAP["retail"]
    return company_sector


def _strip_retail(payload: dict[str, Any]) -> None:
    for item in payload.get("kpis") or []:
        if item.get("key") in RETAIL_DASHBOARD_KEYS:
            item["available"] = False
            item["value"] = None
            item["previous_value"] = None
            item["absolute_change"] = None
            item["change_percent"] = None
            item["state"] = "UNAVAILABLE"

    payload["visible_kpis"] = [
        card for card in (payload.get("visible_kpis") or [])
        if not is_retail_kpi_label(card.get("label_fr", ""), card.get("label_en", ""), card.get("key", ""))
    ]
    payload["kpi_library"] = [
        card for card in (payload.get("kpi_library") or [])
        if not is_retail_kpi_label(card.get("label_fr", ""), card.get("label_en", ""), card.get("key", ""))
    ]
    payload["trend"] = {"points": []}
    payload["category_split"] = {"available": False, "reason": "sector_excludes_retail", "items": []}
    payload["regional_split"] = {"available": False, "reason": "sector_excludes_retail", "items": []}
    conversion = payload.get("conversion") or {}
    if conversion.get("type") in {"repeat_customers", "sessions"}:
        payload["conversion"] = {
            "available": False,
            "reason": "sector_excludes_retail",
            "value": None,
            "type": None,
            "basis": None,
            "label": None,
        }
    payload["priorities"] = [
        item for item in (payload.get("priorities") or [])
        if item.get("type") not in _RETAIL_PRIORITY_TYPES
    ]


def _merge_cards(payload: dict[str, Any], cards: list[dict[str, Any]], *, replace_existing: bool) -> None:
    by_key = {card["key"]: card for card in cards}
    visible = []
    for card in payload.get("visible_kpis") or []:
        if card.get("key") in by_key and replace_existing:
            continue
        visible.append(card)
    existing = {card.get("key") for card in visible}
    visible.extend(card for card in cards if card["key"] not in existing)
    payload["visible_kpis"] = visible
    payload["kpi_library"] = [
        card for card in (payload.get("kpi_library") or [])
        if card.get("key") not in {c.get("key") for c in visible}
    ]


def apply_company_sector_dashboard(
    payload: dict[str, Any],
    session: Session,
    tenant: TenantContext,
    *,
    snapshot: Any | None = None,
    period_bounds: dict[str, datetime | None] | None = None,
    period_key: str | None = None,
) -> dict[str, Any]:
    """Attach the sector of the selected source and keep only KPIs that source supports."""
    company_id = tenant.company_id
    context = _load_context(session, company_id)
    company_sector: IndustrySectorDef = context["sector"]
    scope = dashboard_source_scope(snapshot)
    profiles = snapshot_source_profiles(snapshot, context["enabled_modules"]) if snapshot is not None else []
    has_summaries = bool(getattr(snapshot, "retail_summaries", ())) if snapshot is not None else False
    source_detected = bool(profiles) or has_summaries
    if source_detected:
        commerce = has_summaries or any(p.commerce for p in profiles)
        delivery = any(p.delivery for p in profiles)
        retail_metrics = commerce
        sector = _effective_sector(commerce, delivery, company_sector)
    else:
        delivery = False
        retail_metrics = context["retail_metrics"]
        sector = company_sector

    payload["sector"] = {
        "sector_code": sector.sector_code,
        "name_fr": sector.name_fr,
        "name_en": sector.name_en,
        "retail_metrics": retail_metrics,
        "enabled_modules": context["enabled_modules"],
        "company_sector_code": company_sector.sector_code,
        "source_scope": scope,
        "source_detected": source_detected,
    }
    payload["source_profiles"] = [profile.as_dict() for profile in profiles]
    _record_evidence(session, company_id, profiles)
    payload["company_sector_profile"] = _company_profile_summary(session, company_id, source_detected)

    if scope not in {SOURCE_SCOPE_ALL, SOURCE_SCOPE_COMPANY}:
        payload["visible_kpis"] = [
            card for card in (payload.get("visible_kpis") or []) if card.get("key") not in COMPANY_WIDE_KPI_KEYS
        ]

    if not retail_metrics:
        _strip_retail(payload)

    if delivery and snapshot is not None:
        bounds = period_bounds or {}
        all_time = period_key == "all"
        company = session.get(Company, company_id)
        source_cards = _delivery_source_cards(
            snapshot,
            profiles,
            period_start=None if all_time else bounds.get("start"),
            period_end=None if all_time else bounds.get("end"),
            currency=(company.currency_code or "CAD") if company is not None else None,
            scope=scope,
        )
        _merge_cards(payload, source_cards, replace_existing=True)

    if scope not in {SOURCE_SCOPE_ALL, SOURCE_SCOPE_COMPANY} or context["retail_metrics"]:
        return payload

    supplied = _supplied_sector_kpis(session, company_id, context)
    _merge_cards(payload, supplied, replace_existing=False)
    return payload


def _record_evidence(session: Session, company_id: Any, profiles: list[SourceBusinessProfile]) -> None:
    """Keep detected source sectors as evidence; the dashboard never fails because of it."""
    if not profiles:
        return
    from backend.app.services.company_sector_profile import record_source_evidence

    try:
        if record_source_evidence(session, company_id, profiles):
            session.commit()
    except Exception:
        session.rollback()
        _log.exception("Sector evidence recording failed for company %s", company_id)


def _company_profile_summary(session: Session, company_id: Any, source_detected: bool) -> dict[str, Any]:
    """Declared sectors, pending suggestions and, without sources, the sector's starter guidance."""
    from backend.app.services.company_sector_profile import company_sector_profile

    profile = company_sector_profile(session, company_id)
    summary: dict[str, Any] = {
        "primary": profile["primary"]["code"],
        "secondary": [item["code"] for item in profile["secondary"]],
        "pending_suggestions": len(profile["suggestions"]),
        "needs_confirmation": profile["needs_confirmation"],
    }
    if not source_detected:
        summary["guidance"] = {
            "recommended_modules": profile["recommended_modules"],
            "suggested_kpis": [
                {"key": item["key"], "label_fr": item["label_fr"], "label_en": item["label_en"], "unit": item["unit"]}
                for item in profile["suggested_kpis"]
            ],
        }
    return summary


def _load_context(session: Session, company_id: Any) -> dict[str, Any]:
    company = session.get(Company, company_id)
    profiles = list(
        session.scalars(
            select(LiveIndustryProfile)
            .where(
                LiveIndustryProfile.company_id == company_id,
                LiveIndustryProfile.is_active.is_(True),
            )
            .order_by(LiveIndustryProfile.is_primary.desc(), LiveIndustryProfile.sector_code)
        ).all()
    )
    if profiles:
        primary = next((row for row in profiles if row.is_primary), profiles[0])
        sector = INDUSTRY_SECTOR_MAP.get(primary.sector_code) or resolve_sector_from_text(primary.sector_code)
    else:
        from backend.app.services.company_sector_profile import primary_engine_sector

        sector = INDUSTRY_SECTOR_MAP[primary_engine_sector(session, company)] if company else resolve_sector_from_text(None)

    module_rows = list(
        session.execute(
            select(Module.code, CompanyModule.status)
            .join(CompanyModule, CompanyModule.module_id == Module.id)
            .where(CompanyModule.company_id == company_id)
        ).all()
    )
    enabled = sorted({
        code for code, status in module_rows
        if _status_active(status)
    })
    return {
        "sector": sector,
        "retail_metrics": retail_metrics_allowed(sector.sector_code),
        "enabled_modules": enabled,
        "modules_known": bool(module_rows),
    }


def _status_active(status: Any) -> bool:
    raw = getattr(status, "value", status)
    return str(raw or "").lower() == "active"


def _module_on(context: dict[str, Any], code: str) -> bool:
    if not context["modules_known"]:
        return True
    return code in context["enabled_modules"]


def _supplied_sector_kpis(session: Session, company_id: Any, context: dict[str, Any]) -> list[dict[str, Any]]:
    sector: IndustrySectorDef = context["sector"]
    by_key = {item["key"]: item for item in sector.kpi_definitions}
    values: dict[str, float] = {}

    if _module_on(context, "crm"):
        booked = _count_appointments(session, company_id, ("confirmed", "pending"))
        completed = _count_appointments(session, company_id, ("completed",))
        if booked > 0:
            values["appointments_booked"] = float(booked)
        if completed > 0:
            values["appointments_completed"] = float(completed)

    if _module_on(context, "accounting"):
        invoice_count, invoice_total = _invoice_total(session, company_id)
        if invoice_count > 0:
            values["invoiced_amount"] = invoice_total

    for key, amount in _live_metrics(session, company_id).items():
        if key in {"appointments_booked", "appointments_completed"} and key in values:
            continue
        if amount > 0 and key not in values:
            values[key] = amount

    currency = None
    company = session.get(Company, company_id)
    if company is not None:
        currency = company.currency_code or "CAD"

    cards: list[dict[str, Any]] = []
    for key, value in values.items():
        definition = by_key.get(key)
        if definition is None or not kpi_allowed_for_sector(sector.sector_code, definition):
            continue
        unit = definition.get("unit") or "count"
        cards.append({
            "key": key,
            "category": "operations",
            "epistemological_tier": "operational_metric",
            "label_fr": definition.get("label_fr") or key,
            "label_en": definition.get("label_en") or key,
            "unit": unit,
            "calculable": True,
            "visible": True,
            "enabled_by_user": True,
            "value": value,
            "change_percent": None,
            "currency": currency if unit == "currency" else None,
            "currency_confirmed": True,
            "provenance_fr": "Modules de l'entreprise · toutes les sources actives",
            "provenance_en": "Company modules · all active sources",
            "provenance_details": {"adapter": "company_modules", "scope": SOURCE_SCOPE_ALL},
        })
    return cards


def _count_appointments(session: Session, company_id: Any, statuses: tuple[str, ...]) -> int:
    try:
        total = session.scalar(
            select(func.count())
            .select_from(CRMAppointment)
            .where(
                CRMAppointment.company_id == company_id,
                CRMAppointment.is_deleted.is_(False),
                CRMAppointment.status.in_(statuses),
            )
        )
    except Exception:
        _log.exception("Appointment KPI query failed for company %s", company_id)
        return 0
    return int(total or 0)


def _invoice_total(session: Session, company_id: Any) -> tuple[int, float]:
    try:
        count = session.scalar(
            select(func.count())
            .select_from(AccountingInvoice)
            .where(
                AccountingInvoice.company_id == company_id,
                AccountingInvoice.status != "rejected",
            )
        )
        total = session.scalar(
            select(func.coalesce(func.sum(AccountingInvoice.total_amount), 0.0))
            .where(
                AccountingInvoice.company_id == company_id,
                AccountingInvoice.status != "rejected",
            )
        )
    except Exception:
        _log.exception("Invoice KPI query failed for company %s", company_id)
        return 0, 0.0
    return int(count or 0), round(float(total or 0.0), 2)


def _live_metrics(session: Session, company_id: Any) -> dict[str, float]:
    metrics = {
        "deliveries_completed": 0.0,
        "shipments_dispatched": 0.0,
        "inventory_updates": 0.0,
        "appointments_booked": 0.0,
        "appointments_completed": 0.0,
        "subscriptions_renewed": 0.0,
        "active_drivers": 0.0,
        "total_events": 0.0,
        "expenses_total": 0.0,
        "confirmed_cash": 0.0,
    }
    try:
        live_filter = (
            LiveBusinessEvent.company_id == company_id,
            LiveBusinessEvent.status != "cancelled",
            LiveBusinessEvent.event_type.notin_(tuple(_SKIPPED_EVENT_TYPES)),
        )
        rows = session.execute(
            select(
                LiveBusinessEvent.event_type,
                func.count(),
                func.coalesce(func.sum(LiveBusinessEvent.amount), 0.0),
            )
            .where(*live_filter)
            .group_by(LiveBusinessEvent.event_type)
        ).all()
        drivers = int(session.scalar(
            select(func.count(func.distinct(LiveBusinessEvent.employee_user_id))).where(
                *live_filter,
                LiveBusinessEvent.event_type.in_(_DRIVER_EVENT_TYPES),
                LiveBusinessEvent.employee_user_id.is_not(None),
            )
        ) or 0)
    except Exception:
        _log.exception("Live event KPI query failed for company %s", company_id)
        return {}

    for event_type, count, amount in rows:
        count_f = float(count or 0)
        metrics["total_events"] += count_f
        if event_type == "DeliveryCompleted":
            metrics["deliveries_completed"] += count_f
        elif event_type == "ShipmentDispatched":
            metrics["shipments_dispatched"] += count_f
        elif event_type == "InventoryUpdated":
            metrics["inventory_updates"] += count_f
        elif event_type == "AppointmentBooked":
            metrics["appointments_booked"] += count_f
        elif event_type == "AppointmentCompleted":
            metrics["appointments_completed"] += count_f
        elif event_type == "SubscriptionRenewed":
            metrics["subscriptions_renewed"] += count_f
        elif event_type == "ExpenseRecorded":
            metrics["expenses_total"] += float(amount or 0)
    if drivers:
        metrics["active_drivers"] = float(drivers)
    return {key: round(value, 2) for key, value in metrics.items() if value > 0}
