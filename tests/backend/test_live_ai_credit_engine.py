"""Isolated credit-engine checks. No live provider and no Produits_Ero wallet."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.ai.usage.policy import AIQuotaPolicy, MONTHLY_AI_REQUESTS
from backend.app.ai.usage.service import AIUsageService
from backend.app.config.settings import Settings
from backend.app.models import Base, Company, TenantAICreditBalance


def _settings(limit: int) -> Settings:
    return Settings(
        AUTH_JWT_SECRET="a" * 32,
        AI_QUOTA_LIMITS={"professional": {MONTHLY_AI_REQUESTS: limit}},
    )


def test_available_credits_drop_while_a_reservation_is_open(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'credits.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = Company(
            name="Credit Fixture",
            slug="credit-fixture",
            email="credits@example.com",
            country="CA",
            timezone="America/Toronto",
            industry="Retail",
            subscription_plan="professional",
        )
        other = Company(
            name="Other Fixture",
            slug="other-fixture",
            email="other@example.com",
            country="CA",
            timezone="America/Toronto",
            industry="Retail",
            subscription_plan="professional",
        )
        session.add_all([company, other])
        session.commit()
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

        other_balance = service.get_credit_balance(other.id, "professional")
        assert other_balance["available_credits"] == 100
        assert session.get(TenantAICreditBalance, company.id).included_reserved == 25

        service.release_reservation(company.id, "live-request", reason="timeout")
        released = service.get_credit_balance(company.id, "professional")
        assert released["reserved_credits"] == 0
        assert released["available_credits"] == 100
    engine.dispose()
