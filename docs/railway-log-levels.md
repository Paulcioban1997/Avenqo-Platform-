# Railway log levels: why INFO/WARNING looked red

Railway colours a log line by the stream it was written to: `stderr` is red, `stdout` is normal.
Python's `logging.basicConfig()` (used by `backend/app/core/logging.py`) and uvicorn's default
logging config both write to `stderr`, so every INFO line of the API ("Started server process",
"Application startup complete", worker messages) and every Alembic `INFO ... Running upgrade` line was shown
as an error.

## Rule now applied (API, workers, Alembic migrations, backup script)

| Level | Stream |
|---|---|
| DEBUG, INFO, WARNING | `stdout` |
| ERROR, CRITICAL (incl. `logger.exception` tracebacks) | `stderr` |

* One configuration entry point: `configure_logging()` / `route_logging_streams()` in `backend/app/core/logging.py`.
  It is idempotent (no duplicated handlers), also re-routes `uvicorn`, `uvicorn.error` and `uvicorn.access`
  through the same handlers, and sends `warnings.warn` output through logging.
* `alembic/env.py` calls `route_logging_streams()` after reading `alembic.ini`, so `scripts/run_migrations.py`
  and `alembic upgrade head` follow the same rule. `alembic.ini` itself is unchanged.
  Exception: callers that print a machine-readable document on stdout (`scripts/sandbox_db_verify.py`) set
  `config.attributes["avenqo_keep_ini_logging"]`, which keeps Alembic's INFO lines on stderr so stdout stays parseable JSON.
* `scripts/backup_db.py` calls `configure_logging()`; its progress lines stay on stdout, its failure line on stderr.
* Cron triggers keep printing the single `AVENQO_CRON_RESULT ...` line on stdout, unchanged. The human
  `... trigger failed ...` line now goes to stderr (the run also exits 1).

## Format

* On Railway (any `RAILWAY_*` environment variable present) or with `LOG_FORMAT=json`: one JSON object per line with
  `level` (`debug|info|warn|error`), `message`, `levelname`, `logger`, `request_id`, `timestamp` and, for errors,
  `exception` (the full traceback). Railway indexes `level` and `message`.
* Otherwise (local, tests) the historical text format `time | LEVEL | logger | request_id=... | message`.
* `LOG_FORMAT=text` forces text on Railway. `LOG_LEVEL` is unchanged.
* OAuth `/callback?...` query strings are still stripped from every line.

## Noise reduction

* Successful `GET /api/v1/health` access lines are not logged (`LOG_HEALTH_ACCESS=true` brings them back);
  non-2xx health answers are always logged.
* The voice provisioning worker (loop every 10 s) logs a repeated failure once per 10 minutes per error class,
  with `repeats_suppressed=N`.
