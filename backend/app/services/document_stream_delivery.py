"""Bounded-memory document delivery; no database or provider dependencies."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Protocol
from uuid import UUID
import hashlib
import hmac


class ReadableBody(Protocol):
    def read(self, size: int, /) -> bytes: ...
    def close(self) -> None: ...


CHUNK_BYTES = 1024 * 1024


def iter_document_bytes(
    open_body: Callable[[], ReadableBody], expected_bytes: int,
    *, chunk_bytes: int = CHUNK_BYTES,
) -> Iterator[bytes]:
    """Open lazily, never read unboundedly, verify exact length and close on exit."""
    if expected_bytes < 0 or chunk_bytes <= 0:
        raise ValueError("Invalid document length or chunk size")
    body = open_body()
    try:
        remaining = expected_bytes
        while remaining:
            limit = min(remaining, chunk_bytes)
            data = body.read(limit)
            if not data or len(data) > limit:
                raise OSError("Stored document length mismatch")
            remaining -= len(data)
            # Hold the last chunk until EOF is confirmed.
            if not remaining and body.read(1):
                raise OSError("Stored document exceeds declared length")
            yield data
        if expected_bytes == 0 and body.read(1):
            raise OSError("Stored document exceeds declared length")
    finally:
        body.close()


def sign_document_grant(secret: bytes, company: UUID, document: UUID, user: UUID, expires: int) -> str:
    payload = f"v2:{company}:{document}:{user}:{expires}"
    signature = hmac.new(secret, payload.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload}:{signature}"


def verify_document_grant(secret: bytes, token: str, *, now: int) -> tuple[UUID, UUID, UUID]:
    if not token or len(token) > 256:
        raise PermissionError("Invalid document grant")
    parts = token.split(":")
    if len(parts) != 6 or parts[0] != "v2":
        raise PermissionError("Invalid document grant")
    try:
        _, company, document, user, expiry, signature = parts
        payload = ":".join(parts[:-1])
        expected = hmac.new(secret, payload.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise PermissionError("Invalid document grant")
        if not now < int(expiry) <= now + 3600:
            raise PermissionError("Expired document grant")
        return UUID(company), UUID(document), UUID(user)
    except (ValueError, TypeError, UnicodeError) as exc:
        raise PermissionError("Invalid document grant") from exc
