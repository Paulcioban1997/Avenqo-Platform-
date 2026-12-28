from payments.addons import recommend_upgrade
from payments.candidate_commercial_policy import candidate_policy_view
from payments.commercial_margin import credit_pack_cost_cad, gross_margin, voice_pack_cost_cad
from payments.plans import DATA_IMPORT_LIMITS_BY_PLAN, PlanCode, get_plan
from decimal import Decimal


def test_approved_catalog_keeps_storage_and_file_gates():
    view = candidate_policy_view()
    assert view["applied"] is True
    assert get_plan("base").monthly_price_cad == 39.99
    assert get_plan("professional").annual_price_cad == 899.99
    assert DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.BASE].max_storage_gb == 10
    assert DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.PROFESSIONAL].max_storage_gb == 50
    assert DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.ENTERPRISE].max_storage_gb is None
    assert DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.BASE].max_file_mb == 250
    assert DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.BASE].storage_commercially_approved is False
    assert DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.BASE].cumulative_quota_enforced is False
    assert view["plans"][0]["storage_gib"] == 10
    assert view["plans"][1]["storage_gib"] == 50
    assert view["plans"][2]["storage_gib"] is None
    assert view["packs_cad"]["credits_65000"] == 129.99
    assert view["included_voice_minutes"] == {"base": 0, "professional": 0}
    assert view["storage_requires_object_store"] is True


def test_scale_and_voice_margins_use_documented_assumptions():
    scale_base = gross_margin(Decimal("109.99"), credit_pack_cost_cad(65_000))
    scale_stress = gross_margin(Decimal("109.99"), credit_pack_cost_cad(65_000, provider_multiplier=Decimal("1.2")))
    scale_published = gross_margin(Decimal("129.99"), credit_pack_cost_cad(65_000, provider_multiplier=Decimal("1.2")))
    voice = gross_margin(Decimal("29.99"), voice_pack_cost_cad(100))
    assert scale_base >= Decimal("0.70")
    assert scale_stress < Decimal("0.70")
    assert scale_published >= Decimal("0.70")
    assert voice < Decimal("0.70")


def test_base_plus_addons_recommends_professional_without_changing_plan():
    assert recommend_upgrade("base", {"extra_module": 3}) == "professional"
    assert recommend_upgrade("base", {"extra_user": 1}) is None



def test_new_capacity_targets_are_not_activated_before_economic_certification():
    from payments.commercial_margin import CAPACITY_TARGETS, MINIMUM_TARGET_MARGIN, capacity_target_margin

    assert [CAPACITY_TARGETS[plan][0] for plan in ("base", "professional", "enterprise")] == [None, None, None]
    for code, (_, credits, storage, _) in CAPACITY_TARGETS.items():
        plan = get_plan(code)
        assert plan.monthly_price_cad is not None and plan.annual_price_cad is not None
        assert capacity_target_margin(Decimal(str(plan.annual_price_cad)), credits, storage, interval="year") < MINIMUM_TARGET_MARGIN
    # Contract and historical rights stay intact until the certification gate.
    assert get_plan("enterprise").requires_sales_contact is True
    assert get_plan("enterprise").max_users is None
