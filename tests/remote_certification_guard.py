"""Guards that keep Phase 8/9 suites off Production unless explicitly opted in."""

from __future__ import annotations

import os
from urllib.parse import urlparse

import pytest

PRODUCTION_HOSTS = frozenset({
    "avenqo.ca",
    "www.avenqo.ca",
    "api.avenqo.ca",
    "sandbox.avenqo.ca",
})


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def refuse_production_url(url: str) -> None:
    host = host_of(url)
    if host in PRODUCTION_HOSTS or host.endswith(".avenqo.ca"):
        raise RuntimeError(f"remote certification refused for host {host}")


def require_remote_opt_in(flag: str) -> None:
    if os.environ.get(flag) != "1":
        pytest.skip(f"{flag}=1 is required before any remote certification call")


def guarded_url(env_name: str, fallback: str = "") -> str:
    value = os.environ.get(env_name, fallback).strip()
    if value:
        refuse_production_url(value)
    return value
