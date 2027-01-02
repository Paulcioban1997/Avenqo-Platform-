"""Provider-agnostic registry for generative LLM capabilities.

This registry is intentionally separate from the tenant ML ModelRegistry.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum
from collections.abc import Iterable, Mapping, Sequence

from backend.app.ai.llm.schemas import LLMUsage
from backend.app.ai.usage.pricing import ProviderPricingCatalog, ProviderPricingEntry


class LLMCapability(StrEnum):
    TEXT = "text"
    TOOL_CALLING = "tool_calling"
    STRUCTURED_OUTPUT = "structured_output"
    REASONING = "reasoning"
    LONG_CONTEXT = "long_context"
    FAST_RESPONSE = "fast_response"
    LOW_COST = "low_cost"
    VISION = "vision"


@dataclass(frozen=True, slots=True)
class LLMModelSpec:
    provider: str
    model_id: str
    display_name: str
    capabilities: frozenset[LLMCapability]
    context_window: int
    estimated_cost_class: str
    latency_class: str
    fallback_priority: int
    enabled: bool = True
    input_cost_per_million_usd: Decimal = Decimal("0")
    cached_input_cost_per_million_usd: Decimal = Decimal("0")
    output_cost_per_million_usd: Decimal = Decimal("0")
    tool_call_cost_usd: Decimal = Decimal("0")
    cached_output_cost_per_million_usd: Decimal = Decimal("0")
    reasoning_cost_per_million_usd: Decimal = Decimal("0")
    reasoning_strength: int = 1
    modalities: frozenset[str] = frozenset({"text"})
    streaming: bool = True
    tool_calling: bool = True
    structured_output: bool = True
    max_output_tokens: int = 8192
    quality_tier: int = 2
    speed_tier: int = 2
    task_suitability: frozenset[str] = frozenset()
    request_timeout_seconds: float = 60.0
    max_retries: int = 2
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 4.0
    pricing_version: str = "default"
    pricing_source: str = "configuration"
    pricing_effective_from: str = ""
    long_context_threshold_tokens: int | None = None
    long_context_multiplier: Decimal = Decimal("1")

    def cost_for(self, usage: LLMUsage) -> Decimal:
        cached_tokens = min(usage.cached_input_tokens, usage.input_tokens)
        uncached_tokens = max(usage.input_tokens - cached_tokens, 0)
        writes = min(max(usage.cache_creation_input_tokens, 0), uncached_tokens)
        writes_1h = min(max(usage.cache_creation_1h_input_tokens, 0), writes)
        uncached_tokens -= writes
        mult = (
            self.long_context_multiplier
            if self.long_context_threshold_tokens is not None
            and usage.input_tokens >= self.long_context_threshold_tokens
            and self.long_context_multiplier > 1
            else Decimal("1")
        )
        token_cost = (
            (
                Decimal(uncached_tokens) * self.input_cost_per_million_usd
                + Decimal(writes - writes_1h) * self.input_cost_per_million_usd * Decimal("1.25")
                + Decimal(writes_1h) * self.input_cost_per_million_usd * Decimal("2")
                + Decimal(cached_tokens) * self.cached_input_cost_per_million_usd
                + Decimal(usage.output_tokens) * self.output_cost_per_million_usd
            )
            * mult
        ) / Decimal(1_000_000)
        return token_cost + Decimal(usage.tool_calls) * self.tool_call_cost_usd


_DEFAULT_RATES: dict[tuple[str, str], dict[str, str]] = {
    ("gemini", "gemini-3.5-flash-lite"): {
        "input_cost_per_million_usd": "0.30",
        "cached_input_cost_per_million_usd": "0.03",
        "output_cost_per_million_usd": "2.50",
        "tool_call_cost_usd": "0",
    },
    ("anthropic", "claude-sonnet-4-6"): {
        "input_cost_per_million_usd": "3.00",
        "cached_input_cost_per_million_usd": "0.30",
        "output_cost_per_million_usd": "15.00",
        "tool_call_cost_usd": "0",
    },
    ("anthropic", "claude-sonnet-5-6"): {
        "input_cost_per_million_usd": "2.00",
        "cached_input_cost_per_million_usd": "0.10",
        "output_cost_per_million_usd": "10.00",
        "tool_call_cost_usd": "0",
    },
    ("gemini", "gemini-2.5-flash"): {
        "input_cost_per_million_usd": "0.30",
        "cached_input_cost_per_million_usd": "0.03",
        "output_cost_per_million_usd": "2.50",
        "tool_call_cost_usd": "0",
    },
    ("openai", "gpt-4o-mini"): {
        "input_cost_per_million_usd": "0.15",
        "cached_input_cost_per_million_usd": "0.075",
        "output_cost_per_million_usd": "0.60",
        "tool_call_cost_usd": "0",
    },
    ("openai", "gpt-4o"): {
        "input_cost_per_million_usd": "2.50",
        "cached_input_cost_per_million_usd": "1.25",
        "output_cost_per_million_usd": "10.00",
        "tool_call_cost_usd": "0",
    },
    ("gemini", "gemini-2.0-flash"): {
        "input_cost_per_million_usd": "0.10",
        "cached_input_cost_per_million_usd": "0.025",
        "output_cost_per_million_usd": "0.40",
        "tool_call_cost_usd": "0",
    },
    ("anthropic", "claude-3-5-haiku-20241022"): {
        "input_cost_per_million_usd": "0.80",
        "cached_input_cost_per_million_usd": "0.08",
        "output_cost_per_million_usd": "4.00",
        "tool_call_cost_usd": "0",
    },
    ("anthropic", "claude-3-5-sonnet-20241022"): {
        "input_cost_per_million_usd": "3.00",
        "cached_input_cost_per_million_usd": "0.30",
        "output_cost_per_million_usd": "15.00",
        "tool_call_cost_usd": "0",
    },
    ("gemini", "gemini-flash-latest"): {
        "input_cost_per_million_usd": "0.10",
        "cached_input_cost_per_million_usd": "0.025",
        "output_cost_per_million_usd": "0.40",
        "tool_call_cost_usd": "0",
    },
    ("gemini", "gemini-1.5-flash"): {
        "input_cost_per_million_usd": "0.075",
        "cached_input_cost_per_million_usd": "0.01875",
        "output_cost_per_million_usd": "0.30",
        "tool_call_cost_usd": "0",
    },
    ("openai", "gpt-6-luna"): {
        "input_cost_per_million_usd": "0.10",
        "cached_input_cost_per_million_usd": "0.025",
        "output_cost_per_million_usd": "0.50",
        "tool_call_cost_usd": "0",
    },
    ("openai", "gpt-6-1-sol"): {
        "input_cost_per_million_usd": "2.00",
        "cached_input_cost_per_million_usd": "0.50",
        "output_cost_per_million_usd": "10.00",
        "tool_call_cost_usd": "0",
    },
    ("openai", "gpt-6-sol"): {
        "input_cost_per_million_usd": "2.00",
        "cached_input_cost_per_million_usd": "0.50",
        "output_cost_per_million_usd": "10.00",
        "tool_call_cost_usd": "0",
    },
    ("openai", "gpt-6.2-astra"): {
        "input_cost_per_million_usd": "8.00",
        "cached_input_cost_per_million_usd": "0.40",
        "output_cost_per_million_usd": "40.00",
        "tool_call_cost_usd": "0",
    },
    ("openai", "gpt-6.2-sol"): {
        "input_cost_per_million_usd": "2.00",
        "cached_input_cost_per_million_usd": "0.10",
        "output_cost_per_million_usd": "10.00",
        "tool_call_cost_usd": "0",
    },
    ("anthropic", "claude-haiku-5-5"): {
        "input_cost_per_million_usd": "0.10",
        "cached_input_cost_per_million_usd": "0.01",
        "output_cost_per_million_usd": "0.50",
        "tool_call_cost_usd": "0",
    },
    ("anthropic", "claude-5-5-haiku"): {
        "input_cost_per_million_usd": "0.10",
        "cached_input_cost_per_million_usd": "0.01",
        "output_cost_per_million_usd": "0.50",
        "tool_call_cost_usd": "0",
    },
    ("gemini", "gemini-3.1-flash-lite"): {
        "input_cost_per_million_usd": "0.25",
        "cached_input_cost_per_million_usd": "0.05",
        "output_cost_per_million_usd": "1.50",
        "tool_call_cost_usd": "0",
    },
    ("gemini", "gemini-3.8-flash"): {
        "input_cost_per_million_usd": "0.75",
        "cached_input_cost_per_million_usd": "0.075",
        "output_cost_per_million_usd": "3.75",
        "tool_call_cost_usd": "0",
    },
    ("gemini", "gemini-2.5-pro"): {
        "input_cost_per_million_usd": "1.25",
        "cached_input_cost_per_million_usd": "0.125",
        "output_cost_per_million_usd": "10.00",
        "tool_call_cost_usd": "0",
    },
    ("openai", "gpt-5.4-mini"): {
        "input_cost_per_million_usd": "0.25",
        "cached_input_cost_per_million_usd": "0.0625",
        "output_cost_per_million_usd": "2.00",
        "tool_call_cost_usd": "0",
    },
    ("openai", "gpt-5.4"): {
        "input_cost_per_million_usd": "2.50",
        "cached_input_cost_per_million_usd": "0.625",
        "output_cost_per_million_usd": "15.00",
        "tool_call_cost_usd": "0",
    },
    ("openai", "gpt-6.3-astra"): {
        "input_cost_per_million_usd": "8.00",
        "cached_input_cost_per_million_usd": "0.40",
        "output_cost_per_million_usd": "40.00",
        "tool_call_cost_usd": "0",
    },
    ("anthropic", "claude-opus-5-6"): {
        "input_cost_per_million_usd": "4.00",
        "cached_input_cost_per_million_usd": "0.20",
        "output_cost_per_million_usd": "20.00",
        "tool_call_cost_usd": "0",
    },
    ("xai", "grok-4.7"): {
        "input_cost_per_million_usd": "2.00",
        "cached_input_cost_per_million_usd": "0.50",
        "output_cost_per_million_usd": "6.00",
        "tool_call_cost_usd": "0",
    },
    ("xai", "grok-4.6"): {
        "input_cost_per_million_usd": "2.00",
        "cached_input_cost_per_million_usd": "0.50",
        "output_cost_per_million_usd": "6.00",
        "tool_call_cost_usd": "0",
    },
    ("xai", "grok-4.5"): {
        "input_cost_per_million_usd": "2.00",
        "cached_input_cost_per_million_usd": "0.30",
        "output_cost_per_million_usd": "6.00",
        "tool_call_cost_usd": "0",
    },
    ("xai", "grok-4.3"): {
        "input_cost_per_million_usd": "1.25",
        "cached_input_cost_per_million_usd": "0.20",
        "output_cost_per_million_usd": "2.50",
        "tool_call_cost_usd": "0",
    },
    ("xai", "grok-4.20-0309-non-reasoning"): {
        "input_cost_per_million_usd": "1.25",
        "cached_input_cost_per_million_usd": "0.25",
        "output_cost_per_million_usd": "2.50",
        "tool_call_cost_usd": "0",
    },
    ("xai", "grok-4.20-0309-reasoning"): {
        "input_cost_per_million_usd": "1.50",
        "cached_input_cost_per_million_usd": "0.35",
        "output_cost_per_million_usd": "4.00",
        "tool_call_cost_usd": "0",
    },
    ("xai", "grok-4.20-beta"): {
        "input_cost_per_million_usd": "1.25",
        "cached_input_cost_per_million_usd": "0.25",
        "output_cost_per_million_usd": "2.50",
        "tool_call_cost_usd": "0",
    },
}

_KNOWN_MODEL_PROFILES: dict[tuple[str, str], dict[str, object]] = {
    ("gemini", "gemini-3.5-flash-lite"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "long_context", "reasoning"],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration", "business_reasoning"],
        "pricing_source": "https://ai.google.dev/gemini-api/docs/pricing",
        "pricing_version": "gemini-3.5-flash-lite-standard-text-2026-10-03",
        "pricing_effective_from": "2026-10-03",
    },
    ("anthropic", "claude-sonnet-4-6"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context"],
        "context_window": 1_000_000,
        "max_output_tokens": 128_000,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://platform.claude.com/docs/en/about-claude/pricing",
        "pricing_version": "claude-sonnet-4-6-standard-2026-10-03",
        "pricing_effective_from": "2026-10-03",
    },
    ("anthropic", "claude-sonnet-5-6"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context"],
        "context_window": 1_000_000,
        "max_output_tokens": 128_000,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://platform.claude.com/docs/en/about-claude/pricing",
        "pricing_version": "claude-sonnet-5-6-standard-2026-12-21",
        "pricing_effective_from": "2026-12-21",
    },
    ("gemini", "gemini-2.5-flash"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "long_context", "reasoning"],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration", "business_reasoning"],
        "pricing_source": "https://ai.google.dev/gemini-api/docs/pricing",
        "pricing_version": "gemini-2.5-flash-standard-text-2026-10-03",
        "pricing_effective_from": "2026-10-03",
    },
    ("openai", "gpt-4o-mini"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "reasoning"],
        "context_window": 128_000,
        "max_output_tokens": 16_384,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration"],
        "pricing_source": "https://developers.openai.com/api/docs/pricing",
        "pricing_version": "gpt-4o-mini-standard-text-2026-10-01",
        "pricing_effective_from": "2026-10-01",
    },
    ("openai", "gpt-4o"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context"],
        "context_window": 128_000,
        "max_output_tokens": 16_384,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["classification", "extraction", "business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://developers.openai.com/api/docs/pricing",
        "pricing_version": "gpt-4o-standard-text-2026-10-01",
        "pricing_effective_from": "2026-10-01",
    },
    ("gemini", "gemini-2.0-flash"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "long_context", "reasoning", "vision"],
        "context_window": 1_048_576,
        "max_output_tokens": 8_192,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration", "business_reasoning"],
        "pricing_source": "https://ai.google.dev/gemini-api/docs/pricing",
        "pricing_version": "gemini-2.0-flash-standard-text-2026-10-01",
        "pricing_effective_from": "2026-10-01",
    },
    ("anthropic", "claude-3-5-haiku-20241022"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "reasoning"],
        "context_window": 200_000,
        "max_output_tokens": 8_192,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration"],
        "pricing_source": "https://platform.claude.com/docs/en/about-claude/pricing",
        "pricing_version": "claude-3-5-haiku-20241022-standard-2026-10-01",
        "pricing_effective_from": "2026-10-01",
    },
    ("anthropic", "claude-3-5-sonnet-20241022"): {
        "enabled": False,
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context"],
        "context_window": 200_000,
        "max_output_tokens": 8_192,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://platform.claude.com/docs/en/about-claude/pricing",
        "pricing_version": "claude-3-5-sonnet-20241022-standard-2026-10-01",
        "pricing_effective_from": "2026-10-01",
    },
    ("gemini", "gemini-flash-latest"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "long_context", "reasoning", "vision"],
        "context_window": 1_000_000,
        "max_output_tokens": 8_192,
        "quality_tier": 1,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration", "business_reasoning"],
        "pricing_source": "https://ai.google.dev/gemini-api/docs/pricing",
        "pricing_version": "gemini-flash-latest-standard-text-2026-10-01",
        "pricing_effective_from": "2026-10-01",
    },
    ("gemini", "gemini-1.5-flash"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost"],
        "context_window": 1_000_000,
        "max_output_tokens": 8_192,
        "quality_tier": 1,
        "speed_tier": 1,
        "fallback_priority": 999,
        "task_suitability": ["classification", "extraction"],
        "pricing_source": "https://ai.google.dev/gemini-api/docs/pricing",
        "pricing_version": "gemini-1.5-flash-legacy-2026-10-01",
        "pricing_effective_from": "2026-10-01",
    },
    ("openai", "gpt-6-luna"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "long_context", "vision"],
        "context_window": 1_048_576,
        "max_output_tokens": 16_384,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration"],
        "pricing_source": "https://openai.com/api/",
        "pricing_version": "gpt-6-luna-standard-2026-10",
        "pricing_effective_from": "2026-10-01",
    },
    ("openai", "gpt-6-1-sol"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context", "vision"],
        "context_window": 1_048_576,
        "max_output_tokens": 32_768,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://openai.com/api/",
        "pricing_version": "gpt-6-1-sol-standard-2026-10",
        "pricing_effective_from": "2026-10-01",
    },
    ("openai", "gpt-6-sol"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context", "vision"],
        "context_window": 1_048_576,
        "max_output_tokens": 32_768,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://openai.com/api/",
        "pricing_version": "gpt-6-sol-standard-2026-10",
        "pricing_effective_from": "2026-10-01",
    },
    ("openai", "gpt-6.2-astra"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context", "vision"],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "quality_tier": 4,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration", "performance_coaching"],
        "pricing_source": "https://openai.com/api/",
        "pricing_version": "gpt-6.2-astra-frontier-2026-11",
        "pricing_effective_from": "2026-11-01",
    },
    ("openai", "gpt-6.2-sol"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context", "vision", "fast_response"],
        "context_window": 1_048_576,
        "max_output_tokens": 32_768,
        "quality_tier": 3,
        "speed_tier": 1,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://openai.com/api/",
        "pricing_version": "gpt-6.2-sol-standard-2026-11",
        "pricing_effective_from": "2026-11-01",
    },
    ("anthropic", "claude-haiku-5-5"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "long_context", "reasoning", "vision"],
        "context_window": 1_000_000,
        "max_output_tokens": 128_000,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration"],
        "pricing_source": "https://www.anthropic.com/claude/haiku",
        "pricing_version": "claude-haiku-5-5-standard-2026-10-07",
        "pricing_effective_from": "2026-10-07",
    },
    ("anthropic", "claude-5-5-haiku"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "long_context", "reasoning", "vision"],
        "context_window": 1_000_000,
        "max_output_tokens": 128_000,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration"],
        "pricing_source": "https://www.anthropic.com/claude/haiku",
        "pricing_version": "claude-5-5-haiku-standard-2026-10-07",
        "pricing_effective_from": "2026-10-07",
    },
    ("gemini", "gemini-3.1-flash-lite"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "long_context"],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration"],
        "pricing_source": "https://ai.google.dev/gemini-api/docs/pricing",
        "pricing_version": "gemini-3.1-flash-lite-standard-2026-10",
        "pricing_effective_from": "2026-10-01",
    },
    ("gemini", "gemini-3.8-flash"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context", "vision"],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "quality_tier": 3,
        "speed_tier": 1,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://ai.google.dev/gemini-api/docs/pricing",
        "pricing_version": "gemini-3.8-flash-intro-2026-10",
        "pricing_effective_from": "2026-10-01",
    },
    ("gemini", "gemini-2.5-pro"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context", "vision"],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "quality_tier": 4,
        "speed_tier": 2,
        "task_suitability": ["business_reasoning", "tool_orchestration"],
        "pricing_source": "https://ai.google.dev/gemini-api/docs/pricing",
        "pricing_version": "gemini-2.5-pro-standard-2026-10",
        "pricing_effective_from": "2026-10-01",
    },
    ("openai", "gpt-5.4-mini"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "long_context", "vision"],
        "context_window": 400_000,
        "max_output_tokens": 32_768,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration"],
        "pricing_source": "https://developers.openai.com/api/docs/pricing",
        "pricing_version": "gpt-5.4-mini-standard-2026-03",
        "pricing_effective_from": "2026-03-17",
    },
    ("openai", "gpt-5.4"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context", "vision"],
        "context_window": 400_000,
        "max_output_tokens": 32_768,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://developers.openai.com/api/docs/pricing",
        "pricing_version": "gpt-5.4-standard-2026-03",
        "pricing_effective_from": "2026-03-05",
    },
    ("openai", "gpt-6.3-astra"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context", "vision"],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "quality_tier": 4,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration", "performance_coaching"],
        "pricing_source": "https://openai.com/api/",
        "pricing_version": "gpt-6.3-astra-frontier-2026-12",
        "pricing_effective_from": "2026-12-01",
    },
    ("anthropic", "claude-opus-5-6"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context", "vision"],
        "context_window": 1_000_000,
        "max_output_tokens": 128_000,
        "quality_tier": 4,
        "speed_tier": 2,
        "task_suitability": ["business_reasoning", "tool_orchestration"],
        "pricing_source": "https://platform.claude.com/docs/en/about-claude/pricing",
        "pricing_version": "claude-opus-5-6-standard-2027-01-01",
        "pricing_effective_from": "2027-01-01",
    },
    ("xai", "grok-4.7"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context"],
        "context_window": 256_000,
        "max_output_tokens": 32_768,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://docs.x.ai/docs/models",
        "pricing_version": "grok-4.7-standard-2027-01-01",
        "pricing_effective_from": "2027-01-01",
        "long_context_threshold_tokens": 200_000,
        "long_context_multiplier": "2",
    },
    ("xai", "grok-4.6"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context"],
        "context_window": 256_000,
        "max_output_tokens": 32_768,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://docs.x.ai/docs/models",
        "pricing_version": "grok-4.6-standard-2026-12",
        "pricing_effective_from": "2026-12-01",
    },
    ("xai", "grok-4.5"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context"],
        "context_window": 256_000,
        "max_output_tokens": 16_384,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["business_question", "business_reasoning", "tool_orchestration"],
        "pricing_source": "https://docs.x.ai/docs/models",
        "pricing_version": "grok-4.5-standard-2027-01-01",
        "pricing_effective_from": "2027-01-01",
    },
    ("xai", "grok-4.3"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "long_context"],
        "context_window": 256_000,
        "max_output_tokens": 16_384,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration"],
        "pricing_source": "https://docs.x.ai/docs/models",
        "pricing_version": "grok-4.3-standard-2027-01-01",
        "pricing_effective_from": "2027-01-01",
    },
    ("xai", "grok-4.20-0309-non-reasoning"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "long_context"],
        "context_window": 256_000,
        "max_output_tokens": 16_384,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration"],
        "pricing_source": "https://docs.x.ai/docs/models",
        "pricing_version": "grok-4.20-0309-nr-2026-12",
        "pricing_effective_from": "2026-12-01",
    },
    ("xai", "grok-4.20-0309-reasoning"): {
        "capabilities": ["text", "tool_calling", "structured_output", "reasoning", "long_context"],
        "context_window": 256_000,
        "max_output_tokens": 32_768,
        "quality_tier": 3,
        "speed_tier": 2,
        "task_suitability": ["business_reasoning", "tool_orchestration"],
        "pricing_source": "https://docs.x.ai/docs/models",
        "pricing_version": "grok-4.20-0309-r-2026-12",
        "pricing_effective_from": "2026-12-01",
    },
    ("xai", "grok-4.20-beta"): {
        "capabilities": ["text", "tool_calling", "structured_output", "fast_response", "low_cost", "long_context"],
        "context_window": 256_000,
        "max_output_tokens": 16_384,
        "quality_tier": 2,
        "speed_tier": 1,
        "task_suitability": ["classification", "extraction", "business_question", "tool_orchestration"],
        "pricing_source": "https://docs.x.ai/docs/models",
        "pricing_version": "grok-4.20-beta-2026-12",
        "pricing_effective_from": "2026-12-01",
    },
}


# Exact provider response aliases observed in certification; never infer aliases
# by stripping arbitrary version suffixes or crossing provider boundaries.
_MODEL_RESPONSE_ALIASES = {
    ("openai", "gpt-5.4-mini-2026-03-17"): "gpt-5.4-mini",
}
for (_provider, _snapshot), _canonical in _MODEL_RESPONSE_ALIASES.items():
    _KNOWN_MODEL_PROFILES[(_provider, _snapshot)] = dict(
        _KNOWN_MODEL_PROFILES[(_provider, _canonical)]
    )
    _DEFAULT_RATES[(_provider, _snapshot)] = dict(
        _DEFAULT_RATES[(_provider, _canonical)]
    )


def _configured_values(
    provider: str,
    model_id: str,
    overrides: Mapping[str, Mapping[str, object]] | None,
) -> Mapping[str, object]:
    if not overrides:
        return {}
    return (
        overrides.get(f"{provider}:{model_id}")
        or overrides.get(model_id)
        or overrides.get(f"{provider}:{_MODEL_RESPONSE_ALIASES.get((provider, model_id), model_id)}")
        or overrides.get(_MODEL_RESPONSE_ALIASES.get((provider, model_id), model_id))
        or overrides.get(provider)
        or {}
    )


def _decimal_value(values: Mapping[str, object], key: str, default: str) -> Decimal:
    value = Decimal(str(values.get(key, default)))
    if value < 0:
        raise ValueError(f"Model rate '{key}' cannot be negative")
    return value


def _enabled_value(values: Mapping[str, object], key: str = "enabled") -> bool:
    value = values.get(key, True)
    if isinstance(value, str):
        return value.strip().casefold() in {"1", "true", "yes", "on"}
    return bool(value)


def _int_value(values: Mapping[str, object], key: str, default: int = 0) -> int:
    val = values.get(key)
    return int(str(val if val is not None else default))


def _float_value(values: Mapping[str, object], key: str, default: float = 0.0) -> float:
    val = values.get(key)
    return float(str(val if val is not None else default))


def model_spec(
    provider: str,
    model_id: str,
    overrides: Mapping[str, Mapping[str, object]] | None = None,
    metadata: Mapping[str, object] | None = None,
) -> LLMModelSpec:
    provider = provider.casefold()
    profile = dict(_KNOWN_MODEL_PROFILES.get((provider, model_id), {}))
    if metadata:
        profile.update(metadata)
    if not profile:
        raise ValueError(
            f"Model '{provider}:{model_id}' requires explicit capability and limit metadata"
        )
    required_profile = {"capabilities", "context_window", "max_output_tokens"}
    missing = required_profile - profile.keys()
    if missing:
        raise ValueError(
            f"Model '{provider}:{model_id}' is missing metadata: {', '.join(sorted(missing))}"
        )
    configured = _configured_values(provider, model_id, overrides)
    if provider == "vertex":
        required_rates = {
            "input_cost_per_million_usd",
            "cached_input_cost_per_million_usd",
            "output_cost_per_million_usd",
            "reasoning_cost_per_million_usd",
        }
        if any(key not in configured and key not in profile for key in required_rates):
            raise ValueError("Vertex requires explicit pricing; unknown rates are not free")
        if any(not profile.get(key) for key in ("pricing_source", "pricing_version", "pricing_effective_from")):
            raise ValueError("Vertex requires versioned pricing provenance")
        if any(Decimal(str(configured.get(key, profile.get(key)))) <= 0 for key in ("input_cost_per_million_usd", "output_cost_per_million_usd")):
            raise ValueError("Vertex requires positive input and output pricing")
        if Decimal(str(configured.get("reasoning_cost_per_million_usd", profile.get("reasoning_cost_per_million_usd")))) != 0:
            raise ValueError("Vertex reasoning is included in output tokens and must not be charged twice")
    rate_kwargs = {
        "enabled": _enabled_value(configured) if "enabled" in configured else _enabled_value(profile),
        "input_cost_per_million_usd": _decimal_value(
            configured,
            "input_cost_per_million_usd",
            str(profile.get("input_cost_per_million_usd", _DEFAULT_RATES.get((provider, model_id), {}).get("input_cost_per_million_usd", "0"))),
        ),
        "cached_input_cost_per_million_usd": _decimal_value(
            configured,
            "cached_input_cost_per_million_usd",
            str(profile.get("cached_input_cost_per_million_usd", _DEFAULT_RATES.get((provider, model_id), {}).get("cached_input_cost_per_million_usd", "0"))),
        ),
        "output_cost_per_million_usd": _decimal_value(
            configured,
            "output_cost_per_million_usd",
            str(profile.get("output_cost_per_million_usd", _DEFAULT_RATES.get((provider, model_id), {}).get("output_cost_per_million_usd", "0"))),
        ),
        "tool_call_cost_usd": _decimal_value(
            configured,
            "tool_call_cost_usd",
            str(profile.get("tool_call_cost_usd", _DEFAULT_RATES.get((provider, model_id), {}).get("tool_call_cost_usd", "0"))),
        ),
        "cached_output_cost_per_million_usd": _decimal_value(
            configured,
            "cached_output_cost_per_million_usd",
            str(profile.get("cached_output_cost_per_million_usd", "0")),
        ),
        "reasoning_cost_per_million_usd": _decimal_value(
            configured,
            "reasoning_cost_per_million_usd",
            str(profile.get("reasoning_cost_per_million_usd", "0")),
        ),
    }
    raw_capabilities = profile.get("capabilities")
    capabilities_list = (
        raw_capabilities
        if isinstance(raw_capabilities, (list, tuple, set, frozenset))
        else ()
    )
    capabilities = frozenset(LLMCapability(str(value)) for value in capabilities_list)
    raw_modalities = profile.get("modalities", ("text",))
    modalities_list = (
        raw_modalities
        if isinstance(raw_modalities, (list, tuple, set, frozenset))
        else ("text",)
    )
    raw_suitability = profile.get("task_suitability", ())
    suitability_list = (
        raw_suitability
        if isinstance(raw_suitability, (list, tuple, set, frozenset))
        else ()
    )
    # Fail closed on paid providers for known catalog models or explicit non-positive pricing overrides.
    explicit_price_keys = {"input_cost_per_million_usd", "output_cost_per_million_usd"}
    has_explicit_price = bool(
        (provider, model_id) in _KNOWN_MODEL_PROFILES
        or (explicit_price_keys & set(configured.keys()))
        or (metadata and (explicit_price_keys & set(metadata.keys())))
    )
    if provider in {"openai", "anthropic", "gemini", "xai", "vertex"} and has_explicit_price:
        if rate_kwargs["input_cost_per_million_usd"] <= 0 or rate_kwargs["output_cost_per_million_usd"] <= 0:
            raise ValueError(
                f"Paid provider model '{provider}:{model_id}' requires positive input and output pricing."
            )
    raw_lc_threshold = configured.get("long_context_threshold_tokens", profile.get("long_context_threshold_tokens"))
    lc_threshold = int(str(raw_lc_threshold)) if raw_lc_threshold is not None else None
    lc_mult = Decimal(str(configured.get("long_context_multiplier", profile.get("long_context_multiplier", "1"))))
    return LLMModelSpec(
        provider=provider,
        model_id=model_id,
        display_name=str(profile.get("display_name", provider)),
        capabilities=capabilities,
        context_window=_int_value(profile, "context_window"),
        estimated_cost_class=str(profile.get("estimated_cost_class", "unknown")),
        latency_class=str(profile.get("latency_class", "medium")),
        fallback_priority=_int_value(profile, "fallback_priority", 0),
        reasoning_strength=_int_value(profile, "reasoning_strength", 1),
        modalities=frozenset(str(value) for value in modalities_list),
        streaming=bool(profile.get("streaming", True)),
        tool_calling=bool(profile.get("tool_calling", LLMCapability.TOOL_CALLING in capabilities)),
        structured_output=bool(profile.get("structured_output", LLMCapability.STRUCTURED_OUTPUT in capabilities)),
        max_output_tokens=_int_value(profile, "max_output_tokens"),
        quality_tier=_int_value(profile, "quality_tier", 1),
        speed_tier=_int_value(profile, "speed_tier", 2),
        task_suitability=frozenset(str(value) for value in suitability_list),
        request_timeout_seconds=_float_value(profile, "request_timeout_seconds", 60.0),
        max_retries=_int_value(profile, "max_retries", 2),
        base_delay_seconds=_float_value(profile, "base_delay_seconds", 0.5),
        max_delay_seconds=_float_value(profile, "max_delay_seconds", 4.0),
        pricing_version=str(profile.get("pricing_version", "default")),
        pricing_source=str(profile.get("pricing_source", "configuration")),
        pricing_effective_from=str(profile.get("pricing_effective_from", "")),
        long_context_threshold_tokens=lc_threshold,
        long_context_multiplier=lc_mult,
        **rate_kwargs,
    )


class LLMModelRegistry:
    """Registry of enabled, provider-neutral model capability definitions."""

    def __init__(self, specs: Iterable[LLMModelSpec] = ()) -> None:
        self._specs: dict[tuple[str, str], LLMModelSpec] = {}
        for spec in specs:
            self.register(spec)

    def register(self, spec: LLMModelSpec) -> None:
        key = (spec.provider.casefold(), spec.model_id)
        if key in self._specs:
            raise ValueError(f"Model '{key[0]}:{key[1]}' is already registered")
        if spec.context_window < 1 or spec.max_output_tokens < 1:
            raise ValueError("Model token limits must be positive")
        if spec.request_timeout_seconds <= 0 or spec.max_retries < 0:
            raise ValueError("Model timeout and retry policy are invalid")
        self._specs[key] = spec

    def get(self, provider_id: str, model_id: str) -> LLMModelSpec | None:
        return self._specs.get((provider_id.casefold(), model_id))

    def list_all(self, *, enabled_only: bool = False) -> tuple[LLMModelSpec, ...]:
        items = tuple(self._specs.values())
        return tuple(spec for spec in items if spec.enabled) if enabled_only else items

    def list_for_provider(
        self,
        provider_id: str,
        *,
        enabled_only: bool = False,
    ) -> tuple[LLMModelSpec, ...]:
        return tuple(
            spec for spec in self.list_all(enabled_only=enabled_only)
            if spec.provider.casefold() == provider_id.casefold()
        )


class LLMRateCard:
    """Single source of model prices used for routing and historical metering."""

    def __init__(self, specs: Mapping[tuple[str, str], LLMModelSpec]) -> None:
        self._specs = dict(specs)
        self._pricing = ProviderPricingCatalog(
            ProviderPricingEntry(
                provider_id=spec.provider,
                model_id=spec.model_id,
                input_cost_per_million_usd=spec.input_cost_per_million_usd,
                cached_input_cost_per_million_usd=spec.cached_input_cost_per_million_usd,
                output_cost_per_million_usd=spec.output_cost_per_million_usd,
                cached_output_cost_per_million_usd=spec.cached_output_cost_per_million_usd,
                reasoning_cost_per_million_usd=spec.reasoning_cost_per_million_usd,
                tool_call_cost_usd=spec.tool_call_cost_usd,
                long_context_threshold_tokens=spec.long_context_threshold_tokens,
                long_context_multiplier=spec.long_context_multiplier,
                version=spec.pricing_version,
                effective_from=(
                    date.fromisoformat(spec.pricing_effective_from)
                    if spec.pricing_effective_from
                    else date.min
                ),
                source=spec.pricing_source,
            )
            for spec in self._specs.values()
        )

    @classmethod
    def from_models(
        cls,
        models: Mapping[str, str | Sequence[str]],
        overrides: Mapping[str, Mapping[str, object]] | None = None,
        metadata: Mapping[str, Mapping[str, object]] | None = None,
    ) -> "LLMRateCard":
        specs = {}
        for provider, model_ids in models.items():
            ids = (model_ids,) if isinstance(model_ids, str) else tuple(model_ids)
            for model_id in ids:
                key = f"{provider.casefold()}:{model_id}"
                specs[(provider.casefold(), model_id)] = model_spec(
                    provider,
                    model_id,
                    overrides,
                    (metadata or {}).get(key),
                )
        return cls(specs)

    @classmethod
    def from_specs(cls, specs: Iterable[LLMModelSpec]) -> "LLMRateCard":
        return cls({(spec.provider.casefold(), spec.model_id): spec for spec in specs})

    def spec_for(self, provider: str, model_id: str) -> LLMModelSpec:
        key = (provider.casefold(), model_id)
        exact = self._specs.get(key)
        if exact is not None:
            return exact
        canonical = _MODEL_RESPONSE_ALIASES.get(key)
        if canonical is not None:
            configured = self._specs.get((key[0], canonical))
            if configured is not None:
                return replace(configured, model_id=model_id)
        return model_spec(provider, model_id)

    def get(self, provider: str, model_id: str) -> LLMModelSpec | None:
        return self._specs.get((provider.casefold(), model_id))

    def specs_for_provider(self, provider: str) -> tuple[LLMModelSpec, ...]:
        return tuple(
            spec for (provider_code, _), spec in self._specs.items()
            if provider_code == provider.casefold()
        )

    def cost_for(self, usage: LLMUsage) -> Decimal:
        return self.pricing_for(usage.provider, usage.model).cost_for(usage)

    def pricing_for(self, provider: str, model_id: str) -> ProviderPricingEntry:
        try:
            return self._pricing.lookup(provider, model_id)
        except LookupError:
            canonical = _MODEL_RESPONSE_ALIASES.get((provider.casefold(), model_id))
            if canonical is not None:
                return self._pricing.lookup(provider, canonical)
            candidates = self.specs_for_provider(provider)
            if len(candidates) != 1:
                raise
            return self._pricing.lookup(provider, candidates[0].model_id)
