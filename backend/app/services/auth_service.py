"""Cas d'usage d'authentification et d'inscription multi-tenant."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import re
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.app.config.settings import get_settings
from backend.app.core.platform_privacy import is_platform_operator
from backend.app.core.security import (
    create_access_token,
    decode_access_token,
    generate_token,
    hash_password,
    hash_token,
    verify_password,
)
from backend.app.services.tenant_rls import apply_tenant_rls
from backend.app.models import (
    AccountToken,
    AccountTokenPurpose,
    AuthSession,
    BillingAccount,
    Company,
    CompanyMembership,
    CompanyOnboarding,
    CompanyStatus,
    OnboardingStatus,
    User,
    UserRole,
)
from backend.app.schemas.auth import RegisterRequest
from backend.app.services.account_notifications import AccountNotifier
from backend.app.services.city_geocoding_service import CityGeocodingError, CityGeocodingService
from backend.app.services.onboarding_service import OnboardingService
from payments.plans import plan_for_account
from payments.master_catalog import CATALOG_VERSION
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)


class AuthenticationError(ValueError):
    """Erreur volontairement générique pour ne pas révéler les comptes."""


class ConflictError(ValueError):
    """Une ressource unique existe déjà."""


class InvalidModuleSelection(ValueError):
    """La sélection contient un module non autorisé par l'offre."""


@dataclass(frozen=True, slots=True)
class AuthResult:
    access_token: str
    refresh_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime
    user: User


