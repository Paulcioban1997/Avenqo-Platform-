"""Explicit per-company opt-in for background scheduler jobs (no business data)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base

COMMERCE_RECONCILIATION_JOB = "commerce_reconciliation"


class CompanySchedulerOptIn(Base):
    """One row = one company explicitly enabled for one scheduler job.

    FORCE RLS like every tenant table. The application role can only read the row of the bound
    company: opt-ins are written by an operator with the owner role, never by tenant code.
    """

    __tablename__ = "company_scheduler_opt_ins"

    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        primary_key=True,
    )
    job: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
