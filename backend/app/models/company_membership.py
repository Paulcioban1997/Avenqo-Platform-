from __future__ import annotations

from typing import TYPE_CHECKING

from uuid import UUID, uuid4

from sqlalchemy import Boolean, Enum as SAEnum, ForeignKey, Text, UniqueConstraint, false
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base, TimestampMixin, UserRole


if TYPE_CHECKING:
    from backend.app.models.company import Company
    from backend.app.models.user import User


class CompanyMembership(TimestampMixin, Base):
    """Associe un utilisateur aux entreprises auxquelles il a accès légitimement."""

    __tablename__ = "company_memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id", name="uq_user_company_membership"),
    )

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="user_role"),
        nullable=False,
        default=UserRole.USER,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # The active User grant is only a compatibility projection of this tenant.
    # False means an older affiliation whose individualized rights were never verified.
    permission_grants: Mapped[str | None] = mapped_column(Text, nullable=True)
    permission_scope_initialized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    # Explicit CPA membership cannot be used by ordinary workspace sessions.
    is_external_accountant: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    reports_to_user_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    user: Mapped["User"] = relationship(foreign_keys=[user_id])
    company: Mapped["Company"] = relationship(foreign_keys=[company_id])

