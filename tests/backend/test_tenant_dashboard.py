from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.dependencies.dashboard import get_tenant_dashboard_service
from backend.app.models import (
    Base,
    BillingAccount,
    Company,
    Dataset,
    DatasetStatus,
    JobStatus,
    Mapping,
    ModelRegistry,
    TrainingJob,
    User,
)
from backend.app.services.tenant_analytics_service import TenantAnalyticsService
from backend.app.services import tenant_dashboard_service
from backend.app.services.tenant_dashboard_service import TenantDashboardService
from backend.app.services.tenant_products_service import TenantProductsService
from backend.app.services.tenant_recommendations_service import TenantRecommendationsService
from backend.main import create_application
from shared.ai_engine.contracts import TenantContext


class _PreparedIngestion:
    def __init__(self, prepared_by_id):
        self._prepared_by_id = prepared_by_id

    def get_prepared_dataset(self, tenant, dataset_id):
        prepared = self._prepared_by_id[dataset_id]
        if prepared.company_id != tenant.company_id:
            raise LookupError("Dataset not found")
        return prepared


def _dashboard_service(session, prepared_by_id):
    analytics = TenantAnalyticsService(session, cast(Any, _PreparedIngestion(prepared_by_id)))
    products = TenantProductsService(analytics)
    recommendations = TenantRecommendationsService(analytics, products, None)
    return TenantDashboardService(analytics, recommendations), recommendations


def _prepared(company_id, dataset_id, rows, canonical_columns=None):
    return SimpleNamespace(
        company_id=company_id,
        dataset_id=dataset_id,
        version=1,
        canonical_columns=canonical_columns or {
            "date": "order_timestamp",
            "sale": "order_id",
            "client": "customer_id",
            "amount": "total_amount",
        },
        rows=tuple(rows),
        profile=SimpleNamespace(),
        mapping=(),
        cleaning_report=SimpleNamespace(),
        quality=SimpleNamespace(),
        capability_readiness=(),
    )


def _company(session, name: str, currency: str, subscription: str = "active") -> Company:
    company = Company(
        name=name,
        slug=f"{name.lower()}-{uuid4().hex[:6]}",
        email=f"{uuid4().hex}@example.com",
        country="Canada",
        currency_code=currency,
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
    )
    session.add(company)
    session.flush()
    session.add(BillingAccount(company_id=company.id, plan_code="professional", status=subscription))
    session.commit()
    return company


def _dataset(
    session, company: Company, name: str, status: DatasetStatus = DatasetStatus.READY
) -> Dataset:
    dataset = Dataset(
        company_id=company.id,
        name=name,
        type="csv",
        source=str(Path("unused.csv")),
        rows_count=3,
        columns_count=4,
        status=status,
        uploaded_at=datetime(2026, 8, 28, tzinfo=timezone.utc),
    )
    dataset.mapping = Mapping(mapping_json={"accepted": {}}, confidence=1, approved=True)
    session.add(dataset)
    session.commit()
    return dataset


def _model(
    session,
    company: Company,
    dataset: Dataset,
    task_code: str,
    *,
    active: bool,
) -> ModelRegistry:
    training_job = TrainingJob(
        company_id=company.id,
        dataset_id=dataset.id,
        ai_job_id=uuid4(),
        algorithm="validated",
        status=JobStatus.COMPLETED,
    )
    session.add(training_job)
    session.flush()
    model = ModelRegistry(
        company_id=company.id,
        training_job_id=training_job.id,
        module_code="retail",
        task_code=task_code,
        model_name=f"{task_code}-model",
        model_type="classification",
        framework="sklearn",
        version="1",
        storage_path="unused",
        metric={"accuracy": 0.9},
        dataset_rows_count=3,
        is_active=active,
    )
    session.add(model)
    session.commit()
    return model


