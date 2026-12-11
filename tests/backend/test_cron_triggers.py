from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError

import pytest

from backend.app.services import commerce_reconciliation_cron_trigger as commerce_cron
from backend.app.services import connector_ai_cron_trigger as connector_cron

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "cron-test-token-not-a-secret"
CRON_ENV = (
    "ENVIRONMENT",
    "CONNECTOR_AI_SCHEDULER_TOKEN",
    "CONNECTOR_AI_SCHEDULER_URL",
    "COMMERCE_RECONCILIATION_SCHEDULER_URL",
    "SANDBOX_COMMERCE_SYNC_ENABLED",
    "AUTH_JWT_SECRET",
    "DATABASE_URL",
)
CRONS = {
    "commerce": {
        "dockerfile": "backend/Dockerfile.commerce-cron",
        "config": "backend/railway.commerce-cron.json",
        "module": "backend.app.services.commerce_reconciliation_cron_trigger",
        "schedule": "*/15 * * * *",
        "url_variable": "COMMERCE_RECONCILIATION_SCHEDULER_URL",
        "path": "/internal/commerce/reconcile",
    },
    "connector_ai": {
        "dockerfile": "backend/Dockerfile.connector-ai-cron",
        "config": "backend/railway.connector-ai-cron.json",
        "module": "backend.app.services.connector_ai_cron_trigger",
        "schedule": "*/5 * * * *",
        "url_variable": "CONNECTOR_AI_SCHEDULER_URL",
        "path": "/internal/connector-ai/evaluate",
    },
}


@pytest.fixture
def cron_env(monkeypatch):
    """A cron service only holds scheduler variables: no JWT secret, no database."""
    for name in CRON_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CONNECTOR_AI_SCHEDULER_TOKEN", TOKEN)
    return monkeypatch


@pytest.fixture
def posts(monkeypatch):
    calls: list[tuple[str, str, int]] = []

    def fake_post(url, token, *, timeout, attempts=4):
        calls.append((url, token, timeout))
        return {"claimed": 3}

    monkeypatch.setattr("backend.app.services.scheduler_http.post_scheduler_json", fake_post)
    return calls


def test_commerce_cron_stays_disabled_in_sandbox_without_explicit_flag(cron_env, posts, capsys) -> None:
    cron_env.setenv("ENVIRONMENT", "sandbox")
    cron_env.setenv("COMMERCE_RECONCILIATION_SCHEDULER_URL", "https://sandbox-api.test/internal/commerce/reconcile")

    assert commerce_cron.main() == 0
    assert posts == []
    assert "disabled in Sandbox" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["false", "0", "", "no"])
def test_commerce_cron_falsy_flags_keep_sandbox_isolation(cron_env, posts, flag) -> None:
    cron_env.setenv("ENVIRONMENT", "sandbox")
    cron_env.setenv("SANDBOX_COMMERCE_SYNC_ENABLED", flag)
    cron_env.setenv("COMMERCE_RECONCILIATION_SCHEDULER_URL", "https://sandbox-api.test/internal/commerce/reconcile")

    assert commerce_cron.main() == 0
    assert posts == []


def test_commerce_cron_triggers_when_sandbox_sync_is_enabled_without_api_settings(cron_env, posts, capsys) -> None:
    cron_env.setenv("ENVIRONMENT", "sandbox")
    cron_env.setenv("SANDBOX_COMMERCE_SYNC_ENABLED", "true")
    url = "https://sandbox-api.test/internal/commerce/reconcile"
    cron_env.setenv("COMMERCE_RECONCILIATION_SCHEDULER_URL", url)

    assert commerce_cron.main() == 0
    assert posts == [(url, TOKEN, 600)]
    assert "Commerce reconciliation trigger completed claimed=3" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("token", "url"),
    [
        ("DISABLED_BY_AUDIT", "https://api.test/internal/commerce/reconcile"),
        ("disabled", "https://api.test/internal/commerce/reconcile"),
        (TOKEN, "https://disabled.invalid/internal/commerce/reconcile"),
        ("", "https://api.test/internal/commerce/reconcile"),
        (TOKEN, ""),
    ],
)
def test_commerce_cron_disabled_or_unconfigured_exits_cleanly(cron_env, posts, token, url) -> None:
    cron_env.setenv("ENVIRONMENT", "production")
    cron_env.setenv("CONNECTOR_AI_SCHEDULER_TOKEN", token)
    cron_env.setenv("COMMERCE_RECONCILIATION_SCHEDULER_URL", url)

    assert commerce_cron.main() == 0
    assert posts == []


def test_connector_cron_triggers_in_sandbox_without_api_settings(cron_env, posts, capsys) -> None:
    cron_env.setenv("ENVIRONMENT", "sandbox")
    url = "https://sandbox-api.test/internal/connector-ai/evaluate"
    cron_env.setenv("CONNECTOR_AI_SCHEDULER_URL", url)

    assert connector_cron.main() == 0
    assert posts == [(url, TOKEN, 60)]
    assert "Connector AI evaluation trigger completed claimed=3" in capsys.readouterr().out


