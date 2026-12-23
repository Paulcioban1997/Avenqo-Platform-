"""Public exchange websockets. No API key, no customer identifiers in logs.

Resilience model (one daemon thread per provider, never on the event loop):

* every failure is classified by phase (dns, connect, tls, handshake, timeout,
  protocol, stream) and logged as structured ``key=value`` pairs, throttled;
* reconnects use exponential backoff with jitter;
* a circuit breaker (closed / open / half_open) stops hammering a provider that
  keeps failing or that refuses the region (HTTP 451 / 403). A refused region is
  never bypassed: the provider is parked for a long cooldown and the other
  authorized provider keeps serving;
* counters and the breaker are reset only after a connection that actually
  delivered a valid quote;
* quotes are stored per provider and per quote currency. USD and USDT are never
  merged or converted here.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import random
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

logger = logging.getLogger(__name__)

BINANCE_HOST = "stream.binance.com"
COINBASE_HOST = "ws-feed.exchange.coinbase.com"

# Owner-selectable Binance market-data endpoint. The default is the global one;
# a refused region is never retried on another endpoint automatically.
BINANCE_ENDPOINTS: dict[str, tuple[str, int, str]] = {
    "global": (BINANCE_HOST, 443, "binance-public"),
    "vision": ("data-stream.binance.vision", 443, "binance-public"),
    "us": ("stream.binance.us", 9443, "binance-us-public"),
}
_STREAMS = (
    "btcusdt@miniTicker",
    "ethusdt@miniTicker",
    "solusdt@miniTicker",
    "xrpusdt@miniTicker",
    "adausdt@miniTicker",
    "dogeusdt@miniTicker",
    "bnbusdt@miniTicker",
    "avaxusdt@miniTicker",
    "linkusdt@miniTicker",
)
_COINBASE_USD_PRODUCTS = ("BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "ADA-USD", "DOGE-USD", "AVAX-USD", "LINK-USD")
_COINBASE_USDT_PRODUCTS = ("BTC-USDT", "ETH-USDT", "SOL-USDT", "XRP-USDT", "ADA-USDT", "DOGE-USDT", "AVAX-USDT", "LINK-USDT")
_COINBASE_PRODUCTS = _COINBASE_USD_PRODUCTS + _COINBASE_USDT_PRODUCTS

LIVE = "LIVE"
DELAYED = "DELAYED"
STALE = "STALE"
UNAVAILABLE = "UNAVAILABLE"
DEGRADED = "DEGRADED"

LIVE_MAX_AGE_MS = 20_000
STALE_AFTER_MS = 120_000

_WS_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_MESSAGE_BYTES = 1_000_000
_RESTRICTED_STATUSES = frozenset({451, 403})

_LOCK = threading.Lock()
_STOP = threading.Event()
_THREADS: list[threading.Thread] = []
_WORKERS: list["ProviderWorker"] = []
_QUOTES: dict[tuple[str, str], dict[str, Any]] = {}


def _blank_health(name: str) -> dict[str, Any]:
    return {
        "connected": False,
        "reconnects": 0,
        "last_error": None,
        "last_message_at": 0,
        "enabled": False,
        "reason": "not_started",
        "breaker": "closed",
        "attempt": 0,
        "total_failures": 0,
        "last_phase": None,
        "last_http_status": None,
        "last_failure_at": 0,
        "last_received_at": 0,
        "next_delay_seconds": 0.0,
        "next_retry_at": 0,
        "restricted": False,
        "dropped_messages": 0,
        "endpoint": None,
        "source": None,
        "provider": name,
    }


_HEALTH: dict[str, dict[str, Any]] = {"binance": _blank_health("binance"), "coinbase": _blank_health("coinbase")}


@dataclass(frozen=True)
class StreamPolicy:
    connect_timeout: float = 10.0
    poll_interval: float = 1.0
    send_timeout: float = 5.0
    close_timeout: float = 2.0
    no_data_timeout: float = 60.0
    backoff_cap: float = 30.0
    failure_threshold: int = 5
    cooldown_base: float = 60.0
    cooldown_max: float = 900.0
    restricted_cooldown: float = 1800.0
    log_interval: float = 60.0


DEFAULT_POLICY = StreamPolicy()


class StreamFailure(Exception):
    """A classified connection failure. ``detail`` never carries secrets."""

    def __init__(
        self,
        phase: str,
        detail: str = "",
        *,
        http_status: int | None = None,
        retry_after: float | None = None,
        stage: str | None = None,
    ) -> None:
        super().__init__(f"{phase}:{detail}")
        self.phase = phase
        self.detail = detail
        self.http_status = http_status
        self.retry_after = retry_after
        self.stage = stage

    @property
    def restricted(self) -> bool:
        return self.http_status in _RESTRICTED_STATUSES


class StreamStopped(Exception):
    pass


def reconnect_delay(attempt: int) -> float:
    """Deterministic upper bound of the reconnect delay for the given attempt."""
    return min(30.0, 0.5 * (2 ** min(max(attempt, 1), 6)))


def backoff_delay(attempt: int, rng: Callable[[], float] = random.random, cap: float = 30.0) -> float:
    """Equal-jitter exponential backoff: between 50% and 100% of the bound."""
    bound = min(cap, reconnect_delay(attempt))
    return bound * (0.5 + 0.5 * rng())


class CircuitBreaker:
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"

    def __init__(
        self,
        policy: StreamPolicy = DEFAULT_POLICY,
        clock: Callable[[], float] = time.monotonic,
        rng: Callable[[], float] = random.random,
    ) -> None:
        self.policy = policy
        self._clock = clock
        self._rng = rng
        self.state = self.CLOSED
        self.consecutive_failures = 0
        self.open_count = 0
        self.opened_until = 0.0
        self.last_cooldown = 0.0

    def wait_time(self) -> float:
        if self.state != self.OPEN:
            return 0.0
        return max(0.0, self.opened_until - self._clock())

    def before_attempt(self) -> str | None:
        """Return the previous state when an attempt moves OPEN -> HALF_OPEN."""
        if self.state == self.OPEN and self.wait_time() <= 0:
            self.state = self.HALF_OPEN
            return self.OPEN
        return None

    def record_failure(self, *, restricted: bool = False, retry_after: float | None = None) -> bool:
        """Register a failure. Returns True when the breaker just opened."""
        self.consecutive_failures += 1
        trips = restricted or self.state == self.HALF_OPEN or self.consecutive_failures >= self.policy.failure_threshold
        if not trips:
            return False
        if restricted:
            cooldown = self.policy.restricted_cooldown
        else:
            cooldown = min(self.policy.cooldown_max, self.policy.cooldown_base * (2 ** self.open_count))
        if retry_after is not None and retry_after > 0:
            cooldown = max(cooldown, min(retry_after, self.policy.cooldown_max))
        cooldown *= 0.8 + 0.4 * self._rng()
        self.open_count += 1
        self.last_cooldown = cooldown
        self.opened_until = self._clock() + cooldown
        self.state = self.OPEN
        return True

    def record_success(self) -> str:
        previous = self.state
        self.state = self.CLOSED
        self.consecutive_failures = 0
        self.open_count = 0
        self.opened_until = 0.0
        return previous


class _ThrottledLog:
    def __init__(self, interval: float, clock: Callable[[], float]) -> None:
        self._interval = interval
        self._clock = clock
        self._seen: dict[tuple[Any, ...], tuple[float, int]] = {}

    def check(self, key: tuple[Any, ...]) -> tuple[bool, int]:
        now = self._clock()
        last = self._seen.get(key)
        if last is None or now - last[0] >= self._interval:
            suppressed = last[1] if last else 0
            self._seen[key] = (now, 0)
            return True, suppressed
        self._seen[key] = (last[0], last[1] + 1)
        return False, last[1] + 1

    def reset(self) -> None:
        self._seen.clear()


def parse_binance_message(payload: dict, source: str = "binance-public") -> dict | None:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    if not isinstance(data, dict) or data.get("e") != "24hrMiniTicker":
        return None
    symbol = str(data["s"])
    if not symbol.endswith("USDT"):
        return None
    price = float(data["c"])
    open_price = float(data["o"])
    if price <= 0 or open_price <= 0:
        raise ValueError(symbol)
    change = (price - open_price) / open_price * 100
    return {
        "symbol": symbol,
        "canonical": _binance_canonical(symbol),
        "price": price,
        "change_percent": round(change, 4),
        "high": float(data["h"]),
        "low": float(data["l"]),
        "volume": float(data["v"]),
        "updated_at": int(data["E"]),
        "source": source,
        "transport": "websocket",
        "currency": "USDT",
    }


def parse_coinbase_message(payload: dict) -> dict | None:
    if payload.get("type") != "ticker" or not payload.get("product_id"):
        return None
    price = float(payload["price"])
    open_price = float(payload["open_24h"])
    if price <= 0 or open_price <= 0:
        raise ValueError(payload.get("product_id"))
    product = str(payload["product_id"])
    base, quote = product.split("-", 1)
    return {
        "symbol": product,
        "canonical": product,
        "base": base,
        "price": price,
        "change_percent": round((price - open_price) / open_price * 100, 4),
        "high": float(payload["high_24h"]),
        "low": float(payload["low_24h"]),
        "volume": float(payload["volume_24h"]),
        "updated_at": _iso_millis(str(payload["time"])),
        "source": "coinbase-public",
        "transport": "websocket",
        "currency": quote,
    }


def normalize_key(symbol: str) -> str:
    """Map BTCUSDT / BTC-USDT to BTC-USDT and BTCUSD / BTC-USD to BTC-USD. USD and USDT stay distinct."""
    value = symbol.strip().upper()
    if "-" in value:
        return value
    if value.endswith("USDT") and len(value) > 4:
        return f"{value[:-4]}-USDT"
    if value.endswith("USD") and len(value) > 3:
        return f"{value[:-3]}-USD"
    return value


def latest_quote(canonical: str, provider: str | None = None) -> dict | None:
    """Latest stored quote. Without ``provider`` the freshest provider row wins; rows are never merged."""
    key = normalize_key(canonical)
    with _LOCK:
        if provider is not None:
            row = _QUOTES.get((provider, key))
            return dict(row) if row else None
        rows = [row for (name, stored), row in _QUOTES.items() if stored == key]
        if not rows:
            return None
        best = max(rows, key=lambda item: int(item.get("updated_at", 0)))
        return dict(best)


def provider_state(health: dict[str, Any], now_ms: int) -> str:
    if not health.get("enabled"):
        return UNAVAILABLE
    received = int(health.get("last_received_at") or 0)
    if received <= 0:
        if health.get("connected") and not health.get("restricted"):
            return DEGRADED
        return UNAVAILABLE
    age = max(0, now_ms - received)
    if health.get("connected") and age <= LIVE_MAX_AGE_MS:
        return LIVE
    if age > STALE_AFTER_MS:
        return STALE
    return DEGRADED


def stream_health(now_ms: int | None = None) -> dict:
    now = int(time.time() * 1000) if now_ms is None else now_ms
    with _LOCK:
        snapshot = {name: dict(item) for name, item in _HEALTH.items()}
    for item in snapshot.values():
        item["state"] = provider_state(item, now)
        received = int(item.get("last_received_at") or 0)
        item["age_ms"] = max(0, now - received) if received else None
        if item.get("restricted"):
            item["reason"] = "region_restricted"
    return snapshot


def reset_stream_state() -> None:
    """Forget quotes and health. Used by tests and after a full stop."""
    with _LOCK:
        _QUOTES.clear()
        for name in list(_HEALTH):
            _HEALTH[name] = _blank_health(name)


def _update_health(provider: str, **fields: Any) -> None:
    with _LOCK:
        _HEALTH[provider].update(fields)


def _binance_canonical(symbol: str) -> str:
    if symbol.endswith("USDT"):
        return f"{symbol[:-4]}-USDT"
    return symbol


def _iso_millis(value: str) -> int:
    from datetime import datetime

    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return int(parsed.timestamp() * 1000)


def _remember(provider: str, row: dict) -> None:
    stored = dict(row)
    stored["provider"] = provider
    stored["received_at"] = int(time.time() * 1000)
    with _LOCK:
        _QUOTES[(provider, normalize_key(str(row["canonical"])))] = stored


def _safe_text(value: object, limit: int = 120) -> str:
    text = "".join(char if char.isprintable() else " " for char in str(value))
    return text.strip()[:limit]


# --------------------------------------------------------------------------- websocket


def _expected_accept(key: str) -> str:
    return base64.b64encode(hashlib.sha1(key.encode() + _WS_GUID, usedforsecurity=False).digest()).decode()


def _is_timeout(exc: BaseException) -> bool:
    return isinstance(exc, (socket.timeout, TimeoutError))


def _close_quietly(sock: Any, policy: StreamPolicy, tls: bool) -> None:
    if sock is None:
        return
    try:
        sock.settimeout(policy.close_timeout)
    except Exception:
        pass
    if tls:
        try:
            sock.unwrap()
        except Exception:
            pass
    try:
        sock.close()
    except Exception:
        pass


class WebSocketConnection:
    """Minimal RFC 6455 client. ``buffer`` holds bytes read together with the HTTP upgrade response."""

    def __init__(
        self,
        sock: Any,
        policy: StreamPolicy,
        stop: threading.Event,
        buffer: bytes = b"",
        *,
        tls: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.sock = sock
        self.policy = policy
        self.stop = stop
        self._buffer = bytearray(buffer)
        self._tls = tls
        self._clock = clock
        self._closed = False
        self._last_data = clock()

    def send_text(self, payload: bytes) -> None:
        self._send_frame(1, payload)

    def recv_text(self) -> str:
        """Next complete text message. Control frames and binary messages are handled internally."""
        message = bytearray()
        kind: str | None = None
        while True:
            fin, opcode, payload = self._read_frame()
            if opcode == 8:
                self._reply_close(payload)
                code = int.from_bytes(payload[:2], "big") if len(payload) >= 2 else 0
                raise StreamFailure("protocol", f"closed_by_peer_{code}", stage="stream")
            if opcode == 9:
                self._send_frame(10, payload)
                continue
            if opcode == 10:
                continue
            if opcode in (1, 2):
                if kind is not None:
                    raise StreamFailure("protocol", "unexpected_data_frame", stage="stream")
                kind = "text" if opcode == 1 else "binary"
                message = bytearray(payload)
            elif opcode == 0:
                if kind is None:
                    raise StreamFailure("protocol", "unexpected_continuation", stage="stream")
                message.extend(payload)
            else:
                raise StreamFailure("protocol", f"bad_opcode_{opcode}", stage="stream")
            if len(message) > _MAX_MESSAGE_BYTES:
                raise StreamFailure("protocol", "message_too_large", stage="stream")
            if not fin:
                continue
            finished, kind = kind, None
            if finished != "text":
                continue
            self._last_data = self._clock()
            try:
                return message.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise StreamFailure("protocol", "invalid_utf8", stage="stream") from exc

    def _reply_close(self, payload: bytes) -> None:
        try:
            self._send_frame(8, payload[:2])
        except Exception:
            pass

    def close(self) -> None:
        """Idempotent: close frame, TLS close_notify, socket close. Never raises."""
        if self._closed:
            return
        self._closed = True
        try:
            self._send_frame(8, (1000).to_bytes(2, "big"))
        except Exception:
            pass
        _close_quietly(self.sock, self.policy, self._tls)

    def __enter__(self) -> "WebSocketConnection":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _read_frame(self) -> tuple[bool, int, bytes]:
        header = self._read_exact(2)
        fin = bool(header[0] & 0x80)
        if header[0] & 0x70:
            raise StreamFailure("protocol", "reserved_bits", stage="stream")
        opcode = header[0] & 0x0F
        masked = bool(header[1] & 0x80)
        length = header[1] & 0x7F
        if length == 126:
            length = int.from_bytes(self._read_exact(2), "big")
        elif length == 127:
            length = int.from_bytes(self._read_exact(8), "big")
        if opcode >= 8 and (not fin or length > 125):
            raise StreamFailure("protocol", "bad_control_frame", stage="stream")
        if length > _MAX_MESSAGE_BYTES:
            raise StreamFailure("protocol", "frame_too_large", stage="stream")
        mask = self._read_exact(4) if masked else b""
        payload = self._read_exact(length) if length else b""
        if masked:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        return fin, opcode, payload

    def _read_exact(self, size: int) -> bytes:
        while len(self._buffer) < size:
            self._fill()
        data = bytes(self._buffer[:size])
        del self._buffer[:size]
        return data

    def _fill(self) -> None:
        while True:
            if self.stop.is_set():
                raise StreamStopped()
            if self._clock() - self._last_data > self.policy.no_data_timeout:
                raise StreamFailure("timeout", "no_data", stage="stream")
            try:
                chunk = self.sock.recv(65536)
            except (socket.timeout, TimeoutError):
                continue
            except ssl.SSLError as exc:
                raise StreamFailure("tls", f"read_{_safe_text(getattr(exc, 'reason', None) or type(exc).__name__)}", stage="stream") from exc
            except OSError as exc:
                raise StreamFailure("stream", f"read_{type(exc).__name__}", stage="stream") from exc
            if not chunk:
                raise StreamFailure("stream", "eof", stage="stream")
            self._buffer.extend(chunk)
            return

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        mask = os.urandom(4)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        length = len(payload)
        header = bytearray([0x80 | opcode])
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(length.to_bytes(2, "big"))
        else:
            header.append(0x80 | 127)
            header.extend(length.to_bytes(8, "big"))
        try:
            self.sock.settimeout(self.policy.send_timeout)
            self.sock.sendall(bytes(header) + mask + masked)
        except (socket.timeout, TimeoutError) as exc:
            raise StreamFailure("timeout", "send", stage="stream") from exc
        except OSError as exc:
            raise StreamFailure("stream", f"send_{type(exc).__name__}", stage="stream") from exc
        finally:
            try:
                self.sock.settimeout(self.policy.poll_interval)
            except Exception:
                pass


def _parse_response_head(head: bytes) -> tuple[int, dict[str, str]]:
    lines = head.decode("latin-1").split("\r\n")
    parts = lines[0].split(" ", 2)
    if len(parts) < 2 or not parts[0].startswith("HTTP/") or not parts[1].isdigit():
        raise StreamFailure("handshake", "bad_status_line")
    headers: dict[str, str] = {}
    for line in lines[1:]:
        name, sep, value = line.partition(":")
        if sep:
            headers[name.strip().lower()] = value.strip()
    return int(parts[1]), headers


def _retry_after(headers: dict[str, str]) -> float | None:
    raw = headers.get("retry-after", "")
    try:
        return max(0.0, float(raw)) if raw else None
    except ValueError:
        return None


def open_websocket(
    host: str,
    port: int,
    path: str,
    policy: StreamPolicy,
    stop: threading.Event,
    *,
    create_connection: Callable[..., Any] = socket.create_connection,
    context_factory: Callable[[], ssl.SSLContext] = ssl.create_default_context,
    clock: Callable[[], float] = time.monotonic,
) -> WebSocketConnection:
    """Connect, upgrade and return the connection. Raises StreamFailure classified by phase."""
    try:
        raw = create_connection((host, port), timeout=policy.connect_timeout)
    except socket.gaierror as exc:
        raise StreamFailure("dns", _safe_text(exc.strerror or type(exc).__name__)) from exc
    except (socket.timeout, TimeoutError) as exc:
        raise StreamFailure("timeout", "connect", stage="connect") from exc
    except OSError as exc:
        raise StreamFailure("connect", type(exc).__name__) from exc

    sock: Any = raw
    tls_done = False
    try:
        try:
            sock = context_factory().wrap_socket(raw, server_hostname=host)
            tls_done = True
        except (socket.timeout, TimeoutError) as exc:
            raise StreamFailure("timeout", "tls", stage="tls") from exc
        except ssl.SSLError as exc:
            raise StreamFailure("tls", _safe_text(getattr(exc, "reason", None) or type(exc).__name__)) from exc
        except OSError as exc:
            raise StreamFailure("tls", type(exc).__name__) from exc
        sock.settimeout(policy.connect_timeout)
        leftover = _upgrade(sock, host, port, path, policy, clock)
        sock.settimeout(policy.poll_interval)
        return WebSocketConnection(sock, policy, stop, leftover, tls=tls_done, clock=clock)
    except BaseException:
        _close_quietly(sock, policy, tls_done)
        if sock is not raw:
            _close_quietly(raw, policy, False)
        raise


def _upgrade(sock: Any, host: str, port: int, path: str, policy: StreamPolicy, clock: Callable[[], float]) -> bytes:
    key = base64.b64encode(os.urandom(16)).decode()
    host_header = host if port == 443 else f"{host}:{port}"
    request = (
        f"GET {path} HTTP/1.1\r\nHost: {host_header}\r\nUpgrade: websocket\r\n"
        f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
    )
    deadline = clock() + policy.connect_timeout
    data = b""
    try:
        sock.sendall(request.encode())
        while b"\r\n\r\n" not in data:
            if clock() > deadline:
                raise StreamFailure("timeout", "handshake", stage="handshake")
            chunk = sock.recv(4096)
            if not chunk:
                raise StreamFailure("handshake", "eof_before_response")
            data += chunk
            if len(data) > 16384:
                raise StreamFailure("handshake", "response_too_large")
    except (socket.timeout, TimeoutError) as exc:
        raise StreamFailure("timeout", "handshake", stage="handshake") from exc
    except ssl.SSLError as exc:
        raise StreamFailure("tls", _safe_text(getattr(exc, "reason", None) or type(exc).__name__)) from exc
    except OSError as exc:
        raise StreamFailure("handshake", type(exc).__name__) from exc
    head, _, leftover = data.partition(b"\r\n\r\n")
    status, headers = _parse_response_head(head)
    if status != 101:
        raise StreamFailure("handshake", f"http_{status}", http_status=status, retry_after=_retry_after(headers))
    if headers.get("sec-websocket-accept") != _expected_accept(key):
        raise StreamFailure("protocol", "bad_accept_key", http_status=status)
    return leftover


# --------------------------------------------------------------------------- worker


def _provider_error(payload: Any) -> str | None:
    if isinstance(payload, dict):
        if payload.get("type") == "error":
            return _safe_text(payload.get("reason") or payload.get("message") or "provider_error")
        if isinstance(payload.get("error"), dict):
            return _safe_text(payload["error"].get("msg") or "provider_error")
    return None


class ProviderWorker:
    """One provider connection loop. All collaborators are injectable so tests need no network."""

    def __init__(
        self,
        name: str,
        host: str,
        port: int,
        path: str,
        parser: Callable[[dict], dict | None],
        opening: bytes | None = None,
        *,
        stop: threading.Event | None = None,
        policy: StreamPolicy = DEFAULT_POLICY,
        connector: Callable[..., Any] = open_websocket,
        sink: Callable[[str, dict], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall_ms: Callable[[], int] = lambda: int(time.time() * 1000),
        rng: Callable[[], float] = random.random,
        source: str | None = None,
    ) -> None:
        self.name = name
        self.host = host
        self.port = port
        self.path = path
        self.parser = parser
        self.opening = opening
        self.stop = stop if stop is not None else _STOP
        self.policy = policy
        self.connector = connector
        self.sink = sink if sink is not None else _remember
        self._clock = clock
        self._wall_ms = wall_ms
        self._rng = rng
        self.source = source or f"{name}-public"
        self.breaker = CircuitBreaker(policy, clock, rng)
        self.attempt = 0
        self.total_failures = 0
        self.sessions_with_data = 0
        self._log = _ThrottledLog(policy.log_interval, clock)
        self._got_data = False

    @property
    def endpoint(self) -> str:
        return f"{self.host}:{self.port}"

    def run(self) -> None:
        _update_health(
            self.name,
            enabled=True,
            reason=None,
            endpoint=self.endpoint,
            source=self.source,
            breaker=self.breaker.state,
        )
        try:
            while not self.stop.is_set():
                if not self._wait_out_cooldown():
                    return
                if not self.run_once():
                    return
        finally:
            self._publish(connected=False)

    def _wait_out_cooldown(self) -> bool:
        while True:
            wait = self.breaker.wait_time()
            if wait <= 0:
                return not self.stop.is_set()
            self._publish(connected=False, next_delay_seconds=round(wait, 2), next_retry_at=self._wall_ms() + int(wait * 1000))
            if self.stop.wait(min(wait, 5.0)):
                return False

    def run_once(self) -> bool:
        """One connection attempt plus the backoff after it. Returns False when the worker must stop."""
        previous = self.breaker.before_attempt()
        if previous is not None:
            self._publish(connected=False)
            logger.info(
                "Market stream breaker provider=%s transition=open->half_open attempt=%s endpoint=%s",
                self.name, self.attempt + 1, self.endpoint,
            )
        self._got_data = False
        try:
            self._session()
            failure = StreamFailure("stream", "session_ended", stage="stream")
        except StreamStopped:
            return False
        except StreamFailure as exc:
            failure = exc
        except Exception as exc:
            failure = StreamFailure("protocol", f"unexpected_{type(exc).__name__}", stage="stream")
        if self.stop.is_set():
            return False
        return self._handle_failure(failure)

    def _session(self) -> None:
        connection = self.connector(self.host, self.port, self.path, self.policy, self.stop)
        try:
            if self.stop.is_set():
                raise StreamStopped()
            if self.opening is not None:
                connection.send_text(self.opening)
            while True:
                text = connection.recv_text()
                try:
                    payload = json.loads(text)
                except ValueError:
                    self._drop()
                    continue
                problem = _provider_error(payload)
                if problem is not None:
                    raise StreamFailure("protocol", f"provider_error:{problem}", stage="stream")
                try:
                    row = self.parser(payload) if isinstance(payload, dict) else None
                except (ValueError, KeyError, TypeError):
                    self._drop()
                    continue
                if row is None:
                    continue
                self._on_data(row)
        finally:
            connection.close()

    def _drop(self) -> None:
        with _LOCK:
            _HEALTH[self.name]["dropped_messages"] += 1

    def _on_data(self, row: dict) -> None:
        self.sink(self.name, row)
        now = self._wall_ms()
        if not self._got_data:
            self._got_data = True
            self.sessions_with_data += 1
            previous_attempt = self.attempt
            previous_state = self.breaker.record_success()
            self.attempt = 0
            logger.info(
                "Market stream connected provider=%s endpoint=%s previous_attempts=%s breaker=%s->closed",
                self.name, self.endpoint, previous_attempt, previous_state,
            )
            self._log.reset()
        self._publish(
            connected=True,
            last_error=None,
            last_phase=None,
            last_http_status=None,
            restricted=False,
            reconnects=0,
            reason=None,
            last_message_at=int(row.get("updated_at", 0)),
            last_received_at=now,
            next_delay_seconds=0.0,
            next_retry_at=0,
        )

    def _handle_failure(self, failure: StreamFailure) -> bool:
        self.attempt += 1
        self.total_failures += 1
        before = self.breaker.state
        opened = self.breaker.record_failure(restricted=failure.restricted, retry_after=failure.retry_after)
        if self.breaker.state == CircuitBreaker.OPEN:
            delay = self.breaker.wait_time()
        else:
            delay = max(0.25, backoff_delay(self.attempt, self._rng, self.policy.backoff_cap))
        now = self._wall_ms()
        reason = "region_restricted" if failure.restricted else None
        error = f"{failure.phase}:{failure.detail}" if failure.detail else failure.phase
        self._publish(
            connected=False,
            reconnects=self.attempt,
            last_error=error,
            last_phase=failure.phase,
            last_http_status=failure.http_status,
            last_failure_at=now,
            restricted=failure.restricted,
            reason=reason,
            next_delay_seconds=round(delay, 2),
            next_retry_at=now + int(delay * 1000),
        )
        if opened:
            logger.warning(
                "Market stream breaker provider=%s transition=%s->open cooldown=%.1f reason=%s phase=%s http_status=%s attempt=%s endpoint=%s",
                self.name, before, self.breaker.last_cooldown, reason or "repeated_failures", failure.phase, failure.http_status, self.attempt, self.endpoint,
            )
        key = (failure.phase, failure.detail, failure.http_status)
        should_log, suppressed = self._log.check(key)
        if should_log:
            logger.warning(
                "Market stream failure provider=%s phase=%s stage=%s attempt=%s next_delay=%.1f breaker=%s http_status=%s detail=%s endpoint=%s suppressed=%s",
                self.name, failure.phase, failure.stage or failure.phase, self.attempt, delay, self.breaker.state,
                failure.http_status, _safe_text(failure.detail), self.endpoint, suppressed,
            )
        if self.breaker.state == CircuitBreaker.OPEN:
            return not self.stop.is_set()
        return not self.stop.wait(delay)

    def _publish(self, **fields: Any) -> None:
        fields["enabled"] = True
        fields["endpoint"] = self.endpoint
        fields["source"] = self.source
        fields["breaker"] = self.breaker.state
        fields["attempt"] = self.attempt
        fields["total_failures"] = self.total_failures
        _update_health(self.name, **fields)


# --------------------------------------------------------------------------- lifecycle


def _coinbase_hello() -> bytes:
    payload = json.dumps({
        "type": "subscribe",
        "product_ids": list(_COINBASE_PRODUCTS),
        "channels": ["ticker"],
    }).encode()
    return payload


def _enabled_providers() -> set[str]:
    raw = os.getenv("AVENQO_MARKET_STREAM_PROVIDERS", "binance,coinbase")
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def _binance_endpoint() -> tuple[str, int, str]:
    choice = os.getenv("AVENQO_BINANCE_WS_ENDPOINT", "global").strip().lower()
    if choice not in BINANCE_ENDPOINTS:
        logger.warning("Market stream config provider=binance invalid_endpoint_choice=%s using=global", _safe_text(choice, 24))
        choice = "global"
    return BINANCE_ENDPOINTS[choice]


def build_workers(stop: threading.Event | None = None) -> list[ProviderWorker]:
    enabled = _enabled_providers()
    workers: list[ProviderWorker] = []
    if "binance" in enabled:
        host, port, source = _binance_endpoint()
        workers.append(ProviderWorker(
            "binance", host, port, "/stream?streams=" + "/".join(_STREAMS),
            lambda payload: parse_binance_message(payload, source), None, stop=stop, source=source,
        ))
    else:
        _update_health("binance", enabled=False, reason="disabled")
    if "coinbase" in enabled:
        workers.append(ProviderWorker(
            "coinbase", COINBASE_HOST, 443, "/", parse_coinbase_message, _coinbase_hello(),
            stop=stop, source="coinbase-public",
        ))
    else:
        _update_health("coinbase", enabled=False, reason="disabled")
    return workers


def start_market_stream() -> None:
    """Start provider threads. Never raises and never blocks: a provider outage cannot stop the backend."""
    if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("AVENQO_MARKET_STREAM", "1") == "0":
        return
    global _THREADS, _WORKERS
    if any(thread.is_alive() for thread in _THREADS):
        return
    try:
        _STOP.clear()
        _WORKERS = build_workers()
        _THREADS = [
            threading.Thread(target=worker.run, name=f"avenqo-{worker.name}-stream", daemon=True)
            for worker in _WORKERS
        ]
        for thread in _THREADS:
            thread.start()
        logger.info("Market stream started providers=%s", ",".join(worker.name for worker in _WORKERS) or "none")
    except Exception:
        logger.exception("Market stream could not start; the backend continues without it")


def stop_market_stream(timeout: float = 4.0) -> bool:
    """Signal stop and join. Returns True when every thread ended. Sockets are closed by the threads themselves."""
    _STOP.set()
    deadline = time.monotonic() + timeout
    for thread in list(_THREADS):
        thread.join(timeout=max(0.0, deadline - time.monotonic()))
    alive = [thread.name for thread in _THREADS if thread.is_alive()]
    if alive:
        logger.warning("Market stream stop incomplete threads=%s", ",".join(alive))
        return False
    _THREADS.clear()
    for worker in _WORKERS:
        _update_health(worker.name, connected=False)
    logger.info("Market stream stopped")
    return True
