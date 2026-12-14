"""Publication policy: AVENQO Sandbox only, one branch + one PR per mission, approvals bound to commit/mission/environment.

Everything here is pure policy (no network, no git). It is called by config validation, the approval module,
the orchestrator (publish/deploy stages) and the MCP server, so a refused target is refused at every layer.
"""
from __future__ import annotations

import fnmatch
import re
from typing import Any
from urllib.parse import urlparse

ENVIRONMENT = "sandbox"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9._\-]{1,100}/[A-Za-z0-9._\-]{1,100}$")

# Branches that must never be a push or merge target of this tool, whatever the config says.
PRODUCTION_BRANCH_PATTERNS = ("main", "master", "prod", "prod/*", "prod-*", "production", "production/*", "production-*",
                              "live", "stable", "release/*", "releases/*", "promotion/*", "hotfix/*")
# Refs a mission branch may never use (the integration branch of each repo is added at runtime).
ALWAYS_PROTECTED = ("main", "master", "integration/*", "promotion/*", "release/*", "releases/*", "hotfix/*", "prod", "prod/*",
                    "prod-*", "production", "production/*", "production-*", "live", "stable")
FORBIDDEN_MARKERS = ("fisqora", "production")
LOOPBACK = ("127.0.0.1", "localhost", "::1")

DEFAULT_PUBLISH: dict[str, Any] = {
    "remote": "origin",
    "branch_prefix": "pmc-ai/",
    "environment": ENVIRONMENT,
    "deploy_mode": "pr_merge",
    "allow_direct_integration_push": False,
    "merge_method": "squash",
    "approval_ttl_s": 3600,
    "max_merge_polls": 30,
    "pr_draft": False,
    "github_api_base": "https://api.github.com",
    "github_token_env": "PMC_GITHUB_TOKEN",
}


class PublishRefused(PermissionError):
    """A publication/approval request violates the Sandbox-only policy."""


def settings(cfg: dict[str, Any]) -> dict[str, Any]:
    return {**DEFAULT_PUBLISH, **cfg.get("publish", {})}


def check_environment(environment: str | None) -> str:
    env = (environment or ENVIRONMENT).strip().lower()
    if env != ENVIRONMENT:
        raise PublishRefused(f"environment {env[:30]!r} refused: AVENQO Sandbox only (Production and FISQORA are never valid targets)")
    return env


def is_production_branch(branch: str) -> bool:
    return any(fnmatch.fnmatch(branch.lower(), p) for p in PRODUCTION_BRANCH_PATTERNS)


def check_repo_target(github_repo: str, integration_branch: str) -> None:
    if not GITHUB_REPO_RE.match(github_repo or ""):
        raise PublishRefused(f"invalid github_repo {github_repo!r}")
    low = github_repo.lower()
    if "fisqora" in low:
        raise PublishRefused("FISQORA repositories are never a valid target")
    if is_production_branch(integration_branch or ""):
        raise PublishRefused(f"integration branch {integration_branch!r} looks like a production branch; Sandbox integration branches only")


def check_remote_url(url: str) -> None:
    low = (url or "").lower()
    if any(m in low for m in FORBIDDEN_MARKERS):
        raise PublishRefused("git remote points at a forbidden (production/FISQORA) location")


def protected_patterns(repo_cfg: dict[str, Any] | None = None) -> list[str]:
    pats = list(ALWAYS_PROTECTED)
    if repo_cfg and repo_cfg.get("integration_branch"):
        pats.append(repo_cfg["integration_branch"])
    return pats


def is_protected(branch: str, repo_cfg: dict[str, Any] | None = None) -> bool:
    return any(fnmatch.fnmatch(branch, p) for p in protected_patterns(repo_cfg))


def mission_branch(cfg: dict[str, Any], mission_id: str) -> str:
    prefix = settings(cfg)["branch_prefix"]
    return prefix + mission_id


def check_mission_branch(cfg: dict[str, Any], repo_cfg: dict[str, Any], mission_id: str, branch: str) -> None:
    """A mission may only publish to its own dedicated branch: exactly <prefix><mission-id>."""
    if branch != mission_branch(cfg, mission_id):
        raise PublishRefused(f"branch {branch!r} is not the dedicated branch of mission {mission_id}")
    if is_protected(branch, repo_cfg):
        raise PublishRefused(f"branch {branch!r} is protected")


def check_api_base(url: str) -> str:
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme == "https" and host == "api.github.com":
        return url.rstrip("/")
    if u.scheme == "http" and host in LOOPBACK:
        return url.rstrip("/")
    raise PublishRefused("github_api_base must be https://api.github.com (loopback http is allowed for tests only)")


def target_label(action: str, github_repo: str, branch: str) -> str:
    return f"{action}:{github_repo}:{branch}"


def assert_direct_push_allowed(cfg: dict[str, Any], remote_url: str) -> None:
    """Fast-forwarding the integration branch bypasses PR review/branch protection. Only for local (non-GitHub) remotes."""
    s = settings(cfg)
    if not s["allow_direct_integration_push"]:
        raise PublishRefused("direct push to the integration branch is disabled (publish.allow_direct_integration_push=false); "
                             "deploy goes through the mission pull request")
    host = (urlparse(remote_url).hostname or "").lower() if "://" in remote_url else ""
    if "github.com" in remote_url.lower() or host.endswith("github.com") or remote_url.lower().startswith("git@github.com"):
        raise PublishRefused("direct push to a GitHub integration branch is never allowed: it would bypass review and branch protection")


def validate_config(cfg: dict[str, Any]) -> None:
    s = settings(cfg)
    check_environment(s["environment"])
    if s["deploy_mode"] not in ("pr_merge", "fast_forward"):
        raise PublishRefused("publish.deploy_mode must be 'pr_merge' or 'fast_forward'")
    if s["merge_method"] not in ("squash", "merge", "rebase"):
        raise PublishRefused("publish.merge_method must be squash, merge or rebase")
    prefix = s["branch_prefix"]
    if not re.fullmatch(r"[A-Za-z0-9._\-]+/", prefix or "") or is_production_branch(prefix.rstrip("/")) or prefix.split("/")[0] in ("integration", "promotion", "release"):
        raise PublishRefused(f"publish.branch_prefix {prefix!r} is not a safe dedicated mission prefix")
    if int(s["approval_ttl_s"]) < 30:
        raise PublishRefused("publish.approval_ttl_s must be at least 30")
    check_api_base(s["github_api_base"])
    for alias, repo in cfg.get("repos", {}).items():
        try:
            check_repo_target(repo["github_repo"], repo["integration_branch"])
        except PublishRefused as exc:
            raise PublishRefused(f"repos.{alias}: {exc}") from exc
