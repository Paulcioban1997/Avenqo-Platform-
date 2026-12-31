"""Platform operators administer the SaaS, never a customer's workspace.

The allowlist is deliberately exact. New routes require a privacy review before
they can be used by a platform identity, regardless of tenant memberships.
"""
from __future__ import annotations

import re

from fastapi import HTTPException


PLATFORM_ROLES = frozenset({
    "PLATFORM_SUPER_ADMIN", "PLATFORM_FINANCE", "PLATFORM_SUPPORT_READONLY",
    "PLATFORM_SECURITY_AUDITOR", "PLATFORM_LEGAL_REVIEWER",
})
PLATFORM_HTTP_ROUTES = frozenset({
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/platform/catalog"),
    ("GET", "/api/v1/platform/profitability"),
    ("GET", "/api/v1/platform/command"),
    ("GET", "/api/v1/platform/notifications"),
    ("POST", "/api/v1/platform/notifications/read-all"),
    ("GET", "/api/v1/platform/overview"),
    ("GET", "/api/v1/platform/metrics/availability"),
    ("GET", "/api/v1/platform/metrics/incidents"),
    ("GET", "/api/v1/platform/metrics/mrr-history"),
    ("GET", "/api/v1/platform/metrics/stats"),
    ("GET", "/api/v1/platform/reports/export"),
    ("POST", "/api/v1/platform/infrastructure-costs"),
    ("POST", "/api/v1/platform/companies/deletion-requests"),
    ("POST", "/api/v1/security/mfa/enroll"),
    ("POST", "/api/v1/security/mfa/confirm"),
    ("DELETE", "/api/v1/security/mfa"),
    # Personal chrome only — never tenant business data.
    ("GET", "/api/v1/theme-preferences"),
    ("PUT", "/api/v1/theme-preferences"),
    ("GET", "/api/v1/locale-preferences"),
    ("PUT", "/api/v1/locale-preferences"),
    # Avenqo CEO Command Center. Platform aggregates and contract actions only.
    ("GET", "/api/v1/ceo/overview"),
    ("GET", "/api/v1/ceo/organizations"),
    ("GET", "/api/v1/ceo/revenue"),
    ("GET", "/api/v1/ceo/contracts-queue"),
    ("GET", "/api/v1/ceo/ai-usage"),
    ("GET", "/api/v1/ceo/ai-financial-intelligence"),
    ("GET", "/api/v1/ceo/ai-provider-controls"),
    ("PUT", "/api/v1/ceo/ai-budgets"),
    ("GET", "/api/v1/ceo/eligibility-reviews"),
    ("GET", "/api/v1/ceo/sensitive-compliance-policies"),
    ("GET", "/api/v1/ceo/connectors"),
    ("GET", "/api/v1/ceo/operations-health"),
    ("GET", "/api/v1/ceo/security-audit"),
    ("GET", "/api/v1/ceo/support-messages"),
    ("GET", "/api/v1/ceo/settings-status"),
})

_PLATFORM_CLASSIFICATION_ROUTE = re.compile(
    r"/api/v1/platform/companies/[0-9a-fA-F-]{36}/classification"
)
_PLATFORM_COMPANY_CONTRACTS_ROUTE = re.compile(
    r"/api/v1/platform/companies/[0-9a-fA-F-]{36}/contracts"
)
_PLATFORM_COMPANY_CONTRACT_PDF_ROUTE = re.compile(
    r"/api/v1/platform/companies/[0-9a-fA-F-]{36}/contracts/[A-Za-z0-9_]+/download"
)
_PLATFORM_NOTIFICATION_READ_ROUTE = re.compile(
    r"/api/v1/platform/notifications/[0-9a-fA-F-]{36}/read"
)
_PLATFORM_AI_PROVIDER_CONTROL_ROUTE = re.compile(
    r"/api/v1/ceo/ai-provider-controls/(openai|anthropic|gemini|xai)"
)
_PLATFORM_CONTRACT_ACTION_ROUTE = re.compile(
    r"/api/v1/contracts/[A-Za-z0-9_]+/(countersign|approve-legal-version)"
)


def is_platform_operator(user: object) -> bool:
    return getattr(user, "is_platform_admin", False) is True or getattr(user, "platform_role", None) in PLATFORM_ROLES


def require_business_identity(user: object) -> None:
    if is_platform_operator(user):
        raise HTTPException(403, "platform_business_access_forbidden")


def enforce_platform_route(user: object, method: str, path: str) -> None:
    normalized_path = path.rstrip("/")
    if not is_platform_operator(user):
        return
    if (method.upper(), normalized_path) in PLATFORM_HTTP_ROUTES:
        return
    if method.upper() == "PATCH" and _PLATFORM_CLASSIFICATION_ROUTE.fullmatch(normalized_path):
        return
    if method.upper() == "GET" and _PLATFORM_COMPANY_CONTRACTS_ROUTE.fullmatch(normalized_path):
        return
    if method.upper() == "GET" and _PLATFORM_COMPANY_CONTRACT_PDF_ROUTE.fullmatch(normalized_path):
        return
    if method.upper() == "POST" and _PLATFORM_NOTIFICATION_READ_ROUTE.fullmatch(normalized_path):
        return
    if method.upper() == "PUT" and _PLATFORM_AI_PROVIDER_CONTROL_ROUTE.fullmatch(normalized_path):
        return
    if method.upper() == "POST" and _PLATFORM_CONTRACT_ACTION_ROUTE.fullmatch(normalized_path):
        return
    raise HTTPException(403, "platform_business_access_forbidden")
