from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from backend.app.models.base import Base, UserRole
from backend.app.models.company import Company
from backend.app.models.company_membership import CompanyMembership
from backend.app.models.billing import BillingAccount
from backend.app.models.user import User
from backend.app.services.finance_cpa_mandate import accept_mandate, evaluate_mandate, issue_mandate, revoke_mandate

NOW = datetime(2027, 1, 2, tzinfo=timezone.utc)
RIGHTS = frozenset({"accounting:read", "tax:read"})


@pytest.fixture
def records():
    from sqlalchemy.pool import StaticPool
    engine = create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    from backend.app.models import finance_journal  # register persistent journal tables
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        a, b = [Company(id=uuid4(), name=f"Fixture {i}", slug=f"cpa-fixture-{i}", email=f"fixture-{i}@example.test",
            country="CA", timezone="America/Toronto", industry="retail", subscription_plan="enterprise") for i in range(2)]
        db.add_all([a,b]); db.flush()
        db.add_all([BillingAccount(company_id=a.id,plan_code="enterprise",status="active",billing_mode="test"),BillingAccount(company_id=b.id,plan_code="enterprise",status="active",billing_mode="test")]);db.flush()
        owner, cpa = [User(id=uuid4(), company_id=company.id, first_name="Fixture", last_name="User",
            email=f"actor-{i}@example.test", password_hash="synthetic-fixture", role=UserRole.OWNER, is_active=True, email_verified_at=NOW) for i, company in enumerate((a,b))]
        owner.permission_grants = '["users:manage","accounting:read","tax:read"]'
        db.add_all([owner,cpa]); db.flush()
        membership = CompanyMembership(company_id=a.id, user_id=cpa.id, role=UserRole.VIEWER,
            is_active=True, permission_scope_initialized=True, is_external_accountant=True, permission_grants='["accounting:read","tax:read"]')
        db.add(membership); db.commit()
        yield db, a, b, owner, cpa, membership
    engine.dispose()


def issue(records, **custom):
    db,a,_,owner,cpa,_ = records
    args = dict(company_id=a.id, owner_id=owner.id, accountant_id=cpa.id, starts_at=NOW,
      expires_at=NOW+timedelta(days=30), permissions=RIGHTS, request_key="fixture-request", now=NOW)
    return issue_mandate(db, **(args | custom))


def test_real_persistence_acceptance_expiry_and_revocation(records):
    db,a,b,owner,cpa,membership=records
    row=issue(records); db.commit(); uid=row.id
    assert not evaluate_mandate(db, company_id=a.id, mandate_id=uid, actor_id=cpa.id, now=NOW)
    with pytest.raises(ValueError, match="not_found|not_scoped"):
        accept_mandate(db, company_id=b.id, mandate_id=uid, actor_id=cpa.id, now=NOW)
    accept_mandate(db, company_id=a.id, mandate_id=uid, actor_id=cpa.id, now=NOW); db.commit()
    assert evaluate_mandate(db, company_id=a.id, mandate_id=uid, actor_id=cpa.id, now=NOW) == RIGHTS
    assert not evaluate_mandate(db, company_id=b.id, mandate_id=uid, actor_id=cpa.id, now=NOW)
    assert not evaluate_mandate(db, company_id=a.id, mandate_id=uid, actor_id=cpa.id, now=NOW+timedelta(days=30))
    revoke_mandate(db, company_id=a.id, mandate_id=uid, owner_id=owner.id, now=NOW+timedelta(days=1)); db.commit()
    assert not evaluate_mandate(db, company_id=a.id, mandate_id=uid, actor_id=cpa.id, now=NOW+timedelta(days=1))
    db.refresh(membership); db.refresh(cpa)
    assert membership.role == UserRole.VIEWER and membership.permission_grants == '["accounting:read","tax:read"]'
    assert cpa.company_id == b.id and cpa.role == UserRole.OWNER


def test_idempotency_and_overlap(records):
    db,*_=records
    row=issue(records); db.commit()
    assert issue(records, now=NOW+timedelta(seconds=1)).id == row.id
    with pytest.raises(ValueError, match="idempotency_conflict"):
        issue(records, expires_at=NOW+timedelta(days=29))
    with pytest.raises(ValueError, match="overlap"):
        issue(records, request_key="another")


