"""Tests of windows/Install-PMC-V4.ps1 driven by a REAL pwsh in the cloud.

Real: pwsh, the installer, the bundle + hash verification, git repos, the V4 MCP server started by the installer,
Run-Validation.ps1, port listeners, the file system, backups/journal/rollback.
Simulated (labelled): `docker`, `ollama`, `opencode`, `aider`, `codex` are small shim executables, because the cloud has
none of them. Windows-only features (Task Scheduler, DPAPI, PowerShell 5.1) are NOT exercised here.
Fake credential fixtures are generated at runtime, never written as literals.
"""
import hashlib
import time
import http.server
import json
import os
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import make_bundle  # noqa: E402

PWSH = shutil.which("pwsh") or ("/opt/pwsh/pwsh" if Path("/opt/pwsh/pwsh").exists() else None)
pytestmark = pytest.mark.skipif(PWSH is None, reason="PowerShell (pwsh) not available")
INSTALLER = ROOT / "windows" / "Install-PMC-V4.ps1"
REAL_GIT = shutil.which("git")


# ----------------------------------------------------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------------------------------------------------
def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def tree_state(path: Path) -> dict:
    out = {}
    if not path.exists():
        return out
    for p in sorted(path.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(path))] = hashlib.sha256(p.read_bytes()).hexdigest()
        else:
            out[str(p.relative_to(path)) + "/"] = ""
    return out


def git(cwd, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=env).stdout


DOCKER_SHIM = r'''#!/usr/bin/env python3
import json, os, pathlib, shutil, sys
st = pathlib.Path(os.environ["FAKE_STATE"])
a = sys.argv[1:]
with open(st / "calls.log", "a") as f:
    f.write(" ".join(a) + "\n")
wf = st / "workflows"
if a[:1] == ["info"]:
    print("24.0.0")
elif a[:1] == ["ps"]:
    if "--filter" in a:
        print("n8n")
    else:
        sys.stdout.write((st / "containers").read_text())
elif a[:2] == ["network", "ls"]:
    sys.stdout.write((st / "networks").read_text())
elif a[:1] == ["cp"]:
    (st / "cp").mkdir(exist_ok=True)
    shutil.copy(a[1], st / "cp" / os.path.basename(a[2].split(":", 1)[1]))
elif a[:1] == ["exec"]:
    rest = a[2:]
    if rest[:2] == ["n8n", "list:workflow"]:
        if (st / "list_fails").exists():
            sys.stderr.write("boom\n"); sys.exit(1)
        sys.stdout.write(wf.read_text())
    elif rest[:2] == ["n8n", "import:workflow"]:
        src = st / "cp" / os.path.basename(rest[2].split("=", 1)[1])
        doc = json.loads(src.read_text())
        names = [l.split("|", 1)[1] for l in wf.read_text().splitlines() if "|" in l]
        if doc["name"] in names or "id" in doc:
            (st / "OVERWRITE_ATTEMPT").write_text(doc["name"])
            sys.exit(3)
        n = len(names) + 1
        with open(wf, "a") as f:
            f.write("wf%d|%s\n" % (n, doc["name"]))
        (st / ("imported-%d.json" % n)).write_text(json.dumps(doc))
    elif rest[:1] == ["rm"]:
        pass
elif a[:1] == ["start"]:
    pass
else:
    sys.exit(0)
'''

OLLAMA_SHIM = r'''#!/usr/bin/env python3
import os, pathlib, sys
st = pathlib.Path(os.environ["FAKE_STATE"])
if sys.argv[1:2] == ["list"]:
    sys.stdout.write((st / "ollama_list").read_text())
'''

TOOL_SHIM = '''#!/usr/bin/env python3
print("{name} 9.9.9-shim")
'''


