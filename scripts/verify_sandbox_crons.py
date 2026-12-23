#!/usr/bin/env python3
"""Read-only verification of the two Railway SANDBOX cron services.

Standard library only; no token, no secret, no database. Safe to run any number of times.

  python scripts/verify_sandbox_crons.py --offline          # repository audit only
  python scripts/verify_sandbox_crons.py --expect-sha ba188fc1

Online checks (default base URL = the public Sandbox API):
  1. /api/v1/health reports ``environment=sandbox`` (anything else aborts the script);
  2. /api/v1/ready reports database and migrations ``ok``;
  3. both ``/internal/*`` trigger routes exist and refuse an invalid scheduler token with
     401 (404 = wrong path, 503 = API has no scheduler token configured, 200 = auth is open).

What this cannot prove: that the Railway cron services themselves ran. Only their Railway
deployment logs show the ``AVENQO_CRON_RESULT ... status=ok`` line; see
docs/railway-sandbox-crons.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = "https://avenqo-platform-sandbox.up.railway.app"
INVALID_TOKEN = "avenqo-verification-probe-invalid-token"
CRONS = {
    "avenqo-connector-ai-cron": {
        "config": "backend/railway.connector-ai-cron.json",
        "dockerfile": "backend/Dockerfile.connector-ai-cron",
        "module": "backend.app.services.connector_ai_cron_trigger",
        "schedule": "*/5 * * * *",
        "route": "/internal/connector-ai/evaluate",
    },
    "avenqo-commerce-reconciliation-cron": {
        "config": "backend/railway.commerce-cron.json",
        "dockerfile": "backend/Dockerfile.commerce-cron",
        "module": "backend.app.services.commerce_reconciliation_cron_trigger",
        "schedule": "*/15 * * * *",
        "route": "/internal/commerce/reconcile",
    },
}

Results = list[tuple[str, bool, str]]


def _record(results: Results, name: str, ok: bool, detail: str) -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)


def audit_repository(results: Results) -> None:
    root_config = json.loads((ROOT / "railway.json").read_text(encoding="utf-8"))
    _record(
        results,
        "root railway.json is the API config (must NOT be used by a cron)",
        "uvicorn" in root_config["deploy"]["startCommand"] and "cronSchedule" not in root_config["deploy"],
        "start=uvicorn, no cronSchedule",
    )
    for service, cron in CRONS.items():
        config = json.loads((ROOT / cron["config"]).read_text(encoding="utf-8"))
        dockerfile = (ROOT / cron["dockerfile"]).read_text(encoding="utf-8")
        deploy = config["deploy"]
        problems = []
        if config["build"]["dockerfilePath"] != cron["dockerfile"]:
            problems.append("dockerfilePath")
        if deploy["startCommand"] != f"python -m {cron['module']}":
            problems.append("startCommand")
        if deploy["cronSchedule"] != cron["schedule"]:
            problems.append("cronSchedule")
        if deploy["restartPolicyType"] != "NEVER":
            problems.append("restartPolicyType")
        if "healthcheckPath" in deploy:
            problems.append("healthcheckPath")
        if "requirements.txt" in dockerfile or "USER 65532" not in dockerfile:
            problems.append("dockerfile")
        missing = [
            p
            for p in config["build"]["watchPatterns"]
            if not ((ROOT / p.split("*", 1)[0]).is_dir() if "*" in p else (ROOT / p).is_file())
        ]
        if missing:
            problems.append(f"watchPatterns missing {missing}")
        _record(results, f"{service} config-as-code", not problems, ", ".join(problems) or f"{cron['schedule']} NEVER-restart")
    iac = (ROOT / ".railway" / "sandbox-crons.railway.ts").read_text(encoding="utf-8")
    _record(
        results,
        "IaC file declares both crons as a named, variable-unmanaged partial",
        all(name in iac for name in CRONS) and "managed: false" in iac and "export const partial" in iac,
        ".railway/sandbox-crons.railway.ts",
    )


def _request(url: str, *, method: str = "GET", headers: dict[str, str] | None = None, timeout: int = 20):
    data = b"{}" if method == "POST" else None
    request = Request(url, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except HTTPError as exc:
        return exc.code, {}


def audit_api(results: Results, base_url: str, expect_sha: str | None) -> bool:
    base = base_url.rstrip("/")
    try:
        status, health = _request(f"{base}/api/v1/health")
    except (URLError, TimeoutError, OSError) as exc:
        _record(results, "API health reachable", False, type(exc).__name__)
        return False
    environment = str(health.get("environment", "unknown"))
    _record(results, "API health", status == 200 and environment == "sandbox", f"http={status} environment={environment} git_sha={str(health.get('git_sha', ''))[:12]}")
    if environment != "sandbox":
        print("ABORT: target is not the Sandbox API; no other request is sent.")
        return False
    if expect_sha:
        sha = str(health.get("git_sha", ""))
        _record(results, "API runs the expected commit", sha.startswith(expect_sha), f"expected={expect_sha} live={sha[:12]}")
    status, ready = _request(f"{base}/api/v1/ready")
    _record(
        results,
        "API ready",
        status == 200 and ready.get("database") == "ok" and ready.get("migrations") == "ok",
        f"http={status} database={ready.get('database')} migrations={ready.get('migrations')}",
    )
    for service, cron in CRONS.items():
        status, _ = _request(
            f"{base}{cron['route']}", method="POST", headers={"X-Avenqo-Scheduler-Token": INVALID_TOKEN}
        )
        hint = {404: "route missing", 503: "API scheduler token not configured", 200: "AUTH OPEN"}.get(status, "")
        _record(results, f"{service} route rejects an invalid token", status == 401, f"http={status} {hint}".strip())
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--expect-sha", help="commit prefix the Sandbox API must report")
    parser.add_argument("--offline", action="store_true", help="repository audit only")
    args = parser.parse_args()

    results: Results = []
    audit_repository(results)
    if not args.offline:
        audit_api(results, args.base_url, args.expect_sha)
    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
