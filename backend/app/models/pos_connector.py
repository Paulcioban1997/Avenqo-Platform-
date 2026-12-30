"""SQLAlchemy models for the Universal POS & Restaurant Intelligence engine (FORCE RLS).

Strictly PCI-safe: never stores card PAN, CVV, PIN, or banking credentials.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PosConnection(Base):
    __tablename__ = "pos_connections"
    __table_args__ = (
        UniqueConstraint("company_id", "provider", "external_merchant_id", name="uq_pos_conn_company_prov_merchant"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    environment: Mapped[str] = mapped_column(String(24), nullable=False, default="sandbox")
    auth_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="oauth2")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    external_merchant_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    encrypted_credentials: Mapped[str | None] = mapped_column(Text, nullable=True)
    scopes_json: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)
    read_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    records_synced: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by_user_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class PosLocation(Base):
    __tablename__ = "pos_locations"
    __table_args__ = (
        UniqueConstraint("company_id", "connection_id", "external_location_id", name="uq_pos_loc_ext"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("pos_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    external_location_id: Mapped[str] = mapped_column(String(160), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CAD")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class PosStaffMapping(Base):
    __tablename__ = "pos_staff_mappings"
    __table_args__ = (
        UniqueConstraint("company_id", "connection_id", "external_staff_id", name="uq_pos_staff_ext"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("pos_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    external_staff_id: Mapped[str] = mapped_column(String(160), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    pos_role: Mapped[str] = mapped_column(String(64), nullable=False, default="server")
    location_ids_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class PosOrder(Base):
    __tablename__ = "pos_orders"
    __table_args__ = (
        UniqueConstraint("company_id", "provider", "external_order_id", name="uq_pos_order_idem"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("pos_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    location_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("pos_locations.id", ondelete="SET NULL"), nullable=True, index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    external_order_id: Mapped[str] = mapped_column(String(160), nullable=False)
    source_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="sandbox")
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="pos")
    order_state: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    table_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    register_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    external_staff_id: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    customer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    gross_sales_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tax_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tip_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    refunded_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    net_sales_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ingredient_cost_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    items_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    taxes_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    commercial_sale_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    reconciled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class PosPayment(Base):
    __tablename__ = "pos_payments"
    __table_args__ = (
        UniqueConstraint("company_id", "provider", "external_payment_id", name="uq_pos_payment_idem"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("pos_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("pos_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    external_payment_id: Mapped[str] = mapped_column(String(160), nullable=False)
    payment_type: Mapped[str] = mapped_column(String(32), nullable=False, default="card")
    entry_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="payment")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tip_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    provider_fee_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    card_brand: Mapped[str | None] = mapped_column(String(32), nullable=True)
    card_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    payout_reference: Mapped[str | None] = mapped_column(String(160), nullable=True)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class PosSyncLog(Base):
    __tablename__ = "pos_sync_logs"
    __table_args__ = (
        UniqueConstraint("company_id", "provider", "idempotency_key", name="uq_pos_sync_idem"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("pos_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    event_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ok")
    records_ingested: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicates_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    safe_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
