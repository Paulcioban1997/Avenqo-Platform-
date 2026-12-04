"""Platform operators administer the SaaS, never a customer's workspace.

The allowlist is deliberately exact. New routes require a privacy review before
they can be used by a platform identity, regardless of tenant memberships.
"""
from __future__ import annotations

from fastapi import HTTPException


PLATFORM_ROLES = frozenset({
    "PLATFORM_SUPER_ADMIN", "PLATFORM_FINANCE", "PLATFORM_SUPPORT_READONLY",
    "PLATFORM_SECURITY_AUDITOR", "PLATFORM_LEGAL_REVIEWER",
})
PLATFORM_HTTP_ROUTES = frozenset({
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/platform/overview"),
    ("GET", "/api/v1/admin/security/posture"),
    ("GET", "/api/v1/admin/security/events"),
    ("POST", "/api/v1/admin/security/crowdstrike/test-connection"),
})


def is_platform_operator(user: object) -> bool:
    return getattr(user, "is_platform_admin", False) is True or getattr(user, "platform_role", None) in PLATFORM_ROLES


def require_business_identity(user: object) -> None:
    if is_platform_operator(user):
        raise HTTPException(403, "platform_business_access_forbidden")


def enforce_platform_route(user: object, method: str, path: str) -> None:
    if is_platform_operator(user) and (method.upper(), path.rstrip("/")) not in PLATFORM_HTTP_ROUTES:
        raise HTTPException(403, "platform_business_access_forbidden")
