"""Routes HTTP de crÃ©ation et de sÃ©curisation des comptes Avenqo."""

import secrets
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config.settings import get_settings
from backend.app.core.error_localization import catalog_message, localized_api_message
from backend.app.core.permission_grants import effective_permissions, encode_grants
from backend.app.core.tenant_permission_scope import TenantPermissionScopeRequired, target_permission_grants
from backend.app.core.platform_privacy import is_platform_operator, require_business_identity
from backend.app.core.rate_limit import rate_limit
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_account_notifier, get_auth_service, get_current_identity
from backend.app.models import AuditLogEntry, AuthSession, Company, CompanyMembership, User
from backend.app.models.base import CompanyStatus, OnboardingStatus, UserRole
from backend.app.core.locale_catalog import BY_BCP47, BY_LOCALE, resolve_locale
from backend.app.schemas.auth import (
    AuthResponse,
    CompanyResponse,
    CurrentAccountResponse,
    ForgotPasswordRequest,
    GeocodePreviewRequest,
    GeocodePreviewResponse,
    LoginRequest,
    MessageResponse,
    OrganizationMembershipResponse,
    DisplayCurrencyRequest,
    PreferredLanguageRequest,
    RefreshTokenRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SwitchTenantRequest,
    TokenRequest,
    UserResponse,
    VerifyEmailResponse,
)
from backend.app.services.auth_service import (
    AuthenticationError,
    AuthService,
    ConflictError,
    InvalidModuleSelection,
)
from backend.app.services.city_geocoding_service import CityGeocodingError, CityGeocodingService

router = APIRouter(prefix="/auth", tags=["authentication"])


def _user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        company_id=user.company_id,
        first_name=user.first_name,
        last_name=user.last_name,
        job_title=getattr(user, "job_title", "Owner"),
        email=user.email,
        role=user.role,
        permissions=effective_permissions(user),
        is_active=user.is_active,
        is_platform_admin=is_platform_operator(user),
        email_verified_at=user.email_verified_at,
    )


def _account_company(user: User) -> CompanyResponse:
    if is_platform_operator(user):
        return CompanyResponse(id=user.company_id, name="PMC Solutions AI Inc.",
            slug="platform-administration", subscription_plan="platform",
            onboarding_status="completed", billing_email="")
    return _company_response(user.company)


def _company_response(company: Company) -> CompanyResponse:
    onboarding_status = company.onboarding.status if company.onboarding else OnboardingStatus.PENDING
    draft = company.onboarding.draft_payload if company.onboarding and company.onboarding.draft_payload else {}
    return CompanyResponse(
        id=company.id,
        name=company.name,
        slug=company.slug,
        subscription_plan=company.subscription_plan,
        onboarding_status=onboarding_status.value,
        billing_email=company.billing_email,
        country=company.country,
        preferred_language=company.preferred_language,
        currency_code=getattr(company, "currency_code", None),
        display_currency=getattr(company, "display_currency", None),
        timezone=company.timezone,
        logo_url=draft.get("company_logo_url"),
        brand_color=draft.get("brand_color"),
    )


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    settings = get_settings()
    is_secure = settings.is_secure_cookie
    access_max_age = int(settings.auth_access_minutes * 60)
    refresh_max_age = int(settings.auth_refresh_days * 86400)

    # RFC 6749 §5.1 : interdire toute mise en cache intermédiaire ou navigateur des réponses contenant des jetons
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"

    # 1. Access token : HttpOnly, Secure en staging/prod HTTPS, SameSite=Lax, Path=/
    response.set_cookie(
        key="avenqo_access_token",
        value=access_token,
        max_age=access_max_age,
        httponly=True,
        secure=is_secure,
        samesite="lax",
        path="/",
    )

    # 2. Refresh token : HttpOnly, Secure en staging/prod HTTPS, SameSite=Strict, Path=/api/v1/auth
    response.set_cookie(
        key="avenqo_refresh_token",
        value=refresh_token,
        max_age=refresh_max_age,
        httponly=True,
        secure=is_secure,
        samesite="strict",
        path="/api/v1/auth",
    )

    # 3. Cookie CSRF pour validation double-submit
    csrf_token = secrets.token_urlsafe(32)
    response.set_cookie(
        key="avenqo_csrf",
        value=csrf_token,
        max_age=refresh_max_age,
        httponly=False,
        secure=is_secure,
        samesite="lax",
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key="avenqo_access_token", path="/")
    response.delete_cookie(key="avenqo_refresh_token", path="/api/v1/auth")
    response.delete_cookie(key="avenqo_refresh_token", path="/")
    response.delete_cookie(key="avenqo_csrf", path="/")