class AuthService:
    """Crée les tenants, employés, sessions et jetons temporaires."""

    def __init__(self, session: Session, notifier: AccountNotifier) -> None:
        self._session = session
        self._notifier = notifier

    def register(self, request: RegisterRequest) -> tuple[Company, User, bool]:
        email = str(request.email).strip().lower()
        company_email = str(request.company_email).strip().lower()
        settings = get_settings()
        schedule = CATALOG_VERSION if settings.stripe_master_plan_prices else "current"
        plan = plan_for_account(request.plan_code, schedule)
        selected_billing_currency: str | None = None
        if request.billing_country is not None:
            from payments.master_local_catalog import billing_country, country_matches, local_tariff
            country, selected_billing_currency = billing_country(request.billing_country)
            if schedule != CATALOG_VERSION or not country_matches(country, request.country):
                raise ValueError("Billing country must match the company country and Master catalog")
            if request.currency_code and request.currency_code.upper() != selected_billing_currency:
                raise ValueError("Requested currency does not match billing country")
            if selected_billing_currency != "CAD":
                local_tariff(settings.stripe_master_local_plan_prices, selected_billing_currency, plan.code.value,
                             "year" if request.billing_cycle == "annual" else "month")
        selected_modules = set(request.selected_modules)
        from modules.registry import BUSINESS_MODULES_BY_KEY
        if not plan.allows_selection(selected_modules) or any(
            key not in BUSINESS_MODULES_BY_KEY or not BUSINESS_MODULES_BY_KEY[key].is_available
            for key in selected_modules
        ):
            raise InvalidModuleSelection(
                "La sélection de modules dépasse la limite de cette offre"
            )
        if self._session.scalar(select(User).where(User.email == email)):
            raise ConflictError("Un compte utilise déjà cet email")
        if self._session.scalar(select(Company).where(Company.email == company_email)):
            raise ConflictError("Une entreprise utilise déjà cet email")

        from backend.app.core.locale_catalog import currency_for_country

        card_first = getattr(settings, "sandbox_card_first_signup_enabled", False) and not plan.requires_sales_contact
        if card_first and (not request.trial_terms_accepted or "trial_terms_accepted" not in request.model_fields_set):
            raise ValueError("Explicit acceptance of the free trial terms is required")
        coordinates = None
        if settings.city_geocoding_enabled:
            coordinates = CityGeocodingService(settings).geocode(
                request.city or "",
                request.country,
                region=request.province_state,
                street=request.address_street,
                postal_code=request.postal_code,
            )

        requested_tz = (request.timezone or "").strip()
        resolved_tz = (
            coordinates.timezone
            if coordinates and coordinates.timezone and (not requested_tz or requested_tz == "America/Toronto")
            else (requested_tz or "America/Toronto")
        )

        company = Company(
            name=request.company_name.strip(),
            slug=self._unique_slug(request.company_name),
            email=company_email,
            billing_email=str(request.billing_email or request.company_email).strip().lower(),
            country=request.country.strip(),
            city=request.city.strip() if request.city else None,
            latitude=coordinates.latitude if coordinates else None,
            longitude=coordinates.longitude if coordinates else None,
            geocoding_source=coordinates.source if coordinates else None,
            location_precision=coordinates.precision if coordinates else None,
            timezone=resolved_tz,
            industry=request.industry.strip(),
            website=request.website.strip() if request.website else None,
            public_description=request.public_description.strip() if request.public_description else None,
            business_description=request.business_description.strip() if request.business_description else None,
            platform_globe_visible=coordinates is not None,
            region=request.region.strip(),
            company_size=request.company_size.strip(),
            preferred_language=request.preferred_language.strip(),
            # Devise : valeur explicite si fournie, sinon default du PAYS (jamais
            # déduit de la langue), fallback technique USD si pays inconnu.
            currency_code=selected_billing_currency or (request.currency_code or "").strip().upper()
            or currency_for_country(request.country),
            subscription_plan=request.plan_code,
            status=CompanyStatus.ACTIVE,
            ai_analysis_mode="classic",
        )
        user = User(
            company=company,
            first_name=request.first_name.strip(),
            last_name=request.last_name.strip(),
            job_title=request.job_title.strip(),
            phone=request.phone.strip() if request.phone else None,
            email=email,
            password_hash=hash_password(request.password),
            role=UserRole.OWNER,
            is_active=True,
            email_verified_at=None,
        )
        self._session.add_all((company, user))
        self._session.flush()
        apply_tenant_rls(self._session, company.id)
        membership = CompanyMembership(
            user_id=user.id,
            company_id=company.id,
            role=UserRole.OWNER,
            is_active=True,
        )
        self._session.add(membership)
        self._session.flush()
        from backend.app.services.tenant_locale_service import create_profile_for_new_company

        create_profile_for_new_company(self._session, company)
        from backend.app.services.company_sector_profile import declare_company_sectors
        from shared.company_sectors import resolve_company_sector_code

        sector_code = request.sector_code
        if not sector_code:
            resolved, method = resolve_company_sector_code(request.industry)
            if method != "fallback":
                sector_code = resolved
        if request.subsector_code:
            from shared.company_subsectors import is_company_subsector_code

            if not sector_code or not is_company_subsector_code(request.subsector_code, sector_code):
                from backend.app.services.company_sector_profile import CompanySectorError

                raise CompanySectorError("unknown_subsector_code")
        if sector_code:
            declare_company_sectors(
                self._session,
                company.id,
                primary_code=sector_code,
                secondary_codes=request.secondary_sector_codes,
                source="signup",
                custom_name=request.industry.strip(),
                actor_user_id=user.id,
                subsector_code=request.subsector_code,
            )
        plan_code = "base" if (request.plan_code or "").lower() in {"base", "demo"} else request.plan_code
        enterprise = plan.requires_sales_contact
        now = datetime.now(timezone.utc)
        trial_days = settings.trial_duration_days
        trial_ai_credits = (
            None
            if enterprise
            else (
                settings.trial_ai_credits_professional
                if plan_code in {"professional", "enterprise"}
                else settings.trial_ai_credits_base
            )
        )
        billing_account = BillingAccount(
            company_id=company.id,
            plan_code=plan_code,
            price_schedule=schedule,
            status="pending_contract" if enterprise else ("pending_card" if card_first else "trialing"),
            cancel_at_period_end=False,
            billing_mode="test" if card_first else "live",
            trial_started_at=None if enterprise or card_first else now,
            current_period_end=None if enterprise or card_first else now + timedelta(days=trial_days),
            trial_notifications_json={
                "card_first_signup": True,
                "card_first_interval": "year" if request.billing_cycle == "annual" else "month",
            } if card_first else None,
        )
        if selected_billing_currency is not None:
            billing_account.trial_notifications_json = {
                **(billing_account.trial_notifications_json or {}),
                "master_billing_currency": selected_billing_currency,
                "master_billing_country": request.billing_country,
            }
        self._session.add(billing_account)
        self._session.flush()

        draft_payload: dict = {
            "selected_plan": {
                "plan_code": plan_code,
                "billing_cycle": request.billing_cycle,
                "currency": (selected_billing_currency or "CAD") if schedule == CATALOG_VERSION else company.currency_code,
            },
            "selected_modules": list(request.selected_modules),
            "trial_policy": {
                "duration_days": trial_days,
                "started_at": None if enterprise or card_first else now.isoformat(),
                "ends_at": None if enterprise or card_first else (now + timedelta(days=trial_days)).isoformat(),
                "card_first_required": card_first,
                "ai_credits_proposed_cap": trial_ai_credits,
                "trial_terms_accepted": bool(request.trial_terms_accepted),
                "outbound_voice_restricted": not enterprise,
            },
        }
        if request.company_logo_data_url:
            draft_payload["company_logo_url"] = request.company_logo_data_url
        if request.trade_name or request.address_street or request.province_state or request.postal_code:
            draft_payload["company_location"] = {
                "trade_name": (request.trade_name or "").strip() or None,
                "street": (request.address_street or "").strip() or None,
                "city": (request.city or "").strip() or None,
                "province_state": (request.province_state or "").strip() or None,
                "postal_code": (request.postal_code or "").strip() or None,
                "country": request.country.strip(),
                "timezone": resolved_tz,
            }

        onboarding = CompanyOnboarding(
            company_id=company.id,
            status=OnboardingStatus.PENDING,
            current_step="contracts" if card_first else None,
            business_goals=request.business_goals,
            current_tools=request.current_tools,
            team_size=request.company_size,
            refined_industry=request.industry.strip(),
            draft_payload=draft_payload,
        )
        self._session.add(onboarding)
        self._session.flush()
        if not card_first:
            OnboardingService(self._session).activate_selected_modules(
                TenantContext(company.id),
                tuple(request.selected_modules),
            )
        from backend.app.services.contract_signature_service import ContractSignatureService

        ContractSignatureService(self._session).ensure_contracts_for_company(company)
        try:
            from backend.app.services.adaptive_business_engine_service import AdaptiveBusinessEngineService

            ent_cfg = request.enterprise_config
            AdaptiveBusinessEngineService(self._session).save_enterprise_config(
                company.id,
                actor_user_id=user.id,
                sector_code=sector_code or "custom",
                org_structure=ent_cfg.org_structure if ent_cfg else None,
                departments=ent_cfg.departments if ent_cfg else None,
                divisions=ent_cfg.divisions if ent_cfg else None,
                site_organization=ent_cfg.site_organization if ent_cfg else None,
                work_mode=ent_cfg.work_mode if ent_cfg else None,
                approval_workflows=(
                    [{"code": w, "owner_required": True} for w in ent_cfg.approval_workflows]
                    if ent_cfg and ent_cfg.approval_workflows
                    else None
                ),
                business_processes=ent_cfg.business_processes if ent_cfg else None,
                deferred_setup=bool(ent_cfg.deferred_setup) if ent_cfg else True,
                commit=False,
            )
        except Exception:
            logger.warning("Enterprise config initialization skipped for new company")
        token = self._create_account_token(user, AccountTokenPurpose.EMAIL_VERIFICATION, 24)
        from backend.app.services.commercial_event_service import record_commercial_event
        record_commercial_event(
            self._session, company_id=company.id, event_type="company_registered",
            reference=str(company.id), plan=plan.code.value, status="registered",
            effective_at=company.created_at,
        )
        self._session.commit()
        verification_email_sent = False
        if getattr(self._notifier, "email_delivery_configured", True):
            try:
                try:
                    self._notifier.send_email_verification(
                        user.email,
                        token,
                        locale=getattr(company, "preferred_language", None) or "fr",
                        first_name=getattr(user, "first_name", "") or "",
                        company_name=getattr(company, "name", "") or "",
                    )
                except TypeError:
                    self._notifier.send_email_verification(user.email, token)
                verification_email_sent = True
            except Exception:
                # SMTP is an external side effect; never undo a committed account.
                logger.warning("Verification email delivery failed")
        try:
            from backend.app.services.admin_notification_service import (
                commercial_event_key,
                dispatch_admin_commercial_notification,
            )

            dispatch_admin_commercial_notification(
                self._session,
                get_settings(),
                self._notifier,
                event_type="company_registered",
                event_key=commercial_event_key("company_registered", company.id, str(company.id)),
                category="signup",
                priority="info",
                title=f"Nouvelle entreprise inscrite — {company.name}",
                summary=f"{user.first_name} {user.last_name} a créé un compte entreprise sur AVENQO.".strip(),
                company_id=company.id,
                company_name=company.name,
                details=(
                    ("Forfait sélectionné", str(company.subscription_plan)),
                    ("Représentant", f"{user.first_name} {user.last_name}".strip()),
                    ("Secteur", str(getattr(company, "industry", None) or "Non précisé")),
                    ("Statut", "Inscrite (essai / paiement non confirmé)"),
                ),
                safe_metadata={"plan": str(company.subscription_plan), "status": "registered"},
                commit=True,
                reuse_existing_row=True,
            )
        except Exception:
            logger.exception("Owner notification failed for company %s", company.id)
        return company, user, verification_email_sent

    def create_auth_session(self, user: User) -> AuthResult:
        apply_tenant_rls(self._session, user.company_id)
        now = datetime.now(timezone.utc)
        refresh_token = generate_token()
        refresh_expires_at = now + timedelta(days=get_settings().auth_refresh_days)
        auth_session = AuthSession(
            id=uuid4(),
            user=user,
            token_hash=hash_token(refresh_token),
            created_at=now,
            expires_at=refresh_expires_at,
            ip_address=getattr(self, "_login_ip", None),
            user_agent=getattr(self, "_login_ua", None),
            last_seen_at=now,
        )
        self._session.add(auth_session)
        user.last_login = now
        from backend.app.models import LoginEvent

        self._session.add(
            LoginEvent(
                company_id=user.company_id,
                user_id=user.id,
                session_id=auth_session.id,
                outcome="success",
                ip_address=auth_session.ip_address,
                user_agent=auth_session.user_agent,
                created_at=now,
            )
        )
        self._session.commit()
        access_token, access_expires_at = create_access_token(
            user.id,
            user.company_id,
            auth_session.id,
        )
        return AuthResult(
            access_token=access_token,
            refresh_token=refresh_token,
            access_expires_at=access_expires_at,
            refresh_expires_at=refresh_expires_at,
            user=user,
        )

    _create_auth_session = create_auth_session

    def login(
        self,
        email: str,
        password: str,
        *,
        otp: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuthResult:
        # Serialize recovery-code consumption and lockout counters. Concurrent
        # logins must not both consume the same single-use recovery code.
        user = self._session.scalar(
            select(User).where(User.email == email.strip().lower()).with_for_update()
        )
        if user is not None:
            apply_tenant_rls(self._session, user.company_id)
        now = datetime.now(timezone.utc)
        if user is not None and self._is_locked(user, now):
            self._record_login(user, "locked", ip_address, user_agent)
            self._session.commit()
            raise AuthenticationError("Compte temporairement verrouillé")
        if user is None or not user.is_active or not verify_password(password, user.password_hash):
            if user is not None:
                self._register_failure(user, ip_address, user_agent, now)
            raise AuthenticationError("Email ou mot de passe incorrect")
        self._assert_active_membership(user)
        if user.email_verified_at is None:
            raise AuthenticationError("L'adresse email doit être vérifiée")
        if getattr(user, "mfa_enabled", False):
            from backend.app.services.totp import consume_recovery_code, decrypt_mfa_secret, matching_totp_counter

            if not otp:
                raise AuthenticationError("mfa_required")
            totp_ok = False
            if user.mfa_secret_encrypted:
                counter = matching_totp_counter(decrypt_mfa_secret(user.mfa_secret_encrypted), otp)
                last = getattr(user, "mfa_last_totp_counter", None)
                if counter is not None and (last is None or counter > int(last)):
                    totp_ok = True
                    user.mfa_last_totp_counter = counter
            recovered, remaining = consume_recovery_code(user.mfa_recovery_hashes, otp)
            if recovered:
                user.mfa_recovery_hashes = remaining
            if not totp_ok and not recovered:
                self._register_failure(user, ip_address, user_agent, now)
                raise AuthenticationError("Code d'authentification invalide")
        user.failed_login_count = 0
        user.locked_until = None
        self._login_ip = ip_address
        self._login_ua = (user_agent or "")[:512] or None
        return self.create_auth_session(user)

    def _is_locked(self, user: User, now: datetime) -> bool:
        locked = getattr(user, "locked_until", None)
        if locked is None:
            return False
        if locked.tzinfo is None:
            locked = locked.replace(tzinfo=timezone.utc)
        return locked > now

    def _register_failure(self, user: User, ip_address: str | None, user_agent: str | None, now: datetime) -> None:
        user.failed_login_count = int(getattr(user, "failed_login_count", 0) or 0) + 1
        if user.failed_login_count >= 8:
            user.locked_until = now + timedelta(minutes=15)
            user.failed_login_count = 0
        self._record_login(user, "failure", ip_address, user_agent)
        self._session.commit()

    def _record_login(self, user: User, outcome: str, ip_address: str | None, user_agent: str | None) -> None:
        from backend.app.models import LoginEvent

        self._session.add(
            LoginEvent(
                company_id=user.company_id,
                user_id=user.id,
                outcome=outcome,
                ip_address=ip_address,
                user_agent=(user_agent or "")[:512] or None,
                created_at=datetime.now(timezone.utc),
            )
        )

    def _assert_active_membership(self, user: User) -> None:
        # Older primary accounts without a membership row remain supported;
        # an explicitly revoked membership must never be treated as absent.
        if is_platform_operator(user):
            return
        membership = self._session.execute(select(
            CompanyMembership.is_active, CompanyMembership.is_external_accountant,
        ).where(CompanyMembership.user_id == user.id,
                CompanyMembership.company_id == user.company_id)).one_or_none()
        # A CPA mandate grants access only via the dedicated per-request portal,
        # never by issuing or refreshing an ordinary tenant session.
        if membership is not None and (not membership.is_active or membership.is_external_accountant):
            raise AuthenticationError("Session invalide ou expirée")

    def authenticate(self, access_token: str) -> tuple[AuthSession, User]:
        try:
            claims = decode_access_token(access_token)
            session_id = UUID(str(claims["session_id"]))
            user_id = UUID(str(claims["sub"]))
            company_id = UUID(str(claims["tenant_id"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise AuthenticationError("Session invalide ou expirée") from exc
        auth_session = self._session.scalar(
            select(AuthSession)
            .options(joinedload(AuthSession.user))
            .where(AuthSession.id == session_id)
        )
        now = datetime.now(timezone.utc)
        if (
            auth_session is None
            or auth_session.revoked_at is not None
            or self._aware(auth_session.expires_at) <= now
            or not auth_session.user.is_active
            or auth_session.user.id != user_id
            or auth_session.user.company_id != company_id
        ):
            raise AuthenticationError("Session invalide ou expirée")
        self._assert_active_membership(auth_session.user)
        return auth_session, auth_session.user

    def refresh(self, refresh_token: str) -> AuthResult:
        auth_session = self._session.scalar(select(AuthSession).where(
            AuthSession.token_hash == hash_token(refresh_token),
        ))
        now = datetime.now(timezone.utc)
        if (
            auth_session is None
            or auth_session.revoked_at is not None
            or self._aware(auth_session.expires_at) <= now
            or not auth_session.user.is_active
        ):
            raise AuthenticationError("Refresh token invalide ou expiré")

        self._assert_active_membership(auth_session.user)
        rotated_refresh_token = generate_token()
        auth_session.token_hash = hash_token(rotated_refresh_token)
        access_token, access_expires_at = create_access_token(
            auth_session.user.id,
            auth_session.user.company_id,
            auth_session.id,
        )
        self._session.commit()
        return AuthResult(
            access_token=access_token,
            refresh_token=rotated_refresh_token,
            access_expires_at=access_expires_at,
            refresh_expires_at=self._aware(auth_session.expires_at),
            user=auth_session.user,
        )

    def logout(self, access_token: str) -> None:
        auth_session, _ = self.authenticate(access_token)
        auth_session.revoked_at = datetime.now(timezone.utc)
        self._session.commit()

    def verify_email(self, raw_token: str) -> User:
        token = self._consume_account_token(raw_token, AccountTokenPurpose.EMAIL_VERIFICATION)
        token.user.email_verified_at = datetime.now(timezone.utc)
        self._session.commit()
        return token.user

    def resend_verification(self, email: str) -> bool:
        delivery_configured = bool(
            getattr(self._notifier, "email_delivery_configured", True)
        )
        user = self._session.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None or user.email_verified_at is not None:
            return delivery_configured
        if not delivery_configured:
            return False
        token = self._create_account_token(user, AccountTokenPurpose.EMAIL_VERIFICATION, 24)
        self._session.commit()
        try:
            self._notifier.send_email_verification(user.email, token)
        except Exception:
            logger.warning("Verification email resend failed")
        return delivery_configured

    def correct_unverified_email(
        self,
        current_email: str,
        password: str,
        new_email: str,
    ) -> tuple[User, bool]:
        """Allow an unverified customer to fix a typo in their email and receive a fresh verification link."""
        old_addr = current_email.strip().lower()
        new_addr = new_email.strip().lower()
        if not old_addr or "@" not in old_addr or not new_addr or "@" not in new_addr:
            raise ValueError("Adresse courriel invalide.")
        user = self._session.scalar(select(User).where(User.email == old_addr))
        if user is None or not verify_password(password, user.password_hash):
            raise AuthenticationError("Identifiants invalides.")
        if user.email_verified_at is not None:
            raise ValueError("Cette adresse courriel est déjà vérifiée. Utilisez les paramètres de sécurité.")
        if new_addr != old_addr:
            existing = self._session.scalar(select(User).where(User.email == new_addr))
            if existing is not None:
                raise ConflictError("Cette nouvelle adresse courriel est déjà associée à un compte.")
        apply_tenant_rls(self._session, user.company_id)
        company = self._session.get(Company, user.company_id)
        user.email = new_addr
        if company is not None and (company.billing_email or "").strip().lower() == old_addr:
            company.billing_email = new_addr
        token = self._create_account_token(user, AccountTokenPurpose.EMAIL_VERIFICATION, 24)
        self._session.commit()
        delivery_configured = bool(getattr(self._notifier, "email_delivery_configured", True))
        sent = False
        if delivery_configured:
            try:
                self._notifier.send_email_verification(new_addr, token)
                sent = True
            except Exception:
                logger.warning("Verification email after address correction failed")
        return user, sent

    def forgot_password(self, email: str) -> None:
        user = self._session.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None or not user.is_active:
            return
        token = self._create_account_token(user, AccountTokenPurpose.PASSWORD_RESET, 1)
        self._session.commit()
        try:
            self._notifier.send_password_reset(user.email, token)
        except Exception:
            logger.warning("Password reset email delivery failed")

    def reset_password(self, raw_token: str, new_password: str) -> None:
        token = self._consume_account_token(raw_token, AccountTokenPurpose.PASSWORD_RESET)
        token.user.password_hash = hash_password(new_password)
        now = datetime.now(timezone.utc)
        # A valid password-reset token proves control of the user's email inbox.
        # Treat that proof as email verification too; otherwise a newly-created
        # account can successfully reset its password and still be locked out
        # by login with a misleading 401 "email must be verified".
        if token.user.email_verified_at is None:
            token.user.email_verified_at = now
        for auth_session in token.user.auth_sessions:
            if auth_session.revoked_at is None:
                auth_session.revoked_at = now
        self._session.commit()

    def _create_account_token(self, user: User, purpose: AccountTokenPurpose, hours: int) -> str:
        now = datetime.now(timezone.utc)
        for existing in user.account_tokens:
            if existing.purpose == purpose and existing.used_at is None:
                existing.used_at = now
        raw_token = generate_token()
        self._session.add(AccountToken(
            user=user,
            purpose=purpose,
            token_hash=hash_token(raw_token),
            created_at=now,
            expires_at=now + timedelta(hours=hours),
        ))
        return raw_token

    def _consume_account_token(self, raw_token: str, purpose: AccountTokenPurpose) -> AccountToken:
        token = self._session.scalar(select(AccountToken).where(
            AccountToken.token_hash == hash_token(raw_token),
            AccountToken.purpose == purpose,
        ))
        if token is None or token.used_at is not None or self._aware(token.expires_at) <= datetime.now(timezone.utc):
            raise AuthenticationError("Jeton invalide ou expiré")
        token.used_at = datetime.now(timezone.utc)
        return token

    def _unique_slug(self, company_name: str) -> str:
        base = re.sub(r"[^a-z0-9]+", "-", company_name.lower()).strip("-") or "company"
        candidate = base
        suffix = 2
        while self._session.scalar(select(Company).where(Company.slug == candidate)):
            candidate = f"{base}-{suffix}"
            suffix += 1
        return candidate

    @staticmethod
    def _aware(value: datetime) -> datetime:
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


