"""Adversarial Live API tests: accounting truth, scope and durable replay."""
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from tests.backend.test_live_business_intelligence_engine import live_env, _seed_sector_company
from backend.app.models.accounting import AccountingTransaction
from backend.app.models.live_intelligence import LiveBusinessEvent, LiveEventOutbox
from backend.app.models.billing import BillingAccount
from backend.app.services.live_intelligence_engine import LiveIntelligenceEngine, encrypt_webhook_secret
from backend.app.services.live_event_bus import LIVE_EVENT_BUS
from backend.app.core.permission_grants import effective_permissions, grants_for_responsibility
from backend.app.models.base import UserRole


def test_staff_cannot_revise_other_staff_or_replay_under_other_identity(live_env):
    session, client = live_env
    seed = _seed_sector_company(session, 'scope', industry='Transport')
    seed['worker'].permission_grants = '["live:read", "live:write_ops"]'
    session.commit()
    owner = {'X-Test-User-Id': str(seed['owner'].id)}
    worker = {'X-Test-User-Id': str(seed['worker'].id)}
    ev = client.post('/api/v1/live/events', headers=owner, json={'event_type': 'SaleCreated', 'amount': 100}).json()['event']
    for action in ('cancel', 'correct', 'reconcile'):
        assert client.post(f"/api/v1/live/events/{ev['id']}/{action}", headers=worker, json={'corrected_amount': 90}).status_code == 403
    for field in ('expected_user_id', 'expected_company_id'):
        assert client.post('/api/v1/live/events', headers=worker, json={'event_type': 'SaleCreated', field: str(uuid4())}).status_code == 409
    assert client.post('/api/v1/live/events', headers=owner, json={'event_type': 'SaleCreated', 'amount': 100, 'currency': 'USD'}).status_code == 400
    stream = client.get('/api/v1/live/stream?once=true', headers=worker)
    assert stream.status_code == 200
    assert ev['id'] not in stream.text
    assert session.get(AccountingTransaction, UUID(ev['accounting_transaction_id'])).amount == 100


def test_untrusted_settlement_payload_cannot_confirm_cash_and_cancel_rejects_proposal(live_env):
    session, client = live_env
    seed = _seed_sector_company(session, 'cash-proof', industry='Retail')
    headers = {'X-Test-User-Id': str(seed['worker'].id)}
    response = client.post('/api/v1/live/events', headers=headers, json={
        'event_type': 'PaymentSettled', 'amount': 100, 'source_mode': 'connector_sync',
        'provenance': 'verified_connector', 'payload': {'payment_verified': True, 'settlement_verified': True},
    })
    assert response.status_code == 201
    event = response.json()['event']
    tx = session.get(AccountingTransaction, UUID(event['accounting_transaction_id']))
    assert not tx.is_confirmed and tx.extra_data['payment_verified'] is False
    assert event['source_mode'] == 'direct_entry'
    assert client.post(f"/api/v1/live/events/{event['id']}/cancel", headers=headers, json={}).status_code == 200
    assert tx.status == 'rejected' and tx.accounting_status == 'rejected'


def test_replay_over_one_page_recovers_even_when_bus_publication_fails(live_env, monkeypatch):
    session, client = live_env
    seed = _seed_sector_company(session, 'replay-page', industry='Retail')
    engine = LiveIntelligenceEngine(session)
    def unavailable(*args, **kwargs):
        raise RuntimeError('bus unavailable')
    monkeypatch.setattr(LIVE_EVENT_BUS, 'publish', unavailable)
    for index in range(105):
        engine.ingest_event(seed['tenant'], event_type='InventoryUpdated', idempotency_key=f'page-{index}')
    pending = list(session.scalars(select(LiveEventOutbox).where(LiveEventOutbox.company_id == seed['company'].id)).all())
    assert all(row.status == 'pending' and row.dispatched_at is None for row in pending)
    replay = client.get('/api/v1/live/stream?once=true', headers={'X-Test-User-Id': str(seed['owner'].id)})
    assert replay.status_code == 200
    assert replay.text.count('event: business_event') == 105
    assert 'id: 105\n' in replay.text
    assert not session.in_transaction()


