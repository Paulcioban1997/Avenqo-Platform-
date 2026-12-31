"""Gère le questionnaire d'onboarding d'une entreprise et le parcours multi-pages.

Réutilise directement `Company`/`CompanyOnboarding` (relation 1-1) plutôt que
de créer une structure de progression dupliquée. Intègre la personnalisation
visuelle White-Label (catalogue des 15 thèmes, 5 approuvés, logo, couleurs)
et le provisionnement des contrats légaux et abonnements.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import String, cast, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models import (
    BillingAccount,
    CommerceConnection,
    Company,
    CompanyContract,
    CompanyLegalProfile,
    CompanyOnboarding,
    Dataset,
    EmployeeResponsibility,
    User,
    VoiceBusinessConfig,
)
from backend.app.models.base import CompanyStatus, OnboardingStatus, UserRole
from backend.app.schemas.onboarding import (
    FinalizeOnboardingResponse,
    MultiStepOnboardingStateResponse,
    OnboardingDraftRequest,
    OnboardingStatusResponse,
    OnboardingSubmitRequest,
)
from backend.app.services.company_sector_profile import CompanySectorError, declare_company_sectors
from shared.iana_timezone import validate_iana_timezone
from shared.company_sectors import is_company_sector_code, validate_custom_sector_name
from .contract_signature_service import (
    REQUIRED_POST_TRIAL_CONTRACTS,
    REQUIRED_SAAS_CONTRACTS,
    ContractSignatureService,
)
from backend.app.services.module_entitlement_service import (
    ModuleEntitlementError,
    ModuleEntitlementService,
)
from modules.registry import BUSINESS_MODULES_BY_KEY, BUSINESS_MODULE_REGISTRY
from payments.plans import PLANS, plan_for_account
from payments.master_catalog import CATALOG_VERSION
from payments.master_local_catalog import country_matches
from shared.ai_engine.contracts import TenantContext
from shared.themes.theme_catalog import (
    DEFAULT_THEME_ID,
    get_all_candidate_themes,
    get_theme,
)

__all__ = ["OnboardingService", "ONBOARDING_STEPS_ORDER"]


ONBOARDING_STEPS_ORDER = [
    "company",
    "modules",
    "design",
    "preview",
    "contracts",
    "subscription",
    "checkout",
    "complete",
]


class OnboardingService:
    def __init__(self, session: Session) -> None:
        self._session = session

    # --- Méthodes existantes préservées pour compatibilité 100% ---

    def _declare_sector(
        self,
        tenant: TenantContext,
        sector_code: object,
        industry: object,
        subsector_code: object = None,
    ) -> None:
        text = str(industry or "").strip()
        code = str(sector_code or "").strip().lower()
        if not is_company_sector_code(code):
            raise ValueError("Unknown sector code")
        if code == "custom":
            text = validate_custom_sector_name(text)
        try:
            declare_company_sectors(
                self._session,
                tenant.company_id,
                primary_code=code,
                source="onboarding",
                custom_name=text or None,
                actor_user_id=tenant.user_id,
                subsector_code=str(subsector_code or "").strip() or None,
            )
        except CompanySectorError as exc:
            raise ValueError(str(exc)) from exc

    def get_status(self, tenant: TenantContext) -> OnboardingStatusResponse:
        return self._to_response(self._get_or_create(tenant), tenant)

    def submit(
        self, tenant: TenantContext, request: OnboardingSubmitRequest
    ) -> OnboardingStatusResponse:
        record = self._get_or_create(tenant)
        record.business_goals = list(request.business_goals)
        record.current_tools = list(request.current_tools)
        record.team_size = request.team_size
        record.refined_industry = request.refined_industry
        company = self._session.get(Company, tenant.company_id)
        if request.sector_code and not (company and company.sector_code):
            self._declare_sector(tenant, request.sector_code, request.refined_industry, request.subsector_code)
        elif request.subsector_code and company and company.sector_code:
            self._declare_sector(tenant, company.sector_code, request.refined_industry or company.industry, request.subsector_code)
        record.current_step = request.current_step or "complete"
        record.status = OnboardingStatus.COMPLETED
        record.completed_at = datetime.now(timezone.utc)

        # Enregistrer la personnalisation White-Label dans draft_payload
        draft = dict(record.draft_payload or {})
        if request.company_logo_url:
            draft["company_logo_url"] = request.company_logo_url
        if request.theme_mode:
            draft["theme_mode"] = request.theme_mode
        if request.brand_color:
            draft["brand_color"] = request.brand_color
        record.draft_payload = draft

        # Activation des modules sélectionnés selon les limites du plan
        unavailable = self.activate_selected_modules(tenant, request.selected_modules)

        # Provisionner les contrats obligatoires pour signature immédiate
        company = self._session.get(Company, tenant.company_id)
        if company:
            ContractSignatureService(self._session).ensure_contracts_for_company(company)

        self._session.commit()
        return self._to_response(record, tenant, unavailable_modules=unavailable)

    def save_draft(self, tenant: TenantContext, request: OnboardingDraftRequest) -> OnboardingStatusResponse:
        record = self._get_or_create(tenant)
        if record.status == OnboardingStatus.COMPLETED:
            return self._to_response(record, tenant)
        record.current_step = request.current_step
        record.business_goals = list(request.business_goals)
        record.current_tools = list(request.current_tools)
        record.team_size = request.team_size
        record.refined_industry = request.refined_industry

        draft = dict(record.draft_payload or {})
        draft["selected_modules"] = list(request.selected_modules)
        if request.company_logo_url:
            draft["company_logo_url"] = request.company_logo_url
        if request.theme_mode:
            draft["theme_mode"] = request.theme_mode
        if request.brand_color:
            draft["brand_color"] = request.brand_color
        record.draft_payload = draft

        self._session.commit()
        return self._to_response(record, tenant)

    def skip(self, tenant: TenantContext) -> OnboardingStatusResponse:
        record = self._get_or_create(tenant)
        if record.status == OnboardingStatus.PENDING:
            record.status = OnboardingStatus.SKIPPED
            self._session.commit()
        return self._to_response(record, tenant)

    def _get_or_create(self, tenant: TenantContext) -> CompanyOnboarding:
        record = self._session.get(CompanyOnboarding, tenant.company_id)
        if record is None:
            try:
                with self._session.begin_nested():
                    record = CompanyOnboarding(company_id=tenant.company_id)
                    self._session.add(record)
                    self._session.flush()
            except IntegrityError:
                # A concurrent request created the row first (parallel page loads).
                record = self._session.get(CompanyOnboarding, tenant.company_id, populate_existing=True)
                if record is None:
                    raise
        return record

    def activate_selected_modules(
        self, tenant: TenantContext, module_codes: tuple[str, ...], *, auto_init_voice: bool = True
    ) -> tuple[str, ...]:
        """Active les modules optionnels choisis, en respectant le plan."""
        if not module_codes:
            return ()
        entitlements = ModuleEntitlementService(self._session)
        unavailable: list[str] = []
        for code in dict.fromkeys(module_codes):
            if code not in BUSINESS_MODULES_BY_KEY:
                continue
            try:
                entitlements.activate_module(tenant, code, auto_init_voice=auto_init_voice)
            except ModuleEntitlementError:
                unavailable.append(code)
        return tuple(unavailable)

    def _active_module_codes(self, tenant: TenantContext) -> tuple[str, ...]:
        return ModuleEntitlementService(self._session).get_active_modules(tenant)

    @staticmethod
    def _stripe_confirmed(account: BillingAccount | None) -> bool:
        """Payment counts only after Stripe has a subscription in an active state."""

        if account is None or not account.stripe_subscription_id:
            return False
        return str(account.status or "").lower() in {"active", "trialing"}

    def _stripe_confirmed_for(self, company_id: UUID) -> bool:
        account = self._session.scalar(select(BillingAccount).where(BillingAccount.company_id == company_id))
        return self._stripe_confirmed(account)

    def _legacy_operating_session(self, tenant: TenantContext, company: Company) -> bool:
        """An already-active workspace stays usable while a test customer is reconciled.

        A new registration has no activated modules, so it cannot take this path.
        """

        if not self._active_module_codes(tenant):
            return False
        account = self._session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
        return account is not None and str(account.status or "").lower() in {"active", "trialing"}

    def workspace_access(self, tenant: TenantContext) -> dict[str, Any]:
        record = self._get_or_create(tenant)
        company = self._session.get(Company, tenant.company_id)
        if company is None:
            raise ValueError("Entreprise introuvable")
        actor = self._session.get(User, tenant.user_id) if tenant.user_id else None
        # Invited employees join via invitation only — no commercial contract or Checkout.
        invited_member = actor is not None and actor.role != UserRole.OWNER
        draft = dict(record.draft_payload or {})
        service = ContractSignatureService(self._session)
        service.ensure_contracts_for_company(company)
        saas_accepted = service.required_saas_accepted(company.id)
        stripe_confirmed = self._stripe_confirmed_for(company.id)
        account = self._session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
        now = datetime.now(timezone.utc)
        trial_started_at = account.trial_started_at if account is not None else None
        period_end = account.current_period_end if account is not None else None
        if period_end is not None and period_end.tzinfo is None:
            period_end = period_end.replace(tzinfo=timezone.utc)
        account_status = str(account.status or "").lower() if account is not None else "inactive"
        trial_active = bool(
            account is not None
            and account_status == "trialing"
            and trial_started_at is not None
            and period_end is not None
            and period_end > now
        )
        trial_expired = bool(
            account is not None
            and account_status == "trialing"
            and trial_started_at is not None
            and period_end is not None
            and period_end <= now
        )
        trial_days_remaining = (
            max(0, int(math.ceil((period_end - now).total_seconds() / 86400)))
            if (trial_active and period_end is not None)
            else 0
        )
        post_trial_contracts = service.post_trial_contracts_status(company.id)
        legacy = (not trial_active and not trial_expired) and self._legacy_operating_session(tenant, company)
        selected = draft.get("selected_modules") or list(self._active_module_codes(tenant))
        from payments.master_catalog import CATALOG_VERSION
        negotiated_enterprise = (str(company.subscription_plan or "").lower() == "enterprise"
                                 and (account is None or account.price_schedule != CATALOG_VERSION))
        enterprise_ready = negotiated_enterprise and saas_accepted and record.status == OnboardingStatus.COMPLETED
        restricted_allowed_paths = [
            "/settings/contracts",
            "/settings",
            "/billing",
            "/support",
            "/data",
        ]

        card_first = bool(account and (account.trial_notifications_json or {}).get("card_first_signup"))
        if card_first and record.status != OnboardingStatus.COMPLETED:
            workspace_open = False
            activation_state = "contracts_pending"
            next_path = (
                "/settings/contracts" if not saas_accepted
                else "/onboarding/complete" if stripe_confirmed
                else "/onboarding/checkout"
            )
        elif invited_member or legacy or (saas_accepted and stripe_confirmed) or enterprise_ready:
            next_path = "/dashboard"
            workspace_open = True
            activation_state = "commercial_active"
        elif trial_active:
            next_path = "/dashboard"
            workspace_open = True
            activation_state = "trial_active"
        elif trial_expired and not post_trial_contracts["all_validated"]:
            next_path = "/settings/contracts"
            workspace_open = False
            activation_state = "trial_expired_restricted"
        elif not selected:
            next_path = "/onboarding/modules"
            workspace_open = False
            activation_state = "contracts_pending"
        elif not saas_accepted:
            next_path = "/settings/contracts"
            workspace_open = False
            activation_state = "contracts_pending"
        else:
            next_path = "/onboarding/checkout"
            workspace_open = False
            activation_state = "contracts_pending"

        trial_policy_raw = draft.get("trial_policy")
        trial_policy: dict[str, Any] = trial_policy_raw if isinstance(trial_policy_raw, dict) else {}
        return {
            "workspace_open": workspace_open,
            "activation_state": activation_state,
            "trial_active": trial_active,
            "trial_expired": trial_expired,
            "trial_days_remaining": trial_days_remaining,
            "trial_ends_at": period_end.isoformat() if (period_end and account_status == "trialing") else None,
            "trial_ai_credits_proposed_cap": trial_policy.get("ai_credits_proposed_cap"),
            "saas_accepted": saas_accepted,
            "stripe_confirmed": stripe_confirmed,
            "private_license_required": bool(trial_active or trial_expired),
            "legacy_session": legacy,
            "invited_member": invited_member,
            "required_contract_types": list(REQUIRED_SAAS_CONTRACTS),
            "post_trial_required_contract_types": list(REQUIRED_POST_TRIAL_CONTRACTS),
            "post_trial_contracts": post_trial_contracts,
            "restricted_allowed_paths": restricted_allowed_paths,
            "data_deleted_on_expiration": False,
            "next_path": next_path,
            "contracts_path": "/settings/contracts",
            "checkout_path": "/onboarding/checkout",
        }

    def _to_response(
        self,
        record: CompanyOnboarding,
        tenant: TenantContext,
        unavailable_modules: tuple[str, ...] = (),
    ) -> OnboardingStatusResponse:
        company_id = tenant.company_id
        checklist = self._checklist(tenant, record)
        done = sum(1 for item in checklist if item["done"])

        draft = record.draft_payload or {}
        company_logo_url = draft.get("company_logo_url")
        theme_mode = draft.get("theme_mode", "system")
        brand_color = draft.get("brand_color", "#0076FF")

        # Statut des contrats légaux
        pending_count = self._session.scalar(
            select(func.count()).select_from(CompanyContract).where(
                CompanyContract.company_id == company_id,
                CompanyContract.status != "SIGNED",
            )
        ) or 0
        signed_count = self._session.scalar(
            select(func.count()).select_from(CompanyContract).where(
                CompanyContract.company_id == company_id,
                CompanyContract.status == "SIGNED",
            )
        ) or 0

        return OnboardingStatusResponse(
            status=record.status,
            business_goals=tuple(record.business_goals or ()),
            current_tools=tuple(record.current_tools or ()),
            team_size=record.team_size,
            refined_industry=record.refined_industry,
            completed_at=record.completed_at,
            activated_modules=self._active_module_codes(tenant),
            unavailable_modules=unavailable_modules,
            current_step=record.current_step,
            progress_percent=int((done / len(checklist)) * 100) if checklist else 0,
            checklist=tuple(checklist),
            company_logo_url=company_logo_url,
            theme_mode=theme_mode,
            brand_color=brand_color,
            contracts_pending_count=int(pending_count),
            contracts_signed_count=int(signed_count),
        )

    def _checklist(self, tenant: TenantContext, record: CompanyOnboarding) -> list[dict]:
        company_id = tenant.company_id
        modules = self._active_module_codes(tenant)
        connectors = self._session.scalar(
            select(func.count()).select_from(CommerceConnection).where(CommerceConnection.company_id == company_id)
        ) or 0
        datasets = self._session.scalar(
            select(func.count()).select_from(Dataset).where(Dataset.company_id == company_id)
        ) or 0
        employees = self._session.scalar(
            select(func.count()).select_from(User).where(User.company_id == company_id)
        ) or 0
        responsibilities = self._session.scalar(
            select(func.count()).select_from(EmployeeResponsibility).where(EmployeeResponsibility.company_id == company_id)
        ) or 0
        voice = self._session.scalar(
            select(func.count()).select_from(VoiceBusinessConfig).where(VoiceBusinessConfig.company_id == company_id)
        ) or 0

        signed_contracts = self._session.scalar(
            select(func.count()).select_from(CompanyContract).where(
                CompanyContract.company_id == company_id,
                CompanyContract.status == "SIGNED",
            )
        ) or 0

        draft = record.draft_payload or {}
        has_customization = bool(draft.get("company_logo_url") or draft.get("brand_color") or draft.get("design"))

        return [
            {"key": "space", "done": True},
            {"key": "customization", "done": has_customization},
            {"key": "sector", "done": bool(record.refined_industry or draft.get("company_info", {}).get("industry"))},
            {"key": "needs", "done": bool(record.business_goals or draft.get("company_info", {}).get("description"))},
            {"key": "modules", "done": bool(modules or draft.get("selected_modules"))},
            {"key": "connectors", "done": connectors > 0},
            {"key": "contracts", "done": signed_contracts >= 1 or bool(draft.get("contracts", {}).get("accepted_contract_types"))},
            {"key": "data", "done": datasets > 0},
            {"key": "employees", "done": employees > 1},
            {"key": "responsibilities", "done": responsibilities > 0},
            {"key": "agents", "done": voice > 0 or "crm" in modules or "retail" in modules},
            {"key": "complete", "done": record.status == OnboardingStatus.COMPLETED},
        ]

    # --- Nouvelles méthodes pour le parcours multi-pages (8 étapes) ---

    def get_multistep_state(self, tenant: TenantContext) -> MultiStepOnboardingStateResponse:
        record = self._get_or_create(tenant)
        company = self._session.get(Company, tenant.company_id)
        draft = dict(record.draft_payload or {})

        # Ensure mandatory contracts are provisioned
        if company:
            ContractSignatureService(self._session).ensure_contracts_for_company(company)

        # 1. Company info
        stored_company_info = draft.get("company_info", {})
        owner = self._session.scalar(
            select(User).where(User.company_id == tenant.company_id, cast(User.role, String).ilike("%owner%"))
        ) or self._session.scalar(select(User).where(User.company_id == tenant.company_id))

        company_info = {
            "commercial_name": stored_company_info.get("commercial_name") or (company.name if company else ""),
            "legal_name": stored_company_info.get("legal_name") or (company.name if company else ""),
            "country": stored_company_info.get("country") or (company.country if company else "Canada"),
            "region": stored_company_info.get("region") or (company.region if company else "Quebec"),
            "timezone": stored_company_info.get("timezone") or (company.timezone if company else "America/Montreal"),
            "industry": (company.industry if company else None) or stored_company_info.get("industry") or "",
            "sector_code": company.sector_code if company and is_company_sector_code(company.sector_code) else (
                stored_company_info.get("sector_code") if is_company_sector_code(stored_company_info.get("sector_code")) else None
            ),
            "subsector_code": company.subsector_code if company else stored_company_info.get("subsector_code"),
            "team_size": stored_company_info.get("team_size") or record.team_size or (company.company_size if company else "1-10"),
            "website": stored_company_info.get("website") or (company.website if company else ""),
            "description": ((company.business_description if company else None) or "") if "description" in stored_company_info else ((company.business_description if company else None) or (record.business_goals[0] if record.business_goals else "")),
            "authorized_rep_first_name": stored_company_info.get("authorized_rep_first_name") or (owner.first_name if owner else ""),
            "authorized_rep_last_name": stored_company_info.get("authorized_rep_last_name") or (owner.last_name if owner else ""),
            "authorized_rep_title": stored_company_info.get("authorized_rep_title") or "Dirigeant",
        }

        # 2. Modules info
        selected_modules = draft.get("selected_modules") or list(self._active_module_codes(tenant))
        if not selected_modules and record.draft_payload:
            raw_modules = record.draft_payload.get("selected_modules")
            if isinstance(raw_modules, (list, tuple)):
                selected_modules = [str(m) for m in raw_modules]

        # 3. Design info
        default_theme = get_theme(DEFAULT_THEME_ID)
        stored_design = draft.get("design", {})
        design = {
            "theme_id": stored_design.get("theme_id") or draft.get("theme_id") or default_theme.id,
            "primary_color": stored_design.get("primary_color") or draft.get("brand_color") or default_theme.primary_color,
            "secondary_color": stored_design.get("secondary_color") or default_theme.secondary_color,
            "accent_color": stored_design.get("accent_color") or default_theme.accent_color,
            "mode": stored_design.get("mode") or draft.get("theme_mode") or default_theme.mode,
            "background_style": stored_design.get("background_style") or default_theme.background_style,
            "company_logo_url": stored_design.get("company_logo_url") or draft.get("company_logo_url") or "",
            "company_emblem_url": stored_design.get("company_emblem_url") or "",
            "display_name": stored_design.get("display_name") or (company.name if company else ""),
        }

        # 4. Contracts info
        contracts_rows = self._session.scalars(
            select(CompanyContract).where(CompanyContract.company_id == tenant.company_id)
        ).all()
        contract_service = ContractSignatureService(self._session)
        accepted_states = {"SIGNED", "CUSTOMER_SIGNED", "FULLY_EXECUTED"}
        mandatory_contracts = [
            {
                "contract_type": c.contract_type,
                "title": c.title,
                "version": c.version,
                "is_mandatory": c.contract_type in {"SAAS_SUBSCRIPTION", "DATA_PROCESSING_ADDENDUM"},
                "optional": c.contract_type == "PRIVATE_LICENSE",
                "status": c.status,
                "approval_status": contract_service.approval_status_of(c),
                "signable": not contract_service.signature_blocked(c) and c.status not in accepted_states,
                "is_signed": c.status in accepted_states,
            }
            for c in contracts_rows
        ]
        stored_contracts = draft.get("contracts", {})
        accepted_contract_types = [
            c["contract_type"] for c in mandatory_contracts if c["is_signed"] and c["is_mandatory"]
        ]
        saas_accepted = contract_service.required_saas_accepted(tenant.company_id)

        # 5. Subscription info
        plan_code = draft.get("selected_plan", {}).get("plan_code") or (company.subscription_plan if company else "base")
        subscription_account = self._session.scalar(
            select(BillingAccount).where(BillingAccount.company_id == tenant.company_id)
        )
        master_billing = (subscription_account.trial_notifications_json or {}) if subscription_account and subscription_account.price_schedule == CATALOG_VERSION else None
        locked_billing_country = master_billing.get("master_billing_country") if master_billing is not None else None
        locked_currency = (master_billing.get("master_billing_currency") or "CAD") if master_billing is not None else None
        subscription_status = subscription_account.status if subscription_account else "inactive"
        stripe_confirmed = self._stripe_confirmed(subscription_account)

        # Check completed steps
        completed_steps = ["account"]
        if company_info.get("commercial_name") and company_info.get("authorized_rep_first_name") and is_company_sector_code(company_info.get("sector_code")):
            completed_steps.append("company")
        if selected_modules:
            completed_steps.append("modules")
        if design.get("theme_id"):
            completed_steps.append("design")
            completed_steps.append("preview")
        if saas_accepted:
            completed_steps.append("contracts")
        if plan_code:
            completed_steps.append("subscription")
        if stripe_confirmed:
            completed_steps.append("checkout")
        if record.status == OnboardingStatus.COMPLETED:
            completed_steps.append("complete")

        current_step = record.current_step or (completed_steps[-1] if completed_steps else "company")
        if current_step not in ONBOARDING_STEPS_ORDER:
            current_step = "company"

        progress_percent = int((len(completed_steps) / (len(ONBOARDING_STEPS_ORDER) + 1)) * 100)

        missing_requirements = []
        if "company" not in completed_steps:
            missing_requirements.append("company_info_missing")
        if "modules" not in completed_steps:
            missing_requirements.append("modules_selection_missing")
        if "design" not in completed_steps:
            missing_requirements.append("design_theme_missing")
        if "contracts" not in completed_steps:
            missing_requirements.append("contracts_not_accepted")
        if not stripe_confirmed:
            missing_requirements.append("subscription_not_active")

        can_finalize = len(missing_requirements) == 0

        return MultiStepOnboardingStateResponse(
            status=record.status.value,
            is_completed=record.status == OnboardingStatus.COMPLETED,
            current_step=current_step,
            progress_percent=progress_percent,
            completed_steps=completed_steps,
            company_info=company_info,
            modules={
                "selected_modules": selected_modules,
                "all_modules": [
                    {
                        "key": m.key,
                        "display_name": m.display_name,
                        "description": m.description,
                        "availability": m.availability.value,
                        "category": m.category,
                        "premium": m.premium,
                    }
                    for m in BUSINESS_MODULE_REGISTRY
                ],
                "central_ai_included": True,
            },
            design=design,
            contracts={
                "mandatory_contracts": mandatory_contracts,
                "accepted_contract_types": accepted_contract_types,
                "accepted_by_name": stored_contracts.get("accepted_by_name"),
                "accepted_by_title": stored_contracts.get("accepted_by_title"),
                "all_mandatory_signed": saas_accepted,
                "private_license_required": False,
            },
            subscription={
                "selected_plan": plan_code,
                "billing_cycle": draft.get("selected_plan", {}).get("billing_cycle") or "monthly",
                "currency": locked_currency or draft.get("selected_plan", {}).get("currency") or (company.currency_code if company else "CAD"),
                "billing_country": locked_billing_country,
                "status": subscription_status,
                "stripe_confirmed": stripe_confirmed,
                "plans": [
                    {
                        "code": p.code.value,
                        "name": p.name,
                        "max_selectable_modules": p.max_selectable_modules,
                        "monthly_price_cad": p.monthly_price_cad,
                        "monthly_price_usd": p.monthly_price_usd,
                        "annual_price_cad": p.annual_price_cad,
                        "monthly_ai_credits": p.monthly_ai_credits,
                        "max_users": p.max_users,
                        "requires_sales_contact": p.requires_sales_contact,
                    }
                    for p in (plan_for_account(public.code, subscription_account.price_schedule if subscription_account else "current") for public in PLANS)
                ],
            },
            candidate_themes=get_all_candidate_themes(),
            can_finalize=can_finalize,
            missing_requirements=missing_requirements,
            completed_at=record.completed_at,
        )

    def update_step(self, tenant: TenantContext, step_id: str, data: dict[str, Any]) -> MultiStepOnboardingStateResponse:
        record = self._get_or_create(tenant)
        company = self._session.get(Company, tenant.company_id)
        draft = dict(record.draft_payload or {})

        record.current_step = step_id
        account = self._session.scalar(select(BillingAccount).where(BillingAccount.company_id == tenant.company_id)) if step_id in {"company", "subscription"} else None
        master_billing = (account.trial_notifications_json or {}) if account and account.price_schedule == CATALOG_VERSION else None

        if step_id == "company":
            company_info = data.get("company_info") or data
            locked_country = master_billing.get("master_billing_country") if master_billing is not None else None
            if locked_country and company_info.get("country") and not country_matches(locked_country, str(company_info["country"])):
                raise ValueError("Billing country cannot be changed during onboarding")
            if "sector_code" in company_info and not is_company_sector_code(company_info["sector_code"]):
                raise ValueError("A valid primary sector is required")
            if "description" in company_info and len(str(company_info["description"] or "").strip()) > 2000:
                raise ValueError("Business description exceeds 2000 characters")
            if "timezone" in company_info and company_info["timezone"]:
                company_info = {**company_info, "timezone": validate_iana_timezone(company_info["timezone"])}
            draft["company_info"] = company_info
            if company:
                if company_info.get("commercial_name"):
                    company.name = str(company_info["commercial_name"]).strip()
                if company_info.get("country"):
                    company.country = str(company_info["country"]).strip()
                if company_info.get("timezone"):
                    company.timezone = str(company_info["timezone"]).strip()
                if company_info.get("sector_code"):
                    self._declare_sector(
                        tenant,
                        company_info.get("sector_code"),
                        company_info.get("industry"),
                        company_info.get("subsector_code"),
                    )
                elif company_info.get("subsector_code") and company.sector_code:
                    self._declare_sector(
                        tenant,
                        company.sector_code,
                        company_info.get("industry") or company.industry,
                        company_info.get("subsector_code"),
                    )
                    record.refined_industry = company.industry
                if company_info.get("website"):
                    company.website = str(company_info["website"]).strip()
                if company_info.get("team_size"):
                    cleaned_team_size = str(company_info["team_size"]).strip()
                    record.team_size = cleaned_team_size
                    company.company_size = cleaned_team_size
                if "description" in company_info:
                    company.business_description = str(company_info["description"] or "").strip() or None

            # Sync legal profile if rep info provided
            legal_profile = self._session.scalar(
                select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == tenant.company_id)
            )
            if legal_profile:
                if company_info.get("legal_name"):
                    legal_profile.legal_name = str(company_info["legal_name"]).strip()
                if company_info.get("authorized_rep_first_name"):
                    legal_profile.authorized_representative_first_name = str(company_info["authorized_rep_first_name"]).strip()
                if company_info.get("authorized_rep_last_name"):
                    legal_profile.authorized_representative_last_name = str(company_info["authorized_rep_last_name"]).strip()
                if company_info.get("authorized_rep_title"):
                    legal_profile.authorized_representative_title = str(company_info["authorized_rep_title"]).strip()

        elif step_id == "modules":
            selected = data.get("selected_modules", [])
            draft["selected_modules"] = list(selected)
            if data.get("industry_category"):
                record.refined_industry = str(data["industry_category"]).strip()

        elif step_id == "design":
            design_data = data.get("design") or data
            draft["design"] = design_data
            if design_data.get("company_logo_url"):
                draft["company_logo_url"] = design_data["company_logo_url"]
            if design_data.get("mode"):
                draft["theme_mode"] = design_data["mode"]
            if design_data.get("primary_color"):
                draft["brand_color"] = design_data["primary_color"]
            if design_data.get("theme_id"):
                draft["theme_id"] = design_data["theme_id"]

        elif step_id == "contracts":
            # A checkbox on this step is not a signature. The sign endpoint records consent.
            contracts_data = data.get("contracts") or data
            contracts_visit: dict[str, Any] = {
                "visited_at": datetime.now(timezone.utc).isoformat(),
                "note": "visit_only",
            }
            if isinstance(contracts_data, dict):
                contracts_visit["requested_types"] = list(contracts_data.get("accepted_contract_types") or [])
            draft["contracts_visit"] = contracts_visit

        elif step_id == "subscription":
            sub_data = data.get("subscription") or data
            if master_billing is not None:
                currency = str(master_billing.get("master_billing_currency") or "CAD")
                if sub_data.get("currency") and str(sub_data["currency"]).upper() != currency:
                    raise ValueError("Billing currency cannot be changed during onboarding")
                sub_data = {**sub_data, "currency": currency}
            draft["selected_plan"] = sub_data
            if company and sub_data.get("plan_code"):
                company.subscription_plan = str(sub_data["plan_code"]).lower()

        elif step_id == "checkout":
            # Stripe checkout step data
            checkout_data = data.get("checkout") or data
            draft["checkout"] = checkout_data

        record.draft_payload = draft
        self._session.commit()
        return self.get_multistep_state(tenant)

    def finalize_onboarding(self, tenant: TenantContext) -> FinalizeOnboardingResponse:
        record = self._get_or_create(tenant)
        company = self._session.get(Company, tenant.company_id)
        if not company:
            raise ValueError("Entreprise introuvable")

        draft = dict(record.draft_payload or {})
        selected_modules = draft.get("selected_modules") or []
        plan_code = (draft.get("selected_plan", {}).get("plan_code") or company.subscription_plan or "base").lower()
        legacy = self._legacy_operating_session(tenant, company)
        account = self._session.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
        if account and (account.trial_notifications_json or {}).get("card_first_signup"):
            legacy = record.status == OnboardingStatus.COMPLETED and legacy
        contract_service = ContractSignatureService(self._session)
        if not legacy:
            if not contract_service.required_saas_accepted(company.id):
                raise ValueError(
                    "Les accords SaaS requis doivent être signés avant l'ouverture de l'espace. "
                    "La licence privée n'est pas exigée. L'accord de confidentialité en révision ne se signe pas."
                )
            from payments.master_catalog import CATALOG_VERSION
            negotiated_enterprise = (str(plan_code).lower() == "enterprise" and
                                     (account is None or account.price_schedule != CATALOG_VERSION))
            if not negotiated_enterprise and not self._stripe_confirmed_for(company.id):
                raise ValueError("Le paiement n'est enregistré que lorsque Stripe confirme l'abonnement d'essai.")

        if not legacy:
            entitlements = ModuleEntitlementService(self._session)
            selected = tuple(dict.fromkeys(selected_modules))
            plan_def = entitlements.get_company_plan(tenant)
            limit = entitlements.get_module_limit(tenant)
            if any(
                key not in BUSINESS_MODULES_BY_KEY
                or not BUSINESS_MODULES_BY_KEY[key].is_available
                or not plan_def.allows_module(key)
                for key in selected
            ):
                raise ValueError("Un module sélectionné n'est pas disponible pour ce forfait.")
            if limit is not None and len(set(selected) | set(entitlements.get_active_modules(tenant))) > limit:
                raise ValueError(f"Ce forfait permet au maximum {limit} modules actifs. Ajustez votre sélection.")
            # Roll back the entire selection if a concurrent activation consumes a slot.
            with self._session.begin_nested():
                unavailable = self.activate_selected_modules(tenant, selected)
                if unavailable:
                    raise ValueError("Certains modules ne peuvent pas être activés. Ajustez votre sélection.")

        # Mark onboarding completed
        record.status = OnboardingStatus.COMPLETED
        record.completed_at = datetime.now(timezone.utc)
        record.current_step = "complete"

        # Ensure company is active
        company.status = CompanyStatus.ACTIVE

        # Start the exact second-accurate 7-day free trial idempotently (ONLY for new non-legacy activations)
        if not legacy:
            from backend.app.services.trial_lifecycle_service import TrialLifecycleService
            trial_account = TrialLifecycleService(self._session).activate_trial_idempotent(
                company.id,
                plan_code=plan_code,
                tz_name=company.timezone or "UTC",
            )
            # Stripe/card-first may already have populated trial_started_at.
            # Publish the activation only after the existing completion gates.
            if trial_account.status == "trialing" and trial_account.trial_started_at:
                from backend.app.services.commercial_event_service import record_commercial_event
                record_commercial_event(
                    self._session, company_id=company.id, event_type="trial_activated",
                    reference=str(trial_account.id), plan=trial_account.plan_code, status="TRIAL_ACTIVE",
                    interval="year" if draft.get("selected_plan", {}).get("billing_cycle") == "annual" else "month",
                    effective_at=trial_account.trial_started_at,
                    ends_at=trial_account.trial_ends_at or trial_account.current_period_end,
                )

        self._session.commit()

        return FinalizeOnboardingResponse(
            success=True,
            status=record.status.value,
            message="Espace Avenqo activé avec succès",
            dashboard_url="/dashboard",
            activated_modules=list(self._active_module_codes(tenant)),
            plan_code=plan_code,
            company_name=company.name,
        )

    def get_tenant_branding(self, tenant: TenantContext) -> dict[str, Any]:
        record = self._get_or_create(tenant)
        company = self._session.get(Company, tenant.company_id)
        draft = dict(record.draft_payload or {})
        default_theme = get_theme(DEFAULT_THEME_ID)
        stored_design = draft.get("design", {})

        return {
            "theme_id": stored_design.get("theme_id") or draft.get("theme_id") or default_theme.id,
            "primary_color": stored_design.get("primary_color") or draft.get("brand_color") or default_theme.primary_color,
            "secondary_color": stored_design.get("secondary_color") or default_theme.secondary_color,
            "accent_color": stored_design.get("accent_color") or default_theme.accent_color,
            "mode": stored_design.get("mode") or draft.get("theme_mode") or default_theme.mode,
            "background_style": stored_design.get("background_style") or default_theme.background_style,
            "company_logo_url": stored_design.get("company_logo_url") or draft.get("company_logo_url") or (company.logo_url if company and company.logo_url else ""),
            "company_emblem_url": stored_design.get("company_emblem_url") or "",
            "logo_placement": stored_design.get("logo_placement") or "both",
            "display_name": stored_design.get("display_name") or (company.name if company else ""),
            "candidate_themes": get_all_candidate_themes(),
        }

    def update_tenant_branding(self, tenant: TenantContext, data: dict[str, Any]) -> dict[str, Any]:
        record = self._get_or_create(tenant)
        company = self._session.get(Company, tenant.company_id)
        draft = dict(record.draft_payload or {})

        reset = data.get("reset", False)
        if reset:
            default_theme = get_theme(DEFAULT_THEME_ID)
            design_data = {
                "theme_id": default_theme.id,
                "primary_color": default_theme.primary_color,
                "secondary_color": default_theme.secondary_color,
                "accent_color": default_theme.accent_color,
                "mode": default_theme.mode,
                "background_style": default_theme.background_style,
                "company_logo_url": "",
                "company_emblem_url": "",
                "logo_placement": "both",
                "display_name": company.name if company else "",
            }
        else:
            current_design = draft.get("design", {})
            requested_placement = data.get("logo_placement") or current_design.get("logo_placement") or "both"
            logo_placement = requested_placement if requested_placement in {"header", "sidebar", "both"} else "both"
            design_data = {
                "theme_id": data.get("theme_id") or current_design.get("theme_id") or DEFAULT_THEME_ID,
                "primary_color": data.get("primary_color") or current_design.get("primary_color") or "#0076FF",
                "secondary_color": data.get("secondary_color") or current_design.get("secondary_color") or "#0B132B",
                "accent_color": data.get("accent_color") or current_design.get("accent_color") or "#00D4FF",
                "mode": data.get("mode") or current_design.get("mode") or "dark",
                "background_style": data.get("background_style") or current_design.get("background_style") or "mesh_dark",
                "company_logo_url": data.get("company_logo_url", current_design.get("company_logo_url")),
                "company_emblem_url": data.get("company_emblem_url", current_design.get("company_emblem_url")),
                "logo_placement": logo_placement,
                "display_name": data.get("display_name", current_design.get("display_name")),
            }

        draft["design"] = design_data
        draft["theme_id"] = design_data["theme_id"]
        draft["brand_color"] = design_data["primary_color"]
        draft["theme_mode"] = design_data["mode"]
        draft["company_logo_url"] = design_data["company_logo_url"]

        if company is not None:
            new_logo = design_data.get("company_logo_url")
            if isinstance(new_logo, str) and new_logo.strip():
                trimmed = new_logo.strip()
                # Never truncate/crash VARCHAR(500) on legacy data: URIs
                company.logo_url = trimmed if len(trimmed) <= 500 else company.logo_url
            else:
                company.logo_url = None

        record.draft_payload = draft
        self._session.commit()
        return self.get_tenant_branding(tenant)

