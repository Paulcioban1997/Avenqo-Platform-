from __future__ import annotations

from typing import TYPE_CHECKING

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base, TimestampMixin, UserRole


if TYPE_CHECKING:
    from backend.app.models.account_token import AccountToken
    from backend.app.models.auth_session import AuthSession
    from backend.app.models.company import Company


class User(TimestampMixin, Base):
    """Représente un compte utilisateur appartenant à une entreprise."""

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    job_title: Mapped[str] = mapped_column(String(120), nullable=False, default="Owner")
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mfa_secret_encrypted: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mfa_recovery_hashes: Mapped[str | None] = mapped_column(Text, nullable=True)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Last accepted TOTP counter. A code for this counter or an older one is a replay.
    mfa_last_totp_counter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, name="user_role"),
        nullable=False,
        default=UserRole.USER,
    )
    permission_grants: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Indépendant du rôle tenant (owner/admin/...) : jamais activé automatiquement,
    # doit être positionné explicitement (ex. script d'exploitation Avenqo).
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Rôle plateforme audité à moindre privilège :
    # PLATFORM_SUPER_ADMIN, PLATFORM_FINANCE, PLATFORM_SUPPORT_READONLY, PLATFORM_SECURITY_AUDITOR
    platform_role: Mapped[str | None] = mapped_column(String(64), nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Per-user UI prefs (theme_id, favorites). Not tenant business data.
    ui_preferences: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Phase 8.2: 18+ default access policy & minor entrepreneur safeguards
    age_eligibility_status: Mapped[str] = mapped_column(String(40), nullable=False, default="adult_18_plus")
    is_minor_restricted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    minor_ai_blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    age_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Phase 9: Force personal password setup on first login from invitation
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    company: Mapped["Company"] = relationship(back_populates="users")
    auth_sessions: Mapped[list["AuthSession"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    account_tokens: Mapped[list["AccountToken"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
