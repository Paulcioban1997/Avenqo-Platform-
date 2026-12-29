"""Resilient AI Gateway (Phase 32) — `AvenqoAIGateway`.

Implémente EXACTEMENT l'interface `LLMProvider` (Phase 28) : `ChatService`,
`ToolOrchestrator` et tous les outils prédictifs (Phase 30/31) continuent de
fonctionner sans aucune modification — le Gateway se substitue simplement au
provider unique renvoyé auparavant par `LLMProviderFactory.create()`.

Comportement :
- Classe les modèles compatibles selon la tâche, la santé, la latence et le coût.
- Essaie un seul fournisseur primaire, puis les fallbacks classés, séquentiellement.
- Un circuit ouvert (Phase 32, `ProviderCircuitBreaker`) fait sauter un
  fournisseur temporairement.
- Une erreur "non éligible au fallback" (config/clé API absente, requête
  invalide, contenu rejeté) est propagée immédiatement — jamais masquée par
  un basculement silencieux vers un autre fournisseur.
- Une erreur "retryable" (timeout, réseau, 5xx, surcharge) est retentée sur
  le MÊME fournisseur avec un backoff exponentiel + jitter borné, avant de
  passer au fournisseur suivant.
- Si tous les fournisseurs échouent/ont leur circuit ouvert :
  `AIProvidersUnavailableError`.
- Jamais de nom de fournisseur, de clé API ni de détail technique exposé au
  frontend — seul un message générique traverse `ChatService`.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from time import perf_counter
from typing import TypeVar

from backend.app.ai.llm.base import LLMProvider
from backend.app.ai.llm.circuit_breaker import ProviderCircuitBreaker
from backend.app.ai.llm.exceptions import AIProvidersUnavailableError, LLMProviderError, ToolCallingUnsupportedError
from backend.app.ai.llm.failure_classification import classify_exception, is_fallback_eligible, is_retryable
from backend.app.ai.llm.health import ProviderHealthRegistry
from backend.app.ai.llm.model_registry import LLMRateCard
from backend.app.ai.llm.router import LLMRouterDecision, LLMRoutingContext, SmartModelRouter
from backend.app.ai.llm.schemas import (
    LLMGeneration,
    LLMMessage,
    LLMProviderAttempt,
    LLMStreamChunk,
    LLMToolResponse,
    LLMUsage,
    ToolDefinition,
)

logger = logging.getLogger("avenqo.ai.gateway")

_ResultT = TypeVar("_ResultT", LLMGeneration, LLMToolResponse)


def _to_decimal(value: object) -> Decimal:
    """Coerce raw usage numeric values into Decimal safely."""
    if value is None or isinstance(value, bool):
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float, str)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return Decimal("0")
    return Decimal("0")


def _to_int(value: object) -> int:
    """Coerce raw integer token/counter values safely."""
    if value is None or isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, (float, Decimal)):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return 0
    return 0


def _to_optional_int(value: object) -> int | None:
    """Coerce optional raw integer token fields while preserving None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, (float, Decimal)):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


