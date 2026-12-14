"""QA runner: executes only profiles defined in the LOCAL config (mission can only pick a name)."""
from __future__ import annotations

import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .scrub import scrub_secrets

ENV_ALLOW = ("PATH", "SYSTEMROOT", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "LANG",
             "PYTHONIOENCODING", "NODE_ENV", "CI", "VIRTUAL_ENV", "PYTHONPATH")


def run_profile(steps: list[dict[str, Any]], cwd: Path, *, output_chars: int = 6000) -> dict[str, Any]:
    results = []
    ok = True
    for step in steps:
        argv = [sys.executable if a == "{python}" else a for a in step["argv"]]
        env = {k: v for k, v in os.environ.items() if k in ENV_ALLOW}
        env.update({"PYTHONIOENCODING": "utf-8", "CI": "1", **{k: str(v) for k, v in step.get("env", {}).items()}})
        for name in step.get("env_random", []):
            env[str(name)] = secrets.token_urlsafe(32)
        t0 = time.monotonic()
        try:
            cp = subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=float(step.get("timeout_s", 600)), env=env, shell=False)
            code, out, timed_out = cp.returncode, (cp.stdout or "") + (cp.stderr or ""), False
        except subprocess.TimeoutExpired as exc:
            code, out, timed_out = -1, f"TIMEOUT after {exc.timeout}s", True
        except FileNotFoundError:
            code, out, timed_out = 127, f"command not found: {argv[0]}", False
        passed = code == 0
        ok = ok and passed
        results.append({"name": step.get("name", argv[0]), "argv": argv, "exit_code": code, "passed": passed,
                        "timed_out": timed_out, "seconds": round(time.monotonic() - t0, 2),
                        "output_tail": scrub_secrets(out)[-output_chars:]})
        if not passed and not step.get("continue_on_failure", False):
            break
    return {"passed": ok, "steps": results}
