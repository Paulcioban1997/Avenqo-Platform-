"""Super Admin statistics views: Test / Commercial / Consolidated.

Pure aggregation over SaaS metadata already fetched by the platform overview.
Rules that never bend:

* Revenue is a payment on a company explicitly classified ``commercial`` whose
  Stripe object is ``livemode=true``. Stripe test-mode, unknown-mode, test, demo
  and unclassified money is shown separately and is never revenue.
* MRR/ARR come only from the latest real Live invoice of an active commercial
  subscription (net of tax). Catalog prices are never multiplied into them.
* Missing data stays ``None`` / ``unavailable``; a verified empty cohort is ``zero``.
* No tenant document, customer, line item or provider identifier is read.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Iterable

from payments.plans import INTERNAL_COMPATIBILITY_PLANS, MODULE_NAMES

CLASSIFICATIONS = ("commercial", "test", "demo", "internal", "to_verify")
STATISTICS_VIEWS = ("commercial", "test", "consolidated")
MONTHS_WINDOW = 12

VIEW_CLASSES: dict[str, tuple[str, ...]] = {
    "commercial": ("commercial",),
    "test": ("test", "demo"),
    "consolidated": CLASSIFICATIONS,
    "internal": ("internal",),
}

VIEW_LABELS: dict[str, dict[str, str]] = {
    "commercial": {
        "label_fr": "Commercial — réel",
        "label_en": "Commercial — real",
        "description_fr": "Entreprises classées commerciales. Le revenu est limité aux encaissements Stripe Live.",
        "description_en": "Companies classified commercial. Revenue is limited to Stripe Live collections.",
    },
    "test": {
        "label_fr": "Test et démo — hors revenu",
        "label_en": "Test and demo — not revenue",
        "description_fr": "Entreprises de test et de démonstration. Aucun montant de cette vue n’est un revenu commercial.",
        "description_en": "Test and demo companies. No amount in this view is commercial revenue.",
    },
    "internal": {
        "label_fr": "Interne — hors revenu",
        "label_en": "Internal — not revenue",
        "description_fr": "Encaissements des comptes internes, hors revenu commercial.",
        "description_en": "Internal account collections, excluded from commercial revenue.",
    },
    "consolidated": {
        "label_fr": "Consolidé — toutes les entreprises",
        "label_en": "Consolidated — all companies",
        "description_fr": "Toutes les entreprises, y compris à vérifier. Le revenu reste uniquement commercial Live; le reste est présenté à part.",
        "description_en": "Every company, including unverified. Revenue stays commercial Live only; everything else is shown separately.",
    },
}

_PLAN_ALLOWANCE: dict[str, int | None] = {
    plan.code.value: plan.monthly_ai_credits for plan in INTERNAL_COMPATIBILITY_PLANS
}
_MONTHLY_CATALOG_PLANS = frozenset({"base", "demo", "professional"})

_AT_RISK_STATUSES = frozenset({"past_due", "unpaid", "incomplete"})
_CANCELED_STATUSES = frozenset({"canceled", "incomplete_expired"})


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _money(values: dict[str, int]) -> list[dict[str, int | str]]:
    return [
        {"currency": currency, "amount_minor": amount}
        for currency, amount in sorted(values.items())
        if amount
    ]


def _month_keys(current: datetime, count: int = MONTHS_WINDOW) -> list[str]:
    year, month = current.year, current.month
    keys: list[str] = []
    for _ in range(count):
        keys.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            month, year = 12, year - 1
    return list(reversed(keys))


def _mode(livemode: bool | None) -> str:
    if livemode is True:
        return "live"
    if livemode is False:
        return "test_mode"
    return "unknown"


def company_payment_profiles(
    invoice_facts: Iterable[dict[str, Any]],
    credit_facts: Iterable[dict[str, Any]],
) -> dict[Any, Counter[str]]:
    """Per company counts of cashed payments by Stripe mode (no amounts)."""

    profiles: dict[Any, Counter[str]] = defaultdict(Counter)
    for fact in (*invoice_facts, *credit_facts):
        company_id = fact.get("company_id")
        if company_id is None:
            continue
        profiles[company_id][_mode(fact.get("livemode"))] += 1
    return profiles


def company_diagnostics(
    *,
    classification: str,
    billing_status: str,
    has_billing_account: bool,
    profile: Counter[str] | None,
    has_current_balance: bool,
    has_stale_balance: bool,
    modules_count: int,
) -> list[str]:
    """Machine-readable reasons why a company's KPI is zero or unavailable."""

    profile = profile or Counter()
    flags: list[str] = []
    if classification == "to_verify":
        flags.append("unclassified_excluded_from_commercial")
    if not has_billing_account:
        flags.append("no_billing_account")
    elif billing_status == "trialing":
        flags.append("trial_only")
    elif billing_status != "active":
        flags.append("billing_not_active")
    if not sum(profile.values()):
        flags.append("no_cashed_payment")
    else:
        if not profile["live"]:
            flags.append("no_live_cashed_payment")
        if profile["test_mode"]:
            flags.append("stripe_test_mode_payments")
        if profile["unknown"]:
            flags.append("payment_mode_unknown")
    if billing_status == "active" and not profile["live"]:
        flags.append("active_without_live_cash")
    if classification == "commercial" and not profile["live"]:
        flags.append("commercial_without_live_revenue")
    if not has_current_balance:
        flags.append("ai_balance_stale_period" if has_stale_balance else "ai_balance_missing")
    if modules_count == 0:
        flags.append("no_module_enabled")
    return flags


