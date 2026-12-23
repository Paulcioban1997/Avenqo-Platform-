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
def readiness(monkeypatch):
    """Supply the connector readiness wire contract without any external network."""
    calls: list[str] = []

    def fake_get(url, *, timeout):
        assert timeout <= 5
        calls.append(url)
        if url.endswith("/api/v1/health"):
            return 200, {"status": "healthy", "environment": "sandbox"}
        assert url.endswith("/api/v1/ready")
        return 200, {"status": "ready", "database": "ok", "artifact_storage": "ok"}

    monkeypatch.setattr("backend.app.services.scheduler_http._http_get_json", fake_get)
    return calls


@pytest.fixture
def posts(monkeypatch, readiness):
    calls: list[tuple[str, str, int]] = []

    def fake_post(url, token, *, timeout, attempts=4, deadline_seconds=None, stats=None, body=None):
        if body is not None:
            assert body == {}
        calls.append((url, token, timeout))
        if stats is not None:
            stats.update(attempts=1, http_status=200)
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


def test_cron_failure_exits_nonzero_without_leaking_url_or_token(cron_env, readiness, monkeypatch, capsys) -> None:
    url = "https://sandbox-api.test/internal/connector-ai/evaluate"
    cron_env.setenv("ENVIRONMENT", "sandbox")
    cron_env.setenv("CONNECTOR_AI_SCHEDULER_URL", url)

    def unauthorized(*_args, **_kwargs):
        raise HTTPError(url, 401, "Unauthorized", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr("backend.app.services.scheduler_http.post_scheduler_json", unauthorized)

    assert connector_cron.main() == 1
    captured = capsys.readouterr()
    output = captured.out
    assert "http_status=401" in output
    assert TOKEN not in output and "sandbox-api.test" not in output and "pw@" not in output
    assert "Connector AI evaluation trigger failed http_status=401" in captured.err
    assert "trigger failed" not in output
    assert TOKEN not in captured.err and "sandbox-api.test" not in captured.err and "pw@" not in captured.err


def test_connector_cron_refuses_credentials_in_url_before_network(cron_env, readiness, posts, capsys) -> None:
    cron_env.setenv("ENVIRONMENT", "sandbox")
    cron_env.setenv("CONNECTOR_AI_SCHEDULER_URL", "https://user:pw@sandbox-api.test/internal/connector-ai/evaluate")
    assert connector_cron.main() == 1
    output = capsys.readouterr().out
    assert "reason=invalid_target" in output
    assert "status=failed" in output
    assert TOKEN not in output and "pw@" not in output
    assert readiness == [] and posts == []


class _SchedulerHandler(BaseHTTPRequestHandler):
    received: list[tuple[str, str | None]] = []
    probes: list[tuple[str, str | None]] = []
    health_failures = 0
    ready_failures = 0

    def do_GET(self) -> None:  # noqa: N802
        cls = type(self)
        cls.probes.append((self.path, self.headers.get("X-Avenqo-Scheduler-Token")))
        if self.path == "/api/v1/health":
            if cls.health_failures:
                cls.health_failures -= 1
                status, payload = 502, {}
            else:
                status, payload = 200, {"status": "healthy", "environment": "sandbox"}
        elif self.path == "/api/v1/ready":
            if cls.ready_failures:
                cls.ready_failures -= 1
                status, payload = 200, {"status": "degraded", "database": "unavailable", "artifact_storage": "ok"}
            else:
                status, payload = 200, {"status": "ready", "database": "ok", "artifact_storage": "ok"}
        else:
            status, payload = 404, {}
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        type(self).received.append((self.path, self.headers.get("X-Avenqo-Scheduler-Token")))
        body = json.dumps({"claimed": 2}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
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
    _SchedulerHandler.probes = []
    # Exercise actual stdlib recovery from HTTP 502 followed by PostgreSQL not ready.
    _SchedulerHandler.health_failures = int(name == "connector_ai")
    _SchedulerHandler.ready_failures = int(name == "connector_ai")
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
    if name == "connector_ai":
        assert _SchedulerHandler.probes == [
            ("/api/v1/health", None),
            ("/api/v1/health", None), ("/api/v1/ready", None),
            ("/api/v1/health", None), ("/api/v1/ready", None),
        ]
        assert "readiness confirmed attempts=3" in result.stdout
    else:
        assert _SchedulerHandler.probes == []
    assert TOKEN not in result.stdout + result.stderr


@pytest.mark.parametrize("name", sorted(CRONS))
def test_railway_cron_config_matches_its_image(name) -> None:
    cron = CRONS[name]
    config = json.loads((ROOT / cron["config"]).read_text(encoding="utf-8"))
    dockerfile = (ROOT / cron["dockerfile"]).read_text(encoding="utf-8")

    assert config["build"]["builder"] == "DOCKERFILE"
    assert config["build"]["dockerfilePath"] == cron["dockerfile"]
    patterns = config["build"]["watchPatterns"]
    for pattern in patterns:
        if "*" in pattern:
            assert (ROOT / pattern.split("*", 1)[0]).is_dir(), pattern
        else:
            assert (ROOT / pattern).is_file(), pattern
    assert set(_dockerfile_copies(ROOT / cron["dockerfile"])) <= set(patterns)
    # A commit touching the shared services or the verification scripts must rebuild the cron image
    # (an API-only commit that changes neither must not matter, but docs-only commits stay excluded).
    assert "backend/app/services/**" in patterns and "scripts/**" in patterns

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


def _result_line(output: str) -> dict[str, str]:
    lines = [line for line in output.splitlines() if line.startswith("AVENQO_CRON_RESULT ")]
    assert len(lines) == 1, output
    return dict(part.split("=", 1) for part in lines[0].split()[1:])


def test_ok_run_prints_one_parsable_result_line_with_business_count(cron_env, posts, capsys) -> None:
    cron_env.setenv("ENVIRONMENT", "sandbox")
    cron_env.setenv("CONNECTOR_AI_SCHEDULER_URL", "https://sandbox-api.test/internal/connector-ai/evaluate")

    assert connector_cron.main() == 0
    output = capsys.readouterr().out
    result = _result_line(output)

    assert result["job"] == "connector_ai"
    assert result["status"] == "ok"
    assert result["environment"] == "sandbox"
    assert result["claimed"] == "3"
    assert result["http_status"] == "200"
    assert result["target_path"] == "/internal/connector-ai/evaluate"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", result["ts"])
    assert "sandbox-api.test" not in output


def test_disabled_and_unconfigured_runs_are_not_reported_as_ok(cron_env, posts, capsys) -> None:
    cron_env.setenv("ENVIRONMENT", "sandbox")
    cron_env.setenv("COMMERCE_RECONCILIATION_SCHEDULER_URL", "https://sandbox-api.test/internal/commerce/reconcile")
    assert commerce_cron.main() == 0
    disabled = _result_line(capsys.readouterr().out)
    assert disabled["status"] == "disabled"
    assert disabled["reason"] == "sandbox_flag_off"

    cron_env.setenv("ENVIRONMENT", "production")
    cron_env.delenv("COMMERCE_RECONCILIATION_SCHEDULER_URL")
    assert commerce_cron.main() == 0
    missing = _result_line(capsys.readouterr().out)
    assert missing["status"] == "not_configured"
    assert missing["missing"] == "url"
    assert posts == []


def test_strict_config_turns_missing_variables_into_a_failed_run(cron_env, posts, capsys) -> None:
    cron_env.setenv("ENVIRONMENT", "production")
    cron_env.setenv("CRON_STRICT_CONFIG", "true")
    cron_env.delenv("CONNECTOR_AI_SCHEDULER_TOKEN")
    cron_env.setenv("CONNECTOR_AI_SCHEDULER_URL", "https://api.test/internal/connector-ai/evaluate")

    assert connector_cron.main() == 1
    result = _result_line(capsys.readouterr().out)
    assert result["status"] == "not_configured"
    assert result["missing"] == "token"
    assert posts == []


@pytest.mark.parametrize(
    ("status_code", "hint"),
    [(401, "token_mismatch_with_api"), (404, "wrong_url_path"), (503, "api_scheduler_not_configured_or_restarting")],
)
def test_failed_run_reports_status_and_hint_without_secrets(cron_env, readiness, monkeypatch, capsys, status_code, hint) -> None:
    cron_env.setenv("ENVIRONMENT", "sandbox")
    url = "https://sandbox-api.test/internal/connector-ai/evaluate"
    cron_env.setenv("CONNECTOR_AI_SCHEDULER_URL", url)

    def failing(*_args, **_kwargs):
        raise HTTPError(url, status_code, "error", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr("backend.app.services.scheduler_http.post_scheduler_json", failing)

    assert connector_cron.main() == 1
    output = capsys.readouterr().out
    result = _result_line(output)
    assert result["status"] == "failed"
    assert result["http_status"] == str(status_code)
    assert result["hint"] == hint
    assert TOKEN not in output and "sandbox-api.test" not in output


class _HealthHandler(BaseHTTPRequestHandler):
    environment = "sandbox"

    def do_GET(self) -> None:  # noqa: N802
        body = json.dumps(
            {"status": "healthy", "environment": type(self).environment, "git_sha": "ba188fc1207de392"}
        ).encode()
        self.send_response(200 if self.path == "/api/v1/health" else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        raise AssertionError("--check must never POST")

    def log_message(self, format: str, *args: object) -> None:
        return


def _serve(handler):
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.parametrize(("api_environment", "expected_code", "status"), [("sandbox", 0, "ok"), ("production", 1, "environment_mismatch")])
def test_check_mode_probes_health_without_triggering_work(cron_env, capsys, api_environment, expected_code, status) -> None:
    _HealthHandler.environment = api_environment
    server = _serve(_HealthHandler)
    try:
        cron_env.setenv("ENVIRONMENT", "sandbox")
        cron_env.setenv("SANDBOX_COMMERCE_SYNC_ENABLED", "true")
        cron_env.setenv(
            "COMMERCE_RECONCILIATION_SCHEDULER_URL",
            f"http://127.0.0.1:{server.server_port}/internal/commerce/reconcile",
        )
        assert commerce_cron.main(["--check"]) == expected_code
    finally:
        server.shutdown()
        server.server_close()
    output = capsys.readouterr().out
    assert output.startswith("AVENQO_CRON_CHECK ")
    assert f"status={status}" in output
    assert "api_git_sha=ba188fc1207d" in output
    assert "sandbox_flag_enabled=True" in output
    assert TOKEN not in output


def test_check_mode_reports_missing_configuration(cron_env, capsys) -> None:
    cron_env.setenv("ENVIRONMENT", "sandbox")
    assert connector_cron.main(["--check"]) == 1
    assert "status=not_configured" in capsys.readouterr().out


def test_retry_stops_at_the_deadline_so_runs_never_overlap(monkeypatch, capsys) -> None:
    from backend.app.services import scheduler_http

    calls = {"n": 0}

    def always_502(request, timeout=0):
        calls["n"] += 1
        raise HTTPError(request.full_url, 502, "Bad Gateway", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr(scheduler_http, "urlopen", always_502)
    monkeypatch.setattr(scheduler_http.time, "sleep", lambda _s: None)
    stats: dict[str, int] = {}
    with pytest.raises(HTTPError):
        scheduler_http.post_scheduler_json("https://x.test/p", "t", timeout=60, deadline_seconds=60, stats=stats)
    assert calls["n"] == 1
    assert stats["attempts"] == 1

    calls["n"] = 0
    with pytest.raises(HTTPError):
        scheduler_http.post_scheduler_json("https://x.test/p", "t", timeout=1, attempts=3)
    assert calls["n"] == 3
    assert capsys.readouterr().out.count("scheduler transient failure reason=http_502") == 2


def test_railway_iac_file_matches_the_config_as_code_files() -> None:
    """The dormant .railway/sandbox-crons.railway.ts must say exactly what the JSON files say today."""
    source = (ROOT / ".railway" / "sandbox-crons.railway.ts").read_text(encoding="utf-8")
    assert 'export const partial = "avenqo-sandbox-crons"' in source
    assert "variables: { managed: false }" in source
    assert "throw new Error" in source
    for name, cron in CRONS.items():
        config = json.loads((ROOT / cron["config"]).read_text(encoding="utf-8"))
        assert f'dockerfilePath: "{config["build"]["dockerfilePath"]}"' in source, name
        assert f'startCommand: "{config["deploy"]["startCommand"]}"' in source, name
        assert f'cronSchedule: "{config["deploy"]["cronSchedule"]}"' in source, name
        for pattern in config["build"]["watchPatterns"]:
            assert f'"{pattern}"' in source, (name, pattern)
    assert source.count('restartPolicyType: "NEVER"') == len(CRONS)
    assert "062bbe91-68e7-4e79-8de7-cffeb8a5f5cd" in source and "e5adc24d-23b9-4275-84de-91a7801649b8" in source


def test_offline_verification_script_passes_on_the_repository() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "verify_sandbox_crons.py"), "--offline"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "FAIL" not in result.stdout


def test_result_line_carries_the_railway_build_commit_without_secrets(monkeypatch, capsys) -> None:
    from backend.app.services import scheduler_http

    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "4FA0C8E7DEADBEEF0123456789abcdef01234567")
    scheduler_http.emit_result("commerce_reconciliation", "disabled", "sandbox", reason="sandbox_flag_off")
    line = capsys.readouterr().out.strip()
    assert re.match(r"^AVENQO_CRON_RESULT job=commerce_reconciliation status=disabled environment=sandbox ts=\S+ build=4fa0c8e7 reason=sandbox_flag_off$", line), line

    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "not a sha; token=abc")
    assert scheduler_http.build_sha() == "unknown"
    monkeypatch.delenv("RAILWAY_GIT_COMMIT_SHA")
    assert scheduler_http.build_sha() == "unknown"
