from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from backend.app.ai.tools.contracts import ToolCall, ToolDefinition


@dataclass(frozen=True, slots=True)
class LLMUsage:
    """Provider-independent, billable usage returned by one model call."""

    provider: str
    model: str
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    text_input_tokens: int | None = None
    cached_text_input_tokens: int | None = None
    text_output_tokens: int | None = None
    cached_output_tokens: int = 0
    reasoning_tokens: int = 0
    audio_input_units: Decimal = Decimal("0")
    cached_audio_input_units: Decimal = Decimal("0")
    audio_output_units: Decimal = Decimal("0")
    audio_input_seconds: Decimal = Decimal("0")
    audio_idle_seconds: Decimal = Decimal("0")
    tool_calls: int = 0
    provider_request_id: str | None = None
    avenqo_request_id: str | None = None
    tenant_id: str | None = None
    user_id: str | None = None
    conversation_id: str | None = None
    agent_id: str | None = None
    module_id: str | None = None
    idempotency_key: str | None = None
    cache_creation_input_tokens: int = 0
    cache_creation_1h_input_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        # Cached input and reasoning tokens are subsets of input/output.
        return self.input_tokens + self.output_tokens

    def as_token_usage(self) -> dict[str, object]:
        return {
            "input_tokens": self.input_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "cache_creation_input_tokens": self.cache_creation_input_tokens,
            "cache_creation_1h_input_tokens": self.cache_creation_1h_input_tokens,
            "output_tokens": self.output_tokens,
            "text_input_tokens": self.text_input_tokens,
            "cached_text_input_tokens": self.cached_text_input_tokens,
            "text_output_tokens": self.text_output_tokens,
            "cached_output_tokens": self.cached_output_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "audio_input_units": str(self.audio_input_units),
            "cached_audio_input_units": str(self.cached_audio_input_units),
            "audio_output_units": str(self.audio_output_units),
            "audio_input_seconds": str(self.audio_input_seconds),
            "tool_calls": self.tool_calls,
            "provider_request_id": self.provider_request_id,
            "avenqo_request_id": self.avenqo_request_id,
            "tenant_id": self.tenant_id,
            "user_id": self.user_id,
            "conversation_id": self.conversation_id,
            "agent_id": self.agent_id,
            "module_id": self.module_id,
            "idempotency_key": self.idempotency_key,
        }


@dataclass(frozen=True, slots=True)
class LLMProviderAttempt:
    """One sequential provider attempt made for an Avenqo model operation."""

    provider: str
    model: str
    operation: str
    attempt_number: int
    success: bool
    latency_ms: int
    usage: LLMUsage
    failure_category: str | None = None
    fallback_reason: str | None = None
    request_status: str = "completed"
    provider_cost_usd: Decimal = Decimal("0")
    input_cost_per_million_usd: Decimal = Decimal("0")
    cached_input_cost_per_million_usd: Decimal = Decimal("0")
    output_cost_per_million_usd: Decimal = Decimal("0")
    cached_output_cost_per_million_usd: Decimal = Decimal("0")
    reasoning_cost_per_million_usd: Decimal = Decimal("0")
    tool_call_cost_usd: Decimal = Decimal("0")
    audio_input_cost_per_million_usd: Decimal = Decimal("0")
    cached_audio_input_cost_per_million_usd: Decimal = Decimal("0")
    audio_output_cost_per_million_usd: Decimal = Decimal("0")
    audio_input_cost_per_second_usd: Decimal = Decimal("0")
    pricing_version: str | None = None
    pricing_source: str | None = None
    pricing_effective_from: str | None = None
    credits_reserved: int = 0
    credits_charged: int = 0
    credits_released: int = 0


@dataclass(frozen=True, slots=True)
class LLMStreamChunk:
    content: str = ""
    usage: LLMUsage | None = None
    attempts: tuple[LLMProviderAttempt, ...] = ()


@dataclass(frozen=True, slots=True)
class LLMGeneration:
    content: str
    provider: str
    model: str
    token_usage: dict[str, object] = field(default_factory=dict)
    attempts: tuple[LLMProviderAttempt, ...] = ()
    usage: LLMUsage | None = None


@dataclass(frozen=True, slots=True)
class LLMMessage:
    """Message provider-agnostique d'une conversation de tool calling."""

    role: str  # "user" | "assistant" | "tool"
    content: str
    tool_call_id: str | None = None
    name: str | None = None
    # Rempli UNIQUEMENT sur un message role="assistant" qui a demandé des
    # appels d'outils : chaque provider doit rejouer ce tour exactement tel
    # que le mod\u00e8le l'a produit avant les messages role="tool" qui suivent
    # (protocole exig\u00e9 par OpenAI/Anthropic/Gemini - sans ce tour, l'appel
    # suivant est rejet\u00e9 comme invalide par les 3 fournisseurs).
    tool_calls: tuple[ToolCall, ...] = ()
    # Opaque provider protocol blocks, only for the transient tool loop.
    # Do not log, persist, or return these blocks to clients.
    anthropic_content_blocks: tuple[dict[str, Any], ...] = field(default_factory=tuple, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class LLMToolResponse:
    """Réponse d'un tour de tool calling : soit du texte, soit des appels d'outil."""

    content: str | None
    tool_calls: tuple[ToolCall, ...]
    provider: str
    model: str
    token_usage: dict[str, object] = field(default_factory=dict)
    attempts: tuple[LLMProviderAttempt, ...] = ()
    usage: LLMUsage | None = None
    # Opaque provider protocol blocks, only for the transient tool loop.
    # Do not log, persist, or return these blocks to clients.
    anthropic_content_blocks: tuple[dict[str, Any], ...] = field(default_factory=tuple, repr=False, compare=False)


__all__ = [
    "LLMGeneration",
    "LLMMessage",
    "LLMProviderAttempt",
    "LLMStreamChunk",
    "LLMToolResponse",
    "LLMUsage",
    "ToolDefinition",
    "ToolCall",
]
