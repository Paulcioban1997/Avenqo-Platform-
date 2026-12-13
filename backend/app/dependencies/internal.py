"""Service-to-service authentication for `/internal/*` routes."""

from __future__ import annotations

import secrets
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.config.settings import get_settings
from backend.app.core.request_context import request_id_var
from backend.app.core.tenant_execution import TenantExecutionContext, bind_tenant_execution
from backend.app.database import get_db
from backend.app.models import Company
from backend.app.services.scheduler_http import is_disabled_marker
from backend.app.services.tenant_rls import apply_tenant_rls
from shared.ai_engine.contracts import TenantContext


def require_internal_service_token(x_avenqo_scheduler_token: str = Header(default="")) -> None:
    """User JWTs are never accepted here: only the infrastructure scheduler token.

    The ``DISABLED_BY_AUDIT`` / ``disabled`` cron sentinels are never a valid API token: configured
    as the API token they would become a public, well-known secret, so the route is treated as
    unconfigured (503) instead.
    """

    configured_token = (get_settings().connector_ai_scheduler_token or "").strip()
    if not configured_token or is_disabled_marker(configured_token):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Internal scheduler is not configured",
        )
    # Bytes on both sides: a non-ASCII header must be a 401, never a TypeError/500.
    if not secrets.compare_digest(
        x_avenqo_scheduler_token.encode("utf-8", errors="replace"),
        configured_token.encode("utf-8", errors="replace"),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid scheduler credentials",
        )


def get_internal_service_tenant(
    x_avenqo_tenant_id: UUID = Header(...),
    _: None = Depends(require_internal_service_token),
    db: Session = Depends(get_db),
) -> TenantContext:
    if db.get(Company, x_avenqo_tenant_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    apply_tenant_rls(db, x_avenqo_tenant_id, bypass=False)
    tenant = TenantContext(company_id=x_avenqo_tenant_id)
    bind_tenant_execution(
        TenantExecutionContext(
            tenant=tenant,
            user_id=x_avenqo_tenant_id,
            permissions=frozenset(),
            request_id=request_id_var.get() or "",
            rls_bound=True,
            source="internal_scheduler",
        )
    )
    return tenant
