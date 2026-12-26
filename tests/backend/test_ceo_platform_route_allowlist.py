"""Platform operators must be allowed to reach the Avenqo CEO Command Center."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.app.core.platform_privacy import enforce_platform_route


def _operator() -> SimpleNamespace:
    return SimpleNamespace(is_platform_admin=True, platform_role="PLATFORM_SUPER_ADMIN")


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/ceo/overview",
        "/api/v1/ceo/organizations",
        "/api/v1/ceo/revenue",
        "/api/v1/ceo/contracts-queue",
        "/api/v1/ceo/ai-usage",
        "/api/v1/ceo/ai-financial-intelligence",
        "/api/v1/ceo/sensitive-compliance-policies",
        "/api/v1/ceo/connectors",
        "/api/v1/ceo/operations-health",
        "/api/v1/ceo/security-audit",
        "/api/v1/ceo/support-messages",
        "/api/v1/ceo/settings-status",
    ],
)
def test_platform_operator_can_open_ceo_reads(path: str) -> None:
    enforce_platform_route(_operator(), "GET", path)


def test_platform_operator_can_update_platform_ai_budgets() -> None:
    enforce_platform_route(_operator(), "PUT", "/api/v1/ceo/ai-budgets")


def test_platform_operator_can_countersign_and_approve_legal_version() -> None:
    enforce_platform_route(_operator(), "POST", "/api/v1/contracts/SAAS_SUBSCRIPTION/countersign")
    enforce_platform_route(_operator(), "POST", "/api/v1/contracts/SAAS_SUBSCRIPTION/approve-legal-version")


def test_platform_operator_still_cannot_open_tenant_billing() -> None:
    with pytest.raises(HTTPException) as exc:
        enforce_platform_route(_operator(), "GET", "/api/v1/billing/ai-credits")
    assert exc.value.status_code == 403
    assert exc.value.detail == "platform_business_access_forbidden"
