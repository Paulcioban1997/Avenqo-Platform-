from __future__ import annotations

import io
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.config.settings import get_settings
from backend.app.core.security import hash_password, verify_password
from backend.app.models.auth_session import AuthSession
from backend.app.models.base import Base, CompanyStatus, UserRole
from backend.app.models.billing import BillingAccount
from backend.app.models.company import Company
from backend.app.models.user import User
from backend.app.routers import account_settings, onboarding
from backend.app.services.billing_service import BillingOperationError, BillingService
from backend.app.services.onboarding_service import OnboardingService
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'account_lifecycle.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as db:
        yield db


class _DummyUploadFile:
    def __init__(self, filename: str, content: bytes, content_type: str) -> None:
        self.filename = filename
        self._content = content
        self.content_type = content_type

    async def read(self) -> bytes:
        return self._content


class _FakeProvider:
    def __init__(self) -> None:
        self.cancelled: list[str] = []
        self.reactivated: list[str] = []

    def cancel_subscription(self, subscription_id: str) -> None:
        self.cancelled.append(subscription_id)

    def reactivate_subscription(self, subscription_id: str) -> None:
        self.reactivated.append(subscription_id)


def _make_company_and_owner(session, *, name="Test Co", plan="professional", sector="retail", platform_admin=False):
    tag = uuid.uuid4().hex[:8]
    company = Company(
        id=uuid.uuid4(),
        name=name,
        slug=f"co-{tag}",
        email=f"co-{tag}@example.test",
        country="CA",
        city="Montréal",
        timezone="America/Toronto",
        industry="Commerce",
        sector_code=sector,
        currency_code="CAD",
        display_currency="CAD",
        subscription_plan=plan,
        status=CompanyStatus.ACTIVE,
    )
    user = User(
        id=uuid.uuid4(),
        company_id=company.id,
        first_name="Alice",
        last_name="Owner",
        email=f"owner-{tag}@example.test",
        password_hash=hash_password("OldPassword123!"),
        role=UserRole.OWNER,
        is_active=True,
        is_platform_admin=platform_admin,
        email_verified_at=datetime.now(timezone.utc),
    )
    session.add_all([company, user])
    session.flush()
    return company, user


def _make_identity(user: User, session_row: AuthSession | None = None):
    return SimpleNamespace(auth_session=session_row, user=user, raw_token="tok", user_id=user.id, company_id=user.company_id)


