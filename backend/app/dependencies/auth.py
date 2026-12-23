"""Dépendances FastAPI établissant une identité multi-tenant de confiance."""

import hmac
import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.core.platform_privacy import enforce_platform_route, is_platform_operator, require_business_identity
from backend.app.core.request_context import request_id_var
from backend.app.core.tenant_execution import TenantExecutionContext, bind_tenant_execution
from backend.app.config.settings import get_settings
from backend.app.database import get_db
from backend.app.models import AuthSession, User
from backend.app.services.account_notifications import (
    AccountNotifier,
    HTTPSAccountNotifier,
    LoggingAccountNotifier,
    SMTPAccountNotifier,
    SandboxCaptureAccountNotifier,
    get_sandbox_capture_notifier,
)
from backend.app.services.auth_service import AuthenticationError, AuthService
from backend.app.services.tenant_rls import apply_tenant_rls
from backend.app.services.tenant_rls import apply_platform_rls
from shared.ai_engine.contracts import TenantContext

_bearer = HTTPBearer(auto_error=False)
logger = logging.getLogger("avenqo.auth")


@dataclass(frozen=True, slots=True)
class CurrentIdentity:
    """Identité vérifiée utilisée par les routes protégées."""

    auth_session: AuthSession | None
    user: User
    raw_token: str

    @property
    def user_id(self) -> UUID:
        return self.user.id

    @property
    def company_id(self) -> UUID:
        return self.user.company_id


def get_account_notifier() -> AccountNotifier:
    settings = get_settings()
    env = settings.environment.lower()
    if env in {"production", "prod"}:
        if settings.email_provider == "sandbox_capture" or settings.sandbox_email_capture_enabled:
            raise RuntimeError("CRITICAL SECURITY ERROR: Sandbox email capture is strictly prohibited in Production.")
        if settings.email_provider == "https_api" and settings.email_delivery_configured:
            return HTTPSAccountNotifier(settings)
        if settings.email_delivery_configured:
            return SMTPAccountNotifier(settings)
        return LoggingAccountNotifier()

    if settings.email_provider == "sandbox_capture":
        return get_sandbox_capture_notifier(settings)
    if env in {"sandbox", "staging"}:
        if settings.sandbox_email_capture_enabled or not settings.is_external_email_allowed:
            if settings.sandbox_email_capture_enabled or settings.email_provider == "https_api" or settings.email_delivery_configured:
                return get_sandbox_capture_notifier(settings)
            return LoggingAccountNotifier()
    if settings.email_provider == "https_api" and settings.email_delivery_configured:
        return HTTPSAccountNotifier(settings)
    if settings.email_delivery_configured:
        return SMTPAccountNotifier(settings)
    return LoggingAccountNotifier()


def get_auth_service(
    db: Session = Depends(get_db),
    notifier: AccountNotifier = Depends(get_account_notifier),
) -> AuthService:
    return AuthService(db, notifier)


def _verify_csrf(request: Request) -> None:
    """Valide les requêtes mutables authentifiées par cookie.

    Accepte :
    1. Sec-Fetch-Site: 'same-origin', 'same-site', ou 'none'
    2. Double-submit cookie : cookie 'avenqo_csrf' == header 'x-csrf-token'
    3. Header custom 'x-requested-with' ou 'x-avenqo-client'
    """
    sec_fetch_site = request.headers.get("sec-fetch-site")
    if sec_fetch_site in ("same-origin", "same-site", "none"):
        return

    csrf_cookie = request.cookies.get("avenqo_csrf")
    csrf_header = request.headers.get("x-csrf-token") or request.headers.get("x-xsrf-token")
    if csrf_cookie and csrf_header and hmac.compare_digest(csrf_cookie, csrf_header):
        return

    x_requested_with = request.headers.get("x-requested-with")
    if x_requested_with and x_requested_with.lower() in ("xmlhttprequest", "avenqo-web", "avenqo-flutter"):
        return

    if request.headers.get("x-avenqo-client"):
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Protection CSRF : requête refusée",
    )


