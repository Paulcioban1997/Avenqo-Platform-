"""Lot 2 tests: Universal Real-Time Event Engine latency percentiles, geo normalization & tenant isolation."""

from __future__ import annotations

from uuid import uuid4

from backend.app.services.live_event_bus import LiveEventBus
from backend.app.services.live_intelligence_engine import LiveIntelligenceEngine


def test_event_bus_latency_percentiles_and_tenant_isolation() -> None:
    bus = LiveEventBus()
    comp_a = uuid4()
    comp_b = uuid4()
    q_a = bus.subscribe(comp_a)
    q_b = bus.subscribe(comp_b)

    for lat in (5.0, 10.0, 15.0, 20.0, 50.0, 100.0):
        bus.publish(comp_a, {"company_id": str(comp_a), "event_type": "SaleCreated", "latency": lat}, latency_ms=lat)

    snap_a = bus.snapshot_metrics(comp_a)
    snap_b = bus.snapshot_metrics(comp_b)

    assert snap_a["events_published"] == 6
    assert snap_a["p50_ms"] == 15.0
    assert snap_a["p95_ms"] == 100.0
    assert snap_a["p99_ms"] == 100.0
    assert snap_a["events_per_sec"] > 0
    assert snap_a["ai_credits_consumed"] == 0
    assert snap_a["active_sse_connections"] == 1

    # Strict multi-tenant isolation
    assert snap_b["events_published"] == 0
    assert q_a.qsize() == 6
    assert q_b.qsize() == 0

    bus.unsubscribe(comp_a, q_a)
    bus.unsubscribe(comp_b, q_b)
    assert bus.snapshot_metrics(comp_a)["active_sse_connections"] == 0


def test_geo_normalization_never_invents_missing_coords() -> None:
    assert LiveIntelligenceEngine._extract_optional_geo({}) is None
    assert LiveIntelligenceEngine._extract_optional_geo({"city": "Tokyo", "latitude": 999, "longitude": 139.69}) == {
        "city": "Tokyo",
    }
    geo = LiveIntelligenceEngine._extract_optional_geo({
        "country": "JP",
        "region": "Tokyo",
        "city": "Tokyo",
        "latitude": 35.6762,
        "longitude": 139.6503,
        "location_kind": "establishment",
    })
    assert geo == {
        "country": "JP",
        "region": "Tokyo",
        "city": "Tokyo",
        "latitude": 35.6762,
        "longitude": 139.6503,
        "location_kind": "establishment",
    }


def test_wave_kind_color_categories() -> None:
    assert LiveIntelligenceEngine._wave_kind("SaleCreated", "confirmed") == "sale"
    assert LiveIntelligenceEngine._wave_kind("PaymentSettled", "settled") == "payment"
    assert LiveIntelligenceEngine._wave_kind("DeliveryCompleted", "delivered") == "delivery"
    assert LiveIntelligenceEngine._wave_kind("PaymentRefunded", "processed") == "warning"
    assert LiveIntelligenceEngine._wave_kind("SaleCreated", "failed") == "error"
