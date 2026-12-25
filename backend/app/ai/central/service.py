"""Tenant-scoped Central AI orchestration over existing Avenqo services."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from time import perf_counter
from uuid import UUID

from backend.app.ai.request_timeout import bounded_ai_request
from backend.app.ai.central.context import CentralAIContextBuilder
from backend.app.ai.central.routing import CentralAIIntentRouter
from backend.app.ai.chat.chat_service import ChatService
from backend.app.ai.usage.exceptions import AIQuotaExceededError
from backend.app.ai.llm.schemas import LLMProviderAttempt
from backend.app.ai.usage.service import AIUsageService
from backend.app.ai.usage.included_central import central_is_included
from backend.app.core.locale_catalog import detect_spoken_language, resolve_locale
from backend.app.core.error_localization import agent_upgrade_message
from backend.app.assistants.registry import AssistantRegistry, agent_entitlements
from backend.app.voice.caller_scope import is_public_voice_caller
from backend.app.voice.tool_registry import VoiceToolRegistryService
from backend.app.core.tenant_execution import TenantExecutionError, peek_tenant_execution
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger("avenqo.ai.central")


@dataclass(frozen=True, slots=True)
class CentralAIResult:
    selected_agent: str | None
    status: str
    answer: str | None
    remaining_ai_credits: int | None
    agent_availability: str
    tool_outcomes: tuple[dict[str, object], ...] = ()


class CentralAIService:
    def __init__(
        self,
        registry: AssistantRegistry,
        chat_service: ChatService,
        usage_service: AIUsageService,
        context_builder: CentralAIContextBuilder,
    ) -> None:
        self._registry = registry
        self._router = CentralAIIntentRouter(registry)
        self._chat = chat_service
        self._usage = usage_service
        self._context_builder = context_builder
        from backend.app.ai.central.universal_planner import UniversalCapabilityPlanner

        self._planner = UniversalCapabilityPlanner(
            registry,
            getattr(chat_service, "_tool_registry", None),
        )

    @property
    def usage_service(self) -> AIUsageService:
        return self._usage

    def capability_context(self, tenant: TenantContext, user_id: UUID, **kwargs):
        return self._context_builder.build(tenant, user_id, **kwargs)

    def _tool_scope_for_request(
        self,
        agent,
        query: str,
        page_context: str | None,
        active_modules: frozenset[str],
        permissions: frozenset[str] = frozenset(),
        granted_voice_tools: frozenset[str] | None = None,
        tenant=None,
        voice_path: bool = False,
    ) -> tuple[frozenset[str], dict[str, str]] | None:
        is_voice = bool(voice_path or (page_context and page_context.startswith("/voice")))
        if is_voice:
            if tenant is not None and granted_voice_tools is None:
                session = getattr(getattr(self._context_builder, "_entitlements", None), "_session", None)
                if session is not None:
                    return VoiceToolRegistryService(session, self._registry).allowed_tools(
                        tenant,
                        permissions,
                        active_modules=active_modules,
                    )
            return self._voice_scope_from_grants(
                active_modules,
                permissions,
                granted_voice_tools if granted_voice_tools is not None else frozenset(),
            )

        # 1. Si un agent spécifique est ciblé
        if agent is not None:
            if not agent.aggregate:
                if not agent_entitlements(agent).issubset(active_modules):
                    return None
                tool_agents = {name: agent.agent_id for name in agent.allowed_tool_names}
                return agent.allowed_tool_names, tool_agents

            # Agent aggregate (ex: cross_agent)
            requested_agents = self._router.select_matching_agents(
                query,
                page_context=page_context,
            )
            tool_agents: dict[str, str] = {}
            for requested_agent in requested_agents:
                if not agent_entitlements(requested_agent).issubset(active_modules):
                    return None
                for tool_name in requested_agent.allowed_tool_names:
                    tool_agents[tool_name] = requested_agent.agent_id

            if agent_entitlements(agent).issubset(active_modules):
                tool_reg = getattr(self._chat, "_tool_registry", None)
                for tool_name in agent.allowed_tool_names:
                    if tool_reg is not None:
                        tool_obj = tool_reg.get(tool_name)
                        if tool_obj and tool_obj.required_entitlements and not tool_obj.required_entitlements.issubset(active_modules):
                            continue
                    tool_agents[tool_name] = agent.agent_id
            elif not requested_agents:
                return None

            return frozenset(tool_agents), tool_agents

        # 2. Central AI Universel (agent is None) : Planification universelle dynamique des outils autorisés
        matching_agents = self._router.select_matching_agents(
            query,
            page_context=page_context,
        )
        planned = self._planner.plan_tool_scope(
            query,
            active_modules=active_modules,
            permissions=permissions,
            page_context=page_context,
            detected_agent=agent,
            matching_agents=matching_agents,
        )

        return planned.allowed_tool_names, planned.authorized_tool_agents

    def _voice_scope_from_grants(
        self,
        active_modules: frozenset[str],
        permissions: frozenset[str],
        granted_voice_tools: frozenset[str],
    ) -> tuple[frozenset[str], dict[str, str]]:
        from backend.app.voice.caller_scope import is_public_voice_caller, public_voice_tool_allowed
        from backend.app.voice.module_actions import VOICE_WRITE_TOOLS

        public_caller = is_public_voice_caller(permissions)
        names: set[str] = set()
        owners: dict[str, str] = {}
        for defn in self._registry.list_authorized(active_modules):
            if defn.category in {"platform", "platform_support"} or defn.slug in {
                "tenant_capabilities",
                "platform_support",
            }:
                continue
            for tool_name in defn.allowed_tool_names:
                if tool_name == "get_subscription_options":
                    continue
                if public_caller and not public_voice_tool_allowed(
                    tool_name,
                    has_crm_booking="crm" in active_modules,
                    has_retail_commerce="retail" in active_modules,
                    has_documents="documents" in active_modules or "ocr" in active_modules,
                ):
                    continue
                if tool_name not in granted_voice_tools:
                    continue
                if tool_name in VOICE_WRITE_TOOLS and "crm:appointments:write" not in permissions and not public_caller:
                    continue
                names.add(tool_name)
                owners[tool_name] = defn.agent_id

        if not public_caller and granted_voice_tools:
            from backend.app.voice.module_actions import (
                VOICE_EXECUTIVE_NATIVE_TOOLS,
                VOICE_NATIVE_TOOLS,
                VOICE_RETAIL_NATIVE_TOOLS,
            )
            for native_tool in VOICE_NATIVE_TOOLS:
                if native_tool not in granted_voice_tools:
                    continue
                if native_tool in VOICE_RETAIL_NATIVE_TOOLS and "retail" not in active_modules:
                    continue
                if native_tool in VOICE_EXECUTIVE_NATIVE_TOOLS and (
                    "retail" not in active_modules or "data:read" not in permissions
                ):
                    continue
                names.add(native_tool)
                if native_tool not in owners:
                    owners[native_tool] = "voice"
        return frozenset(names), owners

    @bounded_ai_request
    async def execute(
        self,
        tenant: TenantContext,
        user_id: UUID,
        conversation_id: UUID,
        query: str,
        *,
        permissions: frozenset[str],
        capabilities: frozenset[str],
        request_id: str,
        user_language: str,
        company_country: str,
        company_currency: str,
        company_timezone: str,
        page_context: str | None = None,
        locale_explicit: bool = True,
        allow_existing_reservation: bool = False,
        attempt_sink: list[LLMProviderAttempt] | None = None,
        spoken_language_input: bool = False,
        voice_path: bool = False,
    ) -> CentralAIResult:
        is_voice_request = bool(voice_path or (page_context and page_context.startswith("/voice")))
        voice_allowed = None
        db = getattr(self._usage, "_db", None)
        if is_voice_request and db is not None:
            from backend.app.services.tenant_locale_service import get_stored_profile
            from backend.app.voice.language_resolver import to_bcp47
            profile = get_stored_profile(db, tenant.company_id)
            primary = profile.primary_locale if profile else user_language
            voice_allowed = {to_bcp47(code) for code in (
                [primary, *(profile.secondary_locales or [])] if profile else [primary]
            )}
            if to_bcp47(user_language) not in voice_allowed and not (locale_explicit or spoken_language_input):
                user_language = primary
        user_language = resolve_locale(user_language)
        language_source = "explicit" if locale_explicit else "fallback"
        language_confidence = None
        language_explicitly_requested = False
        language_auto_detect = False
        if spoken_language_input or not locale_explicit:
            language_detection = detect_spoken_language(
                query, preferred_locale=user_language
            )
            language_source = language_detection.source
            language_confidence = language_detection.confidence
            language_explicitly_requested = language_detection.source == "explicit_request"
            if language_detection.locale is not None and (
                voice_allowed is None
                or language_explicitly_requested
                or any(code.split("-")[0] == language_detection.locale.split("-")[0] for code in voice_allowed)
            ):
                user_language = language_detection.locale
                locale_explicit = True
            elif spoken_language_input:
                language_auto_detect = True
        started_at = perf_counter()
        bound = peek_tenant_execution()
        if bound is not None and bound.company_id != tenant.company_id:
            raise TenantExecutionError("Central AI cannot run outside the bound tenant.")
        self._chat.validate_conversation(tenant.company_id, user_id, conversation_id)
        tenant = type(tenant)(company_id=tenant.company_id, user_id=user_id)
        context = self._context_builder.build(
            tenant,
            user_id,
            permissions=permissions,
            user_language=user_language,
            company_country=company_country,
            company_currency=company_currency,
            company_timezone=company_timezone,
            language_source=language_source,
            language_confidence=language_confidence,
            language_auto_detect=language_auto_detect,
        )
        if "ai:use" not in permissions:
            result = self._result(
                tenant.company_id,
                None,
                "not_authorized",
                context.plan_code,
                "unavailable",
            )
            self._log_result(tenant.company_id, None, result, started_at, "permission_denied")
            return result
        # Universal Generative Voice Brain (Issue #130):
        # On live /voice turns, skip single-agent keyword hijacking and skip the extra LLM
        # classification round-trip. Tool scope is already resolved authoritatively via
        # VoiceToolRegistryService (plan ∩ active_modules ∩ grants ∩ RBAC ∩ caller scope),
        # allowing the generative LLM to handle any unforeseen, multi-domain, or off-topic
        # question in a single low-latency pass with dynamic tool calling.
        if is_voice_request:
            agent = None
        else:
            agent = self._router.select(query, page_context=page_context)
            if agent is None and conversation_id is not None:
                recent_msgs = self._chat._conversations.messages(tenant.company_id, conversation_id, limit=4)
                if recent_msgs:
                    combined_history = " ".join(m.content for m in recent_msgs)
                    agent = self._router.select(f"{combined_history} {query}", page_context=page_context)
            if agent is None:
                try:
                    if not allow_existing_reservation:
                        self._usage.ensure_quota_available(tenant.company_id, context.plan_code)
                except AIQuotaExceededError:
                    result = self._result(
                        tenant.company_id,
                        None,
                        "credits_exhausted",
                        context.plan_code,
                        "available",
                    )
                    self._log_result(tenant.company_id, None, result, started_at, "free_form_classification")
                    return result

                async def classify(system_instruction: str, prompt: str) -> str:
                    classification_request_id = (
                        request_id if allow_existing_reservation else f"{request_id}:classification"
                    )
                    from backend.app.services.tenant_rls import release_tenant_connection

                    release_tenant_connection(getattr(self._usage, "_db", None))
                    return await self._chat.classify_intent(
                        system_instruction,
                        prompt,
                        tenant_id=tenant.company_id,
                        user_id=user_id,
                        plan_code=context.plan_code,
                        request_id=classification_request_id,
                        allow_existing_reservation=allow_existing_reservation,
                        attempt_sink=attempt_sink,
                    )

                agent = await self._router.select_free_form(query, classify)
        if agent is not None and not agent.status.is_executable:
            if central_is_included(tenant.company_id):
                agent = None
            else:
                result = self._result(tenant.company_id, agent.slug, "agent_unavailable", context.plan_code, agent.status.value)
                self._log_result(tenant.company_id, agent.module_code, result, started_at, "module_unavailable")
                return result
        if agent is not None:
            scoped_agents = (agent, *self._router.select_matching_agents(query, page_context=page_context)) if agent.aggregate else (agent,)
            if any(item is not None and not item.required_permissions.issubset(permissions) for item in scoped_agents):
                result = self._result(tenant.company_id, agent.slug, "not_authorized", context.plan_code, "unavailable")
                self._log_result(tenant.company_id, agent.module_code, result, started_at, "agent_permission_denied")
                return result
        tool_scope = self._tool_scope_for_request(
            agent,
            query,
            page_context,
            frozenset(context.active_modules),
            permissions=permissions,
            tenant=tenant,
            voice_path=voice_path,
        )
        is_voice = is_voice_request
        if central_is_included(tenant.company_id) and context.subscription_status.lower() not in {"active", "trialing"}:
            agent = None
            tool_scope = (frozenset(), {})
        if tool_scope is None:
            if is_voice or central_is_included(tenant.company_id):
                agent = None
                tool_scope = (frozenset(), {})
        if tool_scope is None:
            agent_slug = agent.slug if agent is not None else None
            module_code = agent.module_code if agent is not None else None
            result = self._result(
                tenant.company_id, agent_slug, "not_entitled", context.plan_code, "not_entitled",
                answer=agent_upgrade_message(user_language),
            )
            self._log_result(tenant.company_id, module_code, result, started_at, "module_inactive")
            return result
        allowed_tool_names, authorized_tool_agents = tool_scope

        if is_voice and agent is None:
            if "cross_agent" in context.active_modules and {"crm", "retail", "accounting"}.issubset(context.active_modules):
                fallback_agent_id = "cross_agent"
                effective_module_id = "cross_agent"
            elif "crm" in context.active_modules:
                fallback_agent_id = "crm"
                effective_module_id = "crm"
            elif "retail" in context.active_modules:
                fallback_agent_id = "retail"
                effective_module_id = "retail"
            elif "accounting" in context.active_modules:
                fallback_agent_id = "accounting"
                effective_module_id = "accounting"
            else:
                fallback_agent_id = "voice"
                effective_module_id = "voice"
        else:
            fallback_agent_id = agent.agent_id if agent is not None else None
            effective_module_id = agent.module_code if agent is not None else None
        effective_agent_id = agent.agent_id if agent is not None else fallback_agent_id

        try:
            from backend.app.services.tenant_rls import release_tenant_connection

            release_tenant_connection(getattr(self._usage, "_db", None))
            message, _ = await self._chat.send(
                tenant.company_id,
                user_id,
                conversation_id,
                query,
                permissions=permissions,
                plan_code=context.plan_code,
                capabilities=capabilities,
                request_id=request_id,
                user_language=user_language,
                company_country=company_country,
                company_currency=company_currency,
                company_timezone=company_timezone,
                trusted_context=context.as_prompt_context(),
                client_context=page_context or "",
                allowed_tool_names=allowed_tool_names,
                selected_agent_id=effective_agent_id,
                voice_path=is_voice,
                module_id=effective_module_id,
                locale_explicit=locale_explicit,
                authorized_tool_agents=authorized_tool_agents,
                retrieve_tenant_data=("data:read" in permissions and not is_public_voice_caller(permissions)),
                allow_existing_reservation=allow_existing_reservation,
                attempt_sink=attempt_sink,
                follow_latest_utterance_language=spoken_language_input or language_explicitly_requested,
                language_explicitly_requested=language_explicitly_requested,
                language_auto_detect=language_auto_detect,
            )
        except AIQuotaExceededError:
            result = self._result(tenant.company_id, agent.slug if agent else fallback_agent_id, "credits_exhausted", context.plan_code, "available")
        else:
            outcomes = self._safe_tool_outcomes(
                getattr(self._chat, "last_tool_call_results", ())
            )
            result = self._result(
                tenant.company_id,
                agent.slug if agent else fallback_agent_id,
                "success",
                context.plan_code,
                "available",
                message.content,
                outcomes,
            )
        self._log_result(
            tenant.company_id,
            effective_module_id,
            result,
            started_at,
            "deterministic_module" if (agent or is_voice) else "general_fallback",
        )
        return result

    @staticmethod
    def _safe_tool_outcomes(tool_call_results) -> tuple[dict[str, object], ...]:
        outcomes = []
        for call_result in tool_call_results:
            tool_name = call_result.call.name
            tool_result = call_result.result
            confirmed = bool(tool_result.success)
            if tool_name == "check_availability":
                confirmed = confirmed and tool_result.data.get("state") == "AVAILABLE"
            elif tool_name == "create_appointment":
                confirmed = confirmed and bool(tool_result.data.get("id"))
            elif tool_name == "list_available_slots":
                confirmed = confirmed and isinstance(tool_result.data.get("slots"), list)
            error = None
            if not tool_result.success:
                payload = tool_result.data if isinstance(tool_result.data, dict) else {}
                error = tool_result.error or payload.get("error")
            outcome: dict[str, object] = {
                "tool": tool_name,
                "success": bool(tool_result.success),
                "confirmed": confirmed,
            }
            if error:
                outcome["error"] = str(error)
            outcomes.append(outcome)
        return tuple(outcomes)

    def _log_result(
        self,
        company_id: UUID,
        module_code: str | None,
        result: CentralAIResult,
        started_at: float,
        route: str,
    ) -> None:
        logger.info(
            "central_ai_request tenant_id=%s selected_module=%s provider=%s credit_cost=%d status=%s latency_ms=%d route=%s",
            company_id,
            module_code,
            self._chat.provider_name,
            1 if result.status == "success" and not central_is_included(company_id) else 0,
            result.status,
            int((perf_counter() - started_at) * 1000),
            route,
        )

    def _result(
        self,
        company_id: UUID,
        selected_agent: str | None,
        status: str,
        plan_code: str,
        availability: str,
        answer: str | None = None,
        tool_outcomes: tuple[dict[str, object], ...] = (),
    ) -> CentralAIResult:
        balance = self._usage.get_credit_balance(company_id, plan_code)
        raw_remaining = balance.get("total_remaining")
        remaining: int | None = int(raw_remaining) if isinstance(raw_remaining, int) or (isinstance(raw_remaining, str) and raw_remaining.isdigit()) else None
        return CentralAIResult(selected_agent, status, answer, remaining, availability, tool_outcomes)