def test_no_scope_or_wrong_owner_never_issues(records):
    db,a,b,owner,cpa,membership=records
    with pytest.raises(ValueError, match="access_denied"):
        issue(records, owner_id=cpa.id)
    membership.permission_grants='["accounting:read","billing:manage"]'; db.commit()
    with pytest.raises(ValueError, match="not_scoped"):
        issue(records)


def test_vanishing_membership_revokes_policy(records):
    db,a,_,_,cpa,membership=records
    row=issue(records); accept_mandate(db, company_id=a.id, mandate_id=row.id, actor_id=cpa.id, now=NOW); db.commit()
    membership.is_active=False;db.commit()
    assert not evaluate_mandate(db, company_id=a.id, mandate_id=row.id, actor_id=cpa.id, now=NOW)


def test_deleted_fixture_membership_does_not_leave_a_mandate(records):
    from backend.app.models.finance_accountant_mandate import FinanceAccountantMandate
    db,a,_,_,cpa,membership=records
    row=issue(records); uid=row.id; db.commit()
    db.delete(membership); db.commit(); db.expire_all()
    assert db.get(FinanceAccountantMandate, uid) is None
    assert not evaluate_mandate(db, company_id=a.id, mandate_id=uid, actor_id=cpa.id, now=NOW)

def test_owner_cannot_delegate_permission_not_held(records):
    db,a,_,owner,cpa,_=records
    owner.permission_grants='["users:manage","accounting:read"]'; db.commit()
    with pytest.raises(ValueError, match="not_held_by_owner"):
        issue(records)


def test_owner_listing_is_bounded_tenant_scoped_and_preserves_revoked_history(records):
    from backend.app.services.finance_cpa_mandate import list_owner_mandates
    db, a, b, owner, cpa, _ = records
    row = issue(records); db.commit()
    args = dict(company_id=a.id, owner_id=owner.id, now=NOW)
    result = list_owner_mandates(db, **args, limit=1)
    assert len(result["items"]) == 1 and not result["has_more"]
    assert result["items"][0]["state"] == "pending"
    assert result["items"][0]["accountant_id"] == str(cpa.id)
    assert not list_owner_mandates(db, **args, offset=1)["items"]
    with pytest.raises(ValueError, match="access_denied"):
        list_owner_mandates(db, **(args | {"owner_id": cpa.id}))
    with pytest.raises(ValueError, match="access_denied"):
        list_owner_mandates(db, **(args | {"company_id": b.id}))
    revoke_mandate(db, company_id=a.id, mandate_id=row.id, owner_id=owner.id, now=NOW); db.commit()
    assert list_owner_mandates(db, **args)["items"][0]["state"] == "revoked"
    assert not list_owner_mandates(db, **args, offset=1)["items"]
    with pytest.raises(ValueError, match="access_denied"):
        list_owner_mandates(db, **args, limit=51)

def test_portal_requires_explicit_mandate_and_restores_scope(records, monkeypatch):
    from backend.app.services import finance_cpa_mandate as service
    from backend.app.services import finance_journal_reports as reports
    from backend.app.services.module_entitlement_service import ModuleEntitlementService
    db,a,b,_,cpa,member=records
    row=issue(records); db.commit()
    calls=[]; period_id=uuid4()
    monkeypatch.setattr(service, "apply_tenant_rls", lambda db,cid,*,bypass: calls.append((cid,bypass)))
    monkeypatch.setattr(ModuleEntitlementService, "can_use_module", lambda self,tenant,module: tenant.company_id==a.id and module=="accounting")
    monkeypatch.setattr(reports, "financial_movements", lambda db,*,company_id,period_id: {"company":str(company_id),"period":str(period_id)})
    args=dict(source_company_id=b.id, company_id=a.id, mandate_id=row.id, actor_id=cpa.id, period_id=period_id, now=NOW)
    with pytest.raises(ValueError,match="access_denied"):
        service.read_portal_movements(db, **args)
    assert calls == [(a.id,False),(b.id,False)]
    accept_mandate(db, company_id=a.id, mandate_id=row.id, actor_id=cpa.id, now=NOW);db.commit();calls.clear()
    assert service.read_portal_movements(db, **args)=={"company":str(a.id),"period":str(period_id)}
    assert calls == [(a.id,False),(b.id,False)] and cpa.company_id==b.id
    with pytest.raises(ValueError,match="access_denied"):
        service.read_portal_movements(db, **(args|{"now":NOW+timedelta(days=30)}))
    assert calls[-1]==(b.id,False)
    with pytest.raises(ValueError,match="access_denied"):
        service.read_portal_movements(db, **(args|{"source_company_id":a.id}))
    member.is_external_accountant=False;db.commit()
    calls.clear()
    with pytest.raises(ValueError,match="not_scoped"):
        service.read_portal_movements(db, **args)
    assert not calls