class AvenqoAIGateway(LLMProvider):
    name = "avenqo-ai-gateway"

    def __init__(
        self,
        providers: list[LLMProvider],
        *,
        circuit_breaker: ProviderCircuitBreaker,
        health_registry: ProviderHealthRegistry,
        router: SmartModelRouter | None = None,
        rate_card: LLMRateCard | None = None,
        max_retries_per_provider: int = 2,
        base_delay_seconds: float = 0.5,
        max_delay_seconds: float = 4.0,
    ) -> None:
        if not providers:
            raise AIProvidersUnavailableError("Aucun fournisseur IA n'est configuré")
        self._providers = providers
        self._breaker = circuit_breaker
        self._health = health_registry
        self._router = router
        self._rate_card = rate_card
        self._max_retries = max_retries_per_provider
        self._base_delay = base_delay_seconds
        self._max_delay = max_delay_seconds
        self._last_router_decision: LLMRouterDecision | None = None
        self._routing_context: ContextVar[LLMRoutingContext | None] = ContextVar(
            f"avenqo_routing_context_{id(self)}",
            default=None,
        )
        self.supports_tool_calling: bool = any(
            provider.supports_tool_calling for provider in providers
        )

    @property
    def last_router_decision(self) -> LLMRouterDecision | None:
        """Latest explainable decision, retained for internal observability."""

        return self._last_router_decision

    @contextmanager
    def routing(self, context: object):
        if not isinstance(context, LLMRoutingContext):
            yield
            return
        token = self._routing_context.set(context)
        try:
            yield
        finally:
            self._routing_context.reset(token)

    def _ordered_providers(self, operation: str) -> list[LLMProvider]:
        from backend.app.ai.llm.provider_controls import get_provider_controls

        context = self._routing_context.get() or LLMRoutingContext(
            requires_tool_calling=operation == "generate_with_tools",
        )
        if operation == "generate_with_tools" and not context.requires_tool_calling:
            context = replace(context, requires_tool_calling=True)

        controls = get_provider_controls()
        enabled_providers: list[LLMProvider] = []
        for provider in self._providers:
            if not controls.is_enabled(provider.name):
                logger.info(
                    "ai_gateway_provider_disabled_by_governance provider=%s operation=%s",
                    provider.name,
                    operation,
                )
                continue
            approved = controls.approved_models(provider.name)
            model_id = self._candidate_id(provider).partition(":")[2]
            if approved and model_id and model_id not in approved:
                logger.info(
                    "ai_gateway_model_excluded_by_governance provider=%s model=%s operation=%s",
                    provider.name,
                    model_id,
                    operation,
                )
                continue
            enabled_providers.append(provider)

        if not enabled_providers:
            logger.warning("ai_gateway_no_enabled_providers operation=%s", operation)
            return []

        custom_priority = controls.has_custom_priority()
        if self._router is None:
            if not custom_priority:
                return enabled_providers
            return sorted(enabled_providers, key=lambda p: controls.priority_rank(p.name))

        decision = self._router.decide(enabled_providers, context)
        self._last_router_decision = decision
        ranked = self._router.rank(enabled_providers, context)
        # The Smart Router (quality/cost/latency/health) stays authoritative by
        # default. An explicit Super Admin priority override reorders providers
        # while preserving router order within equal ranks.
        ranked_with_gov = ranked if not custom_priority else [
            provider
            for _, provider in sorted(
                enumerate(ranked),
                key=lambda item: (controls.priority_rank(item[1].name), item[0]),
            )
        ]
        logger.info(
            "ai_router_decision operation=%s selected_provider=%s selected_model=%s reason=%s candidates=%s",
            operation,
            decision.selected_provider,
            decision.selected_model,
            decision.reason,
            ",".join(f"{provider}:{model}" for provider, model in decision.eligible_candidates),
        )
        return ranked_with_gov

    def _retry_policy(self, provider: LLMProvider) -> tuple[int, float, float]:
        if self._rate_card is None:
            return self._max_retries, self._base_delay, self._max_delay
        model_id = self._candidate_id(provider).partition(":")[2]
        spec = self._rate_card.get(provider.name, model_id) if model_id else None
        if spec is None:
            return self._max_retries, self._base_delay, self._max_delay
        return spec.max_retries, spec.base_delay_seconds, spec.max_delay_seconds

    def _candidate_id(self, provider: LLMProvider) -> str:
        model_id = (
            self._router.model_id_for(provider)
            if self._router is not None
            else str(getattr(provider, "model_id", "") or getattr(provider, "_model", ""))
        )
        return f"{provider.name}:{model_id}" if model_id else provider.name

    def estimate_cost_usd(self, context: object):
        if not isinstance(context, LLMRoutingContext) or self._rate_card is None:
            return None
        providers = (
            self._router.rank(self._providers, context)
            if self._router is not None
            else list(self._providers)
        )
        if not providers:
            return None
        primary = providers[0]
        model_id = self._candidate_id(primary).partition(":")[2]
        if not model_id:
            return None
        spec = self._rate_card.spec_for(primary.name, model_id)
        turns = max(context.expected_tool_calls + 1, 1)
        return spec.cost_for(LLMUsage(
            provider=primary.name,
            model=model_id,
            input_tokens=max(context.context_tokens, 1) * turns,
            output_tokens=max(context.expected_output_tokens, 1) * turns,
            tool_calls=max(context.expected_tool_calls, 0),
        ))

    def _usage_for_result(self, provider: LLMProvider, result: LLMGeneration | LLMToolResponse) -> LLMUsage:
        usage = result.usage
        if usage is None:
            raw = result.token_usage
            req_id = raw.get("provider_request_id")
            usage = LLMUsage(
                provider=result.provider or provider.name,
                model=result.model,
                input_tokens=_to_int(raw.get("input_tokens")),
                cached_input_tokens=_to_int(raw.get("cached_input_tokens")),
                output_tokens=_to_int(raw.get("output_tokens")),
                cached_output_tokens=_to_int(raw.get("cached_output_tokens")),
                reasoning_tokens=_to_int(raw.get("reasoning_tokens")),
                text_input_tokens=_to_optional_int(raw.get("text_input_tokens")),
                cached_text_input_tokens=_to_optional_int(raw.get("cached_text_input_tokens")),
                text_output_tokens=_to_optional_int(raw.get("text_output_tokens")),
                audio_input_units=_to_decimal(raw.get("audio_input_units")),
                cached_audio_input_units=_to_decimal(raw.get("cached_audio_input_units")),
                audio_output_units=_to_decimal(raw.get("audio_output_units")),
                audio_input_seconds=_to_decimal(raw.get("audio_input_seconds")),
                tool_calls=_to_int(raw.get("tool_calls")),
                provider_request_id=str(req_id) if req_id is not None else None,
            )
        usage = self._registered_usage(provider, usage)
        return self._attribute_usage(usage)

    def _attribute_usage(self, usage: LLMUsage) -> LLMUsage:
        context = self._routing_context.get()
        if context is None:
            return usage
        return replace(
            usage,
            avenqo_request_id=context.avenqo_request_id or usage.avenqo_request_id,
            tenant_id=context.tenant_id or usage.tenant_id,
            user_id=context.user_id or usage.user_id,
            conversation_id=context.conversation_id or usage.conversation_id,
            agent_id=context.agent_id or usage.agent_id,
            module_id=context.module_id or usage.module_id,
            idempotency_key=context.idempotency_key or usage.idempotency_key,
        )

    def _registered_usage(self, provider: LLMProvider, usage: LLMUsage) -> LLMUsage:
        if self._rate_card is None or self._rate_card.get(provider.name, usage.model):
            return usage
        configured_model = str(getattr(provider, "_model", ""))
        if not configured_model and self._router is not None:
            configured_model = self._router.model_id_for(provider) or ""
        if not configured_model:
            models = self._rate_card.specs_for_provider(provider.name)
            configured_model = models[0].model_id if len(models) == 1 else ""
        spec = self._rate_card.get(provider.name, configured_model) if configured_model else None
        if spec is None:
            raise ValueError(
                f"Cannot price unregistered model '{provider.name}:{usage.model}'"
            )
        return replace(usage, provider=provider.name, model=spec.model_id)

    def _empty_usage(self, provider: LLMProvider) -> LLMUsage:
        context = self._routing_context.get()
        model = self._candidate_id(provider).partition(":")[2]
        return self._attribute_usage(LLMUsage(
            provider=provider.name,
            model=model,
            avenqo_request_id=context.avenqo_request_id if context else None,
        ))

    def _attempt(
        self,
        *,
        provider: LLMProvider,
        operation: str,
        attempt_number: int,
        success: bool,
        latency_ms: int,
        usage: LLMUsage,
        failure_category: str | None = None,
        fallback_reason: str | None = None,
        request_status: str = "completed",
    ) -> LLMProviderAttempt:
        usage = self._attribute_usage(usage)
        if self._rate_card is None or not usage.model:
            return LLMProviderAttempt(
                provider=provider.name,
                model=usage.model,
                operation=operation,
                attempt_number=attempt_number,
                success=success,
                latency_ms=latency_ms,
                usage=usage,
                failure_category=failure_category,
                fallback_reason=fallback_reason,
                request_status=request_status,
            )
        usage = self._registered_usage(provider, usage)
        spec = self._rate_card.spec_for(provider.name, usage.model)
        pricing = self._rate_card.pricing_for(provider.name, usage.model)
        return LLMProviderAttempt(
            provider=provider.name,
            model=usage.model,
            operation=operation,
            attempt_number=attempt_number,
            success=success,
            latency_ms=latency_ms,
            usage=usage,
            failure_category=failure_category,
            fallback_reason=fallback_reason,
            request_status=request_status,
            provider_cost_usd=pricing.cost_for(usage),
            input_cost_per_million_usd=pricing.input_cost_per_million_usd,
            cached_input_cost_per_million_usd=pricing.cached_input_cost_per_million_usd,
            output_cost_per_million_usd=pricing.output_cost_per_million_usd,
            cached_output_cost_per_million_usd=pricing.cached_output_cost_per_million_usd,
            reasoning_cost_per_million_usd=pricing.reasoning_cost_per_million_usd,
            audio_input_cost_per_million_usd=pricing.audio_input_cost_per_million_usd,
            cached_audio_input_cost_per_million_usd=pricing.cached_audio_input_cost_per_million_usd,
            audio_output_cost_per_million_usd=pricing.audio_output_cost_per_million_usd,
            audio_input_cost_per_second_usd=pricing.audio_input_cost_per_second_usd,
            tool_call_cost_usd=spec.tool_call_cost_usd,
            pricing_version=pricing.version,
            pricing_source=pricing.source,
            pricing_effective_from=pricing.effective_from.isoformat(),
        )

    async def _retry_delay(
        self,
        retry_index: int,
        *,
        base_delay: float,
        max_delay: float,
    ) -> None:
        delay = min(max_delay, base_delay * (2 ** retry_index))
        delay += random.uniform(0, base_delay)
        await asyncio.sleep(delay)

    async def _run(
        self,
        operation: str,
        call: Callable[[LLMProvider], Coroutine[None, None, _ResultT]],
    ) -> _ResultT:
        last_error: Exception | None = None
        attempted_any = False
        attempts: list[LLMProviderAttempt] = []
        attempt_number = 0

        try:
            ordered_providers = self._ordered_providers(operation)
            for provider_idx, provider in enumerate(ordered_providers):
                candidate_id = self._candidate_id(provider)
                model_id = candidate_id.partition(":")[2]
                max_retries, base_delay, max_delay = self._retry_policy(provider)
                if self._breaker.is_open(candidate_id):
                    logger.info(
                        "ai_gateway_candidate_skipped provider=%s model=%s operation=%s reason=circuit_open",
                        provider.name,
                        model_id,
                        operation,
                    )
                    continue

                for retry_index in range(max_retries + 1):
                    attempted_any = True
                    attempt_number += 1
                    started = perf_counter()
                    try:
                        result = await call(provider)
                    except ToolCallingUnsupportedError:
                        raise
                    except LLMProviderError as exc:
                        category = classify_exception(exc.__cause__ or exc)
                        latency_ms = round((perf_counter() - started) * 1000)
                        self._breaker.record_failure(candidate_id, category.value)
                        self._health.record_failure(candidate_id, category, latency_ms)
                        last_error = exc
                        usage = exc.usage or self._empty_usage(provider)
                        attempts.append(self._attempt(
                            provider=provider,
                            operation=operation,
                            attempt_number=attempt_number,
                            success=False,
                            latency_ms=latency_ms,
                            usage=usage,
                            failure_category=category.value,
                            fallback_reason=category.value,
                            request_status="usage_unavailable" if category.value == "usage_unavailable" else "failed",
                        ))
                        logger.warning(
                            "ai_gateway_failure provider=%s model=%s operation=%s attempt=%d category=%s",
                            provider.name, model_id, operation, retry_index + 1, category.value,
                        )
                        has_remaining_provider = any(
                            not self._breaker.is_open(self._candidate_id(candidate))
                            for candidate in ordered_providers[provider_idx + 1:]
                        )
                        allow_tool_schema_fallback = (
                            operation == "generate_with_tools"
                            and category.value == "invalid_request"
                            and has_remaining_provider
                        )
                        if not is_fallback_eligible(category) and not allow_tool_schema_fallback:
                            exc.attempts = tuple(attempts)
                            raise
                        if allow_tool_schema_fallback:
                            logger.warning(
                                "ai_gateway_tool_schema_fallback provider=%s model=%s reason=provider_invalid_request_with_tools",
                                provider.name,
                                model_id,
                            )
                            break
                        if is_retryable(category) and retry_index < max_retries:
                            await self._retry_delay(
                                retry_index,
                                base_delay=base_delay,
                                max_delay=max_delay,
                            )
                            continue
                        break  # passe au fournisseur suivant
                    else:
                        latency_ms = round((perf_counter() - started) * 1000)
                        self._breaker.record_success(candidate_id)
                        self._health.record_success(candidate_id, latency_ms)
                        usage = self._usage_for_result(provider, result)
                        attempts.append(self._attempt(
                            provider=provider,
                            operation=operation,
                            attempt_number=attempt_number,
                            success=True,
                            latency_ms=latency_ms,
                            usage=usage,
                        ))
                        logger.info(
                            "ai_gateway_success provider=%s model=%s operation=%s attempt=%d",
                            provider.name,
                            model_id,
                            operation,
                            retry_index + 1,
                        )
                        return replace(
                            result,
                            token_usage=usage.as_token_usage(),
                            attempts=tuple(attempts) + tuple(result.attempts),
                            usage=usage,
                        )

            if not attempted_any:
                logger.error("ai_gateway_all_circuits_open operation=%s", operation)
            raise AIProvidersUnavailableError(
                "Avenqo AI est temporairement indisponible. Merci de réessayer dans quelques instants.",
                attempts=tuple(attempts),
            ) from last_error
        except BaseException as exc:
            known = list(attempts)
            for attempt in getattr(exc, "attempts", ()):
                if not any(attempt is recorded for recorded in known):
                    known.append(replace(attempt, attempt_number=len(known) + 1))
            if isinstance(exc, LLMProviderError):
                exc.attempts = tuple(known)
            else:
                with suppress(AttributeError, TypeError):
                    setattr(exc, "attempts", tuple(known))
            raise

    async def generate(self, *, system_instruction: str, prompt: str) -> LLMGeneration:
        return await self._run(
            "generate",
            lambda provider: provider.generate(system_instruction=system_instruction, prompt=prompt),
        )

    async def stream(self, *, system_instruction: str, prompt: str) -> AsyncIterator[str]:
        async for event in self.stream_events(system_instruction=system_instruction, prompt=prompt):
            if event.content:
                yield event.content

    async def stream_events(
        self,
        *,
        system_instruction: str,
        prompt: str,
    ) -> AsyncIterator[LLMStreamChunk]:
        last_error: Exception | None = None
        attempts: list[LLMProviderAttempt] = []
        attempt_number = 0
        accumulated_text: list[str] = []
        for provider in self._ordered_providers("stream"):
            candidate_id = self._candidate_id(provider)
            model_id = candidate_id.partition(":")[2]
            max_retries, base_delay, max_delay = self._retry_policy(provider)
            if self._breaker.is_open(candidate_id):
                logger.info(
                    "ai_gateway_candidate_skipped provider=%s model=%s operation=stream reason=circuit_open",
                    provider.name,
                    model_id,
                )
                continue
            for retry_index in range(max_retries + 1):
                attempt_number += 1
                started = perf_counter()
                emitted_this_attempt = False
                usage: LLMUsage | None = None
                effective_prompt = prompt
                if accumulated_text:
                    prefix = "".join(accumulated_text)
                    effective_prompt = (
                        f"{prompt}\n\n"
                        "[INTERNAL CONTINUATION: The prefix below was already streamed before a transient "
                        "provider interruption. Continue seamlessly from the EXACT next character without "
                        "repeating any text already emitted.]\n"
                        f"<already_emitted>\n{prefix}\n</already_emitted>"
                    )
                try:
                    async for event in provider.stream_events(
                        system_instruction=system_instruction,
                        prompt=effective_prompt,
                    ):
                        if event.usage is not None:
                            usage = event.usage
                        if event.content:
                            emitted_this_attempt = True
                            accumulated_text.append(event.content)
                            yield LLMStreamChunk(content=event.content)
                except LLMProviderError as exc:
                    category = classify_exception(exc.__cause__ or exc)
                    latency_ms = round((perf_counter() - started) * 1000)
                    self._breaker.record_failure(candidate_id, category.value)
                    self._health.record_failure(candidate_id, category, latency_ms)
                    last_error = exc
                    failed_usage = exc.usage or usage or self._empty_usage(provider)
                    attempts.append(self._attempt(
                        provider=provider,
                        operation="stream",
                        attempt_number=attempt_number,
                        success=False,
                        latency_ms=latency_ms,
                        usage=failed_usage,
                        failure_category=category.value,
                        fallback_reason=category.value,
                        request_status="usage_unavailable" if category.value == "usage_unavailable" else "failed",
                    ))
                    if not is_fallback_eligible(category):
                        exc.attempts = tuple(attempts)
                        raise
                    if not emitted_this_attempt and is_retryable(category) and retry_index < max_retries:
                        await self._retry_delay(
                            retry_index,
                            base_delay=base_delay,
                            max_delay=max_delay,
                        )
                        continue
                    logger.warning(
                        "ai_gateway_stream_failover provider=%s model=%s category=%s prefix_chars=%d",
                        provider.name,
                        model_id,
                        category.value,
                        sum(len(c) for c in accumulated_text),
                    )
                    break
                else:
                    latency_ms = round((perf_counter() - started) * 1000)
                    self._breaker.record_success(candidate_id)
                    self._health.record_success(candidate_id, latency_ms)
                    normalized = usage or self._empty_usage(provider)
                    normalized = self._attribute_usage(normalized)
                    attempts.append(self._attempt(
                        provider=provider,
                        operation="stream",
                        attempt_number=attempt_number,
                        success=True,
                        latency_ms=latency_ms,
                        usage=normalized,
                    ))
                    yield LLMStreamChunk(usage=normalized, attempts=tuple(attempts))
                    return
        raise AIProvidersUnavailableError(
            "Avenqo AI est temporairement indisponible. Merci de réessayer dans quelques instants.",
            attempts=tuple(attempts),
        ) from last_error

    async def generate_with_tools(
        self,
        *,
        system_instruction: str,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
    ) -> LLMToolResponse:
        return await self._run(
            "generate_with_tools",
            lambda provider: provider.generate_with_tools(system_instruction=system_instruction, messages=messages, tools=tools),
        )