def write_exec(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_tool_shim(bin_dir: Path, name: str, body: str) -> None:
    """PATH-visible shim: Unix shebang script, or Windows .cmd wrapping the same Python body."""
    if os.name == "nt":
        script = bin_dir / ("_%s.py" % name)
        lines = body.splitlines(True)
        if lines and lines[0].startswith("#!"):
            lines = lines[1:]
        script.write_text("".join(lines), encoding="utf-8")
        (bin_dir / ("%s.cmd" % name)).write_text(
            '@echo off\r\n"%s" "%%~dp0_%s.py" %%*\r\n' % (sys.executable, name),
            encoding="utf-8",
        )
    else:
        write_exec(bin_dir / name, body)


def _dedupe_path_parts(parts):
    seen, out = set(), []
    for p in parts:
        if not p:
            continue
        key = os.path.normcase(os.path.abspath(p)) if os.path.isabs(p) else p
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def _is_linux_system_bin(dir_path: str) -> bool:
    """True for dirs that also ship host docker on GitHub ubuntu runners."""
    if os.name == "nt":
        return False
    norm = os.path.normcase(os.path.abspath(dir_path)).replace("\\", "/")
    return norm in {"/bin", "/sbin", "/usr/bin", "/usr/sbin", "/usr/local/bin", "/usr/local/sbin"}


def _host_tool_dirs():
    """Dirs of real git/python (not WindowsApps stubs, not docker). Safe for discovery override."""
    out = []
    for name in ("git", "python", "python3", "py"):
        found = shutil.which(name)
        if not found:
            continue
        norm = found.replace("/", "\\")
        if "WindowsApps" in norm:
            continue
        try:
            if os.path.getsize(found) == 0:
                continue
        except OSError:
            continue
        tool_dir = os.path.dirname(os.path.abspath(found))
        if _is_linux_system_bin(tool_dir):
            continue
        out.append(tool_dir)
    if sys.executable:
        py_dir = os.path.dirname(os.path.abspath(sys.executable))
        if not _is_linux_system_bin(py_dir):
            out.append(py_dir)
    return out


def installer_path(*leading, mode="full", for_discovery=False):
    """Build a PATH where optional shims win, but real git/python and OS basics remain visible.

    mode='full': normal installer tests (shims first, then host git/python, then OS bins).
    mode='minimal': leading (+ host git/python dirs). Process Path may add System32 for cmd.exe;
    GHA windows-latest ships ``System32\\docker.EXE`` — that must NEVER be on
    PMC_V4_PATH_OVERRIDE or hermetic G03 becomes PASS via host Docker.

    for_discovery=True: omit Windows System32/Windows roots (and Linux /usr/bin) so override
    cannot resolve host docker/ollama. Still includes real git/python dirs so G01/G02 work.
    """
    parts = [str(p) for p in leading if p]
    if mode == "full":
        if PWSH:
            parts.append(os.path.dirname(PWSH))
        parts.extend(_host_tool_dirs())
        if os.name == "nt" and not for_discovery:
            root = os.environ.get("SystemRoot", r"C:\Windows")
            parts.extend([
                os.path.join(root, "System32"),
                root,
                os.path.join(root, "System32", "Wbem"),
                os.path.join(root, "System32", "WindowsPowerShell", "v1.0"),
            ])
        elif os.name != "nt":
            parts.extend(["/usr/bin", "/bin"])
    else:
        # minimal: real git/python dirs BEFORE leading. Windows hardlinks/copies of git.exe in
        # minimal-bin lack dependent DLLs ("git found but not working"). Never add System32 to
        # discovery — GHA ships System32\docker.EXE which would leak into hermetic G03.
        parts = list(_host_tool_dirs()) + parts
        if os.name == "nt" and not for_discovery:
            root = os.environ.get("SystemRoot", r"C:\Windows")
            parts.extend([os.path.join(root, "System32"), root])
    return os.pathsep.join(_dedupe_path_parts(parts))


_DOCKER_ENV_DENY = (
    "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY",
    "DOCKER_CONFIG", "COMPOSE_FILE", "COMPOSE_PROJECT_NAME",
)


def child_env(path_value: str, **extra) -> dict:
    """Build a subprocess env with a single canonical PATH.

    On Windows, ``os.environ`` stores ``Path``; ``{**os.environ}; env['PATH']=...`` leaves *both*
    keys in a regular dict. CreateProcess then keeps the host ``Path`` (Docker Desktop, etc.),
    so Find-Executable still sees docker and G03 becomes FAIL instead of NOT_RUN / shim PASS.

    Use the conventional Windows key ``Path`` only (never both). Also publish
    ``PMC_V4_PATH_OVERRIDE`` so Install-PMC-V4 Find-Executable searches only that list (ignoring
    any contaminated process Path). Strip DOCKER_* so Invoke-Native cannot talk to a host engine
    via DOCKER_HOST without a binary on the override Path.
    """
    env = {}
    deny = {k.upper() for k in _DOCKER_ENV_DENY}
    deny.update({"PATH", "PMC_V4_PATH_OVERRIDE"})
    for k, v in os.environ.items():
        if k.upper() in deny:
            continue
        env[k] = v
    path_key = "Path" if os.name == "nt" else "PATH"
    env[path_key] = path_value
    env["PMC_V4_PATH_OVERRIDE"] = path_value
    for k, v in extra.items():
        if k.upper() == "PATH":
            env[path_key] = v
            env["PMC_V4_PATH_OVERRIDE"] = v
            continue
        if k.upper() == "PMC_V4_PATH_OVERRIDE":
            env["PMC_V4_PATH_OVERRIDE"] = v
            continue
        if k.upper() in {d.upper() for d in _DOCKER_ENV_DENY}:
            continue
        env[k] = v
    return env


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    from pmc_ai import __version__ as pmc_version
    d = tmp_path_factory.mktemp("bundle")
    z, h = make_bundle.build(d, pmc_version)
    return z, h


class Env:
    def __init__(self, tmp: Path, with_tools: bool = True):
        self.tmp = tmp
        self.root = tmp / "v4"
        self.legacy = tmp / "legacy"
        self.sandbox = tmp / "sandbox"
        self.state = tmp / "fake-state"
        self.bin = tmp / "bin"
        # parents=True: callers may pass a fresh subdir (e.g. Boot's boot-shims/) that does not exist yet.
        self.state.mkdir(parents=True, exist_ok=True)
        self.bin.mkdir(parents=True, exist_ok=True)
        self.report = tmp / "report.json"
        self.port = free_port()
        self.secret = secrets.token_hex(24)
        if with_tools:
            self.install_shims()

    def install_shims(self):
        write_tool_shim(self.bin, "docker", DOCKER_SHIM)
        write_tool_shim(self.bin, "ollama", OLLAMA_SHIM)
        write_tool_shim(self.bin, "opencode", TOOL_SHIM.format(name="opencode"))
        write_tool_shim(self.bin, "aider", TOOL_SHIM.format(name="aider"))
        (self.state / "containers").write_text("n8n|n8nio/n8n\npmc-legacy-api|pmc/legacy\n")
        (self.state / "networks").write_text("pmc-isolated|bridge\nbridge|bridge\n")
        (self.state / "workflows").write_text("a1|Existing business workflow\nb2|PMC 01 - Mission intake (webhook -> MCP submit_mission)\n")
        (self.state / "ollama_list").write_text(
            "NAME                    ID            SIZE     MODIFIED\n"
            "qwen2.5-coder:7b        aaaaaaaaaaaa  4.7 GB   2 days ago\n"
            "qwen2.5-coder:32b       bbbbbbbbbbbb  19 GB    2 days ago\n"
            "nomic-embed-text:latest cccccccccccc  274 MB   2 days ago\n")

    def make_legacy(self):
        lg = self.legacy
        (lg / "services").mkdir(parents=True)
        (lg / "services" / "mission_005_notes.md").write_text("mission 005 notes\n")
        (lg / "services" / "mission_015_runner.py").write_text("print('legacy 015')\n")
        (lg / "services" / "mission_016_watch.ps1").write_text("Write-Host legacy016\n")
        (lg / "config.json").write_text('{"legacy": true, "port": 8771}\n')
        (lg / "secrets").mkdir()
        (lg / "secrets" / "legacy_token.dpapi").write_bytes(secrets.token_bytes(64))
        (lg / ".env").write_text("LEGACY_API=" + self.secret + "\n")
        (lg / "docker-compose.yml").write_text("services: {}\n")

    def make_sandbox_repo(self):
        bare = self.tmp / "remote.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "integration/avenqo-sandbox-latest-20261113", str(bare))
        seed = self.tmp / "seed"
        git(self.tmp, "clone", "-q", str(bare), str(seed))
        git(seed, "checkout", "-q", "-b", "integration/avenqo-sandbox-latest-20261113")
        (seed / "README.md").write_text("# sandbox\n")
        git(seed, "add", "-A")
        git(seed, "commit", "-q", "-m", "one")
        (seed / "docs.md").write_text("two\n")
        git(seed, "add", "-A")
        git(seed, "commit", "-q", "-m", "two")
        git(seed, "push", "-q", "origin", "integration/avenqo-sandbox-latest-20261113")
        git(self.tmp, "clone", "-q", str(bare), str(self.sandbox))
        git(self.sandbox, "checkout", "-q", "integration/avenqo-sandbox-latest-20261113")
        (self.sandbox / "unpublished_local_work.txt").write_text("Antigravity unpublished change\n")

    def minimal_bin(self) -> Path:
        """Coreutils-only lead dir for hermetic runs (hides host docker/ollama/n8n).

        On Windows, do not copy git/python here: a lone git.exe hardlink lacks DLLs and would
        win Find-Executable before real tool dirs. installer_path(mode='minimal') prepends
        host git/python dirs for discovery instead.
        """
        d = self.tmp / "minimal-bin"
        if not d.exists():
            d.mkdir()
            if os.name == "nt":
                names = ("sh", "touch", "pgrep", "uname", "cat", "ls", "env", "dirname", "id", "mkdir", "rm", "cp", "mv", "sleep", "chmod", "ps")
            else:
                names = ("git", "python3", "python", "sh", "touch", "pgrep", "uname", "cat", "ls", "env", "dirname", "id", "mkdir", "rm", "cp", "mv", "sleep", "chmod", "ps")
            for name in names:
                src = shutil.which(name)
                if not src:
                    continue
                if os.name == "nt":
                    dest = d / os.path.basename(src)
                    if not dest.exists():
                        try:
                            os.link(src, dest)
                        except OSError:
                            shutil.copy2(src, dest)
                else:
                    (d / name).symlink_to(src)
        return d

    def run(self, *args, timeout=420, extra_env=None, with_path=True, root=None, port=True):
        mode = "full" if with_path else "minimal"
        lead = self.bin if with_path else self.minimal_bin()
        # Process Path may include System32 (cmd.exe). Discovery override must not — GHA ships
        # C:\\Windows\\System32\\docker.EXE which would make hermetic G03 PASS.
        path_value = installer_path(lead, mode=mode, for_discovery=False)
        discovery = installer_path(lead, mode=mode, for_discovery=True)
        home = self.tmp / "home"
        home.mkdir(exist_ok=True)
        # Keep USERPROFILE set on Windows (popping it made child pwsh/MCP inherit a broken profile).
        env = child_env(
            path_value,
            FAKE_STATE=str(self.state),
            HOME=str(home),
            USERPROFILE=str(home),
            PMC_V4_PATH_OVERRIDE=discovery,
        )
        if extra_env:
            env.update(extra_env)
            if "PMC_V4_PATH_OVERRIDE" not in {k.upper() for k in extra_env}:
                env["PMC_V4_PATH_OVERRIDE"] = discovery
        port_args = ["-McpPort", str(self.port)] if port else []
        # Task Scheduler / DPAPI are out of scope for this harness (see module docstring).
        run_args = list(args)
        if "-SkipTasks" not in run_args:
            run_args.append("-SkipTasks")
        # Bootstrap forces Path inside pwsh; OVERRIDE stays discovery-only (no System32 docker).
        boot = self.tmp / ("boot-install-" + secrets.token_hex(4) + ".ps1")
        install_lit = str(INSTALLER).replace("'", "''")
        path_lit = path_value.replace("'", "''")
        disc_lit = discovery.replace("'", "''")
        boot.write_text(
            "$env:Path = '%s'\n"
            "$env:PATH = $env:Path\n"
            "$env:PMC_V4_PATH_OVERRIDE = '%s'\n"
            "foreach ($k in @('DOCKER_HOST','DOCKER_CONTEXT','DOCKER_CERT_PATH','DOCKER_TLS_VERIFY','DOCKER_CONFIG')) {\n"
            "  Remove-Item -LiteralPath ('Env:' + $k) -ErrorAction SilentlyContinue\n"
            "}\n"
            "& '%s' @args\n"
            "exit $LASTEXITCODE\n" % (path_lit, disc_lit, install_lit),
            encoding="ascii",
        )
        cmd = [PWSH, "-NoProfile", "-File", str(boot), "-Root", str(root or self.root), "-LegacyRoot", str(self.legacy),
               "-SandboxRepoPath", str(self.sandbox), *port_args, "-ReportPath", str(self.report), *run_args]
        target = root or self.root
        return _run_captured(
            cmd, env=env, timeout=timeout,
            on_timeout=lambda: _kill_journal_processes(target),
        )

    def steps(self) -> dict:
        data = json.loads(self.report.read_text(encoding="utf-8"))
        return {s["id"]: s for s in data["steps"]}

    def bundle_args(self, bundle):
        z, h = bundle
        return ["-Bundle", str(z), "-ExpectedSha256", h]


def _kill_pid_tree(pid: int) -> None:
    if pid <= 0:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True, text=True, timeout=30, check=False,
            )
        else:
            os.kill(pid, 9)
    except Exception:
        pass


