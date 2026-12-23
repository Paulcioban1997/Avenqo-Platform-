"""Emit supported, normalized commerce lifecycle events after reconciliation.

Order updates, inventory callbacks and payment authorizations are not sales or
bank settlements. Existing commerce accounting remains the sole ledger importer.
"""
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.commerce_connection import CommerceWebhookReceipt, NormalizedCommerceRecord
from backend.app.services.live_intelligence_engine import LiveIntelligenceEngine
from shared.ai_engine.contracts import TenantContext


def emit_reconciled_commerce_event(session: Session, receipt: CommerceWebhookReceipt) -> None:
    supported = {
        ("shopify", "orders/create"): ("orders", "SaleCreated", "total_amount", "order_timestamp"),
        ("woocommerce", "order.created"): ("orders", "SaleCreated", "total_amount", "order_timestamp"),
        ("shopify", "refunds/create"): ("refunds", "PaymentRefunded", "refund_amount", "refund_timestamp"),
    }
    config = supported.get((receipt.provider, receipt.topic.lower()))
    if config is None or not receipt.source_record_id or receipt.connection_id is None:
        return
    entity, event_type, amount_key, date_key = config
    source_id = receipt.source_record_id
    ids = [source_id]
    if receipt.provider == "shopify" and source_id.isdigit():
        ids.append(f"gid://shopify/{'Order' if entity == 'orders' else 'Refund'}/{source_id}")
    record = session.scalar(select(NormalizedCommerceRecord).where(
        NormalizedCommerceRecord.company_id == receipt.company_id,
        NormalizedCommerceRecord.connection_id == receipt.connection_id,
        NormalizedCommerceRecord.entity_type == entity,
        NormalizedCommerceRecord.source_record_id.in_(ids),
        NormalizedCommerceRecord.deleted.is_(False),
        NormalizedCommerceRecord.is_demo.is_(False),
    ))
    if record is None:
        return  # No normalized evidence: never manufacture a zero-value sale.
    data = record.normalized_data
    if data.get(amount_key) is None or not data.get(date_key) or not data.get("currency"):
        raise ValueError("Normalized commerce event lacks financial evidence")
    business_key = f"commerce:{receipt.connection_id}:{entity}:{record.source_record_id}"
    LiveIntelligenceEngine(session).ingest_event(
        TenantContext(company_id=receipt.company_id),
        event_type=event_type,
        sector_code="ecommerce",
        source_mode="connector_sync",
        external_id=business_key,
        idempotency_key=business_key,
        amount=float(data[amount_key]),
        currency=str(data["currency"]),
        occurred_at=datetime.fromisoformat(str(data[date_key]).replace("Z", "+00:00")),
        provenance=f"connector:{receipt.provider}:{receipt.connection_id}",
        validation_info={"normalized_record_id": str(record.id)},
        payload={"normalized_record_id": str(record.id)},
        create_accounting_proposal=False,
    )
