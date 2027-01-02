"""Opt-in reproducible 10 GiB synthetic stream test; no remote storage or antivirus claim."""
from time import perf_counter
import os
import tracemalloc

import pytest

from backend.app.services.document_stream_scan import scan_document_stream


@pytest.mark.skipif(os.getenv("AVENQO_RUN_LOCAL_10GIB_SCAN") != "1", reason="local capacity benchmark is opt-in")
def test_10gib_synthetic_stream():
    chunk = bytes(1024 * 1024)
    count = 10240
    expected_bytes = count * len(chunk)
    tracemalloc.start()
    start = perf_counter()
    try:
        result = scan_document_stream((chunk for _ in range(count)), expected_bytes=expected_bytes,
            max_bytes=expected_bytes, timeout_seconds=180)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    print({"status": result.status, "bytes": result.byte_count, "sha256": result.sha256,
        "seconds": round(perf_counter() - start, 3), "python_peak_bytes": peak,
        "engine": result.engine, "reason": result.reason})
    assert result.status == "signature_clean"
    assert result.byte_count == expected_bytes
    assert result.sha256 == "732377e7f4a2abdc13ddfa1eb4c9c497fd2a2b294674d056cf51581b47dd586d"
    assert peak < 16 * 1024 * 1024
