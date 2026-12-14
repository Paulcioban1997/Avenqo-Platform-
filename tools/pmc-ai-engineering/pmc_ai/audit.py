"""Tamper-evident audit log: JSONL where each record carries the hash of the previous one."""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

from .scrub import scrub_all
from .util import Clock, canonical_json, now

GENESIS = "0" * 64


def _scrub_obj(o: Any) -> Any:
    if isinstance(o, str):
        return scrub_all(o)[:500]
    if isinstance(o, dict):
        return {str(k)[:60]: _scrub_obj(v) for k, v in list(o.items())[:40]}
    if isinstance(o, list):
        return [_scrub_obj(v) for v in o[:40]]
    return o


class AuditLog:
    def __init__(self, path: Path | str, clock: Clock = now) -> None:
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _last_hash(self) -> str:
        if not self.path.exists():
            return GENESIS
        last = GENESIS
        with open(self.path, "r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    last = json.loads(line)["hash"]
        return last

    def record(self, actor: str, action: str, outcome: str, detail: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            body = {"ts": self.clock(), "actor": actor, "action": action, "outcome": outcome,
                    "detail": _scrub_obj(detail or {}), "prev": self._last_hash()}
            body["hash"] = hashlib.sha256(canonical_json(body).encode()).hexdigest()
            with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
        return body

    def verify(self) -> tuple[bool, int, str]:
        """Return (ok, records_checked, message)."""
        prev, n = GENESIS, 0
        if not self.path.exists():
            return True, 0, "empty"
        with open(self.path, "r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                rec = json.loads(line)
                h = rec.pop("hash")
                if rec["prev"] != prev or hashlib.sha256(canonical_json(rec).encode()).hexdigest() != h:
                    return False, n, f"chain broken at record {n + 1}"
                prev, n = h, n + 1
        return True, n, "ok"

    def tail(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = self.path.read_text("utf-8").splitlines()[-limit:]
        return [json.loads(l) for l in lines if l.strip()]