def test_portal_inactive_module_and_report_error_restore_source(records, monkeypatch):
    from backend.app.services import finance_cpa_mandate as service
    from backend.app.services import finance_journal_reports as reports
    from backend.app.services.module_entitlement_service import ModuleEntitlementService
    db,a,b,_,cpa,_=records
    row=issue(records); accept_mandate(db, company_id=a.id, mandate_id=row.id, actor_id=cpa.id, now=NOW);db.commit()
    args=dict(source_company_id=b.id, company_id=a.id, mandate_id=row.id, actor_id=cpa.id, period_id=uuid4(), now=NOW)
    calls=[]
    monkeypatch.setattr(service,"apply_tenant_rls",lambda db,cid,*,bypass: calls.append((cid,bypass)))
    def report_error(*args,**kwargs):
        raise RuntimeError("fixture report failure")
    monkeypatch.setattr(reports,"financial_movements",report_error)
    monkeypatch.setattr(ModuleEntitlementService,"can_use_module",lambda *a:False)
    with pytest.raises(ValueError,match="module_inactive"):
        service.read_portal_movements(db,**args)
    assert calls==[(a.id,False),(b.id,False)]
    monkeypatch.setattr(ModuleEntitlementService,"can_use_module",lambda *a:True)
    calls.clear()
    with pytest.raises(RuntimeError,match="fixture report failure"):
        service.read_portal_movements(db,**args)
    assert calls==[(a.id,False),(b.id,False)]
    assert cpa.company_id==b.id
    cpa.first_name="pending change"
    calls.clear()
    with pytest.raises(ValueError,match="access_denied"):
        service.read_portal_movements(db,**args)
    assert not calls


def test_ordinary_session_cannot_use_accountant_membership(records):
    from backend.app.services.auth_service import AuthService, AuthenticationError
    db,a,b,_,cpa,member=records
    service=AuthService(db, None)  # no notifications used by membership guard
    service._assert_active_membership(cpa)
    cpa.company_id=a.id;db.commit()
    with pytest.raises(AuthenticationError):
        service._assert_active_membership(cpa)
    member.is_external_accountant=False;db.commit()
    service._assert_active_membership(cpa)
    member.is_active=False;db.commit()
    with pytest.raises(AuthenticationError):
        service._assert_active_membership(cpa)


def test_cpa_report_reads_real_ledger_and_rejects_other_company_period(records, monkeypatch):
    from datetime import date
    from sqlalchemy import select, func
    from backend.app.models.finance_journal import FinanceJournalEntry, FinanceJournalLine
    from backend.app.services.finance_journal import create_account, open_period, post_entry, PostingLine, JournalError
    from backend.app.services.finance_cpa_mandate import read_portal_movements
    from backend.app.services.module_entitlement_service import ModuleEntitlementService
    db,a,b,owner,cpa,_=records
    periods={}
    for company,actor,amount in ((a,owner,12345),(b,cpa,99999)):
        cash=create_account(db,company_id=company.id,code="1000",name="Cash",kind="asset")
        sales=create_account(db,company_id=company.id,code="4000",name="Sales",kind="revenue")
        periods[company.id]=open_period(db,company_id=company.id,start=date(2027,1,1),end=date(2027,1,31),currency="CAD").id
        post_entry(db,company_id=company.id,actor_id=actor.id,day=date(2027,1,2),currency="CAD",description="Fixture sale",idempotency_key="sale",lines=(PostingLine(cash.id,amount),PostingLine(sales.id,credit_minor=amount)))
    row=issue(records);accept_mandate(db,company_id=a.id,mandate_id=row.id,actor_id=cpa.id,now=NOW);db.commit()
    monkeypatch.setattr(ModuleEntitlementService,"can_use_module",lambda self,tenant,module:tenant.company_id==a.id and module=="accounting")
    args=dict(source_company_id=b.id,company_id=a.id,actor_id=cpa.id,mandate_id=row.id,period_id=periods[a.id],now=NOW)
    report=read_portal_movements(db,**args)
    assert report["revenue_minor"]==report["net_income_minor"]=="12345"
    assert report["accounting_equation_balanced"] is True
    with pytest.raises(JournalError,match="period_not_found"):
        read_portal_movements(db,**(args|{"period_id":periods[b.id]}))
    assert cpa.company_id==b.id
    assert db.scalar(select(func.count()).select_from(FinanceJournalEntry))==2
    assert db.scalar(select(func.count()).select_from(FinanceJournalLine))==4
    from backend.app.models.finance_accountant_mandate import FinanceCPAEvent
    events=db.scalars(select(FinanceCPAEvent).where(FinanceCPAEvent.mandate_id==row.id)).all()
    assert sorted(e.action for e in events)==["accepted","issued","report_read"]
    assert all(e.company_id==a.id for e in events)
    assert next(e for e in events if e.action=="report_read").period_id==periods[a.id]
    revoke_mandate(db,company_id=a.id,mandate_id=row.id,owner_id=owner.id,now=NOW);db.commit()
    with pytest.raises(ValueError,match="access_denied"):
        read_portal_movements(db,**args)


