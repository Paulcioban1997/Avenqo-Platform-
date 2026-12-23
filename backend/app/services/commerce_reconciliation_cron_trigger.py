"""Railway Cron client for the protected commerce reconciliation trigger.

Runs in backend/Dockerfile.commerce-cron, which ships only this module and
scheduler_http: import nothing from the API, its settings or the database here.

``python -m backend.app.services.commerce_reconciliation_cron_trigger --check`` is a
read-only preflight (variables + API health), safe to run from a Railway shell.
"""

from __future__ import annotations

from collections.abc import Sequence

from backend.app.services.scheduler_http import CronJob, cli_entry, run_cron_job

JOB = CronJob(
    job="commerce_reconciliation",
    label="Commerce reconciliation",
    url_variable="COMMERCE_RECONCILIATION_SCHEDULER_URL",
    timeout=600,
    deadline=780,
    disabled_message="Commerce reconciliation trigger is disabled in Sandbox. Exiting cleanly (exit 0).",
    unconfigured_message="Commerce reconciliation URL or scheduler token not configured. Exiting cleanly (exit 0).",
    sandbox_flag="SANDBOX_COMMERCE_SYNC_ENABLED",
    kill_switch="COMMERCE_RECONCILIATION_ENABLED",
)


def main(argv: Sequence[str] = ()) -> int:
    return run_cron_job(JOB, argv)


if __name__ == "__main__":
    cli_entry(main)
