"""Configuration unique des journaux Avenqo (API, workers, migrations, sauvegardes).

Railway classe un journal « erreur » (rouge) selon le flux : tout ce qui sort sur
``stderr`` est rouge, même un simple INFO. ``logging.basicConfig`` écrit par défaut
sur ``stderr`` et uvicorn y envoie aussi ses logs de démarrage (« Started server
process », « Application startup complete »). On sépare donc les flux :

* DEBUG / INFO / WARNING -> ``stdout``
* ERROR / CRITICAL       -> ``stderr``

Le format est unique. Sur Railway (ou avec ``LOG_FORMAT=json``) chaque ligne est un
objet JSON avec ``level`` et ``message`` que Railway indexe ; en local, le format
texte historique est conservé. Les lignes ``print`` structurées des crons
(``AVENQO_CRON_RESULT``) n'utilisent pas ce module et restent inchangées.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from collections.abc import Callable, Hashable
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

from backend.app.core.request_context import get_request_id

TEXT_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | request_id=%(request_id)s | %(message)s"
TEXT_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_MANAGED_ATTR = "_avenqo_managed"
_UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")
_RAILWAY_MARKERS = ("RAILWAY_ENVIRONMENT", "RAILWAY_ENVIRONMENT_NAME", "RAILWAY_SERVICE_NAME")
_JSON_LEVELS = {
    logging.DEBUG: "debug",
    logging.INFO: "info",
    logging.WARNING: "warn",
    logging.ERROR: "error",
    logging.CRITICAL: "error",
}
_HEALTH_PATH = "/api/v1/health"


class _RequestIDFilter(logging.Filter):
    """Injecte `request_id` (contextvar) dans chaque enregistrement de log."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id() or "-"
        return True


class _CallbackQueryFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        def safe(value):
            if not isinstance(value, str) or "/callback?" not in value:
                return value
            parsed = urlsplit(value)
            if parsed.path.endswith("/callback"):
                return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
            return value
        if isinstance(record.args, tuple):
            record.args = tuple(safe(value) for value in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: safe(value) for key, value in record.args.items()}
        record.msg = safe(record.msg)
        return True


class _HealthAccessFilter(logging.Filter):
    """Supprime les accès uvicorn réussis sur /api/v1/health (sondes toutes les quelques minutes).

    Les échecs de santé (statut != 2xx) restent journalisés.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if not isinstance(args, tuple) or len(args) < 5:
            return True
        path, status = str(args[2]).split("?", 1)[0], args[4]
        if path == _HEALTH_PATH and isinstance(status, int) and 200 <= status < 300:
            return False
        return True


class _BelowErrorFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno < logging.ERROR


class _StdStreamHandler(logging.StreamHandler):
    """Handler qui résout ``sys.stdout`` / ``sys.stderr`` à chaque émission (capture-friendly)."""

    def __init__(self, stream_name: str) -> None:
        self._stream_name = stream_name
        super().__init__(getattr(sys, stream_name))

    @property  # type: ignore[override]
    def stream(self):
        return getattr(sys, self._stream_name)

    @stream.setter
    def stream(self, value) -> None:
        return None


class JsonLogFormatter(logging.Formatter):
    """Une ligne JSON par enregistrement ; ``level`` / ``message`` sont lus par Railway."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": _JSON_LEVELS.get(record.levelno, "info" if record.levelno < logging.WARNING else "error"),
            "levelname": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        elif record.exc_text:
            payload["exception"] = record.exc_text
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def _wants_json() -> bool:
    configured = os.environ.get("LOG_FORMAT", "auto").strip().lower()
    if configured == "json":
        return True
    if configured in {"text", "plain"}:
        return False
    return any(os.environ.get(name) for name in _RAILWAY_MARKERS)


def _build_formatter() -> logging.Formatter:
    if _wants_json():
        return JsonLogFormatter()
    return logging.Formatter(TEXT_FORMAT, TEXT_DATE_FORMAT)


def _managed_handlers(formatter: logging.Formatter) -> list[logging.Handler]:
    stdout = _StdStreamHandler("stdout")
    stdout.setLevel(logging.NOTSET)
    stdout.addFilter(_BelowErrorFilter())
    stderr = _StdStreamHandler("stderr")
    stderr.setLevel(logging.ERROR)
    handlers: list[logging.Handler] = [stdout, stderr]
    for handler in handlers:
        setattr(handler, _MANAGED_ATTR, True)
        handler.setFormatter(formatter)
        handler.addFilter(_RequestIDFilter())
        handler.addFilter(_CallbackQueryFilter())
    return handlers


def _is_default_stream_handler(handler: logging.Handler) -> bool:
    return bool(getattr(handler, _MANAGED_ATTR, False)) or type(handler) is logging.StreamHandler


def route_logging_streams() -> None:
    """Installe (idempotent) les handlers stdout/stderr sur le logger racine et neutralise ceux d'uvicorn.

    Ne change aucun niveau de logger ; remplace seulement les ``StreamHandler`` bruts
    (stderr par défaut) et nos propres handlers déjà installés.
    """

    root = logging.getLogger()
    for handler in list(root.handlers):
        if _is_default_stream_handler(handler):
            root.removeHandler(handler)
    for handler in _managed_handlers(_build_formatter()):
        root.addHandler(handler)
    for name in _UVICORN_LOGGERS:
        uv_logger = logging.getLogger(name)
        for handler in list(uv_logger.handlers):
            if _is_default_stream_handler(handler):
                uv_logger.removeHandler(handler)
        uv_logger.propagate = True
    logging.captureWarnings(True)


def configure_logging(log_level: str = "INFO") -> None:
    """Configure le format, le niveau et les flux (stdout < ERROR <= stderr) des journaux."""

    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.getLogger().setLevel(level)
    route_logging_streams()
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(existing, _CallbackQueryFilter) for existing in access.filters):
        access.addFilter(_CallbackQueryFilter())
    if os.environ.get("LOG_HEALTH_ACCESS", "").strip().lower() not in {"1", "true", "yes", "on"}:
        if not any(isinstance(existing, _HealthAccessFilter) for existing in access.filters):
            access.addFilter(_HealthAccessFilter())


class LogThrottle:
    """Limite un message répétitif : au plus une émission par ``interval_seconds`` et par clé.

    ``allow`` renvoie ``(emettre, nb_supprimes)`` ; le compteur de messages supprimés
    est remis à zéro à l'émission pour pouvoir l'inclure dans la ligne suivante.
    """

    def __init__(self, interval_seconds: float = 600.0, clock: Callable[[], float] = time.monotonic) -> None:
        self._interval = interval_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._state: dict[Hashable, tuple[float, int]] = {}

    def allow(self, key: Hashable) -> tuple[bool, int]:
        now = self._clock()
        with self._lock:
            last, suppressed = self._state.get(key, (None, 0))
            if last is not None and now - last < self._interval:
                self._state[key] = (last, suppressed + 1)
                return False, suppressed + 1
            self._state[key] = (now, 0)
            return True, suppressed
