"""Server-side module entitlement guard shared by module routers."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from shared.ai_engine.contracts import TenantContext


def require_module(module_key: str) -> Callable[..., None]:
    """Reject the request with ``module_inactive`` unless the caller's company may use ``module_key``.

    The company comes from the authenticated identity, never from the request.
    """

    def guard(
        identity: CurrentIdentity = Depends(get_current_identity),
        db: Session = Depends(get_db),
    ) -> None:
        tenant = TenantContext(company_id=identity.user.company_id, user_id=identity.user.id)
        if not ModuleEntitlementService(db).can_use_module(tenant, module_key):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "module_inactive", "module": module_key},
            )

    guard.__name__ = f"require_{module_key}_module"
    return guard
