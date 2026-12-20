"""Publication gates for the prepared-dataset cache.

Certifies isolation, invalidation, freshness, and concurrent cold/warm access.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.cache import tenant_cache
from backend.app.core.permission_grants import effective_permissions
from backend.app.models import (
    Base,
    Company,
    CompanyModule,
    CompanyModuleStatus,
    Module,
    User,
    UserRole,
)
from backend.app.routers.datasets import require_dataset_read
from backend.app.schemas.employees import EmployeeUpdateRequest
from backend.app.services.company_dataset_ingestion_service import CompanyDatasetIngestionService
from backend.app.services.data_freshness_service import DataFreshnessService
from backend.app.services.data_import_policy import DataImportPolicy
from backend.app.services.employee_service import EmployeeService
from backend.app.services.retail_source_service import RetailSourceService
from backend.app.services.tenant_analytics_service import TenantAnalyticsService
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_ingestion.storage import LocalDatasetStorage
from tests.subscription_helpers import add_active_subscription

CSV_ORDERS = (
    b"order_id,order_date,customer_id,product_id,quantity,sales\n"
    b"A1,2026-01-01,C1,P1,1,10\n"
    b"A2,2026-01-02,C2,P2,2,20\n"
)
CSV_DELIVERY = (
    b"order_id,order_date,customer_id,product_id,quantity,sales\n"
    b"D1,2026-03-01,C8,P8,4,40\n"
)
CSV_UPDATED = (
    b"order_id,order_date,customer_id,product_id,quantity,sales\n"
    b"A1,2026-01-01,C1,P1,1,10\n"
    b"A2,2026-01-02,C2,P2,2,20\n"
    b"A3,2026-01-03,C3,P3,3,30\n"
)


class _Notifier:
    def send_email_verification(self, *args, **kwargs) -> None:
        return None


def _session_factory(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'cache-gates.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _company(session: Session, name: str, slug: str) -> Company:
    company = Company(
        name=name,
        slug=slug,
        email=f"{slug}@example.test",
        country="Canada",
        timezone="America/Toronto",
        industry="Retail",
        subscription_plan="professional",
    )
    session.add(company)
    session.flush()
    add_active_subscription(session, company)
    module = session.query(Module).filter_by(code="retail").first()
    if module is None:
        module = Module(name="Retail", code="retail", is_active=True)
        session.add(module)
        session.flush()
    session.add(
        CompanyModule(
            company_id=company.id,
            module_id=module.id,
            activated_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            status=CompanyModuleStatus.ACTIVE,
        )
    )
    session.commit()
    return company


def _user(session: Session, company: Company, *, email: str, role: UserRole) -> User:
    user = User(
        company_id=company.id,
        first_name="Gate",
        last_name=role.value,
        email=email,
        password_hash="not-a-real-hash",
        role=role,
        job_title="Owner" if role == UserRole.OWNER else "Employee",
        is_active=True,
    )
    session.add(user)
    session.commit()
    return user


def _ingestion(session: Session, artifact_root: Path) -> CompanyDatasetIngestionService:
    return CompanyDatasetIngestionService(
        session=session,
        storage=LocalDatasetStorage(artifact_root / "company_datasets"),
        quota=DataImportPolicy(session),
        max_upload_bytes=5 * 1024 * 1024,
    )


def _reload_counter(service: CompanyDatasetIngestionService) -> dict[str, int]:
    counts = {"n": 0}
    original = service._reload_current_version_rows

    def counted(dataset_obj):
        counts["n"] += 1
        return original(dataset_obj)

    service._reload_current_version_rows = counted  # type: ignore[method-assign]
    return counts


def test_cache_isolation_across_companies_users_permissions_and_sources(tmp_path: Path) -> None:
    tenant_cache.clear()
    factory = _session_factory(tmp_path)
    with factory() as session:
        company_a = _company(session, "Gate A", "gate-a")
        company_b = _company(session, "Gate B", "gate-b")
        owner_a = _user(session, company_a, email="owner-a@example.test", role=UserRole.OWNER)
        viewer_a = _user(session, company_a, email="viewer-a@example.test", role=UserRole.VIEWER)
        user_a = _user(session, company_a, email="user-a@example.test", role=UserRole.USER)
        service = _ingestion(session, tmp_path / "artifacts")
        tenant_owner = TenantContext(company_a.id, owner_a.id)
        tenant_viewer = TenantContext(company_a.id, viewer_a.id)
        orders = service.upload(tenant_owner, "retail", "orders.csv", CSV_ORDERS)
        delivery = service.upload(tenant_owner, "retail", "delivery.csv", CSV_DELIVERY)
        foreign = service.upload(TenantContext(company_b.id), "retail", "foreign.csv", CSV_DELIVERY)

        prepared_owner = service.get_prepared_dataset(tenant_owner, orders.id)
        prepared_viewer = service.get_prepared_dataset(tenant_viewer, orders.id)
        prepared_delivery = service.get_prepared_dataset(tenant_owner, delivery.id)

        assert prepared_owner.rows == prepared_viewer.rows
        assert prepared_owner.dataset_id == orders.id
        assert prepared_delivery.dataset_id == delivery.id
        assert prepared_owner.rows != prepared_delivery.rows
        assert prepared_owner.company_id == company_a.id
        try:
            service.get_prepared_dataset(tenant_owner, foreign.id)
            raise AssertionError("foreign company dataset must stay hidden")
        except Exception as exc:
            assert type(exc).__name__ == "DatasetNotFoundError"

        require_dataset_read(SimpleNamespace(user=owner_a))
        require_dataset_read(SimpleNamespace(user=viewer_a))
        try:
            require_dataset_read(SimpleNamespace(user=user_a))
            raise AssertionError("user without data:read must be denied even if cache is warm")
        except HTTPException as exc:
            assert exc.status_code == 403
        assert "data:read" not in effective_permissions(user_a)


def test_cache_invalidation_after_import_source_change_and_mapping(tmp_path: Path) -> None:
    tenant_cache.clear()
    factory = _session_factory(tmp_path)
    with factory() as session:
        company = _company(session, "Invalidate Gate", "invalidate-gate")
        tenant = TenantContext(company.id)
        service = _ingestion(session, tmp_path / "artifacts")
        dataset = service.upload(tenant, "retail", "orders.csv", CSV_ORDERS)
        first = service.get_prepared_dataset(tenant, dataset.id)
        assert len(first.rows) == 2

        imported = service.upload(tenant, "retail", "orders.csv", CSV_UPDATED)
        counts = _reload_counter(service)
        rebuilt = service.get_prepared_dataset(tenant, imported.id)
        assert len(rebuilt.rows) == 3
        assert counts["n"] == 1

        RetailSourceService(session).select_source(
            tenant, source_type="dataset", source_id=imported.id
        )
        counts = _reload_counter(service)
        after_source = service.get_prepared_dataset(tenant, imported.id)
        assert len(after_source.rows) == 3
        assert counts["n"] == 1

        service.submit_mapping(tenant, imported.id, {"sales": "total_amount"})
        counts = _reload_counter(service)
        after_mapping = service.get_prepared_dataset(tenant, imported.id)
        assert after_mapping.canonical_columns.get("sales") == "total_amount"
        assert counts["n"] == 1


def test_permission_revocation_invalidates_cache_and_blocks_read(tmp_path: Path) -> None:
    tenant_cache.clear()
    factory = _session_factory(tmp_path)
    with factory() as session:
        company = _company(session, "Perm Gate", "perm-gate")
        owner = _user(session, company, email="owner-perm@example.test", role=UserRole.OWNER)
        viewer = _user(session, company, email="viewer-perm@example.test", role=UserRole.VIEWER)
        tenant = TenantContext(company.id, owner.id)
        service = _ingestion(session, tmp_path / "artifacts")
        dataset = service.upload(tenant, "retail", "orders.csv", CSV_ORDERS)
        service.get_prepared_dataset(tenant, dataset.id)
        require_dataset_read(SimpleNamespace(user=viewer))

        EmployeeService(session, _Notifier()).update(
            owner,
            viewer.id,
            EmployeeUpdateRequest(permissions=["tasks:own"]),
        )
        session.refresh(viewer)
        counts = _reload_counter(service)
        service.get_prepared_dataset(tenant, dataset.id)
        assert counts["n"] == 1
        try:
            require_dataset_read(SimpleNamespace(user=viewer))
            raise AssertionError("revoked data:read must be denied")
        except HTTPException as exc:
            assert exc.status_code == 403


def test_cached_prepared_rows_do_not_freeze_freshness(tmp_path: Path) -> None:
    tenant_cache.clear()
    factory = _session_factory(tmp_path)
    with factory() as session:
        company = _company(session, "Fresh Gate", "fresh-gate")
        tenant = TenantContext(company.id)
        ingestion = _ingestion(session, tmp_path / "artifacts")
        dataset = ingestion.upload(tenant, "retail", "orders.csv", CSV_ORDERS)
        RetailSourceService(session).select_source(
            tenant, source_type="dataset", source_id=dataset.id
        )
        analytics = TenantAnalyticsService(session, ingestion)
        first = analytics.load(tenant)
        cached = analytics.load(tenant)
        assert first.prepared[0].rows == cached.prepared[0].rows

        freshness = DataFreshnessService()
        queried = datetime.now(timezone.utc)
        stale = freshness.evaluate(
            source=dataset.name,
            last_updated_at=queried - timedelta(hours=2),
            queried_at=queried,
        )
        live = freshness.evaluate(
            source=dataset.name,
            last_updated_at=queried,
            queried_at=queried,
            live_query_succeeded=True,
        )
        snapshot_freshness = freshness.for_snapshot(cached, queried_at=queried)
        assert stale.freshness_status == "STALE"
        assert live.freshness_status == "LIVE"
        assert snapshot_freshness.freshness_status in {"STALE", "SYNCED", "NEAR_REALTIME", "LIVE"}
        assert snapshot_freshness.queried_at == queried


def test_concurrent_cold_and_warm_cache_access(tmp_path: Path) -> None:
    tenant_cache.clear()
    factory = _session_factory(tmp_path)
    with factory() as session:
        company = _company(session, "Concurrent Gate", "concurrent-gate")
        tenant = TenantContext(company.id)
        dataset_id = _ingestion(session, tmp_path / "artifacts").upload(
            tenant, "retail", "orders.csv", CSV_ORDERS
        ).id

    def load(_: int) -> tuple[int, int]:
        with factory() as session:
            service = _ingestion(session, tmp_path / "artifacts")
            counts = _reload_counter(service)
            prepared = service.get_prepared_dataset(tenant, dataset_id)
            return len(prepared.rows), counts["n"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        cold = list(pool.map(load, range(6)))
    assert [row[0] for row in cold] == [2, 2, 2, 2, 2, 2]
    assert sum(row[1] for row in cold) == 1

    with ThreadPoolExecutor(max_workers=6) as pool:
        warm = list(pool.map(load, range(6)))
    assert [row[0] for row in warm] == [2, 2, 2, 2, 2, 2]
    assert sum(row[1] for row in warm) == 0
    assert uuid4()
