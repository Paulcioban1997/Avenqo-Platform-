from datetime import date
from uuid import uuid4

import pytest

from backend.app.services.finance_cash_forecast import OpeningBalance, ScheduledCash, project_cash


def test_projection_handles_exact_signed_due_cash_and_shortfall():
    c,a=uuid4(),uuid4()
    opening=OpeningBalance(c,a,"CAD",date(2027,1,1),100)
    schedule=[ScheduledCash(c,"bill",date(2027,1,2),"CAD",-150,True),
              ScheduledCash(c,"customer",date(2027,1,3),"CAD",200,True)]
    result=project_cash(company_id=c,opening=opening,schedule=schedule,horizon_days=3)
    assert result["status"]=="scheduled_scenario"
    assert result["minimum_minor"]=="-50" and result["ending_minor"]=="150"
    assert result["projection"][0]["projected_balance_minor"]=="-50"
    assert result["is_prediction"] is False


def test_no_invented_opening_and_exclusions_visible():
    c,a=uuid4(),uuid4()
    assert project_cash(company_id=c,opening=None,schedule=[],horizon_days=3)["status"]=="opening_balance_missing"
    opening=OpeningBalance(c,a,"CAD",date(2027,1,1),100)
    schedule=[ScheduledCash(c,"fx",date(2027,1,2),"USD",100,True),
              ScheduledCash(c,"pending",date(2027,1,2),"CAD",100,False),
              ScheduledCash(c,"overdue",date(2026,12,31),"CAD",-50,True)]
    result=project_cash(company_id=c,opening=opening,schedule=schedule,horizon_days=3)
    assert result["status"]=="partial" and result["included_count"]==0 and result["ending_minor"]=="100"
    assert result["excluded"]=={"currency_mismatch":1,"unconfirmed":1,"overdue_or_already_due":1,"outside_horizon":0}


def test_duplicate_and_cross_tenant_rejected():
    c,a=uuid4(),uuid4()
    opening=OpeningBalance(c,a,"CAD",date(2027,1,1),100)
    row=ScheduledCash(c,"same",date(2027,1,2),"CAD",100,True)
    with pytest.raises(ValueError,match="duplicate"):
        project_cash(company_id=c,opening=opening,schedule=[row,row],horizon_days=3)
    with pytest.raises(ValueError,match="tenant_scope_mismatch"):
        project_cash(company_id=c,opening=opening,schedule=[ScheduledCash(uuid4(),"x",row.due_on,"CAD",100,True)],horizon_days=3)
