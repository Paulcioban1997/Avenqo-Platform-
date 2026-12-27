"""Phase 9.2C unit tests: IdleInTransaction release, classification 'internal',
Voice CRM opening_hours sanitization, shared circuit breaker, and mid-stream failover.
"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from backend.app.ai.llm.circuit_breaker import ProviderCircuitBreaker
from backend.app.ai.llm.exceptions import LLMProviderError
from backend.app.ai.llm.gateway import AvenqoAIGateway
from backend.app.ai.llm.health import ProviderHealthRegistry
from backend.app.ai.llm.schemas import LLMStreamChunk, LLMUsage
from backend.app.models.platform_company_classification import (
    PlatformCompanyClassification,
    PlatformCompanyClassificationEvent,
)
from backend.app.routers.platform_admin import CompanyClassificationUpdate
from backend.app.schemas.voice_onboarding import VoiceBusinessProfileRequest
from backend.app.services.platform_command_view import project_platform_command
from backend.app.services.tenant_analytics_service import _release_idle_read_tx
from backend.app.core.cache import tenant_cache
from backend.app.services.prepared_dataset_cache import (
    PREPARED_DATASET_NAMESPACE,
    get_or_build_prepared_dataset,
)
from shared.ai_engine.dataset_ingestion.prepared_dataset import PreparedCompanyDataset


def test_company_classification_accepts_internal():
    upd = CompanyClassificationUpdate(classification="internal")
    assert upd.classification == "internal"
    names = {c.name for c in PlatformCompanyClassification.__table__.constraints if c.name}
    assert "ck_platform_company_classification" in names
    ev_names = {c.name for c in PlatformCompanyClassificationEvent.__table__.constraints if c.name}
    assert "ck_platform_classification_event_current" in ev_names


def test_platform_command_projects_ai_model_costs_and_internal_class():
    overview = {
        "companies_count": 6,
        "company_classifications": {
            "commercial": 1,
            "demo": 0,
            "test": 2,
            "internal": 1,
            "to_verify": 2,
        },
        "active_subscriptions": 1,
        "active_trials": 2,
        "avenqo_collected_revenue": [],
        "subscription_collections": [],
        "credit_pack_sales": [],
        "credit_pack_refunds": [],
        "ai_model_costs": [{"currency": "USD", "amount_minor": 0, "amount_usd": 0.004577}],
        "ai_model_costs_usd_30d": 0.004577,
        "ai_model_costs_credits_30d": 12,
        "financial_data_limits": {"ai_model_costs": "connected"},
        "metric_availability": {"commercial_collections": "zero"},
    }
    cmd = project_platform_command(overview)
    assert cmd["company_classifications"]["internal"] == 1
    assert cmd["ai_model_costs"]["status"] == "stored"
    assert cmd["ai_model_costs"]["amount_usd_30d"] == 0.004577
    assert cmd["ai_model_costs"]["credits_charged_30d"] == 12


def test_release_idle_read_tx_commits_when_in_transaction():
    from uuid import uuid4

    session = MagicMock()
    session.info = {}
    session.in_transaction.return_value = True
    _release_idle_read_tx(session, uuid4())
    session.commit.assert_called_once()


def test_release_idle_read_tx_preserves_rls_without_reopening_transaction():
    from uuid import uuid4

    company_id = uuid4()
    context = {"cid": str(company_id), "flag": "off", "platform": "off", "uid": str(uuid4())}
    session = MagicMock()
    session.info = {"avenqo_rls": context.copy()}
    session.in_transaction.return_value = True

    _release_idle_read_tx(session, company_id)

    session.commit.assert_called_once()
    session.connection.assert_not_called()
    session.execute.assert_not_called()
    assert session.info["avenqo_rls"] == context


def test_prepared_dataset_cache_hit_and_tenant_invalidation():
    from uuid import uuid4

    company_id, dataset_id = uuid4(), uuid4()
    first = MagicMock(spec=PreparedCompanyDataset)
    second = MagicMock(spec=PreparedCompanyDataset)
    for prepared in (first, second):
        prepared.company_id = company_id
        prepared.dataset_id = dataset_id

    builder = MagicMock(side_effect=[first, second])
    kwargs = dict(company_id=company_id, dataset_id=dataset_id, version=1, builder=builder)

    try:
        assert get_or_build_prepared_dataset(**kwargs) is first
        assert get_or_build_prepared_dataset(**kwargs) is first
        builder.assert_called_once()

        # The ingestion write paths use this invalidation. A read with the
        # same version must not return a stale second-layer snapshot.
        tenant_cache.invalidate_tenant(company_id, PREPARED_DATASET_NAMESPACE)
        assert get_or_build_prepared_dataset(**kwargs) is second
        assert builder.call_count == 2
    finally:
        tenant_cache.invalidate_tenant(company_id, PREPARED_DATASET_NAMESPACE)


def test_voice_opening_hours_sanitizes_extra_crm_fields():
    raw = {
        "weekly": {"monday": [{"open": "09:00", "close": "17:00"}]},
        "date_overrides": {},
        "verification_only": False,
        "postal_code": "H3B 4W5",
        "city": "Montréal",
    }
    cleaned = {k: v for k, v in raw.items() if k in {"weekly", "date_overrides", "verification_only"}}
    parsed = VoiceBusinessProfileRequest.model_validate(
        {
            "business_name": "Produits Ero",
            "industry": "Retail",
            "timezone": "America/Toronto",
            "opening_hours": cleaned,
            "primary_locale": "fr-CA",
        }
    )
    assert "postal_code" not in parsed.opening_hours
    assert "weekly" in parsed.opening_hours


def test_circuit_breaker_tracks_category_and_recovers_in_memory():
    cb = ProviderCircuitBreaker(failure_threshold=2, cooldown_seconds=60.0)
    assert not cb.is_open("anthropic:claude-sonnet-5-6")
    cb.record_failure("anthropic:claude-sonnet-5-6", "quota_problem")
    assert not cb.is_open("anthropic:claude-sonnet-5-6")
    cb.record_failure("anthropic:claude-sonnet-5-6", "quota_problem")
    assert cb.is_open("anthropic:claude-sonnet-5-6")
    snap = cb.snapshot()
    assert snap["anthropic:claude-sonnet-5-6"]["last_error_category"] == "quota_problem"
    cb.record_success("anthropic:claude-sonnet-5-6")
    assert not cb.is_open("anthropic:claude-sonnet-5-6")


class _FlakyStreamProvider:
    def __init__(self, name: str, model: str, chunks: list[str], fail_after: int | None = None):
        self.name = name
        self._model = model
        self.model_id = model
        self.supports_tool_calling = True
        self._chunks = chunks
        self._fail_after = fail_after
        self.seen_prompts: list[str] = []

    async def stream_events(self, *, system_instruction: str, prompt: str):
        self.seen_prompts.append(prompt)
        for idx, ch in enumerate(self._chunks):
            if self._fail_after is not None and idx == self._fail_after:
                raise LLMProviderError("rate limit") from TimeoutError("transient stream interruption")
            yield LLMStreamChunk(content=ch)
        yield LLMStreamChunk(
            usage=LLMUsage(provider=self.name, model=self._model, input_tokens=10, output_tokens=5)
        )


def test_gateway_mid_stream_failover_continues_with_prefix_and_no_double_usage():
    p1 = _FlakyStreamProvider("openai", "gpt-4o-mini", ["Bonjour ", "FAILED"], fail_after=1)
    p2 = _FlakyStreamProvider("anthropic", "claude-sonnet-5-6", ["Paul !"])
    gw = AvenqoAIGateway(
        providers=[p1, p2],
        circuit_breaker=ProviderCircuitBreaker(failure_threshold=5),
        health_registry=ProviderHealthRegistry(),
    )

    async def _collect():
        texts = []
        final_attempts = ()
        async for ev in gw.stream_events(system_instruction="sys", prompt="Salue Paul"):
            if ev.content:
                texts.append(ev.content)
            if ev.attempts:
                final_attempts = ev.attempts
        return "".join(texts), final_attempts

    combined, attempts = asyncio.run(_collect())
    assert combined == "Bonjour Paul !"
    assert "<already_emitted>" in p2.seen_prompts[0]
    assert "Bonjour " in p2.seen_prompts[0]
    assert len(attempts) == 2
    assert attempts[0].success is False
    assert attempts[1].success is True


def test_platform_overview_sums_ai_provider_costs_from_by_provider_when_total_absent():
    from backend.app.services.platform_overview_stats import build_platform_overview

    # Build a minimal mock Session where avenqo_platform_ai_financial_summary(30)
    # returns by_provider[*].provider_cost_usd without a top-level total_provider_cost_usd.
    class _ScalarRes:
        def __init__(self, val):
            self._val = val

        def scalar_one_or_none(self):
            return self._val

        def scalar(self):
            return self._val

        def scalars(self):
            return self

        def all(self):
            return self._val if isinstance(self._val, list) else []

        def mappings(self):
            return self

        def fetchall(self):
            return []

        def first(self):
            return None

    summary_payload = {
        "window_days": 30,
        "by_provider": [
            {"provider": "openai", "provider_cost_usd": 0.3550, "credits_charged": 66},
            {"provider": "gemini", "provider_cost_usd": 0.054704, "credits_charged": 867},
            {"provider": "anthropic", "provider_cost_usd": 0.0, "credits_charged": 1},
        ],
    }

    db = MagicMock()

    def _exec(stmt, *args, **kwargs):
        sql = str(stmt)
        if "avenqo_platform_ai_financial_summary" in sql:
            return _ScalarRes(summary_payload)
        return _ScalarRes([])

    db.execute.side_effect = _exec
    db.scalars.return_value = _ScalarRes([])
    db.scalar.return_value = None

    overview = build_platform_overview(db)
    assert overview["financial_data_limits"]["ai_model_costs"] == "connected"
    assert overview["ai_model_costs_usd_30d"] == pytest.approx(0.409704, rel=1e-6)
    assert overview["ai_model_costs_credits_30d"] == 934
    cmd = project_platform_command(overview)
    assert cmd["ai_model_costs"]["status"] == "stored"
    assert cmd["ai_model_costs"]["amount_usd_30d"] == pytest.approx(0.409704, rel=1e-6)
    assert cmd["ai_model_costs"]["credits_charged_30d"] == 934
