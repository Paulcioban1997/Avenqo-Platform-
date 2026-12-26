"""Regression coverage for the opt-in Sonnet 5.6 migration (no live API calls)."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from backend.app.ai.llm.anthropic_provider import AnthropicProvider
from backend.app.ai.llm.exceptions import LLMProviderError
from backend.app.ai.llm.model_registry import LLMRateCard, model_spec
from backend.app.ai.llm.schemas import LLMMessage, LLMUsage, ToolDefinition
from backend.app.ai.usage.pricing import ProviderPricingEntry


MODEL = "claude-sonnet-5-6"


def block(**data):
    return SimpleNamespace(**data, model_dump=lambda **kwargs: dict(data))


def response(*blocks):
    return SimpleNamespace(
        model=MODEL, id="msg_test",
        usage=SimpleNamespace(input_tokens=10, output_tokens=6),
        content=list(blocks),
    )


class TestSonnet56Pricing(unittest.TestCase):
    def test_rates_and_cache_cost(self):
        spec = model_spec("anthropic", MODEL)
        self.assertEqual(spec.input_cost_per_million_usd, Decimal("2"))
        self.assertEqual(spec.output_cost_per_million_usd, Decimal("10"))
        self.assertEqual(spec.cached_input_cost_per_million_usd, Decimal("0.10"))
        self.assertEqual(spec.pricing_effective_from, "2026-12-21")
        usage = LLMUsage(
            provider="anthropic", model=MODEL, input_tokens=3100,
            cached_input_tokens=1000, cache_creation_input_tokens=2000,
            cache_creation_1h_input_tokens=500, output_tokens=200,
        )
        card = LLMRateCard.from_models({"anthropic": MODEL})
        entry = card._pricing.lookup("anthropic", MODEL, on=date(2026, 12, 26))
        self.assertEqual(spec.cost_for(usage), Decimal("0.00805"))
        self.assertEqual(entry.cost_for(usage), spec.cost_for(usage))
        self.assertEqual(model_spec("anthropic", "claude-sonnet-4-6").input_cost_per_million_usd, Decimal("3"))

    def test_cache_write_premium_does_not_change_other_providers(self):
        entry = ProviderPricingEntry("openai", "example", input_cost_per_million_usd=Decimal("2"))
        usage = LLMUsage(provider="openai", model="example", input_tokens=100, cache_creation_input_tokens=100)
        self.assertEqual(entry.cost_for(usage), Decimal("0.0002"))


class TestSonnet56Protocol(unittest.IsolatedAsyncioTestCase):
    def provider(self, *responses, model=MODEL):
        create = AsyncMock(side_effect=responses)
        provider = AnthropicProvider("test-key", model, 0.2, 128)
        provider._client = lambda: SimpleNamespace(messages=SimpleNamespace(create=create))
        return provider, create

    async def test_low_effort_and_opaque_tool_replay(self):
        thinking = block(type="thinking", thinking="", signature="opaque-signature")
        tool1 = block(type="tool_use", id="toolu_1", name="read", input={"n": 1})
        tool2 = block(type="tool_use", id="toolu_2", name="read", input={"n": 2})
        native = response(thinking, tool1, tool2)
        provider, create = self.provider(native, response(block(type="text", text="OK")))
        history = [LLMMessage(role="user", content="Read")]
        tools = [ToolDefinition("read", "Read", {"type": "object"})]
        first = await provider.generate_with_tools(system_instruction="sys", messages=history, tools=tools)
        self.assertEqual(len(first.tool_calls), 2)
        self.assertNotIn("opaque-signature", repr(first))
        history += [
            LLMMessage(role="assistant", content="", tool_calls=first.tool_calls,
                       anthropic_content_blocks=first.anthropic_content_blocks),
            LLMMessage(role="tool", content="one", tool_call_id="toolu_1"),
            LLMMessage(role="tool", content="two", tool_call_id="toolu_2"),
        ]
        second = await provider.generate_with_tools(system_instruction="sys", messages=history, tools=tools)
        self.assertEqual(second.content, "OK")
        args = create.call_args.kwargs
        self.assertEqual(args["extra_body"], {"output_config": {"effort": "low"}})
        self.assertEqual(args["messages"][1]["content"], [b.model_dump() for b in native.content])
        self.assertEqual(len(args["messages"][2]["content"]), 2)
        self.assertNotIn("temperature", args)

    async def test_empty_text_is_billable_error(self):
        provider, create = self.provider(response(block(type="thinking", thinking="", signature="opaque")))
        with self.assertRaises(LLMProviderError) as caught:
            await provider.generate(system_instruction="sys", prompt="test")
        self.assertEqual(caught.exception.usage.output_tokens, 6)
        self.assertEqual(create.call_args.kwargs["extra_body"]["output_config"]["effort"], "low")

    async def test_legacy_model_keeps_existing_arguments(self):
        provider, create = self.provider(response(block(type="text", text="OK")), model="claude-sonnet-4-6")
        await provider.generate(system_instruction="sys", prompt="test")
        self.assertNotIn("extra_body", create.call_args.kwargs)