def test_verified_existing_account_invitation_and_acceptance_no_tenant_switch(records, monkeypatch):
    from backend.app.services import finance_cpa_mandate as service
    from backend.app.services.auth_service import AuthService, AuthenticationError
    from sqlalchemy import select
    db,a,b,owner,cpa,member=records
    db.delete(member);db.commit()
    kwargs=dict(company_id=a.id,owner_id=owner.id,accountant_id=cpa.id,duration_days=30,request_key="invite-new",now=NOW)
    cpa.email_verified_at=None;db.commit()
    with pytest.raises(ValueError,match="access_denied"):
        service.invite_existing_accountant(db,**kwargs)
    cpa.email_verified_at=NOW;db.commit()
    row=service.invite_existing_accountant(db,**kwargs);db.commit()
    assert service.invite_existing_accountant(db,**(kwargs|{"now":NOW+timedelta(seconds=1)})).id==row.id
    assert row.accepted_at is None
    assert not service.evaluate_mandate(db,company_id=a.id,mandate_id=row.id,actor_id=cpa.id,now=NOW)
    member=db.scalar(select(CompanyMembership).where(CompanyMembership.user_id==cpa.id,CompanyMembership.company_id==a.id))
    assert member is not None and member.is_external_accountant and member.role==UserRole.VIEWER
    assert member.permission_grants=='["accounting:read"]'
    calls=[]
    monkeypatch.setattr(service,"apply_tenant_rls",lambda db,cid,*,bypass:calls.append((cid,bypass)))
    service.accept_portal_invitation(db,source_company_id=b.id,company_id=a.id,actor_id=cpa.id,mandate_id=row.id,now=NOW);db.commit()
    assert calls==[(a.id,False),(b.id,False)] and cpa.company_id==b.id
    assert service.evaluate_mandate(db,company_id=a.id,mandate_id=row.id,actor_id=cpa.id,now=NOW)==frozenset({"accounting:read"})
    cpa.company_id=a.id;db.commit()
    with pytest.raises(AuthenticationError):AuthService(db,None)._assert_active_membership(cpa)


def test_invitation_does_not_convert_existing_employee(records):
    from backend.app.services.finance_cpa_mandate import invite_existing_accountant
    db,a,_,owner,cpa,member=records
    member.is_external_accountant=False;member.role=UserRole.ANALYST;db.commit()
    with pytest.raises(ValueError,match="not_scoped"):
        invite_existing_accountant(db,company_id=a.id,owner_id=owner.id,accountant_id=cpa.id,duration_days=30,request_key="convert",now=NOW)
    assert member.role==UserRole.ANALYST and not member.is_external_accountant


def test_audit_idempotence_and_history_survives_membership_delete(records):
    from sqlalchemy import select
    from backend.app.models.finance_accountant_mandate import FinanceCPAEvent
    db,a,_,owner,cpa,member=records
    row=issue(records);db.commit();uid=row.id
    issue(records);db.commit()
    for _ in range(2):
        accept_mandate(db,company_id=a.id,mandate_id=uid,actor_id=cpa.id,now=NOW);db.commit()
    for _ in range(2):
        revoke_mandate(db,company_id=a.id,mandate_id=uid,owner_id=owner.id,now=NOW);db.commit()
    db.delete(member);db.commit()
    events=db.scalars(select(FinanceCPAEvent).where(FinanceCPAEvent.mandate_id==uid)).all()
    assert sorted(e.action for e in events)==["accepted","issued","revoked"]
    assert all(e.period_id is None for e in events)


