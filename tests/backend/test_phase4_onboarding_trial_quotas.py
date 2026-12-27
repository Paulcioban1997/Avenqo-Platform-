"""Phase 4 Lot Complémentaire tests: 7-day trial, optional subsector, 3 post-trial contracts, quotas & logo validation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base, BillingAccount, Company, CompanyContract, CompanyMembership, User
from backend.app.models.base import Base, CompanyStatus, UserRole
from backend.app.schemas.auth import RegisterRequest
from backend.app.schemas.employees import EmployeeCreateRequest
from backend.app.services.account_notifications import AccountNotifier
from backend.app.services.addon_service import AddonError, capacity_snapshot, quote_addons
from backend.app.services.auth_service import AuthService
from backend.app.services.contract_signature_service import (
    REQUIRED_POST_TRIAL_CONTRACTS,
    ContractSignatureService,
)
from backend.app.services.employee_service import EmployeeService
from backend.app.services.onboarding_service import OnboardingService
from backend.app.services.plan_limits_service import PlanLimitReached, PlanLimitsService
from backend.app.services.tenant_rls import apply_tenant_rls
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'phase4_trial.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as s:
        yield s


class _NoopNotifier(AccountNotifier):
    email_delivery_configured = False

    def send_email_verification(self, recipient: str, token: str) -> None:
        return None

    def send_password_reset(self, recipient: str, token: str) -> None:
        return None


def _base_payload(**overrides):
    tag = uuid4().hex[:8]
    data = {
        "company_name": f"TestCo {tag}",
        "company_email": f"co-{tag}@example.com",
        "first_name": "Claire",
        "last_name": "Tremblay",
        "email": f"owner-{tag}@example.com",
        "password": "StrongPassword!123",
        "country": "Canada",
        "city": "Montréal",
        "timezone": "America/Toronto",
        "industry": "Transport",
        "sector_code": "transport",
        "subsector_code": None,
        "plan_code": "base",
        "billing_cycle": "monthly",
        "selected_modules": ["crm", "ocr"],
        "trial_terms_accepted": True,
    }
    data.update(overrides)
    return data


def test_register_optional_subsector_and_rejects_svg_logo():
    req = RegisterRequest(**_base_payload(subsector_code=""))
    assert req.subsector_code is None

    with pytest.raises(ValidationError):
        RegisterRequest(
            **_base_payload(company_logo_data_url="data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=")
        )

    valid_logo = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    req_logo = RegisterRequest(**_base_payload(company_logo_data_url=valid_logo))
    assert req_logo.company_logo_data_url == valid_logo


def test_signup_creates_7_day_trial_with_open_workspace_and_expiration_gate(db_session, monkeypatch):
    monkeypatch.setenv("CITY_GEOCODING_ENABLED", "false")
    from backend.app.config.settings import get_settings

    get_settings.cache_clear()
    auth = AuthService(db_session, _NoopNotifier())
    company, user, _ = auth.register(RegisterRequest(**_base_payload(plan_code="base", selected_modules=["crm"])))
    apply_tenant_rls(db_session, company.id)

    account = db_session.query(BillingAccount).filter_by(company_id=company.id).one()
    assert account.status == "trialing"
    assert account.trial_started_at is not None
    assert account.current_period_end is not None
    start = account.trial_started_at.replace(tzinfo=timezone.utc) if account.trial_started_at.tzinfo is None else account.trial_started_at
    end = account.current_period_end.replace(tzinfo=timezone.utc) if account.current_period_end.tzinfo is None else account.current_period_end
    delta_days = (end - start).total_seconds() / 86400
    assert 6.9 <= delta_days <= 7.1

    onboarding = OnboardingService(db_session)
    tenant = TenantContext(company_id=company.id, user_id=user.id)
    access = onboarding.workspace_access(tenant)
    assert access["workspace_open"] is True
    assert access["trial_active"] is True
    assert access["activation_state"] == "trial_active"
    assert access["trial_days_remaining"] == 7
    assert access["trial_ai_credits_proposed_cap"] == 1500
    assert access["private_license_required"] is True
    assert access["post_trial_required_contract_types"] == list(REQUIRED_POST_TRIAL_CONTRACTS)
    assert access["post_trial_contracts"]["all_validated"] is False
    assert access["data_deleted_on_expiration"] is False

    # Expire trial -> workspace restricts without deleting data
    account.current_period_end = datetime.now(timezone.utc) - timedelta(hours=1)
    db_session.commit()
    expired_access = onboarding.workspace_access(tenant)
    assert expired_access["workspace_open"] is False
    assert expired_access["trial_expired"] is True
    assert expired_access["activation_state"] == "trial_expired_restricted"
    assert "/data" in expired_access["restricted_allowed_paths"]
    assert "/settings/contracts" in expired_access["restricted_allowed_paths"]


def test_post_trial_three_contracts_status_tracks_missing_and_signed(db_session, monkeypatch):
    monkeypatch.setenv("CITY_GEOCODING_ENABLED", "false")
    from backend.app.config.settings import get_settings

    get_settings.cache_clear()
    auth = AuthService(db_session, _NoopNotifier())
    company, _, _ = auth.register(RegisterRequest(**_base_payload(plan_code="professional", selected_modules=["crm"])))
    apply_tenant_rls(db_session, company.id)

    svc = ContractSignatureService(db_session)
    status_before = svc.post_trial_contracts_status(company.id)
    assert status_before["total_required"] == 3
    assert status_before["signed_count"] == 0
    assert status_before["all_validated"] is False

    # Mark uploaded wet-ink document -> PENDING_VERIFICATION must NOT count as validated
    nda = db_session.query(CompanyContract).filter_by(company_id=company.id, contract_type="MUTUAL_NDA").one()
    nda.status = "PENDING_VERIFICATION"
    db_session.commit()
    status_pending = svc.post_trial_contracts_status(company.id)
    assert status_pending["signed_count"] == 0
    assert "MUTUAL_NDA" in status_pending["pending_validation_types"]
    assert status_pending["all_validated"] is False


def test_base_plan_user_quota_enforced_and_capacity_snapshot_transparent(db_session, monkeypatch):
    monkeypatch.setenv("CITY_GEOCODING_ENABLED", "false")
    from backend.app.config.settings import get_settings

    get_settings.cache_clear()
    auth = AuthService(db_session, _NoopNotifier())
    company, owner, _ = auth.register(RegisterRequest(**_base_payload(plan_code="base", selected_modules=["crm"])))
    apply_tenant_rls(db_session, company.id)

    emp_svc = EmployeeService(db_session, _NoopNotifier())
    tag = uuid4().hex[:6]
    # Owner = seat 1; create seat 2 and seat 3 -> allowed
    for idx in (2, 3):
        emp_svc.create(
            owner,
            EmployeeCreateRequest(
                first_name=f"Emp{idx}",
                last_name="Test",
                email=f"emp{idx}-{tag}@example.com",
                password="StrongPassword!123",
                role=UserRole.USER,
                job_title="Analyst",
            ),
        )
    # Seat 4 on Base (max_users=3) -> MUST fail
    with pytest.raises(PlanLimitReached):
        emp_svc.create(
            owner,
            EmployeeCreateRequest(
                first_name="Emp4",
                last_name="Test",
                email=f"emp4-{tag}@example.com",
                password="StrongPassword!123",
                role=UserRole.USER,
                job_title="Analyst",
            ),
        )

    snap = capacity_snapshot(db_session, company.id)
    assert snap["plan_code"] == "base"
    assert snap["included_users"] == 3
    assert snap["max_users"] == 3
    assert snap["active_users"] == 3
    assert snap["available_seats"] == 0
    assert snap["extra_user_addon_price_cad"] == 7.99
    assert snap["extensible_via_addon"] is False
    with pytest.raises(AddonError, match="absolute_plan_seat_cap"):
        quote_addons(db_session, company.id, {"extra_user": 1}, "month")
    assert snap["data_deleted"] is False


def test_card_first_sandbox_signup_waits_for_stripe(db_session, monkeypatch):
    from backend.app.config.settings import get_settings
    monkeypatch.setenv("ENVIRONMENT", "sandbox")
    monkeypatch.setenv("AUTH_JWT_SECRET", uuid4().hex + uuid4().hex)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_" + uuid4().hex)
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_" + uuid4().hex)
    monkeypatch.setenv("SANDBOX_CARD_FIRST_SIGNUP_ENABLED", "true")
    monkeypatch.setenv("CITY_GEOCODING_ENABLED", "false")
    get_settings.cache_clear()
    try:
        auth = AuthService(db_session, _NoopNotifier())
        with pytest.raises(ValueError, match="Explicit acceptance"):
            auth.register(RegisterRequest(**_base_payload(trial_terms_accepted=False)))
        payload = _base_payload()
        payload.pop("trial_terms_accepted")
        with pytest.raises(ValueError, match="Explicit acceptance"):
            auth.register(RegisterRequest(**payload))
        company, user, _ = auth.register(RegisterRequest(**_base_payload(selected_modules=["crm"])))
        account = db_session.query(BillingAccount).filter_by(company_id=company.id).one()
        assert account.status == "pending_card"
        assert account.billing_mode == "test"
        assert account.trial_started_at is None and account.current_period_end is None
        tenant = TenantContext(company_id=company.id, user_id=user.id)
        onboarding = OnboardingService(db_session)
        assert onboarding._active_module_codes(tenant) == ()
        access = onboarding.workspace_access(tenant)
        assert not access["workspace_open"] and not access["trial_active"]
        assert not access["stripe_confirmed"]
    finally:
        get_settings.cache_clear()
