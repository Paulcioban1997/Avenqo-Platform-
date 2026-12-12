"""Per-period customer and conversion series on the dashboard trend.

The series are derived only from real rows of the signed-in tenant. A series is
absent (null) whenever the source carries no customer or session signal.
"""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base
from backend.app.schemas.tenant_dashboard import TenantDashboardResponse
from shared.ai_engine.contracts import TenantContext
from tests.backend.test_tenant_dashboard import _company, _dashboard_service, _dataset, _prepared


def _build(tmp_path, name, rows, canonical_columns, *, other_rows=None):
    engine = create_engine(f"sqlite:///{tmp_path / (name + '.db')}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        company = _company(session, "SeriesTenant", "CAD")
        dataset = _dataset(session, company, "orders.csv")
        prepared = {dataset.id: _prepared(company.id, dataset.id, rows, canonical_columns)}
        if other_rows is not None:
            other = _company(session, "OtherTenant", "CAD")
            other_dataset = _dataset(session, other, "other.csv")
            prepared[other_dataset.id] = _prepared(other.id, other_dataset.id, other_rows, canonical_columns)
        service, _ = _dashboard_service(session, prepared)
        dashboard = service.build(TenantContext(company.id), "all")
    engine.dispose()
    return dashboard


_CUSTOMER_COLUMNS = {
    "date": "order_timestamp",
    "sale": "order_id",
    "client": "customer_id",
    "amount": "total_amount",
}


def test_trend_points_carry_distinct_customers_per_period(tmp_path) -> None:
    dashboard = _build(
        tmp_path,
        "customers",
        [
            {"date": "2026-01-05", "sale": "O1", "client": "C1", "amount": 10},
            {"date": "2026-01-06", "sale": "O2", "client": "C1", "amount": 10},
            {"date": "2026-01-07", "sale": "O3", "client": "C2", "amount": 10},
            {"date": "2026-02-01", "sale": "O4", "client": "C3", "amount": 10},
            {"date": "2026-02-02", "sale": "O5", "client": "C3", "amount": 10},
            {"date": "2026-02-03", "sale": "O6", "client": " ", "amount": 10},
        ],
        _CUSTOMER_COLUMNS,
    )
    points = {p["period"]: p for p in dashboard["trend"]["points"]}
    assert points["2026-01"]["customers"] == 2
    assert points["2026-02"]["customers"] == 1
    assert "conversion_rate" not in points["2026-01"]
    serialized = TenantDashboardResponse.model_validate(dashboard).model_dump()
    assert [p["customers"] for p in serialized["trend"]["points"]] == [2, 1]
    assert [p["conversion_rate"] for p in serialized["trend"]["points"]] == [None, None]


def test_trend_points_have_no_customer_series_without_customer_column(tmp_path) -> None:
    dashboard = _build(
        tmp_path,
        "no-customers",
        [
            {"date": "2026-01-05", "sale": "O1", "amount": 10},
            {"date": "2026-02-05", "sale": "O2", "amount": 20},
        ],
        {"date": "order_timestamp", "sale": "order_id", "amount": "total_amount"},
    )
    assert all("customers" not in p and "conversion_rate" not in p for p in dashboard["trend"]["points"])
    serialized = TenantDashboardResponse.model_validate(dashboard).model_dump()
    assert all(p["customers"] is None and p["conversion_rate"] is None for p in serialized["trend"]["points"])


def test_conversion_series_exists_only_with_real_sessions(tmp_path) -> None:
    dashboard = _build(
        tmp_path,
        "sessions",
        [
            {"date": "2026-01-01", "sale": "O1", "session": "S1", "amount": 100},
            {"date": "2026-01-02", "sale": None, "session": "S2", "amount": 0},
            {"date": "2026-02-01", "sale": "O2", "session": "S3", "amount": 100},
            {"date": "2026-02-02", "sale": "O3", "session": "S4", "amount": 100},
            {"date": "2026-02-03", "sale": None, "session": "S5", "amount": 0},
            {"date": "2026-02-04", "sale": None, "session": "S6", "amount": 0},
        ],
        {"date": "order_timestamp", "sale": "order_id", "session": "session_id", "amount": "total_amount"},
    )
    points = {p["period"]: p for p in dashboard["trend"]["points"]}
    assert dashboard["conversion"]["type"] == "sessions"
    assert points["2026-01"]["conversion_rate"] == 50.0
    assert points["2026-02"]["conversion_rate"] == 50.0
    assert "customers" not in points["2026-01"]


def test_repeat_customer_rate_is_not_a_conversion_series(tmp_path) -> None:
    dashboard = _build(
        tmp_path,
        "repeat",
        [
            {"date": "2026-01-01", "sale": "O1", "client": "C1", "amount": 100},
            {"date": "2026-02-02", "sale": "O2", "client": "C1", "amount": 150},
        ],
        _CUSTOMER_COLUMNS,
    )
    assert dashboard["conversion"]["type"] == "repeat_customers"
    assert all("conversion_rate" not in p for p in dashboard["trend"]["points"])


def test_series_never_include_other_tenants_rows(tmp_path) -> None:
    dashboard = _build(
        tmp_path,
        "isolation",
        [{"date": "2026-01-05", "sale": "O1", "client": "C1", "amount": 10}],
        _CUSTOMER_COLUMNS,
        other_rows=[
            {"date": "2026-01-05", "sale": "X1", "client": f"Z{i}", "amount": 10} for i in range(5)
        ],
    )
    assert [p["customers"] for p in dashboard["trend"]["points"]] == [1]
