"""Transparent cash projection using explicitly scheduled obligations only.

This is a scenario calculation, not a statistical prediction or guarantee.
Inputs must come from tenant-authorized, deduplicated and verified evidence.
No bank access, payment initiation, currency conversion, or ledger posting.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID


@dataclass(frozen=True)
class OpeningBalance:
    company_id: UUID
    account_id: UUID
    currency: str
    as_of: date
    posted_minor: int


@dataclass(frozen=True)
class ScheduledCash:
    company_id: UUID
    evidence_id: str
    due_on: date
    currency: str
    signed_minor: int
    confirmed: bool


def project_cash(*, company_id: UUID, opening: OpeningBalance | None,
                 schedule: list[ScheduledCash], horizon_days: int) -> dict:
    if not 1 <= horizon_days <= 365:
        raise ValueError("invalid_forecast_horizon")
    if len(schedule) > 100_000:
        raise ValueError("forecast_batch_too_large")
    if opening is None:
        return {"status": "opening_balance_missing", "projection": [], "is_prediction": False}
    if opening.company_id != company_id or any(row.company_id != company_id for row in schedule):
        raise ValueError("tenant_scope_mismatch")
    if type(opening.posted_minor) is not int or abs(opening.posted_minor) > 10**15:
        raise ValueError("invalid_opening_amount")
    currency = opening.currency
    if len(currency) != 3 or not currency.isascii() or not currency.isalpha() or not currency.isupper() or currency == "XXX":
        raise ValueError("invalid_forecast_currency")
    ids = [row.evidence_id for row in schedule]
    if any(not value.strip() for value in ids) or len(set(ids)) != len(ids):
        raise ValueError("duplicate_or_missing_evidence")
    by_day: dict[date, list[int]] = {}
    excluded = {"currency_mismatch": 0, "unconfirmed": 0, "overdue_or_already_due": 0, "outside_horizon": 0}
    end = opening.as_of + timedelta(days=horizon_days)
    for row in schedule:
        if type(row.signed_minor) is not int or not row.signed_minor or abs(row.signed_minor) > 10**15:
            raise ValueError("invalid_scheduled_amount")
        if row.currency != currency:
            excluded["currency_mismatch"] += 1
            continue
        if not row.confirmed:
            excluded["unconfirmed"] += 1
            continue
        if row.due_on <= opening.as_of:
            excluded["overdue_or_already_due"] += 1
            continue
        if row.due_on > end:
            excluded["outside_horizon"] += 1
            continue
        values = by_day.setdefault(row.due_on, [0, 0])
        values[0 if row.signed_minor > 0 else 1] += abs(row.signed_minor)
    cash = opening.posted_minor
    minimum = cash
    projection = []
    for offset in range(1, horizon_days+1):
        day = opening.as_of + timedelta(days=offset)
        inflow, outflow = by_day.get(day, [0, 0])
        cash += inflow-outflow
        minimum = min(minimum, cash)
        projection.append({"date": day.isoformat(), "inflow_minor": str(inflow), "outflow_minor": str(outflow),
                           "projected_balance_minor": str(cash)})
    return {"status": "partial" if any(excluded.values()) else "scheduled_scenario",
            "currency": currency, "account_id": str(opening.account_id), "as_of": opening.as_of.isoformat(),
            "opening_minor": str(opening.posted_minor), "ending_minor": str(cash), "minimum_minor": str(minimum),
            "excluded": excluded, "included_count": len(schedule)-sum(excluded.values()),
            "projection": projection, "is_prediction": False, "assumes_scheduled_cash_flows_occur": True}
