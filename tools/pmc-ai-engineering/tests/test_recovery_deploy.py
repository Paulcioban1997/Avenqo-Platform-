import http.server
import json
import os
import socket
import sys
import threading
import time

import pytest

from pmc_ai import deploy_check
from pmc_ai.config import ConfigError, DEFAULTS, _merge, validate
from pmc_ai.github_status import ci_state, summarize_check_runs
from pmc_ai.recovery import FileLock, LockHeld, ServiceSpec, Watchdog, probe


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


SERVER_SCRIPT = "import socket,sys,time\ns=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(('127.0.0.1',int(sys.argv[1])));s.listen(5)\nwhile True:\n    c,_=s.accept();c.close()\n"


def wait_port(port, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 0.3).close(); return True
        except OSError:
            time.sleep(0.1)
    return False


@pytest.mark.skipif(sys.platform == "win32", reason="Watchdog child server + port wait is flaky under Windows job/console control in this CI host; covered on Linux CI")
def test_watchdog_restarts_dead_service_for_real(tmp_path, clock):
    port = free_port()
    script = tmp_path / "svc.py"; script.write_text(SERVER_SCRIPT)
    spec = ServiceSpec("fake-8768", "tcp", port=port, restart=[sys.executable, str(script), str(port)], max_attempts=3)
    wd = Watchdog([spec], tmp_path / "wd.json", clock=clock)
    assert not probe(spec)[0]
    rep = wd.run_once()
    assert rep[0]["action"] == "restart_issued"
    try:
        assert wait_port(port)
        clock.advance(5)
        rep = wd.run_once()
        assert rep[0]["ok"] and rep[0]["action"] == "none"
        assert wd.status()["fake-8768"]["attempts"] == 0
    finally:
        import subprocess
        subprocess.run(["pkill", "-f", f"svc.py {port}"], capture_output=True)


def test_watchdog_backoff_attempt_limit_and_cooldown(tmp_path, clock):
    spec = ServiceSpec("dead", "tcp", port=free_port(), restart=[sys.executable, "-c", "pass"], max_attempts=2, backoff_base_s=30, cooldown_s=1000)
    wd = Watchdog([spec], tmp_path / "wd.json", clock=clock)
    actions = []
    for _ in range(8):
        actions.append(wd.run_once()[0]["action"])
        clock.advance(31 if len(actions) in (1, 2) else 70 if len(actions) == 3 else 10)
    assert actions[0] == "restart_issued"
    assert actions[1] == "restart_issued"        # second allowed attempt after backoff
    assert "gave_up" in actions                   # attempt limit reached -> circuit breaker
    assert actions.count("restart_issued") == 2   # never exceeds max_attempts
    clock.advance(2000)
    assert wd.run_once()[0]["action"] == "restart_issued"  # cooldown over, tries again


def test_watchdog_backoff_wait_and_dry_run(tmp_path, clock):
    spec = ServiceSpec("dead", "tcp", port=free_port(), restart=[sys.executable, "-c", "pass"], backoff_base_s=60)
    wd = Watchdog([spec], tmp_path / "wd.json", clock=clock)
    assert wd.run_once(dry_run=True)[0]["action"] == "would_restart" and not (tmp_path / "wd.json").exists()
    assert wd.run_once()[0]["action"] == "restart_issued"
    assert wd.run_once()[0]["action"] == "backoff_wait"
    nospec = Watchdog([ServiceSpec("x", "tcp", port=free_port())], tmp_path / "w2.json", clock=clock)
    assert nospec.run_once()[0]["action"] == "no_restart_configured"


def test_filelock_single_instance_and_stale_takeover(tmp_path, clock):
    p = tmp_path / "l.lock"
    with FileLock(p, clock=clock):
        with pytest.raises(LockHeld):
            with FileLock(p, clock=clock):
                pass
    assert not p.exists()
    p.write_text(json.dumps({"pid": 99999999, "ts": clock()}))   # dead pid
    with FileLock(p, clock=clock):
        pass
    p.write_text(json.dumps({"pid": os.getpid(), "ts": clock() - 10_000}))  # alive but stale
    with FileLock(p, ttl_s=600, clock=clock):
        pass


