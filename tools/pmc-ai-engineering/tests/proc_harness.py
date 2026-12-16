"""Process-level harness: starts the REAL `python -m pmc_ai` CLI / MCP server as OS processes, kills them with SIGKILL,
restarts them over the same data directory and inspects the persisted state (SQLite queue, git repositories).

Nothing here talks to an MCP client session: missions are submitted through the queue or one stateless HTTP call, and the
worker process runs them detached from any client ("ChatGPT closed").

Labels used by the tests that import this module:
  real_process  - real OS processes (pmc_ai CLI / MCP server), real SIGKILL, real SQLite, real git
  stub_backed   - additionally uses the REAL aider/opencode binaries against tests/stub_llm.py (no real model)
  simulated     - an HTTP service is a local double (FakeOllama here, FakeGitHub elsewhere) or an executable is a shim
"""
from __future__ import annotations

import http.client
import json
import os
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from conftest import run_git
from pmc_ai.state import Store

ROOT = Path(__file__).resolve().parents[1]
FIX_EDITS = [{"op": "replace", "path": "app/calc.py", "search": "return a - b", "replace": "return a + b"}]
OLLAMA_FIX_ANSWER = json.dumps({"edits": FIX_EDITS})
GIT_ENV = {"GIT_AUTHOR_NAME": "ci", "GIT_AUTHOR_EMAIL": "ci@example.invalid", "GIT_COMMITTER_NAME": "ci", "GIT_COMMITTER_EMAIL": "ci@example.invalid"}


def wait_for(pred: Callable[[], Any], timeout: float = 60.0, interval: float = 0.2, what: str = "condition") -> Any:
    end = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < end:
        last = pred()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"timed out after {timeout}s waiting for {what}")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


SLOW_QA = '''"""QA step used as a controllable "mid-run" window. Records which process ran it (its parent = the worker)."""
import os, pathlib, sys, time
d = pathlib.Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True)
n = len(list(d.glob("run-*")))
(d / f"run-{n}").write_text(str(os.getppid()))
if n == 0:
    time.sleep(float(sys.argv[2]))
'''

POISON_QA = '''"""A poison QA step: it hard-kills the worker process that launched it every single time."""
import os, pathlib, signal, subprocess, sys, time
d = pathlib.Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True)
n = len(list(d.glob("run-*")))
(d / f"run-{n}").write_text(str(os.getppid()))
ppid = os.getppid()
if sys.platform == "win32":
    # SIGTERM maps to TerminateProcess on Windows (Python 3.8+); also taskkill the tree as belt-and-braces.
    try:
        os.kill(ppid, signal.SIGTERM)
    except OSError:
        pass
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(ppid)], capture_output=True, timeout=30)
    time.sleep(0.3)
    os._exit(99)
else:
    os.kill(ppid, signal.SIGKILL)
'''

GATED_QA = '''"""QA step held open by the test: run n records its parent (the worker), then waits for gate-n whose content is the exit code."""
import os, pathlib, sys, time
d = pathlib.Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True)
n = len(list(d.glob("run-*")))
(d / f"run-{n}").write_text(str(os.getppid()))
gate = d / f"gate-{n}"
while not gate.exists():
    time.sleep(0.1)
sys.exit(int(gate.read_text() or 0))
'''

FLAG_QA = '''"""Fails until the flag file exists (a QA failure the operator can fix, then retry)."""
import pathlib, sys
sys.exit(0 if pathlib.Path(sys.argv[1]).exists() else 3)
'''


class Proc:
    def __init__(self, popen: subprocess.Popen, log: Path) -> None:
        self.p, self.log = popen, log

    @property
    def pid(self) -> int:
        return self.p.pid

    def alive(self) -> bool:
        return self.p.poll() is None

    def kill9(self) -> None:
        """Hard-kill this worker.

        On Unix this is SIGKILL of the process only (children may be orphaned — matches OOM/crash).
        On Windows, taskkill without /T often leaves cmd.exe/.cmd children (aider/opencode) holding
        worktree locks, so we kill the tree; tests that need an orphaned child assert leftovers explicitly.
        """
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.p.pid)], capture_output=True, timeout=15)
        else:
            os.kill(self.p.pid, signal.SIGKILL)
        try:
            self.p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass

    def wait(self, timeout: float = 120.0) -> int:
        return self.p.wait(timeout=timeout)

    def output(self) -> str:
        try:
            return self.log.read_text(errors="replace")
        except OSError:
            return ""


