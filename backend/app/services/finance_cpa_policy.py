"""Fail-closed policy for future explicit, read-only accountant mandates.

This policy does not grant access by itself. The authenticated tenant switch,
request identity, session revocation and owner/invite lifecycle must enforce it
before a professional portal can be exposed. No professional credential is
asserted by a mandate, and no accounting posting or payment is permitted.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID


CPA_READ_PERMISSIONS = frozenset({"accounting:read", "tax:read"})
MAX_MANDATE_DURATION = timedelta(days=365)


@dataclass(frozen=True)
class AccountantMandate:
    company_id: UUID
    user_id: UUID
    owner_id: UUID
    starts_at: datetime
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    permissions: frozenset[str]


def _is_aware(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() is not None


def validate_mandate_terms(mandate: AccountantMandate) -> None:
    if mandate.user_id == mandate.owner_id:
        raise ValueError("mandate_self_grant_forbidden")
    dates = [mandate.starts_at, mandate.expires_at]
    if mandate.accepted_at is not None:
        dates.append(mandate.accepted_at)
    if mandate.revoked_at is not None:
        dates.append(mandate.revoked_at)
    if not all(_is_aware(value) for value in dates):
        raise ValueError("mandate_utc_instant_required")
    if not timedelta(0) < mandate.expires_at - mandate.starts_at <= MAX_MANDATE_DURATION:
        raise ValueError("mandate_duration_invalid")
    if "accounting:read" not in mandate.permissions or not mandate.permissions <= CPA_READ_PERMISSIONS:
        raise ValueError("mandate_permission_forbidden")
    if mandate.accepted_at is not None and not mandate.starts_at <= mandate.accepted_at < mandate.expires_at:
        raise ValueError("mandate_acceptance_invalid")


def mandate_permissions(mandate: AccountantMandate, *, actor_id: UUID, company_id: UUID,
                        now: datetime, membership_active: bool, user_active: bool,
                        is_platform_operator: bool) -> frozenset[str]:
    """Returns only bounded permissions; malformed or inactive grants give none."""
    try:
        validate_mandate_terms(mandate)
        if (not _is_aware(now) or actor_id != mandate.user_id or company_id != mandate.company_id
                or not membership_active or not user_active or is_platform_operator
                or mandate.accepted_at is None or mandate.revoked_at is not None
                or not mandate.accepted_at <= now < mandate.expires_at):
            return frozenset()
    except (TypeError, ValueError, OverflowError):
        return frozenset()
    return mandate.permissions
