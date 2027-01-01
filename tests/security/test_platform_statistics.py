"""Super Admin statistics: Test / Commercial / Consolidated views and tenant privacy."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.database import get_db
from backend.app.dependencies.auth import get_auth_service
from backend.app.models import (
    AICreditPurchase,
    Base,
    BillingAccount,
    BillingInvoice,
    Company,
    CompanyModule,
    Module,
    PlatformCompanyClassification,
    PlatformInfrastructureCost,
    TenantAICreditBalance,
    User,
    UserRole,
)
from backend.app.routers import platform_admin
from backend.app.services.platform_command_view import project_platform_command
from backend.app.services.platform_overview_stats import build_platform_overview

NOW = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)
PERIOD = NOW.strftime("%Y-%m")

FORBIDDEN_KEYS = {
    "email", "customer_email", "stripe_invoice_id", "stripe_customer_id",
    "stripe_subscription_id", "line_items", "billing_details", "tax_identifiers",
    "hosted_invoice_url", "invoice_pdf", "password_hash", "prompt", "document",
    "documents", "transactions", "customers", "phone", "note",
}
PRIVATE_MARKERS = (
    "private-", "secret-customer", "in_live_", "in_test_", "cus_", "sub_",
    "cs_private", "pi_private", "Confidential note",
)


def _invoice(company_id, key, amount, *, livemode, paid_at=NOW, tax=0, start=None, end=None):
    return BillingInvoice(
        company_id=company_id,
        stripe_invoice_id=key,
        stripe_customer_id="cus_private_value",
        stripe_subscription_id="sub_private_value",
        customer_email="secret-customer@example.test",
        status="paid",
        currency="cad",
        subtotal=amount - tax,
        tax_total=tax,
        total=amount,
        amount_due=0,
        amount_paid=amount,
        paid_at=paid_at,
        period_start=start,
        period_end=end,
        stripe_livemode=livemode,
        issued_at=paid_at,
        line_items=[{"description": "secret-customer line"}],
        billing_details={"name": "secret-customer"},
        tax_identifiers=[],
    )


@pytest.fixture
def stats(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'statistics.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        def company(name, slug, plan, classification=None):
            row = Company(
                name=name, slug=slug, email=f"private-{slug}@example.test", country="CA",
                city="Montréal", industry="Retail", timezone="America/Montreal",
                subscription_plan=plan,
            )
            db.add(row)
            db.flush()
            if classification:
                db.add(PlatformCompanyClassification(company_id=row.id, classification=classification))
            return row

        ero = company("Produits Ero", "ero", "base", "commercial")
        arcocim = company("Arcocim", "arcocim", "professional", "test")
        orion = company("Orion", "orion", "base")
        demo = company("Demo Co", "demo", "base", "demo")
        free = company("Free Co", "free", "base", "commercial")
        trial = company("Trial Co", "trial", "base", "commercial")
        formula = company("=HYPERLINK(\"x\")", "formula", "base", "test")

        db.add(BillingAccount(company_id=ero.id, plan_code="base", status="active"))
        db.add(BillingAccount(company_id=arcocim.id, plan_code="professional", status="active"))
        db.add(BillingAccount(company_id=orion.id, plan_code="base", status="active"))
        db.add(BillingAccount(company_id=demo.id, plan_code="base", status="trialing"))
        db.add(BillingAccount(company_id=free.id, plan_code="base", status="active"))
        db.add(BillingAccount(company_id=trial.id, plan_code="base", status="trialing"))

        # Real cashed Live subscription (net 2999 + 390 tax). Plus a Stripe test-mode charge.
        db.add(_invoice(ero.id, "in_live_ero", 3389, livemode=True, tax=390,
                        start=NOW - timedelta(days=30), end=NOW))
        db.add(_invoice(ero.id, "in_test_ero", 100, livemode=False))
        # Test company: only Stripe test-mode money.
        db.add(_invoice(arcocim.id, "in_test_arcocim", 4999, livemode=False))
        # Unclassified company has a Live payment that must not become revenue.
        db.add(_invoice(orion.id, "in_live_orion", 2999, livemode=True))
        # Demo company paid something in Live: real cash, but not commercial revenue.
        db.add(_invoice(demo.id, "in_live_demo", 777, livemode=True))
        # Old commercial payment for the monthly series.
        db.add(_invoice(ero.id, "in_live_ero_old", 3389, livemode=True, tax=390,
                        paid_at=NOW - timedelta(days=65)))
        db.add(AICreditPurchase(
            company_id=ero.id, stripe_customer_id="cus_private_value",
            stripe_checkout_session_id="cs_private_value",
            stripe_payment_intent_id="pi_private_value", pack_code="pack-a",
            plan_code="base", credits_granted=1000, credits_remaining=1000,
            price_usd_cents=1000, amount_paid=1500, currency="cad", status="paid",
            refunded_amount=0, paid_at=NOW, stripe_livemode=True,
        ))
        db.add(AICreditPurchase(
            company_id=arcocim.id, stripe_customer_id="cus_private_value",
            stripe_checkout_session_id="cs_private_value_2",
            stripe_payment_intent_id="pi_private_value_2", pack_code="pack-a",
            plan_code="base", credits_granted=1000, credits_remaining=1000,
            price_usd_cents=1000, amount_paid=1500, currency="cad", status="paid",
            refunded_amount=0, paid_at=NOW, stripe_livemode=False,
        ))

        db.add(TenantAICreditBalance(
            company_id=ero.id, monthly_period=PERIOD, monthly_used=3250, purchased_balance=400,
        ))
        # Arcocim: balance row exists but belongs to an older period.
        db.add(TenantAICreditBalance(
            company_id=arcocim.id, monthly_period="2026-09", monthly_used=900, purchased_balance=0,
        ))

        crm = Module(code="crm", name="CRM fixture")
        accounting = Module(code="accounting", name="Accounting fixture")
        db.add_all([crm, accounting])
        db.flush()
        for owner, module in ((ero, crm), (ero, accounting), (arcocim, crm)):
            db.add(CompanyModule(
                company_id=owner.id, module_id=module.id, status="active", activated_at=NOW,
            ))

        operator = User(
            company_id=ero.id, first_name="Platform", last_name="Owner",
            email="platform-owner@example.test", password_hash="test-only",
            role=UserRole.OWNER, is_active=True, is_platform_admin=True,
            platform_role="PLATFORM_SUPER_ADMIN",
        )
        support = User(
            company_id=ero.id, first_name="Platform", last_name="Support",
            email="platform-support@example.test", password_hash="test-only",
            role=UserRole.OWNER, is_active=True, is_platform_admin=True,
            platform_role="PLATFORM_SUPPORT_READONLY",
        )
        db.add_all([operator, support])
        db.commit()
        yield db, {
            "ero": ero.id, "arcocim": arcocim.id, "orion": orion.id,
            "demo": demo.id, "free": free.id, "trial": trial.id, "formula": formula.id,
            "operator": operator, "support": support,
        }


def _client(db, user):
    app = FastAPI()
    app.include_router(platform_admin.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_auth_service] = lambda: SimpleNamespace(
        authenticate=lambda token: (SimpleNamespace(), user),
    )
    client = TestClient(app)
    client.headers["Authorization"] = "Bearer test-only"
    return client


def _walk_keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from _walk_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_keys(child)


def test_three_views_are_labelled_and_separated(stats):
    db, _ids = stats
    views = build_platform_overview(db, now=NOW)["statistics"]["views"]
    assert set(views) == {"commercial", "test", "consolidated"}
    assert views["commercial"]["label_fr"].startswith("Commercial")
    assert "hors revenu" in views["test"]["label_fr"]
    assert views["consolidated"]["label_en"].startswith("Consolidated")
    assert views["commercial"]["counts_as_commercial_revenue"] is True
    assert views["test"]["counts_as_commercial_revenue"] is False
    assert views["commercial"]["companies"]["total"] == 3
    assert views["test"]["companies"]["total"] == 3
    assert views["consolidated"]["companies"]["total"] == 7


def test_fictitious_and_non_commercial_money_never_becomes_revenue(stats):
    db, _ids = stats
    views = build_platform_overview(db, now=NOW)["statistics"]["views"]
    commercial = views["commercial"]["money"]
    # Live commercial only: 3389 + 3389 (old) subscriptions + 1500 pack.
    assert commercial["revenue_commercial_live"] == [{"currency": "CAD", "amount_minor": 8278}]
    assert commercial["stripe_test_mode"] == [{"currency": "CAD", "amount_minor": 100}]
    test = views["test"]["money"]
    assert test["revenue_commercial_live"] == []
    assert test["stripe_test_mode"] == [{"currency": "CAD", "amount_minor": 6499}]
    assert test["cashed_live_non_commercial"] == [{"currency": "CAD", "amount_minor": 777}]
    consolidated = views["consolidated"]["money"]
    assert consolidated["revenue_commercial_live"] == commercial["revenue_commercial_live"]
    assert consolidated["stripe_test_mode"] == [{"currency": "CAD", "amount_minor": 6599}]
    # Orion (unclassified) live cash + Demo live cash are non-commercial.
    assert consolidated["cashed_live_non_commercial"] == [{"currency": "CAD", "amount_minor": 3776}]
    for monthly in views["test"]["monthly"]:
        assert monthly["revenue_commercial_live"] == 0


def test_monthly_series_covers_twelve_months_and_splits_modes(stats):
    db, _ids = stats
    statistics = build_platform_overview(db, now=NOW)["statistics"]
    assert statistics["months"][-1] == PERIOD and len(statistics["months"]) == 12
    commercial = {
        (row["month"], row["currency"]): row for row in statistics["views"]["commercial"]["monthly"]
    }
    current = commercial[(PERIOD, "CAD")]
    assert current["revenue_subscriptions"] == 3389
    assert current["revenue_credit_packs"] == 1500
    assert current["stripe_test_mode"] == 100
    assert commercial[("2026-10", "CAD")]["revenue_commercial_live"] == 3389
    assert commercial[("2026-10", "CAD")]["paid_invoices_commercial_live"] == 1
    # Credit packs are not invoices; test-mode money never counts as a paid commercial invoice.
    assert current["paid_invoices_commercial_live"] == 1


def test_mrr_arr_use_real_net_live_invoices_not_the_catalog(stats):
    db, ids = stats
    overview = build_platform_overview(db, now=NOW)
    recurring = overview["statistics"]["recurring"]
    # Net of tax: 3389 - 390. Test/unclassified/demo Live money never counts.
    assert recurring["status"] == "stored"
    assert recurring["mrr"] == [{"currency": "CAD", "amount_minor": 2999}]
    assert recurring["arr"] == [{"currency": "CAD", "amount_minor": 35988}]
    assert recurring["subscriptions_counted"] == 1
    assert recurring["excluded"]["active_without_live_invoice"] == 1  # Free Co
    assert recurring["excluded"]["trialing"] == 1  # Trial Co
    assert overview["mrr"] == recurring["mrr"]
    assert overview["financial_data_limits"]["mrr_arr"] == "connected"
    command = project_platform_command(overview)
    assert command["mrr"] == {"status": "stored", "amounts": recurring["mrr"]}
    assert command["arr"]["amounts"] == recurring["arr"]


def test_annual_invoice_is_normalised_to_monthly(stats):
    db, ids = stats
    db.query(BillingInvoice).filter(BillingInvoice.stripe_invoice_id == "in_live_ero").update({
        "amount_paid": 36000, "tax_total": 0, "period_start": NOW - timedelta(days=365),
        "period_end": NOW,
    })
    db.commit()
    recurring = build_platform_overview(db, now=NOW)["statistics"]["recurring"]
    assert recurring["mrr"] == [{"currency": "CAD", "amount_minor": 3000}]


def test_historical_revenue_is_separate_from_recurring(stats):
    db, _ids = stats
    statistics = build_platform_overview(db, now=NOW)["statistics"]
    historical = statistics["historical_revenue"]
    assert historical["all_time"] == [{"currency": "CAD", "amount_minor": 8278}]
    assert historical["first_cash_month"] == "2026-10"
    assert statistics["recurring"]["mrr"] != historical["all_time"]
    assert historical["rule"] == "commercial_classification_and_stripe_live"


def test_active_free_trial_and_test_payment_subscriptions_are_distinct(stats):
    db, _ids = stats
    views = build_platform_overview(db, now=NOW)["statistics"]["views"]
    commercial = views["commercial"]["subscriptions"]
    assert commercial["paid_active_cashed"] == 1
    assert commercial["active_no_payment"] == 1
    assert commercial["trialing"] == 1
    test = views["test"]["subscriptions"]
    assert test["active_test_payments"] == 1  # Arcocim: active but only Stripe test-mode money
    assert test["trialing"] == 1  # Demo Co
    assert test["paid_active_cashed"] == 0


def test_stale_ai_balance_is_reported_separately_not_as_current_usage(stats):
    db, ids = stats
    overview = build_platform_overview(db, now=NOW)
    rows = {row["id"]: row for row in overview["companies"]}
    arcocim = rows[str(ids["arcocim"])]
    assert arcocim["ai_credits_used"] is None
    assert arcocim["ai_credits_last_recorded"] == 900
    assert arcocim["ai_credits_balance_period"] == "2026-09"
    assert "ai_balance_stale_period" in arcocim["diagnostics"]
    ero = rows[str(ids["ero"])]
    assert ero["ai_credits_used"] == 3250 and ero["purchased_credits_balance"] == 400
    commercial_ai = overview["statistics"]["views"]["commercial"]["ai_credits"]
    assert commercial_ai["used"] == 3250
    assert commercial_ai["included_allowance_observed"] == 15000
    assert commercial_ai["utilization_percent"] == 21.7
    assert commercial_ai["purchased_balance_total"] == 400
    test_ai = overview["statistics"]["views"]["test"]["ai_credits"]
    assert test_ai["used"] is None and test_ai["status"] == "unavailable"
    assert test_ai["companies_with_stale_balance"] == 1
    assert test_ai["last_recorded_stale_total"] == 900


def test_diagnostics_explain_zero_for_ero_and_arcocim_style_companies(stats):
    db, ids = stats
    rows = {row["id"]: row for row in build_platform_overview(db, now=NOW)["companies"]}
    arcocim = rows[str(ids["arcocim"])]["diagnostics"]
    assert {"stripe_test_mode_payments", "no_live_cashed_payment", "active_without_live_cash"} <= set(arcocim)
    orion = rows[str(ids["orion"])]["diagnostics"]
    assert "unclassified_excluded_from_commercial" in orion
    free = rows[str(ids["free"])]["diagnostics"]
    assert {"no_cashed_payment", "commercial_without_live_revenue"} <= set(free)
    ero = rows[str(ids["ero"])]
    assert "commercial_without_live_revenue" not in ero["diagnostics"]
    assert ero["payment_profile"] == {"live": 3, "test_mode": 1, "unknown": 0}


def test_module_adoption_is_counted_per_view(stats):
    db, _ids = stats
    views = build_platform_overview(db, now=NOW)["statistics"]["views"]
    commercial = {item["code"]: item["companies"] for item in views["commercial"]["modules"]["by_module"]}
    assert commercial == {"accounting": 1, "crm": 1}
    test = {item["code"]: item["companies"] for item in views["test"]["modules"]["by_module"]}
    assert test == {"crm": 1}
    assert views["commercial"]["modules"]["usage_events"] == "not_granted"


def test_infrastructure_costs_are_unavailable_until_finance_records_them(stats, monkeypatch):
    db, ids = stats
    _orig_overview = platform_admin.build_platform_overview
    monkeypatch.setattr(
        platform_admin,
        "build_platform_overview",
        lambda db, **kwargs: _orig_overview(db, now=NOW, **kwargs),
    )
    assert build_platform_overview(db, now=NOW)["statistics"]["infrastructure_costs"]["status"] == "unavailable"
    client = _client(db, ids["support"])
    denied = client.post("/api/v1/platform/infrastructure-costs", json={
        "period": PERIOD, "provider": "Railway", "category": "API", "currency": "cad", "amount_minor": 1200,
    })
    assert denied.status_code == 403

    finance = _client(db, ids["operator"])
    for amount in (1200, 1500):  # the second entry corrects the first
        created = finance.post("/api/v1/platform/infrastructure-costs", json={
            "period": PERIOD, "provider": "Railway", "category": "API", "currency": "cad",
            "amount_minor": amount, "note": "Confidential note",
        })
        assert created.status_code == 201, created.text
    finance.post("/api/v1/platform/infrastructure-costs", json={
        "period": PERIOD, "provider": "Render", "category": "Web", "currency": "cad", "amount_minor": 700,
    })
    body = finance.get("/api/v1/platform/overview").json()
    infra = body["statistics"]["infrastructure_costs"]
    assert infra["status"] == "stored"
    assert infra["current_month"] == [{"currency": "CAD", "amount_minor": 2200}]
    assert infra["source"] == "manual_finance_entry"
    assert body["infrastructure_costs"] == [{"currency": "CAD", "amount_minor": 2200}]
    assert body["metric_availability"]["infrastructure_costs"] == "stored"
    assert "Confidential note" not in finance.get("/api/v1/platform/overview").text
    assert db.query(PlatformInfrastructureCost).count() == 3


@pytest.mark.parametrize("payload", [
    {"period": "2026-13", "provider": "Railway", "category": "API", "currency": "CAD", "amount_minor": 1},
    {"period": PERIOD, "provider": "<script>", "category": "API", "currency": "CAD", "amount_minor": 1},
    {"period": PERIOD, "provider": "Railway", "category": "API", "currency": "CADX", "amount_minor": 1},
    {"period": PERIOD, "provider": "Railway", "category": "API", "currency": "CAD", "amount_minor": -1},
    {"period": PERIOD, "provider": "Railway", "category": "API", "currency": "CAD", "amount_minor": 1, "note": "a\nb"},
])
def test_infrastructure_cost_input_is_validated(stats, payload):
    db, ids = stats
    response = _client(db, ids["operator"]).post("/api/v1/platform/infrastructure-costs", json=payload)
    assert response.status_code == 422


def test_statistics_payload_exposes_only_saas_metadata(stats):
    db, ids = stats
    client = _client(db, ids["operator"])
    response = client.get("/api/v1/platform/overview")
    assert response.status_code == 200
    body = response.json()
    assert body["business_access"] is False and body["impersonation"] is False
    assert FORBIDDEN_KEYS & set(_walk_keys(body)) == set()
    serialized = response.text
    for marker in PRIVATE_MARKERS:
        assert marker not in serialized, marker
    assert response.headers["x-platform-data-scope"] == "saas-metadata-only"
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("view", ["commercial", "test", "consolidated"])
@pytest.mark.parametrize("kind", ["summary", "monthly", "companies"])
def test_csv_exports_are_labelled_and_never_contain_private_data(stats, view, kind):
    db, ids = stats
    response = _client(db, ids["operator"]).get(
        f"/api/v1/platform/reports/export?view={view}&kind={kind}"
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-platform-statistics-view"] == view
    lines = response.text.splitlines()
    assert lines[0].startswith(f"view,{view},")
    assert lines[1] == "revenue_rule,classification=commercial AND stripe_livemode=true"
    for marker in PRIVATE_MARKERS + ("@example.test",):
        assert marker not in response.text, marker


def test_csv_companies_export_neutralises_formula_injection_and_respects_view(stats):
    db, ids = stats
    client = _client(db, ids["operator"])
    test_csv = client.get("/api/v1/platform/reports/export?view=test&kind=companies").text
    assert "'=HYPERLINK" in test_csv
    assert "\n=HYPERLINK" not in test_csv
    assert "Produits Ero" not in test_csv
    commercial_csv = client.get("/api/v1/platform/reports/export?view=commercial&kind=companies").text
    assert "Produits Ero" in commercial_csv and "Arcocim" not in commercial_csv


def test_csv_summary_never_labels_test_money_as_revenue(stats):
    db, ids = stats
    csv_text = _client(db, ids["operator"]).get(
        "/api/v1/platform/reports/export?view=test&kind=summary"
    ).text
    assert "money.revenue_commercial_live," in csv_text
    revenue_line = next(line for line in csv_text.splitlines() if line.startswith("money.revenue_commercial_live"))
    assert revenue_line == "money.revenue_commercial_live,"
    assert "commercial_mrr" not in csv_text


def test_statistics_endpoints_reject_tenant_users_and_anonymous(stats):
    db, ids = stats
    tenant = User(
        company_id=ids["ero"], first_name="Tenant", last_name="Owner",
        email="tenant-owner@example.test", password_hash="test-only",
        role=UserRole.OWNER, is_active=True, is_platform_admin=False,
    )
    db.add(tenant)
    db.commit()
    client = _client(db, tenant)
    for path in (
        "/api/v1/platform/overview",
        "/api/v1/platform/reports/export?view=commercial&kind=summary",
    ):
        assert client.get(path).status_code == 403
    assert client.post("/api/v1/platform/infrastructure-costs", json={
        "period": PERIOD, "provider": "Railway", "category": "API", "currency": "CAD", "amount_minor": 1,
    }).status_code == 403



def test_sandbox_audit_script_refuses_without_explicit_sandbox_target():
    import subprocess
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[2] / "scripts" / "sandbox_platform_stats_audit.py"
    env = {"PATH": "/usr/bin:/bin", "AVENQO_AUDIT_DATABASE_URL": "sqlite:///:memory:"}
    result = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True)
    assert result.returncode == 2
    assert "AVENQO_AUDIT_TARGET=sandbox" in result.stderr
    assert "sqlite" not in result.stdout + result.stderr.replace("AVENQO_AUDIT_DATABASE_URL", "")