def test_http_probe_and_ports_8768_8771_specs():
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            self.send_response(200 if self.path == "/ok" else 503); self.send_header("Content-Length", "0"); self.end_headers()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    assert probe(ServiceSpec("a", "http", url=base + "/ok"))[0]
    assert not probe(ServiceSpec("b", "http", url=base + "/bad"))[0]
    srv.shutdown()
    from pmc_ai.runtime import watch_specs
    cfg = _merge(DEFAULTS, {})
    assert [s.port for s in watch_specs(cfg)] == [8768, 8769, 8770, 8771]


def test_sandbox_host_allowlist_blocks_production():
    allowed = ["avenqo-platform-sandbox.up.railway.app", "api.avenqo.ca", "avenqo.ca", "fisqora.app"]
    assert deploy_check.assert_allowed("https://avenqo-platform-sandbox.up.railway.app/health", allowed)
    for url in ("https://api.avenqo.ca/health", "https://avenqo.ca", "https://fisqora.app/x", "https://evil.example/health"):
        with pytest.raises(deploy_check.HostNotAllowed):
            deploy_check.assert_allowed(url, allowed)


def test_config_refuses_main_deploy_target_and_prod_hosts():
    base = {"repos": {"r": {"path": "/x", "base_ref": "origin/a", "integration_branch": "main", "github_repo": "o/r"}}}
    with pytest.raises(ConfigError):
        validate(_merge(DEFAULTS, base))
    with pytest.raises(ConfigError):
        validate(_merge(DEFAULTS, {"sandbox": {"allowed_hosts": ["api.avenqo.ca"]}}))
    with pytest.raises(ConfigError):
        validate(_merge(DEFAULTS, {"qa_profiles": {"p": [{"argv": "rm -rf /"}]}}))


def test_check_sandbox_against_local_fake(tmp_path):
    sha = "f" * 40
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            body = {"/health": {"status": "healthy", "git_sha": sha, "environment": "sandbox"},
                    "/ready": {"status": "ready", "database": "ok", "migrations": "ok", "git_sha": sha}}.get(self.path, {})
            raw = json.dumps(body).encode(); self.send_response(200); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    cfg = _merge(DEFAULTS, {"sandbox": {"backend_url": url, "frontend_url": url, "allowed_hosts": ["127.0.0.1"]}})
    res = deploy_check.check_sandbox(cfg, sha)
    srv.shutdown()
    assert res["healthy"] and res["backend"]["matches_expected"] and "2 cron services" in res["not_checked"]


def test_github_ci_summary_ignores_vercel_and_requires_all_green():
    runs = {"check_runs": [{"name": "Backend", "status": "completed", "conclusion": "success"},
                           {"name": "Vercel – web", "status": "completed", "conclusion": "failure"},
                           {"name": "Flutter", "status": "completed", "conclusion": "success"}]}
    assert summarize_check_runs(runs, ["vercel"])["state"] == "success"
    runs["check_runs"].append({"name": "Frontend", "status": "in_progress", "conclusion": None})
    assert summarize_check_runs(runs, ["vercel"])["state"] == "pending"
    runs["check_runs"][-1] = {"name": "Frontend", "status": "completed", "conclusion": "failure"}
    s = summarize_check_runs(runs, ["vercel"])
    assert s["state"] == "failure" and s["failing"] == ["Frontend"]
    assert summarize_check_runs({"check_runs": []}, [])["state"] == "pending"


def test_ci_state_without_token_is_unknown_not_success(monkeypatch):
    monkeypatch.delenv("PMC_GITHUB_TOKEN", raising=False)
    assert ci_state("o/r", "a" * 40, [])["state"] == "unknown"


def test_qa_env_random_is_per_run_and_not_stored(tmp_path):
    from pmc_ai.qa import run_profile
    step = {"name": "e", "argv": ["{python}", "-c", "import os;print(len(os.environ['X_SECRET']))"], "env_random": ["X_SECRET"]}
    r = run_profile([step], tmp_path)
    assert r["passed"] and "43" in r["steps"][0]["output_tail"]
    assert "X_SECRET" not in json.dumps(step.get("env", {}))
