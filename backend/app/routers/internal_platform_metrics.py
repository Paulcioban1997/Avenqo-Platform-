"""Protected infrastructure triggers that record PMC health probes and snapshots."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.config.settings import Settings, get_settings
from backend.app.database import get_db
from backend.app.dependencies.internal import require_internal_service_token
from backend.app.services.platform_health_monitor import record_internal_probes
from backend.app.services.platform_mrr_history import record_mrr_snapshots
from backend.app.services.tenant_rls import apply_platform_rls

logger = logging.getLogger(__name__)

router = APIRouter(tags=["internal-platform-metrics"], dependencies=[Depends(require_internal_service_token)])


class ExternalApiProbe(BaseModel):
    ok: bool
    latency_ms: int | None = Field(default=None, ge=0, le=600_000)
    http_status: int | None = Field(default=None, ge=100, le=599)
    error_code: str | None = Field(default=None, max_length=64)


class HealthProbeRequest(BaseModel):
    external_api: ExternalApiProbe | None = None
    run_snapshots: bool = False


@router.post("/platform/health-probe")
def record_health_probe(
    body: HealthProbeRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    body = body or HealthProbeRequest()
    result: dict[str, Any] = record_internal_probes(
        db,
        settings,
        source="external_cron" if body.external_api else "api_internal",
        external_api=body.external_api.model_dump() if body.external_api else None,
    )
    if body.run_snapshots:
        apply_platform_rls(db)
        result["snapshots"] = record_mrr_snapshots(db)
    logger.info(
        "Platform health probe recorded recorded=%s opened=%s resolved=%s purged=%s",
        result["recorded"], result["incidents_opened"], result["incidents_resolved"], result["purged"],
    )
    return result
