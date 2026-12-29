#!/usr/bin/env python3
"""Run the existing CI gates locally without production credentials or a shared DB.

Prerequisites: CI-matching Python dependencies (including pytest-timeout and PyYAML),
Node dependencies installed from web/package-lock.json, Flutter, Docker, and
Gitleaks 8.30.1. Run only from a trusted checkout. Any failed or unavailable gate
returns nonzero; this is not a replacement for GitHub's required checks.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

import yaml

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github/workflows/ci.yml"
# Do not inherit Stripe, database, LLM, cloud, or other application credentials.
ENV = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT") if k in os.environ}
ENV.update({"ENVIRONMENT": "test", "DATABASE_URL": "sqlite:///:memory:", "PYTHONPATH": str(ROOT),
            "AUTH_JWT_SECRET": uuid.uuid4().hex + uuid.uuid4().hex})


def run(command: list[str], *, cwd: Path = ROOT, env: dict[str, str] | None = None) -> None:
    subprocess.run(command, cwd=cwd, env=env or ENV, check=True)


def run_step(step: dict, command: str | None = None) -> None:
    print(f"\n== {step.get('name', 'CI step')} ==", flush=True)
    step_env = {**ENV, **{key: str(value) for key, value in step.get("env", {}).items()}}
    run(["bash", "-euo", "pipefail", "-c", command or step["run"]],
        cwd=ROOT / step.get("working-directory", "."), env=step_env)


def main() -> None:
    if any((ROOT / path).exists() for path in (".env", "backend/.env", "web/.env", "web/.env.local", "web/.env.production", "web/.env.production.local")):
        raise SystemExit("BLOCKED: run in a clean worktree without application .env files")
    for tool in ("python", "npm", "npx", "flutter", "docker", "gitleaks", "bash"):
        if not shutil.which(tool):
            raise SystemExit(f"BLOCKED: required CI prerequisite not installed: {tool}")
    if subprocess.check_output(["gitleaks", "version"], env=ENV, text=True).strip().lstrip("v") != "8.30.1":
        raise SystemExit("BLOCKED: the CI-pinned Gitleaks version is required")
    endpoint = subprocess.check_output(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], env=ENV, text=True).strip()
    if not endpoint.startswith(("unix://", "npipe://")):
        raise SystemExit("BLOCKED: a local Docker engine is required, not a remote host")
    jobs = yaml.safe_load(CI.read_text())["jobs"]
    # A fresh disposable PostgreSQL container bound to localhost only. Never
    # connect to an existing database; Docker fails if the CI port is occupied.
    container = "avenqo-prepush-" + uuid.uuid4().hex[:12]
    run(["docker", "run", "--rm", "-d", "--name", container,
         "-p", "127.0.0.1:5432:5432", "-e", "POSTGRES_USER=postgres",
         "-e", "POSTGRES_PASSWORD=test-only-password", "-e", "POSTGRES_DB=availability_test",
         "postgres:16-alpine"])
    try:
        for _ in range(60):
            if subprocess.run(["docker", "exec", container, "pg_isready", "-U", "postgres", "-d", "availability_test"], env=ENV, stdout=subprocess.DEVNULL).returncode == 0:
                break
            time.sleep(1)
        else:
            raise SystemExit("FAIL: disposable PostgreSQL not ready")
        run(["docker", "exec", container, "createdb", "-U", "postgres", "rotation_test_ci"])
        for job_name in ("frontend-web", "backend", "frontend-flutter", "railway-cron-images", "security-incident-guard"):
            for step in jobs[job_name]["steps"]:
                if "run" not in step:
                    continue
                name = step.get("name", "")
                # Install commands are prerequisites, not validation gates.
                if name in {"Install dependencies", "Install backend dependencies"}:
                    continue
                if name == "Verify pinned secret scanner and inspect current tree":
                    run(["gitleaks", "dir", ".", "--config", ".gitleaks.toml", "--redact=100"])
                    run(["python", "scripts/check_secrets.py"])
                    continue
                if name == "Verify connector re-encryption and PostgreSQL login transition":
                    # Use the exact pytest gate, without re-installing the already
                    # required CI dependency set or running privileged apt locally.
                    command = next(line for line in step["run"].splitlines() if line.startswith("python -m pytest "))
                    run_step(step, command)
                    continue
                run_step(step)
        run(["python", "-m", "pytest", "tests/backend/test_account_settings_and_lifecycle.py", "-q"])
    finally:
        subprocess.run(["docker", "stop", container], env=ENV, check=False)
    print("Local CI-equivalent gates passed; remote required checks still pending.")


if __name__ == "__main__":
    main()
