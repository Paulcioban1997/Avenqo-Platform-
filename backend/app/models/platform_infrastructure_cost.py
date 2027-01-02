"""Append-only infrastructure cost entries typed by a platform finance operator.

PMC's own hosting/provider costs are not tenant data, so the table has no
company_id. Entries are never inferred or estimated by the platform.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, String, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base


class PlatformInfrastructureCost(Base):
    __tablename__ = "platform_infrastructure_costs"
    __table_args__ = (
        CheckConstraint("amount_minor >= 0", name="ck_platform_infra_cost_amount_nonnegative"),
        Index("ux_platform_infra_cost_import_key", "import_key", unique=True),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    period: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(80), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str | None] = mapped_column(String(240), nullable=True)
    # Nullable for historical manual finance entries; no destructive backfill.
    product_center: Mapped[str | None] = mapped_column(String(32), nullable=True)
    invoice_reference: Mapped[str | None] = mapped_column(String(80), nullable=True)
    invoice_line_reference: Mapped[str | None] = mapped_column(String(80), nullable=True)
    cost_basis: Mapped[str | None] = mapped_column(String(32), nullable=True)
    import_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    import_payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recorded_by: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

