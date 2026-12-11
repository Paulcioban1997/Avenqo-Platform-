"""Allowlisted SaaS metadata. No tenant content models or arbitrary diagnostics."""

from collections import Counter, defaultdict
from datetime import datetime, time, timedelta, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, literal, select, text
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import (
    CurrentIdentity,
    require_platform_admin,
    require_platform_role,
)
from backend.app.models import (
    AICreditPurchase,
    AuditLogEntry,
    BillingAccount,
    BillingInvoice,
    Company,
    CompanyModule,
    Module,
    PlatformCompanyClassification,
    PlatformCompanyClassificationEvent,
    PlatformNotification,
    TenantAICreditBalance,
)
from backend.app.models.company_module import company_module_is_active
from backend.app.services.platform_command_view import project_platform_command
from payments.plans import platform_catalog_view

router = APIRouter(prefix="/platform", tags=["platform-administration"])

CompanyClass = Literal["commercial", "test", "demo", "to_verify"]
_CLASSIFICATIONS = ("commercial", "test", "demo", "to_verify")
_PAID_CREDIT_STATUSES = ("paid", "partially_refunded", "refunded")


class CompanyClassificationUpdate(BaseModel):
    classification: CompanyClass


class CompanyDeletionRequest(BaseModel):
    company_ids: list[UUID] = Field(min_length=1, max_length=200)
    confirm: Literal[True]


