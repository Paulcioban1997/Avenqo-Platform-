"""Platform health cron trigger: stdlib-only image, real external measurement, no leak."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from backend.app.services import platform_health_cron_trigger as cron
from backend.app.services import scheduler_http

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "platform-health-test-token"
MODULE = "backend.app.services.platform_health_cron_trigger"
DOCKERFILE = "backend/Dockerfile.platform-health-cron"
CONFIG = "backend/railway.platform-health-cron.json"


class _Handler(BaseHTTPRequestHandler):
    health_status = 200
    posts: list[tuple[str, str | None, dict]] = []

    def _reply(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        assert self.path == "/api/v1/health"
        self._reply(type(self).health_status, {"status": "ok"})

    def do_POST(self) -> None:  # noqa: N802
        raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        type(self).posts.append((self.path, self.headers.get("X-Avenqo-Scheduler-Token"), json.loads(raw)))
        self._reply(200, {"recorded": 3, "incidents_opened": 0})

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def api_server():
    _Handler.health_status = 200
    _Handler.posts = []
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _env(server: HTTPServer, **extra: str) -> dict[str, str]:
    return {
        "ENVIRONMENT": "sandbox",
        "SANDBOX_PLATFORM_HEALTH_ENABLED": "true",
        "CONNECTOR_AI_SCHEDULER_TOKEN": TOKEN,
        "PLATFORM_HEALTH_SCHEDULER_URL": f"http://127.0.0.1:{server.server_port}/internal/platform/health-probe",
        "PATH": "/usr/bin:/bin",
        **extra,
    }


def _copies() -> list[str]:
    out = []
    for line in (ROOT / DOCKERFILE).read_text(encoding="utf-8").splitlines():
        if line.startswith("COPY "):
            source, destination = line.split()[1:3]
            assert source == destination
            out.append(source)
    return out


def test_image_contents_measure_the_api_then_post_the_real_result(api_server, tmp_path) -> None:
    for source in _copies():
        target = tmp_path / source
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / source, target)
    result = subprocess.run(
        [sys.executable, "-S", "-m", MODULE],
        cwd=tmp_path, env=_env(api_server), capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "completed recorded=3" in result.stdout
    assert TOKEN not in result.stdout + result.stderr
    [(path, token, body)] = _Handler.posts
    assert path == "/internal/platform/health-probe" and token == TOKEN
    assert body["external_api"]["ok"] is True and body["external_api"]["http_status"] == 200
    assert isinstance(body["external_api"]["latency_ms"], int)
    line = [ln for ln in result.stdout.splitlines() if ln.startswith("AVENQO_CRON_RESULT ")]
    assert len(line) == 1 and "job=platform_health status=ok" in line[0] and "recorded=3" in line[0]


def test_a_failing_health_endpoint_is_reported_as_down_not_hidden(api_server, tmp_path) -> None:
    for source in _copies():
        target = tmp_path / source
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / source, target)
    _Handler.health_status = 503
    result = subprocess.run(
        [sys.executable, "-S", "-m", MODULE],
        cwd=tmp_path, env=_env(api_server), capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    [(_, _, body)] = _Handler.posts
    assert body["external_api"] == {
        "ok": False, "http_status": 503, "latency_ms": body["external_api"]["latency_ms"], "error_code": "http_503",
    }


def test_unreachable_api_is_a_measured_failure_without_url_or_message() -> None:
    result = cron.measure_api("http://127.0.0.1:9/api/v1/health", timeout=2)
    assert result["ok"] is False
    assert result["error_code"] in {"unreachable", "timeout"}
    assert "127.0.0.1" not in json.dumps(result)


def test_snapshots_are_requested_once_a_day_in_the_early_window() -> None:
    assert cron.wants_snapshots(datetime(2026, 12, 12, 3, 0, tzinfo=timezone.utc)) is True
    assert cron.wants_snapshots(datetime(2026, 12, 12, 3, 4, tzinfo=timezone.utc)) is True
    assert cron.wants_snapshots(datetime(2026, 12, 12, 3, 5, tzinfo=timezone.utc)) is False
    assert cron.wants_snapshots(datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)) is False


def test_stays_disabled_in_sandbox_without_its_flag(monkeypatch, capsys) -> None:
    for name in ("SANDBOX_PLATFORM_HEALTH_ENABLED", "CRON_STRICT_CONFIG", "CRON_DRY_RUN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ENVIRONMENT", "sandbox")
    monkeypatch.setenv("CONNECTOR_AI_SCHEDULER_TOKEN", TOKEN)
    monkeypatch.setenv("PLATFORM_HEALTH_SCHEDULER_URL", "https://sandbox-api.test/internal/platform/health-probe")

    def boom(*_args, **_kwargs):
        raise AssertionError("no network call may happen while disabled")

    monkeypatch.setattr(scheduler_http, "post_scheduler_json", boom)
    monkeypatch.setattr(cron, "measure_api", boom)
    assert cron.main() == 0
    output = capsys.readouterr().out
    assert re.search(r"^AVENQO_CRON_RESULT job=platform_health status=disabled environment=sandbox ts=", output, re.M)


def test_railway_config_matches_its_image() -> None:
    config = json.loads((ROOT / CONFIG).read_text(encoding="utf-8"))
    dockerfile = (ROOT / DOCKERFILE).read_text(encoding="utf-8")
    assert config["build"]["dockerfilePath"] == DOCKERFILE
    for pattern in config["build"]["watchPatterns"]:
        assert (ROOT / pattern).is_file(), pattern
    assert set(_copies()) <= set(config["build"]["watchPatterns"])
    deploy = config["deploy"]
    assert deploy["startCommand"] == f"python -m {MODULE}"
    assert f'CMD ["python", "-m", "{MODULE}"]' in dockerfile
    assert deploy["cronSchedule"] == "*/5 * * * *"
    assert deploy["restartPolicyType"] == "NEVER" and "healthcheckPath" not in deploy
    assert re.search(r"^USER (?!root|0)", dockerfile, re.MULTILINE) and "requirements.txt" not in dockerfile
