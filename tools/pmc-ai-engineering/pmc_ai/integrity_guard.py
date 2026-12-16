"""Integrity Guard (V4.0.2): SHA-256 snapshots before/after missions; dirty-tree detection.

Works with or without Git. Never invents a HEAD commit. Suitable for AUDIT_READ_ONLY /
MONITOR no-modify proofs and for detecting pre-existing local modifications.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import git_ops

SKIP_DIR_NAMES = {
    ".git", "__pycache__", ".venv", "venv", "node_modules", ".tox", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", "dist", "build",
}
SKIP_SUFFIXES = {".pyc", ".pyo", ".tmp", ".swp"}


@dataclass
class FileDigest:
    path: str
    sha256: str
    size: int


@dataclass
class IntegritySnapshot:
    root: str
    kind: str  # git_status | file_tree
    git_available: bool
    head_sha: str | None
    dirty: bool
    porcelain: list[str] = field(default_factory=list)
    untracked: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    files: list[FileDigest] = field(default_factory=list)
    tree_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "kind": self.kind,
            "git_available": self.git_available,
            "head_sha": self.head_sha,
            "dirty": self.dirty,
            "porcelain": self.porcelain[:200],
            "untracked": self.untracked[:200],
            "modified": self.modified[:200],
            "file_count": len(self.files),
            "tree_hash": self.tree_hash,
        }


@dataclass
class IntegrityCompare:
    before: IntegritySnapshot
    after: IntegritySnapshot
    unchanged: bool
    changed_paths: list[str]
    blocker: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "unchanged": self.unchanged,
            "changed_paths": self.changed_paths[:200],
            "blocker": self.blocker,
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
        }


def _is_git_repo(root: Path) -> bool:
    return (root / ".git").exists()


def _hash_file(path: Path) -> FileDigest:
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            h.update(chunk)
    rel = path.as_posix()
    return FileDigest(path=rel, sha256=h.hexdigest(), size=size)


def _iter_files(root: Path, max_files: int = 5000) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIR_NAMES and not d.startswith(".")]
        for name in filenames:
            if any(name.endswith(suf) for suf in SKIP_SUFFIXES):
                continue
            out.append(Path(dirpath) / name)
            if len(out) >= max_files:
                return out
    return out


def snapshot(root: Path | str, *, max_files: int = 5000, include_file_digests: bool = True) -> IntegritySnapshot:
    """Capture integrity state of `root`. Prefer git status when a repo is present."""
    root = Path(root).resolve()
    if not root.exists():
        return IntegritySnapshot(
            root=str(root), kind="missing", git_available=False, head_sha=None, dirty=True,
            tree_hash=hashlib.sha256(b"missing").hexdigest(),
        )

    git_available = _is_git_repo(root)
    head_sha = None
    porcelain: list[str] = []
    untracked: list[str] = []
    modified: list[str] = []
    dirty = False
    kind = "file_tree"

    if git_available:
        kind = "git_status"
        try:
            head_sha = git_ops.head_sha(root)
        except git_ops.GitError:
            head_sha = None
        try:
            status = git_ops.git(root, "status", "--porcelain", "-uall", check=False)
        except git_ops.GitError:
            status = ""
        for line in status.splitlines():
            if not line.strip():
                continue
            porcelain.append(line)
            path = line[3:].strip() if len(line) >= 3 else line.strip()
            if line.startswith("??"):
                untracked.append(path)
            else:
                modified.append(path)
        dirty = bool(porcelain)

    files: list[FileDigest] = []
    if include_file_digests:
        for p in _iter_files(root, max_files=max_files):
            try:
                rel = p.relative_to(root).as_posix()
                dig = _hash_file(p)
                dig.path = rel
                files.append(dig)
            except (OSError, ValueError):
                continue
        files.sort(key=lambda f: f.path)

    canonical = {
        "head_sha": head_sha,
        "porcelain": porcelain,
        "files": [{"path": f.path, "sha256": f.sha256, "size": f.size} for f in files],
    }
    tree_hash = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if not git_available and include_file_digests:
        dirty = False  # dirty is a git concept; file_tree uses compare() for change detection

    return IntegritySnapshot(
        root=str(root),
        kind=kind,
        git_available=git_available,
        head_sha=head_sha,
        dirty=dirty,
        porcelain=porcelain,
        untracked=untracked,
        modified=modified,
        files=files,
        tree_hash=tree_hash,
    )


def compare(before: IntegritySnapshot, after: IntegritySnapshot, *, require_clean_after: bool = False) -> IntegrityCompare:
    changed: list[str] = []
    before_map = {f.path: f.sha256 for f in before.files}
    after_map = {f.path: f.sha256 for f in after.files}
    for path in sorted(set(before_map) | set(after_map)):
        if before_map.get(path) != after_map.get(path):
            changed.append(path)
    # Also surface git porcelain deltas when digests were skipped / truncated.
    if before.porcelain != after.porcelain:
        for line in after.porcelain:
            path = line[3:].strip() if len(line) >= 3 else line
            if path and path not in changed:
                changed.append(path)
    blocker = None
    if require_clean_after and after.dirty:
        blocker = "worktree still dirty after no-modify mission"
    if before.tree_hash != after.tree_hash and not changed:
        changed.append("(tree_hash)")
    unchanged = before.tree_hash == after.tree_hash and not changed and (not require_clean_after or not after.dirty)
    if changed:
        unchanged = False
    return IntegrityCompare(before=before, after=after, unchanged=unchanged, changed_paths=changed, blocker=blocker)


def detect_preexisting_mods(root: Path | str) -> dict[str, Any]:
    """Report uncommitted/untracked local modifications without mutating anything."""
    snap = snapshot(root, include_file_digests=False)
    return {
        "root": snap.root,
        "git_available": snap.git_available,
        "head_sha": snap.head_sha,
        "has_local_mods": snap.dirty,
        "modified": snap.modified,
        "untracked": snap.untracked,
        "porcelain": snap.porcelain,
        "note": "No HEAD invented; head_sha is null when Git/HEAD unavailable.",
    }
