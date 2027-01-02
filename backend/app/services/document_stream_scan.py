"""Server-side, bounded-memory document scanning.

ClamAV's INSTREAM protocol is supported only on a local/private configured
endpoint. A deterministic signature pass is explicitly NOT an antivirus pass.
No document bytes, provider error text or hashes are logged.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import hashlib
import ipaddress
import socket
import struct
import time
from typing import Literal
from collections.abc import Mapping

ScanStatus = Literal["clean", "signature_clean", "quarantined", "pending"]
_EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
# ClamAV documents a technical limit of 2 GB. Never mark a larger object
# clean based on INSTREAM, even if a misconfigured daemon answers OK.
CLAMD_HARD_MAX_BYTES = 2_000_000_000
CLAMD_DEFAULT_MAX_BYTES = 100 * 1024 * 1024


@dataclass(frozen=True)
class ScanResult:
    status: ScanStatus
    byte_count: int
    sha256: str | None
    engine: str
    reason: str | None = None


def document_read_allowed(metadata: Mapping[str, object], *, require_antivirus: bool) -> bool:
    """Legacy or signature-only 'clean' may never satisfy mandatory AV mode."""
    status = str(metadata.get("scan_status") or "").strip().lower()
    if status in {"quarantined", "infected", "pending"}:
        return False
    if require_antivirus:
        return (status == "clean" and metadata.get("scan_engine") == "clamav"
                and metadata.get("sha256_verified") is True)
    return True


def _private_host(host: str) -> bool:
    if host == "localhost" or host.endswith(".railway.internal") or host.endswith(".internal"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


def _connect_private_clamd(host: str, port: int, timeout: float) -> socket.socket:
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for family, socktype, proto, _, address in addresses:
        ip = ipaddress.ip_address(address[0])
        if not (ip.is_loopback or ip.is_private):
            continue
        conn = socket.socket(family, socktype, proto)
        try:
            conn.settimeout(timeout)
            conn.connect(address)
            return conn
        except OSError:
            conn.close()
    raise OSError("private scanner unavailable")


def scan_document_stream(
    chunks: Iterable[bytes],
    *,
    expected_bytes: int,
    max_bytes: int,
    claimed_sha256: str | None = None,
    clamd_host: str | None = None,
    clamd_port: int = 3310,
    clamd_max_bytes: int = CLAMD_DEFAULT_MAX_BYTES,
    timeout_seconds: float = 30.0,
    require_antivirus: bool = False,
) -> ScanResult:
    """Scan the object exactly once, including signatures split across chunks.

    The caller controls source storage and the maximum accepted bytes. A failed
    or incomplete scan stays pending; no partial hash is treated as evidence.
    """
    if expected_bytes <= 0 or expected_bytes > max_bytes:
        return ScanResult("quarantined", 0, None, "integrity", "size_out_of_bounds")
    if clamd_host and not _private_host(clamd_host):
        return ScanResult("pending", 0, None, "clamav", "scanner_endpoint_not_private")
    if clamd_host and not 0 < clamd_max_bytes <= CLAMD_HARD_MAX_BYTES:
        return ScanResult("pending", 0, None, "clamav", "scanner_configuration_invalid")
    if clamd_host and expected_bytes > clamd_max_bytes:
        return ScanResult("pending", 0, None, "clamav", "scanner_size_limit")
    if not 1 <= clamd_port <= 65535 or timeout_seconds <= 0:
        return ScanResult("pending", 0, None, "clamav", "scanner_configuration_invalid")

    digest = hashlib.sha256()
    count = 0
    tail = b""
    head = b""
    signature = False
    conn: socket.socket | None = None
    failed = False
    deadline = time.monotonic() + timeout_seconds
    try:
        if clamd_host:
            try:
                conn = _connect_private_clamd(clamd_host, clamd_port, timeout_seconds)
                conn.sendall(b"zINSTREAM\x00")
            except OSError:
                if conn is not None:
                    conn.close()
                    conn = None
                failed = True
        for chunk in chunks:
            if not chunk:
                continue
            if time.monotonic() >= deadline:
                return ScanResult("pending", count, None, "stream", "scan_timeout")
            count += len(chunk)
            if count > expected_bytes or count > max_bytes:
                return ScanResult("quarantined", count, None, "integrity", "size_mismatch")
            digest.update(chunk)
            if len(head) < 128:
                head = (head + chunk[:128])[:128]
            signature = signature or _EICAR in (tail + chunk)
            tail = (tail + chunk)[-(len(_EICAR) - 1):]
            if conn is not None and not failed:
                try:
                    conn.settimeout(max(0.001, deadline - time.monotonic()))
                    # Avoid clamd memory spikes even for a larger input chunk.
                    for start in range(0, len(chunk), 1024 * 1024):
                        part = chunk[start : start + 1024 * 1024]
                        conn.sendall(struct.pack("!I", len(part)))
                        conn.sendall(part)
                except OSError:
                    failed = True
        if count != expected_bytes:
            return ScanResult("pending", count, None, "integrity", "incomplete_stream")
        verified_sha = digest.hexdigest()
        if claimed_sha256 and claimed_sha256.lower() != verified_sha:
            return ScanResult("quarantined", count, verified_sha, "integrity", "sha256_mismatch")
        if signature or head.lstrip().lower().startswith(
            (b"mz", b"\x7felf", b"<!doctype html", b"<html", b"<script", b"<svg")
        ):
            return ScanResult("quarantined", count, verified_sha, "signature", "blocked_signature")
        if conn is not None and not failed:
            try:
                conn.settimeout(max(0.001, deadline - time.monotonic()))
                conn.sendall(b"\x00\x00\x00\x00")
                response = b""
                while b"\x00" not in response and len(response) < 4096:
                    part = conn.recv(1024)
                    if not part:
                        break
                    response += part
                # Require a complete NUL-framed response, never trust a prefix.
                result = response.split(b"\x00", 1)[0].strip()
                if b"\x00" in response and result == b"stream: OK":
                    return ScanResult("clean", count, verified_sha, "clamav")
                if b"\x00" in response and result.startswith(b"stream: Heuristics.Limits.Exceeded"):
                    return ScanResult("pending", count, verified_sha, "clamav", "scanner_size_or_recursion_limit")
                if b"\x00" in response and result.startswith(b"stream: ") and result.endswith(b" FOUND"):
                    return ScanResult("quarantined", count, verified_sha, "clamav", "malware_detected")
            except OSError:
                pass
        if clamd_host or require_antivirus:
            return ScanResult("pending", count, verified_sha, "clamav", "antivirus_unavailable_or_incomplete")
        return ScanResult("signature_clean", count, verified_sha, "signature", "antivirus_not_configured")
    except (OSError, ValueError):
        return ScanResult("pending", count, None, "stream", "stream_read_failed")
    finally:
        if conn is not None:
            conn.close()

