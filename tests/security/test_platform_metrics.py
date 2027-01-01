"""PMC Mission Control metrics: MRR/ARR history, availability, incidents, stats.

SQLite (unit-test dialect). PostgreSQL grants/RLS are covered in
``test_platform_metrics_postgres.py``.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.config.settings import Settings, get_settings
from backend.app.core.platform_privacy import PLATFORM_HTTP_ROUTES
from backend.app.database import get_db
from backend.app.dependencies.auth import get_auth_service
from backend.app.models import (
    Base,
    BillingAccount,
    BillingInvoice,
    Company,
    PlatformAICreditSnapshot,
    PlatformCompanyClassification,
    PlatformHealthProbe,
    PlatformIncident,
    PlatformMrrSnapshot,
    TenantAICreditBalance,
    User,
    UserRole,
)
from backend.app.routers import internal_platform_metrics, platform_metrics
from backend.app.services import platform_health_monitor as health
from backend.app.services.platform_mrr_history import (
    build_mrr_history,
    derive_mrr_history,
    invoice_coverage,
    record_mrr_snapshots,
)

NOW = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)
TOKEN = "unit-test-scheduler-token"


def _utc(year: int, month: int, day: int = 1) -> datetime:
    return datetime(year, month, day, tzinfo=timezone.utc)


def _invoice(
    company: Company,
    start: datetime,
    end: datetime,
    *,
    net: int,
    tax: int = 0,
    currency: str = "cad",
    plan: str = "base",
    live: bool | None = True,
) -> BillingInvoice:
    key = uuid4().hex
    return BillingInvoice(
        company_id=company.id,
        stripe_invoice_id=f"in_{key}",
        stripe_livemode=live,
        plan_code=plan,
        status="paid",
        currency=currency,
        subtotal=net,
        tax_total=tax,
        total=net + tax,
        amount_due=0,
        amount_paid=net + tax,
        period_start=start,
        period_end=end,
        issued_at=start,
        paid_at=start,
        line_items=[],
        billing_details={},
        tax_identifiers=[],
    )


def _monthly(company: Company, months: list[tuple[int, int]], **kwargs) -> list[BillingInvoice]:
    out = []
    for year, month in months:
        nxt = (year + (month == 12), month % 12 + 1)
        out.append(_invoice(company, _utc(year, month), _utc(*nxt), **kwargs))
    return out


def _company(name: str, slug: str, plan: str = "base") -> Company:
    return Company(
        name=name, slug=slug, email=f"private-{slug}@example.test", country="CA", industry="Retail",
        timezone="UTC", subscription_plan=plan,
    )


JUL_DEC = [(2026, m) for m in range(7, 13)]


@pytest.fixture
def metrics_db(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'metrics.db'}", connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        names = ["alpha", "beta", "gamma", "delta", "echo", "foxtrot", "golf", "hotel"]
        c = {n: _company(f"Private {n.title()} Inc", n) for n in names}
        db.add_all(c.values())
        db.flush()
        for name, klass in (
            ("alpha", "commercial"), ("beta", "commercial"), ("gamma", "commercial"),
            ("delta", "commercial"), ("echo", "test"), ("foxtrot", "commercial"), ("hotel", "demo"),
        ):
            db.add(PlatformCompanyClassification(company_id=c[name].id, classification=klass))
        for name, plan, status in (
            ("alpha", "base", "active"), ("beta", "professional", "active"),
            ("gamma", "base", "canceled"), ("delta", "base", "active"),
            ("echo", "base", "active"), ("foxtrot", "base", "active"), ("golf", "base", "active"),
            ("hotel", "base", "trialing"),
        ):
            db.add(BillingAccount(company_id=c[name].id, plan_code=plan, status=status))
        # alpha: Base 29.99 CAD tax included separately, every month since July.
        db.add_all(_monthly(c["alpha"], JUL_DEC, net=2999, tax=450))
        # beta: Base Aug-Sep then Professional 49.99 CAD (expansion in October).
        db.add_all(_monthly(c["beta"], [(2026, 8), (2026, 9)], net=2999))
        db.add_all(_monthly(c["beta"], [(2026, 10), (2026, 11), (2026, 12)], net=4999, plan="professional"))
        # gamma: Base Jul-Sep then cancelled (churn in October).
        db.add_all(_monthly(c["gamma"], [(2026, 7), (2026, 8), (2026, 9)], net=2999))
        # delta: annual USD invoice paid mid-September (36 000 USD cents / 12).
        db.add(_invoice(delta := c["delta"], _utc(2026, 9, 15), _utc(2027, 9, 15), net=35988, currency="usd"))
        # echo (test company): Stripe test-mode payments, shown as test MRR only.
        db.add_all(_monthly(c["echo"], [(2026, 11), (2026, 12)], net=2999, live=False))
        # foxtrot: commercial but Stripe test mode -> excluded, never MRR.
        db.add_all(_monthly(c["foxtrot"], [(2026, 12)], net=2999, live=False))
        # golf: unclassified Live money -> excluded.
        db.add_all(_monthly(c["golf"], [(2026, 12)], net=2999))
        # hotel: demo company.
        db.add_all(_monthly(c["hotel"], [(2026, 12)], net=4999, plan="professional", live=True))
        db.add(TenantAICreditBalance(
            company_id=c["alpha"].id, monthly_period="2026-12", monthly_used=1200,
        ))
        db.add(TenantAICreditBalance(
            company_id=c["echo"].id, monthly_period="2026-12", monthly_used=300,
        ))
        operator = User(
            company_id=c["alpha"].id, first_name="Platform", last_name="Owner",
            email="platform-owner@example.test", password_hash="test-only", role=UserRole.OWNER,
            is_active=True, is_platform_admin=True, platform_role="PLATFORM_SUPER_ADMIN",
        )
        tenant_user = User(
            company_id=c["alpha"].id, first_name="Tenant", last_name="Owner",
            email="tenant-owner@example.test", password_hash="test-only", role=UserRole.OWNER,
            is_active=True,
        )
        db.add_all([operator, tenant_user])
        db.commit()
        yield db, c, operator, tenant_user


def _client(db, user) -> TestClient:
    app = FastAPI()
    app.include_router(platform_metrics.router, prefix="/api/v1")
    app.include_router(internal_platform_metrics.router, prefix="/internal")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_auth_service] = lambda: SimpleNamespace(
        authenticate=lambda token: (SimpleNamespace(), user),
    )
    client = TestClient(app)
    client.headers["Authorization"] = "Bearer test-only"
    return client


def _points(view: dict, currency: str) -> dict[str, dict]:
    return {p["month"]: p for p in view["series"] if p["currency"] == currency}


def test_mrr_history_rolls_forward_from_real_paid_invoices(metrics_db):
    db, _c, _op, _tenant = metrics_db
    history = build_mrr_history(db, months=6, now=NOW)
    commercial = history["views"]["commercial"]
    cad = _points(commercial, "CAD")
    assert history["months"] == ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
    # Net of tax: 2999 (alpha) + 2999 (gamma); never the 3449 gross invoice.
    assert cad["2026-07"]["new_mrr_minor"] == 5998
    assert cad["2026-07"]["closing_mrr_minor"] == 5998
    assert cad["2026-07"]["active_subscriptions"] == 2
    assert cad["2026-08"]["new_mrr_minor"] == 2999
    assert cad["2026-08"]["closing_mrr_minor"] == 8997
    assert cad["2026-09"]["closing_mrr_minor"] == 8997
    october = cad["2026-10"]
    assert october["expansion_mrr_minor"] == 2000
    assert october["churn_mrr_minor"] == 2999
    assert october["closing_mrr_minor"] == 7998
    assert october["counts"]["expansion"] == 1 and october["counts"]["churn"] == 1
    assert cad["2026-12"]["closing_mrr_minor"] == 7998
    assert cad["2026-12"]["arr_minor"] == 7998 * 12
    assert cad["2026-12"]["is_partial"] is True
    assert {item["plan_code"]: item["mrr_minor"] for item in cad["2026-12"]["by_plan"]} == {
        "base": 2999, "professional": 4999,
    }
    for point in commercial["series"]:
        movement = (
            point["opening_mrr_minor"] + point["new_mrr_minor"] + point["reactivation_mrr_minor"]
            + point["expansion_mrr_minor"] - point["contraction_mrr_minor"] - point["churn_mrr_minor"]
        )
        assert movement == point["closing_mrr_minor"]
    assert {"currency": "CAD", "mrr_minor": 7998, "arr_minor": 95976, "active_subscriptions": 2} in commercial["current"]


def test_currencies_are_never_mixed_and_annual_invoices_are_normalised(metrics_db):
    db, *_ = metrics_db
    commercial = build_mrr_history(db, months=6, now=NOW)["views"]["commercial"]
    assert commercial["currencies"] == ["CAD", "USD"]
    usd = _points(commercial, "USD")
    assert "2026-08" not in usd
    assert usd["2026-09"]["new_mrr_minor"] == 2999
    assert usd["2026-12"]["closing_mrr_minor"] == 2999
    assert all("total" not in point for point in commercial["series"])


def test_test_companies_and_stripe_test_money_never_enter_commercial_mrr(metrics_db):
    db, *_ = metrics_db
    history = build_mrr_history(db, months=6, now=NOW)
    commercial_cad = _points(history["views"]["commercial"], "CAD")["2026-12"]["closing_mrr_minor"]
    test_view = history["views"]["test"]
    test_cad = _points(test_view, "CAD")
    assert commercial_cad == 7998
    assert test_view["counts_as_commercial_revenue"] is False
    assert history["views"]["commercial"]["counts_as_commercial_revenue"] is True
    # echo 2999 (Stripe test mode) + hotel demo 4999 (trialing status -> not counted now).
    assert test_cad["2026-12"]["closing_mrr_minor"] == 2999
    assert history["excluded_provenance"] == {
        "commercial_non_live_invoices": 1, "unclassified_invoices": 1,
    }


def test_catalog_prices_are_reference_only_and_enterprise_has_no_invented_amount(metrics_db):
    db, *_ = metrics_db
    history = build_mrr_history(db, months=3, now=NOW)
    reference = {item["plan_code"]: item for item in history["catalog_reference"]}
    assert reference["base"]["monthly_price_minor"] == {"CAD": 6999}
    assert reference["professional"]["monthly_price_minor"] == {"CAD": 19999}
    assert reference["enterprise"]["monthly_price_minor"] == {"CAD": 44999}
    assert all(item["used_in_mrr"] is False for item in reference.values())
    assert history["enterprise"]["status"] == "contract_amount_not_stored"
    assert history["definition"]["monthly_revenue_is_not_mrr"] is True


def test_empty_cohorts_are_unavailable_not_zero(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:
        history = build_mrr_history(db, months=12, now=NOW)
    for view in history["views"].values():
        assert view["status"] == "unavailable"
        assert view["series"] == [] and view["current"] == []
    assert len(history["months"]) == 12


def test_commercial_cohort_without_recurring_invoice_is_a_true_zero(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'zero.db'}")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:
        company = _company("Zero", "zero")
        db.add(company)
        db.flush()
        db.add(PlatformCompanyClassification(company_id=company.id, classification="commercial"))
        db.add(BillingAccount(company_id=company.id, plan_code="base", status="active"))
        db.commit()
        view = build_mrr_history(db, months=6, now=NOW)["views"]["commercial"]
    assert view["status"] == "zero"
    assert view["reason"] == "no_recurring_invoice_in_window"


def test_invoice_coverage_rules():
    base = {"amount": 2999, "tax_total": 0, "plan": "base", "paid_at": _utc(2026, 12)}
    monthly, _ = invoice_coverage({**base, "period_start": _utc(2026, 12), "period_end": _utc(2027, 1)})
    assert monthly and monthly.monthly_net == 2999
    quarterly, _ = invoice_coverage(
        {**base, "amount": 8997, "period_start": _utc(2026, 10), "period_end": _utc(2027, 1)},
    )
    assert quarterly and quarterly.monthly_net == 2999
    # A short proration period is never mistaken for a full month.
    short, reason = invoice_coverage(
        {**base, "amount": 900, "period_start": _utc(2026, 12, 1), "period_end": _utc(2026, 12, 10)},
    )
    assert short is None and reason == "billing_interval_unresolved"
    # No period at all: only a monthly catalog plan may be assumed monthly.
    assumed, _ = invoice_coverage({**base, "period_start": None, "period_end": None})
    assert assumed and assumed.end > assumed.start
    enterprise, reason = invoice_coverage({**base, "plan": "enterprise", "period_start": None, "period_end": None})
    assert enterprise is None and reason == "billing_interval_unresolved"
    free, reason = invoice_coverage({**base, "amount": 450, "tax_total": 450, "period_start": None})
    assert free is None and reason == "zero_net_invoice"


def test_lapsed_then_returning_subscription_is_a_reactivation_not_a_new_sale():
    cid = uuid4()
    companies = [{"id": cid, "classification": "commercial", "billing_status": "active", "plan": "base"}]
    months = [(2026, 7), (2026, 8), (2026, 11), (2026, 12)]
    invoices = []
    for year, month in months:
        nxt = (year + (month == 12), month % 12 + 1)
        invoices.append({
            "company_id": cid, "currency": "CAD", "amount": 2999, "paid_at": _utc(year, month),
            "livemode": True, "tax_total": 0, "period_start": _utc(year, month),
            "period_end": _utc(*nxt), "plan": "base",
        })
    derived = derive_mrr_history(companies=companies, invoices=invoices, now=NOW, months=6)
    series = {p["month"]: p for p in derived["results"]["commercial"]["series"]}
    assert series["2026-07"]["new_mrr_minor"] == 2999
    assert series["2026-09"]["churn_mrr_minor"] == 2999
    assert series["2026-11"]["reactivation_mrr_minor"] == 2999
    assert series["2026-11"]["new_mrr_minor"] == 0


def test_renewal_grace_avoids_a_false_churn_for_a_late_payment():
    cid = uuid4()
    companies = [{"id": cid, "classification": "commercial", "billing_status": "active", "plan": "base"}]
    invoices = [
        {"company_id": cid, "currency": "CAD", "amount": 2999, "paid_at": _utc(2026, 10),
         "livemode": True, "tax_total": 0, "period_start": _utc(2026, 10), "period_end": _utc(2026, 11), "plan": "base"},
        # Renewal covers November but its period starts two days late.
        {"company_id": cid, "currency": "CAD", "amount": 2999, "paid_at": _utc(2026, 11, 2),
         "livemode": True, "tax_total": 0, "period_start": _utc(2026, 11, 2), "period_end": _utc(2026, 12, 2), "plan": "base"},
    ]
    derived = derive_mrr_history(companies=companies, invoices=invoices, now=NOW, months=4)
    series = {p["month"]: p for p in derived["results"]["commercial"]["series"]}
    assert series["2026-10"]["closing_mrr_minor"] == 2999
    assert series["2026-11"]["closing_mrr_minor"] == 2999
    assert series["2026-11"]["churn_mrr_minor"] == 0


def test_snapshots_freeze_closed_months_and_flag_drift(metrics_db):
    db, c, *_ = metrics_db
    first = record_mrr_snapshots(db, now=NOW)
    assert first["mrr_snapshots_inserted"] > 0
    assert record_mrr_snapshots(db, now=NOW)["mrr_snapshots_inserted"] == 0
    rows = db.scalars(select(PlatformMrrSnapshot)).all()
    assert all(row.period != "2026-12" for row in rows)
    assert {row.provenance for row in rows} == {"commercial", "test"}
    history = build_mrr_history(db, months=6, now=NOW)
    cad = _points(history["views"]["commercial"], "CAD")
    assert cad["2026-10"]["source"] == "snapshot"
    assert cad["2026-12"]["source"] == "derived"
    assert history["snapshots"]["closed_months_frozen"] >= 5
    # A later correction of the underlying invoices never rewrites a frozen month.
    october = db.scalars(select(PlatformMrrSnapshot).where(
        PlatformMrrSnapshot.period == "2026-10", PlatformMrrSnapshot.currency == "CAD",
        PlatformMrrSnapshot.provenance == "commercial",
    )).one()
    october.closing_mrr_minor = 1
    db.commit()
    drifted = _points(build_mrr_history(db, months=6, now=NOW)["views"]["commercial"], "CAD")
    assert drifted["2026-10"]["closing_mrr_minor"] == 1
    assert drifted["2026-10"]["drift"] is True
    assert drifted["2026-11"].get("drift") is not True


def test_ai_credit_snapshot_is_aggregate_per_provenance(metrics_db):
    db, *_ = metrics_db
    record_mrr_snapshots(db, now=NOW)
    rows = {r.provenance: r for r in db.scalars(select(PlatformAICreditSnapshot)).all()}
    assert rows["commercial"].credits_used == 1200 and rows["commercial"].companies_with_balance == 1
    assert rows["test"].credits_used == 300
    record_mrr_snapshots(db, now=NOW + timedelta(hours=1))
    assert len(db.scalars(select(PlatformAICreditSnapshot)).all()) == 2


def test_stats_endpoint_separates_views_and_exposes_no_private_data(metrics_db, monkeypatch):
    db, c, operator, _tenant = metrics_db
    _orig_build_metrics_stats = platform_metrics.build_metrics_stats
    monkeypatch.setattr(
        platform_metrics,
        "build_metrics_stats",
        lambda db, *, view="commercial": _orig_build_metrics_stats(db, view=view, now=NOW),
    )
    record_mrr_snapshots(db, now=NOW)
    client = _client(db, operator)
    commercial = client.get("/api/v1/platform/metrics/stats?view=commercial")
    test = client.get("/api/v1/platform/metrics/stats?view=test")
    consolidated = client.get("/api/v1/platform/metrics/stats?view=consolidated")
    assert commercial.status_code == test.status_code == consolidated.status_code == 200
    body = commercial.json()
    assert body["view"] == "commercial" and body["counts_as_commercial_revenue"] is True
    assert body["companies"]["total"] == 5
    assert {"plan": "professional", "status": "active", "companies": 1} in body["subscriptions"]["by_plan_status"]
    assert body["subscriptions"]["by_status"]["canceled"] == 1
    assert body["payments"]["cashed_payment_counts"]["live"] >= 1
    assert body["payments"]["currency_conversion"] == "not_performed"
    assert body["ai_credits"]["used"] == 1200
    assert body["ai_credits"]["history"][-1]["credits_used"] == 1200
    assert test.json()["counts_as_commercial_revenue"] is False
    assert test.json()["companies"]["total"] == 2
    assert consolidated.json()["companies"]["total"] == 8
    assert body["scope"] == "platform_metadata_only" and body["business_access"] is False
    assert commercial.headers["cache-control"] == "no-store"
    assert commercial.headers["x-platform-data-scope"] == "saas-metadata-only"
    assert client.get("/api/v1/platform/metrics/stats?view=bogus").status_code == 422


def _assert_no_private_data(text: str, companies: dict[str, Company]) -> None:
    for company in companies.values():
        assert company.name not in text
        assert company.email not in text
        assert str(company.id) not in text
    for forbidden in ("private-", "@example.test", "stripe_invoice_id", "\"in_", "customer_email", "line_items"):
        assert forbidden not in text


def test_every_metrics_payload_is_free_of_tenant_business_data(metrics_db):
    db, c, operator, _tenant = metrics_db
    health.record_probes(
        db, [{"component": "database", "status": "ok", "latency_ms": 3, "error_code": None}],
        source="api_internal", retention_days=90, now=NOW,
    )
    record_mrr_snapshots(db, now=NOW)
    client = _client(db, operator)
    for path in (
        "/api/v1/platform/metrics/mrr-history",
        "/api/v1/platform/metrics/availability",
        "/api/v1/platform/metrics/incidents",
        "/api/v1/platform/metrics/stats?view=consolidated",
    ):
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)
        _assert_no_private_data(response.text, c)
        payload = response.json()
        assert payload["business_access"] is False
        assert payload["impersonation"] is False


def test_company_id_cannot_be_supplied_by_the_client(metrics_db):
    db, c, operator, _tenant = metrics_db
    client = _client(db, operator)
    other = str(c["beta"].id)
    base = client.get("/api/v1/platform/metrics/stats?view=commercial").json()
    with_param = client.get(f"/api/v1/platform/metrics/stats?view=commercial&company_id={other}").json()
    base.pop("generated_at"), with_param.pop("generated_at")
    assert base == with_param
    mrr = client.get(f"/api/v1/platform/metrics/mrr-history?company_id={other}&months=6").json()
    assert other not in json.dumps(mrr)


def test_tenant_users_are_refused_on_every_metrics_route(metrics_db):
    db, _c, _op, tenant = metrics_db
    client = _client(db, tenant)
    for path in (
        "/api/v1/platform/metrics/mrr-history",
        "/api/v1/platform/metrics/availability",
        "/api/v1/platform/metrics/incidents",
        "/api/v1/platform/metrics/stats",
    ):
        assert client.get(path).status_code == 403, path


def test_metrics_routes_are_exactly_allowlisted_for_platform_operators():
    metrics = {route for route in PLATFORM_HTTP_ROUTES if "/platform/metrics/" in route[1]}
    assert metrics == {
        ("GET", "/api/v1/platform/metrics/availability"),
        ("GET", "/api/v1/platform/metrics/incidents"),
        ("GET", "/api/v1/platform/metrics/mrr-history"),
        ("GET", "/api/v1/platform/metrics/stats"),
    }
    assert all(method == "GET" for method, _ in metrics)


def _probe(component: str, status: str, latency: int | None = 5, code: str | None = None) -> dict:
    return {"component": component, "status": status, "latency_ms": latency, "error_code": code}


def _record(db, when: datetime, *results: dict, source: str = "api_internal", retention: int = 90):
    return health.record_probes(db, list(results), source=source, retention_days=retention, now=when)


def test_failed_probes_open_one_incident_and_two_healthy_probes_resolve_it(metrics_db):
    db, *_ = metrics_db
    start = NOW - timedelta(hours=2)
    _record(db, start, _probe("database", "ok"))
    opened = _record(db, start + timedelta(minutes=5), _probe("database", "down", None, "db_unreachable"))
    assert opened["incidents_opened"] == 1
    _record(db, start + timedelta(minutes=10), _probe("database", "down", None, "db_unreachable"))
    _record(db, start + timedelta(minutes=15), _probe("database", "degraded", 2500, "slow_response"))
    incident = db.scalars(select(PlatformIncident)).one()
    assert incident.status == "open" and incident.failed_probes == 3 and incident.severity == "major"
    assert incident.last_error_code == "slow_response"
    _record(db, start + timedelta(minutes=20), _probe("database", "ok"))
    assert db.scalars(select(PlatformIncident)).one().status == "open"
    resolved = _record(db, start + timedelta(minutes=25), _probe("database", "ok"))
    assert resolved["incidents_resolved"] == 1
    incident = db.scalars(select(PlatformIncident)).one()
    assert incident.status == "resolved"
    assert incident.resolved_at is not None
    # A new failure after resolution is a new incident, not a reopened one.
    _record(db, start + timedelta(minutes=40), _probe("database", "down", None, "db_unreachable"))
    assert len(db.scalars(select(PlatformIncident)).all()) == 2


def test_a_flapping_probe_does_not_resolve_an_incident_early(metrics_db):
    db, *_ = metrics_db
    start = NOW - timedelta(hours=1)
    _record(db, start, _probe("api", "down", None, "timeout"))
    _record(db, start + timedelta(minutes=5), _probe("api", "ok"))
    _record(db, start + timedelta(minutes=10), _probe("api", "down", None, "timeout"))
    _record(db, start + timedelta(minutes=15), _probe("api", "ok"))
    incident = db.scalars(select(PlatformIncident)).one()
    assert incident.status == "open" and incident.failed_probes == 2 and incident.consecutive_ok == 1


def test_incidents_are_tracked_per_component(metrics_db):
    db, *_ = metrics_db
    _record(db, NOW - timedelta(minutes=5), _probe("api", "down", None, "timeout"), _probe("database", "ok"))
    components = {i.component for i in db.scalars(select(PlatformIncident)).all()}
    assert components == {"api"}


def test_retention_purges_old_probes_but_keeps_incidents(metrics_db):
    db, *_ = metrics_db
    _record(db, NOW - timedelta(days=120), _probe("database", "down", None, "db_unreachable"))
    result = _record(db, NOW, _probe("database", "ok"), retention=90)
    assert result["purged"] == 1
    assert len(db.scalars(select(PlatformHealthProbe)).all()) == 1
    assert len(db.scalars(select(PlatformIncident)).all()) == 1


def test_probe_input_is_sanitised_and_unknown_components_are_ignored(metrics_db):
    db, *_ = metrics_db
    assert health.safe_error_code("Traceback (most recent call last) at /srv/app.py") == "unknown_error"
    assert health.safe_error_code("timeout") == "timeout"
    assert health.safe_error_code(None) is None
    _record(db, NOW, _probe("stripe", "ok"), _probe("api", "bogus"))
    assert db.scalars(select(PlatformHealthProbe)).all() == []
    with pytest.raises(ValueError):
        health.record_probes(db, [], source="browser", retention_days=90)
    assert health.external_api_result({"ok": "yes"}) is None
    slow = health.external_api_result({"ok": True, "latency_ms": 4500})
    assert slow and slow["status"] == "degraded"
    failed = health.external_api_result({"ok": False, "http_status": 503})
    assert failed and failed["status"] == "down" and failed["error_code"] == "http_503"


def test_availability_is_computed_from_recorded_probes_only(metrics_db):
    db, _c, operator, _t = metrics_db
    empty = _client(db, operator).get("/api/v1/platform/metrics/availability").json()
    assert empty["evaluated"] is False
    assert all(item["status"] == "not_evaluated" for item in empty["components"])
    assert {item["key"] for item in empty["not_evaluated"]} == {"ai_providers", "voice", "stripe"}

    for index, status in enumerate(["ok", "ok", "ok", "down", "degraded", "ok", "ok", "ok", "ok", "ok"]):
        _record(
            db, datetime.now(timezone.utc) - timedelta(minutes=5 * (10 - index)),
            _probe("database", status, 10 + index, None if status == "ok" else "db_unreachable"),
        )
    body = _client(db, operator).get("/api/v1/platform/metrics/availability?days=7").json()
    database = next(item for item in body["components"] if item["key"] == "database")
    assert body["evaluated"] is True
    assert database["status"] == "measured"
    assert database["window"]["probes"] == 10
    assert database["window"]["down"] == 1 and database["window"]["degraded"] == 1
    assert database["window"]["uptime_percent"] == 90.0
    assert database["window"]["healthy_percent"] == 80.0
    assert database["window"]["p95_latency_ms"] is not None
    assert database["daily"][-1]["probes"] == 10 or sum(d["probes"] for d in database["daily"]) == 10
    api = next(item for item in body["components"] if item["key"] == "api")
    assert api["status"] == "not_evaluated" and api["window"] is None
    assert body["basis"] == "sampled_probes"


def test_stale_probe_is_flagged_instead_of_reported_as_current(metrics_db):
    db, *_ = metrics_db
    _record(db, NOW - timedelta(hours=3), _probe("database", "ok"))
    report = health.build_availability(db, days=7, probe_interval_seconds=300, now=NOW)
    database = next(item for item in report["components"] if item["key"] == "database")
    assert database["current"]["stale"] is True
    assert database["current"]["age_seconds"] == 3 * 3600


def test_incidents_endpoint_lists_derived_incidents_with_filters(metrics_db):
    db, _c, operator, _t = metrics_db
    now = datetime.now(timezone.utc)
    _record(db, now - timedelta(hours=3), _probe("api", "down", None, "timeout"))
    _record(db, now - timedelta(hours=2), _probe("api", "ok"))
    _record(db, now - timedelta(hours=1), _probe("api", "ok"))
    _record(db, now - timedelta(minutes=10), _probe("database", "degraded", 2000, "slow_response"))
    client = _client(db, operator)
    everything = client.get("/api/v1/platform/metrics/incidents").json()
    assert everything["total"] == 2 and everything["open_count"] == 1
    assert everything["derived_from"] == "failed_health_probes"
    open_only = client.get("/api/v1/platform/metrics/incidents?status=open").json()
    assert [i["component"] for i in open_only["incidents"]] == ["database"]
    assert open_only["incidents"][0]["ongoing"] is True
    resolved = client.get("/api/v1/platform/metrics/incidents?status=resolved").json()
    assert resolved["incidents"][0]["component"] == "api"
    assert resolved["incidents"][0]["duration_seconds"] == 7200
    assert resolved["incidents"][0]["severity"] == "major"
    assert set(resolved["incidents"][0]) == {
        "id", "component", "severity", "status", "started_at", "last_failure_at", "resolved_at",
        "duration_seconds", "ongoing", "failed_probes", "last_error_code", "derived_from",
    }
    assert client.get("/api/v1/platform/metrics/incidents?status=bogus").status_code == 422


def _internal_client(db, tmp_path, token: str = TOKEN):
    app = FastAPI()
    app.include_router(internal_platform_metrics.router, prefix="/internal")
    app.dependency_overrides[get_db] = lambda: db
    settings = Settings(
        CONNECTOR_AI_SCHEDULER_TOKEN=token, ARTIFACT_ROOT=str(tmp_path / "artifacts"),
        PLATFORM_HEALTH_RETENTION_DAYS=30,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app), settings


def test_internal_probe_route_requires_the_scheduler_token(metrics_db, tmp_path, monkeypatch):
    db, *_ = metrics_db
    monkeypatch.setenv("CONNECTOR_AI_SCHEDULER_TOKEN", TOKEN)
    get_settings.cache_clear()
    try:
        client, _ = _internal_client(db, tmp_path)
        assert client.post("/internal/platform/health-probe").status_code == 401
        assert client.post(
            "/internal/platform/health-probe", headers={"X-Avenqo-Scheduler-Token": "wrong"},
        ).status_code == 401
        assert client.post(
            "/internal/platform/health-probe", headers={"Authorization": "Bearer user-jwt"},
        ).status_code == 401
        assert db.scalars(select(PlatformHealthProbe)).all() == []
    finally:
        get_settings.cache_clear()


def test_internal_probe_route_is_unavailable_when_not_configured(metrics_db, tmp_path, monkeypatch):
    db, *_ = metrics_db
    monkeypatch.delenv("CONNECTOR_AI_SCHEDULER_TOKEN", raising=False)
    get_settings.cache_clear()
    try:
        client, _ = _internal_client(db, tmp_path, token="")
        response = client.post("/internal/platform/health-probe", headers={"X-Avenqo-Scheduler-Token": ""})
        assert response.status_code == 503
    finally:
        get_settings.cache_clear()


def test_internal_probe_route_records_database_storage_and_external_api(metrics_db, tmp_path, monkeypatch):
    db, *_ = metrics_db
    monkeypatch.setenv("CONNECTOR_AI_SCHEDULER_TOKEN", TOKEN)
    get_settings.cache_clear()
    try:
        client, _ = _internal_client(db, tmp_path)
        headers = {"X-Avenqo-Scheduler-Token": TOKEN}
        internal_only = client.post("/internal/platform/health-probe", headers=headers)
        assert internal_only.status_code == 200, internal_only.text
        assert internal_only.json()["recorded"] == 2
        assert {p.component for p in db.scalars(select(PlatformHealthProbe)).all()} == {"database", "artifact_storage"}
        assert {p.source for p in db.scalars(select(PlatformHealthProbe)).all()} == {"api_internal"}

        external = client.post(
            "/internal/platform/health-probe", headers=headers,
            json={"external_api": {"ok": False, "http_status": 503, "latency_ms": 40}, "run_snapshots": True},
        )
        assert external.status_code == 200, external.text
        payload = external.json()
        assert payload["recorded"] == 3 and payload["incidents_opened"] == 1
        assert "snapshots" in payload
        api = db.scalars(select(PlatformHealthProbe).where(PlatformHealthProbe.component == "api")).one()
        assert api.status == "down" and api.error_code == "http_503" and api.source == "external_cron"
        bad = client.post(
            "/internal/platform/health-probe", headers=headers,
            json={"external_api": {"ok": True, "latency_ms": -4}},
        )
        assert bad.status_code == 422
    finally:
        get_settings.cache_clear()


def test_in_process_loop_never_records_the_api_component(metrics_db, tmp_path):
    db, *_ = metrics_db
    settings = Settings(ARTIFACT_ROOT=str(tmp_path / "artifacts"))
    health.record_internal_probes(db, settings, source="in_process", now=NOW)
    assert {p.component for p in db.scalars(select(PlatformHealthProbe)).all()} == {
        "database", "artifact_storage",
    }


def test_coverage_and_gaps_are_reported_instead_of_hidden(metrics_db):
    db, *_ = metrics_db
    for minutes in (120, 115, 110, 40, 35, 30):
        _record(db, NOW - timedelta(minutes=minutes), _probe("database", "ok"))
    report = health.build_availability(db, days=1, probe_interval_seconds=300, now=NOW)
    database = next(item for item in report["components"] if item["key"] == "database")
    window = database["window"]
    assert window["probes"] == 6
    assert window["expected_probes"] == 25
    assert window["coverage_percent"] == 24.0
    assert window["gap_threshold_seconds"] == 900
    assert [gap["duration_seconds"] for gap in window["gaps"]] == [70 * 60]
