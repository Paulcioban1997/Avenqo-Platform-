"""Platform overview KPI provenance: scopes, zeros, and commercial isolation."""

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.database import get_db
from backend.app.dependencies.auth import get_auth_service
from backend.app.models import (
    Base,
    BillingAccount,
    BillingInvoice,
    Company,
    PlatformCompanyClassification,
    TenantAICreditBalance,
    User,
    UserRole,
)
from backend.app.routers import platform_admin
from backend.app.services.platform_command_view import project_platform_command
from backend.app.services.platform_overview_stats import build_platform_overview


@pytest.fixture
def stats_db(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'platform-stats.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)
    with factory() as db:
        commercial = Company(
            name="Produits Ero",
            slug="produits-ero",
            email="private-ero@example.test",
            country="CA",
            industry="Retail",
            timezone="America/Montreal",
            subscription_plan="base",
        )
        test_company = Company(
            name="Arcocim",
            slug="arcocim",
            email="private-arcocim@example.test",
            country="CA",
            industry="Construction",
            timezone="America/Montreal",
            subscription_plan="professional",
        )
        unverified = Company(
            name="Orion Santé",
            slug="orion",
            email="private-orion@example.test",
            country="CA",
            industry="Health",
            timezone="America/Toronto",
            subscription_plan="demo",
        )
        db.add_all([commercial, test_company, unverified])
        db.flush()
        db.add(PlatformCompanyClassification(company_id=commercial.id, classification="commercial"))
        db.add(PlatformCompanyClassification(company_id=test_company.id, classification="test"))
        # Prefer billing plan_code over lagging company.subscription_plan.
        db.add(BillingAccount(company_id=commercial.id, plan_code="professional", status="active"))
        db.add(BillingAccount(company_id=test_company.id, plan_code="professional", status="trialing"))
        db.add(TenantAICreditBalance(
            company_id=commercial.id,
            monthly_period=now.strftime("%Y-%m"),
            monthly_used=0,
        ))
        # Arcocim has no balance row for the period → null, not zero.
        db.add(BillingInvoice(
            company_id=commercial.id,
            stripe_invoice_id="live-commercial",
            status="paid",
            currency="cad",
            subtotal=4999,
            total=4999,
            amount_due=0,
            amount_paid=4999,
            paid_at=now,
            stripe_livemode=True,
            issued_at=now,
            line_items=[],
            billing_details={},
            tax_identifiers=[],
        ))
        db.add(BillingInvoice(
            company_id=commercial.id,
            stripe_invoice_id="test-mode-commercial-hidden",
            status="paid",
            currency="cad",
            subtotal=100,
            total=100,
            amount_due=0,
            amount_paid=100,
            paid_at=now,
            stripe_livemode=False,
            issued_at=now,
            line_items=[],
            billing_details={},
            tax_identifiers=[],
        ))
        db.add(BillingInvoice(
            company_id=test_company.id,
            stripe_invoice_id="test-company-payment",
            status="paid",
            currency="cad",
            subtotal=2500,
            total=2500,
            amount_due=0,
            amount_paid=2500,
            paid_at=now,
            stripe_livemode=False,
            issued_at=now,
            line_items=[],
            billing_details={},
            tax_identifiers=[],
        ))
        db.add(BillingInvoice(
            company_id=unverified.id,
            stripe_invoice_id="unclassified-payment",
            status="paid",
            currency="cad",
            subtotal=900,
            total=900,
            amount_due=0,
            amount_paid=900,
            paid_at=now,
            stripe_livemode=True,
            issued_at=now,
            line_items=[],
            billing_details={},
            tax_identifiers=[],
        ))
        operator = User(
            company_id=commercial.id,
            first_name="Platform",
            last_name="Owner",
            email="platform-owner@example.test",
            password_hash="test-only",
            role=UserRole.OWNER,
            is_active=True,
            is_platform_admin=True,
            platform_role="PLATFORM_SUPER_ADMIN",
        )
        db.add(operator)
        db.commit()
        yield db, now, {
            "commercial": commercial.id,
            "test": test_company.id,
            "unverified": unverified.id,
        }


def test_commercial_live_revenue_excludes_test_and_unclassified(stats_db):
    db, now, ids = stats_db
    overview = build_platform_overview(db, company_scope="all", now=now)
    assert overview["companies_count"] == 3
    assert overview["company_classifications"] == {
        "commercial": 1, "test": 1, "demo": 0, "internal": 0, "to_verify": 1,
    }
    assert overview["avenqo_collected_revenue"] == [{"currency": "CAD", "amount_minor": 4999}]
    assert overview["subscription_collections"] == [{"currency": "CAD", "amount_minor": 4999}]
    assert overview["collections_by_classification"]["test"]["collected"] == [
        {"currency": "CAD", "amount_minor": 2500},
    ]
    assert overview["collections_by_classification"]["test"]["test_mode_collections"] == [
        {"currency": "CAD", "amount_minor": 2500},
    ]
    assert overview["excluded_provenance"]["commercial_non_live_invoices"] == 1
    assert overview["excluded_provenance"]["to_verify_paid_invoices"] == 1
    assert "2500" not in str(overview["avenqo_collected_revenue"])
    assert "900" not in str(overview["avenqo_collected_revenue"])
    assert "private-" not in str(overview)


def test_internal_company_is_counted_without_inflating_commercial_live_revenue(stats_db):
    db, now, ids = stats_db
    db.add(PlatformCompanyClassification(company_id=ids["unverified"], classification="internal"))
    db.commit()
    overview = build_platform_overview(db, company_scope="all", now=now)
    assert overview["company_classifications"] == {
        "commercial": 1, "test": 1, "demo": 0, "internal": 1, "to_verify": 0,
    }
    assert overview["avenqo_collected_revenue"] == [{"currency": "CAD", "amount_minor": 4999}]
    assert overview["subscription_collections"] == [{"currency": "CAD", "amount_minor": 4999}]
    internal = build_platform_overview(db, company_scope="internal", now=now)
    expected = [{"currency": "CAD", "amount_minor": 900}]
    assert internal["scoped_companies_count"] == 1
    assert internal["scoped_collections"]["status"] == "stored"
    assert internal["scoped_collections"]["collected"] == expected
    assert internal["scoped_collections"]["collected_by_period"]["month"] == expected
    assert internal["collections_by_classification"]["internal"]["live_collections"] == expected
    assert internal["collections_by_classification"]["internal"]["test_mode_collections"] == []
    assert internal["excluded_provenance"]["to_verify_paid_invoices"] == 0
    assert internal["avenqo_collected_revenue"] == [{"currency": "CAD", "amount_minor": 4999}]
    stats = internal["statistics"]["internal_view"]
    assert stats["classes"] == ["internal"]
    assert stats["companies"]["total"] == 1
    assert stats["money"]["cashed_live_non_commercial"] == expected
    assert stats["money"]["revenue_commercial_live"] == []


def test_internal_scope_without_accounts_does_not_fall_back_to_commercial(stats_db):
    db, now, _ids = stats_db
    internal = build_platform_overview(db, company_scope="internal", now=now)
    assert internal["scoped_companies_count"] == 0
    assert internal["scoped_collections"]["status"] == "unavailable"
    assert internal["scoped_collections"]["collected"] == []
    assert internal["collections_by_classification"]["internal"]["status"] == "unavailable"
    assert internal["avenqo_collected_revenue"] == [{"currency": "CAD", "amount_minor": 4999}]


def test_scope_filter_changes_subscription_and_plan_kpis(stats_db):
    db, now, ids = stats_db
    commercial = build_platform_overview(db, company_scope="commercial", now=now)
    test_scope = build_platform_overview(db, company_scope="test", now=now)
    assert commercial["scoped_companies_count"] == 1
    assert commercial["active_subscriptions"] == 1
    assert commercial["active_trials"] == 0
    assert commercial["plans"] == {"professional": 1}
    assert commercial["commercial_plans"] == {"professional": 1}
    assert test_scope["scoped_companies_count"] == 1
    assert test_scope["active_subscriptions"] == 0
    assert test_scope["active_trials"] == 1
    assert test_scope["scoped_collections"]["collected"] == [
        {"currency": "CAD", "amount_minor": 2500},
    ]
    assert test_scope["avenqo_collected_revenue"] == [{"currency": "CAD", "amount_minor": 4999}]


def test_null_ai_credits_are_not_coerced_to_zero(stats_db):
    db, now, ids = stats_db
    overview = build_platform_overview(db, company_scope="all", now=now)
    rows = {row["id"]: row for row in overview["companies"]}
    assert rows[str(ids["commercial"])]["ai_credits_used"] == 0
    assert rows[str(ids["test"])]["ai_credits_used"] is None
    assert overview["ai_credits_used"] == 0
    assert overview["ai_credits_status"] == "zero"
    test_scope = build_platform_overview(db, company_scope="test", now=now)
    assert test_scope["ai_credits_used"] is None
    assert test_scope["ai_credits_status"] == "unavailable"


def test_true_zero_collections_when_commercial_cohort_exists_without_payments(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'zero.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime(2026, 12, 11, tzinfo=timezone.utc)
    with factory() as db:
        company = Company(
            name="Empty Commercial",
            slug="empty",
            email="private-empty@example.test",
            country="CA",
            industry="Retail",
            timezone="UTC",
            subscription_plan="base",
        )
        db.add(company)
        db.flush()
        db.add(PlatformCompanyClassification(company_id=company.id, classification="commercial"))
        db.add(BillingAccount(company_id=company.id, plan_code="base", status="active"))
        db.commit()
        overview = build_platform_overview(db, company_scope="commercial", now=now)
    assert overview["commercial_data_status"] == "connected"
    assert overview["metric_availability"]["commercial_collections"] == "zero"
    assert overview["avenqo_collected_revenue"] == []
    command = project_platform_command(overview)
    assert command["revenue"]["status"] == "zero"
    assert command["mrr"]["status"] == "not_stored"
    assert command["arr"]["status"] == "not_stored"


def test_overview_endpoint_accepts_company_scope(stats_db):
    db, _now, _ids = stats_db
    app = FastAPI()
    app.include_router(platform_admin.router, prefix="/api/v1")
    operator = db.query(User).filter_by(email="platform-owner@example.test").one()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_auth_service] = lambda: SimpleNamespace(
        authenticate=lambda token: (SimpleNamespace(), operator),
    )
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer test-only"
        response = client.get("/api/v1/platform/overview?company_scope=test")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["company_scope"] == "test"
        assert response.headers["x-platform-company-scope"] == "test"
        assert body["active_trials"] == 1
        assert body["scoped_collections"]["collected"] == [
            {"currency": "CAD", "amount_minor": 2500},
        ]
        # MRR/ARR are commercial-only and independent of the KPI cohort filter.
        assert body["metric_availability"]["mrr"] == "stored"
        assert body["mrr"] == [{"currency": "CAD", "amount_minor": 4999}]
        assert body["arr"] == [{"currency": "CAD", "amount_minor": 59988}]


def test_pmc_mission_control_company_fields_match_the_ui_allowlist(stats_db):
    """The PMC UI refuses any company field outside its allowlist; the API must emit exactly that set."""
    import re
    from pathlib import Path

    db, now, _ids = stats_db
    overview = build_platform_overview(db, company_scope="all", now=now)
    emitted = {field for company in overview["companies"] for field in company}

    model = Path(__file__).resolve().parents[2] / "web/src/components/admin/mission-control/mission-model.ts"
    block = re.search(r"COMPANY_METADATA_FIELDS[^=]*=\s*new Set\(\[(.*?)\]\)", model.read_text(encoding="utf-8"), re.S)
    assert block, "COMPANY_METADATA_FIELDS must stay declared in mission-model.ts"
    allowlist = set(re.findall(r'"([a-z_]+)"', block.group(1)))

    assert emitted == allowlist
    forbidden = {"email", "owner_email", "phone", "address", "customers", "documents", "transactions", "invoice_lines"}
    assert not (emitted & forbidden)
    assert "private-" not in str(overview)



def test_company_count_independent_of_vendor_invoice_lines(stats_db):
    from backend.app.services.vendor_invoice_ledger import VendorInvoiceLine, append_invoice_line

    db, now, ids = stats_db
    for index in range(4):
        append_invoice_line(db, VendorInvoiceLine(
            period=now.strftime("%Y-%m"), provider="Railway", category="Hosting",
            currency="USD", amount_minor=100, product_center="AVENQO",
            invoice_reference="TEST-INVOICE", invoice_line_reference=str(index),
            cost_basis="operating_invoice",
        ), uuid4())
    db.commit()
    overview = build_platform_overview(db, company_scope="all", now=now)
    assert overview["companies_count"] == 3
    assert {row["id"] for row in overview["companies"]} == {str(value) for value in ids.values()}
    assert overview["avenqo_collected_revenue"] == [{"currency": "CAD", "amount_minor": 4999}]
    assert "TEST-INVOICE" not in str(overview)

