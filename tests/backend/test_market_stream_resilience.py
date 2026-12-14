"""Market stream resilience. Fakes only: no network, no real sleeping, no real sockets."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import re
import socket
import ssl
import threading
import time

import pytest

from backend.app.services import market_feed, market_stream
from backend.app.services.market_feed import MarketUnavailable, live_quote, quotes
from backend.app.services.market_stream import (
    DELAYED,
    DEGRADED,
    LIVE,
    STALE,
    UNAVAILABLE,
    CircuitBreaker,
    ProviderWorker,
    StreamFailure,
    StreamPolicy,
    StreamStopped,
    WebSocketConnection,
    backoff_delay,
    open_websocket,
    parse_coinbase_message,
    provider_state,
    reconnect_delay,
    stream_health,
)

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
NOW = 1_800_000_000_000


# ----------------------------------------------------------------------------- fakes


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeStop(threading.Event):
    """wait() advances the fake clock instead of sleeping."""

    def __init__(self, clock: FakeClock) -> None:
        super().__init__()
        self.clock = clock
        self.waits: list[float] = []

    def wait(self, timeout: float | None = None) -> bool:
        if timeout:
            self.waits.append(timeout)
            self.clock.now += timeout
        return self.is_set()


def frame(opcode: int, payload: bytes, fin: bool = True, mask: bytes | None = None) -> bytes:
    header = bytearray([(0x80 if fin else 0) | opcode])
    flag = 0x80 if mask else 0
    if len(payload) < 126:
        header.append(flag | len(payload))
    elif len(payload) < 65536:
        header.append(flag | 126)
        header += len(payload).to_bytes(2, "big")
    else:
        header.append(flag | 127)
        header += len(payload).to_bytes(8, "big")
    if mask:
        header += mask
        payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return bytes(header) + payload


class FakeSocket:
    """Scripted socket. A script item is bytes, or an exception to raise. Exhausted script means EOF."""

    def __init__(self, script: list, *, upgrade: bytes | None = None, tls: bool = True) -> None:
        self.script = list(script)
        self.upgrade = upgrade
        self.sent: list[bytes] = []
        self.closed = False
        self.unwrapped = False
        self.timeouts: list[float | None] = []
        self.tls = tls
        self.unwrap_error: Exception | None = None
        self.on_empty: Exception | None = None

    def settimeout(self, value: float | None) -> None:
        self.timeouts.append(value)

    def sendall(self, data: bytes) -> None:
        self.sent.append(data)
        if self.upgrade is not None and data.startswith(b"GET "):
            key = re.search(rb"Sec-WebSocket-Key: (\S+)\r\n", data)
            assert key is not None
            accept = base64.b64encode(hashlib.sha1(key.group(1) + GUID).digest())
            head = self.upgrade.replace(b"{accept}", accept)
            self.script.insert(0, head)

    def recv(self, size: int) -> bytes:
        if not self.script:
            if self.on_empty is not None:
                raise self.on_empty
            return b""
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        if len(item) > size:
            self.script.insert(0, item[size:])
            item = item[:size]
        return item

    def unwrap(self):
        self.unwrapped = True
        if self.unwrap_error is not None:
            raise self.unwrap_error
        return self

    def close(self) -> None:
        self.closed = True


class FakeContext:
    def __init__(self, tls_socket: FakeSocket | None = None, error: Exception | None = None) -> None:
        self.tls_socket = tls_socket
        self.error = error
        self.hostnames: list[str] = []

    def wrap_socket(self, raw, server_hostname=None):
        self.hostnames.append(server_hostname)
        if self.error is not None:
            raise self.error
        return self.tls_socket


SWITCHING = b"HTTP/1.1 101 Switching Protocols\r\nConnection: upgrade\r\nSec-WebSocket-Accept: {accept}\r\nUpgrade: websocket\r\n\r\n"
FAST = StreamPolicy(connect_timeout=1, poll_interval=0.01, no_data_timeout=60)


def connect_with(
    *,
    raw: FakeSocket | None = None,
    tls_socket: FakeSocket | None = None,
    create_error: Exception | None = None,
    tls_error: Exception | None = None,
    stop: threading.Event | None = None,
    clock=time.monotonic,
):
    raw = raw or FakeSocket([])

    def create_connection(address, timeout=None):
        if create_error is not None:
            raise create_error
        return raw

    context = FakeContext(tls_socket, tls_error)
    return open_websocket(
        "stream.example.test", 443, "/stream", FAST, stop or threading.Event(),
        create_connection=create_connection, context_factory=lambda: context, clock=clock,
    ), context


def failure_of(**kwargs) -> StreamFailure:
    with pytest.raises(StreamFailure) as info:
        connect_with(**kwargs)
    return info.value


@pytest.fixture(autouse=True)
def clean_state():
    market_stream.reset_stream_state()
    market_feed._CACHE.clear()
    market_feed._REFUSED_UNTIL.clear()
    yield
    market_stream.reset_stream_state()
    market_feed._CACHE.clear()
    market_feed._REFUSED_UNTIL.clear()


# ----------------------------------------------------------------------------- failure classification


def test_dns_failure_is_classified_as_dns():
    failure = failure_of(create_error=socket.gaierror(-2, "Name or service not known"))
    assert failure.phase == "dns"
    assert "Name or service not known" in failure.detail
    assert failure.http_status is None


def test_tcp_timeout_and_refusal_are_distinct_phases():
    assert failure_of(create_error=socket.timeout("timed out")).phase == "timeout"
    refused = failure_of(create_error=ConnectionRefusedError())
    assert (refused.phase, refused.detail) == ("connect", "ConnectionRefusedError")


def test_tls_failure_closes_the_raw_socket_and_is_classified_as_tls():
    raw = FakeSocket([])
    error = ssl.SSLCertVerificationError(1, "certificate verify failed")
    failure = failure_of(raw=raw, tls_error=error)
    assert failure.phase == "tls"
    assert raw.closed is True


def test_tls_handshake_timeout_is_a_timeout_in_the_tls_stage():
    raw = FakeSocket([])
    failure = failure_of(raw=raw, tls_error=socket.timeout("tls"))
    assert (failure.phase, failure.stage) == ("timeout", "tls")
    assert raw.closed is True


@pytest.mark.parametrize("status,restricted", [(451, True), (403, True), (429, False), (503, False), (404, False)])
def test_http_refusal_is_a_handshake_failure_with_the_status(status, restricted):
    tls = FakeSocket([f"HTTP/1.1 {status} X\r\nServer: awselb/2.0\r\nRetry-After: 7\r\n\r\n".encode()])
    failure = failure_of(tls_socket=tls)
    assert failure.phase == "handshake"
    assert failure.http_status == status
    assert failure.restricted is restricted
    assert failure.retry_after == 7
    assert tls.closed is True
    assert tls.unwrapped is True


def test_handshake_read_timeout_and_eof_are_classified():
    timed_out = failure_of(tls_socket=FakeSocket([socket.timeout("x")]))
    assert (timed_out.phase, timed_out.stage) == ("timeout", "handshake")
    eof = failure_of(tls_socket=FakeSocket([b"HTTP/1.1 101 Sw"]))
    assert (eof.phase, eof.detail) == ("handshake", "eof_before_response")


def test_a_wrong_accept_key_is_a_protocol_failure():
    tls = FakeSocket([b"HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: bogus\r\n\r\n"])
    failure = failure_of(tls_socket=tls)
    assert (failure.phase, failure.detail) == ("protocol", "bad_accept_key")
    assert tls.closed is True


def test_oversized_or_garbage_handshake_is_rejected():
    assert failure_of(tls_socket=FakeSocket([b"x" * 20000])).detail == "response_too_large"
    assert failure_of(tls_socket=FakeSocket([b"garbage\r\n\r\n"])).detail == "bad_status_line"


def test_sni_host_and_no_secret_in_the_request():
    tls = FakeSocket([b"HTTP/1.1 451 \r\n\r\n"])
    with pytest.raises(StreamFailure):
        connect_with(tls_socket=tls)
    request = tls.sent[0].decode()
    assert request.startswith("GET /stream HTTP/1.1\r\nHost: stream.example.test\r\n")
    assert "Authorization" not in request and "Cookie" not in request


# ----------------------------------------------------------------------------- handshake data loss and framing


def test_bytes_read_with_the_upgrade_response_are_not_lost():
    first = frame(1, b'{"first":1}') + frame(1, b'{"second":2}')
    tls = FakeSocket([], upgrade=SWITCHING)
    tls.script = []
    original = tls.sendall

    def send_then_glue(data: bytes) -> None:
        original(data)
        if data.startswith(b"GET "):
            tls.script[0] = tls.script[0] + first

    tls.sendall = send_then_glue  # type: ignore[method-assign]
    connection, _ = connect_with(tls_socket=tls)
    assert connection.recv_text() == '{"first":1}'
    assert connection.recv_text() == '{"second":2}'


def test_frames_split_in_single_bytes_are_reassembled():
    payload = frame(1, b'{"ok":true}') + frame(9, b"hi") + frame(1, b"x" * 300)
    tls = FakeSocket([bytes([byte]) for byte in payload])
    connection = WebSocketConnection(tls, FAST, threading.Event())
    assert connection.recv_text() == '{"ok":true}'
    assert connection.recv_text() == "x" * 300
    assert any(item[0] == 0x8A for item in tls.sent)


def test_fragmented_messages_and_masked_frames_and_binary_are_handled():
    mask = b"\x01\x02\x03\x04"
    stream = (
        frame(2, b"binary-ignored")
        + frame(1, b'{"a":', fin=False)
        + frame(9, b"")
        + frame(0, b'1}', fin=True)
        + frame(1, b'{"m":1}', mask=mask)
    )
    connection = WebSocketConnection(FakeSocket([stream]), FAST, threading.Event())
    assert connection.recv_text() == '{"a":1}'
    assert connection.recv_text() == '{"m":1}'


@pytest.mark.parametrize(
    "bad,detail",
    [
        (bytes([0xC1, 0x01, 0x41]), "reserved_bits"),
        (bytes([0x89, 0x7E, 0x00, 0xC8]) + b"x" * 200, "bad_control_frame"),
        (frame(3, b"x"), "bad_opcode_3"),
        (frame(0, b"x"), "unexpected_continuation"),
        (frame(1, b"\xff\xfe"), "invalid_utf8"),
    ],
)
def test_protocol_violations_raise_classified_failures(bad, detail):
    connection = WebSocketConnection(FakeSocket([bad]), FAST, threading.Event())
    with pytest.raises(StreamFailure) as info:
        connection.recv_text()
    assert (info.value.phase, info.value.detail) == ("protocol", detail)


def test_close_frame_from_the_peer_is_answered_and_reported():
    tls = FakeSocket([frame(8, (1001).to_bytes(2, "big"))])
    connection = WebSocketConnection(tls, FAST, threading.Event())
    with pytest.raises(StreamFailure) as info:
        connection.recv_text()
    assert info.value.detail == "closed_by_peer_1001"
    assert tls.sent and tls.sent[0][0] == 0x88


def test_eof_and_reset_during_streaming_are_stream_failures():
    eof = WebSocketConnection(FakeSocket([]), FAST, threading.Event())
    with pytest.raises(StreamFailure) as info:
        eof.recv_text()
    assert (info.value.phase, info.value.detail) == ("stream", "eof")
    reset = WebSocketConnection(FakeSocket([ConnectionResetError()]), FAST, threading.Event())
    with pytest.raises(StreamFailure) as info:
        reset.recv_text()
    assert (info.value.phase, info.value.detail) == ("stream", "read_ConnectionResetError")
    tls_error = WebSocketConnection(FakeSocket([ssl.SSLError(1, "boom")]), FAST, threading.Event())
    with pytest.raises(StreamFailure) as info:
        tls_error.recv_text()
    assert info.value.phase == "tls"


def test_websocket_timeout_when_no_data_arrives_even_if_pings_do():
    clock = FakeClock()

    class Pinger(FakeSocket):
        def recv(self, size: int) -> bytes:
            clock.now += 25
            return frame(9, b"")

    connection = WebSocketConnection(Pinger([]), StreamPolicy(no_data_timeout=60), threading.Event(), clock=clock)
    with pytest.raises(StreamFailure) as info:
        connection.recv_text()
    assert (info.value.phase, info.value.detail, info.value.stage) == ("timeout", "no_data", "stream")


def test_stop_interrupts_a_blocked_read_within_one_poll():
    stop = threading.Event()
    tls = FakeSocket([])
    tls.on_empty = socket.timeout("poll")
    connection = WebSocketConnection(tls, FAST, stop)
    threading.Timer(0.05, stop.set).start()
    started = time.monotonic()
    with pytest.raises(StreamStopped):
        connection.recv_text()
    assert time.monotonic() - started < 1


# ----------------------------------------------------------------------------- socket and TLS closing


def test_close_sends_close_frame_then_tls_shutdown_then_closes_and_is_idempotent():
    tls = FakeSocket([])
    connection = WebSocketConnection(tls, FAST, threading.Event())
    connection.close()
    connection.close()
    assert tls.sent[0][0] == 0x88
    assert tls.unwrapped is True
    assert tls.closed is True
    assert len(tls.sent) == 1


def test_close_never_raises_and_still_closes_when_tls_shutdown_fails():
    tls = FakeSocket([])
    tls.unwrap_error = ssl.SSLError("bad close_notify")
    connection = WebSocketConnection(tls, FAST, threading.Event())
    connection.close()
    assert tls.closed is True


def test_connection_context_manager_closes_on_error():
    tls = FakeSocket([])
    with pytest.raises(RuntimeError):
        with WebSocketConnection(tls, FAST, threading.Event()):
            raise RuntimeError("boom")
    assert tls.closed is True


# ----------------------------------------------------------------------------- breaker and backoff


def test_backoff_is_exponential_capped_and_jittered():
    assert reconnect_delay(1) == 1 and reconnect_delay(30) == 30
    low = [backoff_delay(attempt, lambda: 0.0) for attempt in range(1, 10)]
    high = [backoff_delay(attempt, lambda: 1.0) for attempt in range(1, 10)]
    assert high == [min(30.0, reconnect_delay(attempt)) for attempt in range(1, 10)]
    assert all(lo == hi / 2 for lo, hi in zip(low, high))
    assert high[0] < high[1] < high[2] and max(high) == 30.0
    assert backoff_delay(2, lambda: 0.3) != backoff_delay(2, lambda: 0.9)


def test_breaker_opens_after_threshold_half_opens_after_cooldown_and_recovers():
    clock = FakeClock()
    policy = StreamPolicy(failure_threshold=3, cooldown_base=60, cooldown_max=600)
    breaker = CircuitBreaker(policy, clock, lambda: 0.5)
    assert breaker.record_failure() is False
    assert breaker.record_failure() is False
    assert breaker.record_failure() is True
    assert breaker.state == "open"
    assert breaker.wait_time() == pytest.approx(60)
    clock.now += 30
    assert breaker.before_attempt() is None
    clock.now += 31
    assert breaker.before_attempt() == "open"
    assert breaker.state == "half_open"
    assert breaker.record_failure() is True
    assert breaker.state == "open" and breaker.wait_time() == pytest.approx(120)
    clock.now += 121
    breaker.before_attempt()
    assert breaker.record_success() == "half_open"
    assert (breaker.state, breaker.consecutive_failures, breaker.open_count) == ("closed", 0, 0)


def test_breaker_cooldown_is_bounded_and_restricted_regions_get_the_long_one():
    breaker = CircuitBreaker(StreamPolicy(failure_threshold=1, cooldown_base=60, cooldown_max=100), FakeClock(), lambda: 0.5)
    for _ in range(6):
        breaker.record_failure()
    assert breaker.last_cooldown <= 100 * 1.2
    restricted = CircuitBreaker(StreamPolicy(restricted_cooldown=1800), FakeClock(), lambda: 0.5)
    assert restricted.record_failure(restricted=True) is True
    assert restricted.wait_time() == pytest.approx(1800)


# ----------------------------------------------------------------------------- worker


class FakeConnection:
    def __init__(self, items: list, on_end: Exception | None = None) -> None:
        self.items = list(items)
        self.sent: list[bytes] = []
        self.closed = False
        self.on_end = on_end

    def send_text(self, payload: bytes) -> None:
        self.sent.append(payload)

    def recv_text(self) -> str:
        if not self.items:
            raise self.on_end or StreamFailure("stream", "eof", stage="stream")
        item = self.items.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def close(self) -> None:
        self.closed = True


class Script:
    """Connector driven by a list: an Exception is a connect failure, a list is a session of messages."""

    def __init__(self, steps: list, stop: threading.Event | None = None) -> None:
        self.steps = list(steps)
        self.calls: list[float] = []
        self.connections: list[FakeConnection] = []
        self.stop = stop
        self.clock: FakeClock | None = None

    def __call__(self, host, port, path, policy, stop):
        self.calls.append(self.clock.now if self.clock else 0.0)
        step = self.steps.pop(0) if self.steps else None
        if step is None:
            if self.stop is not None:
                self.stop.set()
            raise StreamFailure("stream", "script_exhausted")
        if isinstance(step, BaseException):
            raise step
        connection = FakeConnection(step)
        self.connections.append(connection)
        return connection


def binance_message(price: str = "62000", symbol: str = "BTCUSDT", event: int = NOW) -> str:
    return json.dumps({"stream": f"{symbol.lower()}@miniTicker", "data": {
        "e": "24hrMiniTicker", "s": symbol, "c": price, "o": "61000", "h": "63000", "l": "60000", "v": "12", "E": event,
    }})


def coinbase_message(product: str = "BTC-USD", price: str = "62000", time_text: str = "2026-12-14T02:19:31.874753Z") -> str:
    return json.dumps({
        "type": "ticker", "sequence": 1, "product_id": product, "price": price, "open_24h": "61000",
        "volume_24h": "9", "low_24h": "60000", "high_24h": "63000", "time": time_text,
    })


def make_worker(steps: list, *, name="binance", policy: StreamPolicy | None = None, rng=lambda: 0.5, parser=None, opening=None):
    clock = FakeClock()
    stop = FakeStop(clock)
    script = Script(steps, stop)
    script.clock = clock
    stored: list[tuple[str, dict]] = []
    parse = parser or (market_stream.parse_binance_message if name == "binance" else parse_coinbase_message)
    worker = ProviderWorker(
        name, "stream.example.test", 443, "/stream", parse, opening,
        stop=stop, policy=policy or StreamPolicy(failure_threshold=5, cooldown_base=60, cooldown_max=900, restricted_cooldown=1800),
        connector=script, sink=lambda provider, row: stored.append((provider, row)),
        clock=clock, wall_ms=lambda: NOW + int((clock.now - 1000) * 1000), rng=rng,
    )
    return worker, script, stop, clock, stored


def test_counters_reset_only_after_a_connection_that_receives_data():
    worker, script, stop, clock, stored = make_worker([
        StreamFailure("dns", "Name or service not known"),
        StreamFailure("tls", "CERTIFICATE_VERIFY_FAILED"),
        [],
        [binance_message(), binance_message("62100")],
    ])
    worker.run_once()
    worker.run_once()
    assert worker.attempt == 2
    worker.run_once()
    assert worker.attempt == 3, "connecting without data must not reset the counter"
    assert worker.breaker.consecutive_failures == 3
    worker.run_once()
    assert len(stored) == 2
    assert worker.sessions_with_data == 1
    assert worker.attempt == 1 and worker.breaker.consecutive_failures == 1
    assert script.connections[-1].closed is True
    health = stream_health(NOW)["binance"]
    assert health["last_phase"] == "stream" and health["connected"] is False


def test_successful_reconnect_resets_attempt_breaker_and_error_state():
    worker, script, stop, clock, stored = make_worker([
        StreamFailure("handshake", "http_503", http_status=503),
        StreamFailure("handshake", "http_503", http_status=503),
        [binance_message()] ,
    ])
    worker.run_once()
    worker.run_once()
    assert stream_health(NOW)["binance"]["reconnects"] == 2
    health_before = stream_health(NOW)["binance"]
    assert health_before["last_error"] == "handshake:http_503" and health_before["last_http_status"] == 503
    # the third session delivers data, then ends with an eof failure
    worker.run_once()
    assert worker.sessions_with_data == 1
    health = stream_health(NOW + 1000)["binance"]
    assert health["breaker"] == "closed"
    assert health["attempt"] == 1 and health["total_failures"] == 3


def test_data_marks_the_provider_live_and_clears_errors():
    seen: dict = {}

    class Watching(FakeConnection):
        def recv_text(self) -> str:
            if not self.items:
                seen["health"] = stream_health(NOW + 2000)["binance"]
                raise StreamStopped()
            return super().recv_text()

    worker, script, stop, clock, stored = make_worker([])
    worker.connector = lambda *args: Watching([binance_message()])
    assert worker.run_once() is False
    assert seen["health"]["state"] == LIVE
    assert seen["health"]["connected"] is True
    assert seen["health"]["last_error"] is None
    assert seen["health"]["reconnects"] == 0
    assert seen["health"]["last_message_at"] == NOW


def test_backoff_delays_grow_with_jitter_and_stay_bounded_before_the_breaker_opens():
    policy = StreamPolicy(failure_threshold=1000)
    worker, script, stop, clock, _ = make_worker([StreamFailure("dns", "x")] * 12, policy=policy, rng=lambda: 1.0)
    for _ in range(12):
        worker.run_once()
    assert stop.waits == [min(30.0, reconnect_delay(n)) for n in range(1, 13)]
    jittery, _, stop2, _, _ = make_worker([StreamFailure("dns", "x")] * 3, policy=policy, rng=lambda: 0.0)
    for _ in range(3):
        jittery.run_once()
    assert stop2.waits == [0.5, 1.0, 2.0]
    assert min(stop2.waits) >= 0.25


def test_breaker_stops_the_reconnect_loop_and_the_half_open_trial_recovers():
    steps = [StreamFailure("timeout", "connect", stage="connect")] * 5 + [[binance_message()]]
    worker, script, stop, clock, stored = make_worker(steps)
    for _ in range(5):
        worker.run_once()
    assert worker.breaker.state == "open"
    opened_at = clock.now
    state_open = stream_health(NOW)["binance"]
    assert state_open["breaker"] == "open" and state_open["state"] == UNAVAILABLE
    assert state_open["next_delay_seconds"] >= 50
    assert worker._wait_out_cooldown() is True
    assert clock.now - opened_at >= 59, "cooldown honoured on the fake clock"
    assert len(script.calls) == 5, "no connection attempt while open"
    worker.run_once()
    assert worker.breaker.state == "closed" and worker.attempt == 1
    assert len(stored) == 1


def test_failed_half_open_trial_reopens_with_a_longer_cooldown():
    steps = [StreamFailure("timeout", "connect")] * 7
    worker, script, stop, clock, _ = make_worker(steps)
    for _ in range(5):
        worker.run_once()
    first = worker.breaker.last_cooldown
    worker._wait_out_cooldown()
    worker.run_once()
    assert worker.breaker.state == "open"
    assert worker.breaker.last_cooldown == pytest.approx(first * 2)


def test_region_restriction_451_opens_the_breaker_at_once_and_is_never_retried_quickly():
    steps = [StreamFailure("handshake", "http_451", http_status=451)] * 3
    worker, script, stop, clock, _ = make_worker(steps)
    worker.run_once()
    assert worker.breaker.state == "open"
    health = stream_health(NOW)["binance"]
    assert health["restricted"] is True and health["reason"] == "region_restricted"
    assert health["last_http_status"] == 451 and health["state"] == UNAVAILABLE
    assert health["next_delay_seconds"] >= 1400
    start = clock.now
    clock.now += 600
    assert worker.breaker.wait_time() > 1000
    assert len(script.calls) == 1
    assert clock.now - start == 600


def test_repeated_failures_are_log_throttled(caplog):
    policy = StreamPolicy(failure_threshold=1000, log_interval=60)
    worker, script, stop, clock, _ = make_worker([StreamFailure("dns", "Name or service not known")] * 40, policy=policy)
    with caplog.at_level(logging.INFO, logger=market_stream.logger.name):
        for _ in range(40):
            worker.run_once()
    failures = [record for record in caplog.records if "Market stream failure" in record.getMessage()]
    elapsed = clock.now - 1000
    assert 1 <= len(failures) <= int(elapsed // 60) + 1
    assert len(failures) < 40 / 2
    assert "suppressed=0" in failures[0].getMessage()
    if len(failures) > 1:
        assert "suppressed=" in failures[1].getMessage() and "suppressed=0" not in failures[1].getMessage()


def test_failure_logs_are_structured_and_carry_no_secrets(caplog):
    worker, script, stop, clock, _ = make_worker([StreamFailure("handshake", "http_451", http_status=451)])
    with caplog.at_level(logging.INFO, logger=market_stream.logger.name):
        worker.run_once()
    text = "\n".join(record.getMessage() for record in caplog.records)
    for field in ("provider=binance", "phase=handshake", "attempt=1", "next_delay=", "breaker=open", "http_status=451", "endpoint=stream.example.test:443"):
        assert field in text, field
    assert "transition=closed->open" in text and "reason=region_restricted" in text
    assert not re.search(r"(?i)secret|token|apikey|api_key|password|authorization", text)


def test_provider_error_message_and_unexpected_exception_become_failures_not_crashes():
    worker, script, stop, clock, _ = make_worker(
        [[json.dumps({"type": "error", "message": "Failed to subscribe", "reason": "XYZ-USD is not a valid product"})]],
        name="coinbase",
    )
    worker.run_once()
    health = stream_health(NOW)["coinbase"]
    assert health["last_error"].startswith("protocol:provider_error:XYZ-USD")

    class Boom(Exception):
        pass

    worker2, *_ = make_worker([Boom("kaboom")], name="coinbase")
    worker2.run_once()
    assert worker2.attempt == 1
    assert stream_health(NOW)["coinbase"]["last_error"] == "protocol:unexpected_Boom"


def test_malformed_messages_are_dropped_and_counted_without_ending_the_session():
    worker, script, stop, clock, stored = make_worker([["not json", json.dumps({"data": {"e": "24hrMiniTicker", "s": "BTCUSDT", "c": "-1", "o": "1", "h": "1", "l": "1", "v": "1", "E": 1}}), binance_message()]])
    worker.run_once()
    assert len(stored) == 1
    assert stream_health(NOW)["binance"]["dropped_messages"] == 2


def test_opening_subscription_is_sent_before_reading():
    hello = market_stream._coinbase_hello()
    worker, script, stop, clock, stored = make_worker([[coinbase_message()]], name="coinbase", opening=hello)
    worker.run_once()
    assert script.connections[0].sent == [hello]
    assert stored[0][0] == "coinbase"


# ----------------------------------------------------------------------------- Coinbase


def test_coinbase_subscription_covers_usd_and_usdt_products_on_the_ticker_channel():
    payload = json.loads(market_stream._coinbase_hello())
    assert payload["type"] == "subscribe" and payload["channels"] == ["ticker"]
    products = set(payload["product_ids"])
    assert {"BTC-USD", "ETH-USD", "BTC-USDT", "ETH-USDT"} <= products
    assert len(products) == len(payload["product_ids"])
    assert market_stream.COINBASE_HOST == "ws-feed.exchange.coinbase.com"


def test_coinbase_real_ticker_shape_is_parsed_and_usd_stays_usd():
    real = {
        "type": "ticker", "sequence": 23845272829, "product_id": "XRP-USD", "price": "0.7877", "open_24h": "0.7813",
        "volume_24h": "36975152.21663200", "low_24h": "0.7782", "high_24h": "0.7943", "volume_30d": "3213465939.019659",
        "best_bid": "0.7876", "side": "buy", "time": "2026-12-14T02:19:31.874753Z", "trade_id": 1, "last_size": "53.2",
    }
    row = parse_coinbase_message(real)
    assert row is not None
    assert (row["canonical"], row["currency"], row["source"], row["transport"]) == ("XRP-USD", "USD", "coinbase-public", "websocket")
    assert row["updated_at"] == 1_797_214_771_874
    usdt = parse_coinbase_message({**real, "product_id": "XRP-USDT"})
    assert usdt is not None and usdt["currency"] == "USDT" and usdt["canonical"] == "XRP-USDT"
    assert parse_coinbase_message({"type": "subscriptions", "channels": []}) is None
    with pytest.raises(KeyError):
        parse_coinbase_message({"type": "ticker", "product_id": "BTC-USD"})


# ----------------------------------------------------------------------------- resilience across providers


def feed_quote(provider: str, row: dict | None) -> None:
    assert row is not None
    market_stream._remember(provider, row)


def no_rest(monkeypatch):
    def refuse(provider: str, base: str, quote: str) -> dict:
        raise MarketUnavailable(provider)

    monkeypatch.setattr(market_feed, "_rest_quote", refuse)


def test_binance_down_with_coinbase_up_serves_coinbase_and_says_so(monkeypatch):
    no_rest(monkeypatch)
    binance, *_ = make_worker([StreamFailure("handshake", "http_451", http_status=451)])
    binance.run_once()
    now = NOW
    feed_quote("coinbase", parse_coinbase_message(json.loads(coinbase_message("BTC-USDT", "61990", "2026-12-14T02:19:31.874753Z"))))
    row = market_stream.latest_quote("BTC-USDT", "coinbase")
    assert row is not None
    now = int(row["updated_at"]) + 3_000
    served = live_quote("BTC-USDT", "auto", now)
    assert served["source"] == "coinbase-public"
    assert served["currency"] == "USDT"
    assert served["fallback_from"] == "binance"
    assert (served["freshness"], served["state"]) == ("live", LIVE)
    health = stream_health(now)
    assert health["binance"]["state"] == UNAVAILABLE and health["binance"]["restricted"] is True
    explicit = live_quote("BTC-USDT", "coinbase", now)
    assert explicit["source"] == "coinbase-public" and "fallback_from" not in explicit
    with pytest.raises(MarketUnavailable):
        live_quote("BTC-USDT", "binance", now)


def test_binance_is_preferred_when_both_providers_are_live(monkeypatch):
    no_rest(monkeypatch)
    feed_quote("binance", market_stream.parse_binance_message(json.loads(binance_message("62000", event=NOW))))
    feed_quote("coinbase", parse_coinbase_message(json.loads(coinbase_message("BTC-USDT", "61990"))))
    row = market_stream.latest_quote("BTC-USDT", "coinbase")
    assert row is not None
    row["updated_at"] = NOW + 500
    market_stream._remember("coinbase", row)
    served = live_quote("BTC-USDT", "auto", NOW + 1000)
    assert served["source"] == "binance-public" and "fallback_from" not in served
    assert market_stream.latest_quote("BTCUSDT", "binance")["price"] == 62000


def test_usd_and_usdt_are_never_merged_or_converted(monkeypatch):
    no_rest(monkeypatch)
    feed_quote("coinbase", parse_coinbase_message(json.loads(coinbase_message("BTC-USD", "62000", "2026-12-14T02:19:31.874753Z"))))
    stored = market_stream.latest_quote("BTC-USD", "coinbase")
    assert stored is not None
    now = int(stored["updated_at"]) + 1000
    assert live_quote("BTC-USD", "auto", now)["currency"] == "USD"
    with pytest.raises(MarketUnavailable):
        live_quote("BTC-USDT", "auto", now)
    assert market_stream.latest_quote("BTCUSDT") is None
    assert market_stream.latest_quote("BTCUSD")["currency"] == "USD"
    assert market_stream.normalize_key("BTCUSDT") == "BTC-USDT"
    assert market_stream.normalize_key("btcusd") == "BTC-USD"
    feed_quote("binance", market_stream.parse_binance_message(json.loads(binance_message("61950", event=now))))
    assert live_quote("BTC-USDT", "auto", now)["price"] == 61950
    assert live_quote("BTC-USD", "auto", now)["price"] == 62000


def test_binance_parser_ignores_non_usdt_symbols_and_labels_the_selected_endpoint():
    assert market_stream.parse_binance_message(json.loads(binance_message(symbol="BTCUSD"))) is None
    row = market_stream.parse_binance_message(json.loads(binance_message()), "binance-us-public")
    assert row is not None and row["source"] == "binance-us-public" and row["currency"] == "USDT"


def test_all_providers_down_reports_unavailable_and_invents_nothing(monkeypatch):
    no_rest(monkeypatch)
    with pytest.raises(MarketUnavailable):
        live_quote("BTC-USDT", "auto", NOW)
    with pytest.raises(MarketUnavailable):
        quotes(["BTC-USDT", "ETH-USD"])
    for provider in ("binance", "coinbase"):
        worker, *_ = make_worker([StreamFailure("dns", "Name or service not known")], name=provider)
        worker.run_once()
    health = stream_health(NOW)
    assert health["binance"]["state"] == UNAVAILABLE and health["coinbase"]["state"] == UNAVAILABLE


def test_old_stream_quote_is_labeled_stale_never_live_and_expires(monkeypatch):
    no_rest(monkeypatch)
    feed_quote("binance", market_stream.parse_binance_message(json.loads(binance_message("62000", event=NOW))))
    delayed = live_quote("BTC-USDT", "auto", NOW + 60_000)
    assert (delayed["freshness"], delayed["state"], delayed["snapshot"]) == ("delayed", DELAYED, True)
    stale = live_quote("BTC-USDT", "auto", NOW + 600_000)
    assert (stale["freshness"], stale["state"]) == ("stale", STALE)
    assert stale["updated_at"] == NOW and stale["source"] == "binance-public"
    with pytest.raises(MarketUnavailable):
        live_quote("BTC-USDT", "auto", NOW + 3_600_000)
    fresh = live_quote("BTC-USDT", "auto", NOW + 5_000)
    assert (fresh["freshness"], fresh["state"]) == ("live", LIVE)


def test_rest_rows_carry_state_and_fallback_marker(monkeypatch):
    def rest(provider: str, base: str, quote: str) -> dict:
        if provider == "binance":
            raise MarketUnavailable("http-451")
        return {"symbol": f"{base}-{quote}", "canonical": f"{base}-{quote}", "price": 10.0, "updated_at": NOW, "source": "coinbase-public", "transport": "rest", "currency": quote}

    monkeypatch.setattr(market_feed, "_rest_quote", rest)
    row = live_quote("SOL-USDT", "auto", NOW + 1000)
    assert (row["freshness"], row["state"], row["fallback_from"], row["currency"]) == ("delayed", DELAYED, "binance", "USDT")
    payload = quotes(["SOL-USDT"])
    assert set(payload) >= {"quotes", "missing", "providers"}
    assert {"connected", "reconnects", "last_error", "last_message_at"} <= set(payload["providers"]["binance"])


def test_rest_region_refusal_is_remembered_and_not_hammered(monkeypatch):
    import io
    import urllib.error

    calls = {"count": 0}

    def fake_urlopen(request, timeout=0):
        calls["count"] += 1
        raise urllib.error.HTTPError(request.full_url, 451, "Unavailable", {}, io.BytesIO(b""))  # type: ignore[arg-type]

    monkeypatch.setattr(market_feed.urllib.request, "urlopen", fake_urlopen)
    for _ in range(3):
        with pytest.raises(MarketUnavailable):
            market_feed._get("https://api.binance.com/api/v3/ticker/24hr", {"symbol": "BTCUSDT"})
    assert calls["count"] == 1


def test_provider_state_machine_covers_every_state():
    base = {"enabled": True, "connected": True, "restricted": False, "last_received_at": NOW}
    assert provider_state(base, NOW + 5_000) == LIVE
    assert provider_state(base, NOW + 60_000) == DEGRADED
    assert provider_state({**base, "connected": False}, NOW + 5_000) == DEGRADED
    assert provider_state(base, NOW + 200_000) == STALE
    assert provider_state({**base, "connected": False}, NOW + 200_000) == STALE
    assert provider_state({**base, "last_received_at": 0}, NOW) == DEGRADED
    assert provider_state({**base, "last_received_at": 0, "connected": False}, NOW) == UNAVAILABLE
    assert provider_state({**base, "enabled": False}, NOW) == UNAVAILABLE
    assert market_feed.state_for_freshness("live") == LIVE
    assert market_feed.state_for_freshness("unavailable") == UNAVAILABLE


def test_stream_health_keeps_its_legacy_shape_and_adds_fields():
    health = stream_health(NOW)
    assert set(health) == {"binance", "coinbase"}
    for item in health.values():
        assert {"connected", "reconnects", "last_error", "last_message_at"} <= set(item)
        assert {"state", "breaker", "source", "endpoint", "last_phase", "last_http_status", "attempt", "age_ms", "next_retry_at"} <= set(item)
        assert item["state"] == UNAVAILABLE


# ----------------------------------------------------------------------------- lifecycle and continuity


def test_endpoint_selection_and_provider_switches(monkeypatch):
    monkeypatch.delenv("AVENQO_BINANCE_WS_ENDPOINT", raising=False)
    monkeypatch.delenv("AVENQO_MARKET_STREAM_PROVIDERS", raising=False)
    workers = {worker.name: worker for worker in market_stream.build_workers(threading.Event())}
    assert (workers["binance"].host, workers["binance"].port) == ("stream.binance.com", 443)
    assert workers["coinbase"].host == "ws-feed.exchange.coinbase.com"
    monkeypatch.setenv("AVENQO_BINANCE_WS_ENDPOINT", "us")
    us = {worker.name: worker for worker in market_stream.build_workers(threading.Event())}["binance"]
    assert (us.host, us.port, us.source) == ("stream.binance.us", 9443, "binance-us-public")
    monkeypatch.setenv("AVENQO_BINANCE_WS_ENDPOINT", "nonsense")
    assert {w.name: w for w in market_stream.build_workers(threading.Event())}["binance"].host == "stream.binance.com"
    monkeypatch.setenv("AVENQO_MARKET_STREAM_PROVIDERS", "coinbase")
    only = market_stream.build_workers(threading.Event())
    assert [worker.name for worker in only] == ["coinbase"]
    assert stream_health(NOW)["binance"]["reason"] == "disabled"


class BlockingConnection(FakeConnection):
    """Blocks like a real socket poll loop until stop is set."""

    def __init__(self, stop: threading.Event) -> None:
        super().__init__([])
        self.stop = stop

    def recv_text(self) -> str:
        while not self.stop.wait(0.01):
            pass
        raise StreamStopped()


def test_threads_and_sockets_stop_cleanly_without_leaks(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("AVENQO_MARKET_STREAM", raising=False)
    connections: list[BlockingConnection] = []

    def connector(host, port, path, policy, stop):
        connection = BlockingConnection(stop)
        connections.append(connection)
        return connection

    def build(stop=None):
        return [
            ProviderWorker(name, "h", 443, "/", market_stream.parse_binance_message, None, stop=market_stream._STOP, connector=connector)
            for name in ("binance", "coinbase")
        ]

    monkeypatch.setattr(market_stream, "build_workers", build)
    before = {thread.name for thread in threading.enumerate()}
    market_stream.start_market_stream()
    deadline = time.monotonic() + 2
    while len(connections) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(connections) == 2
    assert stream_health()["binance"]["enabled"] is True
    market_stream.start_market_stream()
    assert len(market_stream._THREADS) == 2, "a second start must not spawn duplicates"
    started = time.monotonic()
    assert market_stream.stop_market_stream() is True
    assert time.monotonic() - started < 2
    assert all(connection.closed for connection in connections)
    assert {thread.name for thread in threading.enumerate()} - before == set()
    assert stream_health()["binance"]["connected"] is False
    market_stream._STOP.clear()


def test_a_provider_outage_never_blocks_startup_or_the_event_loop(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("AVENQO_MARKET_STREAM", raising=False)
    release = threading.Event()

    def hanging_connector(host, port, path, policy, stop):
        release.wait(2)
        raise StreamFailure("timeout", "connect", stage="connect")

    monkeypatch.setattr(
        market_stream, "build_workers",
        lambda stop=None: [ProviderWorker("binance", "h", 443, "/", market_stream.parse_binance_message, None, stop=market_stream._STOP, connector=hanging_connector)],
    )

    async def scenario() -> list[float]:
        started = time.monotonic()
        market_stream.start_market_stream()
        elapsed = [time.monotonic() - started]
        ticks = 0
        while ticks < 5:
            await asyncio.sleep(0.005)
            ticks += 1
        elapsed.append(time.monotonic() - started)
        release.set()
        await asyncio.to_thread(market_stream.stop_market_stream)
        return elapsed

    start_elapsed, loop_elapsed = asyncio.run(scenario())
    assert start_elapsed < 0.5 and loop_elapsed < 1
    market_stream._STOP.clear()
    assert not [thread for thread in threading.enumerate() if thread.name.startswith("avenqo-")]


def test_start_never_raises_when_workers_cannot_be_built(monkeypatch, caplog):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)

    def explode(stop=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(market_stream, "build_workers", explode)
    with caplog.at_level(logging.ERROR, logger=market_stream.logger.name):
        market_stream.start_market_stream()
    assert "could not start" in caplog.text
    market_stream._STOP.clear()


def test_start_is_disabled_under_pytest_and_by_switch(monkeypatch):
    market_stream.start_market_stream()
    assert not [thread for thread in threading.enumerate() if thread.name.startswith("avenqo-")]
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("AVENQO_MARKET_STREAM", "0")
    market_stream.start_market_stream()
    assert not [thread for thread in threading.enumerate() if thread.name.startswith("avenqo-")]


def test_worker_thread_with_real_event_stops_during_cooldown_wait():
    stop = threading.Event()
    script = Script([StreamFailure("handshake", "http_451", http_status=451)], stop)
    worker = ProviderWorker(
        "binance", "h", 443, "/", market_stream.parse_binance_message, None, stop=stop,
        connector=script, sink=lambda *_: None, policy=StreamPolicy(restricted_cooldown=1800),
    )
    thread = threading.Thread(target=worker.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 2
    while worker.breaker.state != "open" and time.monotonic() < deadline:
        time.sleep(0.01)
    assert worker.breaker.state == "open"
    stop.set()
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert len(script.calls) == 1


def test_stream_logs_follow_the_railway_rule_info_and_warning_on_stdout_errors_on_stderr():
    import os
    import subprocess
    import sys
    import textwrap
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    script = textwrap.dedent(
        """
        import logging
        from backend.app.core.logging import configure_logging
        configure_logging("INFO")
        from backend.app.services import market_stream as ms

        class Refused:
            def __call__(self, *args, **kwargs):
                raise ms.StreamFailure("handshake", "http_451", http_status=451)

        worker = ms.ProviderWorker("binance", "stream.example.invalid", 443, "/ws", lambda m: None, connector=Refused())
        worker.run_once()
        ms.logger.warning("Market stream stop incomplete threads=x")
        ms.build_workers = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        ms.start_market_stream()
        """
    )
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("RAILWAY_") and key not in {"PYTEST_CURRENT_TEST", "LOG_FORMAT", "AVENQO_MARKET_STREAM"}
    }
    environment.update({"PYTHONPATH": str(root), "ENVIRONMENT": "test"})
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, env=environment, cwd=root, timeout=60, check=True
    )
    assert "Market stream failure provider=binance phase=handshake" in result.stdout
    assert "http_status=451" in result.stdout
    assert "Market stream stop incomplete" in result.stdout
    assert "Market stream failure" not in result.stderr
    assert "Market stream could not start" in result.stderr
    assert "RuntimeError" in result.stderr
    assert "Market stream could not start" not in result.stdout
