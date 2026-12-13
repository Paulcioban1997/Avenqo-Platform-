"""Railway Cron client for the protected API-side evaluation trigger.

Runs in backend/Dockerfile.connector-ai-cron, which ships only this module and
scheduler_http: import nothing from the API, its settings or the database here.

``python -m backend.app.services.connector_ai_cron_trigger --check`` is a read-only
preflight (variables + API health), safe to run from a Railway shell.
"""

from __future__ import annotations

from collections.abc import Sequence

from backend.app.services.scheduler_http import CronJob, cli_entry, run_cron_job

JOB = CronJob(
    job="connector_ai",
    label="Connector AI evaluation",
    url_variable="CONNECTOR_AI_SCHEDULER_URL",
    timeout=60,
    deadline=240,
    disabled_message="Connector AI evaluation trigger is disabled. Exiting cleanly (exit 0).",
    unconfigured_message="Connector AI scheduler URL or token not configured. Exiting cleanly (exit 0).",
    require_http_url=True,
    kill_switch="CONNECTOR_AI_SCHEDULER_ENABLED",
)


def main(argv: Sequence[str] = ()) -> int:
    return run_cron_job(JOB, argv)


if __name__ == "__main__":
    cli_entry(main)
