"""Unit tests for gateway_doctor (mocked HTTP)."""
from __future__ import annotations

import json
from pathlib import Path

from pmc_ai.cli import main
from pmc_ai.gateway_doctor import N8N_PUBLIC_PATH_PREFIXES, PRIVATE_PORTS, run_doctor


def test_public_path_prefixes_exclude_editor_root() -> None:
    assert "/mcp-server/" in N8N_PUBLIC_PATH_PREFIXES
    assert "/mcp-oauth/" in N8N_PUBLIC_PATH_PREFIXES
    assert "/" not in N8N_PUBLIC_PATH_PREFIXES
    assert PRIVATE_PORTS["bridge_mission015"] == 8772
    assert PRIVATE_PORTS["v4_mcp"] == 8773
    assert PRIVATE_PORTS["ollama"] == 11434


def test_cloudflared_example_denies_editor() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = (root / "config" / "cloudflared.n8n-mcp-only.example.yml").read_text(encoding="utf-8")
    assert "path: /mcp-server/*" in cfg
    assert "path: /.well-known/*" in cfg
    assert "path: /mcp-oauth/*" in cfg
    assert "http_status:404" in cfg
    assert "8772" in cfg and "8773" in cfg and "11434" in cfg
    assert "FALLBACK" in cfg or "fallback" in cfg.lower()
    assert "Secure MCP Tunnel" in cfg
    assert "Never the editor" in cfg or "never" in cfg.lower()


def test_run_doctor_all_pass(monkeypatch) -> None:
    responses = {
        "http://127.0.0.1:5678/healthz": (200, {"status": "ok"}),
        "http://127.0.0.1:5678/mcp-server/http": (401, {"error": "unauthorized"}),
        "http://127.0.0.1:5678/.well-known/oauth-authorization-server": (200, {"issuer": "x"}),
        "http://127.0.0.1:8772/healthz": (200, {"service": "pmc-mission015-bridge", "ok": True}),
        "http://127.0.0.1:8772/mission015": (401, {"error": "unauthorized"}),
        "http://127.0.0.1:8773/healthz": (200, {"service": "pmc-ai-engineering", "ok": True}),
        "http://127.0.0.1:8773/mcp": (401, {"error": "unauthorized"}),
        "http://127.0.0.1:8773/.well-known/oauth-authorization-server": (404, "not found"),
    }

    def fake_get(url: str, timeout_s: float = 3.0):
        return responses[url]

    def fake_post(url: str, timeout_s: float = 3.0):
        return responses[url]

    monkeypatch.setattr("pmc_ai.gateway_doctor._get", fake_get)
    monkeypatch.setattr("pmc_ai.gateway_doctor._post", fake_post)
    report = run_doctor()
    assert report["ok"] is True
    assert report["fail_count"] == 0
    assert "n8n :5678" in report["architecture"]["public_when_tunneled"]
    assert "Secure MCP Tunnel" in report["architecture"]["primary_ingress"]
    assert ":8772 bridge" in report["architecture"]["never_public"]
    assert ":8773 V4 MCP" in report["architecture"]["never_public"]


def test_cli_doctor_exit_codes(capsys, monkeypatch) -> None:
    monkeypatch.setattr(
        "pmc_ai.gateway_doctor.run_doctor",
        lambda **_: {"ok": False, "fail_count": 1, "checks": [], "architecture": {}},
    )
    assert main(["doctor-chatgpt-gateway"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False

    monkeypatch.setattr(
        "pmc_ai.gateway_doctor.run_doctor",
        lambda **_: {"ok": True, "fail_count": 0, "checks": [], "architecture": {}},
    )
    assert main(["doctor-chatgpt-gateway"]) == 0
