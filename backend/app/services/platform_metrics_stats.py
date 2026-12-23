"""Aggregated PMC statistics per view (commercial / test / consolidated).

Projection of the platform overview (which already enforces provenance) plus a
plan x status matrix, payment counts by Stripe mode and recorded AI credit
history. Aggregates only: no company id, name, e-mail or invoice identifier.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.app.services.platform_mrr_history import ai_credit_history
from backend.app.services.platform_overview_stats import build_platform_overview
from backend.app.services.platform_statistics import STATISTICS_VIEWS, VIEW_CLASSES

_SNAPSHOT_PROVENANCES = {
    "commercial": ("commercial",),
    "test": ("test",),
    "consolidated": ("commercial", "test"),
}


def build_metrics_stats(
    db: Session,
    *,
    view: str = "commercial",
    now: datetime | None = None,
) -> dict[str, Any]:
    if view not in STATISTICS_VIEWS:
        view = "commercial"
    current = now or datetime.now(timezone.utc)
    overview = build_platform_overview(db, company_scope="all", now=current)
    block = overview["statistics"]["views"][view]
    classes = VIEW_CLASSES[view]
    scoped = [company for company in overview["companies"] if company["classification"] in classes]

    by_status: Counter[str] = Counter()
    by_plan: Counter[str] = Counter()
    matrix: Counter[tuple[str, str]] = Counter()
    payments: Counter[str] = Counter()
    for company in scoped:
        plan = str(company.get("plan") or "unknown")
        status = str(company.get("billing_status") or "none")
        by_status[status] += 1
        by_plan[plan] += 1
        matrix[(plan, status)] += 1
        for mode, count in (company.get("payment_profile") or {}).items():
            payments[mode] += int(count or 0)

    cohort = len(scoped)
    return {
        "scope": "platform_metadata_only",
        "generated_at": current,
        "view": view,
        "label_fr": block["label_fr"],
        "label_en": block["label_en"],
        "counts_as_commercial_revenue": block["counts_as_commercial_revenue"],
        "status": "stored" if cohort else "unavailable",
        "companies": block["companies"],
        "subscriptions": {
            "by_status": dict(sorted(by_status.items())),
            "by_plan": dict(sorted(by_plan.items())),
            "by_plan_status": [
                {"plan": plan, "status": status, "companies": count}
                for (plan, status), count in sorted(matrix.items())
            ],
            "buckets": block["subscriptions"],
        },
        "payments": {
            "revenue_rule": overview["statistics"]["revenue_rule"],
            "money": block["money"],
            "monthly": block["monthly"],
            "months": overview["statistics"]["months"],
            "cashed_payment_counts": {
                "live": payments.get("live", 0),
                "test_mode": payments.get("test_mode", 0),
                "unknown": payments.get("unknown", 0),
            },
            "currency_conversion": "not_performed",
        },
        "ai_credits": {
            **block["ai_credits"],
            "history": ai_credit_history(db, _SNAPSHOT_PROVENANCES[view]),
            "history_source": "platform_ai_credit_snapshots",
            "history_provenances": list(_SNAPSHOT_PROVENANCES[view]),
        },
        "modules": block["modules"],
        "diagnostics": block["diagnostics"],
        "business_access": False,
        "impersonation": False,
    }