class FakeOllama:
    """SIMULATED Ollama HTTP API (GET /api/tags, POST /api/chat) on a real local socket.

    `models` is what /api/tags reports. `gone_at_chat` models are listed but answer 404 on /api/chat (removed between the two
    calls). `delays` are consumed per chat call (the last one repeats); a delayed call stops early when the client disconnects,
    like Ollama cancelling a generation. `answer` is the message content returned by /api/chat."""

    def __init__(self, models: list[str], *, heavy: tuple[str, ...] = (), delays: list[float] | None = None,
                 gone_at_chat: tuple[str, ...] = (), answer: str = OLLAMA_FIX_ANSWER) -> None:
        self.models, self.heavy, self.gone_at_chat = list(models), set(heavy), set(gone_at_chat)
        self.delays, self.answer = list(delays or [0.0]), answer
        self.chats: list[dict[str, Any]] = []        # {"model", "t0", "t1", "status"}
        self.tag_requests = 0
        self._lock = threading.Lock()
        self._inflight: list[dict[str, Any]] = []
        self.max_heavy_inflight = 0
        self.max_distinct_heavy_inflight = 0
        self._calls = 0
        owner = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a: Any) -> None:
                return

            def _reply(self, code: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:  # noqa: N802
                if self.path.split("?")[0] == "/api/tags":
                    with owner._lock:
                        owner.tag_requests += 1
                        names = list(owner.models)
                    return self._reply(200, {"models": [{"name": n, "model": n} for n in names]})
                self._reply(404, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path.split("?")[0] != "/api/chat":
                    return self._reply(404, {"error": "not found"})
                model = body.get("model", "")
                rec = {"model": model, "t0": time.monotonic(), "t1": None, "status": "running"}
                with owner._lock:
                    owner.chats.append(rec)
                    delay = owner.delays[min(owner._calls, len(owner.delays) - 1)]
                    owner._calls += 1
                    if model not in owner.models or model in owner.gone_at_chat:
                        rec["status"], rec["t1"] = "404", time.monotonic()
                        return self._reply(404, {"error": f"model '{model}' not found"})
                    owner._inflight.append(rec)
                    owner._track()
                end = time.monotonic() + delay
                try:
                    while time.monotonic() < end:
                        r, _, _ = select.select([self.connection], [], [], 0.1)
                        if r and self.connection.recv(1, socket.MSG_PEEK) == b"":
                            rec["status"] = "client_gone"
                            return
                    rec["status"] = "ok"
                    self._reply(200, {"model": model, "message": {"role": "assistant", "content": owner.answer}, "done": True})
                finally:
                    with owner._lock:
                        rec["t1"] = time.monotonic()
                        if rec in owner._inflight:
                            owner._inflight.remove(rec)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.server.block_on_close = False
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def _track(self) -> None:
        heavy = [r["model"] for r in self._inflight if r["model"] in self.heavy]
        self.max_heavy_inflight = max(self.max_heavy_inflight, len(heavy))
        self.max_distinct_heavy_inflight = max(self.max_distinct_heavy_inflight, len(set(heavy)))

    def chat_models(self) -> list[str]:
        return [c["model"] for c in self.chats]

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class Rig:
    """One isolated PMC installation (config + data dir) over a real git sandbox, driven through real processes."""

    def __init__(self, tmp_path: Path, git_origin: dict[str, Path], *, lease_s: float = 15, max_attempts: int = 3,
                 ollama: FakeOllama | None = None, github_url: str | None = None, extra: dict[str, Any] | None = None) -> None:
        self.tmp, self.git_origin = tmp_path, git_origin
        self.data = tmp_path / "data"
        self.logs = tmp_path / "logs"
        self.logs.mkdir(exist_ok=True)
        self.marks = tmp_path / "marks"
        self.scripts = tmp_path / "scripts"
        self.scripts.mkdir(exist_ok=True)
        for name, body in (("slow_qa.py", SLOW_QA), ("poison_qa.py", POISON_QA), ("flag_qa.py", FLAG_QA), ("gated_qa.py", GATED_QA)):
            (self.scripts / name).write_text(body, encoding="utf-8")
        self.flag = tmp_path / "qa-ok.flag"
        py = "{python}"
        pytest_step = {"name": "pytest", "argv": [py, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], "timeout_s": 120}
        cfg: dict[str, Any] = {
            "data_dir": str(self.data),
            "repos": {"proj": {"path": str(git_origin["seed"]), "base_ref": "origin/integration/test", "integration_branch": "integration/test",
                               "github_repo": "owner/proj"}},
            "qa_profiles": {
                "unit": [pytest_step],
                "slow": [{"name": "slow-window", "argv": [py, str(self.scripts / "slow_qa.py"), str(self.marks), "300"], "timeout_s": 400}, pytest_step],
                "poison": [{"name": "poison", "argv": [py, str(self.scripts / "poison_qa.py"), str(self.marks)]}],
                "gated": [{"name": "gated", "argv": [py, str(self.scripts / "gated_qa.py"), str(self.marks)], "timeout_s": 400}, pytest_step],
                "flag": [{"name": "needs-flag", "argv": [py, str(self.scripts / "flag_qa.py"), str(self.flag)]}, pytest_step],
            },
            "models": [{"name": "small-local", "provider": "ollama", "tier": "S"}, {"name": "mid-local", "provider": "ollama", "tier": "M"},
                       {"name": "big-local", "provider": "ollama", "tier": "L", "heavy": True}],
            "providers": {"ollama": {"base_url": ollama.url if ollama else "http://127.0.0.1:9", "timeout_s": 60}},
            "publish": {"deploy_mode": "pr_merge", "allow_direct_integration_push": False, **({"github_api_base": github_url} if github_url else {})},
            "limits": {"lease_seconds": lease_s, "max_attempts": max_attempts},
            "ports": {"mcp": free_port(), "watch": []},
        }
        for k, v in (extra or {}).items():
            cfg[k] = {**cfg.get(k, {}), **v} if isinstance(v, dict) and isinstance(cfg.get(k), dict) else v
        self.cfg = cfg
        self.cfg_path = tmp_path / "pmc.json"
        self.cfg_path.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
        self.lease_s, self.max_attempts = lease_s, max_attempts
        self.procs: list[Proc] = []
        self._store: Store | None = None
        self.env_extra: dict[str, str] = {}

    # ---- state -----------------------------------------------------------------------------
    @property
    def store(self) -> Store:
        if self._store is None:
            self._store = Store(self.data / "queue.sqlite3")
        return self._store

    def submit(self, *, payload: dict[str, Any] | None = None, title: str = "fix add", goal: str = "make add() return a + b", **kw: Any) -> str:
        return self.store.submit(title=title, goal=goal, repo="proj", payload=payload or {}, max_attempts=self.max_attempts, **kw)

    def mission(self, mid: str) -> dict[str, Any]:
        return self.store.get(mid)

    def status(self, mid: str) -> str:
        return self.store.get(mid)["status"]

    def event_kinds(self, mid: str) -> list[str]:
        return [e["kind"] for e in self.store.events(mid, limit=1000)]

    def events(self, mid: str, kind: str) -> list[dict[str, Any]]:
        return [e for e in self.store.events(mid, limit=1000) if e["kind"] == kind]

    def fast_forward_backoff(self, mid: str) -> None:
        """SIMULATED clock jump: the backoff wait (30 s x 2^n) is not slept; the stored schedule is moved to 'now'."""
        import sqlite3
        c = sqlite3.connect(str(self.data / "queue.sqlite3"), timeout=30)
        try:
            c.execute("UPDATE missions SET next_run_at=0 WHERE id=?", (mid,))
            c.commit()
        finally:
            c.close()

    # ---- git -------------------------------------------------------------------------------
    @property
    def seed(self) -> Path:
        return self.git_origin["seed"]

    @property
    def bare(self) -> Path:
        return self.git_origin["bare"]

    def remote_branches(self) -> set[str]:
        return set(run_git(self.bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").split())

    def local_mission_branches(self) -> list[str]:
        return [b for b in run_git(self.seed, "for-each-ref", "--format=%(refname:short)", "refs/heads/pmc-ai").split() if b]

    def commit_count(self, mid: str) -> int:
        return int(run_git(self.seed, "rev-list", "--count", f"origin/integration/test..pmc-ai/{mid}").strip())

    def workdir(self, mid: str) -> Path:
        return self.data / "work" / mid

    # ---- processes ---------------------------------------------------------------------------
    def env(self) -> dict[str, str]:
        e = {**os.environ, **GIT_ENV, "PMC_AI_CONFIG": str(self.cfg_path), "PYTHONUNBUFFERED": "1"}
        e.pop("PMC_GITHUB_TOKEN", None)
        e.update(self.env_extra)
        return e

    def spawn(self, *args: str, name: str | None = None) -> Proc:
        log = self.logs / f"{name or args[0]}-{len(self.procs)}.log"
        fh = open(log, "wb")
        p = subprocess.Popen([sys.executable, "-m", "pmc_ai", *args], cwd=str(ROOT), env=self.env(), stdout=fh, stderr=subprocess.STDOUT,
                             start_new_session=True)
        fh.close()
        proc = Proc(p, log)
        self.procs.append(proc)
        return proc

    def run(self, *args: str, timeout: float = 180.0) -> tuple[int, str]:
        pr = self.spawn(*args)
        try:
            rc = pr.wait(timeout)
        except subprocess.TimeoutExpired:
            pr.kill9()
            raise
        return rc, pr.output()

    def tick(self, timeout: float = 180.0) -> dict[str, Any]:
        rc, out = self.run("tick", timeout=timeout)
        assert rc == 0, out
        return json.loads(out.strip().splitlines()[-1])

    def serve(self, *, embedded_worker: bool = True) -> tuple[Proc, int]:
        port = free_port()
        args = ["serve", "--port", str(port)] + (["--embedded-worker"] if embedded_worker else [])
        pr = self.spawn(*args, name="serve")

        def listening() -> bool:
            assert pr.alive(), "MCP server exited early:\n" + pr.output()
            return self._port_open(port)

        wait_for(listening, 30, what="MCP server to listen")
        return pr, port

    @staticmethod
    def _port_open(port: int) -> bool:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return True
        except OSError:
            return False

    def wait_lease_expired(self, mid: str, margin: float = 1.5, timeout: float = 90.0) -> None:
        wait_for(lambda: (self.mission(mid)["lease_expires"] or 0) < time.time() - margin, timeout, what=f"lease of {mid} to expire")

    def cleanup(self) -> None:
        for pr in self.procs:
            try:
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pr.pid)], capture_output=True, timeout=15)
                else:
                    os.killpg(pr.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError, subprocess.SubprocessError):
                pass
            try:
                pr.p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass


def mcp_call(port: int, token: str, tool: str, args: dict[str, Any] | None = None, timeout: float = 30.0) -> Any:
    """One stateless MCP tools/call over HTTP (the server keeps no session)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args or {}}}
    conn.request("POST", "/mcp", body=json.dumps(body), headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    r = conn.getresponse()
    data = json.loads(r.read())
    conn.close()
    assert r.status == 200 and "result" in data, data
    text = data["result"]["content"][0]["text"]
    assert not data["result"]["isError"], text
    return json.loads(text)


def have_binary(*names: str) -> bool:
    return all(shutil.which(n) for n in names)