def test_unmounted_portal_http_contract_with_isolated_identity_fixture(records, monkeypatch):
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.app.routers import finance_cpa as api
    from backend.app.services.module_entitlement_service import ModuleEntitlementService
    db,a,b,owner,cpa,member=records
    db.delete(member);db.commit()
    monkeypatch.setattr(ModuleEntitlementService,"can_use_module",lambda self,tenant,module:tenant.company_id==a.id and module=="accounting")
    active={"user":owner,"auth_session":None}
    app=FastAPI();app.include_router(api.router)
    app.dependency_overrides[api.get_db]=lambda:db
    app.dependency_overrides[api.get_current_identity]=lambda:SimpleNamespace(user=active["user"],
        company_id=active["user"].company_id,user_id=active["user"].id,auth_session=active["auth_session"])
    with TestClient(app) as client:
        payload={"accountant_id":str(cpa.id),"duration_days":30,"request_key":"http-fixture"}
        assert client.post("/finance-cpa/mandates",json=payload).status_code==403
        assert client.get("/finance-cpa/mandates").status_code==403
        active["auth_session"]=object()
        response=client.post("/finance-cpa/mandates",json=payload)
        assert response.status_code==201,response.text
        mandate=response.json()["mandate_id"]
        owner_list=client.get("/finance-cpa/mandates").json()
        assert owner_list["items"][0]["mandate_id"]==mandate and owner_list["items"][0]["state"]=="pending"
        assert client.get("/finance-cpa/mandates?limit=51").status_code==422
        assert client.post("/finance-cpa/mandates",json=payload).json()["mandate_id"]==mandate
        assert client.post("/finance-cpa/mandates",json={**payload,"duration_days":31}).status_code==409
        accept={"company_id":str(a.id),"mandate_id":mandate}
        assert client.post("/finance-cpa/accept",json=accept).status_code==403
        active["user"]=cpa
        cpa.permission_grants='["users:manage","accounting:read"]';db.commit()
        assert client.get("/finance-cpa/mandates",params={"company_id":str(a.id)}).json()["items"]==[]
        index=client.get("/finance-cpa/my-mandates").json()
        assert len(index["items"])==1 and index["items"][0]["state"]=="pending"
        assert client.post("/finance-cpa/accept",json=accept).json()["accepted"] is True
        assert client.get("/finance-cpa/my-mandates").json()["items"][0]["state"]=="accepted"
        assert client.post("/finance-cpa/reports/financial-movements",json={**accept,"period_id":str(uuid4())}).status_code==403
        assert client.post(f"/finance-cpa/mandates/{mandate}/revoke").status_code==403
        active["user"]=owner
        assert client.post(f"/finance-cpa/mandates/{mandate}/revoke").json()["revoked"] is True
        assert client.get("/finance-cpa/mandates").json()["items"][0]["state"]=="revoked"
        assert client.get("/finance-cpa/my-mandates").json()["items"]==[]
        active["user"]=cpa
        assert client.get("/finance-cpa/my-mandates").json()["items"][0]["state"]=="revoked"
        assert cpa.company_id==b.id

def test_portal_current_mandate_not_hidden_by_future_grant(records):
    from backend.app.services.finance_cpa_mandate import list_portal_mandates
    db,a,b,owner,cpa,_=records
    current=issue(records)
    accept_mandate(db,company_id=a.id,mandate_id=current.id,actor_id=cpa.id,now=NOW)
    later=issue(records,request_key="future",starts_at=NOW+timedelta(days=40),
                expires_at=NOW+timedelta(days=70))
    db.commit()
    def listing(now):
        return list_portal_mandates(db,source_company_id=b.id,actor_id=cpa.id,now=now)["items"][0]
    assert listing(NOW)["mandate_id"]==str(current.id)
    assert listing(NOW)["state"]=="accepted"
    assert listing(NOW+timedelta(days=31))["mandate_id"]==str(later.id)
    assert listing(NOW+timedelta(days=31))["state"]=="scheduled"
    assert listing(NOW+timedelta(days=40))["state"]=="pending"
    assert not evaluate_mandate(db,company_id=a.id,mandate_id=later.id,actor_id=cpa.id,now=NOW+timedelta(days=40))
