from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import pytest

from backend.app.models import (
    Base,
    Company,
    CompanyStatus,
    ConnectorDatasetEvaluation,
    Dataset,
    DatasetEvaluationStatus,
    DatasetStatus,
    DatasetVersion,
    DatasetVersionStatus,
)
from backend.app.services.commerce_sync_service import CommerceSyncService
from backend.app.services.connector_ai_evaluation_service import ConnectorAIEvaluationService
from shared.ai_engine.contracts import TenantContext


class _Dispatcher:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def evaluate_connector_dataset(self, tenant, dataset_id, generation, connection_id):
        self.calls.append((tenant.company_id, connection_id, dataset_id, generation))
        return {
            "decision": "no_action",
            "reason": "policy_threshold_not_met",
            "drift": {"forecast": {"severity": "none"}},
            "ai_job_ids": [],
        }


class _MissingArtifactDispatcher(_Dispatcher):
    def evaluate_connector_dataset(self, tenant, dataset_id, generation, connection_id):
        self.calls.append((tenant.company_id, connection_id, dataset_id, generation))
        raise FileNotFoundError("source artifact missing")


class _TransientFailureDispatcher(_Dispatcher):
    def evaluate_connector_dataset(self, tenant, dataset_id, generation, connection_id):
        self.calls.append((tenant.company_id, connection_id, dataset_id, generation))
        raise RuntimeError("temporary evaluation failure")


def _session_factory():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _seed_companies(factory, *company_ids) -> None:
    with factory() as session:
        for company_id in company_ids:
            session.add(
                Company(
                    id=company_id,
                    name=f"Company {company_id.hex[:6]}",
                    slug=f"company-{company_id.hex[:12]}",
                    email=f"{company_id.hex[:8]}@example.test",
                    country="Canada",
                    timezone="America/Toronto",
                    industry="Retail",
                    subscription_plan="professional",
                    ai_analysis_mode="proactive",
                )
            )
        session.commit()


def _evaluation(*, company_id, connection_id, dataset_id, generation, status=DatasetEvaluationStatus.PENDING, lease_expires_at=None):
    return ConnectorDatasetEvaluation(
        company_id=company_id,
        connection_id=connection_id,
        dataset_id=dataset_id,
        dataset_generation=generation,
        changed_records=1,
        status=status,
        due_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        lease_token=uuid4() if status == DatasetEvaluationStatus.CLAIMED else None,
        lease_expires_at=lease_expires_at,
    )


def test_due_evaluations_coalesce_per_source_and_keep_tenants_isolated() -> None:
    factory = _session_factory()
    dispatcher = _Dispatcher()
    company_a, company_b = uuid4(), uuid4()
    _seed_companies(factory, company_a, company_b)
    connection_a, connection_b = uuid4(), uuid4()
    dataset_a, dataset_b = uuid4(), uuid4()
    with factory() as session:
        session.add_all(
            [
                _evaluation(company_id=company_a, connection_id=connection_a, dataset_id=dataset_a, generation=1),
                _evaluation(company_id=company_a, connection_id=connection_a, dataset_id=dataset_a, generation=2),
                _evaluation(company_id=company_b, connection_id=connection_b, dataset_id=dataset_b, generation=1),
            ]
        )
        session.commit()

    processed = ConnectorAIEvaluationService(factory, dispatcher).run_due()

    assert processed == 2
    assert {(call[0], call[1], call[3]) for call in dispatcher.calls} == {
        (company_a, connection_a, 2),
        (company_b, connection_b, 1),
    }
    with factory() as session:
        rows = session.scalars(
            select(ConnectorDatasetEvaluation).order_by(
                ConnectorDatasetEvaluation.company_id,
                ConnectorDatasetEvaluation.dataset_generation,
            )
        ).all()
    assert sum(row.status == DatasetEvaluationStatus.COMPLETED for row in rows) == 2
    assert sum(row.status == DatasetEvaluationStatus.COALESCED for row in rows) == 1


def test_expired_lease_is_retried_but_active_lease_is_not_reclaimed() -> None:
    factory = _session_factory()
    dispatcher = _Dispatcher()
    company_id = uuid4()
    _seed_companies(factory, company_id)
    with factory() as session:
        session.add_all(
            [
                _evaluation(
                    company_id=company_id,
                    connection_id=uuid4(),
                    dataset_id=uuid4(),
                    generation=1,
                    status=DatasetEvaluationStatus.CLAIMED,
                    lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
                ),
                _evaluation(
                    company_id=company_id,
                    connection_id=uuid4(),
                    dataset_id=uuid4(),
                    generation=1,
                    status=DatasetEvaluationStatus.CLAIMED,
                    lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
                ),
            ]
        )
        session.commit()

    service = ConnectorAIEvaluationService(factory, dispatcher)
    assert service.run_due() == 1
    assert len(dispatcher.calls) == 1
    assert service.run_due() == 0


