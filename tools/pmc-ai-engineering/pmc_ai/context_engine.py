"""Context Engine V4: bounded, secret-free, time-budgeted repository context for model prompts."""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .scrub import is_secret_path, scrub_secrets
from .util import sha256_bytes

SKIP_DIRS = {".git", "node_modules", ".next", "__pycache__", ".venv", "venv", "dist", "build", ".dart_tool",
             ".pytest_cache", ".mypy_cache", ".ruff_cache", "coverage", ".idea", ".gradle", "Pods"}
TEXT_EXT = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".json", ".md", ".yml", ".yaml", ".toml", ".sql", ".css",
            ".html", ".ini", ".cfg", ".txt", ".dart", ".kt", ".ps1", ".sh", ".mako"}
MAX_FILE_BYTES = 200_000


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


@dataclass
class ContextPack:
    files: list[dict[str, Any]] = field(default_factory=list)
    omitted: list[dict[str, str]] = field(default_factory=list)
    tokens: int = 0
    truncated_by_time: bool = False

    def render(self) -> str:
        parts = []
        for f in self.files:
            parts.append(f"### FILE {f['path']} (sha256:{f['sha256'][:12]}{', truncated' if f['truncated'] else ''})\n{f['content']}")
        return "\n\n".join(parts)


def _keywords(query: str) -> list[str]:
    # Allow 3-letter tokens (e.g. web/) so Next.js paths are not dropped.
    words = re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", query.lower())
    stop = {"that", "this", "with", "from", "have", "should", "will", "into", "when", "make", "need", "fix",
            "add", "the", "and", "for", "are", "not", "use", "via"}
    return [w for w in dict.fromkeys(words) if w not in stop][:12]


def build_context(root: Path, *, query: str = "", files_hint: list[str] | None = None, token_budget: int = 6000,
                  time_budget_s: float = 10.0, max_files: int = 40) -> ContextPack:
    """Hinted files first, then files whose path/content match query keywords.

    Secret-looking files are never read; content is scrubbed; the walk stops at the time budget.
    """
    root = Path(root).resolve()
    deadline = time.monotonic() + time_budget_s
    pack = ContextPack()
    hinted: list[str] = []
    for h in files_hint or []:
        rel = h.replace("\\", "/").lstrip("/")
        full = (root / rel).resolve()
        if root not in full.parents or not full.is_file():
            pack.omitted.append({"path": rel, "reason": "missing_or_outside_root"})
            continue
        hinted.append(rel)

    kws = _keywords(query)
    scored: list[tuple[int, str]] = []
    if kws:
        # Pass 1 (fast): path-only scoring so web/src/enterprise-intelligence hits before a full content walk times out.
        path_hits: list[tuple[int, str]] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                if time.monotonic() > deadline:
                    pack.truncated_by_time = True
                    break
                full = Path(dirpath) / fn
                if full.suffix.lower() not in TEXT_EXT:
                    continue
                rel = full.relative_to(root).as_posix()
                if rel in hinted or is_secret_path(rel):
                    continue
                path_score = 8 * sum(k in rel.lower() for k in kws)
                if path_score:
                    path_hits.append((path_score, rel))
            if pack.truncated_by_time:
                break
        path_hits.sort(key=lambda x: (-x[0], x[1]))
        # Pass 2: content score for the strongest path hits (bounded), then keep remaining path hits.
        content_budget = min(80, max(20, len(path_hits)))
        for path_score, rel in path_hits[:content_budget]:
            if time.monotonic() > deadline:
                pack.truncated_by_time = True
                break
            full = root / rel
            try:
                if full.stat().st_size > MAX_FILE_BYTES:
                    scored.append((path_score, rel))
                    continue
                low = full.read_text("utf-8", errors="ignore").lower()
            except OSError:
                continue
            # Path match dominates; content frequency is capped so one huge dart/i18n file cannot drown web/src hits.
            content_hits = min(40, sum(low.count(k) for k in kws))
            scored.append((path_score * 20 + content_hits, rel))
        seen = {r for _, r in scored}
        for path_score, rel in path_hits[content_budget:]:
            if rel not in seen:
                scored.append((path_score * 20, rel))
    ordered = hinted + [r for _, r in sorted(scored, key=lambda x: (-x[0], x[1]))]

    per_file_token_cap = max(400, min(1500, token_budget // 3))
    for rel in ordered:
        if len(pack.files) >= max_files or pack.tokens >= token_budget:
            pack.omitted.append({"path": rel, "reason": "budget"})
            continue
        if is_secret_path(rel):
            pack.omitted.append({"path": rel, "reason": "secret_path"})
            continue
        full = root / rel
        try:
            raw = full.read_bytes()
        except OSError:
            pack.omitted.append({"path": rel, "reason": "unreadable"})
            continue
        if len(raw) > MAX_FILE_BYTES * 5 or b"\x00" in raw[:2048]:
            pack.omitted.append({"path": rel, "reason": "binary_or_huge"})
            continue
        text = scrub_secrets(raw.decode("utf-8-sig", errors="replace"))
        remaining = min(per_file_token_cap, token_budget - pack.tokens)
        truncated = False
        if estimate_tokens(text) > remaining:
            text = text[: max(0, remaining * 4)] + "\n...[truncated to fit token budget]"
            truncated = True
        pack.files.append({"path": rel, "sha256": sha256_bytes(raw), "content": text, "truncated": truncated})
        pack.tokens += estimate_tokens(text)
    return pack
