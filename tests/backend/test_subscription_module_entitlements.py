from uuid import uuid4

import pytest
from sqlalchemy import String, cast, create_engine, select, update
from sqlalchemy.orm import Session

from backend.app.models import Base, Company, CompanyModule, Module, TenantAICreditBalance
from backend.app.services.module_entitlement_service import (
    ModuleEntitlementService,
    ModuleEntitlementState,
    ModuleLimitReached,
    ModuleUnavailable,
)
from modules.registry import BusinessModuleDefinition, ModuleAvailability
from shared.ai_engine.contracts import TenantContext


AVAILABLE_KEYS = (
    "retail", "crm", "marketing", "appointments", "accounting",
    "ocr", "hr", "voice", "media", "legal",
)
TEST_REGISTRY = tuple(
    BusinessModuleDefinition(
        key,
        key.title(),
        f"{key} module",
        ModuleAvailability.AVAILABLE,
        "test",
        premium=key in {"voice", "media"},
    )
    for key in AVAILABLE_KEYS
) + (
    BusinessModuleDefinition(
        "workflow",
        "Workflow",
        "Coming soon module",
        ModuleAvailability.COMING_SOON,
        "test",
    ),
)


@pytest.fixture
def db() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def _company(db: Session, plan: str, slug: str) -> Company:
    company = Company(
        name=slug,
        slug=slug,
        email=f"{slug}@example.com",
        country="CA",
        timezone="America/Toronto",
        industry="retail",
        subscription_plan=plan,
    )
    db.add(company)
    db.flush()
    return company


def _service(db: Session) -> ModuleEntitlementService:
    return ModuleEntitlementService(db, registry=TEST_REGISTRY)


def test_demo_limit_swap_core_and_credit_independence(db: Session) -> None:
    company = _company(db, "demo", "demo-company")
    tenant = TenantContext(company.id)
    credits = TenantAICreditBalance(
        company_id=company.id,
        monthly_period="2026-09",
        monthly_used=4,
        purchased_balance=9,
    )
    db.add(credits)
    service = _service(db)

    initial = service.summary(tenant)
    assert initial.module_limit == 2
    assert initial.active_modules == ()
    assert initial.remaining_module_slots == 2
    assert "billing" not in {module.key for module in initial.modules}
    assert next(module for module in initial.modules if module.key == "retail").state == ModuleEntitlementState.AVAILABLE

    service.activate_module(tenant, "crm")
    service.activate_module(tenant, "marketing")
    with pytest.raises(ModuleLimitReached, match="supports 2 active modules"):
        service.activate_module(tenant, "accounting")

    service.deactivate_module(tenant, "crm")
    swapped = service.activate_module(tenant, "accounting")
    assert set(swapped.active_modules) == {"marketing", "accounting"}
    assert swapped.remaining_module_slots == 0
    assert credits.monthly_used == 4
    assert credits.purchased_balance == 9


def test_professional_limit_and_swap(db: Session) -> None:
    company = _company(db, "professional", "professional-company")
    tenant = TenantContext(company.id)
    service = _service(db)

    for key in AVAILABLE_KEYS[:5]:
        service.activate_module(tenant, key)
    assert service.summary(tenant).module_limit == 5
    with pytest.raises(ModuleLimitReached, match="supports 5 active modules"):
        service.activate_module(tenant, AVAILABLE_KEYS[5])

    service.deactivate_module(tenant, AVAILABLE_KEYS[0])
    summary = service.activate_module(tenant, AVAILABLE_KEYS[5])
    assert len(summary.active_modules) == 5
    assert AVAILABLE_KEYS[5] in summary.active_modules


def test_enterprise_all_available_and_coming_soon_never_consumes_slot(db: Session) -> None:
    company = _company(db, "enterprise", "enterprise-company")
    tenant = TenantContext(company.id)
    service = _service(db)

    for key in AVAILABLE_KEYS:
        service.activate_module(tenant, key)
    summary = service.summary(tenant)
    assert summary.module_limit is None
    assert summary.remaining_module_slots is None
    assert set(summary.active_modules) == set(AVAILABLE_KEYS)

    with pytest.raises(ModuleUnavailable):
        service.activate_module(tenant, "workflow")
    after = service.summary(tenant)
    assert len(after.active_modules) == len(AVAILABLE_KEYS)
    assert next(module for module in after.modules if module.key == "workflow").state == ModuleEntitlementState.COMING_SOON