def test_missing_source_artifact_is_blocked_once_and_not_reclaimed() -> None:
    factory = _session_factory()
    dispatcher = _MissingArtifactDispatcher()
    company_id, connection_id, dataset_id = uuid4(), uuid4(), uuid4()
    _seed_companies(factory, company_id)
    with factory() as session:
        session.add(_evaluation(
            company_id=company_id,
            connection_id=connection_id,
            dataset_id=dataset_id,
            generation=2,
        ))
        session.commit()

    service = ConnectorAIEvaluationService(factory, dispatcher)
    assert service.run_due() == 1
    assert service.run_due() == 0
    assert len(dispatcher.calls) == 1
    with factory() as session:
        evaluation = session.scalar(select(ConnectorDatasetEvaluation))
        assert evaluation.status == DatasetEvaluationStatus.FAILED
        assert evaluation.decision == "blocked"
        assert evaluation.reason == "source_artifact_missing"
        assert evaluation.attempt_count == 1


def test_transient_evaluation_error_remains_retryable() -> None:
    factory = _session_factory()
    dispatcher = _TransientFailureDispatcher()
    company_id, connection_id, dataset_id = uuid4(), uuid4(), uuid4()
    _seed_companies(factory, company_id)
    with factory() as session:
        session.add(_evaluation(
            company_id=company_id,
            connection_id=connection_id,
            dataset_id=dataset_id,
            generation=1,
        ))
        session.commit()

    service = ConnectorAIEvaluationService(factory, dispatcher)
    assert service.run_due() == 1
    assert service.run_due() == 0
    with factory() as session:
        evaluation = session.scalar(select(ConnectorDatasetEvaluation))
        assert evaluation.status == DatasetEvaluationStatus.FAILED
        assert evaluation.decision == "retry"
        assert evaluation.reason == "evaluation_failed"
        assert evaluation.attempt_count == 1


@pytest.mark.parametrize("provider", ["shopify", "woocommerce"])
def test_connector_snapshot_queues_one_evaluation_per_generation(provider) -> None:
    factory = _session_factory()
    company_id, connection_id = uuid4(), uuid4()
    with factory() as session:
        dataset = Dataset(
            company_id=company_id,
            name=f"{provider}-retail.csv",
            type="csv",
            source="snapshot.csv",
            rows_count=1,
            columns_count=1,
            status=DatasetStatus.READY,
        )
        session.add(dataset)
        session.flush()
        session.add(
            DatasetVersion(
                dataset_id=dataset.id,
                version_number=2,
                name=dataset.name,
                status=DatasetVersionStatus.READY,
                is_current=True,
            )
        )
        session.commit()

        ingestion = type(
            "Ingestion",
            (),
            {"upload": lambda self, *args: dataset, "delete_if_exists": lambda *args: None},
        )()
        service = CommerceSyncService(
            session,
            None,
            None,
            ingestion,
            evaluation_debounce_seconds=60,
        )
        service.build_retail_snapshot = lambda *args: b"amount\n1\n"
        connection = type("Connection", (), {"id": connection_id, "provider": provider})()
        tenant = TenantContext(company_id=company_id)

        service._materialize_retail_snapshot(tenant, connection, changed_records=3)
        service._materialize_retail_snapshot(tenant, connection, changed_records=3)

        evaluations = session.scalars(select(ConnectorDatasetEvaluation)).all()
        assert len(evaluations) == 1
        assert evaluations[0].dataset_generation == 2
        assert evaluations[0].changed_records == 3
        assert evaluations[0].connection_id == connection_id


class _ForbiddenDispatcher:
    """Any call means a model/drift evaluation was started: forbidden when nothing is eligible."""

    def evaluate_connector_dataset(self, *args, **kwargs):
        raise AssertionError("no evaluation (model/AI work) may start when nothing is eligible")

    def __getattr__(self, name):
        raise AssertionError(f"dispatcher.{name} must not be touched when nothing is eligible")


def test_classic_company_is_not_evaluated_automatically() -> None:
    factory = _session_factory()
    company_id = uuid4()
    _seed_companies(factory, company_id)
    with factory() as session:
        session.get(Company, company_id).ai_analysis_mode = "classic"
        session.add(_evaluation(company_id=company_id, connection_id=uuid4(), dataset_id=uuid4(), generation=1))
        session.commit()

    assert ConnectorAIEvaluationService(factory, _ForbiddenDispatcher()).run_due() == 0
    with factory() as session:
        evaluation = session.scalar(select(ConnectorDatasetEvaluation))
        assert evaluation is not None
        assert evaluation.status == DatasetEvaluationStatus.PENDING