def _run_captured(cmd, *, env, timeout, stdin=subprocess.DEVNULL, on_timeout=None):
    """Run cmd with a timeout; capture output via temp files (never OS pipes).

    Windows: PIPE + reader threads wedge pytest when MCP/python children inherit or hold the
    write end — communicate()/stdout.close() block past pytest-timeout. File redirects avoid
    that; after taskkill we just read the files. on_timeout kills Start-Process MCP trees
    recorded in the install journal (not always descendants of the parent pwsh).
    """
    import tempfile
    out_path = err_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False) as out_f, tempfile.NamedTemporaryFile(delete=False) as err_f:
            out_path, err_path = out_f.name, err_f.name
        timed_out = False
        with open(out_path, "wb") as out_bin, open(err_path, "wb") as err_bin:
            proc = subprocess.Popen(cmd, stdout=out_bin, stderr=err_bin, env=env, stdin=stdin)
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill_pid_tree(proc.pid)
                if on_timeout:
                    try:
                        on_timeout()
                    except Exception:
                        pass
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    pass
        stdout = Path(out_path).read_text(encoding="utf-8", errors="replace")
        stderr = Path(err_path).read_text(encoding="utf-8", errors="replace")
        if timed_out:
            raise subprocess.TimeoutExpired(cmd, timeout, output=stdout, stderr=stderr)
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
    finally:
        for p in (out_path, err_path):
            if not p:
                continue
            try:
                os.unlink(p)
            except OSError:
                pass


