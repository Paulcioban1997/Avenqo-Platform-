"""PMC Mission Control metrics: real MRR/ARR history, availability, incidents, stats.

Platform scope only. Every payload is an aggregate over allowlisted SaaS
metadata; there is no company_id parameter and no tenant business content.
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from backend.app.config.settings import Settings, get_settings
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, require_platform_admin
from backend.app.services.platform_health_monitor import build_availability, build_incidents
from backend.app.services.platform_metrics_stats import build_metrics_stats
from backend.app.services.platform_mrr_history import DEFAULT_MONTHS, MAX_MONTHS, build_mrr_history

router = APIRouter(prefix="/platform/metrics", tags=["platform-metrics"])


def _headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Platform-Data-Scope"] = "saas-metadata-only"


@router.get("/mrr-history")
def mrr_history(
    response: Response,
    months: int = Query(default=DEFAULT_MONTHS, ge=1, le=MAX_MONTHS),
    _identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    _headers(response)
    return build_mrr_history(db, months=months)


@router.get("/availability")
def availability(
    response: Response,
    days: int = Query(default=30, ge=1, le=90),
    _identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    _headers(response)
    return build_availability(
        db, days=days, probe_interval_seconds=settings.platform_health_probe_interval_seconds,
    )


@router.get("/incidents")
def incidents(
    response: Response,
    days: int = Query(default=90, ge=1, le=400),
    status: Literal["all", "open", "resolved"] = Query(default="all"),
    limit: int = Query(default=100, ge=1, le=500),
    _identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    _headers(response)
    return build_incidents(db, days=days, status=status, limit=limit)


@router.get("/stats")
def stats(
    response: Response,
    view: Literal["commercial", "test", "consolidated"] = Query(default="commercial"),
    _identity: CurrentIdentity = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    _headers(response)
    return build_metrics_stats(db, view=view)
