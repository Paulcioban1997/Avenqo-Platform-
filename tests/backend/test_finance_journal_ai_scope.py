from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from backend.app.ai.tools.business import finance_journal_tools as tools
from backend.app.models.base import UserRole


def setup():
    company_id, user_id = uuid4(), uuid4()
    context = SimpleNamespace(
        user_id=user_id, tenant=SimpleNamespace(company_id=company_id, user_id=user_id),
        voice_path=False, permissions=frozenset(tools.FINANCE_READ),
    )
    session = MagicMock()
    session.get.return_value = SimpleNamespace(
        id=user_id, company_id=company_id, role=UserRole.OWNER, is_active=True,
        is_platform_admin=False, platform_role=None,
    )
    session.scalar.return_value = SimpleNamespace(is_active=True)
    return session, context


@pytest.mark.parametrize("reason", ["voice", "wrong_tenant", "revoked", "platform", "stale_permissions"])
def test_journal_tools_deny_without_current_authority(reason):
    session, context = setup()
    effective = tools.FINANCE_READ
    if reason == "voice":
        context.voice_path = True
    elif reason == "wrong_tenant":
        session.get.return_value.company_id = uuid4()
    elif reason == "revoked":
        session.scalar.return_value.is_active = False
    elif reason == "platform":
        session.get.return_value.is_platform_admin = True
    else:
        effective = ("ai:use",)
    with patch.object(tools, "effective_permissions", return_value=effective):
        assert not tools._can_read_journal(session, context)


@pytest.mark.asyncio
async def test_period_tool_is_bounded_and_tenant_scoped():
    session, context = setup()
    session.scalars.return_value.all.return_value = [
        SimpleNamespace(id=uuid4(), period_start=date(2026, 12, 1), period_end=date(2026, 12, 31),
                        currency="CAD", minor_unit=2, closed=True)
        for _ in range(25)
    ]
    with patch.object(tools, "effective_permissions", return_value=tools.FINANCE_READ):
        result = await tools.ListFinanceJournalPeriodsTool(session).run(context, tools.JournalPeriodsArgs())
    assert result.success and len(result.data["periods"]) == 24 and result.data["has_more"]
    stmt = session.scalars.call_args.args[0]
    compiled = stmt.compile()
    assert context.tenant.company_id in compiled.params.values()
    assert 25 in compiled.params.values()
    assert "company_id" in str(stmt)
    assert result.metadata["read_only"] is True


@pytest.mark.asyncio
async def test_cash_scenario_does_not_transmit_daily_rows_or_account_identifier():
    session, context = setup()
    account_id = uuid4()
    args = tools.FinanceCashScenarioArgs(account_id=account_id, currency="CAD", horizon_days=30)
    evidence = {"account_id": str(account_id), "projection": [{"date": "2027-01-08"}],
                "ending_minor": "777", "bank_balance_verified": False, "is_prediction": False}
    with patch.object(tools, "effective_permissions", return_value=tools.FINANCE_READ), patch.object(
        tools, "cash_scenario_for_account", return_value=evidence
    ) as query:
        result = await tools.GetFinanceCashScenarioTool(session).run(context, args)
    query.assert_called_once_with(session, context.tenant, account_id, "CAD", 30)
    assert result.success
    assert result.data == {"ending_minor": "777", "bank_balance_verified": False,
                           "is_prediction": False, "horizon_days": 30}


@pytest.mark.asyncio
async def test_cash_scenario_does_not_query_revoked_membership():
    session, context = setup()
    session.scalar.return_value.is_active = False
    with patch.object(tools, "effective_permissions", return_value=tools.FINANCE_READ), patch.object(
        tools, "cash_scenario_for_account"
    ) as query:
        result = await tools.GetFinanceCashScenarioTool(session).run(
            context, tools.FinanceCashScenarioArgs(account_id=uuid4(), currency="CAD"))
    assert not result.success
    query.assert_not_called()