def test_dashboard_uses_processed_tenant_data_and_safe_period_comparison(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company_a = _company(session, "Company A", "CAD")
        company_b = _company(session, "Company B", "EUR")
        dataset_a = _dataset(session, company_a, "sales-a.csv")
        prepared = _prepared(
            company_a.id,
            dataset_a.id,
            [
                {"date": "2026-07-01", "sale": "old", "client": "C0", "amount": 0},
                {"date": "2026-08-20", "sale": "S1", "client": "C1", "amount": 100},
                {"date": "2026-08-28", "sale": "S2", "client": "C2", "amount": 50},
            ],
        )
        service, recommendations = _dashboard_service(session, {dataset_a.id: prepared})

        dashboard_a = service.build(TenantContext(company_a.id))
        full_recommendations = recommendations.build(TenantContext(company_a.id))
        dashboard_b = service.build(TenantContext(company_b.id))

    kpis = {item["key"]: item for item in dashboard_a["kpis"]}
    assert dashboard_a["status"] == "ready"
    assert dashboard_a["company"]["currency"] == "CAD"
    assert dashboard_a["company"]["plan_code"] == "professional"
    assert kpis["revenue"]["value"] == 150
    assert kpis["orders"]["value"] == 2
    assert kpis["customers"]["value"] == 2
    assert kpis["average_order_value"]["value"] == 75
    assert dashboard_a["trend"]["points"] == [
        {"period": "2026-08", "revenue": 150.0, "orders": 2, "customers": 2, "change_percent": None},
    ]
    assert all(item["state"] == "AVAILABLE" for item in kpis.values())
    assert kpis["revenue"]["previous_value"] == 0
    assert kpis["revenue"]["change_percent"] is None
    assert dashboard_a["priorities"] == [
        {
            "id": item["id"],
            "type": item["type"],
            "title": item["title"],
            "explanation": item["explanation"],
            "severity": item["priority"],
            "source_capability": item["source_capability"],
            "evidence": item["evidence"],
            "suggested_action": item["suggested_action"],
            "action_route": item["action_route"],
        }
        for item in full_recommendations["recommendations"][:3]
    ]
    assert dashboard_b["status"] == "no_data"
    assert all(not item["available"] for item in dashboard_b["kpis"])
    assert all(item["state"] == "UNAVAILABLE" for item in dashboard_b["kpis"])


def test_dashboard_compares_non_iso_csv_dates_and_suppresses_low_sample_recommendations(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard-csv-dates.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Superstore", "CAD")
        dataset = _dataset(session, company, "superstore.csv")
        prepared = _prepared(
            company.id,
            dataset.id,
            [
                {"date": "07/20/2026", "sale": "S1", "client": "C1", "amount": 100},
                {"date": "08/20/2026", "sale": "S2", "client": "C2", "amount": 200},
            ],
        )
        service, _ = _dashboard_service(session, {dataset.id: prepared})

        dashboard = service.build(TenantContext(company.id))

    revenue = next(item for item in dashboard["kpis"] if item["key"] == "revenue")
    assert revenue["value"] == 200
    assert revenue["previous_value"] == 100
    assert revenue["change_percent"] == 100
    assert dashboard["priorities"] == []


def test_dashboard_periods_filter_rows_and_compute_aov_from_distinct_orders(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard-periods.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Period Tenant", "CAD")
        dataset = _dataset(session, company, "sales.csv")
        now = datetime.now(timezone.utc)
        prepared = _prepared(
            company.id,
            dataset.id,
            [
                {"date": (now - timedelta(days=90)).isoformat(), "sale": "OLD", "client": "C0", "amount": 400},
                {"date": (now - timedelta(days=20)).isoformat(), "sale": "MID", "client": "C1", "amount": 200},
                {"date": (now - timedelta(days=3)).isoformat(), "sale": "RECENT", "client": "C2", "amount": 100},
                {"date": (now - timedelta(days=2)).isoformat(), "sale": "RECENT", "client": "C2", "amount": 50},
            ],
        )
        service, _ = _dashboard_service(session, {dataset.id: prepared})

        seven_days = service.build(TenantContext(company.id), "last_7_days")
        thirty_days = service.build(TenantContext(company.id), "last_30_days")
        all_time = service.build(TenantContext(company.id), "all")

    metrics = lambda result: {item["key"]: item for item in result["kpis"]}
    assert metrics(seven_days)["revenue"]["value"] == 150
    assert metrics(seven_days)["orders"]["value"] == 1
    assert metrics(seven_days)["average_order_value"]["value"] == 150
    assert metrics(thirty_days)["revenue"]["value"] == 350
    assert metrics(thirty_days)["orders"]["value"] == 2
    assert metrics(thirty_days)["average_order_value"]["value"] == 175
    assert metrics(all_time)["revenue"]["value"] == 750
    assert metrics(all_time)["orders"]["value"] == 3


def test_dashboard_seven_day_month_quarter_and_all_time_totals_are_distinct(
    tmp_path, monkeypatch
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard-period-buckets.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime(2026, 5, 15, 12, tzinfo=timezone.utc)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz is not None else now.replace(tzinfo=None)

    monkeypatch.setattr(tenant_dashboard_service, "datetime", FrozenDateTime)
    quarter_month = ((now.month - 1) // 3) * 3 + 1
    quarter_start = now.replace(month=quarter_month, day=1, hour=0, minute=0, second=0, microsecond=0)
    quarter_only_date = quarter_start + timedelta(days=1)
    assert (now - quarter_only_date).days > 30
    with factory() as session:
        company = _company(session, "Distinct period tenant", "CAD")
        dataset = _dataset(session, company, "dated-sales.csv")
        prepared = _prepared(
            company.id,
            dataset.id,
            [
                {"date": (now - timedelta(days=2)).isoformat(), "sale": "RECENT", "client": "C1", "amount": 100},
                {"date": (now - timedelta(days=20)).isoformat(), "sale": "MONTH", "client": "C2", "amount": 200},
                {"date": quarter_only_date.isoformat(), "sale": "QUARTER", "client": "C3", "amount": 300},
                {"date": (quarter_start - timedelta(days=1)).isoformat(), "sale": "ALL", "client": "C4", "amount": 400},
            ],
        )
        service, _ = _dashboard_service(session, {dataset.id: prepared})
        seven = service.build(TenantContext(company.id), "last_7_days")
        thirty = service.build(TenantContext(company.id), "last_30_days")
        quarter = service.build(TenantContext(company.id), "current_quarter")
        all_time = service.build(TenantContext(company.id), "all")

    revenue = lambda result: next(item["value"] for item in result["kpis"] if item["key"] == "revenue")
    assert revenue(seven) == 100
    assert revenue(thirty) == 300
    assert revenue(quarter) == 600
    assert revenue(all_time) == 1000
    assert len({revenue(seven), revenue(thirty), revenue(quarter), revenue(all_time)}) == 4


def test_dashboard_empty_current_period_does_not_show_historical_totals(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard-empty-period.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Historical Tenant", "CAD")
        dataset = _dataset(session, company, "historic-sales.csv")
        prepared = _prepared(
            company.id,
            dataset.id,
            [{"date": "2020-01-01", "sale": "OLD", "client": "C0", "amount": 999}],
        )
        service, _ = _dashboard_service(session, {dataset.id: prepared})

        dashboard = service.build(TenantContext(company.id), "last_7_days")

    kpis = {item["key"]: item for item in dashboard["kpis"]}
    assert kpis["revenue"]["value"] == 0
    assert kpis["orders"]["value"] == 0
    assert kpis["average_order_value"]["value"] == 0


def test_dashboard_endpoint_is_tenant_derived_and_subscription_gated(tmp_path) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'dashboard-api.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Inactive", "RON", subscription="inactive")
        tenant = TenantContext(company.id)

    app = create_application()

    def override_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_tenant_context] = lambda: tenant
    app.dependency_overrides[get_tenant_dashboard_service] = lambda: SimpleNamespace(
        build=lambda resolved: {
            "status": "no_data",
            "generated_at": datetime.now(timezone.utc),
            "company": {"currency": "RON", "plan_code": "professional"},
            "period": {
                "start": None,
                "end": None,
                "comparison_start": None,
                "comparison_end": None,
            },
            "capabilities": [],
            "kpis": [],
            "priorities": [],
            "connections": {
                "total": 0,
                "ready": 0,
                "analyzing": 0,
                "preparing_data": 0,
                "training_ai": 0,
                "attention_required": 0,
                "failed": 0,
            },
            "recent_activity": [],
        }
    )
    with TestClient(app) as client:
        response = client.get("/api/v1/dashboard?company_id=someone-else")

    assert response.status_code == 402


def test_dashboard_reflects_partial_data_active_models_and_dataset_deletion(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard-refresh.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Refresh", "EUR")
        ready = _dataset(session, company, "orders.csv")
        processing = _dataset(session, company, "processing.csv", DatasetStatus.PROCESSING)
        prepared = _prepared(
            company.id,
            ready.id,
            [{"sale": "S1"}, {"sale": "S2"}],
            canonical_columns={"sale": "order_id"},
        )
        _model(session, company, ready, "active_opportunity", active=True)
        _model(session, company, ready, "inactive_opportunity", active=False)
        service, _ = _dashboard_service(session, {ready.id: prepared})

        dashboard = service.build(TenantContext(company.id))

        assert dashboard["status"] == "partial_ready"
        assert dashboard["connections"]["ready"] == 1
        assert dashboard["connections"]["analyzing"] == 1
        assert "active_opportunity" in dashboard["capabilities"]
        assert "inactive_opportunity" not in dashboard["capabilities"]
        assert len([item for item in dashboard["recent_activity"] if item["kind"] == "model_activated"]) == 1
        kpis = {item["key"]: item for item in dashboard["kpis"]}
        assert kpis["orders"]["value"] == 2
        assert kpis["revenue"]["available"] is False

        session.execute(
            delete(Dataset).where(Dataset.id.in_((ready.id, processing.id)))
        )
        session.commit()
        refreshed = service.build(TenantContext(company.id))

    assert refreshed["status"] == "no_data"
    assert refreshed["connections"]["total"] == 0
    assert all(not item["available"] for item in refreshed["kpis"])


def test_dashboard_handles_failed_and_unreadable_ready_datasets(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard-failures.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Failures", "USD")
        failed = _dataset(session, company, "failed.csv", DatasetStatus.FAILED)
        service, _ = _dashboard_service(session, {})

        dashboard = service.build(TenantContext(company.id))
        assert dashboard["status"] == "error"
        assert dashboard["connections"]["failed"] == 1

        failed.status = DatasetStatus.READY
        session.commit()
        unreadable = service.build(TenantContext(company.id))

    assert unreadable["status"] == "processing"
    assert all(not item["available"] for item in unreadable["kpis"])
    assert all(item["state"] == "PROCESSING" for item in unreadable["kpis"])


def test_dashboard_defers_large_tenant_dataset_without_loading_it(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard-large.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Large", "CAD")
        dataset = _dataset(session, company, "customer.xlsx")
        dataset.rows_count = 541_909
        session.commit()
        service, _ = _dashboard_service(session, {})

        dashboard = service.build(TenantContext(company.id))

    assert dashboard["status"] == "source_unavailable"
    assert dashboard["connections"]["ready"] == 1
    assert all(item["state"] == "SOURCE_UNAVAILABLE" for item in dashboard["kpis"])


def test_dashboard_endpoint_ignores_tenant_query_override(tmp_path) -> None:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'dashboard-tenant-query.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Authenticated", "CAD")
        tenant = TenantContext(company.id)

    captured = []

    def build(resolved, period_key):
        captured.append((resolved, period_key))
        return {
            "status": "no_data",
            "generated_at": datetime.now(timezone.utc),
            "company": {"currency": "CAD", "plan_code": "professional"},
            "period": {
                "start": None,
                "end": None,
                "comparison_start": None,
                "comparison_end": None,
            },
            "capabilities": [],
            "kpis": [],
            "priorities": [],
            "connections": {
                "total": 0,
                "ready": 0,
                "analyzing": 0,
                "preparing_data": 0,
                "training_ai": 0,
                "attention_required": 0,
                "failed": 0,
            },
            "recent_activity": [],
        }

    app = create_application()

    def override_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_tenant_context] = lambda: tenant
    app.dependency_overrides[get_current_identity] = lambda: CurrentIdentity(
        auth_session=None,
        user=cast(User, SimpleNamespace(id=uuid4(), company_id=company.id, role="owner", is_active=True)),
        raw_token="test-token",
    )
    app.dependency_overrides[get_tenant_dashboard_service] = lambda: SimpleNamespace(build=build)
    with TestClient(app) as client:
        response = client.get(
            f"/api/v1/dashboard?company_id={uuid4()}&period=last_7_days"
        )

    assert response.status_code == 200
    assert captured == [(tenant, "last_7_days")]


def test_dashboard_splits_category_and_region_from_source_columns(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard-splits.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Split Tenant", "CAD")
        dataset = _dataset(session, company, "store-utf8.csv")
        prepared = _prepared(
            company.id,
            dataset.id,
            [
                {"date": "2016-01-01", "sale": "S1", "client": "C1", "amount": 100, "Category": "Furniture", "Region": "West"},
                {"date": "2016-01-02", "sale": "S2", "client": "C2", "amount": 300, "Category": "Technology", "Region": "East"},
                {"date": "2016-01-03", "sale": "S3", "client": "C3", "amount": 100, "Category": "Technology", "Region": "East"},
            ],
            canonical_columns={
                "date": "order_timestamp",
                "sale": "order_id",
                "client": "customer_id",
                "amount": "total_amount",
            },
        )
        service, _ = _dashboard_service(session, {dataset.id: prepared})
        dashboard = service.build(TenantContext(company.id), "all")

    assert dashboard["conversion"] == {
        "available": True,
        "reason": None,
        "value": 0.0,
        "type": "repeat_customers",
        "basis": "repeat_purchase_rate",
        "label": "Taux de conversion",
    }
    categories = {item["label"]: item for item in dashboard["category_split"]["items"]}
    assert dashboard["category_split"]["available"] is True
    assert categories["Technology"]["revenue"] == 400
    assert categories["Furniture"]["share"] == 20.0
    regions = {item["label"]: item for item in dashboard["regional_split"]["items"]}
    assert dashboard["regional_split"]["available"] is True
    assert regions["East"]["orders"] == 2
    assert regions["West"]["revenue"] == 100


def test_dashboard_conversion_repeat_customers(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard-conversion-repeat.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Repeat Tenant", "CAD")
        dataset = _dataset(session, company, "orders.csv")
        prepared = _prepared(
            company.id,
            dataset.id,
            [
                {"date": "2026-01-01", "sale": "O1", "client": "C1", "amount": 100},
                {"date": "2026-01-02", "sale": "O2", "client": "C1", "amount": 150},  # C1 repeat
                {"date": "2026-01-03", "sale": "O3", "client": "C2", "amount": 200},  # C2 single
            ],
            canonical_columns={
                "date": "order_timestamp",
                "sale": "order_id",
                "client": "customer_id",
                "amount": "total_amount",
            },
        )
        service, _ = _dashboard_service(session, {dataset.id: prepared})
        dashboard = service.build(TenantContext(company.id), "all")

    assert dashboard["conversion"]["available"] is True
    assert dashboard["conversion"]["value"] == 50.0  # 1 repeat out of 2 customers
    assert dashboard["conversion"]["type"] == "repeat_customers"
    assert dashboard["conversion"]["basis"] == "repeat_purchase_rate"


def test_dashboard_conversion_web_sessions(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard-conversion-sessions.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "Session Tenant", "CAD")
        dataset = _dataset(session, company, "web.csv")
        prepared = _prepared(
            company.id,
            dataset.id,
            [
                {"date": "2026-01-01", "sale": "O1", "session": "S1", "amount": 100},
                {"date": "2026-01-01", "sale": "O2", "session": "S2", "amount": 200},
                {"date": "2026-01-02", "sale": None, "session": "S3", "amount": 0},
                {"date": "2026-01-02", "sale": None, "session": "S4", "amount": 0},
            ],
            canonical_columns={
                "date": "order_timestamp",
                "sale": "order_id",
                "session": "session_id",
                "amount": "total_amount",
            },
        )
        service, _ = _dashboard_service(session, {dataset.id: prepared})
        dashboard = service.build(TenantContext(company.id), "all")

    assert dashboard["conversion"]["available"] is True
    assert dashboard["conversion"]["value"] == 50.0  # 2 orders / 4 sessions
    assert dashboard["conversion"]["type"] == "sessions"
    assert dashboard["conversion"]["basis"] == "orders_per_session"