def _kill_journal_processes(root: Path) -> None:
    if not root.exists():
        return
    for jp in (root / "backups").glob("install-*/journal.json"):
        try:
            for a in json.loads(jp.read_text(encoding="utf-8")).get("actions") or []:
                if a.get("type") == "process":
                    _kill_pid_tree(int(a["pid"]))
        except Exception:
            pass


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    # never leave an MCP behind (Windows: kill process tree — venv launcher ≠ leaf python)
    _kill_journal_processes(e.root)


def serve(handler_cls, port):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler_cls)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv


# ----------------------------------------------------------------------------------------------------------------------
# dry-run
# ----------------------------------------------------------------------------------------------------------------------
def test_dry_run_is_default_and_changes_nothing(env, bundle):
    env.make_legacy()
    env.make_sandbox_repo()
    before = {p: tree_state(getattr(env, p)) for p in ("legacy", "sandbox", "state")}
    r = env.run(*env.bundle_args(bundle))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "DRY-RUN: nothing was changed" in r.stdout
    assert not env.root.exists(), "dry-run must not create the install root"
    assert {p: tree_state(getattr(env, p)) for p in ("legacy", "sandbox")} == {p: before[p] for p in ("legacy", "sandbox")}
    calls = (env.state / "calls.log").read_text() if (env.state / "calls.log").exists() else ""
    for forbidden in ("cp ", "import:workflow", "network rm", " rm ", "stop", "kill", "prune"):
        assert forbidden not in calls
    s = env.steps()
    assert s["B01"]["status"] == "PASS" and s["B02"]["status"] == "PASS"
    assert s["M01"]["status"] == "PASS" and "qwen2.5-coder:7b" in s["M01"]["detail"]
    assert s["S01"]["status"] == "PASS" and "uncommitted=1" in s["S01"]["detail"]
    assert s["N01"]["status"] == "PASS" and "would import 2 new" in s["N01"]["detail"]
    assert all(s[k]["status"] == "NOT_RUN" and "DryRun" in s[k]["detail"] for k in ("X01", "X03", "X05", "X08"))
    assert s["AD-opencode"]["status"] == "PASS" and s["AD-codex"]["status"] == "NOT_RUN"


def test_dry_run_rejects_wrong_hash_and_urls(env, bundle):
    z, h = bundle
    r = env.run("-Bundle", str(z), "-ExpectedSha256", "0" * 64)
    assert r.returncode == 1 and "HASH MISMATCH" in r.stdout
    r = env.run("-Bundle", "https://example.invalid/pmc.zip", "-ExpectedSha256", h)
    assert r.returncode == 1 and "URLs are refused" in r.stdout
    r = env.run("-Bundle", str(z))
    assert r.returncode == 1 and "-ExpectedSha256" in r.stdout
    assert not env.root.exists()


def test_installer_scripts_must_match_the_verified_bundle(env, tmp_path):
    from pmc_ai import __version__ as pmc_version
    other_src = tmp_path / "other"
    shutil.copytree(ROOT, other_src, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "tests", "dist"))
    z, h = make_bundle.build(tmp_path / "dist", pmc_version)
    p = other_src / "windows" / "Register-PmcTasks.ps1"
    p.write_text(p.read_text() + "\n# tampered\n")
    cmd = [PWSH, "-NoProfile", "-File", str(other_src / "windows" / "Install-PMC-V4.ps1"), "-Root", str(env.root), "-LegacyRoot", str(env.legacy),
           "-SandboxRepoPath", str(env.sandbox), "-McpPort", str(env.port), "-Bundle", str(z), "-ExpectedSha256", h, "-ReportPath", str(env.report), "-SkipTasks"]
    r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                       env=child_env(installer_path(env.bin, mode="full"), FAKE_STATE=str(env.state), HOME=str(tmp_path)))
    assert r.returncode == 1
    assert env.steps()["B02"]["status"] == "FAIL" and "Register-PmcTasks.ps1" in env.steps()["B02"]["detail"]


# ----------------------------------------------------------------------------------------------------------------------
# conflicts
# ----------------------------------------------------------------------------------------------------------------------
class Foreign(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"service": "legacy-infra"}')

    def log_message(self, *a):
        pass


class V4Like(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"ok": true, "service": "pmc-ai-engineering", "version": "4.0.0"}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def test_busy_mcp_port_is_a_conflict_and_apply_changes_nothing(env, bundle):
    env.make_legacy()
    srv = serve(Foreign, env.port)
    try:
        r = env.run(*env.bundle_args(bundle))
        assert r.returncode == 1
        s = env.steps()
        assert s["P-MCP"]["status"] == "FAIL" and "CONFLICT" in s["P-MCP"]["detail"] and "-McpPort" in s["P-MCP"]["detail"]
        legacy_before = tree_state(env.legacy)
        r = env.run(*env.bundle_args(bundle), "-Apply")
        assert r.returncode == 1 and "nothing was changed" in r.stdout
        assert not env.root.exists()
        assert tree_state(env.legacy) == legacy_before
    finally:
        srv.shutdown()


def test_existing_v4_mcp_on_port_is_not_a_conflict(env, bundle):
    srv = serve(V4Like, env.port)
    try:
        r = env.run(*env.bundle_args(bundle))
        assert r.returncode == 0, r.stdout
        assert env.steps()["P-MCP"]["status"] == "PASS" and "already served by a PMC V4 MCP" in env.steps()["P-MCP"]["detail"]
    finally:
        srv.shutdown()


