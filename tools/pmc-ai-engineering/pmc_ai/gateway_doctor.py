"""Local doctor for ChatGPT Plus → n8n MCP → mission015 bridge → V4.

Checks only loopback services. Never prints secrets. Sandbox only.

Public surface (when tunnel is up): n8n :5678 MCP paths only.
Private forever: :8772 (bridge), :8773 (V4 MCP), :11434 (Ollama).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from . import __version__

# Paths that may be published via HTTPS to n8n (MCP + OAuth discovery only).
N8N_PUBLIC_PATH_PREFIXES = (
    "/mcp-server/",
    "/mcp-oauth/",
    "/.well-known/",
)

PRIVATE_PORTS = {
    "bridge_mission015": 8772,
    "v4_mcp": 8773,
    "ollama": 11434,
}


def _get(url: str, timeout_s: float = 3.0) -> tuple[int, dict[str, Any] | str]:
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as r:
            raw = r.read().decode(errors="replace")
            try:
                return r.status, json.loads(raw)
            except json.JSONDecodeError:
                return r.status, raw[:200]
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, raw[:200]
    except Exception as exc:  # noqa: BLE001
        return 0, f"{type(exc).__name__}: {exc}"


def _post(url: str, timeout_s: float = 3.0) -> tuple[int, dict[str, Any] | str]:
    req = urllib.request.Request(url, data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, raw[:200]
    except Exception as exc:  # noqa: BLE001
        return 0, f"{type(exc).__name__}: {exc}"


def run_doctor(*, n8n: str = "http://127.0.0.1:5678", bridge: str = "http://127.0.0.1:8772",
               v4: str = "http://127.0.0.1:8773") -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def add(name: str, status: str, detail: Any) -> None:
        checks.append({"name": name, "status": status, "detail": detail})

    # n8n
    code, body = _get(n8n.rstrip("/") + "/healthz")
    add("n8n_healthz", "PASS" if code == 200 else "FAIL", {"http": code, "body": body})
    code, body = _get(n8n.rstrip("/") + "/mcp-server/http")
    # Unauthenticated challenge is expected (auth required).
    add("n8n_mcp_challenge", "PASS" if code == 401 else ("FAIL" if code == 0 else "WARN"),
        {"http": code, "expect": "401 Bearer challenge without token", "body": body if code else body})
    code, body = _get(n8n.rstrip("/") + "/.well-known/oauth-authorization-server")
    add("n8n_oauth_as", "PASS" if code == 200 else "FAIL", {"http": code})

    # bridge (private)
    code, body = _get(bridge.rstrip("/") + "/healthz")
    add("bridge_healthz", "PASS" if code == 200 and isinstance(body, dict) and body.get("service") == "pmc-mission015-bridge" else "FAIL",
        {"http": code, "body": body, "port_private": PRIVATE_PORTS["bridge_mission015"]})
    code, body = _post(bridge.rstrip("/") + "/mission015")
    add("bridge_auth_required", "PASS" if code == 401 else "FAIL",
        {"http": code, "expect": "401 without bearer", "port_private": PRIVATE_PORTS["bridge_mission015"]})

    # V4 (private)
    code, body = _get(v4.rstrip("/") + "/healthz")
    ok_v4 = code == 200 and isinstance(body, dict) and body.get("service") == "pmc-ai-engineering"
    add("v4_healthz", "PASS" if ok_v4 else "FAIL",
        {"http": code, "body": body if isinstance(body, dict) else body, "port_private": PRIVATE_PORTS["v4_mcp"]})
    code, body = _post(v4.rstrip("/") + "/mcp")
    add("v4_mcp_auth_required", "PASS" if code == 401 else "FAIL",
        {"http": code, "expect": "401 without bearer", "port_private": PRIVATE_PORTS["v4_mcp"]})
    code, _ = _get(v4.rstrip("/") + "/.well-known/oauth-authorization-server")
    add("v4_oauth_well_known", "PASS" if code == 404 else "WARN",
        {"http": code, "note": "404 expected while ChatGPT uses n8n OAuth; enable only for direct V4 custom MCP"})

    failed = sum(1 for c in checks if c["status"] == "FAIL")
    return {
        "ok": failed == 0,
        "version": __version__,
        "architecture": {
            "primary_ingress": "OpenAI Secure MCP Tunnel → localhost:5678/mcp-server/http",
            "public_when_tunneled": "n8n :5678 MCP+OAuth paths only (no new public hostname; V4 never published)",
            "public_path_prefixes": list(N8N_PUBLIC_PATH_PREFIXES),
            "never_public": ["n8n editor /", ":8772 bridge", ":8773 V4 MCP", ":11434 Ollama"],
            "chat_path": "ChatGPT Plus → Secure MCP Tunnel → n8n /mcp-server/http → PMCAutonomous015 → :8772/mission015 → :8773/mcp",
            "cloudflared": "fallback unused while Secure MCP Tunnel is green",
        },
        "checks": checks,
        "fail_count": failed,
    }
