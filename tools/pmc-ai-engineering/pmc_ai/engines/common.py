"""Shared types, process runner and failure classification for the interchangeable editing engines."""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ..scrub import scrub_secrets

# ---- failure kinds ----------------------------------------------------------------------------
AMBIGUOUS_EDIT = "ambiguous_edit"            # OpenCode: "Invalid or ambiguous edit" / multiple matches / oldString not found
SEARCH_REPLACE_MISMATCH = "search_replace_mismatch"  # Aider: SEARCH block did not match
JSON_ERROR = "json_error"
TIMEOUT = "timeout"
QUOTA = "quota"
AUTH = "auth"
MODEL_UNAVAILABLE = "model_unavailable"
ENDPOINT_UNREACHABLE = "endpoint_unreachable"
UNAVAILABLE = "unavailable"
NO_CHANGE = "no_change"
VALIDATION = "validation"
GIT_CONFLICT = "git_conflict"
BUDGET = "budget_exceeded"
BUSY = "busy"
EDIT_REJECTED = "edit_rejected"
ENGINE_ERROR = "engine_error"

# kinds where re-running the same engine with the same input is pointless: fail over instead
DETERMINISTIC_KINDS = {EDIT_REJECTED, AMBIGUOUS_EDIT, SEARCH_REPLACE_MISMATCH, JSON_ERROR, VALIDATION, NO_CHANGE, AUTH, MODEL_UNAVAILABLE, QUOTA}
# kinds that justify one more try of the same engine (after backoff); timeouts fail over instead of re-running a slow engine
TRANSIENT_KINDS = {ENDPOINT_UNREACHABLE, GIT_CONFLICT}
# kinds that suggest the structured (unique-match) engine is the right repair engine
EDIT_FORMAT_KINDS = {AMBIGUOUS_EDIT, SEARCH_REPLACE_MISMATCH, JSON_ERROR}

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (AMBIGUOUS_EDIT, re.compile(r"(?i)invalid or ambiguous edit|found multiple matches for oldstring|multiple matches|"
                                r"found \d+ matches for oldstring|expected exactly one|replaceAll|"
                                r"oldstring not found|could not find the string to replace|string to replace not found|"
                                r"invalid arguments for tool\s*[\"']?edit|missing key")),
    (SEARCH_REPLACE_MISMATCH, re.compile(r"(?i)SearchReplaceNoExactMatch|SEARCH/REPLACE block[s]? failed|did not conform to the edit format|"
                                         r"failed to (?:exactly )?match|UnifiedDiffNoMatch|The SEARCH block")),
    (QUOTA, re.compile(r"(?i)rate.?limit|quota|usage limit|too many requests|(?:http|status|error)[ :]*429\b|\b429 too many|credits? (?:exhausted|depleted)|limit reached|insufficient_quota")),
    (AUTH, re.compile(r"(?i)not logged in|unauthori[sz]ed|(?:http|status|error)[ :]*40[13]\b|\b40[13] (?:unauthorized|forbidden)|invalid api key|incorrect api key|authentication (?:failed|required)|please (?:log ?in|sign in)")),
    (MODEL_UNAVAILABLE, re.compile(r"(?i)model [\"'`]?[\w.:/\-]+[\"'`]? (?:not found|is not available|does not exist)|try pulling it|"
                                   r"model not found|no such model|unknown model|pull model manifest")),
    (JSON_ERROR, re.compile(r"(?i)JSONDecodeError|invalid json|unexpected token|expecting value|malformed json|json parse|failed to parse json|unterminated string")),
    (ENDPOINT_UNREACHABLE, re.compile(r"(?i)connection refused|connecterror|cannot connect|econnrefused|connection error|name or service not known|"
                                      r"failed to establish a new connection|unable to connect|fetch failed")),
]


def matches(kind: str, text: str) -> bool:
    return any(k == kind and pat.search(text or "") for k, pat in _PATTERNS)


def classify_failure(text: str, *, returncode: int | None = None, timed_out: bool = False) -> str:
    """Map engine output to a failure kind. Order matters: edit-format problems win over generic errors."""
    if timed_out:
        return TIMEOUT
    for kind, pat in _PATTERNS:
        if pat.search(text or ""):
            return kind
    return ENGINE_ERROR


# ---- data types --------------------------------------------------------------------------------
@dataclass
class Availability:
    available: bool
    reason: str = ""
    path: str = ""
    version: str = ""
    version_ok: bool = True
    model: str = ""
    models_checked: list[str] = field(default_factory=list)
    # When set (e.g. ["python", "-m", "aider"]), run/build must use this argv prefix instead of [path].
    argv_prefix: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        d = {"available": self.available, "reason": self.reason, "path": self.path, "version": self.version,
             "version_ok": self.version_ok, "model": self.model}
        if self.argv_prefix:
            d["argv_prefix"] = list(self.argv_prefix)
        return d


