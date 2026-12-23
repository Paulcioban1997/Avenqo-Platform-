"""Lightweight tenant-isolated real-time SSE event bus (zero external broker required)."""

from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
import math
import time
from typing import Any
from uuid import UUID


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


def _enqueue_drop_oldest(q: asyncio.Queue[dict[str, Any]], payload: dict[str, Any]) -> None:
    if q.full():
        try:
            q.get_nowait()
        except asyncio.QueueEmpty:
            pass
    try:
        q.put_nowait(payload)
    except asyncio.QueueFull:
        pass


@dataclass
class _BusMetrics:
    events_published: int = 0
    duplicates_prevented: int = 0
    reconnect_replays: int = 0
    total_latency_ms: float = 0.0
    max_latency_ms: float = 0.0
    last_published_at: datetime | None = None
    active_subscribers: int = 0
    latencies_ms: deque[float] = field(default_factory=lambda: deque(maxlen=512))
    publish_times: deque[float] = field(default_factory=lambda: deque(maxlen=512))


class LiveEventBus:
    """Thread-safe per-tenant asyncio pub/sub paired with PostgreSQL persistence & SSE replay."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)
        self._subscriber_loops: dict[asyncio.Queue[dict[str, Any]], asyncio.AbstractEventLoop | None] = {}
        self._metrics: dict[str, _BusMetrics] = defaultdict(_BusMetrics)

    def subscribe(self, company_id: UUID) -> asyncio.Queue[dict[str, Any]]:
        key = str(company_id)
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        try:
            loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        self._subscribers[key].add(q)
        self._subscriber_loops[q] = loop
        self._metrics[key].active_subscribers = len(self._subscribers[key])
        return q

    def unsubscribe(self, company_id: UUID, queue: asyncio.Queue[dict[str, Any]]) -> None:
        key = str(company_id)
        subs = self._subscribers.get(key)
        if subs and queue in subs:
            subs.discard(queue)
        self._subscriber_loops.pop(queue, None)
        self._metrics[key].active_subscribers = len(subs or ())

    def publish(self, company_id: UUID, event_payload: dict[str, Any], *, latency_ms: float = 0.0) -> int:
        key = str(company_id)
        m = self._metrics[key]
        lat = max(0.0, float(latency_ms))
        now_mono = time.monotonic()
        m.events_published += 1
        m.total_latency_ms += lat
        m.max_latency_ms = max(m.max_latency_ms, lat)
        m.latencies_ms.append(lat)
        m.publish_times.append(now_mono)
        m.last_published_at = datetime.now(timezone.utc)

        delivered = 0
        for q in list(self._subscribers.get(key, ())):
            loop = self._subscriber_loops.get(q)
            try:
                if loop is not None and loop.is_running():
                    loop.call_soon_threadsafe(_enqueue_drop_oldest, q, event_payload)
                else:
                    _enqueue_drop_oldest(q, event_payload)
                delivered += 1
            except RuntimeError:
                # Subscriber loop already closed; clean up lazily
                self.unsubscribe(company_id, q)
            except Exception:
                continue
        return delivered

    def record_duplicate(self, company_id: UUID) -> None:
        self._metrics[str(company_id)].duplicates_prevented += 1

    def record_reconnect_replay(self, company_id: UUID, replayed_count: int) -> None:
        self._metrics[str(company_id)].reconnect_replays += max(0, int(replayed_count))

    def snapshot_metrics(self, company_id: UUID) -> dict[str, Any]:
        m = self._metrics[str(company_id)]
        avg = (m.total_latency_ms / m.events_published) if m.events_published else 0.0
        samples = list(m.latencies_ms)
        now_mono = time.monotonic()
        recent_count = sum(1 for ts in m.publish_times if now_mono - ts <= 60.0)
        return {
            "events_published": m.events_published,
            "duplicates_prevented": m.duplicates_prevented,
            "reconnect_replays": m.reconnect_replays,
            "avg_ingestion_latency_ms": round(avg, 2),
            "max_ingestion_latency_ms": round(m.max_latency_ms, 2),
            "p50_ms": _percentile(samples, 50),
            "p95_ms": _percentile(samples, 95),
            "p99_ms": _percentile(samples, 99),
            "events_per_sec": round(recent_count / 60.0, 3),
            "active_sse_connections": m.active_subscribers,
            "last_published_at": m.last_published_at.isoformat() if m.last_published_at else None,
            "under_2s_sla_target_ms": 2000.0,
            "ai_credits_consumed": 0,
        }


LIVE_EVENT_BUS = LiveEventBus()
