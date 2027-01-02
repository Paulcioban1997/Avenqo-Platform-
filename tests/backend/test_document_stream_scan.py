"""Streaming SHA, fail-closed errors, and actual ClamAV protocol framing tests.

A local protocol double is NOT certification of a real antivirus engine.
"""
from hashlib import sha256
import socket
import struct
from threading import Thread

import pytest

from backend.app.services.document_stream_scan import document_read_allowed, scan_document_stream


def test_required_antivirus_refuses_legacy_clean_and_unverified_hash():
    for metadata in ({}, {"scan_status": "clean"},
                     {"scan_status": "signature_clean", "scan_engine": "signature", "sha256_verified": True},
                     {"scan_status": "clean", "scan_engine": "clamav", "sha256_verified": False},
                     {"scan_status": "quarantined", "scan_engine": "clamav", "sha256_verified": True}):
        assert not document_read_allowed(metadata, require_antivirus=True)
    assert document_read_allowed({"scan_status": "clean", "scan_engine": "clamav", "sha256_verified": True},
                                 require_antivirus=True)
    assert document_read_allowed({}, require_antivirus=False)
    assert not document_read_allowed({"scan_status": "pending"}, require_antivirus=False)


def test_signature_only_is_not_antivirus_pass():
    raw = b"PDF test data"
    outcome = scan_document_stream([raw[:4], raw[4:]], expected_bytes=len(raw), max_bytes=100)
    assert outcome.status == "signature_clean"
    assert outcome.sha256 == sha256(raw).hexdigest()


def test_required_antivirus_is_pending_without_daemon():
    outcome = scan_document_stream([b"abc"], expected_bytes=3, max_bytes=100, require_antivirus=True)
    assert outcome.status == "pending"


def test_eicar_split_across_chunks_is_quarantined():
    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    result = scan_document_stream([b"pad" + eicar[:20], eicar[20:]], expected_bytes=len(eicar)+3, max_bytes=1000)
    assert result.status == "quarantined"


@pytest.mark.parametrize("chunks,expected,claimed,status", [
    ([b"abc"], 3, "0" * 64, "quarantined"),
    ([b"abc"], 2, None, "quarantined"),
    ([b"abc"], 4, None, "pending"),
])
def test_storage_integrity(chunks, expected, claimed, status):
    outcome = scan_document_stream(chunks, expected_bytes=expected, max_bytes=100, claimed_sha256=claimed)
    assert outcome.status == status


def _read_exact(conn, length):
    result = b""
    while len(result) < length:
        part = conn.recv(length - len(result))
        if not part:
            raise RuntimeError("incomplete frame")
        result += part
    return result


@pytest.mark.parametrize("reply,status", [
    (b"stream: OK\x00", "clean"),
    (b"stream: test-malware FOUND\x00", "quarantined"),
    (b"stream: Heuristics.Limits.Exceeded.MaxFileSize FOUND\x00", "pending"),
    (b"stream: INSTREAM size limit exceeded. ERROR\x00", "pending"),
    (b"stream: OK", "pending"),
])
def test_clamd_instream_protocol(reply, status):
    raw = b"hello document"
    received = []
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        def serve():
            with server.accept()[0] as conn:
                conn.settimeout(3)
                received.append(_read_exact(conn, len(b"zINSTREAM\x00")))
                while True:
                    length = struct.unpack("!I", _read_exact(conn, 4))[0]
                    if length == 0:
                        break
                    received.append(_read_exact(conn, length))
                conn.sendall(reply)
        worker = Thread(target=serve, daemon=True)
        worker.start()
        result = scan_document_stream([raw[:4], raw[4:]], expected_bytes=len(raw), max_bytes=100,
                                      clamd_host="127.0.0.1", clamd_port=port, timeout_seconds=3)
        worker.join(timeout=4)
    assert result.status == status
    assert received[0] == b"zINSTREAM\x00"
    assert b"".join(received[1:]) == raw


def test_public_endpoint_is_rejected_before_any_transfer():
    result = scan_document_stream([b"private"], expected_bytes=7, max_bytes=100, clamd_host="example.com")
    assert result.status == "pending" and result.byte_count == 0


@pytest.mark.parametrize("limit,size", [(100, 101), (2_000_000_001, 1), (0, 1)])
def test_no_false_av_pass_for_oversized_or_unbounded_clamd(limit, size):
    result = scan_document_stream([], expected_bytes=size, max_bytes=size, clamd_host="localhost", clamd_max_bytes=limit)
    assert result.status == "pending" and result.byte_count == 0