@dataclass
class EngineTask:
    mission_id: str
    goal: str
    workdir: Path
    size: str = "M"
    files_hint: list[str] = field(default_factory=list)
    edits: list[dict[str, Any]] | None = None
    allowed_paths: list[str] = field(default_factory=list)
    protected_paths: list[str] = field(default_factory=list)
    timeout_s: float = 600.0
    max_diff_lines: int = 1500
    max_files: int = 60
    feedback: str = ""              # why the previous engine failed (given to the next one as a hint)
    role_prompt: str = ""
    context: str = ""               # pre-built repository context (used by the structured engine)
    lessons: str = ""


@dataclass
class EngineResult:
    engine: str
    ok: bool
    kind: str = ""                  # failure kind when not ok
    message: str = ""
    duration_s: float = 0.0
    model: str = ""
    version: str = ""
    returncode: int | None = None
    log_tail: str = ""
    external: bool = False          # consumed an external/quota-limited service
    retry_after_s: float | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"engine": self.engine, "ok": self.ok, "kind": self.kind, "message": self.message[:500],
                "duration_s": round(self.duration_s, 3), "model": self.model, "version": self.version,
                "returncode": self.returncode, "external": self.external, "details": self.details}


@dataclass
class ProcResult:
    returncode: int | None
    stdout: str
    stderr: str
    timed_out: bool
    duration_s: float
    not_found: bool = False


# ---- process runner ----------------------------------------------------------------------------
BASE_ENV_ALLOW = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                  "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "TERM", "NODE_PATH", "SSL_CERT_FILE", "SSL_CERT_DIR",
                  "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME")


def build_env(workdir: Path, *, extra: dict[str, str] | None = None, pass_names: list[str] | tuple[str, ...] = ()) -> dict[str, str]:
    """Allow-list environment. Secrets are only passed when the engine config names them explicitly (env_pass)."""
    env = {k: v for k, v in os.environ.items() if k in BASE_ENV_ALLOW}
    for name in pass_names:
        if name in os.environ:
            env[name] = os.environ[name]
    env.update(extra or {})
    env["PWD"] = str(workdir)            # some CLIs (opencode) resolve relative paths from $PWD, not the real cwd
    env.setdefault("NO_COLOR", "1")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _kill_tree(proc: subprocess.Popen[str]) -> None:
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=15)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass


def _normalize_argv(argv: list[str]) -> list[str]:
    """Make argv CreateProcess-safe on Windows (.cmd/.bat/.py cannot be the image name)."""
    if sys.platform != "win32" or not argv:
        return argv
    first = Path(argv[0])
    suf = first.suffix.lower()
    if suf in (".cmd", ".bat"):
        comspec = os.environ.get("COMSPEC") or "cmd.exe"
        return [comspec, "/c", str(first), *argv[1:]]
    if suf == ".py":
        return [sys.executable, str(first), *argv[1:]]
    return argv


def run_process(argv: list[str], *, cwd: Path, env: dict[str, str], stdin_text: str | None = None, timeout_s: float,
                max_chars: int = 400_000) -> ProcResult:
    """Run argv (never a shell string) with a hard timeout that kills the whole process tree."""
    t0 = time.monotonic()
    argv = _normalize_argv(argv)
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        # 018-H2: CREATE_NO_WINDOW stops cmd.exe/.CMD (opencode/aider) from flashing Windows Terminal.
        # Keep CREATE_NEW_PROCESS_GROUP so timeout kill-tree still works.
        create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | create_no_window
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(argv, cwd=str(cwd), env=env, stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                shell=False, **kwargs)
    except (FileNotFoundError, PermissionError, NotADirectoryError):
        return ProcResult(None, "", "", False, time.monotonic() - t0, not_found=True)
    except OSError as exc:
        # WinError 193: not a valid Win32 application (shebang script, wrong arch, etc.)
        if sys.platform == "win32" and getattr(exc, "winerror", None) == 193:
            return ProcResult(None, "", "", False, time.monotonic() - t0, not_found=True)
        raise
    timed_out = False
    try:
        out, err = proc.communicate(stdin_text, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            out, err = "", ""
    return ProcResult(proc.returncode, (out or "")[-max_chars:], (err or "")[-max_chars:], timed_out, time.monotonic() - t0)


# ---- detection helpers -------------------------------------------------------------------------
_VER = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")


def parse_version(text: str) -> tuple[int, int, int] | None:
    m = _VER.search(text or "")
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)


def version_at_least(found: str, minimum: str) -> bool:
    f, m = parse_version(found), parse_version(minimum)
    if m is None:
        return True
    return f is not None and f >= m


def _prefer_win_exe(path: str) -> str:
    """Prefer a real .exe next to a .cmd/.bat shim (npm/scoop) so CreateProcess does not need cmd.exe."""
    if sys.platform != "win32":
        return path
    p = Path(path)
    if p.suffix.lower() not in (".cmd", ".bat"):
        return path
    exe = p.with_suffix(".exe")
    if exe.is_file():
        return str(exe)
    return path


