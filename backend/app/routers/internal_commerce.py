"""Protected infrastructure trigger for periodic commerce reconciliation."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from backend.app.dependencies.commerce import get_commerce_sync_runner
from backend.app.dependencies.internal import require_internal_service_token
from backend.app.services.commerce_sync_runner import CommerceSyncRunner

logger = logging.getLogger(__name__)

router = APIRouter(tags=["internal-commerce"])


@router.post("/commerce/reconcile", dependencies=[Depends(require_internal_service_token)])
async def reconcile_commerce_connections(
    runner: CommerceSyncRunner = Depends(get_commerce_sync_runner),
) -> dict[str, int]:
    claimed = await runner.reconcile_active()
    logger.info("Commerce reconciliation scheduler trigger completed claimed=%s", claimed)
    return {"claimed": claimed}
