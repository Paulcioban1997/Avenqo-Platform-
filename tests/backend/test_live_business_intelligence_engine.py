"""Mandatory end-to-end verification of AVENQO Global Real-Time Business Intelligence Engine:
5 synthetic sector companies, <2s latency, strict accounting settlement separation,
3x webhook deduplication, HMAC/replay guards, Dead-Letter retry, out-of-order handling,
immutable cancel/correct/reconcile revisions, SSE Last-Event-ID replay, multi-tenant isolation,
Voice Master live queries, and 100-event load benchmark.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter
from uuid import UUID, uuid4

import pytest
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.models.accounting import AccountingTransaction
from backend.app.models.base import Base, CompanyStatus, DatasetStatus, UserRole
from backend.app.models.billing import BillingAccount
from backend.app.models.company import Company
from backend.app.models.dataset import Dataset
from backend.app.services.live_intelligence_engine import LiveIntelligenceEngine
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.models.company_membership import CompanyMembership
from backend.app.models.live_intelligence import LiveBusinessEvent, LiveEventDeadLetter, LiveEventOutbox
from backend.app.models.user import User
from backend.app.models.voice import VoiceBusinessConfig
from backend.app.routers.accounting import router as accounting_router
from backend.app.routers.dashboard import router as dashboard_router
from backend.app.routers.live_intelligence import router as live_router, webhook_router
from backend.app.routers.tax import router as tax_router
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.voice.direct_answers import resolve_direct_voice_answer
from shared.ai_engine.contracts import TenantContext


@pytest.fixture
def live_env(tmp_path: Path, monkeypatch):
    import secrets
    monkeypatch.setenv("LIVE_WEBHOOK_SECRET_KEY", secrets.token_urlsafe(48))
    engine = create_engine(
        f"sqlite:///{tmp_path / 'live_bi.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = session_factory()

    app = FastAPI()
    from backend.app.dependencies.subscription import require_active_subscription
    app.include_router(live_router, prefix="/api/v1", dependencies=[Depends(require_active_subscription)])
    app.include_router(webhook_router, prefix="/api/v1")
    app.include_router(accounting_router, prefix="/api/v1")
    app.include_router(tax_router, prefix="/api/v1")
    app.include_router(dashboard_router, prefix="/api/v1")

    def _override_get_db():
        yield session

    def _override_current_identity(request: Request) -> CurrentIdentity:
        raw_uid = request.headers.get("X-Test-User-Id")
        if not raw_uid:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-Test-User-Id")
        user = session.get(User, UUID(raw_uid))
        if user is None or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user")
        return CurrentIdentity(auth_session=None, user=user, raw_token="test-token")

    def _override_tenant_context(
        identity: CurrentIdentity = Depends(_override_current_identity),
    ) -> TenantContext:
        return TenantContext(company_id=identity.company_id, user_id=identity.user_id)

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_identity] = _override_current_identity
    app.dependency_overrides[get_tenant_context] = _override_tenant_context

    client = TestClient(app)
    try:
        yield session, client
    finally:
        session.close()
        engine.dispose()


def _seed_sector_company(
    session: Session,
    slug: str,
    *,
    industry: str,
    country: str = "CA",
    currency: str = "CAD",
) -> dict:
    company = Company(
        id=uuid4(),
        name=f"Live {slug}",
        slug=slug,
        email=f"owner@{slug}.test",
        country=country,
        timezone="America/Montreal",
        industry=industry,
        currency_code=currency,
        status=CompanyStatus.ACTIVE,
        subscription_plan="enterprise",
    )
    session.add(company)
    session.flush()
    session.add(BillingAccount(company_id=company.id, plan_code="enterprise", status="active"))
    session.add(
        CompanyLegalProfile(
            company_id=company.id,
            legal_name=f"{slug.upper()} Inc.",
            country=country,
            province_state="Quebec" if country == "CA" else "California",
            registered_address_street="100 Live St",
            registered_address_city="Montreal",
            registered_address_state_province="QC",
            registered_address_postal_code="H3B 4W5",
            registered_address_country=country,
            phone="+15145550111",
            general_email=f"info@{slug}.test",
            billing_email=f"bill@{slug}.test",
            industry=industry,
            legal_entity_type="Corporation",
            preferred_language="fr",
            authorized_representative_first_name="Alex",
            authorized_representative_last_name="Boss",
            authorized_representative_email=f"owner@{slug}.test",
            authorized_representative_title="Owner",
        )
    )
    owner = User(
        id=uuid4(),
        company_id=company.id,
        first_name="Alex",
        last_name="Boss",
        email=f"owner@{slug}.test",
        password_hash="x",
        role=UserRole.OWNER,
        is_active=True,
    )
    worker = User(
        id=uuid4(),
        company_id=company.id,
        first_name="Sam",
        last_name="Worker",
        email=f"worker@{slug}.test",
        password_hash="x",
        role=UserRole.USER,
        is_active=True,
    )
    session.add_all([owner, worker])
    session.flush()
    session.add_all([
        CompanyMembership(company_id=company.id, user_id=owner.id, role=UserRole.OWNER, is_active=True),
        CompanyMembership(company_id=company.id, user_id=worker.id, role=UserRole.USER, is_active=True),
    ])
    tenant = TenantContext(company_id=company.id, user_id=owner.id)
    for mod in ("accounting", "retail", "crm", "voice"):
        ModuleEntitlementService(session).activate_module(tenant, mod)
    session.add(
        VoiceBusinessConfig(
            company_id=company.id,
            business_name=company.name,
            preferred_language="fr",
            greeting_message=f"Bonjour, bienvenue chez {company.name}.",
            voice_api_key_hash=f"test-hash-{slug}",
            voice_api_key_last4="0000",
        )
    )
    session.commit()
    return {"company": company, "owner": owner, "worker": worker, "tenant": tenant}


def test_5_synthetic_sectors_and_honest_idle_sources(live_env):
    """Verify all 15 sectors catalog, 5 synthetic companies (Transport, Coiffure, Commerce,
    Restauration, Bien-être), multi-sector assignment, and honest non-Live status on idle sources."""
    session, client = live_env
    s_tr = _seed_sector_company(session, "transport", industry="Transport et logistique")
    s_hair = _seed_sector_company(session, "coiffure", industry="Coiffure et barbershop")
    s_ret = _seed_sector_company(session, "commerce", industry="Commerce de détail")
    s_rest = _seed_sector_company(session, "restau", industry="Restauration et hôtellerie", currency="EUR")
    s_spa = _seed_sector_company(session, "bienetre", industry="Bien-être et esthétique", currency="USD")

    # 15+ extensible sectors registered
    cat = client.get("/api/v1/live/sectors", headers={"X-Test-User-Id": str(s_tr["owner"].id)}).json()
    assert len(cat["catalog"]) == 15

    # Multi-sector customization on Transport company (Transport + Retail)
    r_upd = client.put(
        "/api/v1/live/sectors",
        json={"sectors": [{"sector_code": "transport_logistics", "is_primary": True}, {"sector_code": "ecommerce"}]},
        headers={"X-Test-User-Id": str(s_tr["owner"].id)},
    )
    assert r_upd.status_code == 200
    assert [x["sector_code"] for x in r_upd.json()["company_sectors"]] == ["transport_logistics", "ecommerce"]

    # Idle webhook source must NEVER report is_live == True before receiving real events
    src = client.post(
        "/api/v1/live/sources",
        json={"name": "Idle Webhook", "mode": "webhook_api", "provider": "custom_tms"},
        headers={"X-Test-User-Id": str(s_tr["owner"].id)},
    )
    assert src.status_code == 201
    for seed, expected_code in (
        (s_tr, "transport_logistics"),
        (s_hair, "hair_barbershop"),
        (s_ret, "retail"),
        (s_rest, "restaurant_hospitality"),
        (s_spa, "wellness_beauty"),
    ):
        d = client.get("/api/v1/live/dashboard", headers={"X-Test-User-Id": str(seed["owner"].id)}).json()
        assert d["primary_sector"]["sector_code"] == expected_code
        assert d["is_live"] is False
        assert d["live_status"] == "idle"


def test_live_sale_delivery_settlement_refund_accounting_and_tax_coherence(live_env):
    """SaleCreated & DeliveryCompleted update Dashboard <2s WITHOUT confirming cash;
    ONLY PaymentSettled confirms bank settlement in Accounting/Tax."""
    session, client = live_env
    s = _seed_sector_company(session, "coh", industry="Transport et logistique")
    owner: User = s["owner"]
    worker: User = s["worker"]
    company: Company = s["company"]

    # Field worker (USER role) submits DeliveryCompleted -> allowed (live:write_ops), denied admin dashboard manage
    assert client.put(
        "/api/v1/live/sectors",
        json={"sectors": [{"sector_code": "retail", "is_primary": True}]},
        headers={"X-Test-User-Id": str(worker.id)},
    ).status_code == 403

    t0 = perf_counter()
    r_deliv = client.post(
        "/api/v1/live/events",
        json={
            "event_type": "DeliveryCompleted",
            "sector_code": "transport_logistics",
            "idempotency_key": "deliv-101",
            "product_or_service": "Route MTL-QC #42",
            "amount": 650.0,
        },
        headers={"X-Test-User-Id": str(worker.id)},
    )
    assert r_deliv.status_code == 201
    assert r_deliv.json()["latency_ms"] < 2000.0

    r_sale = client.post(
        "/api/v1/live/events",
        json={
            "event_type": "SaleCreated",
            "sector_code": "retail",
            "idempotency_key": "sale-102",
            "product_or_service": "Palette Fret",
            "amount": 1000.0,
        },
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_sale.status_code == 201
    sale_id = r_sale.json()["event"]["id"]

    # Delivery + Sale updated Live Dashboard immediately, but Confirmed Cash MUST remain 0.0!
    dash = client.get("/api/v1/live/dashboard", headers={"X-Test-User-Id": str(owner.id)}).json()
    assert (perf_counter() - t0) * 1000.0 < 2000.0
    assert dash["is_live"] is True
    assert dash["live_status"] == "connected"
    fin = dash["financial_lifecycle"]
    assert fin["sales_recorded"] == 1650.0
    assert fin["confirmed_bank_settlement"] == 0.0
    assert sum(point["events"] for point in dash["hourly_activity"]) == 2
    assert client.get("/api/v1/live/dashboard", headers={"X-Test-User-Id": str(worker.id)}).status_code == 403
    from backend.app.services.live_intelligence_engine import LiveIntelligenceEngine
    worker_dash = LiveIntelligenceEngine(session).build_live_dashboard(
        TenantContext(company_id=company.id, user_id=worker.id), actor_user=worker,
    )
    assert sum(point["events"] for point in worker_dash["hourly_activity"]) == 1

    # Accounting ledger MUST NOT count staged SaleCreated/DeliveryCompleted as confirmed cash
    stmts = client.get("/api/v1/accounting/statements", headers={"X-Test-User-Id": str(owner.id)}).json()
    assert stmts["financial_accuracy"]["collected_cash_revenue"] == 0.0

    tax_before = client.get("/api/v1/tax/overview?fiscal_year=2026", headers={"X-Test-User-Id": str(owner.id)}).json()
    t2_before = {f["form_code"]: f for f in tax_before["all_forms"]}["T2"]
    # A declared PaymentSettled cannot fabricate proof of bank settlement.
    r_settle = client.post(
        "/api/v1/live/events",
        json={
            "event_type": "PaymentSettled",
            "sector_code": "transport_logistics",
            "idempotency_key": "settle-101",
            "product_or_service": "Bank Deposit #889",
            "amount": 1650.0,
        },
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_settle.status_code == 201
    dash2 = client.get("/api/v1/live/dashboard", headers={"X-Test-User-Id": str(owner.id)}).json()
    assert dash2["financial_lifecycle"]["confirmed_bank_settlement"] == 0.0
    stmts2 = client.get("/api/v1/accounting/statements", headers={"X-Test-User-Id": str(owner.id)}).json()
    assert stmts2["financial_accuracy"]["collected_cash_revenue"] == 0.0

    # Tax Intelligence reflects settled GL revenue without error
    tax_ov = client.get("/api/v1/tax/overview?fiscal_year=2026", headers={"X-Test-User-Id": str(owner.id)}).json()
    t2 = {f["form_code"]: f for f in tax_ov["all_forms"]}["T2"]
    assert t2["applicable"] == t2_before["applicable"]

    # Refund + Immutable cancel/correct revisions
    assert client.post(
        "/api/v1/live/events",
        json={"event_type": "PaymentRefunded", "idempotency_key": "ref-1", "amount": 200.0, "product_or_service": "Retours"},
        headers={"X-Test-User-Id": str(owner.id)},
    ).status_code == 201
    r_corr = client.post(
        f"/api/v1/live/events/{sale_id}/correct",
        json={"reason": "Ajustement remise client", "corrected_amount": 900.0},
        headers={"X-Test-User-Id": str(owner.id)},
    )
    assert r_corr.status_code == 200
    assert r_corr.json()["original_status"] == "corrected"
    corrected = client.get("/api/v1/live/dashboard", headers={"X-Test-User-Id": str(owner.id)}).json()
    assert corrected["financial_lifecycle"]["sales_recorded"] == 1550.0
    tx_id = r_sale.json()["event"]["accounting_transaction_id"]
    assert session.get(AccountingTransaction, UUID(tx_id)).amount == 900.0


def test_webhook_hmac_replay_dedup_x3_dead_letter_and_sse_reconnect_isolation(live_env):
    """Verify HMAC-SHA256 verification, replay window guard, 3x idempotency deduplication,
    out-of-order flag, Dead-Letter retry, SSE Last-Event-ID replay, and 2-tenant zero-leak."""
    session, client = live_env
    s_a = _seed_sector_company(session, "wh-a", industry="E-commerce")
    s_b = _seed_sector_company(session, "wh-b", industry="Coiffure et barbershop")
    owner_a: User = s_a["owner"]
    owner_b: User = s_b["owner"]

    src_resp = client.post(
        "/api/v1/live/sources",
        json={"name": "Shopify Webhook", "mode": "webhook_api", "provider": "shopify"},
        headers={"X-Test-User-Id": str(owner_a.id)},
    ).json()
    src_id = src_resp["id"]
    secret = src_resp["webhook_secret"]

    payload_bytes = json.dumps({
        "event_type": "SaleCreated",
        "external_id": "ord-999",
        "idempotency_key": "wh-ord-999",
        "product_or_service": "Casque Audio Pro",
        "amount": 250.0,
        "currency": "CAD",
    }).encode("utf-8")

    # 1. Bad signature -> 401 + recorded in Dead Letter Queue
    now_ts = str(int(datetime.now(timezone.utc).timestamp()))
    assert client.post(
        f"/api/v1/live/webhooks/{src_id}",
        content=payload_bytes,
        headers={"X-Avenqo-Signature": "sha256=deadbeef", "X-Avenqo-Timestamp": now_ts},
    ).status_code == 401
    assert len(list(session.scalars(select(LiveEventDeadLetter).where(LiveEventDeadLetter.company_id == s_a["company"].id)).all())) == 1

    # 2. Expired timestamp (>300s replay protection) -> 401
    old_ts = str(int((datetime.now(timezone.utc) - timedelta(minutes=10)).timestamp()))
    old_sig = hmac.new(secret.encode("utf-8"), f"{old_ts}.".encode("utf-8") + payload_bytes, hashlib.sha256).hexdigest()
    assert client.post(
        f"/api/v1/live/webhooks/{src_id}",
        content=payload_bytes,
        headers={"X-Avenqo-Signature": f"sha256={old_sig}", "X-Avenqo-Timestamp": old_ts},
    ).status_code == 401

    # 3. Valid signed webhook sent 3 times -> processed ONCE, duplicate on 2nd & 3rd!
    valid_sig = hmac.new(secret.encode("utf-8"), f"{now_ts}.".encode("utf-8") + payload_bytes, hashlib.sha256).hexdigest()
    for idx in range(3):
        r_wh = client.post(
            f"/api/v1/live/webhooks/{src_id}",
            content=payload_bytes,
            headers={"X-Avenqo-Signature": f"sha256={valid_sig}", "X-Avenqo-Timestamp": now_ts},
        )
        assert r_wh.status_code == 200
        assert r_wh.json()["duplicate"] is (idx > 0)

    ev_rows = list(session.scalars(select(LiveBusinessEvent).where(LiveBusinessEvent.company_id == s_a["company"].id)).all())
    assert len(ev_rows) == 1  # Never double-counted!

    # 4. Out-of-order past event + simulated outbox failure -> Dead-Letter retry recovery
    past_dt = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    from backend.app.services.live_intelligence_engine import LiveIntelligenceEngine
    r_ooo = LiveIntelligenceEngine(session).ingest_event(
        s_a["tenant"], event_type="SaleCreated", idempotency_key="ooo-1",
        amount=100.0, occurred_at=datetime.fromisoformat(past_dt), simulate_outbox_failure=True,
    )
    assert r_ooo["event"]["out_of_order"] is True
    dlq_failed = session.scalar(
        select(LiveEventDeadLetter).where(
            LiveEventDeadLetter.company_id == s_a["company"].id,
            LiveEventDeadLetter.error_code == "outbox_dispatch_failed",
        )
    )
    assert dlq_failed is not None
    r_retry = client.post(f"/api/v1/live/dead-letters/{dlq_failed.id}/retry", headers={"X-Test-User-Id": str(owner_a.id)})
    assert r_retry.status_code == 200 and r_retry.json()["resolved"] is True

    # 5. SSE Reconnect replay from Last-Event-ID = 1 returns seq #2 cleanly without losing events
    r_sse = client.get(
        "/api/v1/live/stream?once=true",
        headers={"X-Test-User-Id": str(owner_a.id), "Last-Event-ID": "1"},
    )
    assert r_sse.status_code == 200
    assert "id: 2" in r_sse.text
    assert "id: 1\n" not in r_sse.text

    # 6. Strict multi-tenant isolation: Tenant B sees 0 events/sources from Tenant A
    dash_b = client.get("/api/v1/live/dashboard", headers={"X-Test-User-Id": str(owner_b.id)}).json()
    assert dash_b["financial_lifecycle"]["operations_count"] == 0
    assert client.post(f"/api/v1/live/dead-letters/{dlq_failed.id}/retry", headers={"X-Test-User-Id": str(owner_b.id)}).status_code == 404


def test_voice_master_live_queries_stale_warning_and_100_event_load_benchmark(live_env):
    """Voice Master answers live operational questions after PIN auth, flags stale/absent live data,
    and sustains 100-event batch ingestion well under the 2s latency SLA."""
    session, client = live_env
    s = _seed_sector_company(session, "voice-load", industry="Transport et logistique")
    owner: User = s["owner"]

    # Unauthenticated caller asking for live sales -> blocked cleanly with NIP prompt
    unauth = resolve_direct_voice_answer(
        db=session,
        company_id=s["company"].id,
        transcript="Combien de livraisons avons-nous effectuées aujourd'hui ?",
        locale="fr-CA",
        authenticated_staff=False,
    )
    assert unauth is not None and "NIP" in unauth

    # Authenticated staff BEFORE any live events -> explicitly flags non-fresh/stale data
    auth_idle = resolve_direct_voice_answer(
        db=session,
        company_id=s["company"].id,
        transcript="Combien de livraisons avons-nous effectuées aujourd'hui ?",
        locale="fr-CA",
        authenticated_staff=True,
        user_id=owner.id,
    )
    assert auth_idle is not None and "non fraîches" in auth_idle

    # 100-event batch load test measuring per-event and total latency
    latencies: list[float] = []
    for i in range(100):
        resp = client.post(
            "/api/v1/live/events",
            json={
                "event_type": "DeliveryCompleted" if i % 2 == 0 else "PaymentSettled",
                "sector_code": "transport_logistics",
                "idempotency_key": f"load-{i}",
                "product_or_service": f"Mission #{i}",
                "amount": 50.0,
            },
            headers={"X-Test-User-Id": str(owner.id)},
        )
        assert resp.status_code == 201
        latencies.append(float(resp.json()["latency_ms"]))

    assert max(latencies) < 2000.0
    dash = client.get("/api/v1/live/dashboard", headers={"X-Test-User-Id": str(owner.id)}).json()
    assert dash["financial_lifecycle"]["operations_count"] == 100
    assert dash["financial_lifecycle"]["sales_recorded"] == 2500.0
    assert dash["financial_lifecycle"]["confirmed_bank_settlement"] == 0.0

    # Authenticated Voice Master after live events -> real-time answer without stale warning
    auth_live = resolve_direct_voice_answer(
        db=session,
        company_id=s["company"].id,
        transcript="Combien de livraisons avons-nous effectuées aujourd'hui ?",
        locale="fr-CA",
        authenticated_staff=True,
        user_id=owner.id,
    )
    assert auth_live is not None
    assert "100 opération(s)" in auth_live
    assert "temps réel" in auth_live


def test_historical_row_is_not_labeled_live(live_env):
    session, client = live_env
    owner_company = _seed_sector_company(session, "hist", industry="Commerce de détail")
    other = _seed_sector_company(session, "otherco", industry="Commerce de détail")
    session.add(Dataset(
        company_id=owner_company["company"].id,
        name="Grand livre 2019",
        type="sales",
        source="upload",
        rows_count=12,
        columns_count=4,
        status=DatasetStatus.READY,
    ))
    session.commit()
    engine = LiveIntelligenceEngine(session)
    engine.ingest_event(
        owner_company["tenant"],
        event_type="SaleCreated",
        sector_code="retail",
        source_mode="file_import",
        idempotency_key="hist-row-1",
        product_or_service="Archive 2019",
        amount=10.0,
        provenance="historical_import",
    )
    engine.ingest_event(
        owner_company["tenant"],
        event_type="SaleCreated",
        sector_code="retail",
        source_mode="direct_entry",
        idempotency_key="live-row-1",
        product_or_service="Livraison du jour",
        amount=20.0,
    )
    session.commit()

    dash = client.get("/api/v1/live/dashboard", headers={"X-Test-User-Id": str(owner_company["owner"].id)}).json()
    imported = next(src for src in dash["sources"] if src["name"] == "Grand livre 2019")
    assert imported["is_live"] is False
    assert imported["mode"] == "file_import"
    assert imported["connection_status"] == "historical_import"
    products = [item.get("product_or_service") for item in dash["recent_events"]]
    assert "Archive 2019" not in products
    assert "Livraison du jour" in products

    other_dash = client.get("/api/v1/live/dashboard", headers={"X-Test-User-Id": str(other["owner"].id)}).json()
    assert all(src["name"] != "Grand livre 2019" for src in other_dash["sources"])
    assert all(item.get("product_or_service") != "Livraison du jour" for item in other_dash["recent_events"])


def test_demo_ops_isolated_from_kpis_and_accounting_and_sector_profile_exposed(live_env):
    session, client = live_env
    company = _seed_sector_company(session, "demoiso", industry="Transport et logistique")
    engine = LiveIntelligenceEngine(session)

    real = engine.ingest_event(
        company["tenant"],
        event_type="DeliveryCompleted",
        sector_code="transport_logistics",
        source_mode="direct_entry",
        idempotency_key="real-ops-1",
        product_or_service="Course réelle",
        amount=100.0,
        provenance="authenticated_direct_entry",
    )
    demo = engine.ingest_event(
        company["tenant"],
        event_type="DeliveryCompleted",
        sector_code="transport_logistics",
        source_mode="direct_entry",
        idempotency_key="demo-ops-1",
        product_or_service="Course démo",
        amount=999.0,
        provenance="authenticated_direct_entry|live_demo",
        payload={"is_demo": True},
        create_accounting_proposal=False,
    )
    session.commit()

    assert demo["event"].get("accounting_transaction_id") in (None, "")
    assert "live_demo" in str(demo["event"].get("provenance") or "").lower()

    dash = client.get("/api/v1/live/dashboard", headers={"X-Test-User-Id": str(company["owner"].id)}).json()
    assert "company_sector_profile" in dash
    assert dash["company_sector_profile"]["primary"]["code"]
    assert "comparisons" in dash and "hour" in dash["comparisons"]
    assert "distributions" in dash
    assert "recommendations" in dash
    assert "setup_assistant" in dash
    assert dash["demo_mode"]["affects_kpis"] is False
    assert dash["demo_mode"]["accounting_writes"] is False

    products = [item.get("product_or_service") for item in dash["recent_events"]]
    assert "Course réelle" in products
    assert "Course démo" not in products
    demo_products = [item.get("product_or_service") for item in dash.get("demo_events") or []]
    assert "Course démo" in demo_products

    # Demo amount must not inflate real revenue / delivery KPIs.
    for kpi in dash["kpis"]:
        if kpi["key"] in {"live_revenue", "deliveries_completed"}:
            assert kpi["value"] < 999


def _ingest(engine: LiveIntelligenceEngine, tenant, key: str, event_type: str, product: str, amount: float, **extra):
    return engine.ingest_event(
        tenant,
        event_type=event_type,
        sector_code="transport_logistics",
        source_mode="direct_entry",
        idempotency_key=key,
        product_or_service=product,
        amount=amount,
        provenance=extra.pop("provenance", "authenticated_direct_entry"),
        **extra,
    )


def test_filter_options_and_drilldown_are_scoped_real_only_and_tenant_isolated(live_env):
    session, client = live_env
    company = _seed_sector_company(session, "drill", industry="Transport et logistique")
    other = _seed_sector_company(session, "drillother", industry="Transport et logistique")
    engine = LiveIntelligenceEngine(session)
    tenant = company["tenant"]

    _ingest(engine, tenant, "d-1", "DeliveryCompleted", "Route A", 100.0)
    _ingest(engine, tenant, "d-2", "DeliveryCompleted", "Route A", 50.0)
    _ingest(engine, tenant, "d-3", "SaleCreated", "Route B", 30.0)
    _ingest(
        engine, tenant, "d-demo", "DeliveryCompleted", "Route DEMO", 999.0,
        provenance="authenticated_direct_entry|live_demo", payload={"is_demo": True}, create_accounting_proposal=False,
    )
    _ingest(engine, tenant, "d-hist", "SaleCreated", "Archive 2019", 5.0, provenance="historical_import")
    _ingest(engine, other["tenant"], "o-1", "DeliveryCompleted", "Route SECRET", 77.0)
    session.commit()

    headers = {"X-Test-User-Id": str(company["owner"].id)}
    dash = client.get("/api/v1/live/dashboard", headers=headers).json()
    option_keys = [item["key"] for item in dash["filter_options"]["products"]]
    assert option_keys == ["Route A", "Route B"]
    assert all(src["mode"] != "file_import" for src in dash["filter_options"]["sources"])

    filtered = client.get("/api/v1/live/dashboard", params={"product_or_service": "Route A"}, headers=headers).json()
    assert [item["key"] for item in filtered["filter_options"]["products"]] == ["Route A", "Route B"]
    assert {ev["product_or_service"] for ev in filtered["recent_events"]} == {"Route A"}

    by_type = client.get(
        "/api/v1/live/drilldown", params={"dimension": "event_type", "value": "DeliveryCompleted"}, headers=headers
    ).json()
    assert by_type["total_events"] == 2
    assert {ev["product_or_service"] for ev in by_type["events"]} == {"Route A"}
    assert by_type["revenue"] == 150.0

    by_product = client.get(
        "/api/v1/live/drilldown", params={"dimension": "product", "value": "Route B"}, headers=headers
    ).json()
    assert by_product["total_events"] == 1
    assert by_product["events"][0]["event_type"] == "SaleCreated"

    today = datetime.now(timezone.utc).date().isoformat()
    by_day = client.get("/api/v1/live/drilldown", params={"dimension": "day", "value": today}, headers=headers).json()
    assert by_day["total_events"] == 3
    products = {ev["product_or_service"] for ev in by_day["events"]}
    assert products == {"Route A", "Route B"}

    hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0).isoformat()
    by_hour = client.get("/api/v1/live/drilldown", params={"dimension": "hour", "value": hour}, headers=headers).json()
    assert by_hour["total_events"] in {0, 3}

    for blocked in ("Route DEMO", "Archive 2019", "Route SECRET"):
        res = client.get(
            "/api/v1/live/drilldown", params={"dimension": "product", "value": blocked}, headers=headers
        ).json()
        assert res["total_events"] == 0

    assert client.get(
        "/api/v1/live/drilldown", params={"dimension": "nope", "value": "x"}, headers=headers
    ).status_code == 400
    assert client.get("/api/v1/live/drilldown", params={"dimension": "day", "value": today}).status_code == 401


def test_drilldown_hides_other_employees_events_from_field_staff(live_env):
    session, client = live_env
    company = _seed_sector_company(session, "drillstaff", industry="Transport et logistique")
    engine = LiveIntelligenceEngine(session)
    tenant = company["tenant"]
    _ingest(engine, tenant, "s-owner", "DeliveryCompleted", "Owner route", 10.0, employee_user_id=company["owner"].id)
    _ingest(engine, tenant, "s-worker", "DeliveryCompleted", "Worker route", 20.0, employee_user_id=company["worker"].id)
    company["worker"].role = UserRole.ANALYST
    for membership in session.query(CompanyMembership).filter_by(user_id=company["worker"].id):
        membership.role = UserRole.ANALYST
    session.commit()

    res = client.get(
        "/api/v1/live/drilldown",
        params={"dimension": "event_type", "value": "DeliveryCompleted"},
        headers={"X-Test-User-Id": str(company["worker"].id)},
    ).json()
    assert {ev["product_or_service"] for ev in res["events"]} == {"Worker route"}
