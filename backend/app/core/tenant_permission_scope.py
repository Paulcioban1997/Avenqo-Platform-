"""Choose only rights proven for the destination company."""
from __future__ import annotations

import json


class TenantPermissionScopeRequired(ValueError):
    pass


def target_permission_grants(source_grants: str | None, *, initialized: bool,
                             target_grants: str | None) -> str | None:
    """A stored empty grant list is intentional; None means role-based rights.

    An uninitialized legacy affiliation can only retain its role-only access
    when the current account also has no personalized policy. Otherwise a
    target owner must explicitly authorize the new scope first.
    """
    if not initialized:
        if source_grants is None and target_grants is None:
            return None
        raise TenantPermissionScopeRequired('tenant_specific_permissions_required')
    if target_grants is not None:
        try:
            value = json.loads(target_grants)
        except (TypeError, ValueError) as exc:
            raise TenantPermissionScopeRequired('tenant_specific_permissions_required') from exc
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            raise TenantPermissionScopeRequired('tenant_specific_permissions_required')
    return target_grants
