"""Isolated git workspaces for engine attempts, and strict validation of what an engine changed.

Each engine attempt runs in its own detached `git worktree` created from the mission worktree's HEAD. Nothing an
engine does can touch the mission worktree until the change has been validated and applied as a patch; a failed
or timed-out attempt is simply deleted, so engines can fail over without leaving partial edits behind.
"""
from __future__ import annotations

import fnmatch
import os
import re
import shutil
import stat
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from .. import git_ops
from ..edit_engine import BOM, MAX_FILE_BYTES
from ..scrub import contains_secret, is_secret_path

# files that engines drop next to the code and that must never reach a commit
ARTIFACT_RE = re.compile(r"(^|/)(\.aider[^/]*|\.opencode(/.*)?|\.codex(/.*)?|\.pmc-engine[^/]*)(/.*)?$")
_SR_RE = re.compile(r"(?m)^(?:<{7} SEARCH|>{7} REPLACE)\s*$")
_CONFLICT_RE = re.compile(r"(?ms)^<{7} \S.*^={7}\s*$.*^>{7} \S")


class GitConflict(Exception):
    pass


@dataclass
class Violation:
    rule: str
    path: str = ""
    detail: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"rule": self.rule, "path": self.path, "detail": self.detail}


@dataclass
class ValidationReport:
    ok: bool
    violations: list[Violation] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)
    diff_lines: int = 0

    def summary(self) -> str:
        return "; ".join(f"{v.rule}({v.path})" if v.path else v.rule for v in self.violations[:6])

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "violations": [v.as_dict() for v in self.violations[:20]],
                "changed_files": self.changed_files[:50], "diff_lines": self.diff_lines}


