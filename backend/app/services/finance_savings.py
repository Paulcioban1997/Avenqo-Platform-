"""Transparent savings scenario, never a claim of realized customer ROI."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP


def savings_scenario(*, currency: str, monthly_tasks: int, baseline_minutes: int,
                     assisted_minutes: int, hourly_cost_minor: int, monthly_platform_cost_minor: int,
                     monthly_other_cost_minor: int = 0) -> dict:
    values = (monthly_tasks, baseline_minutes, assisted_minutes, hourly_cost_minor,
              monthly_platform_cost_minor, monthly_other_cost_minor)
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError("invalid_savings_input")
    if (monthly_tasks > 1_000_000 or max(baseline_minutes, assisted_minutes) > 10_080
            or max(hourly_cost_minor, monthly_platform_cost_minor, monthly_other_cost_minor) > 10**12):
        raise ValueError("savings_input_out_of_bounds")
    if len(currency) != 3 or not currency.isascii() or not currency.isalpha() or not currency.isupper() or currency == "XXX":
        raise ValueError("invalid_savings_currency")
    minutes_saved = monthly_tasks * (baseline_minutes - assisted_minutes)
    # Negative time savings remain visible. Round only the final monthly amount.
    capacity_value = int((Decimal(minutes_saved) * Decimal(hourly_cost_minor) / Decimal(60)).quantize(
        Decimal(1), rounding=ROUND_HALF_UP))
    cost = monthly_platform_cost_minor + monthly_other_cost_minor
    net_scenario = capacity_value - cost
    return {"currency": currency, "basis": "user_supplied_scenario", "monthly_minutes_saved": minutes_saved,
            "monthly_capacity_value_minor": str(capacity_value), "monthly_incremental_cost_minor": str(cost),
            "monthly_net_capacity_scenario_minor": str(net_scenario),
            "annualized_net_capacity_scenario_minor": str(net_scenario*12),
            "actual_cash_savings_verified": False, "gross_margin": None,
            "assumes_unchanged_task_volume_and_cost": True,
            "cash_savings_require_separate_evidence": True}
