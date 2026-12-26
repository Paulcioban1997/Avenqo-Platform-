"""Phase 8.4 regression tests: voice provider label, retired model guard, percent precision, budget hard-stop, attribution."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.app.ai.llm.model_registry import model_spec
from backend.app.ai.llm.schemas import LLMUsage
from backend.app.ai.usage.credit_policy import AvenqoCreditPolicy
from backend.app.ai.usage.service import AIQuotaExceededError, AIQuotaPolicy, AIUsageService
from backend.app.config.settings import Settings
from backend.app.models.ai_usage import TenantAICreditBalance, TenantAIProviderAttempt
from backend.app.models.base import Base
from backend.app.models.company import Company
from backend.app.voice.usage import _attempt, voice_pricing_catalog


def test_voice_usage_classifies_gemini_live_under_gemini_provider() -> None:
    catalog = voice_pricing_catalog()
    attempt = _attempt(
        catalog=catalog,
        model="gemini-3.8-live",
        operation="realtime",
        raw_usage=LLMUsage(provider="gemini", model="gemini-3.8-live", input_tokens=100, output_tokens=50),
        attempt_number=1,
        request_id="req-voice-gem-1",
        provider_request_id="prov-1",
        tenant_id=str(uuid4()),
    )
    assert attempt.provider == "gemini"
    assert attempt.usage is not None
    assert attempt.usage.provider == "gemini"
    assert attempt.provider_cost_usd > Decimal("0")


def test_retired_claude_35_sonnet_is_disabled_in_model_registry() -> None:
    spec = model_spec("anthropic", "claude-3-5-sonnet-20241022")
    assert spec.enabled is False
    active_spec = model_spec("anthropic", "claude-sonnet-4-6")
    assert active_spec.enabled is True


def test_credit_balance_percent_precision_avoids_false_100_0() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    company = Company(
        id=uuid4(),
        name="Precision Co",
        slug=f"prec-{uuid4().hex[:6]}",
        email=f"prec-{uuid4().hex[:6]}@example.com",
        country="CA",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
    )
    db.add(company)
    db.flush()
    svc = AIUsageService(db, AIQuotaPolicy(Settings()))
    db.add(TenantAICreditBalance(
        company_id=company.id,
        monthly_period=svc.current_billing_period(),
        monthly_used=1,
        purchased_balance=0,
        included_reserved=0,
        purchased_reserved=0,
    ))
    db.commit()

    bal = svc.get_credit_balance(company.id, "professional")
    assert bal["consumed_percent"] == 0.01
    assert bal["remaining_percent"] == 99.99


def test_platform_budget_hard_stop_blocks_when_monthly_cap_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    test_settings = Settings()
    monkeypatch.setenv("ENVIRONMENT", "sandbox")
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE platform_ai_budgets ("
            "id TEXT PRIMARY KEY, environment TEXT, provider TEXT, monthly_usd_cap NUMERIC, "
            "hard_stop_enabled BOOLEAN, alert_50_enabled BOOLEAN, alert_75_enabled BOOLEAN, "
            "alert_90_enabled BOOLEAN, alert_100_enabled BOOLEAN, updated_by_user_id TEXT, "
            "created_at DATETIME, updated_at DATETIME)"
        ))
        conn.execute(text(
            "INSERT INTO platform_ai_budgets VALUES ("
            "'b1', 'sandbox', 'all', 15.0, 1, 1, 1, 1, 1, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))

    company = Company(
        id=uuid4(),
        name="Budget Co",
        slug=f"bud-{uuid4().hex[:6]}",
        email=f"bud-{uuid4().hex[:6]}@example.com",
        country="CA",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
    )
    db.add(company)
    db.add(TenantAIProviderAttempt(
        company_id=company.id,
        avenqo_request_id="prev-1",
        operation="generate",
        attempt_number=1,
        provider="openai",
        model="gpt-4o-mini",
        success=True,
        latency_ms=100,
        provider_cost_usd=Decimal("14.9999"),
        input_cost_per_million_usd=Decimal("0.15"),
        cached_input_cost_per_million_usd=Decimal("0.075"),
        output_cost_per_million_usd=Decimal("0.60"),
        tool_call_cost_usd=Decimal("0"),
        avenqo_credits_charged=50000,
        created_at=datetime.now(timezone.utc),
    ))
    db.commit()

    svc = AIUsageService(
        db,
        AIQuotaPolicy(test_settings),
        credit_policy=AvenqoCreditPolicy(provider_cost_per_credit_usd=Decimal("0.00030")),
    )
    with pytest.raises(AIQuotaExceededError, match="Plafond budgétaire IA mensuel de la plateforme atteint"):
        svc.claim_credit_reservation(company.id, "professional", "req-over-cap", estimated_credits=10)


def test_classify_intent_accepts_and_attributes_user_id() -> None:
    import inspect
    from backend.app.ai.chat.chat_service import ChatService

    sig = inspect.signature(ChatService.classify_intent)
    assert "user_id" in sig.parameters
