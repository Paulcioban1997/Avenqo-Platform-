"""AVENQO add-on catalog. CAD before tax.

An option is purchasable only when it is profitable under documented costs
and the underlying capacity can be enforced. Existing subscriptions are not
rewritten by this catalog.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class AddonOffer:
    code: str
    name: str
    kind: str
    unit_price_cad: Decimal
    billing: str
    unit_label: str
    capacity_key: str | None
    capacity_delta: int | None
    purchase_enabled: bool
    unavailable_reason: str | None


ADDON_OFFERS: tuple[AddonOffer, ...] = (
    AddonOffer("extra_user", "Utilisateur supplémentaire", "capacity", Decimal("7.99"), "month", "user", "max_users", 1, True, None),
    AddonOffer("extra_site", "Site supplémentaire", "capacity", Decimal("14.99"), "month", "site", "max_sites", 1, True, None),
    AddonOffer("extra_module", "Module métier supplémentaire", "capacity", Decimal("19.99"), "month", "module", "max_selectable_modules", 1, False, "module_plan_cap_upgrade_required"),
    AddonOffer(
        "extra_storage_25_gib",
        "Stockage supplémentaire 25 Gio",
        "capacity",
        Decimal("9.99"),
        "month",
        "25_gib",
        "storage_gib",
        25,
        False,
        "object_storage_not_proven",
    ),
    AddonOffer(
        "extra_connection",
        "Connexion externe supplémentaire",
        "capacity",
        Decimal("9.99"),
        "month",
        "connection",
        "external_connections",
        1,
        False,
        "connection_quota_not_enforced",
    ),
    AddonOffer(
        "voice_100",
        "Pack Voice 100 minutes",
        "prepaid",
        Decimal("29.99"),
        "one_time",
        "100_minutes",
        "voice_minutes",
        100,
        False,
        "proposed_price_below_70_percent_margin",
    ),
    AddonOffer("credits_6500", "Pack IA Starter", "prepaid", Decimal("19.99"), "one_time", "6500_credits", "ai_credits", 6500, True, None),
    AddonOffer("credits_25000", "Pack IA Growth", "prepaid", Decimal("69.99"), "one_time", "25000_credits", "ai_credits", 25000, True, None),
    AddonOffer("credits_65000", "Pack IA Scale", "prepaid", Decimal("129.99"), "one_time", "65000_credits", "ai_credits", 65000, True, None),
    AddonOffer(
        "support_premium",
        "Support Premium",
        "service",
        Decimal("49.99"),
        "month",
        "support",
        None,
        None,
        False,
        "premium_support_not_certified",
    ),
)

ADDONS_BY_CODE = {offer.code: offer for offer in ADDON_OFFERS}


def addon_quantity_change_allowed(code: str, current_paid: int, requested: int) -> bool:
    """Disable new module purchases without revoking existing paid quantities.

    Existing module add-ons may be kept or reduced by the customer; their
    active quantity is changed only upon verified provider reconciliation.
    """
    offer = ADDONS_BY_CODE.get(code)
    if offer is None or requested < 0:
        return False
    if requested == 0 or offer.purchase_enabled:
        return True
    return code == "extra_module" and requested <= max(current_paid, 0)

INCLUDED_EXTERNAL_CONNECTIONS = {"base": 2, "demo": 2, "professional": 5}


def addon_catalog_view() -> dict[str, object]:
    return {
        "currency": "CAD",
        "tax_included": False,
        "annual_recurring_rule": "monthly_price_times_12_without_prepaid_discount",
        "offers": [
            {
                "code": offer.code,
                "name": offer.name,
                "kind": offer.kind,
                "unit_price_cad": float(offer.unit_price_cad),
                "annual_price_cad": None if offer.billing != "month" else float(offer.unit_price_cad * 12),
                "billing": offer.billing,
                "unit_label": offer.unit_label,
                "capacity_key": offer.capacity_key,
                "capacity_delta": offer.capacity_delta,
                "purchase_enabled": offer.purchase_enabled,
                "unavailable_reason": offer.unavailable_reason,
            }
            for offer in ADDON_OFFERS
        ],
    }


def recommend_upgrade(plan_code: str, quantities: dict[str, int]) -> str | None:
    """Recommend Professional when Base plus paid options costs at least as much.

    The recommendation never changes the subscription. The customer must consent.
    """

    if plan_code not in {"base", "demo"}:
        return None
    extra_modules = max(int(quantities.get("extra_module") or 0), 0)
    extra_users = max(int(quantities.get("extra_user") or 0), 0)
    extra_sites = max(int(quantities.get("extra_site") or 0), 0)
    monthly = Decimal("39.99")
    monthly += Decimal("19.99") * extra_modules
    monthly += Decimal("7.99") * extra_users
    monthly += Decimal("14.99") * extra_sites
    fits_professional = (2 + extra_modules) <= 5 and (3 + extra_users) <= 10 and (1 + extra_sites) <= 3
    if fits_professional and monthly >= Decimal("89.99"):
        return "professional"
    return None
