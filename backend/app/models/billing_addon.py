"""Paid add-on quantities. Rights are granted only after payment confirmation."""

from __future__ import annotations

from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin


class BillingAddon(TimestampMixin, Base):
    __tablename__ = "billing_addons"
    __table_args__ = (
        UniqueConstraint("company_id", "addon_code", name="uq_billing_addon_company_code"),
        CheckConstraint("quantity >= 0", name="ck_billing_addon_quantity_nonnegative"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    addon_code: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    billing_interval: Mapped[str] = mapped_column(String(16), nullable=False, default="month")