def resolve_binary(configured: str | None, env_var: str, default_names: tuple[str, ...]) -> str | None:
    cand = os.environ.get(env_var) or configured
    if cand:
        p = Path(cand)
        if p.is_file():
            return _prefer_win_exe(str(p))
        w = shutil.which(cand)
        return _prefer_win_exe(w) if w else None
    for n in default_names:
        w = shutil.which(n)
        if w:
            return _prefer_win_exe(w)
    return None


def probe_version(binary: str, args: tuple[str, ...] = ("--version",), timeout_s: float = 30.0) -> str:
    return probe_version_argv([binary], args=args, timeout_s=timeout_s)


def probe_version_argv(argv: list[str], args: tuple[str, ...] = ("--version",), timeout_s: float = 30.0) -> str:
    """Probe `--version` for a full argv prefix (supports `python -m aider`)."""
    if not argv:
        return ""
    r = run_process([*argv, *args], cwd=Path.cwd(), env=build_env(Path.cwd()), timeout_s=timeout_s)
    if r.not_found or r.timed_out or r.returncode not in (0, None):
        return ""
    return (r.stdout or r.stderr).strip().splitlines()[0][:120] if (r.stdout or r.stderr).strip() else ""


def _unique_paths(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    out: list[Path] = []
    for p in paths:
        key = str(p)
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def _aider_python_candidates(cfg: dict[str, Any] | None = None) -> list[Path]:
    """Python interpreters that may host `python -m aider` (AppLocker often blocks aider.exe)."""
    home = Path(os.environ.get("USERPROFILE") or os.environ.get("HOME") or "")
    cands: list[Path] = []
    env_py = os.environ.get("PMC_AIDER_PYTHON")
    if env_py:
        cands.append(Path(env_py))
    if cfg and cfg.get("python"):
        cands.append(Path(str(cfg["python"])))
    cands.extend([
        home / "PMC-AI-Engineering" / "aider-env" / "Scripts" / "python.exe",
        home / "PMC-AI-Engineering-V4" / "venv-aider" / "Scripts" / "python.exe",
        home / "PMC-AI-Engineering" / "aider-env" / "bin" / "python",
        home / "PMC-AI-Engineering-V4" / "venv-aider" / "bin" / "python",
    ])
    for name in ("python", "python3"):
        w = shutil.which(name)
        if w:
            cands.append(Path(w))
    return _unique_paths(cands)


def resolve_aider_argv(configured: str | None, env_var: str = "PMC_AIDER_BIN",
                       cfg: dict[str, Any] | None = None) -> list[str] | None:
    """Return an argv prefix that can run Aider, preferring a live probe over PATH presence.

    Windows AppLocker/WDAC often blocks `Scripts\\aider.exe` while `python -m aider` still works.
    Discovery order: env/config bin → PATH → known install dirs → `python -m aider` candidates.
    """
    home = Path(os.environ.get("USERPROFILE") or os.environ.get("HOME") or "")
    exe_candidates: list[str] = []
    cand = os.environ.get(env_var) or configured
    if cand:
        exe_candidates.append(cand)
    which_aider = shutil.which("aider")
    if which_aider:
        exe_candidates.append(which_aider)
    for p in (
        home / "PMC-AI-Engineering-V4" / "venv-aider" / "Scripts" / "aider.exe",
        home / "PMC-AI-Engineering" / "aider-env" / "Scripts" / "aider.exe",
        home / "PMC-AI-Engineering-V4" / "venv-aider" / "bin" / "aider",
        home / "PMC-AI-Engineering" / "aider-env" / "bin" / "aider",
    ):
        if p.is_file():
            exe_candidates.append(str(p))

    tried: set[str] = set()
    for raw in exe_candidates:
        if raw in tried:
            continue
        tried.add(raw)
        path = Path(raw)
        resolved: str | None
        if path.is_file():
            resolved = _prefer_win_exe(str(path.resolve()))
        else:
            w = shutil.which(raw)
            resolved = _prefer_win_exe(w) if w else None
        if not resolved:
            continue
        if probe_version_argv([resolved]):
            return [resolved]
        # Exe present but not runnable (AppLocker): try sibling interpreter -m aider.
        sibling = Path(resolved).parent / ("python.exe" if sys.platform == "win32" else "python")
        if sibling.is_file():
            launch = [str(sibling.resolve()), "-m", "aider"]
            if probe_version_argv(launch):
                return launch

    for py in _aider_python_candidates(cfg):
        if not py.is_file():
            continue
        launch = [str(py.resolve()), "-m", "aider"]
        if probe_version_argv(launch):
            return launch
    return None


def is_local_endpoint(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1", "host.docker.internal"):
        return True
    return bool(re.match(r"^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)", host))


def tail(text: str, n: int = 800) -> str:
    return scrub_secrets((text or "")[-n:])
