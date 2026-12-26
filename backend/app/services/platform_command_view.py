"""Read-only PMC command projection of platform metadata that is already queried.

Missing money metrics stay empty. This module does not price subscriptions,
convert currencies, or invent cash, MRR, or ARR.
"""
from __future__ import annotations

from typing import Any

_CLASSIFICATIONS = ("commercial", "demo", "test", "internal", "to_verify")
_EMPTY_FLAGS = {"not_connected", "not_reconciled", "not_performed", "not_stored"}


def _count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


def _money_rows(values: object) -> list[dict[str, int | str]]:
    """Keep stored minor units grouped by currency. Never convert or mix them."""

    if not isinstance(values, list):
        return []
    totals: dict[str, int] = {}
    for item in values:
        if not isinstance(item, dict):
            continue
        currency = str(item.get("currency") or "").strip().upper()
        amount = item.get("amount_minor")
        if not currency or isinstance(amount, bool) or not isinstance(amount, int) or amount == 0:
            continue
        totals[currency] = totals.get(currency, 0) + amount
    return [
        {"currency": currency, "amount_minor": amount}
        for currency, amount in sorted(totals.items())
    ]


def _closed(status: str) -> dict[str, Any]:
    return {"status": status, "amounts": []}


def _optional_money(limits: dict[str, Any], flag: str, values: object, empty_status: str) -> dict[str, Any]:
    marker = limits.get(flag, empty_status)
    if marker != "connected":
        status = marker if isinstance(marker, str) and marker in _EMPTY_FLAGS else empty_status
        return _closed(status)
    amounts = _money_rows(values)
    if not amounts:
        return _closed("not_stored")
    return {"status": "stored", "amounts": amounts}


def _revenue_status(overview: dict[str, Any], collected: list[dict[str, int | str]]) -> str:
    """Commercial Live collections: stored amounts, verified zero, or unavailable cohort."""

    availability = overview.get("metric_availability")
    if isinstance(availability, dict):
        marker = availability.get("commercial_collections")
        if marker in {"stored", "zero", "unavailable"}:
            if marker == "stored" and not collected:
                return "zero"
            return str(marker)
    if collected:
        return "stored"
    if overview.get("commercial_data_status") == "connected":
        return "zero"
    return "not_stored"


def project_platform_command(overview: dict[str, Any]) -> dict[str, Any]:
    """Project an existing platform overview. Does not query or price anything."""

    raw_counts = overview.get("company_classifications")
    counts = raw_counts if isinstance(raw_counts, dict) else {}
    limits = overview.get("financial_data_limits")
    limit_map = limits if isinstance(limits, dict) else {}
    collected = _money_rows(overview.get("avenqo_collected_revenue"))
    return {
        "scope": "platform_metadata_only",
        "read_only": True,
        "business_access": False,
        "impersonation": False,
        "companies_count": _count(overview.get("companies_count")),
        "company_classifications": {
            key: _count(counts.get(key)) for key in _CLASSIFICATIONS
        },
        "active_subscriptions": _count(overview.get("active_subscriptions")),
        "active_trials": _count(overview.get("active_trials")),
        "revenue": {
            "status": _revenue_status(overview, collected),
            "amounts": collected,
            "subscriptions": _money_rows(overview.get("subscription_collections")),
            "credit_packs": _money_rows(overview.get("credit_pack_sales")),
            "credit_pack_refunds": _money_rows(overview.get("credit_pack_refunds")),
        },
        "cash": _optional_money(limit_map, "cash", overview.get("cash"), "not_stored"),
        "mrr": _optional_money(limit_map, "mrr_arr", overview.get("mrr"), "not_connected"),
        "arr": _optional_money(limit_map, "arr", overview.get("arr"), "not_connected"),
        "infrastructure_costs": _optional_money(
            limit_map, "infrastructure_costs", overview.get("infrastructure_costs"), "not_connected",
        ),
        "ai_model_costs": (
            {
                "status": "stored" if (overview.get("ai_model_costs_usd_30d") or 0) > 0 else "zero",
                "amounts": _money_rows(overview.get("ai_model_costs")),
                "amount_usd_30d": round(float(overview.get("ai_model_costs_usd_30d") or 0.0), 6),
                "credits_charged_30d": int(overview.get("ai_model_costs_credits_30d") or 0),
                "window_days": 30,
            }
            if limit_map.get("ai_model_costs") == "connected"
            else _closed("not_connected")
        ),
        "subscription_refunds": _optional_money(
            limit_map, "subscription_refunds", overview.get("subscription_refunds"), "not_reconciled",
        ),
        "currency_conversion": _optional_money(
            limit_map, "currency_conversion", overview.get("currency_conversion"), "not_performed",
        ),
    }
