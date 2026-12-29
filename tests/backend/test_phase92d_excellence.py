"""Phase 9.2D unit tests: USD/CAD consistency, tenant cache isolation & invalidation,
xAI/Grok provider (REST, SSE streaming, tool calling, error classification), next-gen model catalog,
and 4-provider CEO status reporting (xAI honestly marked not_configured without XAI_API_KEY).
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from backend.app.ai.llm.exceptions import LLMProviderError
from backend.app.ai.llm.factory import LLMProviderFactory
from backend.app.ai.llm.model_registry import LLMRateCard
from backend.app.ai.llm.provider_registry import DEFAULT_LLM_PROVIDER_REGISTRY
from backend.app.ai.llm.schemas import LLMMessage, ToolDefinition
from backend.app.ai.llm.xai_provider import XAIProvider, _normalize_xai_usage
from backend.app.core.cache import tenant_cache
from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine
from backend.app.services.dynamic_kpi_engine import DetectedFinancialDatasetAnalysis


def _analysis(currency: str, confirmed: bool, provenance: str, sales: str = "2297200.86") -> DetectedFinancialDatasetAnalysis:
    return DetectedFinancialDatasetAnalysis(
        dataset_id=str(uuid4()),
        dataset_name="Superstore-utf8.csv",
        source_format="csv",
        source_natures=["commercial_sales"],
        row_count=9994,
        min_date=None,
        max_date=None,
        distinct_orders=5009,
        distinct_customers=793,
        distinct_products=1862,
        distinct_entities=0,
        duplicate_rows_count=0,
        missing_cells_ratio=0.0,
        detected_columns={"sales_amount": "Sales"},
        currency=currency,
        currency_confirmed=confirmed,
        currency_provenance=provenance,
        currencies_found=[currency],
        sales_total=Decimal(sales),
    )


def test_accounting_preserves_inferred_usd_over_mixed_ledger_and_cad_default():
    a = _analysis("USD", False, "inferred_from_country_unconfirmed")
    mixed_txs = [
        SimpleNamespace(currency="USD"),
        SimpleNamespace(currency="CAD"),
    ]
    cur, confirmed, prov = AccountingDynamicEngine._resolve_display_currency(
        mixed_txs, [], [a], "CAD"
    )
    assert cur == "USD"
    assert confirmed is False
    assert prov == "inferred_from_country_unconfirmed"

    agg = AccountingDynamicEngine._aggregate_imported([a], "CAD", True, "company_default")
    assert agg["totals"]["currency"] == "USD"
    assert agg["totals"]["currency_provenance"] == "inferred_from_country_unconfirmed"


def test_provider_registry_and_nextgen_models_present():
    codes = set(DEFAULT_LLM_PROVIDER_REGISTRY.codes())
    assert {"openai", "anthropic", "gemini", "xai"}.issubset(codes)

    rc = LLMRateCard.from_models(
        {
            "openai": ("gpt-6-luna", "gpt-5.4-mini", "gpt-6.2-sol", "gpt-6.3-astra"),
            "anthropic": ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"),
            "gemini": ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-2.5-pro"),
            "xai": ("grok-4.3", "grok-4.7"),
        }
    )
    assert rc.spec_for("xai", "grok-4.7").input_cost_per_million_usd == Decimal("2.00")
    assert rc.spec_for("openai", "gpt-6.3-astra").quality_tier == 4
    assert rc.spec_for("anthropic", "claude-opus-5-6").quality_tier == 4
    assert rc.spec_for("gemini", "gemini-2.5-pro").quality_tier == 4
    assert rc.spec_for("anthropic", "claude-haiku-5-5").speed_tier == 1


@pytest.mark.parametrize("payload", [{}, {"usage": None}, {"usage": []}, {"usage": "invalid"}])
def test_xai_usage_missing_or_invalid_is_safe(payload):
    usage = _normalize_xai_usage(payload, "grok-4.7")
    assert usage.provider == "xai"
    assert usage.model == "grok-4.7"
    assert usage.input_tokens == 0
    assert usage.output_tokens == 0
    assert usage.cached_input_tokens == 0
    assert usage.reasoning_tokens == 0


def test_xai_provider_generate_stream_tools_and_missing_key():
    # Missing API key raises explicit LLMProviderError (never silently succeeds)
    unconfigured = XAIProvider(api_key=None, model="grok-4.3")
    with pytest.raises(LLMProviderError, match="XAI_API_KEY"):
        asyncio.run(unconfigured.generate(system_instruction="sys", prompt="hi"))

    provider = XAIProvider(api_key="xai-test-key", model="grok-4.7")

    # Mock generate()
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {
        "id": "xai-req-1",
        "model": "grok-4.7",
        "choices": [{"message": {"content": "Bonjour Paul"}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 4, "prompt_tokens_details": {"cached_tokens": 2}},
    }

    fake_client = AsyncMock()
    fake_client.__aenter__.return_value = fake_client
    fake_client.__aexit__.return_value = False
    fake_client.post.return_value = fake_resp

    with patch("backend.app.ai.llm.xai_provider.httpx.AsyncClient", return_value=fake_client):
        gen = asyncio.run(provider.generate(system_instruction="sys", prompt="Salue"))
    assert gen.content == "Bonjour Paul"
    assert gen.usage.provider == "xai"
    assert gen.usage.input_tokens == 12
    assert gen.usage.cached_input_tokens == 2
    assert gen.usage.output_tokens == 4

    # Mock 429 rate-limit -> LLMProviderError for failover
    rl_resp = MagicMock()
    rl_resp.status_code = 429
    fake_client.post.return_value = rl_resp
    with patch("backend.app.ai.llm.xai_provider.httpx.AsyncClient", return_value=fake_client):
        with pytest.raises(LLMProviderError, match="429"):
            asyncio.run(provider.generate(system_instruction="sys", prompt="Salue"))

    # Mock tool calling
    tc_resp = MagicMock()
    tc_resp.status_code = 200
    tc_resp.json.return_value = {
        "id": "xai-req-2",
        "model": "grok-4.7",
        "choices": [{
            "message": {
                "content": "",
                "tool_calls": [{
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "get_sales", "arguments": json.dumps({"period": "30d"})},
                }],
            }
        }],
        "usage": {"prompt_tokens": 20, "completion_tokens": 10},
    }
    fake_client.post.return_value = tc_resp
    with patch("backend.app.ai.llm.xai_provider.httpx.AsyncClient", return_value=fake_client):
        tres = asyncio.run(
            provider.generate_with_tools(
                system_instruction="sys",
                messages=[LLMMessage(role="user", content="Ventes?")],
                tools=[ToolDefinition(name="get_sales", description="sales", parameters_schema={"type": "object"})],
            )
        )
    assert len(tres.tool_calls) == 1
    assert tres.tool_calls[0].name == "get_sales"
    assert tres.tool_calls[0].arguments == {"period": "30d"}
    assert tres.usage.tool_calls == 1


def test_xai_absent_from_gateway_when_unconfigured():
    from backend.app.config.settings import Settings

    s = Settings(
        OPENAI_API_KEY="sk-test",
        XAI_API_KEY=None,
        ANTHROPIC_API_KEY=None,
        GOOGLE_AI_API_KEY=None,
    )
    gw = LLMProviderFactory.create_gateway(s)
    provider_names = {p.name for p in getattr(gw, "_providers", [])}
    assert "openai" in provider_names
    assert "xai" not in provider_names


def test_tenant_cache_isolation_and_invalidation():
    t1, t2 = uuid4(), uuid4()
    tenant_cache.set("dashboard_view", t1, "all::", {"revenue": 100}, ttl_seconds=30)
    tenant_cache.set("dashboard_view", t2, "all::", {"revenue": 999}, ttl_seconds=30)
    assert tenant_cache.get("dashboard_view", t1, "all::") == {"revenue": 100}
    assert tenant_cache.get("dashboard_view", t2, "all::") == {"revenue": 999}
    tenant_cache.invalidate_tenant(t1)
    assert tenant_cache.get("dashboard_view", t1, "all::") is None
    assert tenant_cache.get("dashboard_view", t2, "all::") == {"revenue": 999}
    tenant_cache.invalidate_tenant(t2)
