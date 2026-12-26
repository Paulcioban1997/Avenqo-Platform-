"""PMC command view: stored metadata only, missing money stays empty."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.platform_privacy import enforce_platform_route
from backend.app.database import get_db
from backend.app.dependencies.auth import get_auth_service
from backend.app.models import (
    Base,
    BillingInvoice,
    Company,
    PlatformCompanyClassification,
    User,
    UserRole,
)
from backend.app.routers import platform_admin
from backend.app.services.platform_command_view import project_platform_command


def _overview(**overrides):
    payload = {
        "companies_count": 0,
        "company_classifications": {"commercial": 0, "demo": 0, "test": 0, "to_verify": 0},
        "active_subscriptions": 0,
        "active_trials": 0,
        "avenqo_collected_revenue": [],
        "subscription_collections": [],
        "credit_pack_sales": [],
        "credit_pack_refunds": [],
        "financial_data_limits": {
            "mrr_arr": "not_connected",
            "infrastructure_costs": "not_connected",
            "ai_model_costs": "not_connected",
            "subscription_refunds": "not_reconciled",
            "currency_conversion": "not_performed",
        },
    }
    payload.update(overrides)
    return payload


def test_empty_command_has_no_mock_revenue_mrr_or_cash():
    view = project_platform_command(_overview())
    assert view["read_only"] is True
    assert view["business_access"] is False
    assert view["revenue"] == {
        "status": "not_stored",
        "amounts": [],
        "subscriptions": [],
        "credit_packs": [],
        "credit_pack_refunds": [],
    }


def test_connected_commercial_cohort_with_no_payments_is_verified_zero():
    view = project_platform_command(_overview(
        commercial_data_status="connected",
        metric_availability={"commercial_collections": "zero"},
        company_classifications={"commercial": 1, "demo": 0, "test": 0, "to_verify": 0},
        active_subscriptions=1,
    ))
    assert view["revenue"]["status"] == "zero"
    assert view["revenue"]["amounts"] == []
    assert view["mrr"]["status"] == "not_connected"
    assert view["cash"] == {"status": "not_stored", "amounts": []}
    assert view["mrr"] == {"status": "not_connected", "amounts": []}
    assert view["arr"] == {"status": "not_connected", "amounts": []}
    assert view["currency_conversion"]["status"] == "not_performed"
    blob = str(view)
    assert "245320" not in blob
    assert "7960" not in blob
    assert "converted_total" not in view


def test_command_splits_stored_classifications_and_keeps_currencies_apart():
    view = project_platform_command(_overview(
        companies_count=6,
        company_classifications={"commercial": 2, "demo": 1, "test": 3, "to_verify": 0},
        active_subscriptions=2,
        avenqo_collected_revenue=[
            {"currency": "USD", "amount_minor": 1200},
            {"currency": "CAD", "amount_minor": 500},
        ],
        subscription_collections=[{"currency": "CAD", "amount_minor": 500}],
        credit_pack_sales=[{"currency": "USD", "amount_minor": 1200}],
        mrr=[{"currency": "CAD", "amount_minor": 245320}],
        cash=[{"currency": "CAD", "amount_minor": 7960}],
    ))
    assert view["company_classifications"] == {
        "commercial": 2, "demo": 1, "test": 3, "internal": 0, "to_verify": 0,
    }
    assert view["revenue"]["status"] == "stored"
    assert view["revenue"]["amounts"] == [
        {"currency": "CAD", "amount_minor": 500},
        {"currency": "USD", "amount_minor": 1200},
    ]
    assert view["mrr"]["amounts"] == []
    assert view["cash"]["amounts"] == []
    assert "245320" not in str(view["mrr"])
    assert "7960" not in str(view["cash"])


def test_command_keeps_internal_classification_separate():
    view = project_platform_command(_overview(
        companies_count=3,
        company_classifications={"commercial": 1, "demo": 0, "test": 0, "internal": 2, "to_verify": 0},
    ))
    assert view["company_classifications"] == {
        "commercial": 1, "demo": 0, "test": 0, "internal": 2, "to_verify": 0,
    }


def test_catalog_prices_are_not_turned_into_mrr_when_flag_is_disconnected():
    view = project_platform_command(_overview(
        financial_data_limits={
            "mrr_arr": "not_connected",
            "arr": "not_connected",
            "infrastructure_costs": "not_connected",
            "ai_model_costs": "not_connected",
            "subscription_refunds": "not_reconciled",
            "currency_conversion": "not_performed",
        },
        mrr=[{"currency": "CAD", "amount_minor": 4999}],
        arr=[{"currency": "CAD", "amount_minor": 59988}],
    ))
    assert view["mrr"]["status"] == "not_connected"
    assert view["arr"]["status"] == "not_connected"
    assert view["mrr"]["amounts"] == []
    assert view["arr"]["amounts"] == []


@pytest.fixture
def command_client(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'command.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        commercial = Company(
            name="Alpha", slug="alpha", email="private-alpha@example.test",
            country="CA", industry="Transport", timezone="America/Toronto",
            subscription_plan="professional",
        )
        other = Company(
            name="Beta", slug="beta", email="private-beta@example.test",
            country="CA", industry="Health", timezone="America/Toronto",
            subscription_plan="base",
        )
        db.add_all([commercial, other])
        db.flush()
        db.add(PlatformCompanyClassification(company_id=commercial.id, classification="commercial"))
        now = datetime.now(timezone.utc)
        db.add(BillingInvoice(
            company_id=commercial.id,
            stripe_invoice_id="live-commercial",
            status="paid",
            currency="cad",
            subtotal=500,
            total=500,
            amount_due=0,
            amount_paid=500,
            paid_at=now,
            stripe_livemode=True,
            issued_at=now,
            line_items=[],
            billing_details={},
            tax_identifiers=[],
        ))
        db.add(BillingInvoice(
            company_id=other.id,
            stripe_invoice_id="test-mode-hidden",
            status="paid",
            currency="cad",
            subtotal=900,
            total=900,
            amount_due=0,
            amount_paid=900,
            paid_at=now,
            stripe_livemode=False,
            issued_at=now,
            line_items=[],
            billing_details={},
            tax_identifiers=[],
        ))
        user = User(
            company_id=commercial.id,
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


def test_command_endpoint_returns_stored_revenue_and_empty_mrr(command_client):
    client, _user = command_client
    response = client.get("/api/v1/platform/command")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["company_classifications"] == {
        "commercial": 1, "demo": 0, "test": 0, "internal": 0, "to_verify": 1,
    }
    assert body["revenue"]["amounts"] == [{"currency": "CAD", "amount_minor": 500}]
    # No active commercial subscription with a Live invoice: verified empty, never invented.
    assert body["mrr"] == {"status": "not_stored", "amounts": []}
    assert body["arr"] == {"status": "not_stored", "amounts": []}
    assert body["cash"] == {"status": "not_stored", "amounts": []}
    assert body["read_only"] is True and body["business_access"] is False
    assert "245320" not in response.text
    assert "7960" not in response.text
    assert "private-alpha" not in response.text
    assert "test-mode-hidden" not in response.text
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        denied = client.request(method, "/api/v1/platform/command")
        assert denied.status_code in {403, 405}


def test_tenant_owner_cannot_read_platform_command(command_client):
    client, user = command_client
    user.is_platform_admin = False
    user.platform_role = None
    assert client.get("/api/v1/platform/command").status_code == 403


def test_platform_command_get_is_allowlisted_and_writes_are_not():
    user = SimpleNamespace(is_platform_admin=True, platform_role="PLATFORM_SUPER_ADMIN")
    enforce_platform_route(user, "GET", "/api/v1/platform/command")
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(HTTPException) as exc:
            enforce_platform_route(user, method, "/api/v1/platform/command")
        assert exc.value.status_code == 403
        assert exc.value.detail == "platform_business_access_forbidden"

