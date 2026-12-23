"""Real MRR / ARR history derived from paid recurring invoices.

Rules that never bend:

* MRR is the monthly-equivalent, net-of-tax amount of the paid subscription
  invoice whose *service period* covers the end of the month. Monthly revenue
  (cash collected in a month) is a different metric and is never presented as MRR.
* Provenance: ``commercial`` = company classified commercial AND Stripe
  ``livemode=true``. ``test`` = companies classified test/demo (any Stripe mode),
  shown separately and never counted as revenue. Unclassified companies and
  Stripe test-mode money of commercial companies are excluded and counted.
* Currencies are explicit and never converted or summed together.
* Catalog prices are never multiplied into MRR (they are exposed only as an
  informational reference). Enterprise has no stored contract amount: it counts
  only when real paid invoices exist.
* Only aggregates leave this module: no company id, name or invoice identifier.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import func, literal, select
from sqlalchemy.orm import Session

from backend.app.models import (
    BillingAccount,
    BillingInvoice,
    Company,
    PlatformAICreditSnapshot,
    PlatformCompanyClassification,
    PlatformMrrSnapshot,
    TenantAICreditBalance,
)
from backend.app.services.platform_overview_stats import platform_can_read_column
from payments.plans import PUBLIC_PLANS, PlanCode

BASIS = "paid_invoice_service_period_net_of_tax"
PROVENANCES = ("commercial", "test")
DEFAULT_MONTHS = 12
MAX_MONTHS = 36
RENEWAL_GRACE = timedelta(days=3)
_MAX_HISTORY_MONTHS = 120
_CURRENT_BILLING_STATUSES = frozenset({"active", "past_due"})
_ENTERPRISE_PLANS = frozenset({PlanCode.ENTERPRISE.value, PlanCode.CUSTOM_ENTERPRISE.value})
_MONTHLY_CATALOG_PLANS = frozenset({"base", "demo", "professional"})


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def month_key(value: datetime) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def _month_start(key: str) -> datetime:
    return datetime(int(key[:4]), int(key[5:7]), 1, tzinfo=timezone.utc)


def _shift_month(key: str, delta: int) -> str:
    index = int(key[:4]) * 12 + (int(key[5:7]) - 1) + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _month_range(first: str, last: str) -> list[str]:
    keys: list[str] = []
    cursor = first
    while cursor <= last:
        keys.append(cursor)
        cursor = _shift_month(cursor, 1)
    return keys


def _add_months(value: datetime, months: int) -> datetime:
    index = value.year * 12 + (value.month - 1) + months
    year, month = index // 12, index % 12 + 1
    day = min(value.day, 28)
    return value.replace(year=year, month=month, day=day)


def _evaluation_instant(key: str, now: datetime) -> datetime:
    """End of a closed month, or ``now`` for the month in progress."""

    next_start = _month_start(_shift_month(key, 1))
    if now < next_start:
        return now
    return next_start - timedelta(microseconds=1)


def catalog_reference() -> list[dict[str, Any]]:
    """Official list prices, informational only. Never used to compute MRR."""

    return [
        {
            "plan_code": plan.code.value,
            "monthly_price_minor": (
                {"CAD": int(round(plan.monthly_price_cad * 100))}
                if plan.monthly_price_cad is not None else None
            ),
            "price_source": "payments.plans" if plan.monthly_price_cad is not None else "contract",
            "used_in_mrr": False,
        }
        for plan in PUBLIC_PLANS
    ]


@dataclass(frozen=True, slots=True)
class Coverage:
    start: datetime
    end: datetime
    monthly_net: int
    plan: str
    paid_at: datetime


def _months_in_interval(start: datetime, end: datetime) -> int | None:
    days = (end - start).total_seconds() / 86400
    if 25 <= days <= 35:
        return 1
    if 85 <= days <= 95:
        return 3
    if 175 <= days <= 190:
        return 6
    if 360 <= days <= 370:
        return 12
    return None


def invoice_coverage(fact: dict[str, Any]) -> tuple[Coverage | None, str | None]:
    """Service period and monthly net amount of one paid invoice, or the exclusion reason."""

    tax = max(int(fact.get("tax_total") or 0), 0)
    net = int(fact.get("amount") or 0) - tax
    if net <= 0:
        return None, "zero_net_invoice"
    plan = str(fact.get("plan") or "unknown")
    paid_at = _utc(fact.get("paid_at"))
    start, end = _utc(fact.get("period_start")), _utc(fact.get("period_end"))
    if start is not None and end is not None and (end - start) > timedelta(days=1):
        months = _months_in_interval(start, end)
        if months is None:
            return None, "billing_interval_unresolved"
    else:
        # No usable service period: only a monthly catalog plan can be assumed monthly.
        anchor = start or paid_at
        if anchor is None or plan not in _MONTHLY_CATALOG_PLANS:
            return None, "billing_interval_unresolved"
        start, end, months = anchor, _add_months(anchor, 1), 1
    return Coverage(
        start=start,
        end=end,
        monthly_net=int(round(net / months)),
        plan=plan,
        paid_at=paid_at or start,
    ), None


def _covering(coverages: list[Coverage], instant: datetime) -> Coverage | None:
    candidates = [c for c in coverages if c.start <= instant < c.end + RENEWAL_GRACE]
    if not candidates:
        return None
    return max(candidates, key=lambda c: (c.start, c.paid_at, c.monthly_net))


def derive_mrr_history(
    *,
    companies: list[dict[str, Any]],
    invoices: list[dict[str, Any]],
    now: datetime,
    months: int = DEFAULT_MONTHS,
) -> dict[str, Any]:
    """Pure derivation. ``companies``/``invoices`` carry only allowlisted fields."""

    months = max(1, min(int(months), MAX_MONTHS))
    current_key = month_key(now)
    window = _month_range(_shift_month(current_key, -(months - 1)), current_key)
    by_company = {str(c["id"]): c for c in companies}

    excluded: dict[str, Counter[str]] = {name: Counter() for name in PROVENANCES}
    excluded_provenance = Counter()
    grouped: dict[tuple[str, str, str], list[Coverage]] = defaultdict(list)
    for fact in invoices:
        company = by_company.get(str(fact["company_id"]))
        classification = (company or {}).get("classification", "to_verify")
        livemode = fact.get("livemode")
        if classification == "commercial":
            if livemode is not True:
                excluded_provenance["commercial_non_live_invoices"] += 1
                continue
            provenance = "commercial"
        elif classification in ("test", "demo"):
            provenance = "test"
        else:
            excluded_provenance["unclassified_invoices"] += 1
            continue
        currency = str(fact.get("currency") or "").upper()
        if not currency:
            excluded[provenance]["invoice_without_currency"] += 1
            continue
        coverage, reason = invoice_coverage(fact)
        if coverage is None:
            excluded[provenance][reason or "unknown"] += 1
            continue
        grouped[(provenance, currency, str(fact["company_id"]))].append(coverage)

    results: dict[str, dict[str, Any]] = {
        name: {"series": [], "current": []} for name in PROVENANCES
    }
    cohort: dict[str, set[str]] = {name: set() for name in PROVENANCES}
    for company in companies:
        if company["classification"] == "commercial":
            cohort["commercial"].add(str(company["id"]))
        elif company["classification"] in ("test", "demo"):
            cohort["test"].add(str(company["id"]))

    pairs = sorted({(prov, cur) for prov, cur, _ in grouped})
    for provenance, currency in pairs:
        company_ids = sorted(cid for p, c, cid in grouped if p == provenance and c == currency)
        earliest = min(cov.start for cid in company_ids for cov in grouped[(provenance, currency, cid)])
        first_key = min(month_key(earliest), _shift_month(window[0], -1))
        first_key = max(first_key, _shift_month(current_key, -_MAX_HISTORY_MONTHS))
        timeline = _month_range(first_key, current_key)

        values: dict[str, dict[str, tuple[int, str]]] = {}
        for key in timeline:
            instant = _evaluation_instant(key, now)
            row: dict[str, tuple[int, str]] = {}
            for cid in company_ids:
                chosen = _covering(grouped[(provenance, currency, cid)], instant)
                if chosen is None:
                    continue
                if key == current_key:
                    status = str(by_company[cid].get("billing_status") or "none")
                    if status not in _CURRENT_BILLING_STATUSES:
                        continue
                row[cid] = (chosen.monthly_net, chosen.plan)
            values[key] = row

        ever_active: set[str] = set()
        previous: dict[str, tuple[int, str]] = {}
        started = False
        for key in timeline:
            row = values[key]
            moves = {"new": 0, "reactivation": 0, "expansion": 0, "contraction": 0, "churn": 0}
            counts = {name: 0 for name in moves}
            opening = sum(v for v, _ in previous.values())
            for cid in set(previous) | set(row):
                before = previous.get(cid, (0, ""))[0]
                after = row.get(cid, (0, ""))[0]
                if before == after:
                    continue
                if before == 0:
                    kind = "reactivation" if cid in ever_active else "new"
                    amount = after
                elif after == 0:
                    kind, amount = "churn", before
                elif after > before:
                    kind, amount = "expansion", after - before
                else:
                    kind, amount = "contraction", before - after
                moves[kind] += amount
                counts[kind] += 1
            ever_active.update(row)
            closing = sum(v for v, _ in row.values())
            previous = row
            if key not in window:
                continue
            if not started and not (closing or opening or any(moves.values())):
                continue
            started = True
            plans: dict[str, list[int]] = defaultdict(lambda: [0, 0])
            for amount, plan in row.values():
                plans[plan][0] += amount
                plans[plan][1] += 1
            results[provenance]["series"].append({
                "month": key,
                "currency": currency,
                "opening_mrr_minor": opening,
                "new_mrr_minor": moves["new"],
                "reactivation_mrr_minor": moves["reactivation"],
                "expansion_mrr_minor": moves["expansion"],
                "contraction_mrr_minor": moves["contraction"],
                "churn_mrr_minor": moves["churn"],
                "closing_mrr_minor": closing,
                "mrr_minor": closing,
                "arr_minor": closing * 12,
                "active_subscriptions": len(row),
                "counts": counts,
                "by_plan": [
                    {"plan_code": plan, "mrr_minor": amount, "subscriptions": count}
                    for plan, (amount, count) in sorted(plans.items())
                ],
                "is_partial": key == current_key,
                "source": "derived",
            })
        results[provenance]["current"].append({
            "currency": currency,
            "mrr_minor": sum(v for v, _ in previous.values()),
            "arr_minor": sum(v for v, _ in previous.values()) * 12,
            "active_subscriptions": len(previous),
        })

    enterprise_companies = Counter(
        "commercial" if c["classification"] == "commercial" else "test"
        for c in companies
        if c.get("plan") in _ENTERPRISE_PLANS and c["classification"] in ("commercial", "test", "demo")
    )
    return {
        "months": window,
        "results": results,
        "cohort": {name: len(ids) for name, ids in cohort.items()},
        "excluded": {name: dict(counter) for name, counter in excluded.items()},
        "excluded_provenance": dict(excluded_provenance),
        "enterprise": enterprise_companies,
    }


def load_recurring_facts(db: Session) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Allowlisted columns only: no customer, line item, tax id or provider id."""

    classification = func.coalesce(PlatformCompanyClassification.classification, "to_verify")

    def invoice_column(column: str, attribute: Any) -> Any:
        return attribute if platform_can_read_column(db, "billing_invoices", column) else literal(None)

    company_rows = db.execute(
        select(
            Company.id,
            classification.label("classification"),
            BillingAccount.status.label("billing_status"),
            func.coalesce(BillingAccount.plan_code, Company.subscription_plan).label("plan"),
        )
        .outerjoin(PlatformCompanyClassification, PlatformCompanyClassification.company_id == Company.id)
        .outerjoin(BillingAccount, BillingAccount.company_id == Company.id)
    ).all()
    companies = [
        {
            "id": row.id,
            "classification": row.classification
            if row.classification in ("commercial", "test", "demo", "to_verify") else "to_verify",
            "billing_status": row.billing_status,
            "plan": row.plan,
        }
        for row in company_rows
    ]
    invoice_rows = db.execute(
        select(
            BillingInvoice.company_id,
            BillingInvoice.currency,
            BillingInvoice.amount_paid,
            BillingInvoice.paid_at,
            BillingInvoice.stripe_livemode,
            invoice_column("tax_total", BillingInvoice.tax_total).label("tax_total"),
            invoice_column("period_start", BillingInvoice.period_start).label("period_start"),
            invoice_column("period_end", BillingInvoice.period_end).label("period_end"),
            invoice_column("plan_code", BillingInvoice.plan_code).label("plan_code"),
        ).where(BillingInvoice.status == "paid", BillingInvoice.amount_paid > 0)
    ).all()
    plan_by_company = {row.id: row.plan for row in company_rows}
    invoices = [
        {
            "company_id": row.company_id,
            "currency": row.currency,
            "amount": int(row.amount_paid),
            "paid_at": row.paid_at,
            "livemode": row.stripe_livemode,
            "tax_total": row.tax_total,
            "period_start": row.period_start,
            "period_end": row.period_end,
            "plan": row.plan_code or plan_by_company.get(row.company_id),
        }
        for row in invoice_rows
    ]
    return companies, invoices