def test_portal_period_discovery_requires_active_mandate_and_is_tenant_scoped(records, monkeypatch):
    from datetime import date
    from sqlalchemy import select
    from backend.app.services.finance_journal import open_period
    from backend.app.services.finance_cpa_mandate import list_portal_periods
    from backend.app.services.module_entitlement_service import ModuleEntitlementService
    from backend.app.models.finance_accountant_mandate import FinanceCPAEvent
    db,a,b,owner,cpa,_=records
    january=open_period(db,company_id=a.id,start=date(2027,1,1),end=date(2027,1,31),currency="CAD")
    february=open_period(db,company_id=a.id,start=date(2027,2,1),end=date(2027,2,28),currency="CAD")
    foreign=open_period(db,company_id=b.id,start=date(2027,3,1),end=date(2027,3,31),currency="CAD")
    row=issue(records);db.commit()
    args=dict(source_company_id=b.id,company_id=a.id,actor_id=cpa.id,mandate_id=row.id,now=NOW)
    monkeypatch.setattr(ModuleEntitlementService,"can_use_module",lambda self,tenant,module:tenant.company_id==a.id and module=="accounting")
    with pytest.raises(ValueError,match="access_denied"):
        list_portal_periods(db,**args)
    accept_mandate(db,company_id=a.id,mandate_id=row.id,actor_id=cpa.id,now=NOW);db.commit()
    first=list_portal_periods(db,**args,limit=1)
    assert first["has_more"] and first["items"][0]["id"]==str(february.id)
    second=list_portal_periods(db,**args,limit=1,offset=1)
    assert not second["has_more"] and second["items"][0]["id"]==str(january.id)
    assert str(foreign.id) not in str(first) and str(foreign.id) not in str(second)
    assert all(set(item)=={"id","starts_on","ends_on","closed","currency"} for item in first["items"]+second["items"])
    assert len(db.scalars(select(FinanceCPAEvent).where(FinanceCPAEvent.mandate_id==row.id,FinanceCPAEvent.action=="periods_read")).all())==2
    assert cpa.company_id==b.id
    revoke_mandate(db,company_id=a.id,mandate_id=row.id,owner_id=owner.id,now=NOW);db.commit()
    with pytest.raises(ValueError,match="access_denied"):
        list_portal_periods(db,**args)


def test_inactive_client_cannot_use_accountants_paid_session(records, monkeypatch):
    from sqlalchemy import select
    from backend.app.services import finance_cpa_mandate as service
    from backend.app.services.module_entitlement_service import ModuleEntitlementService
    db,a,b,owner,cpa,_=records
    row=issue(records)
    accept_mandate(db,company_id=a.id,mandate_id=row.id,actor_id=cpa.id,now=NOW)
    db.commit()
    monkeypatch.setattr(ModuleEntitlementService,"can_use_module",lambda *args:True)
    account=db.scalar(select(BillingAccount).where(BillingAccount.company_id==a.id))
    args=dict(source_company_id=b.id,company_id=a.id,actor_id=cpa.id,mandate_id=row.id,now=NOW)
    for denied in ("past_due","canceled","inactive"):
        account.status=denied;db.commit()
        with pytest.raises(ValueError,match="subscription_inactive"):
            service.list_portal_periods(db,**args)
        with pytest.raises(ValueError,match="subscription_inactive"):
            service.read_portal_movements(db,**args,period_id=uuid4())
        with pytest.raises(ValueError,match="subscription_inactive"):
            issue(records,request_key="new-"+denied)
    account.status="trialing";db.commit()
    assert service.list_portal_periods(db,**args)["items"]==[]
    db.delete(account);db.commit()
    with pytest.raises(ValueError,match="subscription_inactive"):
        service.list_portal_periods(db,**args)
    assert service.list_owner_mandates(db,company_id=a.id,owner_id=owner.id,now=NOW)["items"][0]["state"]=="accepted"
    revoke_mandate(db,company_id=a.id,mandate_id=row.id,owner_id=owner.id,now=NOW)
    db.commit()
    assert service.list_owner_mandates(db,company_id=a.id,owner_id=owner.id,now=NOW)["items"][0]["state"]=="revoked"
    assert cpa.company_id==b.id
