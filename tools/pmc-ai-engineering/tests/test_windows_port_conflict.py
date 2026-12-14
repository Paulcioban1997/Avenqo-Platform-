"""Port 8772 conflict resolution of windows/Install-PMC-V4.ps1, driven by a REAL pwsh in the cloud.

The "old service" is a real separate OS process holding a real listening TCP socket (HTTP, PMC-like HTTP, or a raw
TCP listener). The installer must identify its owner (pid, name, redacted command line, healthz signature), never
stop or modify it, pick a free alternative port only with a reversible written config entry, and expose that port
to the MCP / n8n configuration consistently.

NOT covered here (NOT_RUN): Windows owner lookup (Get-NetTCPConnection / Win32_Process), Windows PowerShell 5.1.
"""
import json
import os
import secrets
import socket
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from test_windows_install import (  # noqa: F401  (fixtures: env, bundle)
    PWSH, ROOT, Env, bundle, env, free_port, tree_state, _port_busy,
)

pytestmark = pytest.mark.skipif(PWSH is None, reason="PowerShell (pwsh) not available")

FOREIGN = textwrap.dedent('''
    import argparse, http.server, socket, sys, time
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--token", default="")
    a = ap.parse_args()
    if a.mode == "tcp":
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", a.port))
        s.listen(8)
        held = []
        while True:
            c, _ = s.accept()
            held.append(c)
    body = b'{"service": "legacy-infra"}' if a.mode == "http" else b'{"ok": true, "service": "pmc-legacy-api"}'
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *x):
            pass
    http.server.ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()
''')


