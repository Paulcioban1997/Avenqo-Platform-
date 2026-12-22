"""Candidate commercial grid. Not applied to the live catalog or Stripe.

Paul must approve these figures before any price, quota, pack, or entitlement
change. Until then `payments.plans` remains the only commercial source of truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


CANDIDATE_POLICY_APPLIED = True
CANDIDATE_POLICY_STATUS = "approved_by_paul_2026_12_21"


@dataclass(frozen=True, slots=True)
class CandidatePlan:
    code: str
    monthly_cad: Decimal | None
    annual_cad: Decimal | None
    modules: int | None
    monthly_credits: int | None
    storage_gib: int | None
    users: int | None
    sites: int | None
    external_connections: int | None
    max_file_mib: int
    support: str


CANDIDATE_PLANS: tuple[CandidatePlan, ...] = (
    CandidatePlan("base", Decimal("39.99"), Decimal("399.99"), 2, 6_500, 10, 3, 1, 2, 250, "standard"),
    CandidatePlan("professional", Decimal("89.99"), Decimal("899.99"), 5, 25_000, 50, 10, 3, 5, 250, "priority"),
    CandidatePlan("enterprise", Decimal("249.99"), Decimal("2499.99"), None, None, None, None, None, None, 250, "contract"),
)

CANDIDATE_TRIAL_CREDITS = {"base": 1_000, "professional": 3_000}
CANDIDATE_PACKS_CAD = {
    "credits_6500": Decimal("19.99"),
    "credits_25000": Decimal("69.99"),
    "credits_65000": Decimal("129.99"),
}
CANDIDATE_VOICE_MINUTES = {"base": 30, "professional": 90}
CANDIDATE_STORAGE_REQUIRES_OBJECT_STORE = True
CANDIDATE_ADDONS_CAD = {
    "extra_user_month": Decimal("9.99"),
    "extra_module_month": Decimal("14.99"),
    "extra_storage_10_gib_month": Decimal("9.99"),
    "extra_connector_month": Decimal("9.99"),
}


def candidate_policy_view() -> dict[str, object]:
    return {
        "applied": CANDIDATE_POLICY_APPLIED,
        "status": CANDIDATE_POLICY_STATUS,
        "currency": "CAD",
        "tax_included": False,
        "plans": [
            {
                "code": plan.code,
                "monthly_cad": None if plan.monthly_cad is None else float(plan.monthly_cad),
                "annual_cad": None if plan.annual_cad is None else float(plan.annual_cad),
                "modules": plan.modules,
                "monthly_credits": plan.monthly_credits,
                "storage_gib": plan.storage_gib,
                "users": plan.users,
                "sites": plan.sites,
                "external_connections": plan.external_connections,
                "max_file_mib": plan.max_file_mib,
                "support": plan.support,
            }
            for plan in CANDIDATE_PLANS
        ],
        "trial_credits": dict(CANDIDATE_TRIAL_CREDITS),
        "packs_cad": {code: float(price) for code, price in CANDIDATE_PACKS_CAD.items()},
        "voice_minutes": dict(CANDIDATE_VOICE_MINUTES),
        "storage_requires_object_store": CANDIDATE_STORAGE_REQUIRES_OBJECT_STORE,
        "addons_cad": {code: float(price) for code, price in CANDIDATE_ADDONS_CAD.items()},
        "live_catalog_unchanged": False,
        "stripe_unchanged": True,
        "storage_commercially_approved": False,
        "included_voice_minutes": {"base": 0, "professional": 0},
    }