def test_reserved_legacy_ports_are_preserved_not_bound(env, bundle):
    srv = serve(Foreign, 8771) if not _port_busy(8771) else None
    r = env.run(*env.bundle_args(bundle))
    try:
        s = env.steps()
        assert s["P8771"]["status"] == "PASS"
        if srv:
            assert "in use by an existing service" in s["P8771"]["detail"]
    finally:
        if srv:
            srv.shutdown()


def _port_busy(p):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", p)) == 0


def test_root_inside_existing_install_is_refused(env, bundle):
    env.make_legacy()
    before = tree_state(env.legacy)
    r = env.run(*env.bundle_args(bundle), "-Apply", root=env.legacy / "v4-inside")
    assert r.returncode == 1
    assert env.steps()["I01"]["status"] == "FAIL"
    assert tree_state(env.legacy) == before


def test_frozen_git_is_reported_not_hung_and_locks_are_never_deleted(env, bundle):
    env.make_sandbox_repo()
    lock = env.sandbox / ".git" / "index.lock"
    lock.write_text("")
    assert REAL_GIT, "git must be available to build the frozen shim"
    write_tool_shim(
        env.bin,
        "git",
        "#!/usr/bin/env python3\n"
        "import subprocess, sys, time\n"
        "args = sys.argv[1:]\n"
        "if any(a == '--version' or a.startswith('--version') for a in args):\n"
        "    raise SystemExit(subprocess.call(%r + args))\n"
        "time.sleep(40)\n" % [REAL_GIT],
    )
    r = env.run(*env.bundle_args(bundle), "-CommandTimeoutSec", "2", timeout=120)
    s = env.steps()
    assert s["S01"]["status"] == "FAIL" and "did not answer" in s["S01"]["detail"]
    assert lock.exists(), "a stale lock must never be deleted by the installer"
    assert r.returncode == 1


def test_stale_lock_files_are_reported(env, bundle):
    env.make_sandbox_repo()
    (env.sandbox / ".git" / "index.lock").write_text("")
    r = env.run(*env.bundle_args(bundle))
    s = env.steps()
    assert s["S01"]["status"] == "FAIL" and "LOCK FILES PRESENT" in s["S01"]["detail"] and "index.lock" in s["S01"]["detail"]
    assert (env.sandbox / ".git" / "index.lock").exists()


