"""Super Admin SaaS overview aggregates.

Commercial Live collections stay isolated from test/demo money. Catalog prices
are never multiplied into MRR/ARR. Missing balances stay null; true zeros stay
zeros; unsourced metrics stay unavailable.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, time, timedelta, timezone
from typing import Any, Literal

from sqlalchemy import and_, func, literal, select, text
from sqlalchemy.orm import Session

from backend.app.models import (
    AICreditPurchase,
    AuditLogEntry,
    BillingAccount,
    BillingInvoice,
    Company,
    CompanyModule,
    Module,
    PlatformCompanyClassification,
    TenantAICreditBalance,
)
from backend.app.models.company_module import company_module_is_active

CompanyScope = Literal["all", "commercial", "test", "demo"]
_CLASSIFICATIONS = ("commercial", "test", "demo", "to_verify")
_PAID_CREDIT_STATUSES = ("paid", "partially_refunded", "refunded")
_SCOPES = ("all", "commercial", "test", "demo")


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
        if amount
    ]


def _in_scope(company_class: str, scope: CompanyScope) -> bool:
    if scope == "all":
        return True
    return company_class == scope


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


def platform_can_read_column(db: Session, table: str, column: str) -> bool:
    """Columns granted by a pending migration are omitted instead of failing the page."""

    if db.get_bind().dialect.name != "postgresql":
        return True
    return bool(db.scalar(
        text("SELECT has_column_privilege(current_user, :table, :column, 'SELECT')"),
        {"table": f"public.{table}", "column": column},
    ))


def build_platform_overview(
    db: Session,
    *,
    company_scope: CompanyScope = "all",
    now: datetime | None = None,
) -> dict[str, Any]:
    if company_scope not in _SCOPES:
        company_scope = "all"
    current = now or datetime.now(timezone.utc)
    last_reconciliation_at = _last_reconciliation_at(db)
    period = current.strftime("%Y-%m")
    classification = func.coalesce(PlatformCompanyClassification.classification, "to_verify")
    account_status_granted = platform_can_read_column(db, "companies", "status")
    account_status = Company.status if account_status_granted else literal(None)
    sector_code_granted = platform_can_read_column(db, "companies", "sector_code")
    sector_code = Company.sector_code if sector_code_granted else literal(None)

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
            BillingAccount.plan_code.label("billing_plan"),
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
    statuses_by_classification = {value: Counter() for value in _CLASSIFICATIONS}
    plans_by_classification: dict[str, Counter[str]] = {
        value: Counter() for value in _CLASSIFICATIONS
    }
    commercial_countries: Counter[str] = Counter()
    commercial_sectors: Counter[str] = Counter()
    commercial_sector_codes: Counter[str] = Counter()
    scoped_ai_sum = 0
    scoped_ai_observed = 0
    scoped_companies = 0
    companies = []

    for row in rows:
        company_class = row.classification if row.classification in _CLASSIFICATIONS else "to_verify"
        classification_counts[company_class] += 1
        billing_status = row.billing_status or "none"
        statuses_by_classification[company_class][billing_status] += 1
        # Prefer the billing account plan when present; company.subscription_plan
        # can lag Stripe after a plan change.
        plan = row.billing_plan or row.subscription_plan
        plans_by_classification[company_class][plan] += 1
        if company_class == "commercial":
            commercial_countries[row.country] += 1
            commercial_sectors[row.industry] += 1
            if row.sector_code:
                commercial_sector_codes[row.sector_code] += 1
        in_scope = _in_scope(company_class, company_scope)
        if in_scope:
            scoped_companies += 1
            if row.ai_credits_used is not None:
                scoped_ai_observed += 1
                scoped_ai_sum += int(row.ai_credits_used)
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
                "plan": plan,
                "billing_plan": row.billing_plan,
                "subscription_plan": row.subscription_plan,
                "account_status": _account_status(row.account_status),
                "classification": company_class,
                "billing_status": billing_status,
                "current_period_end": row.current_period_end,
                "trial_started_at": row.trial_started_at,
                "cancel_at_period_end": bool(row.cancel_at_period_end),
                "created_at": row.created_at,
                "last_activity_at": None,
                # Null = no balance row for the period (unknown), not a true zero.
                "ai_credits_used": None if row.ai_credits_used is None else int(row.ai_credits_used),
                "enabled_modules": modules_by_company.get(row.id, []),
            }
        )

    starts = _period_starts(current)
    invoice_rows = db.execute(
        select(
            BillingInvoice.currency,
            BillingInvoice.amount_paid,
            BillingInvoice.paid_at,
            BillingInvoice.stripe_livemode,
            classification.label("classification"),
        )
        .join(Company, Company.id == BillingInvoice.company_id)
        .outerjoin(
            PlatformCompanyClassification,
            PlatformCompanyClassification.company_id == Company.id,
        )
        .where(
            BillingInvoice.status == "paid",
            BillingInvoice.amount_paid > 0,
        )
    ).all()
    credit_rows = db.execute(
        select(
            AICreditPurchase.currency,
            AICreditPurchase.amount_paid,
            AICreditPurchase.refunded_amount,
            AICreditPurchase.paid_at,
            AICreditPurchase.stripe_livemode,
            classification.label("classification"),
        )
        .join(Company, Company.id == AICreditPurchase.company_id)
        .outerjoin(
            PlatformCompanyClassification,
            PlatformCompanyClassification.company_id == Company.id,
        )
        .where(
            AICreditPurchase.status.in_(_PAID_CREDIT_STATUSES),
            AICreditPurchase.amount_paid.is_not(None),
            AICreditPurchase.amount_paid > 0,
        )
    ).all()

    buckets = {
        "commercial": {
            "subscriptions": defaultdict(int),
            "credit_sales": defaultdict(int),
            "credit_refunds": defaultdict(int),
            "collected": defaultdict(int),
            "periods": {key: defaultdict(int) for key in starts},
            "trend": defaultdict(int),
        },
        "test": {
            "subscriptions": defaultdict(int),
            "credit_sales": defaultdict(int),
            "credit_refunds": defaultdict(int),
            "collected": defaultdict(int),
            "periods": {key: defaultdict(int) for key in starts},
            "trend": defaultdict(int),
            "live": defaultdict(int),
            "test_mode": defaultdict(int),
        },
        "demo": {
            "subscriptions": defaultdict(int),
            "credit_sales": defaultdict(int),
            "credit_refunds": defaultdict(int),
            "collected": defaultdict(int),
            "periods": {key: defaultdict(int) for key in starts},
            "trend": defaultdict(int),
            "live": defaultdict(int),
            "test_mode": defaultdict(int),
        },
    }
    excluded_provenance = {
        "commercial_non_live_invoices": 0,
        "commercial_unknown_livemode_invoices": 0,
        "commercial_non_live_credit_purchases": 0,
        "commercial_unknown_livemode_credit_purchases": 0,
        "to_verify_paid_invoices": 0,
        "to_verify_credit_purchases": 0,
    }
    first_trend_day = current.date() - timedelta(days=29)

    def add_collection(
        bucket: dict[str, Any],
        currency: str | None,
        amount: int,
        paid_at: datetime | None,
        *,
        livemode: bool | None = None,
    ) -> None:
        if not currency:
            return
        code = currency.upper()
        bucket["collected"][code] += amount
        if livemode is True and "live" in bucket:
            bucket["live"][code] += amount
        elif livemode is False and "test_mode" in bucket:
            bucket["test_mode"][code] += amount
        paid_at_utc = _utc(paid_at)
        if paid_at_utc is None:
            return
        for name, start in starts.items():
            if paid_at_utc >= start:
                bucket["periods"][name][code] += amount
        if first_trend_day <= paid_at_utc.date() <= current.date():
            bucket["trend"][(paid_at_utc.date().isoformat(), code)] += amount

    for row in invoice_rows:
        amount = int(row.amount_paid)
        currency = str(row.currency or "").upper()
        company_class = row.classification if row.classification in _CLASSIFICATIONS else "to_verify"
        livemode = row.stripe_livemode
        if company_class == "commercial":
            if livemode is True:
                buckets["commercial"]["subscriptions"][currency] += amount
                add_collection(buckets["commercial"], currency, amount, row.paid_at)
            elif livemode is False:
                excluded_provenance["commercial_non_live_invoices"] += 1
            else:
                excluded_provenance["commercial_unknown_livemode_invoices"] += 1
        elif company_class in ("test", "demo"):
            buckets[company_class]["subscriptions"][currency] += amount
            add_collection(
                buckets[company_class], currency, amount, row.paid_at, livemode=livemode,
            )
        else:
            excluded_provenance["to_verify_paid_invoices"] += 1

    for row in credit_rows:
        amount = int(row.amount_paid or 0)
        refunded = min(max(int(row.refunded_amount or 0), 0), amount)
        currency = str(row.currency or "").upper()
        company_class = row.classification if row.classification in _CLASSIFICATIONS else "to_verify"
        livemode = row.stripe_livemode
        if company_class == "commercial":
            if livemode is True:
                buckets["commercial"]["credit_sales"][currency] += amount
                buckets["commercial"]["credit_refunds"][currency] += refunded
                add_collection(buckets["commercial"], currency, amount, row.paid_at)
            elif livemode is False:
                excluded_provenance["commercial_non_live_credit_purchases"] += 1
            else:
                excluded_provenance["commercial_unknown_livemode_credit_purchases"] += 1
        elif company_class in ("test", "demo"):
            buckets[company_class]["credit_sales"][currency] += amount
            buckets[company_class]["credit_refunds"][currency] += refunded
            add_collection(
                buckets[company_class], currency, amount, row.paid_at, livemode=livemode,
            )
        else:
            excluded_provenance["to_verify_credit_purchases"] += 1

    def scoped_status_sum(status: str) -> int:
        if company_scope == "all":
            return sum(statuses_by_classification[key].get(status, 0) for key in _CLASSIFICATIONS)
        return statuses_by_classification[company_scope].get(status, 0)

    def scoped_plans() -> dict[str, int]:
        if company_scope == "all":
            merged: Counter[str] = Counter()
            for key in _CLASSIFICATIONS:
                merged.update(plans_by_classification[key])
            return dict(merged)
        return dict(plans_by_classification[company_scope])

    commercial_count = classification_counts["commercial"]
    commercial_bucket = buckets["commercial"]
    commercial_collected = _currency_totals(commercial_bucket["collected"])

    # Commercial cohort present ⇒ collections are connected even when empty (true zero).
    # No commercial companies ⇒ commercial money source is unavailable, not a fake zero.
    if commercial_count > 0:
        commercial_data_status = "connected"
        commercial_collections_status = "stored" if commercial_collected else "zero"
    else:
        commercial_data_status = "not_connected"
        commercial_collections_status = "unavailable"

    if company_scope == "commercial":
        active_bucket = commercial_bucket
        collections_status = commercial_collections_status
    elif company_scope in ("test", "demo"):
        active_bucket = buckets[company_scope]
        cohort = classification_counts[company_scope]
        collected = _currency_totals(active_bucket["collected"])
        if cohort > 0:
            collections_status = "stored" if collected else "zero"
        else:
            collections_status = "unavailable"
    else:
        # "all" keeps commercial Live as the primary revenue KPI (never mixes test money).
        active_bucket = commercial_bucket
        collections_status = commercial_collections_status

    active_subscriptions = scoped_status_sum("active")
    active_trials = scoped_status_sum("trialing")
    # No balance rows observed for the scoped companies → null (unknown), not 0.
    ai_credits_value: int | None
    ai_credits_status: str
    if scoped_companies == 0:
        ai_credits_value = None
        ai_credits_status = "unavailable"
    elif scoped_ai_observed == 0:
        ai_credits_value = None
        ai_credits_status = "unavailable"
    else:
        ai_credits_value = scoped_ai_sum
        ai_credits_status = "zero" if scoped_ai_sum == 0 else "stored"

    def pack_bucket(name: str) -> dict[str, Any]:
        bucket = buckets[name]
        collected = _currency_totals(bucket["collected"])
        cohort = classification_counts[name]
        status = (
            ("stored" if collected else "zero") if cohort > 0 else "unavailable"
        )
        payload: dict[str, Any] = {
            "status": status,
            "subscription_collections": _currency_totals(bucket["subscriptions"]),
            "credit_pack_sales": _currency_totals(bucket["credit_sales"]),
            "credit_pack_refunds": _currency_totals(bucket["credit_refunds"]),
            "collected": collected,
            "collected_by_period": {
                key: _currency_totals(values) for key, values in bucket["periods"].items()
            },
            "revenue_trend": [
                {"date": day, "currency": currency, "amount_minor": amount}
                for (day, currency), amount in sorted(bucket["trend"].items())
            ],
        }
        if name in ("test", "demo"):
            payload["live_collections"] = _currency_totals(bucket["live"])
            payload["test_mode_collections"] = _currency_totals(bucket["test_mode"])
        return payload

    return {
        "scope": "platform_metadata_only",
        "company_scope": company_scope,
        "generated_at": current,
        "last_reconciliation_at": last_reconciliation_at,
        "companies_count": len(rows),
        "scoped_companies_count": scoped_companies,
        "company_classifications": dict(classification_counts),
        "active_subscriptions": active_subscriptions,
        "active_trials": active_trials,
        "subscription_statuses": {
            company_class: dict(statuses)
            for company_class, statuses in statuses_by_classification.items()
        },
        "plans": scoped_plans(),
        # Backward-compatible alias: commercial plan mix only.
        "commercial_plans": dict(plans_by_classification["commercial"]),
        "commercial_countries": dict(commercial_countries),
        "commercial_sectors": dict(commercial_sectors),
        "commercial_sector_codes": dict(commercial_sector_codes),
        "ai_credits_period": period,
        "ai_credits_used": ai_credits_value,
        "ai_credits_status": ai_credits_status,
        "ai_credits_companies_with_balance": scoped_ai_observed,
        # Primary revenue fields remain commercial Live only.
        "subscription_collections": _currency_totals(commercial_bucket["subscriptions"]),
        "credit_pack_sales": _currency_totals(commercial_bucket["credit_sales"]),
        "credit_pack_refunds": _currency_totals(commercial_bucket["credit_refunds"]),
        "avenqo_collected_revenue": commercial_collected,
        "collected_by_period": {
            key: _currency_totals(values)
            for key, values in commercial_bucket["periods"].items()
        },
        "revenue_trend": [
            {"date": day, "currency": currency, "amount_minor": amount}
            for (day, currency), amount in sorted(commercial_bucket["trend"].items())
        ],
        "scoped_collections": {
            "status": collections_status,
            "subscription_collections": _currency_totals(active_bucket["subscriptions"]),
            "credit_pack_sales": _currency_totals(active_bucket["credit_sales"]),
            "credit_pack_refunds": _currency_totals(active_bucket["credit_refunds"]),
            "collected": _currency_totals(active_bucket["collected"]),
            "collected_by_period": {
                key: _currency_totals(values)
                for key, values in active_bucket["periods"].items()
            },
            "revenue_trend": [
                {"date": day, "currency": currency, "amount_minor": amount}
                for (day, currency), amount in sorted(active_bucket["trend"].items())
            ],
        },
        "collections_by_classification": {
            "commercial": pack_bucket("commercial"),
            "test": pack_bucket("test"),
            "demo": pack_bucket("demo"),
        },
        "excluded_provenance": excluded_provenance,
        "commercial_data_status": commercial_data_status,
        "metric_availability": {
            "registered_companies": "stored",
            "active_subscriptions": "stored",
            "active_trials": "stored",
            "commercial_collections": commercial_collections_status,
            "scoped_collections": collections_status,
            "ai_credits": ai_credits_status,
            "plans": "stored" if scoped_companies else "unavailable",
            # Never invent MRR/ARR from catalog prices.
            "mrr": "unavailable",
            "arr": "unavailable",
            "infrastructure_costs": "unavailable",
            "ai_model_costs": "unavailable",
            "subscription_refunds": "not_reconciled",
            "currency_conversion": "not_performed",
            "last_activity": "unavailable",
        },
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
