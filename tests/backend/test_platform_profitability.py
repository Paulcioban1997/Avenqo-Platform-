"""Profitability view stays on SaaS metadata and never invents missing costs."""

from types import SimpleNamespace

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.platform_privacy import enforce_platform_route
from backend.app.database import get_db
from backend.app.dependencies.auth import get_auth_service
from backend.app.models import Base, Company, User, UserRole
from backend.app.routers import platform_admin
from payments.candidate_commercial_policy import CANDIDATE_POLICY_APPLIED
from payments.plans import get_plan


def test_live_catalog_prices_are_unchanged():
    assert get_plan("base").monthly_price_cad == 29.99
    assert get_plan("professional").monthly_price_cad == 49.99
    assert CANDIDATE_POLICY_APPLIED is False


def test_profitability_route_is_allowlisted_and_business_routes_stay_closed():
    user = SimpleNamespace(is_platform_admin=True, platform_role="PLATFORM_SUPER_ADMIN")
    enforce_platform_route(user, "GET", "/api/v1/platform/profitability")
    try:
        enforce_platform_route(user, "GET", "/api/v1/accounting/overview")
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("business route must stay forbidden")


def test_profitability_payload_does_not_invent_margin(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'profit.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        company = Company(
            name="Alpha",
            slug="alpha",
            email="alpha@example.test",
            country="CA",
            industry="Transport",
            timezone="America/Toronto",
            subscription_plan="base",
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
            authenticate=lambda token: (SimpleNamespace(), user)
        )
        with TestClient(app) as client:
            client.headers["Authorization"] = "Bearer test-only"
            response = client.get("/api/v1/platform/profitability")
    assert response.status_code == 200
    payload = response.json()
    assert payload["scope"] == "platform_metadata_only"
    assert payload["business_access"] is False
    assert payload["gross_margin"]["value"] is None
    assert payload["gross_margin"]["status"] == "unavailable"
    assert payload["deficit_companies"]["items"] == []
    assert payload["candidate_policy"]["applied"] is False
    assert payload["catalog_reference"][0]["monthly_price_cad"] == 29.99
    blob = str(payload).lower()
    assert "invoice_number" not in blob
    assert "document_text" not in blob