@pytest.mark.parametrize("url", ["", "disabled", "ftp://sandbox-api.test/internal/connector-ai/evaluate"])
def test_connector_cron_disabled_in_sandbox_without_http_target(cron_env, posts, url) -> None:
    cron_env.setenv("ENVIRONMENT", "sandbox")
    cron_env.setenv("CONNECTOR_AI_SCHEDULER_URL", url)

    assert connector_cron.main() == 0
    assert posts == []


def test_cron_failure_exits_nonzero_without_leaking_url_or_token(cron_env, monkeypatch, capsys) -> None:
    url = "https://user:pw@sandbox-api.test/internal/connector-ai/evaluate"
    cron_env.setenv("ENVIRONMENT", "sandbox")
    cron_env.setenv("CONNECTOR_AI_SCHEDULER_URL", url)

    def unauthorized(*_args, **_kwargs):
        raise HTTPError(url, 401, "Unauthorized", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr("backend.app.services.scheduler_http.post_scheduler_json", unauthorized)

    assert connector_cron.main() == 1
    output = capsys.readouterr().out
    assert "http_status=401" in output
    assert TOKEN not in output and "sandbox-api.test" not in output and "pw@" not in output


class _SchedulerHandler(BaseHTTPRequestHandler):
    received: list[tuple[str, str | None]] = []

    def do_POST(self) -> None:  # noqa: N802
        type(self).received.append((self.path, self.headers.get("X-Avenqo-Scheduler-Token")))
        body = json.dumps({"claimed": 2}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        return


def _dockerfile_copies(dockerfile: Path) -> list[str]:
    copies = []
    for line in dockerfile.read_text(encoding="utf-8").splitlines():
        if line.startswith("COPY "):
            source, destination = line.split()[1:3]
            assert source == destination
            copies.append(source)
    return copies


@pytest.mark.parametrize("name", sorted(CRONS))
def test_cron_image_contents_run_with_stdlib_only(name, tmp_path) -> None:
    """Replays the Dockerfile COPY list under `python -S`: no site-packages, no API settings."""
    cron = CRONS[name]
    for source in _dockerfile_copies(ROOT / cron["dockerfile"]):
        target = tmp_path / source
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / source, target)

    _SchedulerHandler.received = []
    server = HTTPServer(("127.0.0.1", 0), _SchedulerHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        env = {
            "ENVIRONMENT": "sandbox",
            "SANDBOX_COMMERCE_SYNC_ENABLED": "true",
            "CONNECTOR_AI_SCHEDULER_TOKEN": TOKEN,
            cron["url_variable"]: f"http://127.0.0.1:{server.server_port}{cron['path']}",
            "PATH": "/usr/bin:/bin",
        }
        result = subprocess.run(
            [sys.executable, "-S", "-m", cron["module"]],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
    finally:
        server.shutdown()
        server.server_close()

    assert result.returncode == 0, result.stderr
    assert "completed claimed=2" in result.stdout
    assert _SchedulerHandler.received == [(cron["path"], TOKEN)]
    assert TOKEN not in result.stdout + result.stderr


@pytest.mark.parametrize("name", sorted(CRONS))
def test_railway_cron_config_matches_its_image(name) -> None:
    cron = CRONS[name]
    config = json.loads((ROOT / cron["config"]).read_text(encoding="utf-8"))
    dockerfile = (ROOT / cron["dockerfile"]).read_text(encoding="utf-8")

    assert config["build"]["builder"] == "DOCKERFILE"
    assert config["build"]["dockerfilePath"] == cron["dockerfile"]
    for pattern in config["build"]["watchPatterns"]:
        assert (ROOT / pattern).is_file(), pattern
    assert set(_dockerfile_copies(ROOT / cron["dockerfile"])) <= set(config["build"]["watchPatterns"])

    deploy = config["deploy"]
    assert deploy["startCommand"] == f"python -m {cron['module']}"
    assert f'CMD ["python", "-m", "{cron["module"]}"]' in dockerfile
    assert deploy["cronSchedule"] == cron["schedule"]
    assert deploy["restartPolicyType"] == "NEVER"
    assert "healthcheckPath" not in deploy

    assert re.search(r"^USER (?!root|0)", dockerfile, re.MULTILINE)
    assert "requirements.txt" not in dockerfile


def test_root_railway_config_is_the_api_service_only() -> None:
    """Cron services must point at their own config file; the root one starts the API."""
    root = json.loads((ROOT / "railway.json").read_text(encoding="utf-8"))
    assert "uvicorn backend.main:app" in root["deploy"]["startCommand"]
    assert "cronSchedule" not in root["deploy"]
