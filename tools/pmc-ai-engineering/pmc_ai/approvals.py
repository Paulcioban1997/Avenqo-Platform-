"""Owner approval challenges. An approval is bound to (mission, exact head sha, action) so that a
preview the owner looked at cannot be swapped for a different commit before authorization."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path

ACTIONS = ("publish", "deploy")


class ApprovalKey:
    def __init__(self, path: Path) -> None:
        self.path = path
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(secrets.token_hex(32))
        self._key = path.read_text().strip().encode()

    def challenge(self, mission_id: str, head_sha: str, action: str) -> str:
        if action not in ACTIONS:
            raise ValueError(action)
        msg = f"{mission_id}:{head_sha}:{action}".encode()
        return hmac.new(self._key, msg, hashlib.sha256).hexdigest()[:20]

    def verify(self, mission_id: str, head_sha: str, action: str, challenge: str) -> bool:
        return hmac.compare_digest(self.challenge(mission_id, head_sha, action), (challenge or "").strip())