@router.post(
    "/geocode-preview",
    response_model=GeocodePreviewResponse,
    dependencies=[Depends(rate_limit("auth_geocode_preview", "rate_limit_auth_per_minute"))],
)
def geocode_preview(request: GeocodePreviewRequest) -> GeocodePreviewResponse:
    """Vérifie une localisation et détecte le fuseau horaire IANA pendant l'inscription."""
    settings = get_settings()
    try:
        coords = CityGeocodingService(settings).geocode(
            request.city,
            request.country,
            region=request.region,
            street=request.street,
            postal_code=request.postal_code,
        )
    except CityGeocodingError:
        return GeocodePreviewResponse(
            status="failed",
            city=request.city.strip(),
            country=request.country.strip(),
            region=(request.region or "").strip() or None,
        )
    return GeocodePreviewResponse(
        status="geocoded",
        city=coords.resolved_city or request.city.strip(),
        country=coords.resolved_country or request.country.strip(),
        region=coords.resolved_region or ((request.region or "").strip() or None),
        latitude=coords.latitude,
        longitude=coords.longitude,
        timezone=coords.timezone,
        source=coords.source,
        precision=coords.precision,
    )


@router.post(
    "/register",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth_register", "rate_limit_auth_per_minute", by_email=True))],
)
def register(
    http_request: Request,
    request: RegisterRequest,
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    """Crée atomiquement une organisation et son propriétaire."""

    # Phase 8.2: enforce 18+ default policy server-side (cannot be bypassed by direct API)
    from backend.app.services.age_eligibility_service import evaluate_age_from_birth_year, minor_exception_enabled
    is_adult = bool(request.is_adult_18_plus)
    if request.birth_year is not None:
        try:
            year_adult, _ = evaluate_age_from_birth_year(request.birth_year)
            is_adult = is_adult and year_adult
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    if not is_adult:
        detail = (
            "AGE_ELIGIBILITY_REQUIRED: L'accès standard est réservé aux personnes de 18 ans et plus. "
            + (
                "Veuillez soumettre une demande d'exception entrepreneur mineur."
                if minor_exception_enabled()
                else "Le parcours exceptionnel pour mineurs est désactivé en attente de validation juridique et fournisseurs IA."
            )
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)

    try:
        _, _, verification_email_sent = service.register(request)
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InvalidModuleSelection as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except CityGeocodingError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    message_key = "registerSuccess" if verification_email_sent else "emailDeliveryUnavailable"
    fallback_message = (
        "Compte créé. Vérifiez votre adresse email."
        if verification_email_sent
        else "La livraison des emails est temporairement indisponible. Contactez le support ou réessayez plus tard."
    )
    return MessageResponse(
        message=catalog_message(
            http_request.headers.get("accept-language"), "auth", message_key, fallback_message
        ),
        email_delivery_configured=verification_email_sent,
    )


@router.post("/verify-email", response_model=VerifyEmailResponse)
@router.post("/email/verify", response_model=VerifyEmailResponse)
def verify_email(
    request: TokenRequest,
    response: Response,
    http_request: Request,
    service: AuthService = Depends(get_auth_service),
    db: Session = Depends(get_db),
) -> VerifyEmailResponse:
    try:
        user = service.verify_email(request.token)
        result = service._create_auth_session(user)
        _set_auth_cookies(response, result.access_token, result.refresh_token)
        return VerifyEmailResponse(
            message=catalog_message(
                http_request.headers.get("accept-language"),
                "auth",
                "verifySuccess",
                "Adresse email vérifiée.",
            ),
            access_token=result.access_token,
            refresh_token=result.refresh_token,
            token_type="bearer",
            access_expires_at=result.access_expires_at,
            refresh_expires_at=result.refresh_expires_at,
            user=_user_response(result.user),
            company=_account_company(result.user),
            organizations=_get_user_organizations(db, result.user),
        )
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/resend-verification",
    response_model=MessageResponse,
    dependencies=[Depends(rate_limit("auth_email_resend", "rate_limit_auth_per_minute", by_email=True))],
)
@router.post(
    "/email/resend",
    response_model=MessageResponse,
    dependencies=[Depends(rate_limit("auth_email_resend", "rate_limit_auth_per_minute", by_email=True))],
)
def resend_verification(
    http_request: Request,
    request: ForgotPasswordRequest,
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    email_delivery_configured = service.resend_verification(str(request.email))
    accept_language = http_request.headers.get("accept-language")
    message_key = "verificationResent" if email_delivery_configured else "emailDeliveryUnavailable"
    fallback_message = (
        "Si le compte existe, un email de vérification a été envoyé."
        if email_delivery_configured
        else "La livraison des emails est temporairement indisponible. Contactez le support."
    )
    return MessageResponse(
        message=catalog_message(accept_language, "auth", message_key, fallback_message),
        email_delivery_configured=email_delivery_configured,
    )


class CorrectUnverifiedEmailRequest(BaseModel):
    current_email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    new_email: EmailStr


@router.post(
    "/correct-unverified-email",
    response_model=MessageResponse,
    dependencies=[Depends(rate_limit("auth_email_resend", "rate_limit_auth_per_minute", by_email=True))],
)
def correct_unverified_email(
    request: CorrectUnverifiedEmailRequest,
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    """Fix a typo in an unverified account email and immediately send a fresh verification link."""
    from backend.app.services.auth_service import ConflictError

    try:
        _user, sent = service.correct_unverified_email(
            str(request.current_email),
            request.password,
            str(request.new_email),
        )
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return MessageResponse(
        message=(
            "Adresse courriel mise à jour. Un nouveau lien de vérification a été envoyé."
            if sent
            else "Adresse courriel mise à jour, mais la livraison du lien est temporairement indisponible."
        ),
        email_delivery_configured=sent,
    )


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(rate_limit("auth_login", "rate_limit_auth_per_minute", by_email=True))],
)
def login(
    request: LoginRequest,
    response: Response,
    http_request: Request,
    service: AuthService = Depends(get_auth_service),
) -> AuthResponse:
    client_ip = http_request.client.host if http_request.client else None
    try:
        result = service.login(
            str(request.email),
            request.password,
            otp=request.otp,
            ip_address=client_ip,
            user_agent=http_request.headers.get("user-agent"),
        )
    except AuthenticationError as exc:
        if str(exc) == "mfa_required":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "mfa_required", "message": "Code d'authentification requis"},
            ) from exc
        from backend.app.security.crowdstrike_siem import SecurityEventType, get_crowdstrike_connector

        is_mfa_rejection = bool(request.otp) and "authentification" in str(exc).lower()
        get_crowdstrike_connector().emit_event(
            SecurityEventType.REPEATED_MFA_FAILURE
            if is_mfa_rejection
            else SecurityEventType.SUSPICIOUS_LOGIN_ATTEMPT,
            summary=(
                "Échec de validation MFA lors de la connexion."
                if is_mfa_rejection
                else "Tentative de connexion refusée ou compte temporairement verrouillé."
            ),
            severity="high" if is_mfa_rejection or "verrouillé" in str(exc).lower() else "medium",
            outcome="denied",
            ip_address=client_ip,
            details={"auth_stage": "mfa" if is_mfa_rejection else "credentials"},
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    _set_auth_cookies(response, result.access_token, result.refresh_token)
    return AuthResponse(
        access_token=result.access_token,
        refresh_token=result.refresh_token,
        access_expires_at=result.access_expires_at,
        refresh_expires_at=result.refresh_expires_at,
        user=_user_response(result.user),
        company=_account_company(result.user),
    )


@router.post("/refresh", response_model=AuthResponse)
def refresh(
    http_request: Request,
    response: Response,
    payload: RefreshTokenRequest | None = None,
    service: AuthService = Depends(get_auth_service),
) -> AuthResponse:
    refresh_token = (
        payload.refresh_token
        if payload and payload.refresh_token
        else http_request.cookies.get("avenqo_refresh_token")
    )
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token requis")
    try:
        result = service.refresh(refresh_token)
    except AuthenticationError as exc:
        _clear_auth_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    _set_auth_cookies(response, result.access_token, result.refresh_token)
    return AuthResponse(
        access_token=result.access_token,
        refresh_token=result.refresh_token,
        access_expires_at=result.access_expires_at,
        refresh_expires_at=result.refresh_expires_at,
        user=_user_response(result.user),
        company=_account_company(result.user),
    )


def _get_user_organizations(db: Session, user: User) -> list[OrganizationMembershipResponse]:
    if is_platform_operator(user):
        return []
    """Liste uniquement les entreprises liées par une adhésion explicite."""
    memberships_dict: dict[UUID, OrganizationMembershipResponse] = {}
    if user.company and user.company.status == CompanyStatus.ACTIVE:
        role_str = user.role.value if hasattr(user.role, "value") else str(user.role)
        memberships_dict[user.company.id] = OrganizationMembershipResponse(
            id=user.company.id,
            name=user.company.name,
            slug=user.company.slug,
            subscription_plan=user.company.subscription_plan,
            role=role_str,
            is_active=True,
            is_current=True,
        )

    extra_memberships = db.scalars(
        select(CompanyMembership)
        .where(
            CompanyMembership.user_id == user.id,
            CompanyMembership.is_active == True,
            CompanyMembership.is_external_accountant.is_(False),
        )
    ).all()

    for m in extra_memberships:
        comp = db.get(Company, m.company_id)
        if comp and comp.status == CompanyStatus.ACTIVE:
            is_cur = (comp.id == user.company_id)
            m_role_str = m.role.value if hasattr(m.role, "value") else str(m.role)
            memberships_dict[comp.id] = OrganizationMembershipResponse(
                id=comp.id,
                name=comp.name,
                slug=comp.slug,
                subscription_plan=comp.subscription_plan,
                role=m_role_str,
                is_active=m.is_active,
                is_current=is_cur,
            )

    return list(memberships_dict.values())


@router.patch("/preferred-language", response_model=CompanyResponse)
def update_preferred_language(
    request: PreferredLanguageRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> CompanyResponse:
    normalized = request.preferred_language.strip().casefold().replace("_", "-")
    if normalized not in BY_LOCALE and normalized not in BY_BCP47:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="unsupported_locale")
    company = identity.user.company
    company.preferred_language = resolve_locale(request.preferred_language)
    db.commit()
    db.refresh(company)
    return _company_response(company)


@router.patch("/display-currency", response_model=CompanyResponse)
def update_display_currency(
    request: DisplayCurrencyRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> CompanyResponse:
    permissions = set(effective_permissions(identity.user))
    if "company:manage" not in permissions and "billing:manage" not in permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    from backend.app.services.fx_rates import SUPPORTED

    raw = (request.display_currency or "").strip().upper()
    if raw and raw not in SUPPORTED:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Devise non convertible")
    company = identity.user.company
    company.display_currency = raw or None
    db.commit()
    db.refresh(company)
    return _company_response(company)


@router.get("/me", response_model=CurrentAccountResponse)
def me(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> CurrentAccountResponse:
    if is_platform_operator(identity.user):
        return CurrentAccountResponse(
            user=_user_response(identity.user),
            company=_account_company(identity.user),
            organizations=[],
        )
    orgs = _get_user_organizations(db, identity.user)
    return CurrentAccountResponse(
        user=_user_response(identity.user),
        company=_company_response(identity.user.company),
        organizations=orgs,
    )


@router.get("/organizations", response_model=list[OrganizationMembershipResponse])
def get_organizations(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> list[OrganizationMembershipResponse]:
    return _get_user_organizations(db, identity.user)


@router.post("/switch-tenant", response_model=AuthResponse)
def switch_tenant(
    request_data: SwitchTenantRequest,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> AuthResponse:
    require_business_identity(identity.user)
    target_company = db.get(Company, request_data.company_id)
    if not target_company:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organisation introuvable",
        )

    membership = db.scalar(select(CompanyMembership).where(
        CompanyMembership.user_id == identity.user.id,
        CompanyMembership.company_id == target_company.id,
        CompanyMembership.is_active.is_(True),
    ))
    if membership is not None and membership.is_external_accountant:
        raise HTTPException(403, "external_accountant_portal_required")
    # Membership first: a non-member must not learn the status of a foreign company.
    if target_company.id != identity.company_id and membership is None:
        from backend.app.security.crowdstrike_siem import SecurityEventType, get_crowdstrike_connector

        get_crowdstrike_connector().emit_event(
            SecurityEventType.CROSS_TENANT_ACCESS_ATTEMPT,
            summary="Tentative de bascule vers une organisation étrangère sans adhésion active.",
            severity="critical",
            outcome="blocked",
            company_id=identity.company_id,
            actor_id=identity.user.id,
            details={"target_company_id": str(target_company.id)},
        )
        raise HTTPException(403, "Accès non autorisé à cette organisation")

    if target_company.status != CompanyStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Organisation inactive",
        )

    # Serialize workspace changes for the same account. A request authenticated
    # before a concurrent switch must not mint a session in the new workspace.
    source_company_id = identity.company_id
    locked_user = db.scalar(select(User).where(User.id == identity.user.id).with_for_update()
                            .execution_options(populate_existing=True))
    if locked_user is None or locked_user.company_id != source_company_id:
        raise HTTPException(409, "workspace_session_changed")
    if identity.auth_session is not None:
        db.refresh(identity.auth_session)
        if identity.auth_session.revoked_at is not None:
            raise HTTPException(409, "workspace_session_changed")
    # Re-read target after taking the same account lock used by grant changes.
    membership = db.scalar(select(CompanyMembership).where(
        CompanyMembership.user_id == locked_user.id,
        CompanyMembership.company_id == target_company.id,
        CompanyMembership.is_active.is_(True),
    ).execution_options(populate_existing=True))

    source_membership = db.scalar(select(CompanyMembership).where(
        CompanyMembership.user_id == identity.user.id,
        CompanyMembership.company_id == source_company_id,
    ))
    if membership is not None and membership.is_external_accountant:
        raise HTTPException(403, "external_accountant_portal_required")
    if source_membership is not None and not source_membership.is_active:
        raise HTTPException(403, "membership_inactive")
    if target_company.id != source_company_id:
        if membership is None:  # invariant checked above
            raise HTTPException(403, "membership_inactive")
        try:
            target_grants = target_permission_grants(locked_user.permission_grants,
                initialized=membership.permission_scope_initialized, target_grants=membership.permission_grants)
        except TenantPermissionScopeRequired as exc:
            raise HTTPException(409, detail={"code": "tenant_specific_permissions_required"}) from exc
        if source_membership is None:
            source_membership = CompanyMembership(user_id=locked_user.id, company_id=source_company_id,
                                                  role=locked_user.role, is_active=True)
            db.add(source_membership)
        source_membership.permission_grants = locked_user.permission_grants
        source_membership.permission_scope_initialized = True
        membership.permission_grants = target_grants
        membership.permission_scope_initialized = True
        locked_user.role = membership.role
        locked_user.permission_grants = target_grants
    now = datetime.now(timezone.utc)
    for session in db.scalars(select(AuthSession).where(AuthSession.user_id == identity.user.id,
                                                       AuthSession.revoked_at.is_(None))):
        session.revoked_at = now
    identity.user.company_id = target_company.id
    db.add(AuditLogEntry(actor_user_id=identity.user.id, company_id=target_company.id,
                        action="tenant_switched", target_type="company", target_id=str(target_company.id),
                        safe_metadata={"source_tenant": str(source_company_id)}))
    result = service.create_auth_session(identity.user)
    db.refresh(identity.user)
    _set_auth_cookies(response, result.access_token, result.refresh_token)
    return AuthResponse(
        access_token=result.access_token,
        refresh_token=result.refresh_token,
        access_expires_at=result.access_expires_at,
        refresh_expires_at=result.refresh_expires_at,
        user=_user_response(identity.user),
        company=_company_response(target_company),
        organizations=_get_user_organizations(db, identity.user),
    )


class MembershipPermissionsRequest(BaseModel):
    permissions: list[str] = Field(max_length=100)


@router.put("/organizations/{company_id}/memberships/{user_id}/permissions")
def configure_membership_permissions(
    company_id: UUID,
    user_id: UUID,
    payload: MembershipPermissionsRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict:
    """Explicitly authorize individualized rights in an existing affiliation.

    This does not create a membership, promote its role, or grant CPA status.
    Only the tenant owner can configure an already-authorized member.
    """
    require_business_identity(identity.user)
    if company_id != identity.company_id:
        raise HTTPException(404, "membership_not_found")
    owner = identity.user
    allowed = set(effective_permissions(owner))
    if owner.role != UserRole.OWNER or "users:manage" not in allowed or owner.id == user_id:
        raise HTTPException(403, "membership_permission_management_forbidden")
    member = db.scalar(select(CompanyMembership).where(
        CompanyMembership.company_id == company_id, CompanyMembership.user_id == user_id,
        CompanyMembership.is_active.is_(True),
    ))
    if member is None:
        raise HTTPException(404, "membership_not_found")
    user = db.scalar(select(User).where(User.id == user_id).with_for_update()
                     .execution_options(populate_existing=True))
    if user is None or not user.is_active or is_platform_operator(user):
        raise HTTPException(403, "membership_permission_management_forbidden")
    db.refresh(member)
    if not member.is_active or member.role == UserRole.OWNER or member.is_external_accountant:
        raise HTTPException(403, "membership_permission_management_forbidden")
    requested = tuple(dict.fromkeys(payload.permissions))
    if not set(requested).issubset(allowed) or set(requested) & {"company:manage", "billing:manage"}:
        raise HTTPException(403, "permission_grant_not_authorized")
    encoded = encode_grants(requested)
    member.permission_grants = encoded
    member.permission_scope_initialized = True
    if user.company_id == company_id:
        user.permission_grants = encoded
        now = datetime.now(timezone.utc)
        for auth_session in db.scalars(select(AuthSession).where(
            AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None),
        )):
            auth_session.revoked_at = now
    db.add(AuditLogEntry(actor_user_id=owner.id, company_id=company_id,
                        action="membership_permissions_configured", target_type="company_membership",
                        target_id=str(member.id), safe_metadata={"permission_count": len(requested)}))
    db.commit()
    from backend.app.core.cache import tenant_cache
    tenant_cache.invalidate_tenant(company_id)
    return {"company_id": str(company_id), "user_id": str(user_id), "permissions": list(requested)}


@router.post("/logout", response_model=MessageResponse)
def logout(
    http_request: Request,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    service.logout(identity.raw_token)
    _clear_auth_cookies(response)
    return MessageResponse(
        message=localized_api_message(
            http_request.headers.get("accept-language"), "logout_success"
        )
    )


@router.post(
    "/password/forgot",
    response_model=MessageResponse,
    dependencies=[Depends(rate_limit("auth_password_forgot", "rate_limit_auth_per_minute", by_email=True))],
)
def forgot_password(
    http_request: Request,
    request: ForgotPasswordRequest,
    service: AuthService = Depends(get_auth_service),
    notifier=Depends(get_account_notifier),
) -> MessageResponse:
    service.forgot_password(str(request.email))
    return MessageResponse(
        message=catalog_message(
            http_request.headers.get("accept-language"),
            "auth",
            "forgotSuccess",
            "Si le compte existe, un email a été envoyé.",
        ),
        email_delivery_configured=bool(getattr(notifier, "email_delivery_configured", False)),
    )


@router.post(
    "/password/reset",
    response_model=MessageResponse,
    dependencies=[Depends(rate_limit("auth_password_reset", "rate_limit_auth_per_minute"))],
)
def reset_password(
    http_request: Request,
    request: ResetPasswordRequest,
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    try:
        service.reset_password(request.token, request.new_password)
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return MessageResponse(
        message=catalog_message(
            http_request.headers.get("accept-language"),
            "auth",
            "resetSuccess",
            "Mot de passe modifié. Reconnectez-vous.",
        )
    )


@router.get("/eligibility/policy")
def get_age_eligibility_policy() -> dict[str, object]:
    """Return the active 18+ default access policy and minor-exception flag."""
    from backend.app.services.age_eligibility_service import (
        MINOR_RESTRICTED_MODULES,
        minor_exception_enabled,
    )

    return {
        "minimum_standard_age": 18,
        "minor_exception_enabled": minor_exception_enabled(),
        "minor_ai_access_permitted": False,
        "minor_restricted_modules": list(MINOR_RESTRICTED_MODULES),
    }


@router.post("/eligibility/minor-application", status_code=status.HTTP_201_CREATED)
def submit_minor_eligibility_application(
    payload: dict[str, object],
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Submit a minor entrepreneur exception application (feature-flagged OFF by default)."""
    from backend.app.services.age_eligibility_service import AgeEligibilityService

    try:
        return AgeEligibilityService(db).submit_minor_application(
            applicant_email=str(payload.get("email") or ""),
            country_code=str(payload.get("country_code") or "CA"),
            birth_year=int(str(payload.get("birth_year") or 0)),
            business_registry_ref=str(payload.get("business_registry_ref") or ""),
            guardian_name=str(payload.get("guardian_name") or "") or None,
            guardian_email=str(payload.get("guardian_email") or "") or None,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