@router.post("/companies/deletion-requests")
def refuse_company_deletion(
    body: CompanyDeletionRequest,
    response: Response,
    _identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> None:
    """Refuse the request. This handler never deletes a company row."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    before = {str(company_id) for company_id in db.scalars(select(Company.id)).all()}
    after = {str(company_id) for company_id in db.scalars(select(Company.id)).all()}
    if before != after:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="company_rows_changed",
        )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": "company_deletion_refused",
            "requested_count": len(body.company_ids),
            "companies_remaining": len(after),
        },
    )


@router.get("/notifications")
def notifications(
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    rows = db.execute(
        select(
            PlatformNotification.id,
            PlatformNotification.event_type,
            PlatformNotification.safe_metadata,
            PlatformNotification.created_at,
            Company.id.label("company_id"),
            Company.name.label("company_name"),
            Company.city,
            Company.country,
        )
        .join(Company, Company.id == PlatformNotification.company_id)
        .order_by(PlatformNotification.created_at.desc(), PlatformNotification.id.desc())
        .limit(50)
    ).all()
    return {
        "scope": "platform_metadata_only",
        "notifications": [
            {
                "id": str(row.id),
                "event_type": row.event_type,
                "company_id": str(row.company_id),
                "company_name": row.company_name,
                "city": row.city,
                "country": row.country,
                "status": row.safe_metadata.get("status"),
                "plan": row.safe_metadata.get("plan"),
                "created_at": row.created_at,
            }
            for row in rows
        ],
    }


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _account_status(value: object) -> str | None:
    if value is None:
        return None
    return str(getattr(value, "value", value))


def _period_starts(now: datetime) -> dict[str, datetime]:
    today = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)
    month = today.replace(day=1)
    quarter = today.replace(month=((today.month - 1) // 3) * 3 + 1, day=1)
    year = today.replace(month=1, day=1)
    return {
        "today": today,
        "week": today - timedelta(days=today.weekday()),
        "month": month,
        "quarter": quarter,
        "year": year,
    }


def _currency_totals(values: dict[str, int]) -> list[dict[str, int | str]]:
    return [
        {"currency": currency, "amount_minor": amount}
        for currency, amount in sorted(values.items())
    ]


def _last_reconciliation_at(db: Session) -> datetime | None:
    if db.get_bind().dialect.name == "postgresql":
        return db.scalar(text(
            "SELECT last_reconciliation_at "
            "FROM platform_reconciliation_status WHERE id = 1"
        ))
    return db.scalar(
        select(AuditLogEntry.created_at)
        .where(AuditLogEntry.action == "platform_hourly_reconciliation")
        .order_by(AuditLogEntry.created_at.desc())
        .limit(1)
    )


def _platform_can_read_column(db: Session, table: str, column: str) -> bool:
    """Columns granted by a pending migration are omitted instead of failing the page."""
    if db.get_bind().dialect.name != "postgresql":
        return True
    return bool(db.scalar(
        text("SELECT has_column_privilege(current_user, :table, :column, 'SELECT')"),
        {"table": f"public.{table}", "column": column},
    ))


@router.get("/overview")
def overview(
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    last_reconciliation_at = _last_reconciliation_at(db)
    period = now.strftime("%Y-%m")
    classification = func.coalesce(PlatformCompanyClassification.classification, "to_verify")
    account_status_granted = _platform_can_read_column(db, "companies", "status")
    account_status = Company.status if account_status_granted else literal(None)
    sector_code_granted = _platform_can_read_column(db, "companies", "sector_code")
    sector_code = Company.sector_code if sector_code_granted else literal(None)

    # Select only the metadata explicitly granted to the platform SQL role.
    rows = db.execute(
        select(
            Company.id,
            Company.name,
            Company.country,
            Company.city,
            Company.latitude,
            Company.longitude,
            Company.timezone,
            Company.industry,
            sector_code.label("sector_code"),
            Company.website,
            Company.public_description,
            Company.logo_url,
            Company.platform_globe_visible,
            Company.subscription_plan,
            account_status.label("account_status"),
            Company.created_at,
            classification.label("classification"),
            BillingAccount.status.label("billing_status"),
            BillingAccount.current_period_end,
            BillingAccount.trial_started_at,
            BillingAccount.cancel_at_period_end,
            TenantAICreditBalance.monthly_used.label("ai_credits_used"),
        )
        .outerjoin(
            PlatformCompanyClassification,
            PlatformCompanyClassification.company_id == Company.id,
        )
        .outerjoin(BillingAccount, BillingAccount.company_id == Company.id)
        .outerjoin(
            TenantAICreditBalance,
            and_(
                TenantAICreditBalance.company_id == Company.id,
                TenantAICreditBalance.monthly_period == period,
            ),
        )
        .order_by(Company.created_at.desc(), Company.id)
    ).all()

    # Tenant user rows stay outside the platform SQL role; last activity is
    # reported as not connected instead of widening the users grant.
    modules_by_company: dict = defaultdict(list)
    for company_id, code in db.execute(
        select(CompanyModule.company_id, Module.code)
        .join(Module, Module.id == CompanyModule.module_id)
        .where(company_module_is_active())
        .order_by(Module.code)
    ).all():
        codes = modules_by_company[company_id]
        if code not in codes:
            codes.append(code)

    classification_counts = Counter({value: 0 for value in _CLASSIFICATIONS})
    statuses_by_classification = {
        value: Counter() for value in _CLASSIFICATIONS
    }
    commercial_plans: Counter[str] = Counter()
    commercial_countries: Counter[str] = Counter()
    commercial_sectors: Counter[str] = Counter()
    commercial_sector_codes: Counter[str] = Counter()
    commercial_ai_credits_used = 0
    companies = []
    for row in rows:
        company_class = row.classification if row.classification in _CLASSIFICATIONS else "to_verify"
        classification_counts[company_class] += 1
        billing_status = row.billing_status or "none"
        statuses_by_classification[company_class][billing_status] += 1
        if company_class == "commercial":
            commercial_plans[row.subscription_plan] += 1
            commercial_countries[row.country] += 1
            commercial_sectors[row.industry] += 1
            if row.sector_code:
                commercial_sector_codes[row.sector_code] += 1
            commercial_ai_credits_used += int(row.ai_credits_used or 0)
        companies.append(
            {
                "id": str(row.id),
                "name": row.name,
                "country": row.country,
                "city": row.city,
                "latitude": row.latitude,
                "longitude": row.longitude,
                "timezone": row.timezone,
                "sector": row.industry,
                "sector_code": row.sector_code,
                "website": row.website,
                "public_description": row.public_description,
                "logo_url": row.logo_url,
                "globe_visible": row.platform_globe_visible,
                "plan": row.subscription_plan,
                "account_status": _account_status(row.account_status),
                "classification": company_class,
                "billing_status": billing_status,
                "current_period_end": row.current_period_end,
                "trial_started_at": row.trial_started_at,
                "cancel_at_period_end": bool(row.cancel_at_period_end),
                "created_at": row.created_at,
                "last_activity_at": None,
                "ai_credits_used": int(row.ai_credits_used or 0),
                "enabled_modules": modules_by_company.get(row.id, []),
            }
        )

    starts = _period_starts(now)
    invoice_rows = db.execute(
        select(
            BillingInvoice.currency,
            BillingInvoice.amount_paid,
            BillingInvoice.paid_at,
        )
        .join(Company, Company.id == BillingInvoice.company_id)
        .outerjoin(
            PlatformCompanyClassification,
            PlatformCompanyClassification.company_id == Company.id,
        )
        .where(
            BillingInvoice.status == "paid",
            BillingInvoice.stripe_livemode.is_(True),
            classification == "commercial",
            BillingInvoice.amount_paid > 0,
        )
    ).all()
    credit_rows = db.execute(
        select(
            AICreditPurchase.currency,
            AICreditPurchase.amount_paid,
            AICreditPurchase.refunded_amount,
            AICreditPurchase.paid_at,
        )
        .join(Company, Company.id == AICreditPurchase.company_id)
        .outerjoin(
            PlatformCompanyClassification,
            PlatformCompanyClassification.company_id == Company.id,
        )
        .where(
            AICreditPurchase.status.in_(_PAID_CREDIT_STATUSES),
            AICreditPurchase.stripe_livemode.is_(True),
            classification == "commercial",
            AICreditPurchase.amount_paid.is_not(None),
            AICreditPurchase.amount_paid > 0,
        )
    ).all()

    subscriptions: dict[str, int] = defaultdict(int)
    credit_sales: dict[str, int] = defaultdict(int)
    credit_refunds: dict[str, int] = defaultdict(int)
    collected: dict[str, int] = defaultdict(int)
    periods: dict[str, dict[str, int]] = {
        key: defaultdict(int) for key in starts
    }
    trend: dict[tuple[str, str], int] = defaultdict(int)
    first_trend_day = now.date() - timedelta(days=29)

    def add_collection(currency: str | None, amount: int, paid_at: datetime | None) -> None:
        if not currency:
            return
        code = currency.upper()
        collected[code] += amount
        paid_at_utc = _utc(paid_at)
        if paid_at_utc is None:
            return
        for name, start in starts.items():
            if paid_at_utc >= start:
                periods[name][code] += amount
        if first_trend_day <= paid_at_utc.date() <= now.date():
            trend[(paid_at_utc.date().isoformat(), code)] += amount

    for row in invoice_rows:
        amount = int(row.amount_paid)
        currency = str(row.currency or "").upper()
        subscriptions[currency] += amount
        add_collection(currency, amount, row.paid_at)

    for row in credit_rows:
        amount = int(row.amount_paid or 0)
        refunded = min(max(int(row.refunded_amount or 0), 0), amount)
        currency = str(row.currency or "").upper()
        credit_sales[currency] += amount
        credit_refunds[currency] += refunded
        add_collection(currency, amount, row.paid_at)

    active = statuses_by_classification["commercial"]
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    return {
        "scope": "platform_metadata_only",
        "generated_at": now,
        "last_reconciliation_at": last_reconciliation_at,
        "companies_count": len(rows),
        "company_classifications": dict(classification_counts),
        "active_subscriptions": active.get("active", 0),
        "active_trials": active.get("trialing", 0),
        "subscription_statuses": {
            company_class: dict(statuses)
            for company_class, statuses in statuses_by_classification.items()
        },
        "commercial_plans": dict(commercial_plans),
        "commercial_countries": dict(commercial_countries),
        "commercial_sectors": dict(commercial_sectors),
        "commercial_sector_codes": dict(commercial_sector_codes),
        "ai_credits_period": period,
        "ai_credits_used": commercial_ai_credits_used,
        "subscription_collections": _currency_totals(subscriptions),
        "credit_pack_sales": _currency_totals(credit_sales),
        "credit_pack_refunds": _currency_totals(credit_refunds),
        "avenqo_collected_revenue": _currency_totals(collected),
        "collected_by_period": {
            key: _currency_totals(values) for key, values in periods.items()
        },
        "revenue_trend": [
            {"date": day, "currency": currency, "amount_minor": amount}
            for (day, currency), amount in sorted(trend.items())
        ],
        "commercial_data_status": "connected" if collected else "not_connected",
        "financial_data_limits": {
            "mrr_arr": "not_connected",
            "infrastructure_costs": "not_connected",
            "ai_model_costs": "not_connected",
            "subscription_refunds": "not_reconciled",
            "currency_conversion": "not_performed",
            "last_activity": "not_connected",
            "account_status": "connected" if account_status_granted else "not_granted",
            "sector_code": "connected" if sector_code_granted else "not_granted",
        },
        "companies": companies,
        "infrastructure": {
            "database": "reachable",
            "ai_providers": "not_measured",
            "voice": "not_measured",
        },
        "business_access": False,
        "impersonation": False,
    }


@router.patch("/companies/{company_id}/classification")
def update_company_classification(
    company_id: UUID,
    request: CompanyClassificationUpdate,
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_FINANCE")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    company_exists = db.scalar(select(Company.id).where(Company.id == company_id))
    if company_exists is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entreprise introuvable")

    record = db.get(PlatformCompanyClassification, company_id)
    previous = record.classification if record else "to_verify"
    if record is None:
        record = PlatformCompanyClassification(
            company_id=company_id,
            classification=request.classification,
        )
        db.add(record)
    elif previous != request.classification:
        record.classification = request.classification

    if previous != request.classification:
        db.add(
            PlatformCompanyClassificationEvent(
                id=uuid4(),
                company_id=company_id,
                actor_user_id=identity.user.id,
                previous_classification=previous,
                classification=request.classification,
            )
        )
    db.commit()
    return {
        "company_id": str(company_id),
        "classification": request.classification,
    }


@router.get("/catalog")
def commercial_catalog(
    response: Response,
    _identity: CurrentIdentity = Depends(require_platform_admin),
) -> dict:
    """Read-only canonical catalog. Does not change plans, modules, or credits."""

    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    return platform_catalog_view()


@router.get("/command")
def platform_command(
    response: Response,
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Read-only PMC figures already present on the platform overview."""

    overview_payload = overview(response, identity, db)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"
    return project_platform_command(overview_payload)
