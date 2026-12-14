"""Minimal GitHub REST client for the one-branch/one-PR-per-mission flow.

Only four calls exist: find a PR by head branch, create a PR, read a PR, merge a PR bound to an exact head sha.
There is no endpoint to push, delete refs, change branch protection or bypass required reviews: a merge is
attempted through the normal merge API, so GitHub's own branch protection and required checks stay in charge.
The token comes from the environment, is only ever sent to the validated API base and is never logged.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .publish_guard import PublishRefused, check_api_base, settings
from .scrub import scrub_secrets

PR_URL_RE = re.compile(r"^https://github\.com/[A-Za-z0-9._\-]+/[A-Za-z0-9._\-]+/pull/\d+$")


class GitHubApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"GitHub API {status}: {message}")
        self.status = status
        self.message = message


class NotConfigured(Exception):
    pass


class GitHubApi:
    def __init__(self, api_base: str, token_env: str = "PMC_GITHUB_TOKEN", timeout: float = 20.0) -> None:
        self.api_base = check_api_base(api_base)
        self.token_env, self.timeout = token_env, timeout

    @classmethod
    def from_cfg(cls, cfg: dict[str, Any]) -> "GitHubApi":
        s = settings(cfg)
        return cls(s["github_api_base"], s["github_token_env"])

    def configured(self) -> bool:
        return bool(os.environ.get(self.token_env))

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        token = os.environ.get(self.token_env)
        if not token:
            raise NotConfigured(f"{self.token_env} is not set")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.api_base + path, data=data, method=method, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "pmc-ai-engineering", **({"Content-Type": "application/json"} if data else {})})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read(2_000_000)
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as exc:
            try:
                msg = json.loads(exc.read(20_000).decode("utf-8", "replace")).get("message", "")
            except (ValueError, OSError):
                msg = ""
            raise GitHubApiError(exc.code, scrub_secrets(str(msg))[:300]) from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise GitHubApiError(0, f"transport error: {type(exc).__name__}") from exc

    @staticmethod
    def _norm(pr: dict[str, Any]) -> dict[str, Any]:
        url = pr.get("html_url") or ""
        return {"number": int(pr["number"]), "url": url if PR_URL_RE.match(url) else None, "state": pr.get("state"),
                "merged": bool(pr.get("merged") or pr.get("merged_at")), "draft": bool(pr.get("draft")),
                "head_sha": (pr.get("head") or {}).get("sha"), "head_ref": (pr.get("head") or {}).get("ref"),
                "base_ref": (pr.get("base") or {}).get("ref"), "merge_commit_sha": pr.get("merge_commit_sha")}

    def find_pr(self, github_repo: str, branch: str) -> dict[str, Any] | None:
        owner = github_repo.split("/", 1)[0]
        q = urllib.parse.urlencode({"head": f"{owner}:{branch}", "state": "all", "per_page": "5"})
        prs = self._request("GET", f"/repos/{github_repo}/pulls?{q}")
        prs = [p for p in prs if (p.get("head") or {}).get("ref") == branch]
        if not prs:
            return None
        prs.sort(key=lambda p: (p.get("state") == "open", int(p["number"])), reverse=True)
        return self._norm(prs[0])

    def create_pr(self, github_repo: str, *, title: str, body: str, head: str, base: str, draft: bool = False) -> dict[str, Any]:
        if base in ("main", "master"):
            raise PublishRefused("pull requests may never target main/master")
        return self._norm(self._request("POST", f"/repos/{github_repo}/pulls", {
            "title": scrub_secrets(title)[:200], "body": scrub_secrets(body)[:60_000], "head": head, "base": base,
            "draft": draft, "maintainer_can_modify": False}))

    def get_pr(self, github_repo: str, number: int) -> dict[str, Any]:
        return self._norm(self._request("GET", f"/repos/{github_repo}/pulls/{int(number)}"))

    def merge_pr(self, github_repo: str, number: int, *, sha: str, method: str, title: str) -> dict[str, Any]:
        """Merge only if the PR head is still exactly `sha` (GitHub rejects with 409 otherwise)."""
        res = self._request("PUT", f"/repos/{github_repo}/pulls/{int(number)}/merge", {
            "sha": sha, "merge_method": method, "commit_title": scrub_secrets(title)[:200]})
        return {"merged": bool(res.get("merged")), "sha": res.get("sha")}
