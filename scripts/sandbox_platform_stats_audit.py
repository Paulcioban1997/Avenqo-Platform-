"""Read-only audit of the Super Admin statistics on the AVENQO Sandbox database.

Prints SaaS metadata only: per-company classification, billing state, payment
provenance counts, AI counter provenance and the diagnostic codes that explain
every zero or unavailable value. It never classifies, updates or deletes
anything, never prints a secret, and never reads documents, customers or
transactions (it reuses the same allow-listed service as /platform/overview).

    AVENQO_AUDIT_TARGET=sandbox AVENQO_AUDIT_DATABASE_URL=postgresql://... \
        python scripts/sandbox_platform_stats_audit.py [--name Ero --name Arcocim]

Exit codes: 0 ok, 2 refused (missing/unsafe configuration).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from backend.app.services.platform_overview_stats import build_platform_overview  # noqa: E402


def _refuse(message: str) -> None:
    print(f"REFUSED: {message}", file=sys.stderr)
    raise SystemExit(2)


def _company_view(company: dict) -> dict:
    return {
        "name": company["name"],
        "classification": company["classification"],
        "plan": company["plan"],
        "billing_status": company["billing_status"],
        "payment_profile": company.get("payment_profile"),
        "ai_credits_current_period": company.get("ai_credits_used"),
        "ai_credits_last_recorded_earlier_period": company.get("ai_credits_last_recorded"),
        "ai_credits_balance_period": company.get("ai_credits_balance_period"),
        "enabled_modules": company.get("enabled_modules", []),
        "diagnostics": company.get("diagnostics", []),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", action="append", default=[], help="Case-insensitive company name filter (repeatable).")
    args = parser.parse_args()

    if os.getenv("AVENQO_AUDIT_TARGET") != "sandbox":
        _refuse("set AVENQO_AUDIT_TARGET=sandbox to confirm this is the Sandbox database.")
    url = os.getenv("AVENQO_AUDIT_DATABASE_URL")
    if not url:
        _refuse("AVENQO_AUDIT_DATABASE_URL is not set.")

    engine = create_engine(url)
    with Session(engine) as db:
        if make_url(url).get_backend_name() == "postgresql":
            db.execute(text("SET TRANSACTION READ ONLY"))
        overview = build_platform_overview(db)
        db.rollback()

    needles = [name.lower() for name in args.name]
    companies = [
        company for company in overview["companies"]
        if not needles or any(needle in company["name"].lower() for needle in needles)
    ]
    statistics = overview["statistics"]
    report = {
        "generated_at": overview["generated_at"],
        "schema": statistics["schema"],
        "revenue_rule": statistics["revenue_rule"],
        "classification_counts": overview["company_classifications"],
        "views": {
            key: {
                "companies": view["companies"],
                "revenue_commercial_live": view["money"]["revenue_commercial_live"],
                "cashed_live_non_commercial": view["money"]["cashed_live_non_commercial"],
                "stripe_test_mode": view["money"]["stripe_test_mode"],
                "unknown_mode": view["money"]["unknown_mode"],
                "subscriptions": view["subscriptions"],
                "diagnostics": view["diagnostics"],
            }
            for key, view in statistics["views"].items()
        },
        "recurring": statistics["recurring"],
        "historical_revenue": statistics["historical_revenue"],
        "infrastructure_costs_status": statistics["infrastructure_costs"]["status"],
        "financial_data_limits": overview["financial_data_limits"],
        "companies": [_company_view(company) for company in companies],
        "note": "Read-only. Classification is never inferred from names; set it explicitly via the audited endpoint.",
    }
    print(json.dumps(report, indent=2, default=str, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
