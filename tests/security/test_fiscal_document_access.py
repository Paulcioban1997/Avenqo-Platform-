"""Fiscal documents in Accounting: PMC Super Admin and Voice get no rows."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from backend.app.database import get_db
from backend.app.dependencies.auth import get_auth_service
from backend.app.models import (
    Base,
    BillingAccount,
    Company,
    CompanyMembership,
    TaxPreparation,
    User,
    UserRole,
)
from backend.app.routers import tax
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.voice.tool_guard import VoiceToolDenied, VoiceToolGuard
from shared.ai_engine.contracts import TenantContext


RAW_IDENTIFIER = "SIN-RAW-998877"


def _company(db, slug: str) -> Company:
    company = Company(
        name=slug,
        slug=slug,
        email=f"{slug}@example.test",
        country="CA",
        industry="Services",
        timezone="America/Toronto",
        subscription_plan="enterprise",
    )
    db.add(company)
    db.flush()
    db.add(BillingAccount(company_id=company.id, plan_code="enterprise", status="active"))
    return company


def _user(db, company: Company, *, role: UserRole, email: str, platform: bool = False) -> User:
    user = User(
        company_id=company.id,
        first_name="Fiscal",
        last_name=role.value,
        email=email,
        password_hash="test-only",
        role=role,
        is_active=True,
        is_platform_admin=platform,
        platform_role="PLATFORM_SUPER_ADMIN" if platform else None,
    )
    db.add(user)
    db.flush()
    db.add(CompanyMembership(company_id=company.id, user_id=user.id, role=role, is_active=True))
    return user


def _filing(db, company: Company, *, form_code: str, status: str, approver: User | None) -> TaxPreparation:
    row = TaxPreparation(
        company_id=company.id,
        fiscal_year=2026,
        country_code="CA",
        subdivision_code="CA-QC",
        authority="CRA",
        form_code=form_code,
        form_category="federal",
        status=status,
        summary_json={"sin": RAW_IDENTIFIER, "label": form_code},
        approved_by_user_id=approver.id if approver is not None else None,
    )
    db.add(row)
    db.flush()
    return row


def test_platform_and_voice_receive_no_fiscal_rows_company_sees_only_its_own(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fiscal.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        alpha = _company(db, "alpha-fiscal")
        beta = _company(db, "beta-fiscal")
        owner = _user(db, alpha, role=UserRole.OWNER, email="owner-alpha@example.test")
        analyst = _user(db, alpha, role=UserRole.ANALYST, email="analyst-alpha@example.test")
        viewer = _user(db, alpha, role=UserRole.VIEWER, email="viewer-alpha@example.test")
        platform = _user(db, alpha, role=UserRole.OWNER, email="pmc-admin@example.test", platform=True)
        other = _user(db, beta, role=UserRole.OWNER, email="owner-beta@example.test")
        ModuleEntitlementService(db).activate_module(TenantContext(company_id=alpha.id, user_id=owner.id), "accounting")
        ModuleEntitlementService(db).activate_module(TenantContext(company_id=beta.id, user_id=other.id), "accounting")
        draft = _filing(db, alpha, form_code="FORM-A-DRAFT", status="draft_generated", approver=None)
        approved = _filing(db, alpha, form_code="FORM-A-APPROVED", status="approved", approver=owner)
        foreign = _filing(db, beta, form_code="FORM-B-ONLY", status="draft_generated", approver=None)
        db.commit()
        stored = db.scalar(select(func.count()).select_from(TaxPreparation))

        users = {
            "owner": owner,
            "analyst": analyst,
            "viewer": viewer,
            "platform": platform,
        }
        app = FastAPI()
        app.include_router(tax.router, prefix="/api/v1")
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_auth_service] = lambda: SimpleNamespace(
            authenticate=lambda token: (SimpleNamespace(), users[token])
        )
        with TestClient(app) as client:
            def get(token: str, **headers: str):
                return client.get(
                    "/api/v1/tax/documents",
                    headers={"Authorization": f"Bearer {token}", **headers},
                    params={"company_id": str(beta.id)},
                )

            refused_platform = get("platform")
            assert refused_platform.status_code == 403
            assert refused_platform.json()["detail"] == "platform_business_access_forbidden"
            assert "documents" not in refused_platform.json()
            assert RAW_IDENTIFIER not in refused_platform.text
            assert "FORM-A-DRAFT" not in refused_platform.text
            assert "FORM-B-ONLY" not in refused_platform.text

            refused_voice = get("owner", **{"x-avenqo-channel": "voice"})
            assert refused_voice.status_code == 403
            assert refused_voice.json()["detail"] == "fiscal_documents_forbidden"
            assert "documents" not in refused_voice.json()
            assert RAW_IDENTIFIER not in refused_voice.text
            assert draft.form_code not in refused_voice.text
            assert foreign.form_code not in refused_voice.text

            with pytest.raises(VoiceToolDenied, match="fiscal_documents_forbidden"):
                VoiceToolGuard(db).authorize(
                    TenantContext(company_id=alpha.id, user_id=owner.id),
                    "list_fiscal_documents",
                    {"tax:read", "data:read", "ai:use"},
                    user_id=owner.id,
                )

            viewer_response = get("viewer")
            assert viewer_response.status_code == 403
            assert "documents" not in viewer_response.json()
            assert RAW_IDENTIFIER not in viewer_response.text

            own = get("analyst")
            assert own.status_code == 200, own.text
            body = own.json()
            assert body["human_validation_required"] is True
            codes = {row["form_code"] for row in body["documents"]}
            assert codes == {"FORM-A-DRAFT", "FORM-A-APPROVED"}
            by_code = {row["form_code"]: row for row in body["documents"]}
            assert by_code["FORM-A-DRAFT"]["posting_allowed"] is False
            assert by_code["FORM-A-DRAFT"]["human_validation_required"] is True
            assert by_code["FORM-A-APPROVED"]["posting_allowed"] is True
            assert by_code["FORM-A-APPROVED"]["id"] == str(approved.id)
            assert RAW_IDENTIFIER not in own.text
            assert foreign.form_code not in own.text
            assert all("***" in str(row["summary"].get("sin")) for row in body["documents"])

        assert db.scalar(select(func.count()).select_from(TaxPreparation)) == stored
        assert db.get(TaxPreparation, foreign.id) is not None
