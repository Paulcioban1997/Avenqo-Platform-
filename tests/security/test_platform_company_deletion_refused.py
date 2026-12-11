"""Company deletion requests are refused and leave every company row in place."""
from datetime import datetime, timezone
from uuid import UUID
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from backend.app.core.platform_privacy import enforce_platform_route
from backend.app.database import get_db
from backend.app.dependencies.auth import get_auth_service
from backend.app.models import (
    Base,
    Company,
    CompanyModule,
    CompanyModuleStatus,
    CompanyStatus,
    Module,
    User,
    UserRole,
)
from backend.app.routers import platform_admin

_BUSINESS_ROUTES = (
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
)


@pytest.fixture
def directory_client(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'directory.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        now = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)
        alpha = Company(
            name="Alpha",
            slug="alpha",
            email="private-alpha@example.test",
            country="CA",
            city="Montréal",
            industry="Transport",
            timezone="America/Toronto",
            subscription_plan="professional",
            status=CompanyStatus.ACTIVE,
        )
        beta = Company(
            name="Beta",
            slug="beta",
            email="private-beta@example.test",
            country="CA",
            city="Québec",
            industry="Health",
            timezone="America/Toronto",
            subscription_plan="base",
            status=CompanyStatus.SUSPENDED,
        )
        db.add_all([alpha, beta])
        db.flush()
        module = Module(name="Insights", code="insights", version="1.0.0", is_active=True)
        db.add(module)
        db.flush()
        db.add(CompanyModule(
            company_id=alpha.id,
            module_id=module.id,
            activated_at=now,
            status=CompanyModuleStatus.ACTIVE,
        ))
        user = User(
            company_id=alpha.id,
            first_name="Platform",
            last_name="Operator",
            email="operator@example.com",
            password_hash="test-only",
            role=UserRole.OWNER,
            is_active=True,
            is_platform_admin=True,
            platform_role="PLATFORM_SUPER_ADMIN",
            last_login=now,
        )
        db.add(user)
        db.commit()
        alpha_id = str(alpha.id)
        beta_id = str(beta.id)
        app = FastAPI()
        app.include_router(platform_admin.router, prefix="/api/v1")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_auth_service] = lambda: SimpleNamespace(
            authenticate=lambda token: (SimpleNamespace(), user),
        )
        with TestClient(app) as client:
            client.headers["Authorization"] = "Bearer test-only"
            yield client, db, alpha_id, beta_id


def _company_ids(db) -> set[str]:
    return {str(company_id) for company_id in db.scalars(select(Company.id)).all()}


def test_confirmed_single_and_group_deletion_are_refused_and_remove_no_row(directory_client):
    client, db, alpha_id, beta_id = directory_client
    before = _company_ids(db)
    assert before == {alpha_id, beta_id}
    count_before = db.scalar(select(func.count()).select_from(Company))

    overview = client.get("/api/v1/platform/overview")
    assert overview.status_code == 200, overview.text
    listed = {row["id"]: row for row in overview.json()["companies"]}
    assert listed[alpha_id]["city"] == "Montréal"
    assert listed[alpha_id]["account_status"] == "active"
    assert listed[alpha_id]["enabled_modules"] == ["insights"]
    assert listed[alpha_id]["last_activity_at"] is None
    assert overview.json()["financial_data_limits"]["last_activity"] == "not_connected"
    assert listed[beta_id]["city"] == "Québec"
    assert listed[beta_id]["account_status"] == "suspended"
    assert listed[beta_id]["enabled_modules"] == []
    assert listed[beta_id]["last_activity_at"] is None
    assert "private-alpha" not in overview.text
    assert "operator@example.com" not in overview.text

    missing = client.post("/api/v1/platform/companies/deletion-requests", json={"company_ids": [alpha_id]})
    assert missing.status_code == 422
    assert _company_ids(db) == before

    single = client.post(
        "/api/v1/platform/companies/deletion-requests",
        json={"company_ids": [alpha_id], "confirm": True},
    )
    assert single.status_code == 403, single.text
    assert single.json()["detail"]["code"] == "company_deletion_refused"
    assert db.get(Company, UUID(alpha_id)) is not None
    assert _company_ids(db) == before

    group = client.post(
        "/api/v1/platform/companies/deletion-requests",
        json={"company_ids": [alpha_id, beta_id], "confirm": True},
    )
    assert group.status_code == 403, group.text
    assert group.json()["detail"] == {
        "code": "company_deletion_refused",
        "requested_count": 2,
        "companies_remaining": 2,
    }
    direct = client.delete(f"/api/v1/platform/companies/{alpha_id}")
    assert direct.status_code in {403, 404, 405}
    assert direct.status_code not in {200, 204}
    assert db.scalar(select(func.count()).select_from(Company)) == count_before
    assert db.get(Company, UUID(alpha_id)).name == "Alpha"
    assert db.get(Company, UUID(beta_id)).name == "Beta"


def test_tenant_owner_cannot_delete_companies(directory_client):
    client, db, alpha_id, beta_id = directory_client
    before = _company_ids(db)
    user = db.scalar(select(User).where(User.email == "operator@example.com"))
    user.is_platform_admin = False
    user.platform_role = None
    refused = client.post(
        "/api/v1/platform/companies/deletion-requests",
        json={"company_ids": [alpha_id, beta_id], "confirm": True},
    )
    assert refused.status_code == 403
    assert _company_ids(db) == before


def test_platform_identity_stays_denied_on_tenant_business_routes():
    user = SimpleNamespace(is_platform_admin=True, platform_role="PLATFORM_SUPER_ADMIN")
    enforce_platform_route(user, "POST", "/api/v1/platform/companies/deletion-requests")
    for path in _BUSINESS_ROUTES:
        with pytest.raises(HTTPException) as exc:
            enforce_platform_route(user, "GET", path)
        assert exc.value.status_code == 403
        assert exc.value.detail == "platform_business_access_forbidden"
    with pytest.raises(HTTPException) as exc:
        enforce_platform_route(user, "DELETE", "/api/v1/platform/companies/11111111-1111-1111-1111-111111111111")
    assert exc.value.status_code == 403