@pytest.mark.anyio
async def test_logo_upload_normalizes_and_rejects_svg(session):
    company, _ = _make_company_and_owner(session)
    tenant = TenantContext(company_id=company.id)

    img = Image.new("RGBA", (1024, 512), (0, 120, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    res = await onboarding.upload_asset(_DummyUploadFile("logo.png", buf.getvalue(), "image/png"), tenant=tenant, db=session, _=None)
    assert res["content_type"] == "image/png"
    assert res["asset_url"].startswith("/api/v1/onboarding/company-logo?v=")
    assert res["storage_backend"] == "db"
    fetched = onboarding.get_company_logo(tenant=tenant, db=session)
    assert fetched.media_type == "image/png"
    with Image.open(io.BytesIO(fetched.body)) as stored:
        assert stored.size == (512, 256)
    other, _ = _make_company_and_owner(session, name="Other Logo Co")
    with pytest.raises(HTTPException) as exc_other:
        onboarding.get_company_logo(tenant=TenantContext(company_id=other.id), db=session)
    assert exc_other.value.status_code == 404
    assert res["width"] <= 512 and res["height"] <= 512

    # Save & verify persistence and removal via empty string
    svc = OnboardingService(session)
    saved = svc.update_tenant_branding(tenant, {"company_logo_url": res["asset_url"], "logo_placement": "both"})
    assert saved["company_logo_url"] == res["asset_url"]
    cleared = svc.update_tenant_branding(tenant, {"company_logo_url": ""})
    assert cleared["company_logo_url"] == ""

    assert onboarding.delete_company_logo(tenant=tenant, db=session, service=svc, _=None)["deleted"] is True
    with pytest.raises(HTTPException) as exc_missing:
        onboarding.get_company_logo(tenant=tenant, db=session)
    assert exc_missing.value.status_code == 404

    # Reject SVG and corrupt payloads
    with pytest.raises(HTTPException) as exc_svg:
        await onboarding.upload_asset(_DummyUploadFile("bad.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml"), tenant=tenant, db=session, _=None)
    assert exc_svg.value.status_code == 400

    with pytest.raises(HTTPException) as exc_bad:
        await onboarding.upload_asset(_DummyUploadFile("bad.png", b"not-an-image", "image/png"), tenant=tenant, db=session, _=None)
    assert exc_bad.value.status_code == 400


def test_settings_persistence_profile_company_notifications_privacy(session):
    company, owner = _make_company_and_owner(session, sector="retail")
    ident = _make_identity(owner)
    tenant = TenantContext(company_id=company.id)

    account_settings.update_profile(
        account_settings.ProfileUpdateRequest(first_name="Marie", last_name="Tremblay", phone="514-555-0100", job_title="PDG"),
        identity=ident,
        db=session,
    )
    account_settings.update_company_info(
        account_settings.CompanyUpdateRequest(name="Boutique Nord", city="Québec", website="https://example.com"),
        identity=ident,
        tenant=tenant,
        _=None,
        db=session,
    )
    account_settings.update_notifications(
        account_settings.NotificationsUpdateRequest(transactions=False, deliveries=True, alerts=True, appointments=False, emails=True),
        identity=ident,
        db=session,
    )
    account_settings.update_privacy(
        account_settings.PrivacyUpdateRequest(ai_access_datasets=True, ai_access_documents=False, ai_access_transactions=True, retention_days=730),
        identity=ident,
        tenant=tenant,
        _=None,
        db=session,
    )

    snap = account_settings.get_account_settings(identity=ident, tenant=tenant, db=session)
    assert snap["profile"]["first_name"] == "Marie"
    assert snap["company"]["name"] == "Boutique Nord"
    assert snap["company"]["sector_code"] == "retail"
    assert snap["notifications"] == {"transactions": False, "deliveries": True, "alerts": True, "appointments": False, "emails": True}
    assert snap["privacy"]["ai_access_datasets"] is True
    assert snap["privacy"]["retention_days"] == 730


def test_password_change_and_data_export_isolation(session):
    comp_a, owner_a = _make_company_and_owner(session, name="Alpha Corp")
    comp_b, _ = _make_company_and_owner(session, name="Beta Secret Corp")
    now = datetime.now(timezone.utc)
    sess_curr = AuthSession(user_id=owner_a.id, token_hash=uuid.uuid4().hex * 2, created_at=now, expires_at=now + timedelta(days=1))
    sess_other = AuthSession(user_id=owner_a.id, token_hash=uuid.uuid4().hex * 2, created_at=now, expires_at=now + timedelta(days=1))
    session.add_all([sess_curr, sess_other])
    session.flush()
    ident = _make_identity(owner_a, sess_curr)

    res = account_settings.change_password(
        account_settings.PasswordChangeRequest(current_password="OldPassword123!", new_password="NewStrongPassword456!"),
        identity=ident,
        db=session,
    )
    assert res["revoked_other_sessions"] == 1
    assert verify_password("NewStrongPassword456!", session.get(User, owner_a.id).password_hash)

    export_json = account_settings.export_company_data(
        account_settings.DataExportRequest(format="json"),
        identity=ident,
        tenant=TenantContext(company_id=comp_a.id),
        db=session,
    )
    parsed = json.loads(export_json.body.decode("utf-8"))
    assert parsed["company"]["name"] == "Alpha Corp"
    assert "Beta Secret Corp" not in export_json.body.decode("utf-8")
    assert "password_hash" not in export_json.body.decode("utf-8")

    export_csv = account_settings.export_company_data(
        account_settings.DataExportRequest(format="csv"),
        identity=ident,
        tenant=TenantContext(company_id=comp_a.id),
        db=session,
    )
    assert b"Alpha Corp" in export_csv.body
    assert b"Beta Secret Corp" not in export_csv.body


@pytest.mark.parametrize("plan_code", ["base", "professional", "enterprise"])
def test_billing_cancel_and_reactivate_preserves_acquired_rights(session, plan_code):
    company, owner = _make_company_and_owner(session, plan=plan_code)
    now = datetime.now(timezone.utc)
    acct = BillingAccount(
        company_id=company.id,
        plan_code=plan_code,
        status="active",
        stripe_subscription_id=f"sub_{uuid.uuid4().hex[:10]}",
        current_period_end=now + timedelta(days=30),
        price_schedule="legacy_2026",
        acquired_monthly_ai_credits=20000,
    )
    session.add(acct)
    session.commit()

    provider = _FakeProvider()
    svc = BillingService(session, provider, get_settings(), SimpleNamespace(), SimpleNamespace())
    cancelled = svc.cancel(company.id, actor_user_id=owner.id)
    assert cancelled.cancel_at_period_end is True
    assert cancelled.acquired_monthly_ai_credits == 20000
    assert provider.cancelled == [acct.stripe_subscription_id]

    reactivated = svc.reactivate(company.id, actor_user_id=owner.id)
    assert reactivated.cancel_at_period_end is False
    assert reactivated.acquired_monthly_ai_credits == 20000
    assert provider.reactivated == [acct.stripe_subscription_id]

    # Expired period cannot be reactivated
    acct.cancel_at_period_end = True
    acct.current_period_end = now - timedelta(days=1)
    session.commit()
    with pytest.raises(BillingOperationError):
        svc.reactivate(company.id, actor_user_id=owner.id)


def test_delete_user_and_close_company_guards(session):
    comp, owner = _make_company_and_owner(session, name="Closable Co")
    other_comp, other_owner = _make_company_and_owner(session, name="Other Safe Co")
    plat_comp, plat_admin = _make_company_and_owner(session, name="Platform Co", platform_admin=True)
    member = User(
        id=uuid.uuid4(),
        company_id=comp.id,
        first_name="Bob",
        last_name="Member",
        email=f"bob-{uuid.uuid4().hex[:6]}@example.test",
        password_hash=hash_password("MemberPass123!"),
        role=UserRole.USER,
        is_active=True,
    )
    session.add(member)
    session.commit()

    # Platform admin cannot be deleted
    with pytest.raises(HTTPException) as exc_pa:
        account_settings.delete_current_user(
            account_settings.DeleteUserRequest(current_password="OldPassword123!", confirmation_text="SUPPRIMER"),
            Response(),
            identity=_make_identity(plat_admin),
            db=session,
        )
    assert exc_pa.value.status_code == 403

    # Sole owner gets 409
    with pytest.raises(HTTPException) as exc_sole:
        account_settings.delete_current_user(
            account_settings.DeleteUserRequest(current_password="OldPassword123!", confirmation_text="SUPPRIMER"),
            Response(),
            identity=_make_identity(owner),
            db=session,
        )
    assert exc_sole.value.status_code == 409

    # Member wrong password gets 403, right password succeeds
    with pytest.raises(HTTPException) as exc_pw:
        account_settings.delete_current_user(
            account_settings.DeleteUserRequest(current_password="Wrong!", confirmation_text="SUPPRIMER"),
            Response(),
            identity=_make_identity(member),
            db=session,
        )
    assert exc_pw.value.status_code == 403
    out_mem = account_settings.delete_current_user(
        account_settings.DeleteUserRequest(current_password="MemberPass123!", confirmation_text="DELETE"),
        Response(),
        identity=_make_identity(member),
        db=session,
    )
    assert out_mem["deleted"] is True
    assert session.get(User, member.id).is_active is False

    # Close company: platform tenant protected, wrong name 400, owner succeeds without touching other_comp
    with pytest.raises(HTTPException) as exc_plat_co:
        account_settings.close_company(
            account_settings.CloseCompanyRequest(current_password="OldPassword123!", confirmation_company_name="Platform Co", confirm_consequences=True),
            Response(),
            identity=_make_identity(plat_admin),
            tenant=TenantContext(company_id=plat_comp.id),
            provider=None,
            db=session,
        )
    assert exc_plat_co.value.status_code == 403

    with pytest.raises(HTTPException) as exc_name:
        account_settings.close_company(
            account_settings.CloseCompanyRequest(current_password="OldPassword123!", confirmation_company_name="Wrong Name", confirm_consequences=True),
            Response(),
            identity=_make_identity(owner),
            tenant=TenantContext(company_id=comp.id),
            provider=None,
            db=session,
        )
    assert exc_name.value.status_code == 400

    closed = account_settings.close_company(
        account_settings.CloseCompanyRequest(current_password="OldPassword123!", confirmation_company_name="Closable Co", confirm_consequences=True),
        Response(),
        identity=_make_identity(owner),
        tenant=TenantContext(company_id=comp.id),
        provider=None,
        db=session,
    )
    assert closed["closure_requested"] is True
    assert session.get(Company, comp.id).status == CompanyStatus.SUSPENDED
    assert session.get(Company, other_comp.id).status == CompanyStatus.ACTIVE
    assert session.get(User, other_owner.id).is_active is True


def test_marketing_consent_opt_out_is_versioned_and_tenant_bound(session):
    from backend.app.models.audit_log import AuditLogEntry
    from sqlalchemy import select
    from pydantic import ValidationError

    company, owner = _make_company_and_owner(session)
    other, other_owner = _make_company_and_owner(session)
    tenant = TenantContext(company_id=company.id, user_id=owner.id)
    other_tenant = TenantContext(company_id=other.id, user_id=other_owner.id)
    session.commit()
    assert account_settings._marketing_consents(session, tenant, owner) == {
        "marketing_email": False, "marketing_sms": False,
    }
    session.add(AuditLogEntry(
        actor_user_id=owner.id, company_id=company.id,
        action="billing.checkout_consents_recorded", target_type="billing_account",
        safe_metadata={"marketing_email": True, "marketing_sms": False},
        created_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    ))
    session.commit()
    assert account_settings._marketing_consents(session, tenant, owner)["marketing_email"] is True
    assert account_settings._marketing_consents(session, other_tenant, other_owner)["marketing_email"] is False
    with pytest.raises(ValidationError):
        account_settings.MarketingConsentUpdateRequest.model_validate({"marketing_email": "true", "marketing_sms": False})
    payload = account_settings.MarketingConsentUpdateRequest(marketing_email=False, marketing_sms=True)
    with pytest.raises(HTTPException) as exc:
        account_settings.update_marketing_consents(payload, identity=_make_identity(owner), tenant=other_tenant, db=session)
    assert exc.value.status_code == 403
    assert account_settings.update_marketing_consents(payload, identity=_make_identity(owner), tenant=tenant, db=session) == {
        "marketing_email": False, "marketing_sms": True,
    }
    assert account_settings._marketing_consents(session, tenant, owner) == {"marketing_email": False, "marketing_sms": True}
    log = session.scalar(select(AuditLogEntry).where(AuditLogEntry.action == "account.marketing_consents_updated"))
    assert log is not None and log.company_id == company.id and log.actor_user_id == owner.id
    assert log.safe_metadata["revision"] == "2026-12-27-v1"
