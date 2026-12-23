from __future__ import annotations

import copy
import os
import re
from pathlib import Path
from typing import Any

from . import oauth, publish_guard
from .util import load_json_file

DEFAULTS: dict[str, Any] = {
    "data_dir": "./data",
    "repos": {},
    "qa_profiles": {},
    "models": [],
    "providers": {
        "ollama": {"base_url": "http://127.0.0.1:11434", "timeout_s": 600, "num_ctx": 8192, "keep_alive": "5m"},
        "external": {},
    },
    "routing": {"external_min_size": "L"},
    "ports": {"mcp": 8772, "watch": [8768, 8769, 8770, 8771]},
    "sandbox": {
        "backend_url": "https://avenqo-platform-sandbox.up.railway.app",
        "frontend_url": "https://avenqo-sandbox-web.onrender.com",
        "allowed_hosts": ["avenqo-platform-sandbox.up.railway.app", "avenqo-sandbox-web.onrender.com"],
    },
    "publish": {"remote": "origin", "branch_prefix": "pmc-ai/", "environment": "sandbox", "deploy_mode": "pr_merge",
                "allow_direct_integration_push": False, "merge_method": "squash", "approval_ttl_s": 3600, "max_merge_polls": 30,
                "pr_draft": False, "github_api_base": "https://api.github.com", "github_token_env": "PMC_GITHUB_TOKEN"},
    "limits": {"max_diff_lines": 1500, "edit_repair_rounds": 2, "lease_seconds": 900, "max_attempts": 3,
               "context_tokens": 6000, "context_time_s": 10, "qa_output_chars": 6000},
    "protected_paths": [".github/workflows/*", ".env*", "alembic/versions/*", "tools/pmc-ai-engineering/*"],
    "ci": {"ignore_check_patterns": ["vercel"]},
    "engines": {"enabled": False},
}

FORBIDDEN_HOSTS = ("avenqo.ca", "api.avenqo.ca", "www.avenqo.ca", "fisqora")


class ConfigError(Exception):
    pass


def _merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ("repos", "qa_profiles"):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def validate(cfg: dict[str, Any]) -> dict[str, Any]:
    for alias, r in cfg["repos"].items():
        if not re.fullmatch(r"[A-Za-z0-9._\-]{1,60}", alias):
            raise ConfigError(f"bad repo alias {alias!r}")
        for k in ("path", "base_ref", "integration_branch", "github_repo"):
            if not r.get(k):
                raise ConfigError(f"repos.{alias}.{k} is required")
        if r["integration_branch"] in ("main", "master"):
            raise ConfigError("deploy target may never be main/master (Sandbox integration branch only)")
    for name, steps in cfg["qa_profiles"].items():
        if not isinstance(steps, list) or not steps:
            raise ConfigError(f"qa_profiles.{name} must be a non-empty list")
        for s in steps:
            if not (isinstance(s.get("argv"), list) and s["argv"] and all(isinstance(a, str) for a in s["argv"])):
                raise ConfigError(f"qa_profiles.{name}: argv must be a list of strings")
    for h in cfg["sandbox"]["allowed_hosts"]:
        if any(f in h.lower() for f in FORBIDDEN_HOSTS) and "sandbox" not in h.lower():
            raise ConfigError(f"production host not allowed: {h}")
    try:
        publish_guard.validate_config(cfg)
    except publish_guard.PublishRefused as exc:
        raise ConfigError(f"publish policy: {exc}") from exc
    try:
        oauth.validate_config(cfg)
    except ValueError as exc:
        raise ConfigError(f"mcp auth: {exc}") from exc
    return cfg


def load_config(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    p = path or os.environ.get("PMC_AI_CONFIG")
    raw: dict[str, Any] = {}
    base_dir = Path.cwd()
    if p:
        pp = Path(p)
        raw = load_json_file(pp)
        base_dir = pp.parent
    cfg = validate(_merge(DEFAULTS, raw))
    data_dir = Path(cfg["data_dir"])
    if not data_dir.is_absolute():
        data_dir = (base_dir / data_dir).resolve()
    cfg["data_dir"] = str(data_dir)
    for r in cfg["repos"].values():
        rp = Path(r["path"])
        if not rp.is_absolute():
            r["path"] = str((base_dir / rp).resolve())
    return cfg
