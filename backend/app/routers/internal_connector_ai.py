"""Protected infrastructure trigger for connector AI evaluations."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from sqlalchemy.orm import sessionmaker

from backend.app.config.settings import get_settings
from backend.app.database.session import get_session_factory
from backend.app.dependencies.internal import require_internal_service_token
from backend.app.dependencies.training import get_training_dispatcher
from backend.app.services.connector_ai_evaluation_service import (
    ConnectorAIEvaluationService,
)
from backend.app.services.training_dispatcher import TrainingDispatcher

logger = logging.getLogger(__name__)

router = APIRouter(tags=["internal-connector-ai"])


@router.post("/connector-ai/evaluate", dependencies=[Depends(require_internal_service_token)])
def evaluate_connector_changes(
    session_factory: sessionmaker = Depends(get_session_factory),
    dispatcher: TrainingDispatcher = Depends(get_training_dispatcher),
) -> dict[str, int | str]:
    settings = get_settings()
    if not settings.connector_ai_scheduler_enabled:
        logger.warning("Connector AI scheduler trigger skipped: kill switch CONNECTOR_AI_SCHEDULER_ENABLED=false")
        return {"claimed": 0, "status": "disabled"}
    processed = ConnectorAIEvaluationService(
        session_factory,
        dispatcher,
        lease_seconds=settings.connector_ai_evaluation_lease_seconds,
        batch_size=settings.connector_ai_evaluation_batch_size,
        max_attempts=settings.connector_ai_evaluation_max_attempts,
        backoff_seconds=settings.connector_ai_evaluation_backoff_seconds,
    ).run_due()
    logger.info("Connector AI scheduler trigger completed claimed=%s", processed)
    return {"claimed": processed, "status": "ok"}
