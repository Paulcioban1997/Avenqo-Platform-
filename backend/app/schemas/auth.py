"""Schémas HTTP publics de l'authentification Avenqo."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID
from shared.iana_timezone import validate_iana_timezone

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from backend.app.models.base import UserRole


class EnterpriseConfigDraft(BaseModel):
    """Phase 5A: Optional company organizational structure chosen during step 5 of 9."""

    org_structure: str = Field(
        default="hierarchical_departments",
        pattern="^(solo|team_manager|hierarchical_departments|multidivisional)$",
    )
    departments: list[str] = Field(default_factory=list, max_length=20)
    divisions: list[str] = Field(default_factory=list, max_length=20)
    site_organization: str = Field(
        default="single_site",
        pattern="^(single_site|multi_site|international)$",
    )
    work_mode: str = Field(
        default="hybrid_mobile",
        pattern="^(onsite|remote|hybrid_mobile)$",
    )
    approval_workflows: list[str] = Field(default_factory=list, max_length=20)
    business_processes: list[str] = Field(default_factory=list, max_length=20)
    deferred_setup: bool = Field(default=False)


class RegisterRequest(BaseModel):
    """Informations nécessaires pour créer une entreprise et son propriétaire."""

    company_name: str = Field(min_length=2, max_length=255)
    company_email: EmailStr
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    country: str = Field(min_length=2, max_length=100)
    city: str | None = Field(default=None, max_length=120)
    timezone: str = Field(default="America/Toronto", min_length=3, max_length=100)
    industry: str = Field(min_length=2, max_length=120)
    # Canonical code from shared/company_sectors.py; older clients only send `industry`.
    sector_code: str | None = Field(default=None, max_length=64)
    subsector_code: str | None = Field(default=None, max_length=80)
    secondary_sector_codes: list[str] = Field(default_factory=list, max_length=4)
    website: str | None = Field(default=None, max_length=255)
    public_description: str | None = Field(default=None, max_length=500)
    business_description: str | None = Field(default=None, max_length=2000)
    region: str = Field(default="North America", min_length=2, max_length=100)
    company_size: str = Field(default="1-10", min_length=1, max_length=50)
    trade_name: str | None = Field(default=None, max_length=255)
    address_street: str | None = Field(default=None, max_length=255)
    province_state: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=32)
    company_logo_data_url: str | None = Field(default=None, max_length=2_800_000)
    trial_terms_accepted: bool = Field(default=True)
    preferred_language: str = Field(default="fr", min_length=2, max_length=10)
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    billing_country: str | None = Field(default=None, pattern="^[A-Z]{2}$")
    billing_email: EmailStr | None = None
    job_title: str = Field(default="Owner", min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    plan_code: str = Field(default="base", pattern="^(base|demo|professional|enterprise)$")
    billing_cycle: str = Field(default="monthly", pattern="^(monthly|annual)$")
    business_goals: list[str] = Field(default_factory=list, max_length=20)
    current_tools: list[str] = Field(default_factory=list, max_length=20)
    selected_modules: list[str] = Field(default_factory=list, max_length=11)
    enterprise_config: EnterpriseConfigDraft | None = None
    # Phase 8.2: 18+ default eligibility confirmation (minimal data: optional birth_year only)
    is_adult_18_plus: bool = Field(default=True)
    birth_year: int | None = Field(default=None, ge=1900, le=2100)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return validate_iana_timezone(value)

    @field_validator("company_logo_data_url", mode="before")
    @classmethod
    def validate_company_logo_data_url(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        raw = str(value).strip()
        allowed_prefixes = ("data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,")
        if not raw.startswith(allowed_prefixes):
            raise ValueError("Logo must be a valid PNG, JPEG or WebP data URL (SVG/HTML disallowed)")
        if len(raw) > 2_800_000:
            raise ValueError("Logo exceeds the 2 MB maximum size")
        return raw

    @field_validator("website", mode="before")
    @classmethod
    def normalize_website(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        candidate = value.strip()
        if not candidate.startswith(("http://", "https://")):
            candidate = f"https://{candidate}"
        from pydantic import AnyHttpUrl, TypeAdapter

        return str(TypeAdapter(AnyHttpUrl).validate_python(candidate))

    @field_validator("sector_code", mode="before")
    @classmethod
    def validate_sector_code(cls, value: str | None) -> str | None:
        from shared.company_sectors import is_company_sector_code

        if value is None or not str(value).strip():
            return None
        code = str(value).strip().lower()
        if not is_company_sector_code(code):
            raise ValueError("Unknown sector code")
        return code

    @field_validator("subsector_code", mode="before")
    @classmethod
    def validate_subsector_code(cls, value: str | None) -> str | None:
        from shared.company_subsectors import is_company_subsector_code

        if value is None or not str(value).strip():
            return None
        code = str(value).strip().lower()
        if not is_company_subsector_code(code):
            raise ValueError("Unknown subsector code")
        return code

    @model_validator(mode="after")
    def validate_subsector_belongs_to_sector(self) -> RegisterRequest:
        from shared.company_subsectors import is_company_subsector_code
        from shared.company_sectors import validate_custom_sector_name

        if self.sector_code == "custom":
            self.industry = validate_custom_sector_name(self.industry)
        if self.subsector_code and self.sector_code and not is_company_subsector_code(self.subsector_code, self.sector_code):
            raise ValueError("Subsector does not belong to the selected sector")
        return self

    @field_validator("secondary_sector_codes", mode="before")
    @classmethod
    def validate_secondary_sector_codes(cls, value: list[str] | None) -> list[str]:
        from shared.company_sectors import is_company_sector_code

        codes = [str(item).strip().lower() for item in (value or []) if str(item).strip()]
        if any(not is_company_sector_code(code) for code in codes):
            raise ValueError("Unknown sector code")
        return codes

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        """Impose une base simple sans politique impossible à expliquer."""

        requirements = (
            any(character.islower() for character in value),
            any(character.isupper() for character in value),
            any(character.isdigit() for character in value),
            any(not character.isalnum() for character in value),
        )
        if not all(requirements):
            raise ValueError(
                "Le mot de passe doit contenir au moins une lettre minuscule, une lettre majuscule, "
                "un chiffre et un caractère spécial"
            )
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    otp: str | None = Field(default=None, max_length=32)


class TokenRequest(BaseModel):
    token: str = Field(min_length=32, max_length=512)


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=32, max_length=512)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(TokenRequest):
    new_password: str = Field(min_length=10, max_length=128)

    _validate_new_password = field_validator("new_password")(
        RegisterRequest.validate_password.__func__
    )


class PreferredLanguageRequest(BaseModel):
    preferred_language: str = Field(min_length=2, max_length=16)


class GeocodePreviewRequest(BaseModel):
    city: str = Field(min_length=1, max_length=120)
    country: str = Field(min_length=2, max_length=100)
    region: str | None = Field(default=None, max_length=120)
    street: str | None = Field(default=None, max_length=255)
    postal_code: str | None = Field(default=None, max_length=32)


class GeocodePreviewResponse(BaseModel):
    status: str
    city: str | None = None
    country: str | None = None
    region: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    timezone: str | None = None
    source: str | None = None
    precision: str | None = None


class DisplayCurrencyRequest(BaseModel):
    display_currency: str | None = Field(default=None, max_length=3)


class CompanyResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    subscription_plan: str
    onboarding_status: str
    billing_email: str
    country: str | None = None
    preferred_language: str | None = None
    currency_code: str | None = None
    display_currency: str | None = None
    timezone: str | None = None
    logo_url: str | None = None
    brand_color: str | None = None

    model_config = {"from_attributes": True}


class UserResponse(BaseModel):
    id: UUID
    company_id: UUID
    first_name: str
    last_name: str
    job_title: str | None = None
    email: EmailStr
    role: UserRole
    permissions: tuple[str, ...]
    is_active: bool
    is_platform_admin: bool = False
    email_verified_at: datetime | None
    reports_to_user_id: UUID | None = None


class OrganizationMembershipResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    subscription_plan: str
    role: str
    is_active: bool = True
    is_current: bool = False


class SwitchTenantRequest(BaseModel):
    company_id: UUID


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    access_expires_at: datetime
    refresh_expires_at: datetime
    user: UserResponse
    company: CompanyResponse
    organizations: list[OrganizationMembershipResponse] = []


class CurrentAccountResponse(BaseModel):
    user: UserResponse
    company: CompanyResponse
    organizations: list[OrganizationMembershipResponse] = []


class VerifyEmailResponse(BaseModel):
    message: str
    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"
    access_expires_at: datetime | None = None
    refresh_expires_at: datetime | None = None
    user: UserResponse | None = None
    company: CompanyResponse | None = None
    organizations: list[OrganizationMembershipResponse] = []


class MessageResponse(BaseModel):
    message: str
    # Frontend must not claim an email was sent when SMTP isn't configured
    # (LoggingAccountNotifier only logs locally, never delivers).
    email_delivery_configured: bool = False

