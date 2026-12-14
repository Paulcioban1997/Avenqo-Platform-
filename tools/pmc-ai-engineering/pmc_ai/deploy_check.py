"""Read-only Sandbox checks (GET /health, /ready). Production hosts are structurally refused."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .config import FORBIDDEN_HOSTS


class HostNotAllowed(Exception):
    pass


def assert_allowed(url: str, allowed_hosts: list[str]) -> str:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if not host or host not in [h.lower() for h in allowed_hosts]:
        raise HostNotAllowed(f"host not in Sandbox allowlist: {host or url}")
    is_prod = any(f in host for f in FORBIDDEN_HOSTS) or host == "avenqo.ca" or host.endswith(".avenqo.ca")
    if is_prod and not host.startswith("sandbox."):
        raise HostNotAllowed(f"production host refused: {host}")
    return host


def _get(url: str, timeout: float) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "pmc-ai-engineering/4 (read-only)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(20_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except (urllib.error.URLError, TimeoutError) as exc:
        return 0, str(getattr(exc, "reason", exc))


def check_sandbox(cfg: dict[str, Any], expected_sha: str | None = None, timeout: float = 20.0) -> dict[str, Any]:
    sb = cfg["sandbox"]
    allowed = sb["allowed_hosts"]
    out: dict[str, Any] = {"backend": {}, "frontend": {}, "not_checked": [
        "railway logs", "migration history (see /ready 'migrations')", "2 cron services", "database backups"]}
    base = sb["backend_url"].rstrip("/")
    assert_allowed(base, allowed)
    for ep in ("/health", "/ready"):
        code, body = _get(base + ep, timeout)
        parsed: dict[str, Any] = {}
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            pass
        out["backend"][ep] = {"status": code, "body": {k: parsed.get(k) for k in ("status", "database", "migrations", "git_sha", "environment") if k in parsed}}
    sha = out["backend"]["/health"]["body"].get("git_sha")
    out["backend"]["git_sha"] = sha
    if expected_sha:
        out["backend"]["matches_expected"] = bool(sha) and sha.startswith(expected_sha[:12])
    fe = sb["frontend_url"].rstrip("/")
    assert_allowed(fe, allowed)
    code, _ = _get(fe + "/", timeout)
    out["frontend"]["/"] = {"status": code}
    out["healthy"] = (out["backend"]["/health"]["status"] == 200 and out["backend"]["/ready"]["status"] == 200
                      and out["backend"]["/ready"]["body"].get("status") == "ready" and code == 200)
    return out
