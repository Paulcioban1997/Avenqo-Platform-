"""PMC platform metrics: MRR/AI snapshots, health probes and incidents.

None of these tables carries a company_id or any tenant business content. They
hold aggregates and infrastructure measurements only, so the platform SQL role
may read and write them under the same ``platform_operator_only`` policy used
by ``platform_infrastructure_costs``.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base


class PlatformMrrSnapshot(Base):
    """Frozen monthly MRR roll-forward for one provenance and one currency.

    Amounts are minor units of ``currency``; currencies are never converted or
    summed together. ``provenance`` is ``commercial`` (classified commercial,
    Stripe Live) or ``test`` (test/demo companies, never revenue).
    """

    __tablename__ = "platform_mrr_snapshots"
    __table_args__ = (
        UniqueConstraint("period", "provenance", "currency", name="uq_platform_mrr_snapshot"),
        CheckConstraint("closing_mrr_minor >= 0", name="ck_platform_mrr_closing_nonnegative"),
        Index("ix_platform_mrr_snapshots_period", "period"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    provenance: Mapped[str] = mapped_column(String(16), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    opening_mrr_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    new_mrr_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    reactivation_mrr_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    expansion_mrr_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    contraction_mrr_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    churn_mrr_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    closing_mrr_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    arr_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    active_subscriptions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reactivation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expansion_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    contraction_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    churn_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    by_plan: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    basis: Mapped[str] = mapped_column(String(64), nullable=False)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class PlatformAICreditSnapshot(Base):
    """Monthly aggregate of AI credit consumption per provenance (no company rows)."""

    __tablename__ = "platform_ai_credit_snapshots"
    __table_args__ = (
        UniqueConstraint("period", "provenance", name="uq_platform_ai_credit_snapshot"),
        CheckConstraint("credits_used >= 0", name="ck_platform_ai_snapshot_used_nonnegative"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    period: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
    provenance: Mapped[str] = mapped_column(String(16), nullable=False)
    companies_with_balance: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    credits_used: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    included_allowance_observed: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class PlatformHealthProbe(Base):
    """One real measurement of one component. Unmeasured components have no row."""

    __tablename__ = "platform_health_probes"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ok', 'degraded', 'down')", name="ck_platform_health_probe_status",
        ),
        Index("ix_platform_health_probes_component_time", "component", "probed_at"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    component: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    probed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True,
    )


class PlatformIncident(Base):
    """Incident derived from consecutive failed probes of one component."""

    __tablename__ = "platform_incidents"
    __table_args__ = (
        CheckConstraint("severity IN ('minor', 'major')", name="ck_platform_incident_severity"),
        CheckConstraint("status IN ('open', 'resolved')", name="ck_platform_incident_status"),
        Index("ix_platform_incidents_component_status", "component", "status"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    component: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    last_failure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_probes: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    consecutive_ok: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    derived_from: Mapped[str] = mapped_column(String(32), nullable=False, default="failed_probes")
