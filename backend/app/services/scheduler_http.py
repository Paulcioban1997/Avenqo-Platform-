"""HTTP helpers for Railway cron triggers. Never log tokens or URLs with credentials.

Standard library only: the cron images copy this module without the API
dependencies, settings, database client or ML packages.

Every run prints exactly one machine-readable line, so a Railway "SUCCESS"
deployment can be told apart from a run that really reached the API::

    AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ts=... build=<commit8> claimed=0 http_status=200 ...

``status`` is one of ``ok``, ``disabled``, ``not_configured`` or ``failed``.
Only ``ok`` proves that the Sandbox API accepted the scheduler token and ran.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

RESULT_PREFIX = "AVENQO_CRON_RESULT"
CHECK_PREFIX = "AVENQO_CRON_CHECK"

_RETRYABLE_STATUS = {502, 503, 504}
_TRUE_VALUES = {"1", "true", "yes", "on", "y", "t"}
_FALSE_VALUES = {"0", "false", "no", "off", "n", "f", "disabled"}
DISABLED_TOKENS = frozenset({"disabled_by_audit", "disabled"})
_DISABLED_TOKENS = DISABLED_TOKENS
_SAFE_EXTRA_FIELDS = ("status", "candidates", "companies", "skipped", "failed", "dead_lettered", "dry_run")
_ISOLATED_ENVIRONMENTS = {"sandbox", "staging"}
_HEALTH_PATH = "/api/v1/health"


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
        return is_disabled_marker(self.token) or "disabled" in self.url.lower()


@dataclass(frozen=True, slots=True)
class CronJob:
    """Static description of one Railway cron service."""

    job: str
    label: str
    url_variable: str
    timeout: int
    deadline: int
    disabled_message: str
    unconfigured_message: str
    sandbox_flag: str | None = None
    require_http_url: bool = False
    kill_switch: str | None = None


def is_disabled_marker(value: str | None) -> bool:
    """True for the ``DISABLED_BY_AUDIT`` / ``disabled`` sentinels used to park a cron. Never a valid secret."""

    return (value or "").strip().lower() in DISABLED_TOKENS


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUE_VALUES


def env_flag_off(name: str) -> bool:
    """True only when the variable is set to an explicit false value (unset keeps the default: on)."""

    return os.environ.get(name, "").strip().lower() in _FALSE_VALUES


def read_scheduler_target(url_variable: str) -> SchedulerTarget:
    """Read the variables a cron service needs, without loading the API settings."""

    return SchedulerTarget(
        environment=os.environ.get("ENVIRONMENT", "development").strip().lower(),
        url=os.environ.get(url_variable, "").strip(),
        token=os.environ.get("CONNECTOR_AI_SCHEDULER_TOKEN", "").strip(),
    )


def build_sha() -> str:
    """Commit Railway built this image from (non-secret), so a log line proves which code runs."""

    sha = (os.environ.get("RAILWAY_GIT_COMMIT_SHA") or "").strip().lower()
    return sha[:8] if re.fullmatch(r"[0-9a-f]{7,40}", sha) else "unknown"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _format_fields(fields: Mapping[str, object]) -> str:
    return " ".join(f"{key}={str(value).replace(' ', '_')}" for key, value in fields.items())


def emit_result(job: str, status: str, environment: str, **fields: object) -> None:
    """Print the single result line of a run (no URL host, no token, no response body)."""

    head = {"job": job, "status": status, "environment": environment or "unset", "ts": _utc_now(), "build": build_sha()}
    print(f"{RESULT_PREFIX} {_format_fields(head)} {_format_fields(fields)}".rstrip(), flush=True)


def _target_path(url: str) -> str:
    try:
        return urlsplit(url).path or "/"
    except ValueError:
        return "invalid"


def _failure_hint(status_code: int) -> str:
    if status_code in {401, 403}:
        return "token_mismatch_with_api"
    if status_code == 404:
        return "wrong_url_path"
    if status_code == 503:
        return "api_scheduler_not_configured_or_restarting"
    return "see_api_logs"


def post_scheduler_json(
    url: str,
    token: str,
    *,
    timeout: int,
    attempts: int = 4,
    deadline_seconds: int | None = None,
    stats: dict[str, int] | None = None,
    body: Mapping[str, object] | None = None,
) -> dict:
    """POST JSON with retries on transient upstream errors such as a 502 during API restart.

    ``deadline_seconds`` bounds the total time so a slow API cannot make a run overlap
    the next schedule. ``stats`` receives ``attempts`` and ``http_status``.
    """

    payload: dict | None = None
    last_error: Exception | None = None
    started = time.monotonic()
    data = json.dumps(body).encode("utf-8") if body is not None else b"{}"
    for attempt in range(attempts):
        if stats is not None:
            stats["attempts"] = attempt + 1
        request = Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "X-Avenqo-Scheduler-Token": token,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                if stats is not None:
                    stats["http_status"] = int(getattr(response, "status", 200) or 200)
                payload = json.loads(response.read().decode("utf-8"))
            break
        except (HTTPError, URLError) as exc:
            last_error = exc
            if isinstance(exc, HTTPError) and exc.code not in _RETRYABLE_STATUS:
                raise
            delay = min(2**attempt, 8)
            out_of_time = (
                deadline_seconds is not None
                and time.monotonic() - started + delay + timeout > deadline_seconds
            )
            if attempt == attempts - 1 or out_of_time:
                raise
            reason = f"http_{exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
            print(
                f"scheduler transient failure reason={reason} attempt={attempt + 1}/{attempts} retry_in_s={delay}",
                flush=True,
            )
            time.sleep(delay)
    if not isinstance(payload, dict):
        raise RuntimeError("Scheduler response was not JSON object") from last_error
    return payload


def run_trigger(
    name: str,
    target: SchedulerTarget,
    *,
    timeout: int,
    job: str | None = None,
    deadline_seconds: int | None = None,
    body_factory: Callable[[], Mapping[str, object]] | None = None,
    count_key: str = "claimed",
) -> int:
    """POST once (with bounded retries); report the outcome without the URL, token or body.

    ``body_factory`` (optional) builds the JSON body just before the POST, ``count_key`` names
    the integer field of the response reported as the business count.
    """

    job_id = job or name.lower().replace(" ", "_")
    stats: dict[str, int] = {}
    started = time.monotonic()
    path = _target_path(target.url)

    def duration_ms() -> int:
        return int((time.monotonic() - started) * 1000)

    try:
        if body_factory is None:
            payload = post_scheduler_json(
                target.url,
                target.token,
                timeout=timeout,
                deadline_seconds=deadline_seconds,
                stats=stats,
            )
        else:
            payload = post_scheduler_json(
                target.url,
                target.token,
                timeout=timeout,
                deadline_seconds=deadline_seconds,
                stats=stats,
                body=body_factory(),
            )
        claimed = int(payload.get(count_key, 0))
        extras = {
            key: str(payload[key]).lower()
            for key in _SAFE_EXTRA_FIELDS
            if key != count_key and isinstance(payload.get(key), (bool, int, str)) and len(str(payload[key])) <= 32
        }
    except HTTPError as exc:
        print(f"{name} trigger failed http_status={exc.code}", file=sys.stderr, flush=True)
        emit_result(
            job_id,
            "failed",
            target.environment,
            http_status=exc.code,
            attempts=stats.get("attempts", 1),
            duration_ms=duration_ms(),
            target_path=path,
            hint=_failure_hint(exc.code),
        )
        return 1
    except Exception as exc:
        print(f"{name} trigger failed error_class={type(exc).__name__}", file=sys.stderr, flush=True)
        emit_result(
            job_id,
            "failed",
            target.environment,
            error_class=type(exc).__name__,
            attempts=stats.get("attempts", 1),
            duration_ms=duration_ms(),
            target_path=path,
            hint="wrong_url_or_api_unreachable",
        )
        return 1
    print(f"{name} trigger completed {count_key}={claimed}", flush=True)
    emit_result(
        job_id,
        "ok",
        target.environment,
        **{count_key: claimed},
        http_status=stats.get("http_status", 200),
        attempts=stats.get("attempts", 1),
        duration_ms=duration_ms(),
        target_path=path,
        **{f"api_{key}" if key == "status" else key: value for key, value in extras.items()},
    )
    return 0


def _http_get_json(url: str, *, timeout: int) -> tuple[int, dict]:
    with urlopen(Request(url, method="GET"), timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
        return int(getattr(response, "status", 200) or 200), body if isinstance(body, dict) else {}


def run_check(spec: CronJob, target: SchedulerTarget) -> int:
    """Read-only preflight: validate variables and probe the API health. Never POSTs."""

    fields: dict[str, object] = {
        "job": spec.job,
        "environment": target.environment or "unset",
        "url_set": bool(target.url),
        "token_set": bool(target.token),
        "build": build_sha(),
        "target_path": _target_path(target.url) if target.url else "unset",
    }
    if spec.sandbox_flag:
        fields["sandbox_flag_enabled"] = env_flag(spec.sandbox_flag)
    if spec.kill_switch:
        fields["kill_switch_off"] = env_flag_off(spec.kill_switch)
    if not target.url or not target.token or not target.url.startswith(("http://", "https://")):
        print(f"{CHECK_PREFIX} {_format_fields(fields)} status=not_configured", flush=True)
        return 1
    parts = urlsplit(target.url)
    if parts.username or parts.password:
        print(f"{CHECK_PREFIX} {_format_fields(fields)} status=url_contains_credentials", flush=True)
        return 1
    health_url = f"{parts.scheme}://{parts.netloc}{_HEALTH_PATH}"
    try:
        http_status, body = _http_get_json(health_url, timeout=15)
    except Exception as exc:
        print(
            f"{CHECK_PREFIX} {_format_fields(fields)} status=api_unreachable error_class={type(exc).__name__}",
            flush=True,
        )
        return 1
    api_environment = str(body.get("environment", "unknown")).lower()
    fields.update(
        api_health_http=http_status,
        api_environment=api_environment,
        api_git_sha=str(body.get("git_sha", "unknown"))[:12],
    )
    if target.is_isolated_environment and api_environment != target.environment:
        print(f"{CHECK_PREFIX} {_format_fields(fields)} status=environment_mismatch", flush=True)
        return 1
    status = "ok" if http_status == 200 else "api_unhealthy"
    print(f"{CHECK_PREFIX} {_format_fields(fields)} status={status}", flush=True)
    return 0 if status == "ok" else 1


def run_cron_job(
    spec: CronJob,
    argv: Sequence[str] = (),
    *,
    body_factory: Callable[[], Mapping[str, object]] | None = None,
    count_key: str = "claimed",
) -> int:
    """Entry point shared by the two cron services.

    ``--check`` (or ``CRON_DRY_RUN=true``) validates the configuration and the API health
    without triggering any business work. ``CRON_STRICT_CONFIG=true`` turns a missing
    URL/token into a failed run instead of a silent clean exit.
    """

    target = read_scheduler_target(spec.url_variable)
    if "--check" in argv or env_flag("CRON_DRY_RUN"):
        return run_check(spec, target)

    strict = env_flag("CRON_STRICT_CONFIG")
    common = {"target_path": _target_path(target.url) if target.url else "unset"}

    sandbox_flag_off = bool(
        spec.sandbox_flag and target.is_isolated_environment and not env_flag(spec.sandbox_flag)
    )
    no_http_target = spec.require_http_url and target.is_isolated_environment and not target.url.startswith("http")
    kill_switch_off = bool(spec.kill_switch and env_flag_off(spec.kill_switch))
    if target.is_disabled or kill_switch_off or sandbox_flag_off or no_http_target:
        print(spec.disabled_message, flush=True)
        reason = (
            "audit_disabled"
            if target.is_disabled
            else "kill_switch"
            if kill_switch_off
            else "sandbox_flag_off"
            if sandbox_flag_off
            else "no_http_target"
        )
        emit_result(spec.job, "disabled", target.environment, reason=reason, **common)
        return 0

    if not target.url or not target.token:
        print(spec.unconfigured_message, flush=True)
        missing = ",".join(
            name for name, present in (("url", target.url), ("token", target.token)) if not present
        )
        emit_result(
            spec.job,
            "not_configured",
            target.environment,
            missing=missing,
            strict=strict,
            **common,
        )
        return 1 if strict else 0

    return run_trigger(
        spec.label,
        target,
        timeout=spec.timeout,
        job=spec.job,
        deadline_seconds=spec.deadline,
        body_factory=body_factory,
        count_key=count_key,
    )


def cli_entry(main: Callable[[Sequence[str]], int]) -> None:
    raise SystemExit(main(sys.argv[1:]))