def test_existing_rows_are_preserved_and_tenant_isolation_is_strict(db: Session) -> None:
    company_a = _company(db, "demo", "tenant-a")
    company_b = _company(db, "demo", "tenant-b")
    module = Module(name="Retail", code="retail")
    db.add(module)
    db.flush()
    existing = CompanyModule(
        id=uuid4(),
        company_id=company_a.id,
        module_id=module.id,
        activated_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
    )
    db.add(existing)
    db.flush()
    service = _service(db)

    assert service.can_use_module(TenantContext(company_a.id), "retail") is True
    assert service.can_use_module(TenantContext(company_b.id), "retail") is False
    service.activate_module(TenantContext(company_b.id), "crm")
    service.deactivate_module(TenantContext(company_b.id), "retail")

    assert db.scalar(select(CompanyModule).where(CompanyModule.id == existing.id)) is existing


def test_postgres_uppercase_status_label_remains_an_active_entitlement(db: Session) -> None:
    company = _company(db, "professional", "uppercase-status")
    tenant = TenantContext(company.id)
    service = _service(db)
    service.activate_module(tenant, "retail")
    row = db.scalar(select(CompanyModule).where(CompanyModule.company_id == company.id))
    db.execute(update(CompanyModule).where(CompanyModule.id == row.id).values(status="ACTIVE"))
    db.expire_all()
    stored = db.scalar(select(cast(CompanyModule.status, String)).where(CompanyModule.id == row.id))
    assert str(stored).upper() == "ACTIVE"
    assert "retail" in service.get_active_modules(tenant)
    db.execute(update(CompanyModule).where(CompanyModule.id == row.id).values(status="INACTIVE"))
    db.expire_all()
    assert "retail" not in service.get_active_modules(tenant)

def test_current_downgrade_caps_effective_access_without_deleting_rows(db: Session) -> None:
    from backend.app.models import BillingAccount
    company = _company(db, "professional", "downgraded")
    tenant = TenantContext(company.id)
    account = BillingAccount(company_id=company.id, plan_code="professional", status="active", price_schedule="current")
    db.add(account)
    db.flush()
    service = _service(db)
    for key in ("crm", "retail", "accounting"):
        service.activate_module(tenant, key)
    assert len(service.get_active_modules(tenant)) == 3
    account.plan_code = "base"
    db.flush()
    assert set(service.get_active_modules(tenant)) == {"crm", "retail"}
    assert not service.can_use_module(tenant, "accounting")
    assert len(list(db.scalars(select(CompanyModule).where(CompanyModule.company_id == company.id)))) == 3
    with pytest.raises(ModuleLimitReached):
        service.activate_module(tenant, "marketing")
    account.plan_code = "professional"
    db.flush()
    assert set(service.get_active_modules(tenant)) == {"crm", "retail", "accounting"}


def test_legacy_contract_preserves_existing_entitlements(db: Session) -> None:
    from backend.app.models import BillingAccount
    company = _company(db, "professional", "legacy-contract")
    tenant = TenantContext(company.id)
    account = BillingAccount(company_id=company.id, plan_code="professional", status="active", price_schedule="legacy_2026")
    db.add(account)
    db.flush()
    service = _service(db)
    for key in ("crm", "retail", "accounting"):
        service.activate_module(tenant, key)
    account.plan_code = "base"
    db.flush()
    assert set(service.get_active_modules(tenant)) == {"crm", "retail", "accounting"}
    with pytest.raises(ModuleLimitReached):
        service.activate_module(tenant, "marketing")


def test_real_catalog_has_ten_commercial_modules() -> None:
    from modules.registry import BUSINESS_MODULE_REGISTRY
    from pathlib import Path
    import re
    selectable = {module.key for module in BUSINESS_MODULE_REGISTRY if module.is_available and not module.included}
    assert len(selectable) == 13
    # Catch drift between the canonical server catalog and the web localization key list.
    source = (Path(__file__).resolve().parents[2] / "web/src/lib/i18n/commercial-module-names.ts").read_text(encoding="utf-8")
    declaration = source.split("export const COMMERCIAL_MODULE_KEYS = ", 1)[1].split(" as const", 1)[0]
    assert set(re.findall(r'"([a-z_]+)"', declaration)) == selectable


def test_server_verified_module_addon_and_revocation(db: Session) -> None:
    from backend.app.models import BillingAccount
    from backend.app.models.billing_addon import BillingAddon
    company = _company(db, "base", "addon-module")
    tenant = TenantContext(company.id)
    db.add(BillingAccount(company_id=company.id, plan_code="base", status="active", price_schedule="current"))
    addon = BillingAddon(company_id=company.id, addon_code="extra_module", quantity=1, status="pending", billing_interval="month")
    db.add(addon)
    db.flush()
    service = _service(db)
    service.activate_module(tenant, "crm")
    service.activate_module(tenant, "retail")
    with pytest.raises(ModuleLimitReached):
        service.activate_module(tenant, "accounting")
    addon.status = "active"
    db.flush()
    service.activate_module(tenant, "accounting")
    assert service.get_module_limit(tenant) == 3
    addon.status = "cancelled"
    db.flush()
    assert service.get_module_limit(tenant) == 2
    assert not service.can_use_module(tenant, "accounting")
    assert len(list(db.scalars(select(CompanyModule).where(CompanyModule.company_id == company.id)))) == 3


