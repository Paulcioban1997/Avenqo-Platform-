from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base


class PlatformNotification(Base):
    __tablename__ = "platform_notifications"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    event_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    company_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="commercial", server_default="commercial", index=True)
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="info", server_default="info")
    environment_mode: Mapped[str] = mapped_column(String(12), nullable=False, default="test", server_default="test", index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    read_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    email_delivery_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", server_default="pending")
    email_provider_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    email_delivery_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    email_last_error: Mapped[str | None] = mapped_column(String(240), nullable=True)
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    safe_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
