"""Phase 8.2: Central AI bills real credits; scoped included_central stays tenant-isolated."""
import pytest
from sqlalchemy import select

from backend.app.ai.usage.exceptions import AIQuotaExceededError
from backend.app.ai.usage.included_central import central_is_included, included_central
from backend.app.models import BillingAccount, TenantAIProviderAttempt
from backend.app.routers.central_ai import router as central_ai_router
from tests.backend.test_central_ai import (
    MeteredStubProvider,
    db_session,
    execute,
    make_company,
    make_service,
)


def test_central_ai_router_no_longer_sponsors_free_usage():
    dep_names = [
        getattr(dep.dependency, "__name__", "")
        for dep in (central_ai_router.dependencies or [])
    ]
    assert "included_central_usage" not in dep_names


@pytest.mark.asyncio
@pytest.mark.parametrize("plan", ["base", "professional", "enterprise"])
async def test_central_ai_debits_real_credits_and_blocks_when_exhausted(db_session, plan):
    company, user = make_company(db_session, plan=plan)
    db_session.add(BillingAccount(company_id=company.id, plan_code=plan, status="active"))
    provider = MeteredStubProvider(classification="general")
    central, conversations, usage, tenant = make_service(
        db_session, company, provider, limit=500, retail_entitled=False
    )
    conversation = conversations.create(company.id, user.id, "Metered Central")
    result = await execute(central, tenant, user, conversation, "Bonjour, comment utiliser Avenqo ?")
    assert result.status == "success" and result.answer
    assert provider.calls > 0
    attempts = db_session.scalars(select(TenantAIProviderAttempt)).all()
    assert attempts
    assert any(item.provider_cost_usd > 0 for item in attempts)
    # Phase 8.2: confirmed provider cost MUST debit tenant credits!
    balance = usage._get_or_create_credits(company.id)
    assert balance.monthly_used > 0
    assert any(item.avenqo_credits_charged > 0 for item in attempts)

    # Exhausting balance strictly raises AIQuotaExceededError
    balance.monthly_used = 100000
    db_session.commit()
    with pytest.raises(AIQuotaExceededError):
        usage.ensure_quota_available(company.id, plan)


@pytest.mark.asyncio
async def test_included_scope_never_sponsors_another_tenant(db_session):
    first, _ = make_company(db_session, slug="one")
    second, _ = make_company(db_session, slug="two")
    with included_central(first.id):
        assert central_is_included(first.id)
        assert not central_is_included(second.id)
    assert not central_is_included(first.id)
