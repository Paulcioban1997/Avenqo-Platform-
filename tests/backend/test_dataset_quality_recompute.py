"""Regression: recompute stale dataset quality scores safely (Superstore 20/100).

Uses the real fixture files under ``tests/fixtures/data_quality`` (Superstore
line-item grain, delivery_jl) plus a generated Excel invoice workbook. The
legacy state (score 0.20, no engine marker) is reproduced on top of a freshly
ingested dataset, then the recompute path must fix it without touching the
original, prepared or canonical artifacts, without forcing 100/100, and without
crossing tenants.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Generator
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database import get_db
from backend.app.dependencies.auth import get_tenant_context
from backend.app.dependencies.datasets import get_company_dataset_ingestion_service
from backend.app.models import Base, Company, CompanyModule, CompanyModuleStatus, Dataset, Module
from backend.app.routers.datasets import (
    require_dataset_manage,
    require_dataset_read,
)
from backend.app.services.company_dataset_ingestion_service import (
    CompanyDatasetIngestionService,
    DatasetNotFoundError,
)
from backend.app.services.data_import_policy import DataImportPolicy
from backend.app.services.dataset_quality_recompute_service import (
    STATUS_SOURCE_UNAVAILABLE,
    STATUS_UNCHANGED,
    STATUS_UPDATED,
    STATUS_WOULD_UPDATE,
    DatasetQualityRecomputeService,
)
from backend.main import create_application
from scripts import recompute_dataset_quality as recompute_script
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_ingestion.storage import LocalDatasetStorage
from tests.subscription_helpers import add_active_subscription

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "data_quality"
LEGACY_SCORE = 0.2
AS_OF = datetime(2026, 12, 12, tzinfo=timezone.utc)


def _invoice_workbook() -> bytes:
    import pandas as pd

    frame = pd.DataFrame(
        [
            {
                "Invoice Number": f"INV-{1000 + i}",
                "Invoice Date": f"2026-10-{(i % 27) + 1:02d}",
                "Customer": f"Client {i % 4}",
                "Description": "Services",
                "Quantity": 1 + i % 3,
                "Unit Price": 100.0 + i,
                "Tax": round((100.0 + i) * 0.15, 2),
                "Total": round((100.0 + i) * (1 + i % 3) * 1.15, 2),
                "Currency": "CAD",
            }
            for i in range(12)
        ]
    )
    buffer = BytesIO()
    frame.to_excel(buffer, index=False, engine="openpyxl")
    return buffer.getvalue()


class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.engine = create_engine(
            f"sqlite:///{tmp_path / 'quality.db'}", connect_args={"check_same_thread": False}
        )
        self.session_factory = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )
        Base.metadata.create_all(self.engine)
        self.storage_root = tmp_path / "artifacts" / "company_datasets"
        with self.session_factory() as session:
            companies = [
                Company(
                    name=name,
                    slug=slug,
                    email=email,
                    country="Canada",
                    timezone="America/Toronto",
                    industry="Retail",
                    subscription_plan="professional",
                )
                for name, slug, email in (
                    ("Company A", "company-a", "a@example.ca"),
                    ("Company B", "company-b", "b@example.ca"),
                )
            ]
            module = Module(name="RetailSenseAI", code="retail", is_active=True)
            session.add_all([*companies, module])
            session.flush()
            now = datetime.now(timezone.utc)
            for company in companies:
                session.add(
                    CompanyModule(
                        company_id=company.id,
                        module_id=module.id,
                        activated_at=now,
                        status=CompanyModuleStatus.ACTIVE,
                    )
                )
                add_active_subscription(session, company)
            session.commit()
            self.tenant_a = TenantContext(companies[0].id)
            self.tenant_b = TenantContext(companies[1].id)

    def ingestion(self, session: Session) -> CompanyDatasetIngestionService:
        return CompanyDatasetIngestionService(
            session=session,
            storage=LocalDatasetStorage(self.storage_root),
            quota=DataImportPolicy(session),
            max_upload_bytes=5 * 1024 * 1024,
        )

    def upload(self, tenant: TenantContext, filename: str, content: bytes) -> UUID:
        with self.session_factory() as session:
            dataset = self.ingestion(session).upload(tenant, "retail", filename, content)
            return dataset.id

    def make_legacy(self, tenant: TenantContext, dataset_id: UUID) -> None:
        """Reproduce the pre-fix state: sparse-cell score and no engine marker."""
        with self.session_factory() as session:
            dataset = session.get(Dataset, dataset_id)
            assert dataset is not None and dataset.quality_report is not None
            dataset.quality_report.quality_score = LEGACY_SCORE
            version = next(v for v in dataset.versions if v.is_current)
            path = LocalDatasetStorage(self.storage_root).metadata_path(
                tenant.company_id, dataset_id, version.version_number
            )
            metadata = json.loads(path.read_text(encoding="utf-8"))
            for key in (
                "quality_engine_version",
                "quality_explanation",
                "quality_pillars",
                "quality_recomputed_at",
            ):
                metadata.pop(key, None)
            metadata["quality_score"] = LEGACY_SCORE * 100
            path.write_text(json.dumps(metadata), encoding="utf-8")
            session.commit()

    def artifacts(self, tenant: TenantContext, dataset_id: UUID) -> dict[str, str]:
        base = self.storage_root / str(tenant.company_id) / "datasets" / str(dataset_id)
        digests: dict[str, str] = {}
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.name != "metadata.json":
                digests[str(path.relative_to(base))] = hashlib.sha256(path.read_bytes()).hexdigest()
        return digests

    def service(self, session: Session) -> DatasetQualityRecomputeService:
        return DatasetQualityRecomputeService(self.ingestion(session))

    def stored_score(self, dataset_id: UUID) -> float:
        with self.session_factory() as session:
            dataset = session.get(Dataset, dataset_id)
            assert dataset is not None and dataset.quality_report is not None
            return dataset.quality_report.quality_score


@pytest.fixture
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


CASES = [
    ("Superstore-utf8.csv", lambda: (FIXTURES / "Superstore-utf8.csv").read_bytes()),
    ("delivery_jl.csv", lambda: (FIXTURES / "delivery_jl.csv").read_bytes()),
    ("invoices_octobre.xlsx", _invoice_workbook),
]


@pytest.mark.parametrize("filename,loader", CASES, ids=[c[0] for c in CASES])
def test_recompute_fixes_legacy_score_safely_and_idempotently(env: Env, filename, loader) -> None:
    content = loader()
    dataset_id = env.upload(env.tenant_a, filename, content)
    env.make_legacy(env.tenant_a, dataset_id)
    assert env.stored_score(dataset_id) == pytest.approx(LEGACY_SCORE)
    before_artifacts = env.artifacts(env.tenant_a, dataset_id)

    with env.session_factory() as session:
        dry = env.service(session).recompute(env.tenant_a, dataset_id, apply=False, as_of=AS_OF)
    assert dry.status == STATUS_WOULD_UPDATE and not dry.applied
    assert env.stored_score(dataset_id) == pytest.approx(LEGACY_SCORE)

    with env.session_factory() as session:
        first = env.service(session).recompute(env.tenant_a, dataset_id, apply=True, as_of=AS_OF)
    assert first.status == STATUS_UPDATED and first.applied and first.metadata_updated
    assert first.previous_score == pytest.approx(20.0)
    assert first.new_score is not None and first.new_score > 20.0
    assert env.stored_score(dataset_id) == pytest.approx(first.new_score / 100.0, abs=1e-4)

    assert env.artifacts(env.tenant_a, dataset_id) == before_artifacts

    with env.session_factory() as session:
        second = env.service(session).recompute(env.tenant_a, dataset_id, apply=True, as_of=AS_OF)
    assert second.status == STATUS_UNCHANGED and not second.applied
    assert second.new_score == first.new_score


def test_superstore_scores_are_separated_and_historical_not_penalised(env: Env) -> None:
    dataset_id = env.upload(
        env.tenant_a, "Superstore-utf8.csv", (FIXTURES / "Superstore-utf8.csv").read_bytes()
    )
    env.make_legacy(env.tenant_a, dataset_id)
    with env.session_factory() as session:
        service = env.service(session)
        service.recompute(env.tenant_a, dataset_id, apply=True, as_of=AS_OF)
        payload = service.explain(env.tenant_a, dataset_id, as_of=AS_OF)

    explanation = payload["explanation"]
    scores = explanation["scores"]
    assert set(scores) == {"quality", "completeness", "coverage", "freshness"}
    assert payload["source"] == "persisted" and not payload["recompute_recommended"]
    assert explanation["historical"] is True
    assert scores["quality"]["affects_headline"] and scores["completeness"]["affects_headline"]
    assert not scores["coverage"]["affects_headline"] and not scores["freshness"]["affects_headline"]
    # 2017 history: freshness is low but must not drag the headline.
    assert scores["freshness"]["value"] <= 40
    assert scores["quality"]["value"] >= 90
    assert explanation["headline"] == scores["quality"]["value"]
    codes = {r["code"] for r in scores["freshness"]["reasons"]}
    assert {"age_days", "historical_not_penalised"} <= codes


def test_scores_are_never_forced_to_100_on_dirty_data(env: Env) -> None:
    rows = ["Order ID,Order Date,Sales,Quantity,Customer ID"]
    for i in range(20):
        order_id = "" if i % 2 == 0 else f"A-{i}"
        date = "not-a-date" if i % 3 == 0 else f"2026-11-{(i % 27) + 1:02d}"
        sales = "abc" if i % 4 == 0 else str(10 + i)
        rows.append(f"{order_id},{date},{sales},{1 + i % 3},")
    dataset_id = env.upload(env.tenant_a, "dirty_sales.csv", "\n".join(rows).encode("utf-8"))
    env.make_legacy(env.tenant_a, dataset_id)
    with env.session_factory() as session:
        result = env.service(session).recompute(env.tenant_a, dataset_id, apply=True, as_of=AS_OF)
    assert result.new_score is not None and result.new_score < 100.0
    with env.session_factory() as session:
        payload = env.service(session).explain(env.tenant_a, dataset_id, as_of=AS_OF)
    quality = payload["explanation"]["scores"]["quality"]
    assert quality["value"] < 100.0
    assert any(r["code"] != "no_issue" for r in quality["reasons"])


def test_recompute_is_tenant_scoped(env: Env) -> None:
    dataset_a = env.upload(
        env.tenant_a, "Superstore-utf8.csv", (FIXTURES / "Superstore-utf8.csv").read_bytes()
    )
    env.make_legacy(env.tenant_a, dataset_a)
    with env.session_factory() as session:
        service = env.service(session)
        with pytest.raises(DatasetNotFoundError):
            service.recompute(env.tenant_b, dataset_a, apply=True, as_of=AS_OF)
        with pytest.raises(DatasetNotFoundError):
            service.explain(env.tenant_b, dataset_a)
        assert service.recompute_company(env.tenant_b, apply=True, as_of=AS_OF) == []
    assert env.stored_score(dataset_a) == pytest.approx(LEGACY_SCORE)


def test_unreadable_source_never_overwrites_stored_score(env: Env) -> None:
    dataset_id = env.upload(
        env.tenant_a, "Superstore-utf8.csv", (FIXTURES / "Superstore-utf8.csv").read_bytes()
    )
    env.make_legacy(env.tenant_a, dataset_id)
    raw_files = list((env.storage_root / str(env.tenant_a.company_id)).rglob("raw/*"))
    assert len(raw_files) == 1
    hidden = raw_files[0].with_name(raw_files[0].name + ".hidden")
    raw_files[0].rename(hidden)
    try:
        with env.session_factory() as session:
            result = env.service(session).recompute(
                env.tenant_a, dataset_id, apply=True, as_of=AS_OF
            )
        assert result.status == STATUS_SOURCE_UNAVAILABLE
        assert env.stored_score(dataset_id) == pytest.approx(LEGACY_SCORE)
    finally:
        hidden.rename(raw_files[0])


def test_freshness_refreshes_without_rewriting_headline(env: Env) -> None:
    dataset_id = env.upload(
        env.tenant_a, "delivery_jl.csv", (FIXTURES / "delivery_jl.csv").read_bytes()
    )
    with env.session_factory() as session:
        service = env.service(session)
        service.recompute(env.tenant_a, dataset_id, apply=True, as_of=AS_OF)
        recent = service.explain(env.tenant_a, dataset_id, as_of=AS_OF)["explanation"]
        later = service.explain(
            env.tenant_a, dataset_id, as_of=datetime(2027, 12, 12, tzinfo=timezone.utc)
        )["explanation"]
    assert recent["headline"] == later["headline"]
    assert later["scores"]["freshness"]["value"] < recent["scores"]["freshness"]["value"]
    assert later["historical"] is True


def test_script_requires_confirmation_and_refuses_production(
    env: Env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    dataset_id = env.upload(
        env.tenant_a, "Superstore-utf8.csv", (FIXTURES / "Superstore-utf8.csv").read_bytes()
    )
    env.make_legacy(env.tenant_a, dataset_id)
    common = ["--company-id", str(env.tenant_a.company_id)]
    kwargs = {
        "session_factory": env.session_factory,
        "ingestion_factory": env.ingestion,
    }

    monkeypatch.setenv("ENVIRONMENT", "sandbox")
    assert recompute_script.run([*common, "--apply"], **kwargs) == 2
    assert recompute_script.run([*common, "--apply", "--confirm-environment", "other"], **kwargs) == 2
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert (
        recompute_script.run([*common, "--apply", "--confirm-environment", "production"], **kwargs)
        == 2
    )
    assert env.stored_score(dataset_id) == pytest.approx(LEGACY_SCORE)

    monkeypatch.setenv("ENVIRONMENT", "sandbox")
    capsys.readouterr()
    assert recompute_script.run(common, **kwargs) == 0
    dry_report = json.loads(capsys.readouterr().out)
    assert dry_report["applied"] is False
    assert dry_report["companies"][0]["status_counts"] == {STATUS_WOULD_UPDATE: 1}
    assert env.stored_score(dataset_id) == pytest.approx(LEGACY_SCORE)

    assert (
        recompute_script.run(
            [*common, "--name-contains", "superstore", "--apply", "--confirm-environment", "sandbox"],
            **kwargs,
        )
        == 0
    )
    applied = json.loads(capsys.readouterr().out)
    assert applied["companies"][0]["status_counts"] == {STATUS_UPDATED: 1}
    assert env.stored_score(dataset_id) > 0.9

    assert recompute_script.run([*common, "--apply", "--confirm-environment", "sandbox"], **kwargs) == 0
    again = json.loads(capsys.readouterr().out)
    assert again["companies"][0]["status_counts"] == {STATUS_UNCHANGED: 1}


@pytest.fixture
def api(env: Env) -> Generator[tuple[TestClient, dict], None, None]:
    app = create_application()
    current = {"tenant": env.tenant_a, "manage": True}

    def override_db() -> Generator[Session, None, None]:
        with env.session_factory() as session:
            yield session

    def override_ingestion() -> Generator[CompanyDatasetIngestionService, None, None]:
        with env.session_factory() as session:
            yield env.ingestion(session)

    def manage_guard():
        if not current["manage"]:
            from fastapi import HTTPException

            raise HTTPException(status_code=403, detail="Permission insuffisante")
        return object()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_tenant_context] = lambda: current["tenant"]
    app.dependency_overrides[require_dataset_read] = lambda: object()
    app.dependency_overrides[require_dataset_manage] = manage_guard
    app.dependency_overrides[get_company_dataset_ingestion_service] = override_ingestion
    with TestClient(app) as client:
        yield client, current


def test_api_explains_four_scores_and_recomputes(env: Env, api) -> None:
    client, current = api
    dataset_id = env.upload(
        env.tenant_a, "Superstore-utf8.csv", (FIXTURES / "Superstore-utf8.csv").read_bytes()
    )
    env.make_legacy(env.tenant_a, dataset_id)

    stale = client.get(f"/api/v1/datasets/{dataset_id}/quality")
    assert stale.status_code == 200
    body = stale.json()
    assert body["stored_score"] == pytest.approx(20.0)
    assert body["recompute_recommended"] is True
    assert set(body["explanation"]["scores"]) == {
        "quality",
        "completeness",
        "coverage",
        "freshness",
    }

    current["manage"] = False
    assert client.post(f"/api/v1/datasets/{dataset_id}/quality/recompute").status_code == 403
    assert env.stored_score(dataset_id) == pytest.approx(LEGACY_SCORE)
    current["manage"] = True

    dry = client.post(f"/api/v1/datasets/{dataset_id}/quality/recompute?dry_run=true")
    assert dry.status_code == 200 and dry.json()["status"] == STATUS_WOULD_UPDATE
    assert env.stored_score(dataset_id) == pytest.approx(LEGACY_SCORE)

    done = client.post(f"/api/v1/datasets/{dataset_id}/quality/recompute")
    assert done.status_code == 200 and done.json()["status"] == STATUS_UPDATED

    fresh = client.get(f"/api/v1/datasets/{dataset_id}/quality").json()
    assert fresh["source"] == "persisted"
    assert fresh["recompute_recommended"] is False
    assert fresh["stored_score"] > 90

    company = client.post("/api/v1/datasets/quality/recompute")
    assert company.status_code == 200
    assert company.json()["results"][0]["status"] == STATUS_UNCHANGED

    current["tenant"] = env.tenant_b
    assert client.get(f"/api/v1/datasets/{dataset_id}/quality").status_code == 404
    assert client.post(f"/api/v1/datasets/{dataset_id}/quality/recompute").status_code == 404
