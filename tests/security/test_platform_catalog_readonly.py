"""Read-only platform catalog and the tenant-business allowlist."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.platform_privacy import enforce_platform_route
from backend.app.database import get_db
from backend.app.dependencies.auth import get_auth_service
from backend.app.models import Base, Company, User, UserRole
from backend.app.routers import platform_admin


@pytest.fixture
def catalog_client(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'catalog.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        company = Company(
            name="Alpha",
            slug="alpha",
            email="private-alpha@example.test",
            country="CA",
            industry="Transport",
            timezone="America/Toronto",
            subscription_plan="professional",
        )
        db.add(company)
        db.flush()
        user = User(
            company_id=company.id,
            first_name="Platform",
            last_name="Operator",
            email="operator@example.com",
            password_hash="test-only",
            role=UserRole.OWNER,
            is_active=True,
            is_platform_admin=True,
            platform_role="PLATFORM_FINANCE",
        )
        db.add(user)
        db.commit()
        app = FastAPI()
        app.include_router(platform_admin.router, prefix="/api/v1")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_auth_service] = lambda: SimpleNamespace(
            authenticate=lambda token: (SimpleNamespace(), user),
        )
        with TestClient(app) as client:
            client.headers["Authorization"] = "Bearer test-only"
            yield client, user


def test_platform_catalog_is_read_only_and_locks_canonical_figures(catalog_client):
    client, _user = catalog_client
    response = client.get("/api/v1/platform/catalog")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    plans = {plan["code"]: plan for plan in body["plans"]}
    assert plans["base"]["monthly_price_cad"] == 69.99
    assert plans["base"]["included_monthly_credits"] == 15000
    assert plans["professional"]["monthly_price_cad"] == 199.99
    assert plans["professional"]["included_monthly_credits"] == 45000
    assert plans["enterprise"]["monthly_price_cad"] == 449.99
    assert plans["enterprise"]["included_monthly_credits"] == 100000
    add_ons = {pack["code"]: pack for pack in body["credit_add_ons"]}
    assert add_ons["credits_25000"]["kind"] == "add_on"
    assert add_ons["credits_25000"]["credits"] == 25000
    assert add_ons["credits_25000"]["price_cad"] == 69.99
    assert add_ons["credits_25000"]["included_in_monthly_plan"] is False
    assert add_ons["professional_25000"]["kind"] == "add_on"
    assert add_ons["professional_25000"]["credits"] == 25000
    assert add_ons["professional_25000"]["price_cad"] == 25
    assert add_ons["professional_25000"]["included_in_monthly_plan"] is False
    assert plans["base"]["included_monthly_credits"] != 25000
    assert add_ons["credits_25000"]["included_in_monthly_plan"] is False
    assert body["read_only"] is True and body["business_access"] is False
    assert "private-alpha@example.test" not in response.text
    catalog_routes = [
        route for route in platform_admin.router.routes
        if isinstance(route, APIRoute) and route.path == "/platform/catalog"
    ]
    assert len(catalog_routes) == 1
    assert catalog_routes[0].methods is not None
    assert "GET" in catalog_routes[0].methods
    assert {"POST", "PUT", "PATCH", "DELETE"}.isdisjoint(catalog_routes[0].methods)
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        denied = client.request(method, "/api/v1/platform/catalog")
        assert denied.status_code in {403, 405}


def test_tenant_owner_cannot_read_platform_catalog(catalog_client):
    client, user = catalog_client
    user.is_platform_admin = False
    user.platform_role = None
    assert client.get("/api/v1/platform/catalog").status_code == 403


@pytest.mark.parametrize("path", [
    "/api/v1/ocr/documents",
    "/api/v1/legal/documents",
    "/api/v1/accounting/overview",
    "/api/v1/accounting/invoices",
    "/api/v1/crm/clients",
    "/api/v1/employees",
    "/api/v1/hr/employees",
    "/api/v1/tax/overview",
    "/api/v1/tax/export/pack",
    "/api/v1/tax/establishments",
    "/api/v1/voice/business-profile",
    "/api/v1/voice/auth/audit",
])
def test_platform_allowlist_denies_tenant_business_routes(path):
    user = SimpleNamespace(is_platform_admin=True, platform_role="PLATFORM_SUPER_ADMIN")
    with pytest.raises(HTTPException) as exc:
        enforce_platform_route(user, "GET", path)
    assert exc.value.status_code == 403
    assert exc.value.detail == "platform_business_access_forbidden"


def test_platform_catalog_writes_stay_off_the_allowlist():
    user = SimpleNamespace(is_platform_admin=True, platform_role="PLATFORM_FINANCE")
    enforce_platform_route(user, "GET", "/api/v1/platform/catalog")
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(HTTPException) as exc:
            enforce_platform_route(user, method, "/api/v1/platform/catalog")
        assert exc.value.status_code == 403
        assert exc.value.detail == "platform_business_access_forbidden"
