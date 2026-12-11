"""Railway Cron client for the protected commerce reconciliation trigger.

Runs in backend/Dockerfile.commerce-cron, which ships only this module and
scheduler_http: import nothing from the API, its settings or the database here.
"""

from __future__ import annotations

from backend.app.services.scheduler_http import env_flag, read_scheduler_target, run_trigger


def main() -> int:
    target = read_scheduler_target("COMMERCE_RECONCILIATION_SCHEDULER_URL")

    if target.is_disabled or (
        target.is_isolated_environment and not env_flag("SANDBOX_COMMERCE_SYNC_ENABLED")
    ):
        print("Commerce reconciliation trigger is disabled in Sandbox. Exiting cleanly (exit 0).")
        return 0

    if not target.url or not target.token:
        print("Commerce reconciliation URL or scheduler token not configured. Exiting cleanly (exit 0).")
        return 0

    return run_trigger("Commerce reconciliation", target, timeout=600)


if __name__ == "__main__":
    raise SystemExit(main())