def test_on_demand_company_runs_only_when_explicitly_requested() -> None:
    factory = _session_factory()
    dispatcher = _Dispatcher()
    company_id = uuid4()
    _seed_companies(factory, company_id)
    with factory() as session:
        session.get(Company, company_id).ai_analysis_mode = "on_demand"
        session.add(_evaluation(company_id=company_id, connection_id=uuid4(), dataset_id=uuid4(), generation=1))
        session.commit()

    service = ConnectorAIEvaluationService(factory, dispatcher)
    assert service.run_due() == 0
    assert dispatcher.calls == []
    assert service.run_due_for_company(company_id) == 1
    assert len(dispatcher.calls) == 1


def test_no_company_and_no_work_means_zero_claims_and_no_ai_call() -> None:
    factory = _session_factory()

    assert ConnectorAIEvaluationService(factory, _ForbiddenDispatcher()).run_due() == 0

    _seed_companies(factory, uuid4())
    assert ConnectorAIEvaluationService(factory, _ForbiddenDispatcher()).run_due() == 0


def test_nothing_eligible_never_reaches_the_dispatcher_and_changes_no_row() -> None:
    factory = _session_factory()
    active, suspended = uuid4(), uuid4()
    _seed_companies(factory, active, suspended)
    with factory() as session:
        session.get(Company, suspended).status = CompanyStatus.SUSPENDED
        future = _evaluation(company_id=active, connection_id=uuid4(), dataset_id=uuid4(), generation=1)
        future.due_at = datetime.now(timezone.utc) + timedelta(hours=1)
        live_lease = _evaluation(
            company_id=active,
            connection_id=uuid4(),
            dataset_id=uuid4(),
            generation=1,
            status=DatasetEvaluationStatus.CLAIMED,
            lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
        parked = _evaluation(
            company_id=active,
            connection_id=uuid4(),
            dataset_id=uuid4(),
            generation=1,
            status=DatasetEvaluationStatus.FAILED,
        )
        parked.decision = "dead_letter"
        done = _evaluation(
            company_id=active,
            connection_id=uuid4(),
            dataset_id=uuid4(),
            generation=1,
            status=DatasetEvaluationStatus.COMPLETED,
        )
        inactive_company = _evaluation(company_id=suspended, connection_id=uuid4(), dataset_id=uuid4(), generation=1)
        session.add_all([future, live_lease, parked, done, inactive_company])
        session.commit()
        before = {row.id: (row.status, row.attempt_count, row.decision) for row in session.scalars(select(ConnectorDatasetEvaluation))}

    assert ConnectorAIEvaluationService(factory, _ForbiddenDispatcher()).run_due() == 0

    with factory() as session:
        after = {row.id: (row.status, row.attempt_count, row.decision) for row in session.scalars(select(ConnectorDatasetEvaluation))}
    assert after == before


def test_route_answers_200_claimed_zero_and_builds_no_model_work_when_nothing_is_due(monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.database.session import get_session_factory
    from backend.app.dependencies import internal
    from backend.app.dependencies.training import get_training_dispatcher
    from backend.app.routers import internal_connector_ai

    settings = SimpleNamespace(
        connector_ai_scheduler_token="expected",
        connector_ai_scheduler_enabled=True,
        connector_ai_evaluation_lease_seconds=60,
        connector_ai_evaluation_batch_size=5,
        connector_ai_evaluation_max_attempts=3,
        connector_ai_evaluation_backoff_seconds=10,
    )
    monkeypatch.setattr(internal, "get_settings", lambda: settings)
    monkeypatch.setattr(internal_connector_ai, "get_settings", lambda: settings)
    from sqlalchemy.pool import StaticPool

    engine = create_engine(
        "sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    _seed_companies(factory, uuid4(), uuid4())
    app = FastAPI()
    app.include_router(internal_connector_ai.router, prefix="/internal")
    app.dependency_overrides[get_session_factory] = lambda: factory
    app.dependency_overrides[get_training_dispatcher] = lambda: _ForbiddenDispatcher()

    with TestClient(app) as client:
        unauthorized = client.post("/internal/connector-ai/evaluate")
        response = client.post("/internal/connector-ai/evaluate", headers={"X-Avenqo-Scheduler-Token": "expected"})

    assert unauthorized.status_code == 401
    assert response.status_code == 200
    assert response.json() == {"claimed": 0, "status": "ok"}
