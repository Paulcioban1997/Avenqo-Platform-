"""Same Voice tool guard for Central AI, Telnyx media, and Retell dispatch."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.ai.usage.exceptions import AIQuotaExceededError
from backend.app.core.permissions import permissions_for
from backend.app.models import BillingAccount, CompanyMembership, User
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.voice_module_permission_service import VoiceModulePermissionService
from backend.app.voice.caller_scope import is_public_voice_caller, public_voice_tool_allowed
from backend.app.voice.module_actions import (
    VOICE_EXECUTIVE_NATIVE_TOOLS,
    VOICE_NATIVE_DATA_ACTIONS,
    VOICE_RETAIL_NATIVE_TOOLS,
    VOICE_STAFF_ONLY_NATIVE_TOOLS,
    VOICE_TOOL_ALIASES,
    VOICE_WRITE_TOOLS,
    action_for_tool,
    is_voice_native_tool,
)
from shared.ai_engine.contracts import TenantContext


class VoiceToolDenied(PermissionError):
    """Fail-closed Voice tool refusal."""


class VoiceToolGuard:
    """Re-query grants + entitlements on every tool call. No stale cache."""

    def __init__(self, session: Session, usage_service=None) -> None:
        self._session = session
        self._usage = usage_service
        self._entitlements = ModuleEntitlementService(session)
        self._grants = VoiceModulePermissionService(session)

    def authorize(
        self,
        tenant: TenantContext,
        tool_name: str,
        permissions: frozenset[str] | set[str] | tuple[str, ...],
        *,
        user_id: UUID | None = None,
        require_credits: bool = False,
    ) -> None:
        from backend.app.services.fiscal_document_access import is_fiscal_document_tool

        if is_fiscal_document_tool(tool_name):
            raise VoiceToolDenied("fiscal_documents_forbidden")
        perms = frozenset(permissions)
        public_caller = is_public_voice_caller(perms)
        user_id = user_id if user_id is not None else tenant.user_id
        if user_id is not None and not public_caller:
            user = self._session.get(User, user_id, populate_existing=True)
            from backend.app.core.platform_privacy import is_platform_operator
            if user is not None and is_platform_operator(user):
                raise VoiceToolDenied("platform_business_access_forbidden")
            membership = self._session.scalar(
                select_membership(tenant.company_id, user_id).execution_options(populate_existing=True)
            )
            if user is None or not user.is_active or user.company_id != tenant.company_id or membership is None:
                raise VoiceToolDenied("An active tenant membership is required.")
            perms = perms.intersection(permissions_for(membership.role))
        from sqlalchemy import select
        account = self._session.scalar(select(BillingAccount).where(
            BillingAccount.company_id == tenant.company_id,
        ).execution_options(populate_existing=True))
        if account is None or account.status.strip().lower() not in {"active", "trialing"}:
            raise VoiceToolDenied("An active Voice subscription is required.")
        active = set(self._entitlements.get_active_modules(tenant))
        self._grants.revoke_inactive_or_disallowed(tenant)
        if "voice" not in active:
            raise VoiceToolDenied("The Voice module is not active.")
        if require_credits and self._usage is not None:
            plan = self._entitlements.get_company_plan(tenant)
            try:
                self._usage.ensure_quota_available(tenant.company_id, plan.code.value)
            except AIQuotaExceededError as exc:
                raise VoiceToolDenied("credits_exhausted") from exc
        from backend.app.services.company_intelligence_service import CompanyIntelligenceService, BOOKING_TOOLS
        canonical = VOICE_TOOL_ALIASES.get(tool_name, tool_name)
        if canonical in BOOKING_TOOLS and not CompanyIntelligenceService(self._session).get_profile(tenant.company_id).has_crm_booking:
            raise VoiceToolDenied("No verified bookable service is configured for this company")
        if is_voice_native_tool(tool_name):
            if public_caller and tool_name in VOICE_STAFF_ONLY_NATIVE_TOOLS:
                raise VoiceToolDenied("Caller authentication is required for this tool.")
            if tool_name in VOICE_RETAIL_NATIVE_TOOLS and "retail" not in active:
                raise VoiceToolDenied("The Retail subscription module is not active.")
            native_action = VOICE_NATIVE_DATA_ACTIONS.get(tool_name)
            if native_action is not None:
                module_code, action_code = native_action
                plan = self._entitlements.get_company_plan(tenant)
                if module_code not in active or not plan.allows_module(module_code):
                    raise VoiceToolDenied("The required subscription module is not active.")
                from backend.app.services.voice_onboarding_service import stored_business_profile
                business = stored_business_profile(self._session, tenant.company_id)
                if business and f"{module_code}:{action_code}" not in business.get("allowed_actions", []):
                    raise VoiceToolDenied("This capability is disabled in company Voice settings")
                if not self._grants.is_granted(tenant.company_id, module_code, action_code):
                    raise VoiceToolDenied("Voice tool action grant is missing or revoked.")
            if tool_name in VOICE_EXECUTIVE_NATIVE_TOOLS:
                from backend.app.core.permissions import is_executive_role, resolve_verified_staff_role
                effective_uid = user_id if user_id is not None else tenant.user_id
                if public_caller or effective_uid is None:
                    raise VoiceToolDenied("Executive authentication is required for this tool.")
                v_role = resolve_verified_staff_role(self._session, tenant.company_id, effective_uid)
                if not is_executive_role(v_role):
                    raise VoiceToolDenied("executive_role_required: Executive role is required for this tool.")
                if "data:read" not in perms:
                    raise VoiceToolDenied("Private company data requires an authenticated data reader")
            self._assert_selected_source_policy(tenant, tool_name, perms, user_id=user_id)
            return
        canonical = VOICE_TOOL_ALIASES.get(tool_name, tool_name)
        if public_caller:
            has_crm_booking = True
            has_retail_commerce = False
            has_documents = False
            try:
                prof = CompanyIntelligenceService(self._session).get_profile(tenant.company_id)
                has_crm_booking = prof.has_crm_booking
                has_retail_commerce = prof.has_retail_commerce
                has_documents = bool(getattr(prof, "has_public_documents", False))
            except Exception:
                has_crm_booking = False
                has_retail_commerce = False
                has_documents = False
            if not (
                public_voice_tool_allowed(
                    tool_name,
                    has_crm_booking=has_crm_booking,
                    has_retail_commerce=has_retail_commerce,
                    has_documents=has_documents,
                )
                or public_voice_tool_allowed(
                    canonical,
                    has_crm_booking=has_crm_booking,
                    has_retail_commerce=has_retail_commerce,
                    has_documents=has_documents,
                )
            ):
                raise VoiceToolDenied("Caller authentication is required for this tool.")
        mapping = action_for_tool(tool_name)
        if mapping is None:
            raise VoiceToolDenied("Voice cannot invent or execute an unmapped tool.")
        module_code, action_code = mapping
        from backend.app.services.voice_onboarding_service import stored_business_profile
        business = stored_business_profile(self._session, tenant.company_id)
        if business and f"{module_code}:{action_code}" not in business.get("allowed_actions", []):
            raise VoiceToolDenied("This capability is disabled in company Voice settings")
        if (module_code in {"retail", "accounting", "marketing", "cross_agent"} or (module_code == "crm" and action_code == "read_crm_metrics")) and "data:read" not in perms:
            raise VoiceToolDenied("Private company data requires an authenticated data reader")
        plan = self._entitlements.get_company_plan(tenant)
        if module_code not in active or not plan.allows_module(module_code):
            raise VoiceToolDenied("The required subscription module is not active.")
        if not self._grants.is_granted(tenant.company_id, module_code, action_code):
            raise VoiceToolDenied("Voice permission is not granted for this action.")
        if tool_name in VOICE_WRITE_TOOLS and "crm:appointments:write" not in perms:
            if user_id is not None:
                self._assert_membership_write(tenant.company_id, user_id)
            else:
                raise VoiceToolDenied("The membership role cannot run this tool.")
        self._assert_selected_source_policy(tenant, tool_name, perms, user_id=user_id)

    def _assert_selected_source_policy(
        self,
        tenant: TenantContext,
        tool_name: str,
        permissions: frozenset[str],
        *,
        user_id: UUID | None,
    ) -> None:
        from backend.app.voice.selected_source_intelligence import (
            assert_tool_allowed_for_selected_sources,
            classify_voice_data_intent,
            log_voice_source_access,
            resolve_authorized_selected_sources,
            staff_role_for_log,
            voice_tool_requires_selected_source,
        )

        if not voice_tool_requires_selected_source(tool_name):
            return

        effective = TenantContext(tenant.company_id, user_id if user_id is not None else tenant.user_id)
        public_caller = is_public_voice_caller(permissions)
        resolution = resolve_authorized_selected_sources(
            self._session,
            effective,
            require_data_read=not public_caller and effective.user_id is not None,
        )
        # Tool guard enforces selection/authorization presence. Transcript-aware
        # excel-vs-calendar routing is applied in the media turn executor.
        # A selected retail connector has no dataset id, but it is still a
        # selected private-tool source for general catalog questions.
        intent = classify_voice_data_intent(
            "",
            has_selected_dataset=resolution.state == "READY" and bool(resolution.selected_source_ids),
        )
        try:
            assert_tool_allowed_for_selected_sources(
                tool_name=tool_name,
                resolution=resolution,
                intent=intent,
            )
        finally:
            log_voice_source_access(
                company_id=tenant.company_id,
                user_id=effective.user_id,
                role=staff_role_for_log(self._session, tenant.company_id, effective.user_id),
                selected_source_ids=resolution.selected_source_ids,
                queried_source_ids=resolution.selected_source_ids,
                intent=intent.intent,
                tool=tool_name,
                exclusions=resolution.excluded_source_ids,
                state=resolution.state,
            )

    def assert_policy(self, tenant: TenantContext, tool_name: str, permissions, *, user_id: UUID | None = None) -> None:
        from backend.app.ai.tools.exceptions import ToolAuthorizationError

        try:
            self.authorize(tenant, tool_name, permissions, user_id=user_id)
        except VoiceToolDenied as exc:
            raise ToolAuthorizationError(str(exc)) from exc

    def _assert_membership_write(self, company_id: UUID, user_id: UUID) -> None:
        user = self._session.get(User, user_id)
        if user is None or not user.is_active or user.company_id != company_id:
            raise VoiceToolDenied("The authenticated user cannot access this tenant.")
        membership = self._session.scalar(
            select_membership(company_id, user_id)
        )
        if membership is None:
            raise VoiceToolDenied("An active tenant membership is required.")
        if "crm:appointments:write" not in permissions_for(membership.role):
            raise VoiceToolDenied("The membership role cannot run this tool.")


def select_membership(company_id: UUID, user_id: UUID):
    from sqlalchemy import select

    return select(CompanyMembership).where(
        CompanyMembership.user_id == user_id,
        CompanyMembership.company_id == company_id,
        CompanyMembership.is_active.is_(True),
    )


__all__ = ["VoiceToolDenied", "VoiceToolGuard"]
