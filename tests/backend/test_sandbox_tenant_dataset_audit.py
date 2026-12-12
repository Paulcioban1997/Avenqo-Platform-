import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "sandbox_tenant_dataset_audit_readonly.py"


def _run(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    clean = {k: v for k, v in os.environ.items() if not k.startswith("AVENQO_AUDIT_")}
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--name", "Ero"], env={**clean, **env}, capture_output=True, text=True, timeout=60
    )


def test_refuses_without_explicit_sandbox_target() -> None:
    result = _run({"AVENQO_AUDIT_DATABASE_URL": "postgresql://user:test-only-password@sandbox-db.internal/x"})
    assert result.returncode == 2
    assert "AVENQO_AUDIT_TARGET=sandbox" in result.stderr


def test_refuses_production_looking_host_and_never_echoes_credentials() -> None:
    result = _run({"AVENQO_AUDIT_TARGET": "sandbox", "AVENQO_AUDIT_DATABASE_URL": "postgresql://user:test-only-password@db.avenqo.ca/x"})
    assert result.returncode == 2
    assert "test-only-password" not in result.stdout + result.stderr


def test_local_target_requires_localhost() -> None:
    result = _run({"AVENQO_AUDIT_TARGET": "local", "AVENQO_AUDIT_DATABASE_URL": "postgresql://user:test-only-password@sandbox-db.internal/x"})
    assert result.returncode == 2
