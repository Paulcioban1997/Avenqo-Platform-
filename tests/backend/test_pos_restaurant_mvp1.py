"""MVP 1 Tests: Universal POS & Square POS Adapter, 100-tx dedup, reconciliation, RBAC & PCI safety."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.connectors.pos.base import NormalizedPosLocation, sanitize_pci_dict
from backend.app.connectors.pos.generic_import import parse_pos_upload
from backend.app.connectors.pos.registry import list_pos_catalog
from backend.app.connectors.pos.square import SquarePosAdapter
from backend.app.models.base import Base
from backend.app.models.commercial_documents import CommercialSale
from backend.app.models.company import Company
from backend.app.models.pos_connector import PosOrder, PosStaffMapping
from backend.app.models.user import User
from backend.app.services.pos_intelligence_service import PosIntelligenceService


def _make_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_square_hmac_signature_and_pci_hygiene():
    adapter = SquarePosAdapter(app_id="sq0idp-test", app_secret="sec-test")
    url = "https://api.avenqo.ca/api/v1/pos/webhooks/square"
    body = json.dumps({"event_id": "ev-1", "type": "payment.created"}).encode("utf-8")
    key = "wh-secret-key"
    expected_sig = base64.b64encode(hmac.new(key.encode(), url.encode() + body, hashlib.sha256).digest()).decode()
    assert adapter.verify_webhook_signature(raw_body=body, signature_header=expected_sig, notification_url=url, webhook_key=key)
    assert not adapter.verify_webhook_signature(raw_body=body, signature_header="bad-sig", notification_url=url, webhook_key=key)

    cleaned = sanitize_pci_dict({"card_last4": "4242", "card_number": "4532 1234 5678 9010", "cvv": "999", "note": "PAN 4532123456789010"})
    assert "card_number" not in cleaned
    assert "cvv" not in cleaned
    assert cleaned["card_last4"] == "4242"
    assert cleaned["note"] == "[REDACTED_PCI]"


def test_pos_100_transactions_dedup_reconcile_rbac_isolation():
    db = _make_session()
    c1 = Company(id=uuid4(), name="Resto Nord", slug="resto-nord", email="nord@test.ca", country="CA", industry="restaurant", timezone="America/Toronto", subscription_plan="professional")
    c2 = Company(id=uuid4(), name="Resto Sud", slug="resto-sud", email="sud@test.ca", country="CA", industry="restaurant", timezone="America/Toronto", subscription_plan="professional")
    waiter_id = uuid4()
    u_waiter = User(id=waiter_id, company_id=c1.id, email="serveur@nord.test", password_hash="x", first_name="Alex", last_name="Serveur")
    db.add_all([c1, c2, u_waiter])
    db.commit()

    svc = PosIntelligenceService(db)
    conn_info = svc.create_connection(company_id=c1.id, provider="generic_pos_import", display_name="Square Test Resto")
    conn_id = conn_info["id"]
    from uuid import UUID
    conn_uuid = UUID(conn_id)

    from backend.app.models.pos_connector import PosConnection
    conn_obj = db.get(PosConnection, conn_uuid)
    svc.upsert_location(
        company_id=c1.id,
        connection_id=conn_uuid,
        loc=NormalizedPosLocation(
            external_location_id="LOC-MTL-1",
            name="Resto Nord Centre-Ville",
            currency="CAD",
            timezone="America/Toronto",
            city="Montréal",
            country_code="CA",
            latitude=45.5017,
            longitude=-73.5673,
        ),
    )
    db.add(PosStaffMapping(
        company_id=c1.id,
        connection_id=conn_uuid,
        user_id=waiter_id,
        external_staff_id="STAFF-1",
        display_name="Alex Serveur",
        pos_role="server",
    ))
    db.commit()

    now = datetime.now(timezone.utc)
    tx_rows = []
    for i in range(100):
        tx_rows.append({
            "external_order_id": f"SQ-ORD-{i:04d}",
            "external_location_id": "LOC-MTL-1",
            "currency": "CAD",
            "gross_sales_minor": 2500,
            "tax_minor": 374,
            "tip_minor": 375,
            "refunded_minor": 0 if i < 95 else 2500,
            "total_minor": 3249,
            "ingredient_cost_minor": 900,
            "table_label": f"Table {(i % 12) + 1}",
            "external_staff_id": "STAFF-1" if i < 40 else "STAFF-2",
            "item_name": "Burger Maison" if i % 2 == 0 else "Poutine",
            "quantity": 1,
            "occurred_at": (now - timedelta(hours=i % 24)).isoformat(),
        })
    payload = json.dumps(tx_rows).encode("utf-8")

    # First import: 100 orders + 100 payments = 200 records
    res1 = svc.import_file(company_id=c1.id, connection_id=conn_uuid, filename="square_100.json", content=payload)
    assert res1["ingested"] == 200
    assert res1["duplicates_skipped"] == 0

    # Replay same file: strict idempotency, 0 ingested
    res2 = svc.import_file(company_id=c1.id, connection_id=conn_uuid, filename="square_100.json", content=payload)
    assert res2["idempotent_replay"] is True
    assert res2["ingested"] == 0

    # Different idempotency key with same orders: 0 new orders, 200 duplicates skipped
    orders, payments = parse_pos_upload("square_100_dup.json", payload)
    res3 = svc.ingest_normalized_batch(
        company_id=c1.id,
        connection=conn_obj,
        orders=orders,
        payments=payments,
        event_kind="webhook",
        idempotency_key="wh-dup-check",
    )
    assert res3["ingested"] == 0
    assert res3["duplicates_skipped"] == 200

    # Reconcile to commercial_sales
    rec = svc.reconcile_to_commercial_sales(company_id=c1.id, connection_id=conn_uuid)
    assert rec["reconciled_orders"] == 100
    sales_cnt = len(list(db.scalars(select(CommercialSale).where(CommercialSale.company_id == c1.id))))
    assert sales_cnt == 100

    # Owner dashboard sees all 100 orders
    dash_owner = svc.restaurant_dashboard(company_id=c1.id, user_role="owner")
    assert dash_owner["kpis"]["transactions_count"] == 100
    assert dash_owner["kpis"]["gross_sales_minor"] == 2500 * 100
    assert dash_owner["kpis"]["refunds_minor"] == 2500 * 5
    assert dash_owner["kpis"]["net_sales_minor"] == 2500 * 95
    assert dash_owner["kpis"]["reconciled_count"] == 100
    assert dash_owner["kpis"]["gross_margin_pct"] is not None

    # Waiter sees ONLY their 40 assigned orders
    dash_waiter = svc.restaurant_dashboard(company_id=c1.id, user_id=waiter_id, user_role="server")
    assert dash_waiter["kpis"]["transactions_count"] == 40
    assert dash_waiter["role_scoped_staff_id"] == "STAFF-1"

    # Cross-tenant isolation: Resto Sud sees 0 orders
    dash_c2 = svc.restaurant_dashboard(company_id=c2.id, user_role="owner")
    assert dash_c2["kpis"]["transactions_count"] == 0
    assert dash_c2["source_status"] == "empty"


def test_pos_catalog_honest_statuses():
    cat = list_pos_catalog(env_lookup={})
    by_key = {p["key"]: p for p in cat}
    assert by_key["square"]["effective_status"] == "adapter_ready_requires_keys"
    assert by_key["lightspeed_restaurant"]["effective_status"] == "partner_required"
    assert by_key["generic_pos_import"]["effective_status"] == "operational"
    cat_with_keys = list_pos_catalog(env_lookup={
        "SQUARE_APPLICATION_ID": "x",
        "SQUARE_APPLICATION_SECRET": "y",
        "SQUARE_WEBHOOK_SIGNATURE_KEY": "z",
    })
    assert {p["key"]: p for p in cat_with_keys}["square"]["effective_status"] == "operational"
