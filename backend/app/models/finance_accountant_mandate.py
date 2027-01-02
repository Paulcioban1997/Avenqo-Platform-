"""Staged accountant mandate persistence. No membership privileges are changed."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin


class FinanceAccountantMandate(TimestampMixin, Base):
    __tablename__ = "finance_accountant_mandates"
    __table_args__ = (
        ForeignKeyConstraint(["user_id", "company_id"], ["company_memberships.user_id", "company_memberships.company_id"], ondelete="CASCADE"),
        UniqueConstraint("company_id", "request_key", name="uq_cpa_mandate_request"),
        CheckConstraint("expires_at > starts_at", name="ck_cpa_mandate_dates"),
        CheckConstraint("owner_id <> user_id", name="ck_cpa_mandate_distinct_actor"),
        CheckConstraint("accepted_at IS NULL OR (accepted_at >= starts_at AND accepted_at < expires_at)", name="ck_cpa_mandate_acceptance"),
        CheckConstraint("(revoked_at IS NULL AND revoked_by IS NULL) OR (revoked_at IS NOT NULL AND revoked_by IS NOT NULL)", name="ck_cpa_mandate_revocation_actor"),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    owner_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    request_key: Mapped[str] = mapped_column(String(128), nullable=False)
    permissions_json: Mapped[str] = mapped_column(Text, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)


class FinanceCPAEvent(Base):
    """Metadata-only audit record; independent of mandate membership deletion."""
    __tablename__ = "finance_cpa_events"
    __table_args__ = (CheckConstraint("action IN ('issued','accepted','revoked','report_read','periods_read')", name="ck_cpa_event_action"),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    mandate_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    actor_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    period_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
