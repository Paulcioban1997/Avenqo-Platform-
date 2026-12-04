"""Allowlisted SaaS metadata. No tenant content models or arbitrary diagnostics."""
from collections import Counter
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, require_platform_admin
from backend.app.models import Company, BillingAccount, BillingInvoice, TenantAICreditBalance

router = APIRouter(prefix="/platform", tags=["platform-administration"])


@router.get("/overview")
def overview(response: Response, identity: CurrentIdentity = Depends(require_platform_admin),
             db: Session = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    # No ORM entity loads: this projection is also enforced by SQL column grants.
    rows = db.execute(select(Company.id, Company.name, Company.country,
        Company.industry, Company.subscription_plan, Company.created_at)).all()
    statuses = dict(db.execute(select(BillingAccount.status, func.count())
                              .group_by(BillingAccount.status)).all())
    revenue = db.execute(select(BillingInvoice.currency, func.sum(BillingInvoice.amount_paid))
                         .where(BillingInvoice.status == "paid")
                         .group_by(BillingInvoice.currency)).all()
    period = datetime.now(timezone.utc).strftime("%Y-%m")
    used = db.scalar(select(func.sum(TenantAICreditBalance.monthly_used))
                     .where(TenantAICreditBalance.monthly_period == period)) or 0
    # No inferred infrastructure uptime or AI success: absent telemetry stays unknown.
    return {
        "scope": "platform_metadata_only",
        "companies_count": len(rows),
        "active_subscriptions": sum(statuses.get(status, 0) for status in ("active", "trialing")),
        "plans": dict(Counter(row.subscription_plan for row in rows)),
        "countries": dict(Counter(row.country for row in rows)),
        "sectors": dict(Counter(row.industry for row in rows)),
        "ai_credits_period": period, "ai_credits_used": int(used),
        "avenqo_collected_revenue": [{"currency": currency, "amount_minor": int(amount)} for currency, amount in revenue],
        "companies": [{"id": str(row.id), "name": row.name, "country": row.country,
                       "sector": row.industry, "plan": row.subscription_plan} for row in rows],
        "infrastructure": {"database": "reachable", "ai_providers": "not_measured", "voice": "not_measured"},
        "business_access": False, "impersonation": False,
    }
