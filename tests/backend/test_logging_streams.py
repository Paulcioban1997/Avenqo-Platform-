"""Railway paints everything on stderr red: INFO/WARNING must go to stdout, ERROR+ to stderr."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from backend.app.core.logging import LogThrottle, configure_logging

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _restore_logging():
    root = logging.getLogger()
    saved_handlers, saved_level = list(root.handlers), root.level
    uvicorn_state = {
        name: (list(logging.getLogger(name).handlers), logging.getLogger(name).propagate)
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access")
    }
    access_filters = list(logging.getLogger("uvicorn.access").filters)
    yield
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)
    for name, (handlers, propagate) in uvicorn_state.items():
        logging.getLogger(name).handlers[:] = handlers
        logging.getLogger(name).propagate = propagate
    logging.getLogger("uvicorn.access").filters[:] = access_filters


def _run(script: str, **env: str) -> subprocess.CompletedProcess[str]:
    environment = {key: value for key, value in os.environ.items() if not key.startswith("RAILWAY_")}
    environment.pop("LOG_FORMAT", None)
    environment.update({"PYTHONPATH": str(ROOT), "ENVIRONMENT": "test", **env})
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(script)],
        capture_output=True,
        text=True,
        env=environment,
        cwd=ROOT,
        timeout=60,
        check=True,
    )


def test_info_and_warning_go_to_stdout_and_error_and_critical_to_stderr() -> None:
    result = _run(
        """
        import logging
        from backend.app.core.logging import configure_logging
        configure_logging("INFO")
        log = logging.getLogger("avenqo.test")
        log.info("info-line")
        log.warning("warning-line")
        log.error("error-line")
        log.critical("critical-line")
        try:
            1 / 0
        except ZeroDivisionError:
            log.exception("exception-line")
        """
    )
    assert "info-line" in result.stdout and "warning-line" in result.stdout
    assert "info-line" not in result.stderr and "warning-line" not in result.stderr
    assert "error-line" in result.stderr and "critical-line" in result.stderr
    assert "error-line" not in result.stdout and "critical-line" not in result.stdout
    assert "ZeroDivisionError" in result.stderr and "Traceback" in result.stderr


def test_calling_configure_twice_does_not_duplicate_lines() -> None:
    result = _run(
        """
        import logging
        from backend.app.core.logging import configure_logging
        configure_logging("INFO")
        configure_logging("INFO")
        logging.getLogger("avenqo.test").info("once")
        logging.getLogger("avenqo.test").error("err-once")
        """
    )
    assert result.stdout.count("once") == 1
    assert result.stderr.count("err-once") == 1


def test_default_basicconfig_stderr_handler_is_replaced() -> None:
    result = _run(
        """
        import logging
        logging.basicConfig(level=logging.INFO)
        from backend.app.core.logging import configure_logging
        configure_logging("INFO")
        logging.getLogger("avenqo.test").info("moved")
        """
    )
    assert "moved" in result.stdout and result.stderr == ""


def test_uvicorn_default_handlers_no_longer_paint_info_red() -> None:
    result = _run(
        """
        import logging, logging.config
        from uvicorn.config import LOGGING_CONFIG
        logging.config.dictConfig(LOGGING_CONFIG)
        from backend.app.core.logging import configure_logging
        configure_logging("INFO")
        logging.getLogger("uvicorn.error").info("Started server process [1]")
        logging.getLogger("uvicorn.error").info("Application startup complete.")
        logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "1.2.3.4:5", "GET", "/api/v1/health", "1.1", 200)
        logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "1.2.3.4:5", "GET", "/api/v1/companies", "1.1", 200)
        logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "1.2.3.4:5", "GET", "/api/v1/health", "1.1", 503)
        logging.getLogger("uvicorn.error").error("boom")
        """
    )
    assert result.stdout.count("Started server process") == 1
    assert result.stdout.count("Application startup complete") == 1
    assert result.stderr.count("boom") == 1
    assert "Started server process" not in result.stderr
    assert result.stdout.count("/api/v1/health") == 1 and "503" in result.stdout
    assert "/api/v1/companies" in result.stdout


def test_json_format_exposes_level_and_message_for_railway() -> None:
    result = _run(
        """
        import logging
        from backend.app.core.logging import configure_logging
        configure_logging("INFO")
        log = logging.getLogger("avenqo.test")
        log.info("hello %s", "world")
        log.warning("careful")
        try:
            raise ValueError("bad")
        except ValueError:
            log.exception("failed")
        """,
        LOG_FORMAT="json",
    )
    info, warning = (json.loads(line) for line in result.stdout.strip().splitlines())
    assert (info["level"], info["message"]) == ("info", "hello world")
    assert warning["level"] == "warn" and warning["levelname"] == "WARNING"
    error = json.loads(result.stderr.strip())
    assert error["level"] == "error" and "ValueError: bad" in error["exception"]


def test_json_is_the_default_on_railway_and_text_otherwise() -> None:
    script = """
        import logging
        from backend.app.core.logging import configure_logging
        configure_logging("INFO")
        logging.getLogger("avenqo.test").info("probe")
        """
    railway = _run(script, RAILWAY_ENVIRONMENT_NAME="sandbox")
    assert json.loads(railway.stdout.strip())["message"] == "probe"
    local = _run(script)
    assert " | INFO | avenqo.test | request_id=- | probe" in local.stdout


def test_oauth_callback_query_is_still_redacted_in_every_format() -> None:
    result = _run(
        """
        import logging
        from backend.app.core.logging import configure_logging
        configure_logging("INFO")
        logging.getLogger("avenqo.test").info("redirect https://x.test/oauth/callback?code=SECRETCODE&state=abc")
        """,
        LOG_FORMAT="json",
    )
    assert "SECRETCODE" not in result.stdout and "/oauth/callback" in result.stdout


def test_warnings_module_output_is_routed_through_logging_not_raw_stderr() -> None:
    result = _run(
        """
        import warnings
        from backend.app.core.logging import configure_logging
        configure_logging("INFO")
        warnings.warn("legacy thing", DeprecationWarning)
        warnings.warn("user thing", UserWarning)
        """
    )
    assert "user thing" in result.stdout and result.stderr == ""


def test_cron_result_line_stays_a_plain_parseable_stdout_line() -> None:
    result = _run(
        """
        from backend.app.services.scheduler_http import emit_result
        emit_result("connector_ai", "ok", "sandbox", claimed=0, http_status=200)
        """,
        LOG_FORMAT="json",
    )
    line = result.stdout.strip()
    assert line.startswith("AVENQO_CRON_RESULT job=connector_ai status=ok environment=sandbox ")
    assert "claimed=0" in line and "http_status=200" in line and result.stderr == ""


def test_stream_handlers_follow_the_current_sys_streams(capsys) -> None:
    configure_logging("INFO")
    logging.getLogger("avenqo.test").info("to-out")
    logging.getLogger("avenqo.test").error("to-err")
    captured = capsys.readouterr()
    assert "to-out" in captured.out and "to-out" not in captured.err
    assert "to-err" in captured.err and "to-err" not in captured.out


def test_log_throttle_emits_once_per_interval_and_counts_suppressed() -> None:
    now = [0.0]
    throttle = LogThrottle(60.0, clock=lambda: now[0])
    assert throttle.allow("RuntimeError") == (True, 0)
    assert throttle.allow("RuntimeError") == (False, 1)
    assert throttle.allow("RuntimeError") == (False, 2)
    assert throttle.allow("OtherError") == (True, 0)
    now[0] = 61.0
    assert throttle.allow("RuntimeError") == (True, 2)
    assert throttle.allow("RuntimeError") == (False, 1)


def test_voice_worker_failure_is_logged_once_per_window(monkeypatch, caplog) -> None:
    import asyncio

    from backend.app.services import voice_provisioning_worker as worker

    monkeypatch.setattr(worker, "_failure_throttle", LogThrottle(600.0))
    stop = asyncio.Event()
    attempts: list[int] = []

    def failing(_settings):
        attempts.append(1)
        if len(attempts) == 5:
            stop.set()
        raise RuntimeError("provider down")

    async def no_wait(awaitable, timeout):
        awaitable.close()
        await asyncio.sleep(0)

    monkeypatch.setattr(worker, "run_once", failing)
    monkeypatch.setattr(worker.asyncio, "wait_for", no_wait)

    with caplog.at_level(logging.WARNING, logger="avenqo.voice.worker"):
        asyncio.run(worker.loop(object(), stop))

    records = [record for record in caplog.records if record.name == "avenqo.voice.worker"]
    assert len(attempts) == 5
    assert len(records) == 1
    assert "error_class=RuntimeError" in records[0].getMessage()


def test_alembic_info_lines_go_to_stdout_and_not_stderr(tmp_path) -> None:
    database = f"sqlite:///{tmp_path / 'alembic.db'}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "0001_baseline_schema"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=120,
        check=True,
        env={
            **{key: value for key, value in os.environ.items() if not key.startswith("RAILWAY_")},
            "PYTHONPATH": str(ROOT),
            "ALEMBIC_DATABASE_URL": database,
            "DATABASE_URL": database,
            "ENVIRONMENT": "test",
        },
    )
    assert "Running upgrade" in result.stdout
    assert result.stderr == ""