def test_postgres_concurrent_module_activations_respect_company_limit() -> None:
    import os
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy.engine import make_url
    from backend.app.models import BillingAccount
    from backend.app.models.billing_addon import BillingAddon

    url = os.getenv("AVENQO_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Isolated PostgreSQL integration URL required")
    assert make_url(url).host in {"127.0.0.1", "localhost"}, "Never target a deployed database"
    engine = create_engine(url)
    try:
        Base.metadata.create_all(engine, tables=[
            Company.__table__, Module.__table__, CompanyModule.__table__,
            BillingAccount.__table__, BillingAddon.__table__,
        ])
        with Session(engine) as db:
            company = _company(db, "base", f"module-race-{uuid4().hex}")
            tenant = TenantContext(company.id)
            db.add(BillingAccount(company_id=company.id, plan_code="base", status="active"))
            db.flush()
            _service(db).activate_module(tenant, "retail")
            db.commit()
        barrier = Barrier(2)

        def attempt(key: str) -> bool:
            with Session(engine) as db:
                barrier.wait(timeout=15)
                try:
                    _service(db).activate_module(tenant, key)
                    db.commit()
                    return True
                except ModuleLimitReached:
                    db.rollback()
                    return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(attempt, ("crm", "accounting"))) == [False, True]
        with Session(engine) as db:
            assert len(_service(db).get_active_modules(tenant)) == 2
    finally:
        engine.dispose()


@pytest.mark.parametrize("plan,capacity,unlimited", [("base", 10, True), ("professional", 50, True), ("enterprise", 200, True), ("custom_enterprise", 200, False)])
def test_postgres_concurrent_invitations_follow_public_or_bespoke_policy(plan, capacity, unlimited):
    import os
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timedelta, timezone
    from threading import Barrier
    from sqlalchemy.engine import make_url
    from backend.app.models import BillingAccount, CompanyMembership, User, UserRole
    from backend.app.models.billing_addon import BillingAddon
    from backend.app.models.enterprise_override import EnterpriseOverride
    from backend.app.models.workspace import EmployeeInvitation
    from backend.app.services.plan_limits_service import PlanLimitReached, PlanLimitsService

    url = os.getenv("AVENQO_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Isolated PostgreSQL integration URL required")
    assert make_url(url).host in {"127.0.0.1", "localhost"}, "Never target a deployed database"
    engine = create_engine(url)
    try:
        Base.metadata.create_all(engine, tables=[
            Company.__table__, User.__table__, CompanyMembership.__table__,
            BillingAccount.__table__, BillingAddon.__table__, EnterpriseOverride.__table__,
            EmployeeInvitation.__table__,
        ])
        with Session(engine) as db:
            company = _company(db, plan, f"seat-race-{uuid4().hex}")
            company_id = company.id
            db.add(BillingAccount(company_id=company_id, plan_code=plan, status="active"))
            db.add(EnterpriseOverride(company_id=company_id, quota_overrides={"max_users": capacity}))
            users = [User(company_id=company_id, email=f"{uuid4().hex}@example.com",
                          first_name="QA", last_name="Seat", password_hash="synthetic",
                          role=UserRole.OWNER if i == 0 else UserRole.USER, is_active=True)
                     for i in range(capacity - 1)]
            db.add_all(users)
            db.flush()
            owner_id = users[0].id
            db.commit()
        barrier = Barrier(2)

        def invite(_: int) -> bool:
            with Session(engine) as db:
                barrier.wait(timeout=15)
                try:
                    PlanLimitsService(db).ensure_user_capacity(company_id)
                    db.add(EmployeeInvitation(
                        company_id=company_id, invited_by_user_id=owner_id,
                        email=f"{uuid4().hex}@example.com", token_hash=uuid4().hex,
                        expires_at=datetime.now(timezone.utc) + timedelta(days=1),
                    ))
                    db.commit()
                    return True
                except PlanLimitReached:
                    db.rollback()
                    return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(invite, (1, 2))) == ([True, True] if unlimited else [False, True])
        with Session(engine) as db:
            service = PlanLimitsService(db)
            assert len(service.active_user_ids(company_id)) == capacity - 1
            assert service.pending_invitation_count(company_id) == (2 if unlimited else 1)
    finally:
        engine.dispose()
