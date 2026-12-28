#!/usr/bin/env python3
"""Read-only deployment identity gate; never certify commercial readiness by HTTP 200."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.request import HTTPRedirectHandler, Request, build_opener

TARGETS = {
    "sandbox": (
        "https://avenqo-platform-sandbox.up.railway.app/api/v1/health",
        "https://avenqo-platform-sandbox.up.railway.app/api/v1/ready",
        "https://sandbox.avenqo.ca/api/health",
    ),
    "production": (
        "https://api.avenqo.ca/api/v1/health",
        "https://api.avenqo.ca/api/v1/ready",
        "https://avenqo.ca/api/health",
    ),
}
MAX_RESPONSE = 65536


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_json(url: str) -> dict[str, Any]:
    if url not in {u for urls in TARGETS.values() for u in urls}:
        raise ValueError("unapproved release endpoint")
    req = Request(url, headers={"Accept": "application/json", "Cache-Control": "no-cache"})
    with build_opener(NoRedirect()).open(req, timeout=15) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError("unexpected response status or destination")
        if response.headers.get_content_type() != "application/json":
            raise ValueError("expected JSON")
        data = response.read(MAX_RESPONSE + 1)
    if len(data) > MAX_RESPONSE:
        raise ValueError("response exceeded size limit")
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError("JSON object required")
    return value


def check(environment: str, expected_sha: str,
          fetch: Callable[[str], dict[str, Any]] = read_json) -> dict[str, Any]:
    if environment not in TARGETS:
        raise ValueError("unknown environment")
    if not re.fullmatch(r"[0-9a-f]{40}", expected_sha):
        raise ValueError("expected a full lowercase Git SHA")
    results = []
    for name, url in zip(("backend", "readiness", "frontend"), TARGETS[environment]):
        item: dict[str, Any] = {"service": name, "endpoint": url}
        try:
            value = fetch(url)
            sha = value.get("git_sha")
            item["observed_sha"] = sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha) else "unknown"
            checks = {"exact_sha": sha == expected_sha}
            if name != "readiness":
                checks["environment"] = value.get("environment") == environment
                checks["healthy"] = value.get("status") == "healthy"
            else:
                checks.update({
                    "ready": value.get("status") == "ready",
                    "database": value.get("database") == "ok",
                    "artifact_storage": value.get("artifact_storage") == "ok",
                    "migrations": value.get("migrations") == "ok",
                })
            item["checks"] = checks
            item["status"] = "PASS" if all(checks.values()) else "FAIL"
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            # Never echo response data, headers, credentials or exception messages.
            item["status"] = "BLOCKED"
            item["error_type"] = type(exc).__name__
        results.append(item)
    return {
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "environment": environment,
        "expected_sha": expected_sha,
        "identity_gate": "PASS" if all(i["status"] == "PASS" for i in results) else "NO-GO",
        "scope": "Deployment identity, public readiness and environment only.",
        "not_certified": ["Stripe mode", "AI calls", "tenant and secret separation",
                          "commercial functionality", "security scans", "cron execution",
                          "production authorization"],
        "services": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--environment", choices=tuple(TARGETS), required=True)
    parser.add_argument("--expected-sha", required=True)
    args = parser.parse_args()
    try:
        result = check(args.environment, args.expected_sha)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["identity_gate"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
