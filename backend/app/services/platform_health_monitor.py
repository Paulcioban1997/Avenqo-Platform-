"""Persisted health probes, derived incidents and availability aggregates (PMC).

Only components that are really measured get probes. ``api`` is measured from
outside by the Railway health cron (an HTTP GET of ``/api/v1/health``);
``database`` and ``artifact_storage`` are measured by the API process itself.
AI providers, voice and Stripe are never measured here: they are reported as
``not_evaluated``. Nothing is back-filled and a gap (no probe) is never counted
as uptime: uptime percentages divide by probes actually recorded.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config.settings import Settings
from backend.app.models import PlatformHealthProbe, PlatformIncident
from backend.app.services.artifact_storage_health import artifact_storage_health
from backend.app.services.tenant_rls import apply_platform_rls

logger = logging.getLogger("avenqo.platform.health")

MEASURED_COMPONENTS: dict[str, dict[str, str]] = {
    "api": {
        "label_fr": "API Avenqo",
        "label_en": "Avenqo API",
        "measurement": "external_http_probe",
    },
    "database": {
        "label_fr": "Base de données",
        "label_en": "Database",
        "measurement": "select_1_roundtrip",
    },
    "artifact_storage": {
        "label_fr": "Stockage des artefacts",
        "label_en": "Artifact storage",
        "measurement": "write_read_probe",
    },
}
NOT_EVALUATED_COMPONENTS: dict[str, dict[str, str]] = {
    "ai_providers": {"label_fr": "Fournisseurs IA", "label_en": "AI providers"},
    "voice": {"label_fr": "Voix et téléphonie", "label_en": "Voice and telephony"},
    "stripe": {"label_fr": "Stripe", "label_en": "Stripe"},
}
STATUSES = ("ok", "degraded", "down")
SOURCES = frozenset({"external_cron", "api_internal", "in_process"})
DEGRADED_LATENCY_MS = {"api": 3000, "database": 1500, "artifact_storage": 3000}
RESOLVE_AFTER_CONSECUTIVE_OK = 2
_ERROR_CODE = re.compile(r"^[a-z0-9_]{1,64}$")


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def safe_error_code(value: object) -> str | None:
    """Short machine code only: never an exception message, URL or stack trace."""

    if isinstance(value, str) and _ERROR_CODE.fullmatch(value):
        return value
    return None if value is None else "unknown_error"


def classify(component: str, ok: bool, latency_ms: int | None) -> str:
    if not ok:
        return "down"
    limit = DEGRADED_LATENCY_MS.get(component)
    if limit is not None and latency_ms is not None and latency_ms >= limit:
        return "degraded"
    return "ok"


def measure_database(db: Session) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        return {"component": "database", "status": "down", "latency_ms": None, "error_code": "db_unreachable"}
    latency = int((time.perf_counter() - started) * 1000)
    return {
        "component": "database",
        "status": classify("database", True, latency),
        "latency_ms": latency,
        "error_code": "slow_response" if classify("database", True, latency) == "degraded" else None,
    }


def measure_artifact_storage(settings: Settings) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        result = artifact_storage_health.check(Path(settings.artifact_root))
        ok = result.status == "ok"
        code = None if ok else "storage_not_writable" if result.readable else "storage_not_readable"
    except Exception:
        ok, code = False, "storage_probe_error"
    latency = int((time.perf_counter() - started) * 1000)
    status = classify("artifact_storage", ok, latency)
    return {
        "component": "artifact_storage",
        "status": status,
        "latency_ms": latency,
        "error_code": code or ("slow_response" if status == "degraded" else None),
    }


def external_api_result(report: dict[str, Any] | None) -> dict[str, Any] | None:
    """Validate the external probe reported by the health cron (the only source of ``api``)."""

    if not isinstance(report, dict) or not isinstance(report.get("ok"), bool):
        return None
    latency = report.get("latency_ms")
    latency_ms = int(latency) if isinstance(latency, (int, float)) and 0 <= latency < 600_000 else None
    ok = bool(report["ok"])
    status = classify("api", ok, latency_ms)
    code = safe_error_code(report.get("error_code"))
    http_status = report.get("http_status")
    if not ok and code is None:
        code = f"http_{int(http_status)}" if isinstance(http_status, int) and 100 <= http_status <= 599 else "probe_failed"
    return {
        "component": "api",
        "status": status,
        "latency_ms": latency_ms,
        "error_code": code or ("slow_response" if status == "degraded" else None),
    }


def _apply_incident(db: Session, probe: PlatformHealthProbe) -> str | None:
    """Open, extend or resolve the incident of one component. Returns the transition."""

    incident = db.scalar(
        select(PlatformIncident)
        .where(PlatformIncident.component == probe.component, PlatformIncident.status == "open")
        .order_by(PlatformIncident.started_at.desc())
        .limit(1)
    )
    when = _utc(probe.probed_at) or datetime.now(timezone.utc)
    if probe.status != "ok":
        severity = "major" if probe.status == "down" else "minor"
        if incident is None:
            db.add(PlatformIncident(
                id=uuid4(),
                component=probe.component,
                severity=severity,
                status="open",
                started_at=when,
                last_failure_at=when,
                failed_probes=1,
                consecutive_ok=0,
                last_error_code=probe.error_code,
                derived_from="failed_probes",
            ))
            return "opened"
        incident.failed_probes += 1
        incident.consecutive_ok = 0
        incident.last_failure_at = when
        incident.last_error_code = probe.error_code
        if severity == "major":
            incident.severity = "major"
        return None
    if incident is None:
        return None
    incident.consecutive_ok += 1
    if incident.consecutive_ok >= RESOLVE_AFTER_CONSECUTIVE_OK:
        incident.status = "resolved"
        incident.resolved_at = when
        return "resolved"
    return None


def record_probes(
    db: Session,
    results: list[dict[str, Any]],
    *,
    source: str,
    retention_days: int,
    now: datetime | None = None,
) -> dict[str, int]:
    """Persist measurements, derive incidents, purge expired probes, commit."""

    if source not in SOURCES:
        raise ValueError("unknown probe source")
    current = now or datetime.now(timezone.utc)
    opened = resolved = 0
    for result in results:
        if result["component"] not in MEASURED_COMPONENTS or result["status"] not in STATUSES:
            continue
        probe = PlatformHealthProbe(
            id=uuid4(),
            component=result["component"],
            status=result["status"],
            latency_ms=result.get("latency_ms"),
            error_code=safe_error_code(result.get("error_code")),
            source=source,
            probed_at=current,
        )
        db.add(probe)
        db.flush()
        transition = _apply_incident(db, probe)
        opened += transition == "opened"
        resolved += transition == "resolved"
    cutoff = current - timedelta(days=retention_days)
    purged = getattr(
        db.execute(delete(PlatformHealthProbe).where(PlatformHealthProbe.probed_at < cutoff)),
        "rowcount",
        0,
    ) or 0
    db.commit()
    return {
        "recorded": len(results),
        "incidents_opened": opened,
        "incidents_resolved": resolved,
        "purged": int(purged),
    }


def record_internal_probes(
    db: Session,
    settings: Settings,
    *,
    source: str,
    external_api: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    """Measure what this process can really measure, add the external API probe, persist."""

    apply_platform_rls(db)
    results = [measure_database(db), measure_artifact_storage(settings)]
    api = external_api_result(external_api)
    if api is not None:
        results.append(api)
    return record_probes(
        db, results, source=source, retention_days=settings.platform_health_retention_days, now=now,
    )


async def health_probe_loop(
    settings: Settings,
    stop_event: asyncio.Event,
    session_factory: sessionmaker,
) -> None:
    """In-process recorder (opt-in). Never records ``api``: only an external probe can."""

    interval = settings.platform_health_probe_interval_seconds
    logger.info("platform_health_probe_started interval_seconds=%d", interval)
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=settings.platform_health_probe_initial_delay_seconds)
        return
    except asyncio.TimeoutError:
        pass

    def run_once() -> dict[str, int]:
        with session_factory() as db:
            return record_internal_probes(db, settings, source="in_process")

    while not stop_event.is_set():
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("platform_health_probe_failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue


def _percentile(values: list[int], fraction: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(fraction * len(ordered)) - 1))]


def _percent(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator * 100, 3) if denominator else None


def _bucket(rows: list[tuple[str, int | None, datetime]]) -> dict[str, Any]:
    counts = {status: 0 for status in STATUSES}
    latencies: list[int] = []
    for status, latency, _when in rows:
        counts[status] += 1
        if latency is not None and status != "down":
            latencies.append(latency)
    total = len(rows)
    return {
        "probes": total,
        "ok": counts["ok"],
        "degraded": counts["degraded"],
        "down": counts["down"],
        "uptime_percent": _percent(counts["ok"] + counts["degraded"], total),
        "healthy_percent": _percent(counts["ok"], total),
        "avg_latency_ms": round(sum(latencies) / len(latencies)) if latencies else None,
        "p95_latency_ms": _percentile(latencies, 0.95),
    }


MAX_REPORTED_GAPS = 20
GAP_FACTOR = 3


def _coverage(
    samples: list[tuple[str, int | None, datetime]],
    *,
    since: datetime,
    current: datetime,
    interval: int,
) -> dict[str, Any]:
    """How much of the observed span is actually covered by probes (gaps are not uptime)."""

    first = samples[0][2]
    span = max(0.0, (current - max(first, since)).total_seconds())
    expected = int(span // interval) + 1
    gaps = []
    for (_s1, _l1, before), (_s2, _l2, after) in zip(samples, samples[1:]):
        missing = (after - before).total_seconds()
        if missing > GAP_FACTOR * interval:
            gaps.append({"from": before, "to": after, "duration_seconds": int(missing)})
    gaps.sort(key=lambda gap: gap["duration_seconds"], reverse=True)
    return {
        "expected_probes": expected,
        "coverage_percent": min(100.0, round(len(samples) / expected * 100, 1)),
        "gaps": gaps[:MAX_REPORTED_GAPS],
        "gap_threshold_seconds": GAP_FACTOR * interval,
    }


def build_availability(
    db: Session,
    *,
    days: int = 30,
    probe_interval_seconds: int = 300,
    now: datetime | None = None,
) -> dict[str, Any]:
    days = max(1, min(int(days), 90))
    current = now or datetime.now(timezone.utc)
    since = current - timedelta(days=days)
    rows = db.execute(
        select(
            PlatformHealthProbe.component,
            PlatformHealthProbe.status,
            PlatformHealthProbe.latency_ms,
            PlatformHealthProbe.probed_at,
        )
        .where(PlatformHealthProbe.probed_at >= since)
        .order_by(PlatformHealthProbe.probed_at)
    ).all()
    by_component: dict[str, list[tuple[str, int | None, datetime]]] = defaultdict(list)
    for component, status, latency, probed_at in rows:
        by_component[component].append((status, latency, _utc(probed_at) or current))
    day_keys = [(since + timedelta(days=offset)).date().isoformat() for offset in range(days + 1)]

    components: list[dict[str, Any]] = []
    for key, meta in MEASURED_COMPONENTS.items():
        samples = by_component.get(key, [])
        if not samples:
            components.append({
                "key": key, **meta, "status": "not_evaluated", "reason": "no_probe_recorded_in_window",
                "current": None, "window": None, "daily": [],
            })
            continue
        last_status, last_latency, last_at = samples[-1]
        daily: dict[str, list[tuple[str, int | None, datetime]]] = defaultdict(list)
        for sample in samples:
            daily[sample[2].date().isoformat()].append(sample)
        age = max(0, int((current - last_at).total_seconds()))
        components.append({
            "key": key,
            **meta,
            "status": "measured",
            "reason": None,
            "current": {
                "status": last_status,
                "latency_ms": last_latency,
                "probed_at": last_at,
                "age_seconds": age,
                "stale": age > 3 * probe_interval_seconds,
            },
            "window": {
                **_bucket(samples),
                "first_probe_at": samples[0][2],
                "last_probe_at": last_at,
                **_coverage(samples, since=since, current=current, interval=probe_interval_seconds),
            },
            "daily": [
                {"date": day, **_bucket(daily[day])} for day in day_keys if day in daily
            ],
        })
    return {
        "scope": "platform_metadata_only",
        "generated_at": current,
        "basis": "sampled_probes",
        "window": {"days": days, "since": since},
        "probe_interval_seconds": probe_interval_seconds,
        "evaluated": any(item["status"] == "measured" for item in components),
        "components": components,
        "not_evaluated": [
            {"key": key, **meta, "status": "not_evaluated", "reason": "no_probe_implemented"}
            for key, meta in NOT_EVALUATED_COMPONENTS.items()
        ],
        "business_access": False,
        "impersonation": False,
    }


def build_incidents(
    db: Session,
    *,
    days: int = 90,
    status: str = "all",
    limit: int = 100,
    now: datetime | None = None,
) -> dict[str, Any]:
    days = max(1, min(int(days), 400))
    limit = max(1, min(int(limit), 500))
    current = now or datetime.now(timezone.utc)
    since = current - timedelta(days=days)
    query = select(PlatformIncident).where(
        (PlatformIncident.started_at >= since) | (PlatformIncident.status == "open")
    )
    if status in ("open", "resolved"):
        query = query.where(PlatformIncident.status == status)
    rows = db.scalars(query.order_by(PlatformIncident.started_at.desc()).limit(limit)).all()
    incidents = []
    for row in rows:
        started = _utc(row.started_at) or current
        resolved = _utc(row.resolved_at)
        incidents.append({
            "id": str(row.id),
            "component": row.component,
            "severity": row.severity,
            "status": row.status,
            "started_at": started,
            "last_failure_at": _utc(row.last_failure_at),
            "resolved_at": resolved,
            "duration_seconds": int(((resolved or current) - started).total_seconds()),
            "ongoing": resolved is None,
            "failed_probes": row.failed_probes,
            "last_error_code": row.last_error_code,
            "derived_from": row.derived_from,
        })
    return {
        "scope": "platform_metadata_only",
        "generated_at": current,
        "derived_from": "failed_health_probes",
        "window": {"days": days, "since": since},
        "open_count": sum(1 for item in incidents if item["ongoing"]),
        "total": len(incidents),
        "incidents": incidents,
        "business_access": False,
        "impersonation": False,
    }
