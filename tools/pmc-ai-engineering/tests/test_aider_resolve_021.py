"""Mission 021: Aider discovery must survive missing PATH and AppLocker-blocked aider.exe."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from pmc_ai.engines.adapters import AiderEngine
from pmc_ai.engines.common import resolve_aider_argv, resolve_binary


def test_plain_resolve_binary_misses_when_not_on_path(monkeypatch):
    monkeypatch.delenv("PMC_AIDER_BIN", raising=False)
    monkeypatch.setattr("pmc_ai.engines.common.shutil.which", lambda _n: None)
    assert resolve_binary(None, "PMC_AIDER_BIN", ("aider",)) is None


def test_resolve_aider_argv_finds_known_install_or_module(monkeypatch, tmp_path):
    """With PATH empty, discovery still finds a probed launcher (real install or python -m)."""
    monkeypatch.delenv("PMC_AIDER_BIN", raising=False)
    monkeypatch.delenv("PMC_AIDER_PYTHON", raising=False)
    monkeypatch.setattr("pmc_ai.engines.common.shutil.which", lambda _n: None)

    launch = resolve_aider_argv(None, "PMC_AIDER_BIN", {})
    # On the MSI host the dedicated/live aider envs exist; elsewhere this may be None.
    home = Path(os.environ.get("USERPROFILE") or "")
    known = [
        home / "PMC-AI-Engineering-V4" / "venv-aider" / "Scripts" / "aider.exe",
        home / "PMC-AI-Engineering" / "aider-env" / "Scripts" / "python.exe",
    ]
    if any(p.is_file() for p in known):
        assert launch, "expected resolve_aider_argv to find a known Aider install"
        assert launch[0].lower().endswith("aider.exe") or (len(launch) >= 3 and launch[1:3] == ["-m", "aider"])
    else:
        pytest.skip("no known Aider install on this host")


def test_aider_engine_detect_available_on_msi():
    home = Path(os.environ.get("USERPROFILE") or "")
    if not (home / "PMC-AI-Engineering-V4" / "venv-aider" / "Scripts" / "aider.exe").is_file() and not (
        home / "PMC-AI-Engineering" / "aider-env" / "Scripts" / "python.exe"
    ).is_file():
        pytest.skip("no known Aider install on this host")
    cfg = {
        "models": ["qwen2.5-coder:7b"],
        "endpoint": {"kind": "ollama", "base_url": "http://127.0.0.1:11434", "local": True},
        "python": str(home / "PMC-AI-Engineering" / "aider-env" / "Scripts" / "python.exe"),
    }
    av = AiderEngine(cfg, installed=lambda: {"qwen2.5-coder:7b", "qwen3:8b"}).detect(force=True)
    assert av.available, av.reason
    assert av.argv_prefix
    assert av.version