class OldService:
    """A real, separate process listening on a real socket (the 'old service')."""

    def __init__(self, tmp: Path, port: int, mode: str):
        self.port = port
        self.token = secrets.token_hex(24)
        script = tmp / "old_service.py"
        script.write_text(FOREIGN, encoding="utf-8")
        self.proc = subprocess.Popen([sys.executable, str(script), "--mode", mode, "--port", str(port), f"--token={self.token}"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            if _port_busy(port):
                return
            time.sleep(0.1)
        self.stop()
        raise RuntimeError("old service did not start")

    def alive(self) -> bool:
        return self.proc.poll() is None and _port_busy(self.port)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=10)


@pytest.fixture
def old(tmp_path):
    started = []

    def make(port, mode="http"):
        svc = OldService(tmp_path, port, mode)
        started.append(svc)
        return svc

    yield make
    for s in started:
        s.stop()


def require_8772():
    if _port_busy(8772):
        pytest.skip("port 8772 is busy on this host; the default-port conflict cannot be staged")


def chosen_port(env_) -> int:
    return json.loads(env_.report.read_text(encoding="utf-8"))["mcp_port"]


@pytest.mark.parametrize("mode,expect", [
    ("http", "HTTP service that is not PMC"),
    ("pmc", "existing PMC/AVENQO service (healthz service=pmc-legacy-api)"),
    ("tcp", "unidentified TCP listener"),
])
def test_dry_run_default_port_conflict_reports_owner_and_picks_free_port(env, bundle, old, mode, expect):
    require_8772()
    env.make_legacy()
    svc = old(8772, mode)
    legacy_before = tree_state(env.legacy)
    r = env.run(*env.bundle_args(bundle), port=False, timeout=240)
    assert r.returncode == 0, r.stdout + r.stderr
    s = env.steps()
    d = s["P-MCP"]["detail"]
    assert s["P-MCP"]["status"] == "PASS" and "CONFLICT on port 8772" in d, d
    assert expect in d, d
    assert f"pid {svc.proc.pid}" in d and "python" in d.lower(), d
    assert "old_service.py" in d and "--token=[REDACTED]" in d, d
    assert "untouched" in d and "-Rollback" in d
    alt = chosen_port(env)
    assert alt not in (8772, 8768, 8769, 8770, 8771) and alt > 8772
    assert not env.root.exists(), "dry-run writes nothing"
    assert tree_state(env.legacy) == legacy_before
    assert svc.alive(), "the old service must never be stopped"
    full = env.report.read_text(encoding="utf-8") + r.stdout
    assert svc.token not in full and env.secret not in full
    data = json.loads(env.report.read_text(encoding="utf-8"))
    assert data["port_resolution"]["requested_port"] == 8772 and data["port_resolution"]["chosen_port"] == alt
    assert data["port_resolution"]["old_service_touched"] is False
    assert "DRY-RUN: nothing was changed" in r.stdout


def test_explicit_mcp_port_conflict_is_never_replaced_automatically(env, bundle, old):
    svc = old(env.port, "http")
    r = env.run(*env.bundle_args(bundle), "-Apply", timeout=240)
    assert r.returncode == 1
    d = env.steps()["P-MCP"]["detail"]
    assert env.steps()["P-MCP"]["status"] == "FAIL" and "CONFLICT" in d and f"pid {svc.proc.pid}" in d
    assert "explicit -McpPort is never replaced" in d and "NOT stopped" in d
    assert not env.root.exists()
    assert svc.alive()


def test_apply_with_default_port_conflict_is_consistent_and_reversible(env, bundle, old):
    require_8772()
    env.make_legacy()
    env.make_sandbox_repo()
    svc = old(8772, "http")
    legacy_before = tree_state(env.legacy)
    r = env.run(*env.bundle_args(bundle), "-Apply", "-SkipValidation", port=False)
    out = r.stdout + r.stderr
    s = env.steps()
    assert r.returncode == 0, out
    alt = chosen_port(env)
    assert alt > 8772 and alt not in (8768, 8769, 8770, 8771)
    assert s["P-MCP"]["status"] == "PASS" and s["X00"]["status"] == "PASS", out
    assert s["X07-mcp"]["status"] == "PASS" and str(alt) in s["X07-mcp"]["detail"], out
    assert s["X04d"]["status"] == "PASS" and s["X05b"]["status"] == "PASS", out

    cfg = json.loads((env.root / "config" / "pmc-ai.json").read_text(encoding="utf-8"))
    assert cfg["ports"]["mcp"] == alt and alt not in cfg["ports"]["watch"]
    assert next(x for x in cfg["services"] if x["name"] == "mcp")["url"] == f"http://127.0.0.1:{alt}/healthz"
    state = json.loads((env.root / "config" / "install-state.json").read_text())
    assert state["mcp_port"] == alt
    rec = json.loads((env.root / "config" / "port-resolution.json").read_text(encoding="utf-8"))
    assert rec["requested_port"] == 8772 and rec["chosen_port"] == alt and rec["old_service_touched"] is False
    assert rec["occupant"]["pid"] == svc.proc.pid and rec["n8n_url"] == f"http://host.docker.internal:{alt}/mcp"
    assert svc.token not in json.dumps(rec) and "[REDACTED]" in rec["occupant"]["command_line"]

    # n8n imports target the chosen port, not 8772 (the pre-existing workflow was never rewritten)
    imported = list(env.state.glob("imported-*.json"))
    assert len(imported) == 2
    for f in imported:
        text = f.read_text()
        assert f"host.docker.internal:{alt}/mcp" in text and "8772" not in text

    # the real MCP answers on the chosen port; the old service still owns 8772 and was not touched
    import urllib.request
    h = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{alt}/healthz", timeout=5).read())
    assert h["service"] == "pmc-ai-engineering"
    assert svc.alive() and tree_state(env.legacy) == legacy_before

    # rollback is reversible: config + record moved aside, MCP stopped, old service untouched
    ra = env.run("-Rollback", "-Apply", port=False)
    assert ra.returncode == 0, ra.stdout + ra.stderr
    assert not (env.root / "config" / "port-resolution.json").exists()
    assert not (env.root / "config" / "pmc-ai.json").exists()
    aside = list((env.root / "backups").glob("install-*/rolled-back-*/files/port-resolution.json.*"))
    assert aside, "the record is moved aside, not deleted"
    for _ in range(50):
        if not _port_busy(alt):
            break
        time.sleep(0.2)
    assert not _port_busy(alt)
    assert svc.alive(), "rollback must not touch the old service either"


def test_existing_v4_config_port_conflict_changes_only_port_with_backup_and_rollback(env, bundle, old):
    busy = free_port()
    svc = old(busy, "http")
    example = json.loads((ROOT / "config" / "pmc-ai.example.json").read_text(encoding="utf-8"))
    example["ports"]["mcp"] = busy
    example["models"] = [m for m in example["models"] if m["provider"] != "ollama" or m["name"] in ("qwen2.5-coder:7b", "qwen2.5-coder:32b")]
    for sv in example["services"]:
        if sv["name"] == "mcp":
            sv["url"] = f"http://127.0.0.1:{busy}/healthz"
    cfg_path = env.root / "config" / "pmc-ai.json"
    cfg_path.parent.mkdir(parents=True)
    original = json.dumps(example, indent=2).encode("utf-8")
    cfg_path.write_bytes(original)

    r = env.run(*env.bundle_args(bundle), "-Apply", "-SkipValidation", "-Start", "none", port=False)
    out = r.stdout + r.stderr
    s = env.steps()
    assert r.returncode == 0, out
    alt = chosen_port(env)
    assert alt != busy and s["X04a"]["status"] == "PASS" and "only ports.mcp" in s["X04a"]["detail"], out
    new = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert new["ports"]["mcp"] == alt
    assert next(x for x in new["services"] if x["name"] == "mcp")["url"] == f"http://127.0.0.1:{alt}/healthz"
    new["ports"]["mcp"] = busy
    for sv in new["services"]:
        if sv["name"] == "mcp":
            sv["url"] = f"http://127.0.0.1:{busy}/healthz"
    assert new == example, "nothing but the port changed"
    assert s["X04b"]["status"] == "PASS" and str(alt) in s["X04b"]["detail"], "the real load_config accepts the new port"
    assert svc.alive()

    ra = env.run("-Rollback", "-Apply", port=False)
    assert ra.returncode == 0, ra.stdout + ra.stderr
    assert cfg_path.read_bytes() == original, "rollback restores the previous config byte for byte"
    assert svc.alive()


def test_free_default_port_changes_nothing_about_resolution(env, bundle):
    require_8772()
    r = env.run(*env.bundle_args(bundle), port=False, timeout=240)
    assert r.returncode == 0, r.stdout
    assert env.steps()["P-MCP"]["status"] == "PASS" and env.steps()["P-MCP"]["detail"] == "free"
    assert json.loads(env.report.read_text(encoding="utf-8"))["port_resolution"] is None


def test_health_check_script_follows_the_configured_port(tmp_path):
    root = tmp_path / "v4"
    (root / "config").mkdir(parents=True)
    (root / "config" / "pmc-ai.json").write_text(json.dumps({"ports": {"mcp": 8799}}))
    script = ROOT / "windows" / "Test-PmcHealth.ps1"
    r = subprocess.run([PWSH, "-NoProfile", "-File", str(script), "-Root", str(root), "-SkipDocker"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    names = [c["name"] for c in json.loads(r.stdout)["checks"]]
    assert "mcp-8799" in names and "mcp-8772" not in names, r.stdout + r.stderr
    r = subprocess.run([PWSH, "-NoProfile", "-File", str(script), "-Root", str(tmp_path / "none"), "-SkipDocker"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert "mcp-8772" in [c["name"] for c in json.loads(r.stdout)["checks"]]
