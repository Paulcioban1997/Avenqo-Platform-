"""SQLAlchemy models for AVENQO Global Real-Time Business Intelligence Engine.

All six tables are tenant-scoped (`company_id` NOT NULL, indexed, FK to `companies.id`)
and protected by PostgreSQL FORCE ROW LEVEL SECURITY (`avenqo_tenant_id()`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin


class LiveIndustryProfile(TimestampMixin, Base):
    """Multi-sector dynamic configuration attached to a tenant company."""

    __tablename__ = "live_industry_profiles"
    __table_args__ = (
        UniqueConstraint("company_id", "sector_code", name="uq_live_industry_company_sector"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sector_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # Canonical company sector (shared/company_sectors.py); sector_code stays the engine sector.
    industry_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # signup | onboarding | settings | live_settings | suggestion_accepted | backfill
    declared_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    custom_name: Mapped[str | None] = mapped_column(String(180), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    kpi_config_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    workflow_config_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    operational_form_schema_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class CompanySectorEvidence(TimestampMixin, Base):
    """Sector detected in one imported source: a suggestion, never a declaration."""

    __tablename__ = "company_sector_evidence"
    __table_args__ = (
        UniqueConstraint("company_id", "source_key", "sector_code", name="uq_company_sector_evidence_source"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_key: Mapped[str] = mapped_column(String(128), nullable=False)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    sector_code: Mapped[str] = mapped_column(String(64), nullable=False)
    industry_code: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    provenance_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    # suggested | accepted | dismissed
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="suggested")
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class LiveDataSource(TimestampMixin, Base):
    """Hybrid Live Data Hub source (Mode A import, B connector, C direct entry, D webhook/API)."""

    __tablename__ = "live_data_sources"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="avenqo_direct")
    establishment_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True, index=True)
    connection_status: Mapped[str] = mapped_column(String(32), nullable=False, default="configured")
    refresh_frequency_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    webhook_secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_secret_prefix: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    events_processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rate_limit_per_min: Mapped[int] = mapped_column(Integer, nullable=False, default=240)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class LiveBusinessEvent(Base):
    """Immutable, versioned universal real-time business event ledger."""

    __tablename__ = "live_business_events"
    __table_args__ = (
        UniqueConstraint("company_id", "idempotency_key", name="uq_live_event_company_idem"),
        Index(
            "ix_live_events_company_src_ext_unique",
            "company_id",
            "source_id",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
            sqlite_where=text("external_id IS NOT NULL"),
        ),
        Index("ix_live_events_company_seq", "company_id", "seq_id"),
        Index("uq_live_events_company_seq", "company_id", "seq_id", unique=True),
        Index("ix_live_events_company_occurred", "company_id", "occurred_at"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    seq_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        nullable=False,
        index=True,
    )
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("live_data_sources.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    sector_code: Mapped[str] = mapped_column(String(64), nullable=False, default="retail", index=True)
    source_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="direct_entry")
    external_id: Mapped[str | None] = mapped_column(String(180), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(180), nullable=False)
    employee_user_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    establishment_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True, index=True)
    product_or_service: Mapped[str | None] = mapped_column(String(180), nullable=True, index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="CAD")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="validated", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_event_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("live_business_events.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    out_of_order: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provenance: Mapped[str] = mapped_column(String(120), nullable=False, default="direct_entry")
    validation_info_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    accounting_transaction_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)


class LiveEventOutbox(Base):
    """Transactional Outbox guaranteeing reliable downstream publication and cache invalidation."""

    __tablename__ = "live_event_outbox"
    __table_args__ = (
        Index("ix_live_outbox_company_status", "company_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("live_business_events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    topic: Mapped[str] = mapped_column(String(64), nullable=False, default="live.dashboard")
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LiveEventDeadLetter(Base):
    """Dead-Letter Queue for failed/malformed webhooks or downstream dispatch errors with replay support."""

    __tablename__ = "live_event_dead_letters"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("live_data_sources.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    event_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    error_code: Mapped[str] = mapped_column(String(64), nullable=False, default="processing_error")
    error_message: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    raw_payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="failed", index=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LiveAlertRule(TimestampMixin, Base):
    """Configurable tenant alert thresholds evaluated live against aggregated KPIs."""

    __tablename__ = "live_alert_rules"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    metric_key: Mapped[str] = mapped_column(String(64), nullable=False)
    operator: Mapped[str] = mapped_column(String(8), nullable=False, default="gt")  # gt | lt | gte | lte
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="warning")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
