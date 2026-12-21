from payments.candidate_commercial_policy import candidate_policy_view
from payments.plans import DATA_IMPORT_LIMITS_BY_PLAN, PlanCode, get_plan


def test_candidate_policy_is_not_applied_to_live_limits():
    view = candidate_policy_view()
    assert view["applied"] is False
    assert get_plan("base").monthly_price_cad == 29.99
    assert DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.BASE].max_storage_gb == 500
    assert DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.BASE].max_file_mb == 250
    assert DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.BASE].storage_commercially_approved is False
