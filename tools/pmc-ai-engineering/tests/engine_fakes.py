"""Helpers for the engine tests.

make_fake_cli() writes a small executable that behaves like an editing CLI according to a JSON script. Anything driven by
it is SIMULATED (the real tool is not involved); output texts are copied from real captures of aider 0.86.2 / opencode 1.19.6
so the failure classifiers are exercised against realistic strings.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

FAKE_SRC = r'''#!{py}
import json, os, pathlib, subprocess, sys, time
here = pathlib.Path(__file__).resolve()
cfg = json.loads((here.parent / (here.name + ".json")).read_text(encoding="utf-8"))
args = sys.argv[1:]
if "--version" in args or "-v" in args or (args and args[0] == "version"):
    print(cfg.get("version", "0.0.0"))
    sys.exit(cfg.get("version_exit", 0))
calls = here.parent / (here.name + ".calls")
prev = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
with calls.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"argv": args, "cwd": os.getcwd(), "pwd": os.environ.get("PWD"), "env": sorted(os.environ)}}) + "\n")
runs = cfg["runs"]
run = runs[min(len(prev), len(runs) - 1)]
if sys.stdin and not sys.stdin.isatty() and run.get("read_stdin"):
    (here.parent / (here.name + ".stdin")).write_text(sys.stdin.read(), encoding="utf-8")
if run.get("spawn_child"):
    subprocess.Popen([sys.executable, "-c", "import time,pathlib; time.sleep(3); pathlib.Path(%r).write_text('alive')" % run["spawn_child"]])
time.sleep(run.get("sleep", 0))
if run.get("touch_mission"):
    t = run["touch_mission"]
    p = pathlib.Path(t["wt"]) / t["path"]
    p.write_text(t["content"], encoding="utf-8")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    subprocess.run(["git", "-C", t["wt"], "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", t["wt"], "commit", "-q", "-m", "concurrent change"], check=True, env=env)
for e in run.get("edits", []):
    p = pathlib.Path(os.getcwd()) / e["path"]
    txt = p.read_text(encoding="utf-8")
    p.write_text(txt.replace(e["search"], e["replace"], 1), encoding="utf-8")
for rel, content in run.get("write_files", {{}}).items():
    p = pathlib.Path(os.getcwd()) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    mode = "wb" if isinstance(content, list) else "w"
    if isinstance(content, list):
        p.write_bytes(bytes(content))
    else:
        p.write_text(content, encoding="utf-8", newline="")
sys.stdout.write(run.get("stdout", ""))
sys.stderr.write(run.get("stderr", ""))
sys.exit(run.get("exit", 0))
'''


def make_fake_cli(tmp_path: Path, name: str, runs: list[dict], version: str = "1.0.0", **extra: object) -> Path:
    d = tmp_path / f"bin-{name}"
    d.mkdir(parents=True, exist_ok=True)
    exe = d / name
    exe.write_text(FAKE_SRC.format(py=sys.executable), encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
    (d / f"{name}.json").write_text(json.dumps({"version": version, "runs": runs, **extra}), encoding="utf-8")
    return exe


def calls(exe: Path) -> list[dict]:
    p = exe.parent / (exe.name + ".calls")
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


# captured from real tool output (see /cursor/stores/self/docs/pmc-engines-evidence.md)
AIDER_MISMATCH_OUTPUT = """The LLM did not conform to the edit format.
https://aider.chat/docs/troubleshooting/edit-errors.html

# 1 SEARCH/REPLACE block failed to match!

## SearchReplaceNoExactMatch: This SEARCH block failed to exactly match lines in
calc.py
Only 3 reflections allowed, stopping.
"""
OPENCODE_AMBIGUOUS_EVENT = json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "edit", "state": {
    "status": "error", "error": "Found multiple matches for oldString. Provide more surrounding context to make the match unique."}}})
OPENCODE_LEGACY_AMBIGUOUS = "Error: Invalid or ambiguous edit\n"


def fake_secret() -> str:
    """A credential-shaped string built at runtime so no secret-looking literal is ever committed."""
    return "gh" + "p_" + "A1b2C3d4" * 5


def commit_in(wt: Path, rel: str, content: str, msg: str = "c") -> str:
    (wt / rel).parent.mkdir(parents=True, exist_ok=True)
    (wt / rel).write_text(content, encoding="utf-8", newline="")
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    subprocess.run(["git", "-C", str(wt), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(wt), "commit", "-q", "-m", msg], check=True, env=env)
    return subprocess.run(["git", "-C", str(wt), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


class Crash(BaseException):
    """Simulates the worker process dying: not an Exception, so no adapter/pipeline handler can swallow it."""


class FakeEngine:
    """In-process SIMULATED engine. Each entry of `script` is one run: ("edit", {path: (search, replace)}) | ("fail", kind) |
    ("write", {path: bytes|str}) | ("raise", Exception) | ("crash",) | ("concurrent", wt, rel, content, edits)."""

    def __init__(self, name, script, *, external=False, available=True, reason="", timeout_s=30.0, duration_s=0.0, quota_key=None):
        from pmc_ai.engines import Availability, EngineResult
        self._Av, self._Res = Availability, EngineResult
        self.name, self.script, self.external = name, list(script), external
        self.available, self.reason, self.timeout_s, self.duration_s = available, reason, timeout_s, duration_s
        self.enabled = True
        self.runs: list = []
        self.uses_external_service = external
        if quota_key:
            self.quota_key = quota_key

    def detect(self, task=None, *, force=False):
        return self._Av(self.available, self.reason, version="sim", model="sim-model")

    def describe(self):
        return {"name": self.name, "external": self.external, "enabled": True, "timeout_s": self.timeout_s}

    def run(self, task):
        self.runs.append(task)
        step = self.script[min(len(self.runs) - 1, len(self.script) - 1)]
        kind = step[0]
        base = dict(engine=self.name, external=self.external, duration_s=self.duration_s, model="sim-model", version="sim")
        if kind == "fail":
            return self._Res(ok=False, kind=step[1], message=f"{self.name} simulated {step[1]}", **base)
        if kind == "raise":
            raise step[1]
        if kind == "crash":
            raise Crash()
        if kind == "concurrent":
            _, wt, rel, content = step[:4]
            commit_in(wt, rel, content)
            step = ("edit", step[4])
            kind = "edit"
        if kind == "edit":
            for rel, (search, replace) in step[1].items():
                p = task.workdir / rel
                p.write_text(p.read_text(encoding="utf-8").replace(search, replace, 1), encoding="utf-8", newline="")
        elif kind == "write":
            for rel, content in step[1].items():
                p = task.workdir / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return self._Res(ok=True, **base)


FIX_CALC = {"app/calc.py": ("return a - b", "return a + b")}
