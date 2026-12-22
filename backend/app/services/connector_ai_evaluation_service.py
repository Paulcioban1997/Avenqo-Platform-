"""Durable connector-generation evaluation with database leases."""

from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import inspect, or_, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.models import (
    Company,
    CompanyStatus,
    ConnectorDatasetEvaluation,
    DatasetEvaluationStatus,
)
from backend.app.services.tenant_rls import apply_tenant_rls
from backend.app.services.training_dispatcher import TrainingDispatcher
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)


_BACKOFF_CAP_SECONDS = 6 * 3600
DEAD_LETTER_DECISION = "dead_letter"
_PARKED_DECISIONS = ("blocked", DEAD_LETTER_DECISION)


def retry_delay_seconds(base_seconds: int, attempt_count: int) -> int:
    """Exponential backoff: base, 2x base, 4x base... capped at 6 hours."""

    exponent = max(attempt_count - 1, 0)
    return min(base_seconds * (2 ** min(exponent, 16)), _BACKOFF_CAP_SECONDS)


class ConnectorAIEvaluationService:
    """Claim and run due evaluations, one tenant at a time.

    ``connector_dataset_evaluations`` is FORCE RLS (``company_id = avenqo_tenant_id()``) and the API
    role has no BYPASSRLS: a session without tenant context sees no row. Companies are therefore
    enumerated from ``companies`` (ids only, not tenant scoped), then every company is claimed,
    processed and finished inside its own tenant-bound transaction. No cross-company query exists.
    """

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        dispatcher: TrainingDispatcher,
        *,
        lease_seconds: int = 900,
        batch_size: int = 20,
        max_attempts: int = 5,
        backoff_seconds: int = 300,
    ) -> None:
        self._session_factory = session_factory
        self._dispatcher = dispatcher
        self._lease_seconds = lease_seconds
        self._batch_size = batch_size
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds

    def run_due(self) -> int:
        claims = self._claim_due()
        for company_id, evaluation_id, lease_token in claims:
            self._process(company_id, evaluation_id, lease_token)
        return len(claims)

    def run_due_for_company(self, company_id: UUID) -> int:
        """Run due evaluations for one tenant after an explicit owner request."""
        claims = self._claim_company(company_id, self._batch_size)
        for claimed_company_id, evaluation_id, lease_token in claims:
            self._process(claimed_company_id, evaluation_id, lease_token)
        return len(claims)

    def _company_ids(self) -> list[UUID]:
        session = self._session_factory()
        try:
            columns = {column["name"] for column in inspect(session.get_bind()).get_columns("companies")}
            query = select(Company.id).where(Company.status == CompanyStatus.ACTIVE)
            # Rolling-upgrade compatibility: pre-0118 schemas lack ai_analysis_mode.
            if "ai_analysis_mode" in columns:
                query = query.where(Company.ai_analysis_mode == "proactive")
            ids = list(session.scalars(query).all())
        finally:
            session.close()
        # Fair share between tenants across runs when the batch is smaller than the backlog.
        random.shuffle(ids)
        return ids

    def _claim_due(self) -> list[tuple[UUID, UUID, UUID]]:
        claims: list[tuple[UUID, UUID, UUID]] = []
        for company_id in self._company_ids():
            remaining = self._batch_size - len(claims)
            if remaining <= 0:
                break
            claims.extend(self._claim_company(company_id, remaining))
        return claims

    def _claim_company(self, company_id: UUID, budget: int) -> list[tuple[UUID, UUID, UUID]]:
        now = datetime.now(timezone.utc)
        session = self._session_factory()
        try:
            apply_tenant_rls(session, company_id)
            candidates = session.scalars(
                select(ConnectorDatasetEvaluation)
                .where(
                    ConnectorDatasetEvaluation.company_id == company_id,
                    ConnectorDatasetEvaluation.due_at <= now,
                    or_(
                        ConnectorDatasetEvaluation.status == DatasetEvaluationStatus.PENDING,
                        (
                            (ConnectorDatasetEvaluation.status == DatasetEvaluationStatus.FAILED)
                            & (
                                ConnectorDatasetEvaluation.decision.is_(None)
                                | ConnectorDatasetEvaluation.decision.notin_(_PARKED_DECISIONS)
                            )
                        ),
                        (
                            (ConnectorDatasetEvaluation.status == DatasetEvaluationStatus.CLAIMED)
                            & (ConnectorDatasetEvaluation.lease_expires_at < now)
                        ),
                    ),
                )
                .order_by(
                    ConnectorDatasetEvaluation.connection_id,
                    ConnectorDatasetEvaluation.dataset_id,
                    ConnectorDatasetEvaluation.dataset_generation.desc(),
                )
                .with_for_update(skip_locked=True)
            ).all()
            claims: list[tuple[UUID, UUID, UUID]] = []
            seen: set[tuple[UUID, UUID]] = set()
            for evaluation in candidates:
                key = (evaluation.connection_id, evaluation.dataset_id)
                if key in seen:
                    evaluation.status = DatasetEvaluationStatus.COALESCED
                    evaluation.evaluated_at = now
                    evaluation.decision = "coalesced"
                    evaluation.reason = "newer_generation_pending"
                    continue
                if evaluation.attempt_count >= self._max_attempts:
                    seen.add(key)
                    evaluation.status = DatasetEvaluationStatus.FAILED
                    evaluation.decision = DEAD_LETTER_DECISION
                    evaluation.reason = "max_attempts_exceeded"
                    evaluation.evaluated_at = now
                    evaluation.lease_token = None
                    evaluation.lease_expires_at = None
                    logger.error(
                        "Connector AI evaluation parked as dead_letter company=%s evaluation=%s attempts=%s",
                        company_id,
                        evaluation.id,
                        evaluation.attempt_count,
                    )
                    continue
                if len(claims) >= budget:
                    continue
                seen.add(key)
                token = uuid4()
                evaluation.status = DatasetEvaluationStatus.CLAIMED
                evaluation.lease_token = token
                evaluation.lease_expires_at = now + timedelta(seconds=self._lease_seconds)
                evaluation.attempt_count += 1
                claims.append((company_id, evaluation.id, token))
            session.commit()
            return claims
        finally:
            session.close()

    def _process(self, company_id: UUID, evaluation_id: UUID, lease_token: UUID) -> None:
        session = self._session_factory()
        try:
            apply_tenant_rls(session, company_id)
            evaluation = session.scalar(
                select(ConnectorDatasetEvaluation).where(
                    ConnectorDatasetEvaluation.id == evaluation_id,
                    ConnectorDatasetEvaluation.company_id == company_id,
                    ConnectorDatasetEvaluation.status == DatasetEvaluationStatus.CLAIMED,
                    ConnectorDatasetEvaluation.lease_token == lease_token,
                )
            )
            if evaluation is None:
                return
            connection_id = evaluation.connection_id
            dataset_id = evaluation.dataset_id
            generation = evaluation.dataset_generation
        finally:
            session.close()

        try:
            result = self._dispatcher.evaluate_connector_dataset(
                TenantContext(company_id=company_id),
                dataset_id,
                generation,
                connection_id,
            )
        except FileNotFoundError:
            logger.error("Connector AI evaluation blocked reason=source_artifact_missing")
            self._finish(
                company_id,
                evaluation_id,
                lease_token,
                status=DatasetEvaluationStatus.FAILED,
                decision="blocked",
                reason="source_artifact_missing",
                retry=False,
            )
            return
        except Exception:
            logger.exception(
                "Connector AI evaluation failed company=%s connection=%s dataset=%s generation=%s",
                company_id,
                connection_id,
                dataset_id,
                generation,
            )
            self._finish(
                company_id,
                evaluation_id,
                lease_token,
                status=DatasetEvaluationStatus.FAILED,
                decision="retry",
                reason="evaluation_failed",
                retry=True,
            )
            return

        self._finish(
            company_id,
            evaluation_id,
            lease_token,
            status=DatasetEvaluationStatus.COMPLETED,
            decision=str(result["decision"]),
            reason=str(result["reason"]),
            drift_metrics=dict(result["drift"]),
            ai_job_ids=list(result["ai_job_ids"]),
        )

    def _finish(
        self,
        company_id: UUID,
        evaluation_id: UUID,
        lease_token: UUID,
        *,
        status: DatasetEvaluationStatus,
        decision: str,
        reason: str,
        drift_metrics: dict | None = None,
        ai_job_ids: list | None = None,
        retry: bool = False,
    ) -> None:
        now = datetime.now(timezone.utc)
        session = self._session_factory()
        try:
            apply_tenant_rls(session, company_id)
            evaluation = session.scalar(
                select(ConnectorDatasetEvaluation)
                .where(
                    ConnectorDatasetEvaluation.id == evaluation_id,
                    ConnectorDatasetEvaluation.company_id == company_id,
                    ConnectorDatasetEvaluation.lease_token == lease_token,
                )
                .with_for_update()
            )
            if evaluation is None:
                return
            due_at = now
            if retry:
                if evaluation.attempt_count >= self._max_attempts:
                    decision = DEAD_LETTER_DECISION
                    reason = "max_attempts_exceeded"
                    logger.error(
                        "Connector AI evaluation parked as dead_letter company=%s evaluation=%s attempts=%s",
                        company_id,
                        evaluation_id,
                        evaluation.attempt_count,
                    )
                else:
                    due_at = now + timedelta(
                        seconds=retry_delay_seconds(self._backoff_seconds, evaluation.attempt_count)
                    )
            evaluation.status = status
            evaluation.evaluated_at = now
            evaluation.decision = decision
            evaluation.reason = reason
            evaluation.drift_metrics = drift_metrics
            evaluation.ai_job_ids = ai_job_ids
            evaluation.lease_token = None
            evaluation.lease_expires_at = None
            evaluation.due_at = due_at
            session.commit()
        finally:
            session.close()
