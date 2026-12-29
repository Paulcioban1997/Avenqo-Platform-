"""SaaS-only account classification and immutable platform audit events."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base


class PlatformCompanyClassification(Base):
    __tablename__ = "platform_company_classifications"
    __table_args__ = (
        CheckConstraint(
            "classification IN ('commercial', 'test', 'demo', 'internal', 'to_verify')",
            name="ck_platform_company_classification",
        ),
    )

    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        primary_key=True,
    )
    classification: Mapped[str] = mapped_column(String(20), nullable=False, default="to_verify")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class PlatformCompanyClassificationEvent(Base):
    __tablename__ = "platform_company_classification_events"
    __table_args__ = (
        CheckConstraint(
            "previous_classification IN ('commercial', 'test', 'demo', 'internal', 'to_verify')",
            name="ck_platform_classification_event_previous",
        ),
        CheckConstraint(
            "classification IN ('commercial', 'test', 'demo', 'internal', 'to_verify')",
            name="ck_platform_classification_event_current",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    previous_classification: Mapped[str] = mapped_column(String(20), nullable=False)
    classification: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
