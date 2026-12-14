"""GitHub CI state for a commit (GET only). Token comes from the environment, never from missions."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


def summarize_check_runs(payload: dict[str, Any], ignore_patterns: list[str]) -> dict[str, Any]:
    runs = payload.get("check_runs", [])
    ign = [p.lower() for p in ignore_patterns]
    relevant, ignored = [], []
    for r in runs:
        (ignored if any(p in r.get("name", "").lower() for p in ign) else relevant).append(r)
    failing = [r["name"] for r in relevant if r.get("status") == "completed" and r.get("conclusion") not in ("success", "neutral", "skipped")]
    pending = [r["name"] for r in relevant if r.get("status") != "completed"]
    state = "failure" if failing else "pending" if pending or not relevant else "success"
    return {"state": state, "failing": failing, "pending": pending, "ignored": [r["name"] for r in ignored], "total": len(runs)}


def ci_state(github_repo: str, sha: str, ignore_patterns: list[str], *, api_base: str = "https://api.github.com",
             token_env: str = "PMC_GITHUB_TOKEN", timeout: float = 20.0) -> dict[str, Any]:
    token = os.environ.get(token_env)
    if not token:
        return {"state": "unknown", "reason": f"{token_env} not set"}
    req = urllib.request.Request(f"{api_base}/repos/{github_repo}/commits/{sha}/check-runs?per_page=100",
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                          "User-Agent": "pmc-ai-engineering"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return summarize_check_runs(json.loads(r.read().decode()), ignore_patterns)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return {"state": "unknown", "reason": f"GitHub API error: {type(exc).__name__}"}
