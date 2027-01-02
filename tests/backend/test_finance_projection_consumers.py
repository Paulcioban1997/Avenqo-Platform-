from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from backend.app.ai.central.universal_planner import UniversalCapabilityPlanner
from backend.app.services.cross_agent_intelligence_service import CrossAgentIntelligenceService


@pytest.mark.parametrize("query,expected", [
    ("Liste les périodes du journal", "list_finance_journal_periods"),
    ("List journal periods", "list_finance_journal_periods"),
    ("Liste les comptes d actif", "list_finance_asset_accounts"),
    ("List asset accounts", "list_finance_asset_accounts"),
    ("Prévision de trésorerie", "get_finance_cash_scenario"),
    ("Cash forecast scenario", "get_finance_cash_scenario"),
])
def test_finance_tools_selected_only_with_accounting_module(query, expected):
    registry = MagicMock()
    tools = frozenset({"list_finance_journal_periods", "list_finance_asset_accounts",
                       "get_finance_cash_scenario", "get_posted_journal_movements"})
    agent = SimpleNamespace(agent_id="accounting", slug="accounting", module_code="accounting",
                            allowed_tool_names=tools, status=SimpleNamespace(is_executable=True))
    registry.list_authorized.side_effect = lambda modules: [agent] if "accounting" in modules else []
    planner = UniversalCapabilityPlanner(registry)
    result = planner.plan_tool_scope(query, active_modules=frozenset({"accounting"}))
    assert expected in result.allowed_tool_names
    assert expected not in planner.plan_tool_scope(query, active_modules=frozenset({"crm"})).allowed_tool_names


@pytest.mark.parametrize("flow,currency,status", [(None,None,"mixed_currency"), (23.5,"EUR","partial_overdue_review")])
def test_cross_agent_keeps_unknown_bank_balance_distinct_from_projected_flow(flow,currency,status):
    session = MagicMock()
    session.scalars.return_value.all.return_value = []
    service = CrossAgentIntelligenceService(session)
    service._crm = MagicMock()
    service._crm.get_crm_summary.return_value = {}
    service._crm.get_leads_to_contact_today.return_value = []
    service._crm.get_high_risk_customers.return_value = []
    service._accounting = MagicMock()
    service._accounting.get_financial_overview.return_value = {}
    service._accounting.get_unpaid_invoices.return_value = {}
    service._accounting.get_cash_flow_forecast.return_value = {
        "projected_net_cash_flow":flow, "currency":currency,"forecast_status":status,
        "projected_final_balance":None,
    }
    result=service.get_cross_domain_synthesis(uuid4())
    forecast=result["pillars"]["accounting"]["forecast_projection"]
    assert forecast["projected_final_balance"] is None
    assert forecast["projected_net_cash_flow"] == flow
    balance=result["cross_domain_correlations"]["strategic_balance"]
    assert balance["projected_cash_flow_30d"] == flow
    assert balance["projected_cash_flow_currency"] == currency
    assert balance["projected_cash_flow_status"] == status