def _subscription_bucket(company: dict[str, Any]) -> str:
    status = str(company.get("billing_status") or "none")
    profile: dict[str, int] = company.get("payment_profile") or {}
    if status == "active":
        if profile.get("live"):
            return "paid_active_cashed"
        if profile.get("test_mode"):
            return "active_test_payments"
        return "active_no_payment"
    if status == "trialing":
        return "trialing"
    if status in _AT_RISK_STATUSES:
        return "at_risk"
    if status in _CANCELED_STATUSES:
        return "canceled"
    return "inactive"


def _subscriptions(companies: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter({
        "paid_active_cashed": 0,
        "active_test_payments": 0,
        "active_no_payment": 0,
        "trialing": 0,
        "at_risk": 0,
        "canceled": 0,
        "inactive": 0,
    })
    for company in companies:
        counts[_subscription_bucket(company)] += 1
    counts["scheduled_cancellation"] = sum(1 for company in companies if company.get("cancel_at_period_end"))
    return dict(counts)


def _ai_credits(companies: list[dict[str, Any]], period: str) -> dict[str, Any]:
    with_balance = [c for c in companies if c.get("ai_credits_used") is not None]
    stale = [c for c in companies if c.get("ai_credits_used") is None and c.get("ai_credits_last_recorded") is not None]
    missing = len(companies) - len(with_balance) - len(stale)
    used = sum(int(c["ai_credits_used"]) for c in with_balance)
    allowance = 0
    allowance_used = 0
    allowance_unknown = 0
    for company in with_balance:
        included = _PLAN_ALLOWANCE.get(str(company.get("plan")))
        if included is None:
            allowance_unknown += 1
        else:
            allowance += included
            allowance_used += int(company["ai_credits_used"])
    purchased = [c["purchased_credits_balance"] for c in companies if c.get("purchased_credits_balance") is not None]
    if not companies:
        status = "unavailable"
    elif not with_balance:
        status = "unavailable"
    else:
        status = "zero" if used == 0 else "stored"
    return {
        "period": period,
        "status": status,
        "used": used if with_balance else None,
        "companies_with_current_balance": len(with_balance),
        "companies_with_stale_balance": len(stale),
        "companies_without_balance": max(missing, 0),
        "last_recorded_stale_total": sum(int(c["ai_credits_last_recorded"]) for c in stale) if stale else None,
        "included_allowance_observed": allowance or None,
        "allowance_unknown_companies": allowance_unknown,
        "utilization_percent": round(allowance_used / allowance * 100, 1) if allowance else None,
        "purchased_balance_total": sum(int(v) for v in purchased) if purchased else None,
        "purchased_balance_companies": len(purchased),
        "ai_model_cost": "not_connected",
    }


def _modules(companies: list[dict[str, Any]]) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    with_any = 0
    total_enabled = 0
    for company in companies:
        enabled = company.get("enabled_modules") or []
        if enabled:
            with_any += 1
        total_enabled += len(enabled)
        counts.update(enabled)
    return {
        "status": "stored" if companies else "unavailable",
        "basis": "enabled_modules",
        "usage_events": "not_granted",
        "companies_with_modules": with_any,
        "average_modules_per_company": round(total_enabled / len(companies), 2) if companies else None,
        "by_module": [
            {"code": code, "name": MODULE_NAMES.get(code, code), "companies": count}
            for code, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        ],
    }


def _money_views(
    invoice_facts: list[dict[str, Any]],
    credit_facts: list[dict[str, Any]],
    classes: tuple[str, ...],
    month_keys: list[str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    totals: dict[str, dict[str, int]] = {
        name: defaultdict(int)
        for name in (
            "revenue_commercial_live",
            "revenue_subscriptions",
            "revenue_credit_packs",
            "credit_pack_refunds",
            "cashed_live_non_commercial",
            "stripe_test_mode",
            "unknown_mode",
        )
    }
    monthly: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    first_month = month_keys[0]

    def add(fact: dict[str, Any], kind: str) -> None:
        if fact["classification"] not in classes:
            return
        currency = str(fact.get("currency") or "").upper()
        if not currency:
            return
        amount = int(fact.get("amount") or 0)
        mode = _mode(fact.get("livemode"))
        if fact["classification"] == "commercial" and mode == "live":
            field = "revenue_commercial_live"
        elif mode == "live":
            field = "cashed_live_non_commercial"
        elif mode == "test_mode":
            field = "stripe_test_mode"
        else:
            field = "unknown_mode"
        totals[field][currency] += amount
        if field == "revenue_commercial_live":
            totals["revenue_subscriptions" if kind == "subscription" else "revenue_credit_packs"][currency] += amount
            if kind == "credit_pack":
                totals["credit_pack_refunds"][currency] += int(fact.get("refunded") or 0)
        paid_at = _utc(fact.get("paid_at"))
        if paid_at is None:
            return
        month = paid_at.strftime("%Y-%m")
        if month >= first_month:
            monthly[(month, currency)][field] += amount
            if field == "revenue_commercial_live":
                monthly[(month, currency)][
                    "revenue_subscriptions" if kind == "subscription" else "revenue_credit_packs"
                ] += amount
                if kind == "subscription":
                    monthly[(month, currency)]["paid_invoices_commercial_live"] += 1

    for fact in invoice_facts:
        add(fact, "subscription")
    for fact in credit_facts:
        add(fact, "credit_pack")

    series = [
        {
            "month": month,
            "currency": currency,
            "revenue_commercial_live": values.get("revenue_commercial_live", 0),
            "revenue_subscriptions": values.get("revenue_subscriptions", 0),
            "revenue_credit_packs": values.get("revenue_credit_packs", 0),
            "cashed_live_non_commercial": values.get("cashed_live_non_commercial", 0),
            "stripe_test_mode": values.get("stripe_test_mode", 0),
            "unknown_mode": values.get("unknown_mode", 0),
            "paid_invoices_commercial_live": values.get("paid_invoices_commercial_live", 0),
        }
        for (month, currency), values in sorted(monthly.items())
    ]
    return {name: _money(values) for name, values in totals.items()}, series


def commercial_recurring(
    companies: list[dict[str, Any]],
    invoice_facts: list[dict[str, Any]],
) -> dict[str, Any]:
    """MRR/ARR from the latest Live paid invoice of each active commercial company."""

    commercial = [c for c in companies if c["classification"] == "commercial"]
    if not commercial:
        return {
            "status": "unavailable",
            "basis": "latest_live_paid_invoice_net_of_tax",
            "mrr": [],
            "arr": [],
            "subscriptions_counted": 0,
            "excluded": {},
        }
    latest: dict[str, dict[str, Any]] = {}
    for fact in invoice_facts:
        if fact["classification"] != "commercial" or fact.get("livemode") is not True:
            continue
        key = str(fact["company_id"])
        paid_at = _utc(fact.get("paid_at")) or datetime.min.replace(tzinfo=timezone.utc)
        current = latest.get(key)
        if current is None or paid_at > current["_paid_at"]:
            latest[key] = {**fact, "_paid_at": paid_at}

    mrr: dict[str, float] = defaultdict(float)
    counted = 0
    excluded: Counter[str] = Counter()
    for company in commercial:
        status = str(company.get("billing_status") or "none")
        if status != "active":
            excluded["not_active" if status != "trialing" else "trialing"] += 1
            continue
        fact = latest.get(str(company["id"]))
        if fact is None:
            excluded["active_without_live_invoice"] += 1
            continue
        currency = str(fact.get("currency") or "").upper()
        if not currency:
            excluded["invoice_without_currency"] += 1
            continue
        tax = int(fact.get("tax_total") or 0)
        net = max(int(fact.get("amount") or 0) - max(tax, 0), 0)
        start, end = _utc(fact.get("period_start")), _utc(fact.get("period_end"))
        days = (end - start).days if start and end else 0
        if 25 <= days <= 35:
            months = 1
        elif 85 <= days <= 95:
            months = 3
        elif 360 <= days <= 370:
            months = 12
        elif str(company.get("plan")) in _MONTHLY_CATALOG_PLANS:
            months = 1
        else:
            excluded["billing_interval_unresolved"] += 1
            continue
        mrr[currency] += net / months
        counted += 1
        if company.get("cancel_at_period_end"):
            excluded["counted_but_scheduled_to_cancel"] += 1

    mrr_minor = {currency: int(round(value)) for currency, value in mrr.items()}
    return {
        "status": "stored" if any(mrr_minor.values()) else "zero",
        "basis": "latest_live_paid_invoice_net_of_tax",
        "mrr": _money(mrr_minor),
        "arr": _money({currency: value * 12 for currency, value in mrr_minor.items()}),
        "subscriptions_counted": counted,
        "excluded": dict(excluded),
    }


def historical_revenue(
    invoice_facts: list[dict[str, Any]],
    credit_facts: list[dict[str, Any]],
    current: datetime,
) -> dict[str, Any]:
    """Cashed commercial Live money over time. Distinct from recurring MRR/ARR."""

    all_time: dict[str, int] = defaultdict(int)
    trailing: dict[str, int] = defaultdict(int)
    first_month = _month_keys(current)[0]
    first_cash: str | None = None
    for fact in (*invoice_facts, *credit_facts):
        if fact["classification"] != "commercial" or fact.get("livemode") is not True:
            continue
        currency = str(fact.get("currency") or "").upper()
        if not currency:
            continue
        amount = int(fact.get("amount") or 0)
        all_time[currency] += amount
        paid_at = _utc(fact.get("paid_at"))
        if paid_at is not None:
            month = paid_at.strftime("%Y-%m")
            if month >= first_month:
                trailing[currency] += amount
            if first_cash is None or month < first_cash:
                first_cash = month
    return {
        "all_time": _money(all_time),
        "trailing_12_months": _money(trailing),
        "first_cash_month": first_cash,
        "rule": "commercial_classification_and_stripe_live",
    }


def infrastructure_costs(
    entries: list[dict[str, Any]] | None,
    current: datetime,
    *,
    granted: bool,
) -> dict[str, Any]:
    if not granted or entries is None:
        return {"status": "not_granted", "source": "manual_finance_entry"}
    if not entries:
        return {
            "status": "unavailable",
            "source": "manual_finance_entry",
            "entries_count": 0,
            "reason": "no_entry_recorded",
        }
    months = _month_keys(current)
    by_month: dict[tuple[str, str], int] = defaultdict(int)
    by_provider: dict[tuple[str, str], int] = defaultdict(int)
    current_month: dict[str, int] = defaultdict(int)
    trailing: dict[str, int] = defaultdict(int)
    for entry in entries:
        currency = str(entry["currency"]).upper()
        amount = int(entry["amount_minor"])
        period = str(entry["period"])
        by_provider[(str(entry["provider"]), currency)] += amount
        if period >= months[0]:
            by_month[(period, currency)] += amount
            trailing[currency] += amount
        if period == months[-1]:
            current_month[currency] += amount
    return {
        "status": "stored",
        "source": "manual_finance_entry",
        "entries_count": len(entries),
        "latest_period": max(str(entry["period"]) for entry in entries),
        "current_month": _money(current_month),
        "trailing_12_months": _money(trailing),
        "by_month": [
            {"month": month, "currency": currency, "amount_minor": amount}
            for (month, currency), amount in sorted(by_month.items())
        ],
        "by_provider": [
            {"provider": provider, "currency": currency, "amount_minor": amount}
            for (provider, currency), amount in sorted(by_provider.items())
        ],
    }


def build_statistics(
    *,
    current: datetime,
    ai_period: str,
    companies: list[dict[str, Any]],
    invoice_facts: list[dict[str, Any]],
    credit_facts: list[dict[str, Any]],
    infra_entries: list[dict[str, Any]] | None,
    infra_granted: bool,
) -> dict[str, Any]:
    month_keys = _month_keys(current)
    views: dict[str, Any] = {}
    for key in (*STATISTICS_VIEWS, "internal"):
        classes = VIEW_CLASSES[key]
        scoped = [company for company in companies if company["classification"] in classes]
        money, monthly = _money_views(invoice_facts, credit_facts, classes, month_keys)
        plans = Counter(str(company.get("plan")) for company in scoped)
        diagnostics: Counter[str] = Counter()
        for company in scoped:
            diagnostics.update(company.get("diagnostics") or [])
        views[key] = {
            "key": key,
            **VIEW_LABELS[key],
            "classes": list(classes),
            "counts_as_commercial_revenue": "commercial" in classes,
            "companies": {
                "total": len(scoped),
                "by_classification": {
                    name: sum(1 for company in scoped if company["classification"] == name)
                    for name in classes
                },
            },
            "subscriptions": _subscriptions(scoped),
            "plans": dict(plans),
            "money": money,
            "monthly": monthly,
            "ai_credits": _ai_credits(scoped, ai_period),
            "modules": _modules(scoped),
            "diagnostics": dict(diagnostics),
        }
    return {
        "schema": "platform_statistics_v2",
        "months": month_keys,
        "revenue_rule": "classification=commercial AND stripe_livemode=true",
        "internal_view": views.pop("internal"),
        "views": views,
        "recurring": commercial_recurring(companies, invoice_facts),
        "historical_revenue": historical_revenue(invoice_facts, credit_facts, current),
        "infrastructure_costs": infrastructure_costs(infra_entries, current, granted=infra_granted),
    }
