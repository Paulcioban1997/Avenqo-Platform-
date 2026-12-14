"""Persistent technical memory. Stores lessons, never secrets or private tenant data."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

from .scrub import REDACTED, scrub_all
from .util import Clock, now, sha256_bytes

ALLOWED_KINDS = {"lesson", "decision", "error_pattern", "command_hint", "architecture", "mission_summary"}
MAX_TEXT = 1500


class MemoryRejected(Exception):
    pass


class Memory:
    def __init__(self, path: Path | str, clock: Clock = now) -> None:
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text("utf-8-sig").splitlines():
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return out

    def add(self, kind: str, text: str, tags: list[str] | None = None, source: str = "") -> dict[str, Any]:
        if kind not in ALLOWED_KINDS:
            raise MemoryRejected(f"kind must be one of {sorted(ALLOWED_KINDS)}")
        clean = scrub_all(text).strip()
        if not clean:
            raise MemoryRejected("empty after scrubbing")
        if len(clean) > MAX_TEXT:
            raise MemoryRejected(f"entry too long (max {MAX_TEXT} chars)")
        residue = len(re.sub(r"\[(?:REDACTED|EMAIL|PHONE|TENANT)\]", "", clean).strip())
        if clean.count(REDACTED) and residue < 20:
            raise MemoryRejected("entry is mostly secret material")
        entry_id = sha256_bytes(f"{kind}\n{clean}".encode())[:16]
        with self._lock:
            for e in self._all():
                if e["id"] == entry_id:
                    return e
            entry = {"id": entry_id, "ts": self.clock(), "kind": kind, "text": clean,
                     "tags": sorted({scrub_all(t)[:40] for t in (tags or [])}), "source": scrub_all(source)[:80]}
            with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
        return entry

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        words = [w for w in re.findall(r"[a-z0-9_]{3,}", query.lower())]
        scored = []
        for e in self._all():
            hay = (e["text"] + " " + " ".join(e["tags"])).lower()
            s = sum(hay.count(w) for w in words)
            if s:
                scored.append((s, e["ts"], e))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        return [e for _, _, e in scored[:limit]]

    def count(self) -> int:
        return len(self._all())
