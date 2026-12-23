from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.ai.llm.health import get_provider_health_registry
from backend.app.ai.usage.policy import AIQuotaPolicy
from backend.app.ai.usage.service import AIUsageService
from backend.app.config.settings import Settings, get_settings
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, require_platform_admin
from backend.app.services.admin_service import AdminService
from backend.app.services.audit_log_service import AuditLogService
from backend.app.services.tenant_rls import apply_platform_rls
from shared.ai_engine.contracts import TenantContext


def enable_admin_rls_bypass(
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> CurrentIdentity:
    """Legacy dependency name; binds the restricted platform role, never bypass."""
    apply_platform_rls(db)
    return identity


def get_admin_tenant_context(
    company_id: UUID,
    identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> TenantContext:
    """Platform operators cannot enter a tenant, including via support grants."""
    raise HTTPException(403, "platform_business_access_forbidden")


def get_audit_log_service(db: Session = Depends(get_db)) -> AuditLogService:
    return AuditLogService(db)


def get_admin_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    audit_log: AuditLogService = Depends(get_audit_log_service),
) -> AdminService:
    return AdminService(db, AIUsageService(db, AIQuotaPolicy(settings),
        settings.avenqo_provider_cost_per_credit_usd,
        settings.ai_credit_reservation_ttl_minutes),
        get_provider_health_registry(), audit_log)
