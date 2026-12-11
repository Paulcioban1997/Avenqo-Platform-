"""Railway Cron client for the protected API-side evaluation trigger.

Runs in backend/Dockerfile.connector-ai-cron, which ships only this module and
scheduler_http: import nothing from the API, its settings or the database here.
"""

from __future__ import annotations

from backend.app.services.scheduler_http import read_scheduler_target, run_trigger


def main() -> int:
    target = read_scheduler_target("CONNECTOR_AI_SCHEDULER_URL")

    if target.is_disabled or (target.is_isolated_environment and not target.url.startswith("http")):
        print("Connector AI evaluation trigger is disabled. Exiting cleanly (exit 0).")
        return 0

    if not target.url or not target.token:
        print("Connector AI scheduler URL or token not configured. Exiting cleanly (exit 0).")
        return 0

    return run_trigger("Connector AI evaluation", target, timeout=60)


if __name__ == "__main__":
    raise SystemExit(main())
