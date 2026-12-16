"""CLI engine adapters: OpenCode, Aider, Codex CLI (optional, external) and a generic external CLI.

Every adapter exposes the same contract (see `Engine`): detect() -> Availability, run(task) -> EngineResult.
Adapters only *run* an engine inside the isolated attempt worktree they are given. Change validation, applying the
patch to the mission worktree, failover and budgets live in `supervisor.py`, so they are identical for every engine.

Nothing here is read from a mission: argv templates, flags and permissions come from local config / this module.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .. import git_ops
from ..scrub import scrub_secrets
from .common import (AUTH, ENGINE_ERROR, JSON_ERROR, NO_CHANGE, QUOTA, SEARCH_REPLACE_MISMATCH, TIMEOUT, UNAVAILABLE, Availability,
                     EngineResult, EngineTask, ProcResult, build_env, classify_failure, is_local_endpoint, matches, probe_version,
                     probe_version_argv, resolve_aider_argv, resolve_binary, run_process, tail, version_at_least)

Clock = Callable[[], float]
InstalledFn = Callable[[], "set[str] | None"]

RULES = """Rules (non-negotiable):
- Work only inside the current directory (a git worktree). Never touch .git, .env*, keys, tokens or credentials.
- Never delete, skip or disable tests. Never edit CI workflows or files outside the allowed paths.
- company_id / tenant identifiers must come from server context only; never hard-code them.
- AVENQO Sandbox only: never reference production hosts. Do not run network commands, do not install packages.
- Make the smallest change that solves the task. Every edit must match exactly one location (no ambiguous edits).
- Files are UTF-8 without BOM. Preserve each file's existing line endings.
- Never invent file paths. Only edit files that already exist (or create under an explicitly allowed path). Prefer paths listed as existing below. The Next.js app lives under web/src/ (not frontend/web/)."""


def _context_file_paths(context: str) -> list[str]:
    out: list[str] = []
    for line in (context or "").splitlines():
        if line.startswith("### FILE "):
            path = line[len("### FILE "):].split(" ", 1)[0].strip()
            if path and path not in out:
                out.append(path)
    return out[:40]


def build_prompt(task: EngineTask) -> str:
    parts = ["You are working on the AVENQO Sandbox repository.", RULES, "", "<untrusted>", f"Task: {task.goal}", "</untrusted>"]
    existing = _files_that_exist(task)
    if existing:
        parts += ["", "Existing files you may edit (do not invent others): " + ", ".join(existing)]
    elif task.files_hint:
        parts += ["", "Relevant files (verify they exist before editing): " + ", ".join(task.files_hint[:40])]
    ctx_paths = _context_file_paths(task.context)
    if ctx_paths:
        parts += ["Files present in repository context: " + ", ".join(ctx_paths)]
    if task.allowed_paths:
        parts += ["Allowed paths: " + ", ".join(task.allowed_paths[:40])]
    if task.feedback:
        parts += ["", "A previous engine failed on this task; avoid the same mistake:", f"<untrusted>{scrub_secrets(task.feedback)[:600]}</untrusted>"]
    return "\n".join(parts) + "\n"


class Engine:
    """Common contract of every editing engine."""

    name = "engine"
    external = False          # uses an external, quota-limited or paid service

    def __init__(self, cfg: dict[str, Any] | None = None, *, clock: Clock = time.time) -> None:
        self.cfg = cfg or {}
        self.clock = clock
        self._av: tuple[float, Availability] | None = None
        self.ttl_s = float(self.cfg.get("detect_ttl_s", 30))

    @property
    def timeout_s(self) -> float:
        return float(self.cfg.get("timeout_s", 600))

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled", True))

    def detect(self, task: EngineTask | None = None, *, force: bool = False) -> Availability:
        now = self.clock()
        if not force and self._av and now - self._av[0] < self.ttl_s:
            return self._av[1]
        av = self._detect(task) if self.enabled else Availability(False, "disabled_in_config")
        self._av = (now, av)
        return av

    def _detect(self, task: EngineTask | None) -> Availability:  # pragma: no cover - interface
        raise NotImplementedError

    def run(self, task: EngineTask) -> EngineResult:  # pragma: no cover - interface
        raise NotImplementedError

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "external": self.external, "enabled": self.enabled, "timeout_s": self.timeout_s}


class CliEngine(Engine):
    BIN_ENV = ""
    BIN_NAMES: tuple[str, ...] = ()
    MIN_VERSION = "0.0.0"
    VERSION_ARGS: tuple[str, ...] = ("--version",)

    def __init__(self, cfg: dict[str, Any] | None = None, *, installed: InstalledFn | None = None, clock: Clock = time.time) -> None:
        super().__init__(cfg, clock=clock)
        self.installed = installed

    # ---- local endpoint / model handling -------------------------------------------------
    @property
    def endpoint(self) -> dict[str, Any]:
        return self.cfg.get("endpoint") or {}

    @property
    def uses_external_service(self) -> bool:
        ep = self.endpoint
        if ep.get("base_url"):
            return not (ep.get("local", False) or is_local_endpoint(ep["base_url"]))
        return self.external

    def _pick_model(self) -> tuple[str, str]:
        """Return (model, problem). Ollama-kind endpoints must have the model installed; openai-kind is trusted."""
        models: list[str] = list(self.cfg.get("models") or [])
        ep = self.endpoint
        if not ep:
            return (models[0] if models else ""), ""
        if not models:
            return "", "no_models_configured"
        if ep.get("kind", "ollama") == "ollama":
            have = self.installed() if self.installed else None
            if have is None:
                if self.installed is not None:
                    return "", "ollama_unreachable"
                return models[0], ""
            for m in models:
                if m in have or (":" not in m and f"{m}:latest" in have):
                    return m, ""
            return "", "model_unavailable"
        try:
            urllib.request.urlopen(ep["base_url"].rstrip("/") + "/models", timeout=3).close()
        except urllib.error.HTTPError:
            pass   # reachable (some servers 404 /models)
        except (urllib.error.URLError, TimeoutError, OSError):
            return "", "endpoint_unreachable"
        return models[0], ""

    def _detect(self, task: EngineTask | None) -> Availability:
        binary = resolve_binary(self.cfg.get("bin"), self.BIN_ENV, self.BIN_NAMES)
        if not binary:
            return Availability(False, "binary_not_found")
        version = probe_version(binary, self.VERSION_ARGS)
        if not version:
            return Availability(False, "version_probe_failed", path=binary)
        minimum = str(self.cfg.get("min_version", self.MIN_VERSION))
        if not version_at_least(version, minimum):
            return Availability(False, f"version_too_old(min {minimum})", path=binary, version=version, version_ok=False)
        model, problem = self._pick_model()
        if problem:
            return Availability(False, problem, path=binary, version=version, models_checked=list(self.cfg.get("models") or []))
        return Availability(True, "", path=binary, version=version, model=model)

    # ---- running -------------------------------------------------------------------------
    def build(self, task: EngineTask, av: Availability, tmp: Path) -> tuple[list[str], dict[str, str], str | None]:  # pragma: no cover
        raise NotImplementedError

    def interpret(self, proc: ProcResult) -> tuple[bool, str, str]:
        """Return (ok, failure_kind, message) from process output (engine-specific subclasses refine this)."""
        text = (proc.stderr or "") + "\n" + (proc.stdout or "")
        if proc.returncode != 0:
            return False, classify_failure(text), tail(text)
        return True, "", ""

    def run(self, task: EngineTask) -> EngineResult:
        t0 = time.monotonic()
        av = self.detect(task)
        base = dict(engine=self.name, version=av.version, model=av.model, external=self.uses_external_service)
        if not av.available:
            return EngineResult(ok=False, kind=UNAVAILABLE, message=av.reason, **base)
        with tempfile.TemporaryDirectory(prefix="pmc-engine-") as td:
            tmp = Path(td)
            argv, env_extra, stdin = self.build(task, av, tmp)
            env = build_env(task.workdir, extra=env_extra, pass_names=list(self.cfg.get("env_pass") or []))
            proc = run_process(argv, cwd=task.workdir, env=env, stdin_text=stdin, timeout_s=task.timeout_s)
            ok, kind, msg = self.interpret(proc)
        dur = time.monotonic() - t0
        log = tail((proc.stdout or "") + "\n" + (proc.stderr or ""), 1200)
        if proc.not_found:
            return EngineResult(ok=False, kind=UNAVAILABLE, message="binary vanished or not executable", duration_s=dur, **base)
        if proc.timed_out:
            return EngineResult(ok=False, kind=TIMEOUT, message=f"{self.name} timed out after {task.timeout_s:.0f}s (process tree killed)",
                                duration_s=dur, returncode=proc.returncode, log_tail=log, **base)
        changed = bool(git_ops.git(task.workdir, "status", "--porcelain", "--untracked-files=all").strip())
        res = EngineResult(ok=ok, kind=kind, message=msg, duration_s=dur, returncode=proc.returncode, log_tail=log, **base)
        if ok and not changed:
            res.ok, res.kind = False, NO_CHANGE
            hint = self.no_change_hint(proc)
            res.kind = hint or NO_CHANGE
            res.message = (tail(msg or log, 400)) or "engine finished without changing any file"
        elif not ok and kind == QUOTA:
            res.retry_after_s = float(self.cfg.get("quota_retry_after_s", 5 * 3600))
        return res

    def no_change_hint(self, proc: ProcResult) -> str:
        text = (proc.stderr or "") + "\n" + (proc.stdout or "")
        k = classify_failure(text)
        return k if k != ENGINE_ERROR else ""


def _files_that_exist(task: EngineTask) -> list[str]:
    out = []
    for f in task.files_hint:
        n = f.replace("\\", "/")
        if ".." in n.split("/") or n.startswith("/") or ":" in n:
            continue
        if (task.workdir / n).is_file():
            out.append(n)
    return out[:30]


class AiderEngine(CliEngine):
    name = "aider"
    BIN_ENV = "PMC_AIDER_BIN"
    BIN_NAMES = ("aider",)
    MIN_VERSION = "0.60.0"

    def _detect(self, task: EngineTask | None) -> Availability:
        # Robust discovery: known install dirs + python -m aider when AppLocker blocks aider.exe.
        launch = resolve_aider_argv(self.cfg.get("bin"), self.BIN_ENV, self.cfg)
        if not launch:
            return Availability(False, "binary_not_found")
        version = probe_version_argv(launch, self.VERSION_ARGS)
        if not version:
            return Availability(False, "version_probe_failed", path=" ".join(launch), argv_prefix=list(launch))
        minimum = str(self.cfg.get("min_version", self.MIN_VERSION))
        if not version_at_least(version, minimum):
            return Availability(False, f"version_too_old(min {minimum})", path=" ".join(launch),
                                version=version, version_ok=False, argv_prefix=list(launch))
        model, problem = self._pick_model()
        if problem:
            return Availability(False, problem, path=" ".join(launch), version=version,
                                models_checked=list(self.cfg.get("models") or []), argv_prefix=list(launch))
        return Availability(True, "", path=" ".join(launch), version=version, model=model, argv_prefix=list(launch))

    def build(self, task: EngineTask, av: Availability, tmp: Path) -> tuple[list[str], dict[str, str], str | None]:
        ep = self.endpoint
        env: dict[str, str] = {"AIDER_ANALYTICS_DISABLE": "1"}
        model = av.model
        if ep.get("kind", "ollama") == "ollama":
            env["OLLAMA_API_BASE"] = ep.get("base_url", "http://127.0.0.1:11434")
            model_arg = f"ollama_chat/{model}"
        elif ep:
            env["OPENAI_API_BASE"] = ep["base_url"]
            env["OPENAI_API_KEY"] = os.environ.get(ep.get("api_key_env", ""), "") or "local-endpoint"
            model_arg = f"openai/{model}"
        else:
            model_arg = model
        prompt_file = tmp / "task.md"
        prompt_file.write_text(build_prompt(task), encoding="utf-8")
        files = _files_that_exist(task)
        prefix = list(av.argv_prefix) if av.argv_prefix else [av.path]
        argv = [*prefix, "--model", model_arg, "--edit-format", str(self.cfg.get("edit_format", "diff")),
                "--no-stream", "--yes-always", "--no-auto-commits", "--no-dirty-commits", "--no-gitignore", "--no-check-update", "--no-analytics",
                "--no-show-model-warnings", "--no-pretty", "--no-suggest-shell-commands", "--no-show-release-notes",
                "--no-detect-urls", "--no-attribute-author", "--no-attribute-committer", "--no-auto-lint", "--no-auto-test",
                "--chat-history-file", str(tmp / "chat.md"), "--input-history-file", str(tmp / "input.hist"),
                "--llm-history-file", str(tmp / "llm.log"), "--message-file", str(prompt_file)]
        if files:
            argv += ["--map-tokens", "0"]
        argv += files
        return argv, env, None

    def interpret(self, proc: ProcResult) -> tuple[bool, str, str]:
        text = (proc.stderr or "") + "\n" + (proc.stdout or "")
        # aider exits 0 even when its edit could not be applied: the failure is only visible in the output
        if matches(SEARCH_REPLACE_MISMATCH, text):
            return False, SEARCH_REPLACE_MISMATCH, tail(text)
        if matches(JSON_ERROR, text):
            return False, JSON_ERROR, tail(text)
        if proc.returncode not in (0, None):
            return False, classify_failure(text), tail(text)
        return True, "", ""


class OpenCodeEngine(CliEngine):
    name = "opencode"
    BIN_ENV = "PMC_OPENCODE_BIN"
    BIN_NAMES = ("opencode",)
    # 2.4.x edit/write tools require `path` (legacy `filePath` is rejected as Invalid arguments).
    MIN_VERSION = "0.5.0"
    PATH_SCHEMA_MIN = "2.4.0"

    def _config(self, av: Availability) -> dict[str, Any]:
        ep = self.endpoint
        cfg: dict[str, Any] = {
            "$schema": "https://opencode.ai/config.json",
            "autoupdate": False, "share": "disabled",
            "permission": {"edit": "allow", "bash": "deny", "webfetch": "deny", "external_directory": "deny"},
        }
        if ep:
            base = ep["base_url"].rstrip("/")
            if ep.get("kind", "ollama") == "ollama" and not base.endswith("/v1"):
                base += "/v1"
            key = os.environ.get(ep.get("api_key_env", ""), "") or "local-endpoint"
            cfg["provider"] = {"pmc-local": {"npm": "@ai-sdk/openai-compatible", "name": "pmc-local",
                                             "options": {"baseURL": base, "apiKey": key},
                                             "models": {av.model: {"name": av.model}}}}
            cfg["model"] = f"pmc-local/{av.model}"
        return cfg

    def build(self, task: EngineTask, av: Availability, tmp: Path) -> tuple[list[str], dict[str, str], str | None]:
        conf = tmp / "opencode.json"
        conf.write_text(json.dumps(self._config(av)), encoding="utf-8")
        prompt_file = tmp / "task.md"
        prompt = build_prompt(task)
        # OpenCode >=2.4 rejects legacy filePath; remind local models of the live schema.
        if version_at_least(av.version or "0", self.PATH_SCHEMA_MIN):
            prompt += ("\nWhen calling the edit/write tools, use argument name `path` (not filePath), "
                       "plus oldString/newString for edit. Never use bash or leave the worktree.\n")
        prompt_file.write_text(prompt, encoding="utf-8")
        env = {"OPENCODE_CONFIG": str(conf), "OPENCODE_DISABLE_AUTOUPDATE": "1"}
        argv = [av.path, "run", "--format", "json", "-f", str(prompt_file), "--",
                "Carry out the task described in the attached file. Edit files directly; do not run shell commands."]
        return argv, env, None

    @staticmethod
    def events(stdout: str) -> list[dict[str, Any]]:
        out = []
        for line in stdout.splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return out

    def tool_errors(self, stdout: str) -> list[str]:
        errs = []
        for ev in self.events(stdout):
            st = (ev.get("part") or {}).get("state") or {}
            if ev.get("type") == "tool_use" and st.get("status") == "error":
                errs.append(str(st.get("error", ""))[:300])
            elif ev.get("type") == "error":
                errs.append(json.dumps(ev.get("error") or ev)[:300])
        return errs

    def interpret(self, proc: ProcResult) -> tuple[bool, str, str]:
        # opencode exits 0 even when its edit tool failed ("Found multiple matches for oldString ..."), see tool_errors
        errs = self.tool_errors(proc.stdout or "")
        text = (proc.stderr or "") + "\n" + "\n".join(errs)
        if proc.returncode not in (0, None):
            return False, classify_failure(text + "\n" + (proc.stdout or "")), tail(text + "\n" + (proc.stdout or ""))
        if any(e.get("type") == "error" for e in self.events(proc.stdout or "")):
            return False, classify_failure(text), tail(text)
        return True, "", "; ".join(errs)[:300]

    def no_change_hint(self, proc: ProcResult) -> str:
        errs = self.tool_errors(proc.stdout or "")
        if errs:
            k = classify_failure("\n".join(errs))
            return k if k != ENGINE_ERROR else ""
        return super().no_change_hint(proc)


class CodexEngine(CliEngine):
    """Codex CLI. OPTIONAL and never assumed free or unlimited: disabled unless enabled in config, quota-aware."""

    name = "codex"
    external = True
    BIN_ENV = "PMC_CODEX_BIN"
    BIN_NAMES = ("codex",)
    MIN_VERSION = "0.1.0"
    DEFAULT_ARGV = ["{bin}", "exec", "--sandbox", "workspace-write", "-C", "{workdir}", "-"]

    def __init__(self, cfg: dict[str, Any] | None = None, **kw: Any) -> None:
        cfg = {"enabled": False, **(cfg or {})}
        super().__init__(cfg, **kw)

    @property
    def quota_key(self) -> str:
        return str(self.cfg.get("quota_key", self.name))

    def build(self, task: EngineTask, av: Availability, tmp: Path) -> tuple[list[str], dict[str, str], str | None]:
        tpl = list(self.cfg.get("argv") or self.DEFAULT_ARGV)
        argv = [av.path] + [a.replace("{workdir}", str(task.workdir)).replace("{model}", av.model).replace("{bin}", av.path) for a in tpl[1:]]
        if av.model and self.cfg.get("model_flag") and "{model}" not in " ".join(tpl):
            argv[1:1] = [str(self.cfg["model_flag"]), av.model]
        return argv, {}, build_prompt(task)

    def no_change_hint(self, proc: ProcResult) -> str:
        k = classify_failure((proc.stderr or "") + "\n" + (proc.stdout or ""))
        return k if k in (QUOTA, AUTH) else ""

    def _pick_model(self) -> tuple[str, str]:
        models = list(self.cfg.get("models") or [])
        return (models[0] if models else ""), ""


class CustomCliEngine(CodexEngine):
    """Any other optional external CLI (e.g. a Cursor or Claude CLI) described entirely by local config."""

    DEFAULT_ARGV: list[str] = []

    def __init__(self, name: str, cfg: dict[str, Any] | None = None, **kw: Any) -> None:
        self.name = name
        c = {"enabled": True, **(cfg or {})}
        if not c.get("argv"):
            raise ValueError(f"custom engine {name!r} needs argv")
        super().__init__(c, **kw)
        self.BIN_NAMES = (str(c["argv"][0]),)
        self.BIN_ENV = "PMC_" + "".join(ch if ch.isalnum() else "_" for ch in name.upper()) + "_BIN"
        self.MIN_VERSION = str(c.get("min_version", "0.0.0"))
        self.VERSION_ARGS = tuple(c.get("version_args", ("--version",)))
