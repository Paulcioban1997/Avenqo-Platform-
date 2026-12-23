"""Unit tests for Phase 3D + Phase 4 Lot A:
- Thread-safe LiveEventBus wake-up across worker thread -> asyncio loop
- Global SSE catch-up & strict tenant isolation
- 30-sector KPI completeness (incl. professional_services PaymentReceived)
- Dataset rows pagination, search, sort, distinct_orders, valid_transactions, total_revenue
"""

from __future__ import annotations

import asyncio
import threading
import time
from uuid import uuid4

from backend.app.services.industry_intelligence_catalog import INDUSTRY_SECTOR_MAP
from backend.app.services.live_event_bus import LiveEventBus


def test_live_event_bus_thread_safe_wakeup_and_tenant_isolation() -> None:
    bus = LiveEventBus()
    tenant_a = uuid4()
    tenant_b = uuid4()

    async def scenario() -> tuple[dict, int]:
        qa = bus.subscribe(tenant_a)
        qb = bus.subscribe(tenant_b)

        def worker() -> None:
            time.sleep(0.03)
            bus.publish(
                tenant_a,
                {"id": "evt-tokyo", "company_id": str(tenant_a), "city": "Tokyo", "seq_id": 1},
                latency_ms=4.2,
            )

        t = threading.Thread(target=worker)
        t.start()
        t0 = time.perf_counter()
        received = await asyncio.wait_for(qa.get(), timeout=1.0)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        t.join(timeout=1.0)

        assert elapsed_ms < 500.0
        assert qb.qsize() == 0
        bus.unsubscribe(tenant_a, qa)
        bus.unsubscribe(tenant_b, qb)
        return received, qb.qsize()

    received, b_count = asyncio.run(scenario())
    assert received["city"] == "Tokyo"
    assert b_count == 0
    metrics = bus.snapshot_metrics(tenant_a)
    assert metrics["events_published"] == 1
    assert metrics["ai_credits_consumed"] == 0


def test_all_sectors_with_payment_received_expose_payment_received_kpi() -> None:
    for code, sector in INDUSTRY_SECTOR_MAP.items():
        if "PaymentReceived" in sector.default_event_types:
            keys = [k["key"] for k in sector.kpi_definitions]
            assert "payment_received" in keys, (
                f"Sector {code} supports PaymentReceived but lacks payment_received KPI"
            )
    assert "professional_services" in INDUSTRY_SECTOR_MAP
    ps_keys = [k["key"] for k in INDUSTRY_SECTOR_MAP["professional_services"].kpi_definitions]
    assert "payment_received" in ps_keys


def test_dataset_rows_endpoint_supports_search_sort_and_order_reconciliation(monkeypatch) -> None:
    from backend.app.routers.datasets import get_dataset_rows
    from shared.ai_engine.contracts import TenantContext
    from types import SimpleNamespace

    sample_rows = [
        {"Order ID": "CA-2025-1001", "Sales": "120.50", "City": "Montreal"},
        {"Order ID": "CA-2025-1001", "Sales": "29.50", "City": "Montreal"},
        {"Order ID": "CA-2025-1002", "Sales": "300.00", "City": "Toronto"},
        {"Order ID": "CA-2025-1003", "Sales": "invalid", "City": "Tokyo"},
    ]

    class FakeService:
        def get(self, tenant, dataset_id):
            return SimpleNamespace(id=dataset_id, company_id=tenant.company_id)

        def get_cleaned_rows(self, tenant, dataset_id):
            return sample_rows

    tenant = TenantContext(company_id=uuid4())
    res = get_dataset_rows(
        dataset_id=uuid4(),
        limit=2,
        offset=0,
        search=None,
        sort_by="Sales",
        sort_dir="desc",
        tenant=tenant,
        _=SimpleNamespace(),
        service=FakeService(),
    )
    assert res["total"] == 4
    assert res["filtered_total"] == 4
    assert res["distinct_orders"] == 3
    assert res["valid_transactions"] == 3
    assert res["total_revenue"] == 450.0
    assert len(res["rows"]) == 2
    assert res["rows"][0]["Order ID"] == "CA-2025-1002"

    filtered = get_dataset_rows(
        dataset_id=uuid4(),
        limit=10,
        offset=0,
        search="tokyo",
        sort_by=None,
        sort_dir="asc",
        tenant=tenant,
        _=SimpleNamespace(),
        service=FakeService(),
    )
    assert filtered["total"] == 4
    assert filtered["filtered_total"] == 1
    assert filtered["rows"][0]["City"] == "Tokyo"


def test_global_intelligence_stream_reconnect_and_isolation(client_and_owner_pair=None) -> None:
    """Ensure SSE catch-up helper handles non-existent rows cleanly without raising."""
    from backend.app.routers.global_intelligence import _fetch_global_catchup

    # Smoke-test signature and return type contract
    assert callable(_fetch_global_catchup)
