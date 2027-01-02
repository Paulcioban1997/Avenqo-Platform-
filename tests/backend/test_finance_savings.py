import pytest

from backend.app.services.finance_savings import savings_scenario


def scenario(**changes):
    values = dict(currency="CAD", monthly_tasks=100, baseline_minutes=30, assisted_minutes=15,
                  hourly_cost_minor=4000, monthly_platform_cost_minor=19999, monthly_other_cost_minor=10001)
    values.update(changes)
    return savings_scenario(**values)


def test_capacity_estimate_not_claimed_cash_or_margin():
    result = scenario()
    assert result["monthly_minutes_saved"] == 1500
    assert result["monthly_capacity_value_minor"] == "100000"
    assert result["monthly_net_capacity_scenario_minor"] == "70000"
    assert result["annualized_net_capacity_scenario_minor"] == "840000"
    assert result["actual_cash_savings_verified"] is False and result["gross_margin"] is None


def test_negative_scenario_is_not_clamped():
    assert scenario(assisted_minutes=45)["monthly_net_capacity_scenario_minor"] == "-130000"
    assert scenario(monthly_tasks=0)["monthly_net_capacity_scenario_minor"] == "-30000"


@pytest.mark.parametrize("changes", [{"hourly_cost_minor": True}, {"baseline_minutes": -1},
                                    {"monthly_tasks": 1_000_001}, {"currency": "XXX"}])
def test_invalid_inputs_rejected(changes):
    with pytest.raises(ValueError):
        scenario(**changes)
