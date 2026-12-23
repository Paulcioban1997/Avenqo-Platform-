"""Railway Cron client for the protected API-side evaluation trigger.

Runs in backend/Dockerfile.connector-ai-cron, which ships only this module and
scheduler_http: import nothing from the API, its settings or the database here.

``python -m backend.app.services.connector_ai_cron_trigger --check`` is a read-only
preflight (variables + API health), safe to run from a Railway shell.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from backend.app.services import scheduler_http

from backend.app.services.scheduler_http import CronJob, cli_entry, run_cron_job

JOB = CronJob(
    job="connector_ai",
    label="Connector AI evaluation",
    url_variable="CONNECTOR_AI_SCHEDULER_URL",
    timeout=60,
    # The readiness gate reserves 90 seconds out of the 240-second run budget.
    deadline=150,
    disabled_message="Connector AI evaluation trigger is disabled. Exiting cleanly (exit 0).",
    unconfigured_message="Connector AI scheduler URL or token not configured. Exiting cleanly (exit 0).",
    require_http_url=True,
    kill_switch="CONNECTOR_AI_SCHEDULER_ENABLED",
)


_READY_WAIT_SECONDS = 90
_READY_PROBE_TIMEOUT = 5
_READY_RETRY_SECONDS = 3
_TRANSIENT_HTTP = {502, 503, 504}


class ConnectorAIReadinessError(RuntimeError):
    """Redacted preflight failure; do not send the scheduler token."""


def _await_api_ready() -> dict[str, object]:
    """Wait for HTTP/DB readiness before doing any authenticated work.

    Called by run_trigger only after the existing disabled/config checks.
    GET probes contain no scheduler token, and the POST still uses the existing
    bounded, authenticated scheduler implementation.
    """
    target = scheduler_http.read_scheduler_target(JOB.url_variable)
    parts = urlsplit(target.url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.path != "/internal/connector-ai/evaluate"
        or parts.query
        or parts.fragment
    ):
        print("connector_ai readiness refused reason=invalid_target", flush=True)
        raise ConnectorAIReadinessError("invalid target")
    base = f"{parts.scheme}://{parts.netloc}"
    deadline = time.monotonic() + _READY_WAIT_SECONDS
    attempts = 0

    def probe(path: str) -> tuple[int, dict]:
        remaining = deadline - time.monotonic()
        if remaining < 1:
            raise TimeoutError("readiness deadline")
        return scheduler_http._http_get_json(
            f"{base}{path}", timeout=min(_READY_PROBE_TIMEOUT, int(remaining))
        )

    while time.monotonic() < deadline:
        attempts += 1
        try:
            health_status, health = probe("/api/v1/health")
            if health_status == 200 and health.get("status") == "healthy":
                if str(health.get("environment", "")).lower() != target.environment:
                    print("connector_ai readiness refused reason=environment_mismatch", flush=True)
                    raise ConnectorAIReadinessError("environment mismatch")
                ready_status, ready = probe("/api/v1/ready")
                if (
                    ready_status == 200
                    and ready.get("status") == "ready"
                    and ready.get("database") == "ok"
                    and ready.get("artifact_storage") == "ok"
                ):
                    print(f"connector_ai readiness confirmed attempts={attempts}", flush=True)
                    return {}
        except HTTPError as exc:
            if exc.code not in _TRANSIENT_HTTP:
                print(f"connector_ai readiness refused http_status={exc.code}", flush=True)
                raise ConnectorAIReadinessError("readiness request rejected") from None
        except (URLError, TimeoutError, OSError, ValueError):
            # API startup, TLS/DNS delays or incomplete JSON; no authenticated
            # calls until both probes return the expected readiness contract.
            pass
        delay = min(_READY_RETRY_SECONDS, deadline - time.monotonic())
        if delay > 0:
            time.sleep(delay)
    print(f"connector_ai readiness timed_out attempts={attempts}", flush=True)
    raise ConnectorAIReadinessError("API readiness deadline exceeded")


def main(argv: Sequence[str] = ()) -> int:
    return run_cron_job(JOB, argv, body_factory=_await_api_ready)


if __name__ == "__main__":
    cli_entry(main)
