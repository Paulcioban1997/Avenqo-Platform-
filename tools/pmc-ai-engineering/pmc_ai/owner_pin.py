"""Owner PIN for approval tools: scrypt hash on disk, lockout after repeated failures."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

from .util import Clock, atomic_write_bytes, now

MAX_FAILS = 5
LOCK_S = 900


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32).hex()


class OwnerPin:
    def __init__(self, path: Path, clock: Clock = now) -> None:
        self.path, self.clock = path, clock

    def set(self, pin: str) -> None:
        if len(pin) < 8:
            raise ValueError("PIN must be at least 8 characters")
        salt = secrets.token_bytes(16)
        atomic_write_bytes(self.path, json.dumps({"salt": salt.hex(), "hash": _hash(pin, salt), "fails": 0, "locked_until": 0}).encode())
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def configured(self) -> bool:
        return self.path.exists()

    def verify(self, pin: str) -> bool:
        if not self.path.exists():
            return False
        d = json.loads(self.path.read_text("utf-8-sig"))
        if d.get("locked_until", 0) > self.clock():
            return False
        ok = hmac.compare_digest(_hash(pin or "", bytes.fromhex(d["salt"])), d["hash"])
        if ok:
            d.update(fails=0, locked_until=0)
        else:
            d["fails"] = d.get("fails", 0) + 1
            if d["fails"] >= MAX_FAILS:
                d.update(fails=0, locked_until=self.clock() + LOCK_S)
        atomic_write_bytes(self.path, json.dumps(d).encode())
        return ok
