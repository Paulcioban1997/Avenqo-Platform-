"""Sector-scoped company dashboard KPIs.

The signed-in company id comes only from the server tenant context.
Retail metrics (sales, orders, products) stay on commerce sectors that
already have a working dashboard. Clinics, salons, transport, and industry
receive a KPI only when a query for that same company returns rows.
"""

from __future__ import annotations

import logging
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


def apply_company_sector_dashboard(
    payload: dict[str, Any],
    session: Session,
    tenant: TenantContext,
) -> dict[str, Any]:
    """Attach the session company's sector and drop retail KPIs when they do not apply."""
    company_id = tenant.company_id
    context = _load_context(session, company_id)
    payload["sector"] = {
        "sector_code": context["sector"].sector_code,
        "name_fr": context["sector"].name_fr,
        "name_en": context["sector"].name_en,
        "retail_metrics": context["retail_metrics"],
        "enabled_modules": context["enabled_modules"],
    }
    if context["retail_metrics"]:
        return payload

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

    supplied = _supplied_sector_kpis(session, company_id, context)
    existing = {card.get("key") for card in payload["visible_kpis"]}
    for card in supplied:
        if card["key"] not in existing:
            payload["visible_kpis"].append(card)
    return payload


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
        sector = resolve_sector_from_text(getattr(company, "industry", None) if company else None)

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
        rows = session.execute(
            select(
                LiveBusinessEvent.event_type,
                func.count(),
                func.coalesce(func.sum(LiveBusinessEvent.amount), 0.0),
                func.count(func.distinct(LiveBusinessEvent.employee_user_id)),
            )
            .where(
                LiveBusinessEvent.company_id == company_id,
                LiveBusinessEvent.status != "cancelled",
                LiveBusinessEvent.event_type.notin_(tuple(_SKIPPED_EVENT_TYPES)),
            )
            .group_by(LiveBusinessEvent.event_type)
        ).all()
    except Exception:
        _log.exception("Live event KPI query failed for company %s", company_id)
        return {}

    drivers = 0
    for event_type, count, amount, driver_count in rows:
        count_f = float(count or 0)
        metrics["total_events"] += count_f
        drivers += int(driver_count or 0)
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
