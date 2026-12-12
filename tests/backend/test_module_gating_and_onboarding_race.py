"""Server-side module gating for CRM / Retail data routes and the onboarding get-or-create race."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.dependencies.module_access import require_module
from backend.app.models import (
    Base,
    BillingAccount,
    Company,
    CompanyModule,
    CompanyModuleStatus,
    CompanyOnboarding,
    Module,
    User,
    UserRole,
)
from backend.app.services.onboarding_service import OnboardingService
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def env(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'gating.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        modules = {}
        for code in ("retail", "crm"):
            modules[code] = Module(name=code.upper(), code=code, version="1.0.0", is_active=True)
            session.add(modules[code])
        session.commit()

        def make(name: str, active: tuple[str, ...]):
            company = Company(
                name=name,
                slug=f"{name.lower()}-{uuid4().hex[:6]}",
                email=f"{uuid4().hex}@example.com",
                country="Canada",
                currency_code="CAD",
                timezone="America/Toronto",
                industry="Retail",
                subscription_plan="professional",
            )
            session.add(company)
            session.flush()
            session.add(BillingAccount(company_id=company.id, plan_code="professional", status="active"))
            user = User(
                company_id=company.id,
                first_name="Owner",
                last_name="User",
                email=f"{uuid4().hex}@example.com",
                password_hash="hash",
                role=UserRole.OWNER,
                email_verified_at=datetime.now(timezone.utc),
            )
            session.add(user)
            for code in active:
                session.add(CompanyModule(
                    company_id=company.id,
                    module_id=modules[code].id,
                    activated_at=datetime.now(timezone.utc) - timedelta(days=1),
                    status=CompanyModuleStatus.ACTIVE,
                ))
            session.commit()
            return company, user

        yield session, make("Entitled", ("crm", "retail")), make("Bare", ())


def _identity(user: User) -> SimpleNamespace:
    return SimpleNamespace(user=user)


@pytest.mark.parametrize("module", ["crm", "retail"])
def test_require_module_blocks_company_without_the_module(env, module) -> None:
    session, (_, entitled_user), (_, bare_user) = env
    guard = require_module(module)

    guard(identity=_identity(entitled_user), db=session)  # type: ignore[arg-type]
    with pytest.raises(HTTPException) as denied:
        guard(identity=_identity(bare_user), db=session)  # type: ignore[arg-type]

    assert denied.value.status_code == 403
    assert denied.value.detail == {"code": "module_inactive", "module": module}


def test_crm_router_and_retail_data_routes_are_module_gated() -> None:
    from backend.app.routers import crm, retail

    def guarded(route) -> bool:
        return any(
            getattr(dep.call, "__name__", "").endswith("_module")
            for dep in route.dependant.dependencies
        ) or any(
            getattr(dep.dependency, "__name__", "").endswith("_module")
            for dep in getattr(crm.router, "dependencies", []) + route.dependencies
        )

    for route in crm.router.routes:
        assert guarded(route), route.path
    shared_source_routes = {"/retail/sources", "/retail/sources/active", "/retail/sources/context", "/retail/sources/enabled", "/retail/assistant"}
    for route in retail.router.routes:
        if route.path in shared_source_routes:
            continue
        assert guarded(route), route.path


def test_onboarding_get_or_create_survives_a_parallel_insert(env) -> None:
    session, (company, user), _ = env
    tenant = TenantContext(company_id=company.id, user_id=user.id)
    service = OnboardingService(session)

    original_get = session.get
    calls = {"n": 0}

    def racing_get(model, ident, *args, **kwargs):
        if model is CompanyOnboarding and calls["n"] == 0:
            calls["n"] += 1
            other = sessionmaker(bind=session.get_bind())()
            other.add(CompanyOnboarding(company_id=ident))
            other.commit()
            other.close()
            return None
        return original_get(model, ident, *args, **kwargs)

    session.get = racing_get  # type: ignore[method-assign]
    try:
        record = service._get_or_create(tenant)
    finally:
        session.get = original_get  # type: ignore[method-assign]

    assert record.company_id == company.id


def _fake_bridge(links, selected_ids):
    return SimpleNamespace(links=links, selected_source_ids=tuple(selected_ids))


def test_retail_status_flags_a_non_commerce_selected_source(monkeypatch) -> None:
    from backend.app.routers import retail as retail_router
    from backend.app.services import source_module_bridge as bridge_module

    tenant = TenantContext(company_id=uuid4(), user_id=uuid4())
    shop = SimpleNamespace(source_id="a", source_name="shop.csv", sector_code="retail", compatible_modules=("retail", "crm"))
    fleet = SimpleNamespace(source_id="b", source_name="fleet.csv", sector_code="transport_logistics", compatible_modules=("accounting",))

    def run(selected):
        monkeypatch.setattr(
            bridge_module.SourceModuleBridgeService, "resolve",
            lambda self, tenant, **kw: _fake_bridge([shop, fleet], selected),
        )
        return retail_router._retail_source_compatibility(None, tenant)

    assert run(["a"]) == {"known": True, "compatible": True, "sector_code": "retail", "source_names": ["shop.csv"]}
    flagged = run(["b"])
    assert flagged["known"] and not flagged["compatible"] and flagged["sector_code"] == "transport_logistics"
    assert run(["a", "b"])["compatible"] is True
    assert run([])["known"] is False


def test_retail_status_compatibility_never_breaks_the_status(monkeypatch) -> None:
    from backend.app.routers import retail as retail_router
    from backend.app.services import source_module_bridge as bridge_module

    def boom(self, tenant, **kw):
        raise RuntimeError("bridge down")

    monkeypatch.setattr(bridge_module.SourceModuleBridgeService, "resolve", boom)
    result = retail_router._retail_source_compatibility(None, TenantContext(company_id=uuid4(), user_id=uuid4()))
    assert result["known"] is False and result["compatible"] is True
