"""Commercial file ceilings stay separate from technical cumulative storage."""

from payments.plans import (
    BYTES_PER_GIB,
    BYTES_PER_MIB,
    COMMERCIAL_MAX_FILE_MIB,
    data_import_limits_for,
)


def test_file_limit_is_not_the_cumulative_storage_limit() -> None:
    for plan in ("base", "demo", "professional", "enterprise", "custom_enterprise"):
        limits = data_import_limits_for(plan)
        assert limits.max_file_mb == COMMERCIAL_MAX_FILE_MIB == 250
        assert limits.max_file_bytes == 250 * BYTES_PER_MIB
        assert limits.max_storage_bytes == limits.max_storage_gb * BYTES_PER_GIB
        assert limits.max_file_bytes < limits.max_storage_bytes
        assert limits.storage_commercially_approved is False


def test_binary_and_decimal_units_are_not_confused() -> None:
    assert BYTES_PER_MIB == 1_048_576
    assert BYTES_PER_GIB == 1_073_741_824
    assert 250 * 1000 * 1000 != 250 * BYTES_PER_MIB
    assert 500 * 1000 * 1000 * 1000 != 500 * BYTES_PER_GIB
