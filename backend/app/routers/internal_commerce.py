"""Protected infrastructure trigger for periodic commerce reconciliation."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query

from backend.app.dependencies.commerce import get_commerce_sync_runner
from backend.app.dependencies.internal import require_internal_service_token
from backend.app.services.commerce_sync_runner import CommerceSyncRunner

logger = logging.getLogger(__name__)

router = APIRouter(tags=["internal-commerce"])


@router.post("/commerce/reconcile", dependencies=[Depends(require_internal_service_token)])
async def reconcile_commerce_connections(
    dry_run: bool = Query(default=False, description="List what would run; reserve and synchronize nothing."),
    runner: CommerceSyncRunner = Depends(get_commerce_sync_runner),
) -> dict[str, int | str | bool]:
    report = await runner.reconcile_report(dry_run=dry_run)
    logger.info(
        "Commerce reconciliation scheduler trigger completed status=%s dry_run=%s companies=%s "
        "candidates=%s claimed=%s skipped=%s failed=%s dead_lettered=%s",
        report.status,
        report.dry_run,
        report.companies,
        report.candidates,
        report.claimed,
        report.skipped,
        report.failed,
        report.dead_lettered,
    )
    return report.as_payload()
