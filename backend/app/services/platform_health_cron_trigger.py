"""Railway Cron client that records the PMC health probe (code only, not deployed by this repo).

Runs in backend/Dockerfile.platform-health-cron, which ships only this module and
scheduler_http: import nothing from the API, its settings or the database here.

Each run measures the public API from outside (GET /api/v1/health on the same host as the
trigger URL) and reports the real outcome to ``POST /internal/platform/health-probe``, which
also measures the database and artifact storage from inside the API. When the API is so
broken that the POST cannot be accepted, nothing is recorded: the gap stays visible in the
availability report and is never counted as uptime.

``python -m backend.app.services.platform_health_cron_trigger --check`` is a read-only
preflight (variables + API health).
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from backend.app.services.scheduler_http import CronJob, cli_entry, read_scheduler_target, run_cron_job

JOB = CronJob(
    job="platform_health",
    label="Platform health probe",
    url_variable="PLATFORM_HEALTH_SCHEDULER_URL",
    timeout=60,
    deadline=240,
    disabled_message="Platform health probe is disabled in Sandbox. Exiting cleanly (exit 0).",
    unconfigured_message="Platform health probe URL or scheduler token not configured. Exiting cleanly (exit 0).",
    sandbox_flag="SANDBOX_PLATFORM_HEALTH_ENABLED",
)

HEALTH_PATH = "/api/v1/health"
SNAPSHOT_HOUR_UTC = 3
SNAPSHOT_WINDOW_MINUTES = 5


def measure_api(health_url: str, *, timeout: int = 15) -> dict[str, object]:
    """One real HTTP measurement. The result never contains the URL, a body or an exception message."""

    started = time.monotonic()
    try:
        with urlopen(Request(health_url, method="GET"), timeout=timeout) as response:
            status = int(getattr(response, "status", 200) or 200)
            response.read(1024)
    except HTTPError as exc:
        return {
            "ok": False,
            "http_status": exc.code,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "error_code": f"http_{exc.code}",
        }
    except (URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        timed_out = isinstance(exc, TimeoutError) or isinstance(reason, TimeoutError)
        return {"ok": False, "error_code": "timeout" if timed_out else "unreachable"}
    return {
        "ok": status == 200,
        "http_status": status,
        "latency_ms": int((time.monotonic() - started) * 1000),
        **({} if status == 200 else {"error_code": f"http_{status}"}),
    }


def wants_snapshots(now: datetime) -> bool:
    return now.hour == SNAPSHOT_HOUR_UTC and now.minute < SNAPSHOT_WINDOW_MINUTES


def build_body(url: str, now: datetime | None = None) -> Mapping[str, object]:
    parts = urlsplit(url)
    health_url = f"{parts.scheme}://{parts.netloc}{HEALTH_PATH}"
    return {
        "external_api": measure_api(health_url),
        "run_snapshots": wants_snapshots(now or datetime.now(timezone.utc)),
    }


def main(argv: Sequence[str] = ()) -> int:
    target = read_scheduler_target(JOB.url_variable)
    return run_cron_job(
        JOB,
        argv,
        body_factory=lambda: build_body(target.url),
        count_key="recorded",
    )


if __name__ == "__main__":
    cli_entry(main)
