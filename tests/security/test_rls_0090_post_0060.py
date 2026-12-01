"""Verify RLS_EXPANSION_0090 tenant-table coverage and fail-closed boundaries."""

from backend.app.services.tenant_rls import (
    RLS_EXPANSION_0090,
    TENANT_SCOPED_TABLES,
    apply_force_rls_policies,
    revoke_force_rls_policies,
)
from tests.security.test_rls_0060_expansion import _SQLiteConnection


def test_rls_expansion_0090_covers_post_0060_tenant_tables_without_auth_breakage() -> None:
    apply_force_rls_policies(_SQLiteConnection(), RLS_EXPANSION_0090)
    revoke_force_rls_policies(_SQLiteConnection(), RLS_EXPANSION_0090)

    expected_tables = (
        "accounting_classification_rules",
        "accounting_tenant_policies",
        "company_contracts",
        "company_legal_profiles",
        "contract_signing_challenges",
        "employee_leaves",
        "employee_performance_reviews",
        "employee_skills",
        "product_reservations",
        "secure_download_nonces",
    )
    for table in expected_tables:
        assert table in RLS_EXPANSION_0090
        assert table in TENANT_SCOPED_TABLES

    # Login and tenant-switch lookup tables must stay intentionally outside FORCE RLS
    assert "users" not in RLS_EXPANSION_0090
    assert "company_memberships" not in RLS_EXPANSION_0090