_SNAPSHOT_FIELDS = (
    "opening_mrr_minor", "new_mrr_minor", "reactivation_mrr_minor", "expansion_mrr_minor",
    "contraction_mrr_minor", "churn_mrr_minor", "closing_mrr_minor", "arr_minor",
    "active_subscriptions",
)
_COUNT_KEYS = ("new", "reactivation", "expansion", "contraction", "churn")


def _snapshot_point(row: PlatformMrrSnapshot) -> dict[str, Any]:
    point: dict[str, Any] = {
        "month": row.period,
        "currency": row.currency,
        **{field: int(getattr(row, field)) for field in _SNAPSHOT_FIELDS},
        "mrr_minor": int(row.closing_mrr_minor),
        "counts": {key: int(getattr(row, f"{key}_count")) for key in _COUNT_KEYS},
        "by_plan": list(row.by_plan or []),
        "is_partial": False,
        "source": "snapshot",
        "recorded_at": row.computed_at,
    }
    return point


def build_mrr_history(
    db: Session,
    *,
    months: int = DEFAULT_MONTHS,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or datetime.now(timezone.utc)
    companies, invoices = load_recurring_facts(db)
    derived = derive_mrr_history(companies=companies, invoices=invoices, now=current, months=months)
    window = derived["months"]
    current_key = month_key(current)

    stored: dict[tuple[str, str, str], PlatformMrrSnapshot] = {}
    for row in db.scalars(
        select(PlatformMrrSnapshot).where(
            PlatformMrrSnapshot.period >= window[0], PlatformMrrSnapshot.period <= window[-1],
        )
    ).all():
        stored[(row.provenance, row.period, row.currency)] = row

    views: dict[str, Any] = {}
    snapshot_months = set()
    for provenance in PROVENANCES:
        series_by_key = {
            (point["month"], point["currency"]): point
            for point in derived["results"][provenance]["series"]
        }
        for (prov, period, currency), row in stored.items():
            if prov != provenance or period == current_key:
                continue
            snapshot_months.add(period)
            point = _snapshot_point(row)
            live = series_by_key.get((period, currency))
            point["drift"] = bool(live and live["closing_mrr_minor"] != point["closing_mrr_minor"])
            series_by_key[(period, currency)] = point
        series = [series_by_key[key] for key in sorted(series_by_key)]
        current_rows = derived["results"][provenance]["current"]
        cohort = derived["cohort"][provenance]
        if cohort == 0:
            status, reason = "unavailable", "no_company_in_cohort"
        elif not series:
            status, reason = "zero", "no_recurring_invoice_in_window"
        elif any(item["mrr_minor"] for item in current_rows):
            status, reason = "stored", None
        else:
            status, reason = "zero", "no_active_recurring_subscription"
        views[provenance] = {
            "provenance": provenance,
            "counts_as_commercial_revenue": provenance == "commercial",
            "label_fr": "MRR commercial réel" if provenance == "commercial" else "MRR test et démo — hors revenu",
            "label_en": "Real commercial MRR" if provenance == "commercial" else "Test and demo MRR — not revenue",
            "status": status,
            "reason": reason,
            "companies_in_cohort": cohort,
            "currencies": sorted({item["currency"] for item in series}),
            "series": series,
            "current": current_rows,
            "excluded": derived["excluded"][provenance],
        }
    return {
        "scope": "platform_metadata_only",
        "generated_at": current,
        "months": window,
        "basis": BASIS,
        "definition": {
            "mrr": "monthly_equivalent_net_of_tax_of_paid_subscription_invoices_covering_month_end",
            "arr": "mrr_x_12",
            "monthly_revenue_is_not_mrr": True,
            "currency_policy": "per_currency_no_conversion",
            "renewal_grace_days": RENEWAL_GRACE.days,
        },
        "catalog_reference": catalog_reference(),
        "views": views,
        "excluded_provenance": derived["excluded_provenance"],
        "enterprise": {
            "status": "contract_amount_not_stored",
            "companies_on_enterprise_plan": {
                "commercial": derived["enterprise"].get("commercial", 0),
                "test": derived["enterprise"].get("test", 0),
            },
            "counted_from": "paid_invoices_only",
        },
        "snapshots": {"closed_months_frozen": len(snapshot_months)},
        "business_access": False,
        "impersonation": False,
    }


def record_mrr_snapshots(
    db: Session,
    *,
    now: datetime | None = None,
    months: int = 24,
) -> dict[str, int]:
    """Freeze missing closed months. Existing snapshots are never rewritten."""

    current = now or datetime.now(timezone.utc)
    companies, invoices = load_recurring_facts(db)
    derived = derive_mrr_history(companies=companies, invoices=invoices, now=current, months=months)
    current_key = month_key(current)
    existing = {
        (row.provenance, row.period, row.currency)
        for row in db.execute(
            select(
                PlatformMrrSnapshot.provenance, PlatformMrrSnapshot.period, PlatformMrrSnapshot.currency,
            )
        ).all()
    }
    inserted = 0
    for provenance in PROVENANCES:
        for point in derived["results"][provenance]["series"]:
            if point["month"] == current_key or (provenance, point["month"], point["currency"]) in existing:
                continue
            db.add(PlatformMrrSnapshot(
                id=uuid4(),
                period=point["month"],
                provenance=provenance,
                currency=point["currency"],
                **{field: point[field] for field in _SNAPSHOT_FIELDS},
                new_count=point["counts"]["new"],
                reactivation_count=point["counts"]["reactivation"],
                expansion_count=point["counts"]["expansion"],
                contraction_count=point["counts"]["contraction"],
                churn_count=point["counts"]["churn"],
                by_plan=point["by_plan"],
                basis=BASIS,
                computed_at=current,
            ))
            inserted += 1
    ai_rows = record_ai_credit_snapshot(db, now=current)
    db.commit()
    return {"mrr_snapshots_inserted": inserted, "ai_credit_snapshots_upserted": ai_rows}


def record_ai_credit_snapshot(db: Session, *, now: datetime) -> int:
    """Upsert the current-period AI credit aggregate per provenance (no company rows)."""

    period = month_key(now)
    classification = func.coalesce(PlatformCompanyClassification.classification, "to_verify")
    rows = db.execute(
        select(classification.label("classification"), TenantAICreditBalance.monthly_used)
        .select_from(Company)
        .outerjoin(PlatformCompanyClassification, PlatformCompanyClassification.company_id == Company.id)
        .join(TenantAICreditBalance, TenantAICreditBalance.company_id == Company.id)
        .where(TenantAICreditBalance.monthly_period == period)
    ).all()
    totals = {name: [0, 0] for name in PROVENANCES}
    for row in rows:
        if row.classification == "commercial":
            name = "commercial"
        elif row.classification in ("test", "demo"):
            name = "test"
        else:
            continue
        totals[name][0] += 1
        totals[name][1] += int(row.monthly_used or 0)
    written = 0
    for provenance, (observed, used) in totals.items():
        if observed == 0:
            continue
        snapshot = db.scalar(
            select(PlatformAICreditSnapshot).where(
                PlatformAICreditSnapshot.period == period,
                PlatformAICreditSnapshot.provenance == provenance,
            )
        )
        if snapshot is None:
            db.add(PlatformAICreditSnapshot(
                id=uuid4(), period=period, provenance=provenance,
                companies_with_balance=observed, credits_used=used, recorded_at=now,
            ))
        else:
            snapshot.companies_with_balance = observed
            snapshot.credits_used = used
            snapshot.recorded_at = now
        written += 1
    return written


def ai_credit_history(db: Session, provenances: tuple[str, ...], months: int = 12) -> list[dict[str, Any]]:
    """Recorded monthly aggregates summed over the provenances of a view."""

    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for row in db.scalars(
        select(PlatformAICreditSnapshot)
        .where(PlatformAICreditSnapshot.provenance.in_(provenances))
        .order_by(PlatformAICreditSnapshot.period.desc())
        .limit(months * max(len(provenances), 1))
    ).all():
        totals[row.period][0] += int(row.companies_with_balance)
        totals[row.period][1] += int(row.credits_used)
    return [
        {"period": period, "companies_with_balance": observed, "credits_used": used, "source": "snapshot"}
        for period, (observed, used) in sorted(totals.items())
    ][-months:]
