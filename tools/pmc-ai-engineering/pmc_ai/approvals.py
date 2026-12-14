"""Owner approval challenges. An approval is bound to (mission, exact head sha, action, environment, target) so that a
preview the owner looked at cannot be swapped for a different commit, another mission, another environment or another
repository/branch before (or after) authorization. The environment can only be the AVENQO Sandbox."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path

from .publish_guard import ENVIRONMENT, SHA_RE, PublishRefused, check_environment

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

    def challenge(self, mission_id: str, head_sha: str, action: str, environment: str = ENVIRONMENT, target: str = "") -> str:
        if action not in ACTIONS:
            raise ValueError(action)
        env = check_environment(environment)
        if not SHA_RE.match(head_sha or ""):
            raise PublishRefused("approval requires a full 40-hex commit sha")
        msg = "\x1f".join(("pmc-approval-v2", mission_id, head_sha, action, env, target)).encode()
        return hmac.new(self._key, msg, hashlib.sha256).hexdigest()[:20]

    def verify(self, mission_id: str, head_sha: str, action: str, challenge: str, environment: str = ENVIRONMENT, target: str = "") -> bool:
        try:
            expected = self.challenge(mission_id, head_sha, action, environment, target)
        except (PublishRefused, ValueError):
            return False
        return hmac.compare_digest(expected, (challenge or "").strip())
