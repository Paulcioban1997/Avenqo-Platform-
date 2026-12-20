"""Prepared dataset cache: reuse, single-flight, tenant isolation, version key."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.cache import tenant_cache
from backend.app.models import Base, Company, CompanyModule, CompanyModuleStatus, Module
from backend.app.services.company_dataset_ingestion_service import CompanyDatasetIngestionService
from backend.app.services.data_import_policy import DataImportPolicy
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_ingestion.storage import LocalDatasetStorage
from tests.subscription_helpers import add_active_subscription

CSV_A = (
    b"order_id,order_date,customer_id,product_id,quantity,sales\n"
    b"A1,2026-01-01,C1,P1,1,10\n"
    b"A2,2026-01-02,C2,P2,2,20\n"
)
CSV_B = (
    b"order_id,order_date,customer_id,product_id,quantity,sales\n"
    b"B1,2026-02-01,C9,P9,1,99\n"
)


def _session_factory(tmp_path: Path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'prepared-cache.db'}",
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


def _ingestion(session: Session, artifact_root: Path) -> CompanyDatasetIngestionService:
    return CompanyDatasetIngestionService(
        session=session,
        storage=LocalDatasetStorage(artifact_root / "company_datasets"),
        quota=DataImportPolicy(session),
        max_upload_bytes=5 * 1024 * 1024,
    )


def test_second_prepared_load_reuses_cached_rows(tmp_path: Path) -> None:
    tenant_cache.clear()
    factory = _session_factory(tmp_path)
    with factory() as session:
        company = _company(session, "Cache Co", "cache-co")
        tenant = TenantContext(company.id)
        service = _ingestion(session, tmp_path / "artifacts")
        dataset = service.upload(tenant, "retail", "orders.csv", CSV_A)
        first = service.get_prepared_dataset(tenant, dataset.id)
        reloads = {"n": 0}
        original = service._reload_current_version_rows

        def counted(dataset_obj):
            reloads["n"] += 1
            return original(dataset_obj)

        service._reload_current_version_rows = counted  # type: ignore[method-assign]
        second = service.get_prepared_dataset(tenant, dataset.id)

    assert first.rows == second.rows
    assert first.dataset_id == second.dataset_id
    assert reloads["n"] == 0


def test_concurrent_prepared_loads_rebuild_once(tmp_path: Path) -> None:
    tenant_cache.clear()
    factory = _session_factory(tmp_path)
    with factory() as session:
        company = _company(session, "Stampede Co", "stampede-co")
        tenant = TenantContext(company.id)
        dataset_id = _ingestion(session, tmp_path / "artifacts").upload(
            tenant, "retail", "orders.csv", CSV_A
        ).id

    reloads = {"n": 0}

    def load(_: int) -> int:
        with factory() as session:
            service = _ingestion(session, tmp_path / "artifacts")
            original = service._reload_current_version_rows

            def counted(dataset_obj):
                reloads["n"] += 1
                return original(dataset_obj)

            service._reload_current_version_rows = counted  # type: ignore[method-assign]
            prepared = service.get_prepared_dataset(tenant, dataset_id)
            return len(prepared.rows)

    with ThreadPoolExecutor(max_workers=4) as pool:
        sizes = list(pool.map(load, range(4)))

    assert sizes == [2, 2, 2, 2]
    assert reloads["n"] == 1


def test_prepared_cache_never_returns_another_tenant_dataset(tmp_path: Path) -> None:
    tenant_cache.clear()
    factory = _session_factory(tmp_path)
    with factory() as session:
        company_a = _company(session, "Tenant A", "tenant-a-cache")
        company_b = _company(session, "Tenant B", "tenant-b-cache")
        tenant_a = TenantContext(company_a.id)
        tenant_b = TenantContext(company_b.id)
        service = _ingestion(session, tmp_path / "artifacts")
        dataset_a = service.upload(tenant_a, "retail", "a.csv", CSV_A)
        dataset_b = service.upload(tenant_b, "retail", "b.csv", CSV_B)
        prepared_a = service.get_prepared_dataset(tenant_a, dataset_a.id)
        prepared_b = service.get_prepared_dataset(tenant_b, dataset_b.id)

        assert prepared_a.company_id == tenant_a.company_id
        assert prepared_b.company_id == tenant_b.company_id
        assert prepared_a.rows != prepared_b.rows
        try:
            service.get_prepared_dataset(tenant_a, dataset_b.id)
            raise AssertionError("cross-tenant prepared dataset must stay hidden")
        except Exception as exc:
            assert type(exc).__name__ == "DatasetNotFoundError"


def test_invalidate_tenant_forces_rebuild(tmp_path: Path) -> None:
    tenant_cache.clear()
    factory = _session_factory(tmp_path)
    with factory() as session:
        company = _company(session, "Invalidate Co", "invalidate-co")
        tenant = TenantContext(company.id)
        service = _ingestion(session, tmp_path / "artifacts")
        dataset = service.upload(tenant, "retail", "orders.csv", CSV_A)
        service.get_prepared_dataset(tenant, dataset.id)
        tenant_cache.invalidate_tenant(tenant.company_id)
        reloads = {"n": 0}
        original = service._reload_current_version_rows

        def counted(dataset_obj):
            reloads["n"] += 1
            return original(dataset_obj)

        service._reload_current_version_rows = counted  # type: ignore[method-assign]
        rebuilt = service.get_prepared_dataset(tenant, dataset.id)

    assert len(rebuilt.rows) == 2
    assert reloads["n"] == 1
    assert isinstance(dataset.id, UUID)