def test_find_executable_prefers_earlier_path_cmd_over_later_exe(tmp_path):
    """Regression (Windows CI): Get-Command prefers a later docker.exe over an earlier docker.cmd.

    Install-PMC-V4 Find-Executable must walk PATH directory-order + PATHEXT so harness shims win
    and with_path=False cannot resolve host Docker / App Execution Aliases.
    """
    early, late = tmp_path / "early", tmp_path / "late"
    early.mkdir()
    late.mkdir()
    (early / "docker.cmd").write_text("@echo off\r\necho SHIM-DOCKER\r\n", encoding="utf-8")
    # Host-like image later on PATH (content irrelevant; Test-Path + Get-Command would prefer .exe).
    (late / "docker.exe").write_bytes(b"MZ-host-docker-placeholder")
    # Pull the real Find-Executable (+ Get-FullPath helper) from the installer — no forked copy.
    src = (ROOT / "windows" / "Install-PMC-V4.ps1").read_text(encoding="utf-8")

    def _fn_block(name: str) -> str:
        needle = "function %s {" % name
        i = src.index(needle)
        j = src.index("\nfunction ", i + len(needle))
        return src[i:j]

    funcs = (
        _fn_block("Get-FullPath")
        + "\n"
        + _fn_block("Test-UsableExecutableCandidate")
        + "\n"
        + _fn_block("Get-FindExecutablePathEntries")
        + "\n"
        + _fn_block("Find-Executable")
    )
    probe = tmp_path / "probe.ps1"
    path_value = os.pathsep.join([str(early), str(late)])
    probe.write_text(
        funcs
        + "\n$env:PATHEXT = '.COM;.EXE;.BAT;.CMD'\n"
        + ("$env:PATH = '%s'\n" % path_value.replace("'", "''"))
        + ("$env:PMC_V4_PATH_OVERRIDE = '%s'\n" % path_value.replace("'", "''"))
        + "$got = Find-Executable 'docker'\n"
        + "Write-Output $got\n"
        + "$gc = Get-Command docker -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1\n"
        + "if ($gc) { Write-Output ('GETCOMMAND=' + $gc.Source) } else { Write-Output 'GETCOMMAND=' }\n",
        encoding="utf-8",
    )
    r = subprocess.run(
        [PWSH, "-NoProfile", "-File", str(probe)],
        capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
        env=child_env(os.pathsep.join([str(early), str(late), os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"])),
    )
    lines = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
    assert r.returncode == 0, r.stdout + r.stderr
    assert lines, r.stdout + r.stderr
    got = lines[0]
    assert os.path.normcase(got) == os.path.normcase(str(early / "docker.cmd")), (
        "Find-Executable must return earlier docker.cmd, got %r (stdout=%r)" % (got, r.stdout)
    )
    # Instrumentation only: Get-Command is NOT used for production discovery. On some hosts it
    # prefers late .exe; on GHA PS7 it often returns the same early .cmd. Either way it must stay
    # inside this fixture PATH (never a host Docker outside early/late).
    gc_line = next((ln for ln in lines if ln.startswith("GETCOMMAND=")), "GETCOMMAND=")
    gc_path = gc_line.split("=", 1)[1]
    if gc_path:
        allowed = {
            os.path.normcase(str(early / "docker.cmd")),
            os.path.normcase(str(late / "docker.exe")),
        }
        assert os.path.normcase(gc_path) in allowed, gc_line


def test_missing_prereq_tools_are_reported_not_installed(env, bundle):
    env.bin_only = True
    r = env.run(*env.bundle_args(bundle), with_path=False)
    s = env.steps()
    assert s["G03"]["status"] == "NOT_RUN" and s["G04"]["status"] == "NOT_RUN", (
        "hermetic PATH must hide host docker/ollama; G03=%r G04=%r out=%s"
        % (s["G03"], s["G04"], (r.stdout + r.stderr)[-2000:])
    )
    assert "not found" in s["G03"]["detail"].lower()
    # Shim never ran (FAKE_STATE calls.log only written by harness docker shim).
    assert not (env.state / "calls.log").exists()
    assert s["G05"]["status"] == "NOT_RUN" and s["N01"]["status"] == "NOT_RUN"
    assert all(s[k]["status"] == "NOT_RUN" for k in ("AD-opencode", "AD-aider", "AD-codex"))


def test_hermetic_path_override_cannot_discover_host_docker(tmp_path):
    """Regression: empty hermetic Path + PMC_V4_PATH_OVERRIDE must not yield G03 PASS/FAIL.

    Proves Find-Executable does not consult Machine Path, Program Files, App Paths, or
    DOCKER_HOST when the override list has no docker binary.
    """
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    src = (ROOT / "windows" / "Install-PMC-V4.ps1").read_text(encoding="utf-8")

    def _fn_block(name: str) -> str:
        needle = "function %s {" % name
        i = src.index(needle)
        j = src.index("\nfunction ", i + len(needle))
        return src[i:j]

    funcs = "\n".join([
        _fn_block("Get-FullPath"),
        _fn_block("Test-UsableExecutableCandidate"),
        _fn_block("Get-FindExecutablePathEntries"),
        _fn_block("Find-Executable"),
    ])
    # Contaminate process Path with hostish docker + real System32 (GHA has System32\\docker.EXE).
    # Override is empty-bin only — must not search Path or System32 unless listed.
    hostish = tmp_path / "host-docker-dir"
    hostish.mkdir()
    (hostish / "docker.exe").write_bytes(b"MZ-should-not-be-found")
    override = str(empty)
    proc_path = str(hostish)
    if os.name == "nt":
        root = os.environ.get("SystemRoot", r"C:\Windows")
        proc_path = os.pathsep.join([str(hostish), os.path.join(root, "System32")])
    probe = tmp_path / "hermetic-docker.ps1"
    probe.write_text(
        funcs
        + "\n$env:PATHEXT = '.COM;.EXE;.BAT;.CMD'\n"
        + ("$env:PATH = '%s'\n" % proc_path.replace("'", "''"))
        + ("$env:PMC_V4_PATH_OVERRIDE = '%s'\n" % override.replace("'", "''"))
        + "$env:DOCKER_HOST = 'npipe:////./pipe/docker_engine'\n"
        + "$got = Find-Executable 'docker'\n"
        + "if ($got) { Write-Output ('FOUND=' + $got); exit 2 } else { Write-Output 'FOUND='; exit 0 }\n",
        encoding="utf-8",
    )
    r = subprocess.run(
        [PWSH, "-NoProfile", "-File", str(probe)],
        capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
        env=child_env(proc_path, PMC_V4_PATH_OVERRIDE=override),
    )
    assert r.returncode == 0, r.stdout + r.stderr
    found_line = next((ln.strip() for ln in r.stdout.splitlines() if ln.strip().startswith("FOUND=")), "")
    assert found_line == "FOUND=", "hermetic override must not resolve docker, got %r (stdout=%r)" % (found_line, r.stdout)
    assert "host-docker-dir" not in (r.stdout + r.stderr).lower()


# ----------------------------------------------------------------------------------------------------------------------
# prerequisite artifacts: local + hash pinned only
# ----------------------------------------------------------------------------------------------------------------------
def test_prereq_installer_is_hash_pinned_and_dry_run_never_executes(env, bundle, tmp_path):
    marker = tmp_path / "ran.marker"
    if os.name == "nt":
        art = tmp_path / "fake-docker-installer.cmd"
        art.write_text('@echo off\r\necho. > "%s"\r\n' % marker, encoding="utf-8")
    else:
        art = tmp_path / "fake-docker-installer.sh"
        write_exec(art, "#!/bin/sh\ntouch %s\n" % marker)
    good = hashlib.sha256(art.read_bytes()).hexdigest()
    manifest = tmp_path / "artifacts.json"

    manifest.write_text(json.dumps({"docker": {"file": str(art), "sha256": "1" * 64}}))
    env.run(*env.bundle_args(bundle), "-PrereqArtifacts", str(manifest), "-InstallPrereqs", with_path=False)
    assert env.steps()["A-docker"]["status"] == "FAIL" and "mismatch" in env.steps()["A-docker"]["detail"]
    assert not marker.exists()

    manifest.write_text(json.dumps({"docker": {"file": "https://example.invalid/docker.exe", "sha256": good}}))
    env.run(*env.bundle_args(bundle), "-PrereqArtifacts", str(manifest), with_path=False)
    assert env.steps()["A-docker"]["status"] == "FAIL"

    manifest.write_text(json.dumps({"docker": {"file": str(art), "sha256": good}}))
    env.run(*env.bundle_args(bundle), "-PrereqArtifacts", str(manifest), "-InstallPrereqs", with_path=False)
    assert env.steps()["A-docker"]["status"] == "PASS"
    assert not marker.exists(), "dry-run must never execute an installer"

    r = env.run(*env.bundle_args(bundle), "-PrereqArtifacts", str(manifest), "-InstallPrereqs", "-Apply", "-SkipValidation", "-Start", "none", with_path=False)
    assert marker.exists(), r.stdout
    assert env.steps()["X02-docker"]["status"] == "PASS"


# ----------------------------------------------------------------------------------------------------------------------
# full apply + idempotence + rollback (real MCP, real validation; docker/ollama/tools are shims)
# ----------------------------------------------------------------------------------------------------------------------
def test_full_apply_preserves_existing_then_rolls_back(env, bundle):
    env.make_legacy()
    env.make_sandbox_repo()
    legacy_before = tree_state(env.legacy)
    sandbox_before = tree_state(env.sandbox)
    wf_before = (env.state / "workflows").read_text()
    containers_before = (env.state / "containers").read_text()

    # Windows runners are slower (nested pwsh Update + MCP + validation); stay under pytest-timeout 480.
    r = env.run(*env.bundle_args(bundle), "-Apply", timeout=450)
    out = r.stdout + r.stderr
    s = env.steps()
    assert s["X00"]["status"] == "PASS", out
    assert s["X01"]["status"] == "PASS" and s["X03b"]["status"] == "PASS", out
    assert s["X04a"]["status"] == "PASS" and s["X04b"]["status"] == "PASS", out
    assert s["X05"]["status"] == "PASS", out
    assert s["X07-mcp"]["status"] == "PASS", out
    assert s["X06"]["status"] == "NOT_RUN"
    assert any(tok in s["X06"]["detail"] for tok in ("Windows", "SkipTasks")), s["X06"]["detail"]
    # Hermetic docker: G03 must use the FAKE_STATE shim, never host Docker Desktop.
    assert s["G03"]["status"] == "PASS", (s["G03"], out[-2000:])
    assert "program files" not in s["G03"]["detail"].lower()
    assert "docker desktop" not in out.lower()
    docker_calls = (env.state / "calls.log").read_text(encoding="utf-8")
    assert "info" in docker_calls and "ps" in docker_calls, docker_calls
    for z in ("Z01", "Z02", "Z03", "Z04"):
        assert s[z]["status"] == "PASS", (z, s[z], out)
    # validation really ran against the real MCP started by the installer
    assert s["X08-V02"]["status"] == "PASS" and s["X08-V03"]["status"] == "PASS", out
    assert s["X08-V05"]["status"] == "PASS", s["X08-V05"]
    assert "pmc-validation-scratch" in (env.root / "config" / "pmc-ai.json").read_text()
    assert s["X08-V01"]["status"] == "FAIL", "legacy services 8768-8771 do not run in the cloud: reported honestly as FAIL"
    assert s["X08-V13"]["status"] == "NOT_RUN" and s["X08-V14"]["status"] == "NOT_RUN"

    # existing things are byte-identical
    assert tree_state(env.legacy) == legacy_before
    assert tree_state(env.sandbox) == sandbox_before
    assert (env.sandbox / "unpublished_local_work.txt").read_text() == "Antigravity unpublished change\n"

    # n8n: the existing workflow was not overwritten; only the 2 new ones were imported, inactive, without ids
    assert not (env.state / "OVERWRITE_ATTEMPT").exists()
    wf_after = (env.state / "workflow" if False else env.state / "workflows").read_text()
    assert wf_after.startswith(wf_before) and wf_after.count("|") == wf_before.count("|") + 2
    for f in env.state.glob("imported-*.json"):
        d = json.loads(f.read_text())
        assert d["active"] is False and "id" not in d and d["name"].startswith("PMC 0")
    assert (env.state / "containers").read_text() == containers_before
    calls = (env.state / "calls.log").read_text()
    for forbidden in ("network rm", "network create", "stop", "kill", "rm -f /", "prune", "volume"):
        assert forbidden not in calls.replace("rm -f /tmp/pmc-v4-", "")

    # installed layout, config built from the REAL `ollama list`, adapters through the interface file
    cfg = json.loads((env.root / "config" / "pmc-ai.json").read_text(encoding="utf-8"))
    names = {m["name"] for m in cfg["models"]}
    assert names == {"qwen2.5-coder:7b", "qwen2.5-coder:32b"}, "embedding model skipped, placeholders (14b, codex) absent"
    tiers = {m["name"]: m["tier"] for m in cfg["models"]}
    assert tiers == {"qwen2.5-coder:7b": "S", "qwen2.5-coder:32b": "L"}
    assert cfg["ports"]["mcp"] == env.port and cfg["repos"]["avenqo-sandbox"]["path"] == str(env.sandbox)
    assert "codex" not in cfg["providers"]["external"]
    mcp_svc = next(x for x in cfg["services"] if x["name"] == "mcp")
    assert mcp_svc["restart"][-1] == "PMC-V4-MCP" and str(env.port) in mcp_svc["url"]
    ad = json.loads((env.root / "config" / "adapters.json").read_text(encoding="utf-8"))
    assert ad["adapters"]["v4-engine"]["enabled"] is True
    assert ad["adapters"]["opencode"]["detected"]["available"] is True and ad["adapters"]["opencode"]["enabled"] is True
    assert ad["adapters"]["codex"]["detected"]["available"] is False and ad["adapters"]["codex"]["enabled"] is False
    assert (env.root / "app" / "windows" / "Install-PMC-V4.ps1").exists()
    state = json.loads((env.root / "config" / "install-state.json").read_text())
    assert state["task_prefix"] == "PMC-V4"

    # no secret was copied into backups, reports, journals or logs
    for p in env.root.rglob("*"):
        if p.is_file() and p.stat().st_size < 5_000_000:
            assert env.secret.encode() not in p.read_bytes(), p
    assert not list((env.root / "backups").rglob("*.dpapi")) and not list((env.root / "backups").rglob(".env"))
    backup_dirs = list((env.root / "backups").glob("install-*"))
    assert len(backup_dirs) == 1
    assert any(p.name.startswith("config.json") for p in (backup_dirs[0] / "files").iterdir()), "legacy config was backed up"
    assert (env.root / "data" / "install-reports").exists()

    # idempotent re-run: existing config/adapters/workflows are preserved, running MCP is not restarted
    (env.root / "config" / "pmc-ai.json").write_text(json.dumps({**cfg, "_comment": "edited by Paul"}), encoding="utf-8")
    adp = json.loads((env.root / "config" / "adapters.json").read_text())
    adp["adapters"]["opencode"]["enabled"] = False
    (env.root / "config" / "adapters.json").write_text(json.dumps(adp), encoding="utf-8")
    kept = (env.root / "config" / "pmc-ai.json").read_bytes()
    wf_mid = (env.state / "workflows").read_text()
    # Idempotent re-Apply WITH -Bundle (Paul's path): stop process-started MCP via Get-PortOwnerInfo
    # before Update. Using Get-PortOwner (string) under StrictMode threw XERR "property 'found' missing".
    r2 = env.run(*env.bundle_args(bundle), "-Apply", "-SkipValidation")
    out2 = r2.stdout + r2.stderr
    s2 = env.steps()
    assert "XERR" not in s2 or s2["XERR"]["status"] != "FAIL", out2[-3000:]
    assert "property 'found'" not in out2.lower() and "property « found »" not in out2, out2[-2000:]
    assert s2["X04a"]["status"] == "PASS" and "preserved" in s2["X04a"]["detail"], out2
    assert (env.root / "config" / "pmc-ai.json").read_bytes() == kept
    assert json.loads((env.root / "config" / "adapters.json").read_text())["adapters"]["opencode"]["enabled"] is False
    assert (env.state / "workflows").read_text() == wf_mid, "second run imports nothing new"
    assert s2["X05"]["status"] == "PASS" and "nothing to import" in s2["X05"]["detail"]
    # Windows may stop the process-started MCP before Update (PE file locks); then X07 restarts it.
    assert "X07-mcp" in s2, "second Apply must reach X07 (got keys: %s)" % sorted(s2)
    assert s2["X07-mcp"]["status"] == "PASS", (s2["X07-mcp"], out2[-2000:])
    assert (
        s2["X07-mcp"]["detail"].startswith("already running")
        or "healthz" in s2["X07-mcp"]["detail"]
        or "pmc-ai-engineering" in s2["X07-mcp"]["detail"]
    ), s2["X07-mcp"]["detail"]
    assert tree_state(env.legacy) == legacy_before

    # rollback: dry-run first (changes nothing), then apply
    snap = tree_state(env.root)
    rr = env.run("-Rollback", "-Journal", str(sorted((env.root / "backups").glob("install-*/journal.json"))[0]))
    assert rr.returncode == 0, rr.stdout
    assert tree_state(env.root) == snap, "rollback dry-run must not change anything"
    assert "DRY-RUN: nothing was changed" in rr.stdout
    # Newest-first: re-Apply journal may hold the live MCP PID; rolling it back first undoes the
    # update (often restores prior app). Then roll back the initial install to remove app/venv.
    journals = sorted((env.root / "backups").glob("install-*/journal.json"))
    assert len(journals) >= 1
    ra = None
    for jp in reversed(journals):
        ra = env.run("-Rollback", "-Apply", "-Journal", str(jp))
        assert ra.returncode == 0, ra.stdout + ra.stderr
    rs = env.steps()
    assert rs["R90"]["status"] == "PASS", ra.stdout
    assert not (env.root / "app").exists() and not (env.root / "venv").exists()
    assert any("n8n workflow" in v["name"] and v["status"] == "NOT_RUN" and "INACTIVE" in v["detail"] for v in rs.values())
    assert tree_state(env.legacy) == legacy_before and tree_state(env.sandbox) == sandbox_before
    for _ in range(80):
        if not _port_busy(env.port):
            break
        time.sleep(0.25)
    assert not _port_busy(env.port), ra.stdout
    assert (env.root / "data").exists(), "mission data is never deleted by rollback"
    assert (env.root / "backups").exists()


def test_reapply_with_bundle_and_pmc_n8n_does_not_xerr_on_found(env, bundle):
    """Regression (Paul Apply): existing V4 + running MCP + -N8nContainer pmc-n8n + -Bundle.

    Must use Get-PortOwnerInfo before Update; Get-PortOwner's string has no .found under StrictMode.
    """
    (env.state / "containers").write_text("pmc-n8n|n8nio/n8n\npmc-legacy-api|pmc/legacy\n")
    env.make_legacy()
    env.make_sandbox_repo()
    n8n = ["-N8nContainer", "pmc-n8n"]
    r1 = env.run(*env.bundle_args(bundle), "-Apply", "-SkipValidation", *n8n, timeout=450)
    out1 = r1.stdout + r1.stderr
    s1 = env.steps()
    assert s1["X00"]["status"] == "PASS", out1[-2000:]
    assert "XERR" not in s1, out1[-2000:]
    assert s1["X07-mcp"]["status"] == "PASS", (s1.get("X07-mcp"), out1[-1500:])
    cfg = json.loads((env.root / "config" / "pmc-ai.json").read_text(encoding="utf-8"))
    (env.root / "config" / "pmc-ai.json").write_text(json.dumps({**cfg, "_comment": "reapply"}), encoding="utf-8")
    kept = (env.root / "config" / "pmc-ai.json").read_bytes()
    r2 = env.run(*env.bundle_args(bundle), "-Apply", "-SkipValidation", *n8n, timeout=450)
    out2 = r2.stdout + r2.stderr
    s2 = env.steps()
    assert "XERR" not in s2 or s2["XERR"]["status"] != "FAIL", out2[-3000:]
    assert "property 'found'" not in out2.lower() and "« found »" not in out2, out2[-2000:]
    assert s2["X04a"]["status"] == "PASS" and "preserved" in s2["X04a"]["detail"], out2[-2000:]
    assert (env.root / "config" / "pmc-ai.json").read_bytes() == kept
    assert s2["X07-mcp"]["status"] == "PASS", (s2.get("X07-mcp"), out2[-2000:])


def test_apply_without_n8n_listing_imports_nothing(env, bundle):
    (env.state / "list_fails").write_text("")
    r = env.run(*env.bundle_args(bundle), "-Apply", "-SkipValidation", "-Start", "none")
    s = env.steps()
    assert s["N01"]["status"] == "FAIL" and "nothing will be imported" in s["N01"]["detail"]
    assert s["X05"]["status"] == "NOT_RUN"
    assert "import:workflow" not in (env.state / "calls.log").read_text()


def test_task_prefix_default_comes_from_install_state(tmp_path):
    root = tmp_path / "r"
    (root / "config").mkdir(parents=True)
    script = (f". '{ROOT / 'windows' / 'Common.ps1'}'; "
              f"Get-PmcTaskPrefix -Root '{root}'; (Get-PmcTaskPrefix -Root '{root}' -Explicit 'X')")
    r = subprocess.run([PWSH, "-NoProfile", "-Command", script], capture_output=True, text=True)
    assert r.stdout.split() == ["PMC-AI", "X"], r.stdout + r.stderr
    (root / "config" / "install-state.json").write_text('{"task_prefix": "PMC-V4"}')
    r = subprocess.run([PWSH, "-NoProfile", "-Command", script], capture_output=True, text=True)
    assert r.stdout.split() == ["PMC-V4", "X"]


def test_report_contains_no_secret_and_has_only_three_statuses(env, bundle):
    env.make_legacy()
    env.run(*env.bundle_args(bundle))
    text = env.report.read_text(encoding="utf-8")
    assert env.secret not in text
    data = json.loads(text)
    assert {s["status"] for s in data["steps"]} <= {"PASS", "FAIL", "NOT_RUN"}
    assert data["overall"] in {"PASS", "FAIL", "NOT_RUN"} and data["mode"] == "dry-run"
