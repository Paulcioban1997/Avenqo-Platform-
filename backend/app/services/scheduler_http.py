"""HTTP helpers for Railway cron triggers. Never log tokens or URLs with credentials.

Standard library only: the cron images copy this module without the API
dependencies, settings, database client or ML packages.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_RETRYABLE_STATUS = {502, 503, 504}
_TRUE_VALUES = {"1", "true", "yes", "on", "y", "t"}
_DISABLED_TOKENS = {"DISABLED_BY_AUDIT", "disabled"}
_ISOLATED_ENVIRONMENTS = {"sandbox", "staging"}


@dataclass(frozen=True, slots=True)
class SchedulerTarget:
    environment: str
    url: str
    token: str

    @property
    def is_isolated_environment(self) -> bool:
        return self.environment in _ISOLATED_ENVIRONMENTS

    @property
    def is_disabled(self) -> bool:
        return self.token in _DISABLED_TOKENS or "disabled" in self.url.lower()


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUE_VALUES


def read_scheduler_target(url_variable: str) -> SchedulerTarget:
    """Read the variables a cron service needs, without loading the API settings."""

    return SchedulerTarget(
        environment=os.environ.get("ENVIRONMENT", "development").strip().lower(),
        url=os.environ.get(url_variable, "").strip(),
        token=os.environ.get("CONNECTOR_AI_SCHEDULER_TOKEN", "").strip(),
    )


def post_scheduler_json(
    url: str,
    token: str,
    *,
    timeout: int,
    attempts: int = 4,
) -> dict:
    """POST JSON with retries on transient upstream errors such as a 502 during API restart."""

    payload: dict | None = None
    last_error: Exception | None = None
    for attempt in range(attempts):
        request = Request(
            url,
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                "X-Avenqo-Scheduler-Token": token,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except HTTPError as exc:
            last_error = exc
            if exc.code not in _RETRYABLE_STATUS or attempt == attempts - 1:
                raise
            time.sleep(min(2 ** attempt, 8))
        except URLError as exc:
            last_error = exc
            if attempt == attempts - 1:
                raise
            time.sleep(min(2 ** attempt, 8))
    if not isinstance(payload, dict):
        raise RuntimeError("Scheduler response was not JSON object") from last_error
    return payload


def run_trigger(name: str, target: SchedulerTarget, *, timeout: int) -> int:
    """POST once (with bounded retries); report the outcome without the URL, token or body."""

    try:
        payload = post_scheduler_json(target.url, target.token, timeout=timeout)
        claimed = int(payload.get("claimed", 0))
    except HTTPError as exc:
        print(f"{name} trigger failed http_status={exc.code}", flush=True)
        return 1
    except Exception as exc:
        print(f"{name} trigger failed error_class={type(exc).__name__}", flush=True)
        return 1
    print(f"{name} trigger completed claimed={claimed}", flush=True)
    return 0
