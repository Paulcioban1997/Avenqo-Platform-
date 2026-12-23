"""Isolated credit-engine checks. No live provider and no Produits_Ero wallet."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.ai.llm.schemas import LLMProviderAttempt, LLMUsage
from backend.app.ai.usage.exceptions import AIQuotaExceededError, INSUFFICIENT_AI_CREDITS
from backend.app.ai.usage.policy import AIQuotaPolicy, MONTHLY_AI_REQUESTS
from backend.app.ai.usage.service import AIUsageService
from backend.app.config.settings import Settings
from backend.app.core.tenant_execution import (
    TenantExecutionContext,
    bind_tenant_execution,
    reset_tenant_execution,
)
from backend.app.models import Base, Company, TenantAICreditAlertSettings, TenantAICreditBalance, TenantAICreditInternalLimit, TenantAIProviderAttempt, User
from backend.app.models.base import UserRole
from shared.ai_engine.contracts import TenantContext


def _settings(limit: int) -> Settings:
    return Settings(
        AUTH_JWT_SECRET="a" * 32,
        AI_QUOTA_LIMITS={"professional": {MONTHLY_AI_REQUESTS: limit}},
    )


def _company(session: Session, slug: str) -> Company:
    company = Company(
        name=slug,
        slug=slug,
        email=f"{slug}@example.com",
        country="CA",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
    )
    session.add(company)
    session.commit()
    return company


def _user(session: Session, company: Company, email: str, department: str | None = None) -> User:
    user = User(
        company_id=company.id,
        first_name="Ada",
        last_name="Lovelace",
        email=email,
        password_hash="hash",
        role=UserRole.USER,
        department=department,
    )
    session.add(user)
    session.commit()
    return user


def _attempt(request_id: str, cost: str = "0.00031") -> LLMProviderAttempt:
    usage = LLMUsage(
        provider="stub",
        model="stub",
        input_tokens=1_000,
        output_tokens=100,
        avenqo_request_id=request_id,
        provider_request_id=f"provider-{request_id}",
    )
    return LLMProviderAttempt(
        provider="stub",
        model="stub",
        operation="generate",
        attempt_number=1,
        success=True,
        latency_ms=10,
        usage=usage,
        provider_cost_usd=Decimal(cost),
    )


def test_available_credits_drop_while_a_reservation_is_open(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'credits.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = _company(session, "credit-fixture")
        other = _company(session, "other-fixture")
        service = AIUsageService(session, AIQuotaPolicy(_settings(100)))
        initial = service.get_credit_balance(company.id, "professional")
        assert initial["monthly_included"] == 100
        assert initial["available_credits"] == 100
        assert initial["consumed_percent"] == 0
        assert initial["remaining_percent"] == 100

        service.reserve_credits(company.id, "professional", "live-request", 25)
        reserved = service.get_credit_balance(company.id, "professional")
        assert reserved["reserved_credits"] == 25
        assert reserved["available_credits"] == 75
        assert reserved["monthly_used"] == 0
        assert reserved["remaining_percent"] == 75
        assert reserved["remaining_percent"] != 100

        other_balance = service.get_credit_balance(other.id, "professional")
        assert other_balance["available_credits"] == 100
        assert session.get(TenantAICreditBalance, company.id).included_reserved == 25

        service.release_reservation(company.id, "live-request", reason="timeout")
        released = service.get_credit_balance(company.id, "professional")
        assert released["reserved_credits"] == 0
        assert released["available_credits"] == 100
    engine.dispose()


def test_successful_settlement_debits_once_and_updates_percentages(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'settle.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = _company(session, "settle-fixture")
        service = AIUsageService(session, AIQuotaPolicy(_settings(100)))
        service.reserve_credits(company.id, "professional", "settle-1", 10)
        settled = service.settle_reservation(
            company.id,
            "professional",
            "settle-1",
            tokens=1_100,
            attempts=(_attempt("settle-1"),),
        )
        replay = service.settle_reservation(
            company.id,
            "professional",
            "settle-1",
            tokens=1_100,
            attempts=(_attempt("settle-1"),),
        )
        balance = service.get_credit_balance(company.id, "professional")
        assert settled.actual_credits == replay.actual_credits
        assert balance["monthly_used"] == settled.actual_credits
        assert balance["available_credits"] == 100 - settled.actual_credits
        assert balance["consumed_percent"] == round((settled.actual_credits / 100) * 100, 2)
        assert balance["remaining_percent"] != 100
        assert balance["alert_thresholds"] == [50, 75, 90, 100]
    engine.dispose()


def test_insufficient_credits_and_duplicate_reservation_do_not_go_negative(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'insufficient.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = _company(session, "insufficient-fixture")
        service = AIUsageService(session, AIQuotaPolicy(_settings(5)))
        first = service.reserve_credits(company.id, "professional", "same", 5)
        duplicate = service.reserve_credits(company.id, "professional", "same", 5)
        assert first.id == duplicate.id
        with pytest.raises(AIQuotaExceededError) as exc:
            service.reserve_credits(company.id, "professional", "overflow", 1)
        assert INSUFFICIENT_AI_CREDITS in str(exc.value)
        balance = service.get_credit_balance(company.id, "professional")
        assert balance["available_credits"] == 0
        assert balance["reserved_credits"] == 5
        stored = session.get(TenantAICreditBalance, company.id)
        assert stored.included_reserved == 5
        assert stored.monthly_used == 0
    engine.dispose()


def test_employee_and_department_caps_block_without_touching_other_tenant(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'caps.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = _company(session, "caps-fixture")
        other = _company(session, "caps-other")
        user = _user(session, company, "ada@caps.example", department="Sales")
        session.add(TenantAICreditInternalLimit(
            company_id=company.id,
            scope_type="employee",
            scope_key=str(user.id),
            monthly_cap=3,
        ))
        session.add(TenantAIProviderAttempt(
            company_id=company.id,
            user_id=user.id,
            avenqo_request_id="prior",
            provider="stub",
            model="stub",
            operation="generate",
            attempt_number=1,
            success=True,
            latency_ms=1,
            provider_cost_usd=Decimal("0.001"),
            input_cost_per_million_usd=Decimal("0"),
            cached_input_cost_per_million_usd=Decimal("0"),
            output_cost_per_million_usd=Decimal("0"),
            tool_call_cost_usd=Decimal("0"),
            avenqo_credits_charged=3,
        ))
        session.commit()
        service = AIUsageService(session, AIQuotaPolicy(_settings(100)))
        service.get_credit_balance(company.id, "professional")
        token = bind_tenant_execution(TenantExecutionContext(
            tenant=TenantContext(company_id=company.id),
            user_id=user.id,
            permissions=frozenset({"billing:manage"}),
            request_id="cap-test",
        ))
        try:
            with pytest.raises(AIQuotaExceededError):
                service.reserve_credits(company.id, "professional", "capped", 1)
        finally:
            reset_tenant_execution(token)
        other_balance = service.get_credit_balance(other.id, "professional")
        assert other_balance["available_credits"] == 100
        company_balance = service.get_credit_balance(company.id, "professional")
        assert company_balance["available_credits"] == 100
    engine.dispose()


def test_custom_alert_thresholds_are_company_scoped(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'alerts.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = _company(session, "alert-fixture")
        other = _company(session, "alert-other")
        session.add(TenantAICreditAlertSettings(company_id=company.id, thresholds=[40, 80]))
        session.commit()
        service = AIUsageService(session, AIQuotaPolicy(_settings(100)))
        service.reserve_credits(company.id, "professional", "alert-use", 40)
        service.settle_reservation(
            company.id,
            "professional",
            "alert-use",
            tokens=1_100,
            attempts=(_attempt("alert-use"),),
        )
        balance = service.get_credit_balance(company.id, "professional")
        assert balance["alert_thresholds"] == [40, 80]
        if balance["consumed_percent"] is not None and balance["consumed_percent"] >= 40:
            assert balance["alert_level"] in {40, 80}
        other_balance = service.get_credit_balance(other.id, "professional")
        assert other_balance["alert_thresholds"] == [50, 75, 90, 100]
        assert other_balance["alert_level"] is None
    engine.dispose()
