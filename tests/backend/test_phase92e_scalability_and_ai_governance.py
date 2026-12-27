"""Phase 9.2E — scalability (single-flight cache, 503 pool overload) & 4-provider AI governance."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

from backend.app.ai.llm.base import LLMProvider
from backend.app.ai.llm.circuit_breaker import ProviderCircuitBreaker
from backend.app.ai.llm.exceptions import AIProvidersUnavailableError, LLMProviderError
from backend.app.ai.llm.failure_classification import FailureCategory, classify_exception, is_fallback_eligible
from backend.app.ai.llm.gateway import AvenqoAIGateway
from backend.app.ai.llm.health import ProviderHealthRegistry
from backend.app.ai.llm.model_registry import model_spec
from backend.app.ai.llm.provider_controls import get_provider_controls
from backend.app.ai.llm.schemas import LLMGeneration, LLMStreamChunk, LLMUsage
from backend.app.ai.llm.xai_provider import XAIProvider, _raise_for_xai_status
from backend.app.core.cache import TenantMemoryCache
from backend.app.core.exception_handlers import register_exception_handlers
from backend.app.core.platform_privacy import enforce_platform_route


# --------------------------------------------------------------------------- cache


def test_get_or_compute_single_flight_computes_once_under_50_threads() -> None:
    cache = TenantMemoryCache(default_ttl_seconds=30)
    calls: list[int] = []
    barrier = threading.Barrier(50)

    def compute() -> dict[str, int]:
        calls.append(1)
        time.sleep(0.2)
        return {"value": 42}

    results: list[object] = []

    def worker() -> None:
        barrier.wait()
        results.append(cache.get_or_compute("ns", "tenant-a", "k", compute, ttl_seconds=30))

    threads = [threading.Thread(target=worker) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1
    assert results == [{"value": 42}] * 50
    assert cache.get_metrics()["inflight_coalesced"] >= 1


def test_get_or_compute_isolates_tenants() -> None:
    cache = TenantMemoryCache()
    a = cache.get_or_compute("ns", "tenant-a", "k", lambda: "A")
    b = cache.get_or_compute("ns", "tenant-b", "k", lambda: "B")
    assert (a, b) == ("A", "B")
    assert cache.get("ns", "tenant-a", "k") == "A"
    assert cache.get("ns", "tenant-b", "k") == "B"


def test_get_or_compute_leader_failure_does_not_block_followers() -> None:
    cache = TenantMemoryCache()

    def boom() -> str:
        raise RuntimeError("leader failed")

    with pytest.raises(RuntimeError):
        cache.get_or_compute("ns", "t", "k", boom)
    assert cache.get_or_compute("ns", "t", "k", lambda: "ok") == "ok"


def test_coalesce_serializes_identical_concurrent_blocks() -> None:
    cache = TenantMemoryCache()
    computed: list[int] = []
    barrier = threading.Barrier(20)

    def worker() -> None:
        barrier.wait()
        with cache.coalesce("ns", "t", "k"):
            if cache.get("ns", "t", "value") is None:
                computed.append(1)
                time.sleep(0.15)
                cache.set("ns", "t", "value", "done")

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(computed) == 1


# --------------------------------------------------------------------------- 503


def test_db_pool_timeout_returns_503_with_retry_after_not_500() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/boom")
    def boom() -> None:
        raise SQLAlchemyTimeoutError("QueuePool limit reached")

    response = TestClient(app, raise_server_exceptions=False).get("/boom")
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "2"
    assert response.json()["code"] == "db_pool_busy"
    assert "QueuePool" not in response.text


# --------------------------------------------------------------------------- xAI


def test_xai_402_spending_limit_is_quota_and_fallback_eligible() -> None:
    resp = httpx.Response(402, json={"code": "personal-team-blocked:spending-limit"})
    with pytest.raises(LLMProviderError) as exc:
        _raise_for_xai_status(resp, "grok-4.7")
    category = classify_exception(exc.value)
    assert category == FailureCategory.QUOTA_PROBLEM
    assert is_fallback_eligible(category)


def test_xai_provider_never_leaks_key_in_errors() -> None:
    provider = XAIProvider("xai-secret-key-value", "grok-4.7")
    resp = httpx.Response(401, json={"error": "bad key"})
    with pytest.raises(LLMProviderError) as exc:
        _raise_for_xai_status(resp, provider.model_id)
    assert "xai-secret-key-value" not in str(exc.value)


def test_official_xai_models_registered_with_pricing() -> None:
    for model_id in ("grok-4.7", "grok-4.6", "grok-4.5", "grok-4.3", "grok-4.20-0309-non-reasoning", "grok-4.20-0309-reasoning"):
        spec = model_spec("xai", model_id)
        assert spec.provider == "xai"
        assert spec.output_cost_per_million_usd > 0


# --------------------------------------------------------------------------- governance & failover


class _Provider(LLMProvider):
    supports_tool_calling = False

    def __init__(self, name: str, model: str, *, fail: Exception | None = None, calls: list[str] | None = None) -> None:
        self.name = name
        self.model_id = model
        self._model = model
        self._fail = fail
        self._calls = calls if calls is not None else []

    async def generate(self, *, system_instruction: str, prompt: str) -> LLMGeneration:
        self._calls.append(self.name)
        if self._fail is not None:
            raise self._fail
        usage = LLMUsage(provider=self.name, model=self.model_id, input_tokens=5, output_tokens=3)
        return LLMGeneration(f"reply-from-{self.name}", self.name, self.model_id, usage.as_token_usage(), usage=usage)

    async def stream(self, *, system_instruction: str, prompt: str):
        async for chunk in self.stream_events(system_instruction=system_instruction, prompt=prompt):
            if chunk.content:
                yield chunk.content

    async def stream_events(self, *, system_instruction: str, prompt: str):
        self._calls.append(self.name)
        if self._fail is not None:
            raise self._fail
        yield LLMStreamChunk(content=f"from-{self.name}")


_MODELS = {"openai": "gpt-5.4-mini", "anthropic": "claude-haiku-5-5", "gemini": "gemini-3.5-flash-lite", "xai": "grok-4.3"}


def _gateway(providers: list[LLMProvider]) -> AvenqoAIGateway:
    return AvenqoAIGateway(
        providers,
        circuit_breaker=ProviderCircuitBreaker(failure_threshold=99, cooldown_seconds=1),
        health_registry=ProviderHealthRegistry(),
        max_retries_per_provider=0,
        base_delay_seconds=0.0,
        max_delay_seconds=0.0,
    )


@pytest.fixture(autouse=True)
def _reset_controls():
    controls = get_provider_controls()
    controls.reset_memory()
    yield
    controls.reset_memory()


@pytest.mark.asyncio
async def test_disabled_provider_is_skipped_by_governance() -> None:
    calls: list[str] = []
    providers = [_Provider(code, _MODELS[code], calls=calls) for code in ("openai", "anthropic", "gemini", "xai")]
    get_provider_controls().set_override_memory("openai", enabled=False)
    result = await _gateway(providers).generate(system_instruction="s", prompt="p")
    assert "openai" not in calls
    assert result.content == "reply-from-anthropic"


@pytest.mark.asyncio
async def test_two_providers_down_still_served_by_remaining() -> None:
    calls: list[str] = []
    providers = [
        _Provider("openai", _MODELS["openai"], fail=LLMProviderError("OpenAI HTTP 503 service unavailable"), calls=calls),
        _Provider("anthropic", _MODELS["anthropic"], fail=LLMProviderError("rate limit 429"), calls=calls),
        _Provider("gemini", _MODELS["gemini"], calls=calls),
        _Provider("xai", _MODELS["xai"], calls=calls),
    ]
    result = await _gateway(providers).generate(system_instruction="s", prompt="p")
    assert result.content == "reply-from-gemini"
    assert calls == ["openai", "anthropic", "gemini"]
    assert sum(1 for a in result.attempts if a.success) == 1  # single billable success, no double debit


@pytest.mark.asyncio
async def test_xai_quota_exhausted_fails_over_transparently() -> None:
    calls: list[str] = []
    providers = [
        _Provider("xai", _MODELS["xai"], fail=LLMProviderError("xAI billing/credit quota exhausted (402 payment required / spending-limit)"), calls=calls),
        _Provider("openai", _MODELS["openai"], calls=calls),
    ]
    get_provider_controls().set_override_memory("xai", priority_rank=1)
    result = await _gateway(providers).generate(system_instruction="s", prompt="p")
    assert calls == ["xai", "openai"]
    assert result.content == "reply-from-openai"


@pytest.mark.asyncio
async def test_all_providers_disabled_returns_generic_message() -> None:
    providers = [_Provider(code, _MODELS[code]) for code in ("openai", "anthropic", "gemini", "xai")]
    for code in ("openai", "anthropic", "gemini", "xai"):
        get_provider_controls().set_override_memory(code, enabled=False)
    with pytest.raises(AIProvidersUnavailableError) as exc:
        await _gateway(providers).generate(system_instruction="s", prompt="p")
    message = str(exc.value)
    assert "Avenqo AI" in message
    for name in ("openai", "anthropic", "gemini", "xai", "OpenAI", "Grok"):
        assert name not in message


@pytest.mark.asyncio
async def test_streaming_fails_over_without_duplicate_text() -> None:
    providers = [
        _Provider("openai", _MODELS["openai"], fail=LLMProviderError("connection reset network")),
        _Provider("gemini", _MODELS["gemini"]),
    ]
    chunks = [c.content async for c in _gateway(providers).stream_events(system_instruction="s", prompt="p") if c.content]
    assert chunks == ["from-gemini"]


@pytest.mark.asyncio
async def test_approved_models_filter_excludes_unapproved_model() -> None:
    calls: list[str] = []
    providers = [_Provider("openai", "gpt-5.4-mini", calls=calls), _Provider("gemini", _MODELS["gemini"], calls=calls)]
    get_provider_controls().set_override_memory("openai", approved_models=["gpt-6.2-sol"])
    result = await _gateway(providers).generate(system_instruction="s", prompt="p")
    assert calls == ["gemini"]
    assert result.content == "reply-from-gemini"


# --------------------------------------------------------------------------- live benchmark regressions


def test_gemini_reasoning_budget_is_capped_to_protect_visible_answer() -> None:
    from google.genai import types

    from backend.app.ai.llm.gemini_provider import GeminiProvider

    cfg = GeminiProvider("k", "gemini-3.8-flash", 0.2, 800)._thinking_config(types)
    assert cfg.thinking_budget == 200
    assert GeminiProvider("k", "gemini-3.8-flash", 0.2, 220)._thinking_config(types).thinking_budget == 128


@pytest.mark.asyncio
async def test_anthropic_empty_text_stream_is_an_error_for_every_model() -> None:
    from backend.app.ai.llm.anthropic_provider import AnthropicProvider

    class _Stream:
        def __init__(self) -> None:
            async def _texts():
                if False:
                    yield ""
            self.text_stream = _texts()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get_final_message(self):
            return SimpleNamespace(
                usage=SimpleNamespace(input_tokens=10, output_tokens=220, cache_read_input_tokens=0, cache_creation_input_tokens=0),
                model="claude-haiku-5-5", id="msg_1", content=[],
            )

    provider = AnthropicProvider("k", "claude-haiku-5-5", 0.2, 220)
    provider._client = lambda: SimpleNamespace(messages=SimpleNamespace(stream=lambda **_: _Stream()))  # type: ignore[method-assign]
    with pytest.raises(LLMProviderError):
        async for _ in provider.stream_events(system_instruction="s", prompt="p"):
            pass


# --------------------------------------------------------------------------- RBAC allowlist


def _operator() -> SimpleNamespace:
    return SimpleNamespace(is_platform_admin=True, platform_role="PLATFORM_SUPER_ADMIN")


def test_platform_operator_can_reach_provider_controls() -> None:
    enforce_platform_route(_operator(), "GET", "/api/v1/ceo/ai-provider-controls")
    for code in ("openai", "anthropic", "gemini", "xai"):
        enforce_platform_route(_operator(), "PUT", f"/api/v1/ceo/ai-provider-controls/{code}")


def test_provider_controls_route_rejects_unknown_provider_path() -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        enforce_platform_route(_operator(), "PUT", "/api/v1/ceo/ai-provider-controls/evil")
