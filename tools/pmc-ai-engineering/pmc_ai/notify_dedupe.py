"""Deduped terminal / log notifications (V4.0.2).

Avoids spamming identical messages within a TTL window. Never pops a console window;
callers decide how to emit (log file, event store). Safe for CREATE_NO_WINDOW hosts.
"""
from __future__ import annotations

import hashlib
import threading
import time
from typing import Callable


class DedupeNotifier:
    def __init__(self, ttl_s: float = 60.0) -> None:
        self.ttl_s = ttl_s
        self._lock = threading.Lock()
        self._seen: dict[str, float] = {}

    def _key(self, channel: str, message: str) -> str:
        raw = f"{channel}\0{message}".encode()
        return hashlib.sha256(raw).hexdigest()

    def should_emit(self, channel: str, message: str) -> bool:
        now = time.time()
        key = self._key(channel, message)
        with self._lock:
            # prune
            expired = [k for k, ts in self._seen.items() if now - ts > self.ttl_s]
            for k in expired:
                del self._seen[k]
            last = self._seen.get(key)
            if last is not None and now - last < self.ttl_s:
                return False
            self._seen[key] = now
            return True

    def emit(self, channel: str, message: str, sink: Callable[[str, str], None]) -> bool:
        if not self.should_emit(channel, message):
            return False
        sink(channel, message)
        return True


# Process-wide default for MCP/pipeline log lines.
DEFAULT = DedupeNotifier(ttl_s=60.0)