def test_voice_today_uses_tenant_midnight_not_rolling_24_hours(live_env):
    from zoneinfo import ZoneInfo
    session, _ = live_env
    seed = _seed_sector_company(session, 'voice-day', industry='Retail')
    engine = LiveIntelligenceEngine(session)
    now = datetime.now(timezone.utc)
    midnight = now.astimezone(ZoneInfo('America/Montreal')).replace(hour=0, minute=0, second=0, microsecond=0)
    engine.ingest_event(seed['tenant'], event_type='SaleCreated', amount=900, occurred_at=midnight - timedelta(seconds=1))
    engine.ingest_event(seed['tenant'], event_type='SaleCreated', amount=25, occurred_at=now)
    result = engine.query_live_for_voice(seed['tenant'], seed['owner'])
    assert result['financial_lifecycle']['sales_recorded'] == 25
    assert result['today_event_count'] == 1


def test_new_field_grants_preserve_existing_restrictions(live_env):
    session, _ = live_env
    seed = _seed_sector_company(session, 'grants', industry='Transport')
    grants = grants_for_responsibility('driver', UserRole.USER)
    assert 'live:write_ops' in grants and 'live:manage' not in grants
    seed['worker'].permission_grants = '[]'
    assert effective_permissions(seed['worker']) == ()


def test_webhook_encryption_fails_closed_without_configured_secret(live_env, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.delenv('LIVE_WEBHOOK_SECRET_KEY')
    monkeypatch.setattr('backend.app.config.settings.get_settings', lambda: SimpleNamespace(auth_jwt_secret='development-only-change-this-jwt-secret'))
    with pytest.raises(ValueError, match='configured secret'):
        encrypt_webhook_secret('synthetic')


def test_commerce_bridge_uses_normalized_amount_and_business_identity(live_env):
    from backend.app.models.commerce_connection import CommerceConnection, CommerceWebhookReceipt, NormalizedCommerceRecord
    from backend.app.services.live_commerce_bridge import emit_reconciled_commerce_event
    session, _ = live_env
    seed = _seed_sector_company(session, 'commerce-bridge', industry='Retail')
    company_id = seed['company'].id
    conn = CommerceConnection(company_id=company_id, provider='shopify', external_account_id='synthetic-shop', last_successful_sync=datetime.now(timezone.utc))
    session.add(conn)
    session.flush()
    engine = LiveIntelligenceEngine(session)
    assert engine.list_sources(company_id)[0]['is_live'] is False
    record = NormalizedCommerceRecord(company_id=company_id, connection_id=conn.id, provider='shopify', entity_type='orders', source_record_id='gid://shopify/Order/42', normalized_data={
        'total_amount': '125.50', 'currency': 'CAD', 'order_timestamp': '2026-12-03T09:00:00Z',
    })
    session.add(record)
    session.commit()
    for delivery in ('delivery-one', 'delivery-two'):
        receipt = CommerceWebhookReceipt(company_id=company_id, connection_id=conn.id, provider='shopify', webhook_id=delivery, topic='orders/create', payload_hash='synthetic', source_record_id='42')
        session.add(receipt)
        session.commit()
        emit_reconciled_commerce_event(session, receipt)
    events = list(session.scalars(select(LiveBusinessEvent).where(LiveBusinessEvent.company_id == company_id)).all())
    assert len(events) == 1
    assert events[0].amount == 125.50 and events[0].currency == 'CAD'
    assert events[0].occurred_at.date().isoformat() == '2026-12-03'
    assert events[0].accounting_transaction_id is None  # Existing commerce import owns ledger effects.
    receipt.topic = 'orders/paid'
    emit_reconciled_commerce_event(session, receipt)
    assert len(list(session.scalars(select(LiveBusinessEvent).where(LiveBusinessEvent.company_id == company_id)).all())) == 1
