from decimal import Decimal

import pytest

from payments.master_catalog import (
    CATALOG_VERSION, ENTERPRISE_STORAGE_EXTENSIONS, EXTENSIONS, GB, MB, OFFERS, TB,
    GROWTH_COMPANIES, OBJECT_STORAGE_RATES_USD_PER_TB, PREVIOUS_MASTER_2026_12_OFFERS,
    MonthlyDirectCosts, margin_for_offer, master_catalog_view,
)


def test_owner_approved_master_catalog_is_not_a_live_entitlement():
    assert CATALOG_VERSION == "master_2027_01"
    assert [(o.monthly_cad_cents, o.annual_cad_cents) for o in OFFERS] == [
        (6999, 74999), (19999, 214999), (44999, 479999)
    ]
    assert [o.modules for o in OFFERS] == [2, 5, 11]
    assert [o.monthly_ai_credits for o in OFFERS] == [15000, 45000, 100000]
    assert [o.document_storage_bytes for o in OFFERS] == [250 * GB, 750 * GB, 2 * TB]
    assert [o.max_document_bytes for o in OFFERS] == [GB, 5 * GB, 10 * GB]
    assert [o.logical_database_bytes for o in OFFERS] == [5 * GB, 15 * GB, 50 * GB]
    assert [o.max_import_bytes for o in OFFERS] == [GB, 2 * GB, 5 * GB]
    assert [o.locations for o in OFFERS] == [1, 3, 10]
    assert all(o.max_users is None and o.self_service and o.trial_days == 7 for o in OFFERS)
    assert [o.monthly_ai_credits for o in PREVIOUS_MASTER_2026_12_OFFERS] == [6500, 25000, 50000]
    assert [ext.capacity_bytes for ext in ENTERPRISE_STORAGE_EXTENSIONS] == [5 * TB, 10 * TB, 25 * TB]
    assert all(ext.quote_only and not ext.purchase_enabled for ext in ENTERPRISE_STORAGE_EXTENSIONS)
    assert GROWTH_COMPANIES == (10, 100, 500, 1000, 5000, 10000)
    assert OBJECT_STORAGE_RATES_USD_PER_TB["backblaze_b2"] == Decimal("6.95")
    assert master_catalog_view()["saleable"] is False
    assert master_catalog_view()["capacity_certified"] is False
    assert master_catalog_view()["historical_entitlements_unchanged"] is True
    assert all(not x.purchase_enabled for x in EXTENSIONS)
    assert [x.unit_amount_cents for x in EXTENSIONS] == [3499, 1499, 4999, 7999, 1999, 6999, 2999, 2499]


@pytest.mark.parametrize("offer", OFFERS)
@pytest.mark.parametrize("interval", ["month", "year"])
@pytest.mark.parametrize("companies", GROWTH_COMPANIES)
def test_margin_scenario_with_explicit_example_inputs(offer, interval, companies):
    # Synthetic test values only, not costs observed in production.
    costs = MonthlyDirectCosts(*(Decimal("1") for _ in range(11)))
    inputs = dict(companies=companies, platform_monthly_cad=Decimal("100"),
                  stripe_rate=Decimal("0.029"), stripe_fixed_cad=Decimal("0.30"))
    normal = margin_for_offer(offer, interval, costs, **inputs)
    stress = margin_for_offer(offer, interval, costs, provider_multiplier=Decimal("1.2"), **inputs)
    assert normal["direct_cost_cad"] * Decimal("1.2") == stress["direct_cost_cad"]
    assert stress["margin"] < normal["margin"]
    assert normal["monthly_cost_budget_at_85_percent"] < normal["monthly_cost_budget_at_70_percent"]
    if interval == "year":
        assert normal["payment_fee_cad"] == Decimal(offer.annual_cad_cents) / 100 * Decimal("0.029") + Decimal("0.30")


def test_negative_cost_rejected():
    with pytest.raises(ValueError):
        MonthlyDirectCosts(Decimal("-1"), *(Decimal(0) for _ in range(10))).total()


def test_growth_matrix_requires_every_offer_and_usage_scenario():
    from decimal import Decimal
    from payments.master_catalog import MonthlyDirectCosts, OFFERS, simulate_growth
    from dataclasses import fields
    import pytest

    normal = MonthlyDirectCosts(**{field.name: Decimal("1") for field in fields(MonthlyDirectCosts)})
    maximum = MonthlyDirectCosts(**{field.name: Decimal("2") for field in fields(MonthlyDirectCosts)})
    costs = {offer.code: {"normal": normal, "maximum": maximum} for offer in OFFERS}
    settings = {"platform_monthly_cad_by_size": {size: Decimal("100") for size in (10, 100, 500, 1000, 5000, 10000)},
                "stripe_rate": Decimal("0.036"), "stripe_fixed_cad": Decimal("0.30")}
    rows = simulate_growth(costs, **settings)
    assert len(rows) == 108
    assert {row["companies"] for row in rows} == {10, 100, 500, 1000, 5000, 10000}
    assert {row["scenario"] for row in rows} == {"normal", "maximum", "maximum_plus_20_percent"}
    assert all(row["evidence_status"] == "scenario_only" for row in rows)
    assert all(row["target_70_met"] is (row["margin"] >= Decimal("0.70")) for row in rows)
    costs["enterprise"].pop("maximum")
    with pytest.raises(ValueError):
        simulate_growth(costs, **settings)
