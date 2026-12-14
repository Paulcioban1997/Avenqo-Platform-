"""Git operations with a fixed allowlist of verbs. Never force-pushes, never touches protected refs."""
from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from .scrub import scrub_secrets

IDENT = {"GIT_AUTHOR_NAME": "PMC AI Engineering", "GIT_AUTHOR_EMAIL": "pmc-ai-engineering@users.noreply.github.com",
         "GIT_COMMITTER_NAME": "PMC AI Engineering", "GIT_COMMITTER_EMAIL": "pmc-ai-engineering@users.noreply.github.com"}
REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/\-]{0,119}$")


class GitError(Exception):
    pass


def check_ref(ref: str) -> str:
    if not REF_RE.match(ref) or ".." in ref or ref.endswith(("/", ".lock")) or "//" in ref:
        raise GitError(f"invalid ref name: {ref!r}")
    return ref


def git(cwd: Path | str, *args: str, timeout: float = 120.0, check: bool = True) -> str:
    env = {**os.environ, **IDENT, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
    for bad in ("--force", "-f", "--force-with-lease", "--delete", "-D", "--mirror", "--prune"):
        if bad in args:
            raise GitError(f"git flag not permitted: {bad}")
    if args and args[0] == "push" and any(a.startswith("+") for a in args):
        raise GitError("force refspec (+) not permitted")
    try:
        cp = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=timeout, env=env, shell=False)
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {args[0]} timed out after {timeout}s") from exc
    if check and cp.returncode != 0:
        raise GitError(scrub_secrets(f"git {' '.join(args[:2])} failed: {cp.stderr.strip()[-500:]}"))
    return cp.stdout


def head_sha(cwd: Path | str, ref: str = "HEAD") -> str:
    return git(cwd, "rev-parse", ref).strip()


def refresh_base(repo: Path, base_ref: str) -> bool:
    """Fetch the one branch behind a remote-tracking base_ref so missions never start from a frozen ref."""
    check_ref(base_ref)
    remotes = git(repo, "remote", check=False).split()
    remote, _, rest = base_ref.partition("/")
    if remote not in remotes or not rest:
        return False
    try:
        git(repo, "fetch", "--quiet", remote, f"+refs/heads/{rest}:refs/remotes/{remote}/{rest}", timeout=300)
    except GitError:
        return False
    return True


def ensure_worktree(repo: Path, workdir: Path, branch: str, base_ref: str) -> str:
    """Create (or reuse after a crash) an isolated worktree on a fresh branch. Returns the base sha."""
    check_ref(branch)
    check_ref(base_ref)
    base = git(repo, "rev-parse", "--verify", base_ref + "^{commit}").strip()
    if workdir.exists() and (workdir / ".git").exists():
        cur = git(workdir, "rev-parse", "--abbrev-ref", "HEAD").strip()
        if cur != branch:
            raise GitError(f"existing workdir is on {cur}, expected {branch}")
        return base
    workdir.parent.mkdir(parents=True, exist_ok=True)
    exists = git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", check=False).strip()
    if exists:
        git(repo, "worktree", "add", str(workdir), branch)
    else:
        git(repo, "worktree", "add", "-b", branch, str(workdir), base)
    return base


def commit_all(workdir: Path, message: str) -> str | None:
    git(workdir, "add", "-A")
    if not git(workdir, "status", "--porcelain").strip():
        return None
    git(workdir, "commit", "-q", "-m", message[:300])
    return head_sha(workdir)


def diff_text(workdir: Path, base: str, head: str = "HEAD", max_chars: int = 60_000) -> str:
    out = git(workdir, "diff", "--no-color", "--no-ext-diff", f"{base}..{head}")
    out = scrub_secrets(out)
    return out if len(out) <= max_chars else out[:max_chars] + "\n...[diff truncated]"


def diff_stat(workdir: Path, base: str, head: str = "HEAD") -> list[dict[str, Any]]:
    out = git(workdir, "diff", "--numstat", f"{base}..{head}")
    rows = []
    for line in out.splitlines():
        a, d, p = line.split("\t", 2)
        rows.append({"path": p, "added": int(a) if a.isdigit() else 0, "deleted": int(d) if d.isdigit() else 0})
    return rows


def name_status(workdir: Path, base: str, head: str = "HEAD") -> list[tuple[str, str]]:
    out = git(workdir, "diff", "--name-status", f"{base}..{head}")
    return [(l.split("\t")[0][0], l.split("\t")[-1]) for l in out.splitlines() if l]


def commits(workdir: Path, base: str, head: str = "HEAD") -> list[dict[str, str]]:
    out = git(workdir, "log", "--format=%H%x09%s", f"{base}..{head}")
    return [{"sha": l.split("\t")[0], "subject": l.split("\t", 1)[1]} for l in out.splitlines() if l]


def is_protected(branch: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(branch, p) for p in patterns)


def push_branch(workdir: Path, remote: str, branch: str, protected: list[str], expected_sha: str | None = None) -> None:
    """Plain (non-force) push of a mission branch. Protected/integration refs are refused.

    With expected_sha the branch tip must be exactly that commit and that exact commit is what gets pushed, so a branch
    that moved after the owner approved a preview can never be published."""
    check_ref(branch)
    if is_protected(branch, protected):
        raise GitError(f"refusing to push protected branch {branch}")
    if expected_sha is None:
        git(workdir, "push", "--no-verify", remote, f"refs/heads/{branch}:refs/heads/{branch}", timeout=300)
        return
    tip = head_sha(workdir, f"refs/heads/{branch}")
    if tip != expected_sha:
        raise GitError(f"branch {branch} is at {tip[:12]}, not the approved {expected_sha[:12]}; refusing to push")
    git(workdir, "push", "--no-verify", remote, f"{expected_sha}:refs/heads/{branch}", timeout=300)


def fast_forward_push(workdir: Path, remote: str, local_sha: str, target_branch: str) -> None:
    """Advance target_branch to local_sha only if that is a fast-forward (no force, no history rewrite)."""
    check_ref(target_branch)
    if target_branch in ("main", "master"):
        raise GitError("deploy target may never be main/master")
    git(workdir, "fetch", "--quiet", remote, f"refs/heads/{target_branch}:refs/remotes/{remote}/{target_branch}", timeout=300)
    tip = head_sha(workdir, f"refs/remotes/{remote}/{target_branch}")
    cp = subprocess.run(["git", "merge-base", "--is-ancestor", tip, local_sha], cwd=str(workdir), capture_output=True)
    if cp.returncode != 0:
        raise GitError(f"not a fast-forward of {target_branch} (remote moved); rebase the mission first")
    git(workdir, "push", "--no-verify", remote, f"{local_sha}:refs/heads/{target_branch}", timeout=300)


def remote_url(workdir: Path, remote: str) -> str:
    return git(workdir, "remote", "get-url", remote, check=False).strip()
