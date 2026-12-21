"""Commercial file ceilings stay separate from cumulative company storage."""

from payments.plans import (
    BYTES_PER_GIB,
    BYTES_PER_MIB,
    COMMERCIAL_MAX_FILE_MIB,
    COMMERCIAL_STORAGE_TARGET_GIB,
    PlanCode,
    data_import_limits_for,
)

_RETIRED_COMMERCIAL_CEILINGS = {500, 2048, 102400}


def test_file_limit_is_not_the_cumulative_storage_limit() -> None:
    expected_targets = {
        "base": 10,
        "demo": 10,
        "professional": 50,
        "enterprise": None,
        "custom_enterprise": None,
    }
    for plan, target in expected_targets.items():
        limits = data_import_limits_for(plan)
        assert limits.max_file_mb == COMMERCIAL_MAX_FILE_MIB == 250
        assert limits.max_file_bytes == 250 * BYTES_PER_MIB
        assert limits.max_storage_gb == target
        assert limits.storage_commercially_approved is False
        assert limits.cumulative_quota_enforced is False
        assert limits.max_storage_gb not in _RETIRED_COMMERCIAL_CEILINGS
        if target is None:
            assert limits.max_storage_bytes is None
        else:
            assert limits.max_storage_bytes == target * BYTES_PER_GIB
            assert limits.max_file_bytes < limits.max_storage_bytes

    assert COMMERCIAL_STORAGE_TARGET_GIB[PlanCode.BASE] == 10
    assert COMMERCIAL_STORAGE_TARGET_GIB[PlanCode.PROFESSIONAL] == 50
    assert COMMERCIAL_STORAGE_TARGET_GIB[PlanCode.ENTERPRISE] is None


def test_binary_and_decimal_units_are_not_confused() -> None:
    assert BYTES_PER_MIB == 1_048_576
    assert BYTES_PER_GIB == 1_073_741_824
    assert 250 * 1000 * 1000 != 250 * BYTES_PER_MIB
    assert 10 * 1000 * 1000 * 1000 != 10 * BYTES_PER_GIB
    assert 50 * 1000 * 1000 * 1000 != 50 * BYTES_PER_GIB