def _git_bytes(cwd: Path, *args: str, check: bool = True, timeout: float = 120.0) -> bytes:
    cp = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, timeout=timeout, shell=False,
                        env={**os.environ, **git_ops.IDENT, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"})
    if check and cp.returncode != 0:
        err = cp.stderr.decode("utf-8", "replace")[-300:] if cp.stderr else ""
        out = cp.stdout.decode("utf-8", "replace")[-200:] if cp.stdout else ""
        detail = err or out or "(no stderr/stdout)"
        raise git_ops.GitError(f"git {' '.join(args[:2])} failed rc={cp.returncode}: {detail}")
    return cp.stdout


def _rmtree(path: Path) -> None:
    """Best-effort recursive delete. Retries on Windows where hard-killed engines leave locked files briefly."""
    import sys
    import time

    def onerror(func: Any, p: str, _exc: Any) -> None:
        try:
            Path(p).chmod(stat.S_IWRITE)
            func(p)
        except OSError:
            pass

    attempts = 6 if sys.platform == "win32" else 1
    for i in range(attempts):
        if not path.exists():
            return
        try:
            shutil.rmtree(path, onerror=onerror)
        except OSError:
            pass
        if not path.exists():
            return
        if sys.platform == "win32":
            time.sleep(0.15 * (i + 1))


# ---- attempt workspaces ---------------------------------------------------------------------------
def attempts_root(data_dir: Path) -> Path:
    return Path(data_dir) / "attempts"


def create_attempt(mission_wt: Path, root: Path, mission_id: str, n: int) -> tuple[Path, str]:
    """Detached worktree at the mission worktree's current HEAD. Returns (path, base_sha)."""
    if not re.fullmatch(r"[A-Za-z0-9._\-]{1,80}", mission_id):
        raise git_ops.GitError(f"bad mission id {mission_id!r}")
    base = git_ops.head_sha(mission_wt)
    path = Path(root) / f"{mission_id}-a{n}"
    if path.exists():
        remove_attempt(mission_wt, root, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    git_ops.git(mission_wt, "worktree", "add", "--detach", str(path), base)
    return path, base


def remove_attempt(mission_wt: Path, root: Path, path: Path) -> None:
    """Delete an attempt worktree. Refuses anything that is not directly under the attempts root."""
    p, r = Path(path).resolve(), Path(root).resolve()
    if p.parent != r:
        raise git_ops.GitError(f"refusing to remove a path outside the attempts root: {path}")
    if p.exists():
        # git_ops.git blocks --force by design (mission safety). Attempt cleanup is internal-only,
        # so call git directly here; fall back to rmtree if the worktree is already deregistered/locked.
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(p)],
            cwd=str(mission_wt), capture_output=True, timeout=60, shell=False,
            env={**os.environ, **git_ops.IDENT, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"},
        )
        if p.exists():
            _rmtree(p)
        # Windows may leave an empty shell directory after worktree remove / hard-kill.
        if p.exists():
            try:
                p.rmdir()
            except OSError:
                _rmtree(p)
    git_ops.git(mission_wt, "worktree", "prune", check=False)


def cleanup_orphans(mission_wt: Path, root: Path, mission_id: str) -> list[str]:
    """Remove attempt worktrees left by a crashed worker (service restart / interrupted mission)."""
    removed: list[str] = []
    r = Path(root)
    if r.exists():
        for p in sorted(r.glob(f"{mission_id}-a*")):
            if p.is_dir():
                name = p.name
                remove_attempt(mission_wt, r, p)
                if not p.exists():
                    removed.append(name)
    if Path(mission_wt).exists():
        git_ops.git(mission_wt, "worktree", "prune", check=False)
    return removed


def _only_tool_patterns(path: Path) -> bool:
    try:
        lines = [x.strip() for x in path.read_text(encoding="utf-8").splitlines() if x.strip() and not x.strip().startswith("#")]
    except (OSError, UnicodeDecodeError):
        return False
    return bool(lines) and all(ARTIFACT_RE.match(x.lstrip("/").rstrip("*/")) or ARTIFACT_RE.match(x.lstrip("/")) for x in lines)


def strip_artifacts(workdir: Path) -> list[str]:
    """Delete tool droppings (.aider*, .opencode, ...) so they never become part of a change.

    Best-effort: a transient `git ls-files --others` failure must not abort a successful engine edit
    (Mission 020/021: empty-stderr GitError was classified as structured engine_error).
    """
    try:
        out = _git_bytes(workdir, "ls-files", "--others", "--exclude-standard", "-z").decode("utf-8", "replace")
    except git_ops.GitError:
        return []
    removed: list[str] = []
    for rel in filter(None, out.split("\0")):
        if rel == ".gitignore" and _only_tool_patterns(Path(workdir) / rel):
            (Path(workdir) / rel).unlink()          # a NEW .gitignore that only hides the tool's own files (aider does this)
            removed.append(rel)
            continue
        top = rel.split("/")[0] if ARTIFACT_RE.match(rel.split("/")[0]) else None
        if top and top not in removed:
            tp = Path(workdir) / top
            if tp.is_dir():
                _rmtree(tp)
            elif tp.exists():
                tp.unlink()
            removed.append(top)
    return removed


def _path_allowed(path: str, allowed: list[str]) -> bool:
    if not allowed:
        return True
    for pat in allowed:
        pat = pat.replace("\\", "/")
        if pat.endswith("/") and path.startswith(pat):
            return True
        if fnmatch.fnmatch(path, pat) or path == pat:
            return True
    return False


def validate_changes(workdir: Path, base: str, *, allowed_paths: list[str] | None = None, protected_paths: list[str] | None = None,
                     max_diff_lines: int = 1500, max_files: int = 60) -> ValidationReport:
    """Check an engine's working-tree changes against `base`.

    Rules: no empty change, paths confined to the repo and to allowed_paths, never protected/secret paths, UTF-8 text only,
    no BOM introduced or dropped, no leaked SEARCH/REPLACE or merge-conflict markers, no credential-like added lines,
    no symlinks, bounded diff size / file count.
    """
    v: list[Violation] = []
    strip_artifacts(workdir)
    git_ops.git(workdir, "add", "-A")
    raw = _git_bytes(workdir, "-c", "core.quotepath=false", "diff", "--cached", "--no-renames", "--raw", "-z", base).decode("utf-8", "replace")
    toks = raw.split("\0")
    entries: list[tuple[str, str, str, str]] = []   # (status, path, old_mode, new_mode)
    i = 0
    while i + 1 < len(toks) and toks[i].startswith(":"):
        meta = toks[i][1:].split()
        entries.append((meta[4][0], toks[i + 1], meta[0], meta[1]))
        i += 2
    if not entries:
        return ValidationReport(False, [Violation("no_change", detail="the engine produced no change")], [], 0)
    files = [p for _, p, _, _ in entries]
    if len(files) > max_files:
        v.append(Violation("too_many_files", detail=f"{len(files)} files > limit {max_files}"))
    stat_out = git_ops.git(workdir, "-c", "core.quotepath=false", "diff", "--cached", "--no-renames", "--numstat", base)
    total = 0
    binary: set[str] = set()
    for line in stat_out.splitlines():
        a, d, p = line.split("\t", 2)
        if a == "-" or d == "-":
            binary.add(p)
        else:
            total += int(a) + int(d)
    if total > max_diff_lines:
        v.append(Violation("diff_too_large", detail=f"{total} changed lines > limit {max_diff_lines}"))
    patch = git_ops.git(workdir, "diff", "--cached", "--no-renames", "--no-color", "-U0", base)
    cur = ""
    for pl in patch.splitlines():
        if pl.startswith("+++ b/"):
            cur = pl[6:]
        elif pl.startswith("+") and not pl.startswith("+++") and contains_secret(pl[1:]):
            v.append(Violation("secret_in_diff", cur, "credential-like text added"))
            break
    for status, path, _old_mode, new_mode in entries:
        norm = path.replace("\\", "/")
        pp = PurePosixPath(norm)
        if pp.is_absolute() or ".." in pp.parts or ".git" in pp.parts:
            v.append(Violation("path_unsafe", path))
            continue
        if status != "D" and is_secret_path(norm):
            v.append(Violation("secret_file", path))
        if any(fnmatch.fnmatch(norm, pat) for pat in (protected_paths or [])):
            v.append(Violation("protected_path", path, "requires an owner-made change"))
        elif not _path_allowed(norm, allowed_paths or []):
            v.append(Violation("path_not_allowed", path, f"outside allowed paths {allowed_paths}"))
        if status == "D":
            continue
        if new_mode == "120000":
            v.append(Violation("symlink", path))
            continue
        if path in binary:
            v.append(Violation("binary_file", path))
            continue
        full = Path(workdir) / path
        try:
            data = full.read_bytes()
        except OSError:
            v.append(Violation("unreadable", path))
            continue
        if len(data) > MAX_FILE_BYTES:
            v.append(Violation("too_large_file", path, f"{len(data)} bytes"))
            continue
        try:
            text = (data[len(BOM):] if data.startswith(BOM) else data).decode("utf-8")
        except UnicodeDecodeError:
            v.append(Violation("not_utf8", path))
            continue
        had_bom_before = False
        if status != "A":
            old = _git_bytes(workdir, "show", f"{base}:{path}", check=False)
            had_bom_before = old.startswith(BOM)
        has_bom = data.startswith(BOM)
        if has_bom and not had_bom_before:
            v.append(Violation("bom_introduced", path, "UTF-8 BOM added; files must be UTF-8 without BOM"))
        elif had_bom_before and not has_bom:
            v.append(Violation("bom_removed", path, "existing BOM dropped by the engine"))
        if not norm.endswith((".md", ".rst", ".txt")) and (_SR_RE.search(text) or _CONFLICT_RE.search(text)):
            v.append(Violation("markers_in_file", path, "SEARCH/REPLACE or merge-conflict markers left in the file"))
    return ValidationReport(not v, v, sorted(set(files)), total)


def apply_attempt(mission_wt: Path, attempt_wt: Path, base: str, patch_path: Path) -> list[str]:
    """Transfer the validated change into the mission worktree as an uncommitted patch.

    Raises GitConflict if the mission worktree moved in a way that makes the patch not apply cleanly.
    The pipeline then commits it with its own message, exactly as for structured edits.
    """
    git_ops.git(attempt_wt, "add", "-A")
    patch = _git_bytes(attempt_wt, "diff", "--cached", "--no-renames", "--binary", "--full-index", base)
    patch_path.parent.mkdir(parents=True, exist_ok=True)
    patch_path.write_bytes(patch)
    try:
        git_ops.git(mission_wt, "apply", "--check", "--whitespace=nowarn", str(patch_path))
        git_ops.git(mission_wt, "apply", "--whitespace=nowarn", str(patch_path))
    except git_ops.GitError as exc:
        raise GitConflict(f"change does not apply to the mission worktree (it moved or conflicts): {exc}") from exc
    finally:
        try:
            patch_path.unlink()
        except OSError:
            pass
    out = _git_bytes(mission_wt, "-c", "core.quotepath=false", "diff", "--name-only", "-z", "HEAD").decode("utf-8", "replace")
    untracked = _git_bytes(mission_wt, "-c", "core.quotepath=false", "ls-files", "--others", "--exclude-standard", "-z").decode("utf-8", "replace")
    return sorted({p for p in (out + untracked).split("\0") if p})
