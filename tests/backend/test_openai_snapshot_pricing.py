"""Explicit snapshot metering: configured prices survive provider response IDs."""
from decimal import Decimal

import pytest

from backend.app.ai.llm.model_registry import LLMRateCard, model_spec

ALIAS = "gpt-5.4-mini-2026-03-17"


def test_snapshot_has_identical_versioned_default_rates():
    canonical = model_spec("openai", "gpt-5.4-mini")
    snapshot = model_spec("openai", ALIAS)
    assert snapshot.model_id == ALIAS
    assert snapshot.input_cost_per_million_usd == canonical.input_cost_per_million_usd
    assert snapshot.output_cost_per_million_usd == canonical.output_cost_per_million_usd
    assert snapshot.pricing_version == canonical.pricing_version


def test_snapshot_priced_correctly_with_multiple_openai_models():
    card = LLMRateCard.from_models(
        {"openai": ["gpt-5.4-mini", "gpt-5.4"]},
        {"openai:gpt-5.4-mini": {"input_cost_per_million_usd": "0.31"}},
    )
    assert card.pricing_for("openai", ALIAS).input_cost_per_million_usd == Decimal("0.31")
    assert card.spec_for("openai", ALIAS).input_cost_per_million_usd == Decimal("0.31")
    with pytest.raises(LookupError):
        card.pricing_for("openai", "gpt-5.4-mini-unknown-snapshot")


def test_snapshot_configuration_inherits_canonical_rate():
    spec = model_spec("openai", ALIAS, {"openai:gpt-5.4-mini": {"output_cost_per_million_usd": "2.19"}})
    assert spec.output_cost_per_million_usd == Decimal("2.19")