def get_current_identity(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    service: AuthService = Depends(get_auth_service),
    db: Session = Depends(get_db),
) -> CurrentIdentity:
    """Transforme le Bearer token ou le cookie HttpOnly en utilisateur et tenant vérifiés."""

    token: str | None = None
    is_cookie_auth = False

    if "avenqo_access_token" in request.cookies:
        token = request.cookies["avenqo_access_token"]
        # Explicit possession of the canonical token supports API clients that
        # also retain cookies. A different/stale bearer never selects a tenant
        # or exempts cookie authentication from CSRF checks.
        is_cookie_auth = not (
            credentials is not None
            and credentials.scheme.lower() == "bearer"
            and hmac.compare_digest(credentials.credentials, token)
            and request.headers.get("sec-fetch-site") is None
        )
    elif credentials is not None and credentials.scheme.lower() == "bearer":
        token = credentials.credentials

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentification requise",
        )

    if is_cookie_auth and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        _verify_csrf(request)

    try:
        auth_session, user = service.authenticate(token)
    except AuthenticationError as exc:
        logger.warning("auth_identity_rejected request_id=%s path=%s category=session_expired", request_id_var.get(), request.url.path)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    if request.url.path.endswith("/auth/me"):
        logger.info("auth_identity_resolved request_id=%s user_id=%s tenant_id=%s", request_id_var.get(), user.id, user.company_id)
    enforce_platform_route(user, request.method, request.url.path)
    if is_platform_operator(user) and request.url.path.rstrip("/") != "/api/v1/auth/logout":
        apply_platform_rls(db, user.id)
    elif not is_platform_operator(user):
        apply_tenant_rls(db, user.company_id, bypass=False)
    bind_tenant_execution(
        TenantExecutionContext(
            tenant=TenantContext(company_id=user.company_id, user_id=user.id),
            user_id=user.id,
            permissions=frozenset(effective_permissions(user)),
            request_id=request_id_var.get() or "",
            rls_bound=True,
            source="session",
        )
    )
    return CurrentIdentity(auth_session, user, token)


def get_tenant_context(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> TenantContext:
    """Construit le contexte AI Engine depuis l'identité authentifiée."""

    require_business_identity(identity.user)
    apply_tenant_rls(db, identity.user.company_id, bypass=False)
    return TenantContext(company_id=identity.user.company_id, user_id=identity.user.id)


def require_permission(permission: str) -> Callable[..., CurrentIdentity]:
    """Construit une dépendance refusant les rôles sans la permission demandée."""

    def dependency(
        identity: CurrentIdentity = Depends(get_current_identity),
    ) -> CurrentIdentity:
        if permission not in effective_permissions(identity.user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permission insuffisante",
            )
        return identity

    return dependency


def require_platform_admin(
    identity: CurrentIdentity = Depends(get_current_identity),
) -> CurrentIdentity:
    """Réserve l'accès aux comptes explicitement marqués `is_platform_admin`.

    Indépendant du rôle tenant (owner/admin/...) : un propriétaire ou
    administrateur d'entreprise n'obtient jamais automatiquement l'accès
    plateforme Avenqo.
    """

    if not is_platform_operator(identity.user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès réservé aux administrateurs Avenqo",
        )
    return identity


def require_platform_role(*allowed_roles: str):
    """Contrôle d'accès à moindre privilège pour les rôles plateforme Avenqo (CEO Command Center).

    Rôles supportés :
    - PLATFORM_SUPER_ADMIN : accès complet à tous les modules et actions sensibles (contreseing, configuration)
    - PLATFORM_LEGAL_REVIEWER : approbation de versions contractuelles avant signature client (pas de contresignature)
    - PLATFORM_FINANCE : vue d'ensemble, entreprises, revenus/Stripe, métriques IA, contrats (lecture)
    - PLATFORM_SUPPORT_READONLY : vue d'ensemble, entreprises (lecture), connecteurs, santé, messages support
    - PLATFORM_SECURITY_AUDITOR : sécurité, logs d'audit, connecteurs, santé, statut de configuration
    """
    def dependency(
        identity: CurrentIdentity = Depends(get_current_identity),
    ) -> CurrentIdentity:
        if not identity.user.is_platform_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Accès réservé aux administrateurs de la plateforme Avenqo",
            )
        # A legacy platform-admin flag does not imply executive privileges.
        # The role must be assigned explicitly by a trusted operator.
        current_role = identity.user.platform_role
        if current_role not in {
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_LEGAL_REVIEWER",
            "PLATFORM_FINANCE",
            "PLATFORM_SUPPORT_READONLY",
            "PLATFORM_SECURITY_AUDITOR",
        }:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Rôle plateforme explicite requis",
            )
        if allowed_roles and current_role not in allowed_roles and current_role != "PLATFORM_SUPER_ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Privilège plateforme insuffisant ({current_role}). Nécessite : {', '.join(allowed_roles)}",
            )
        return identity

    return dependency
