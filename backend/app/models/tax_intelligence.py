"""SQLAlchemy models for AVENQO Tax Intelligence (establishments, preparations, audit events).

All three tables are tenant-scoped (`company_id` NOT NULL, indexed, FK to `companies.id`)
and protected by PostgreSQL FORCE ROW LEVEL SECURITY (`avenqo_tenant_id()`).
Sensitive tax identifiers (BN, NEQ, SIN/NAS) are stored encrypted via Fernet in
`*_encrypted` columns and never exposed unmasked in audit logs or summary responses.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin


class TaxEstablishment(TimestampMixin, Base):
    """Établissement fiscal / juridiction déclarante d'une entreprise locataire."""

    __tablename__ = "tax_establishments"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    label: Mapped[str] = mapped_column(String(180), nullable=False)
    country_code: Mapped[str] = mapped_column(String(8), nullable=False, default="CA")
    subdivision_code: Mapped[str | None] = mapped_column(String(24), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Identifiants fiscaux chiffrés (Fernet / MultiFernet)
    business_number_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    provincial_id_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)

    gst_hst_registered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    qst_registered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    employer_account_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fiscal_year_end_month: Mapped[int] = mapped_column(Integer, nullable=False, default=12)
    fiscal_year_end_day: Mapped[int] = mapped_column(Integer, nullable=False, default=31)
    legal_form: Mapped[str] = mapped_column(String(80), nullable=False, default="Corporation")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class TaxPreparation(TimestampMixin, Base):
    """Dossier fiscal préparatoire versionné par juridiction, année fiscale et formulaire."""

    __tablename__ = "tax_preparations"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    establishment_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("tax_establishments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    country_code: Mapped[str] = mapped_column(String(8), nullable=False, default="CA")
    subdivision_code: Mapped[str | None] = mapped_column(String(24), nullable=True)
    authority: Mapped[str] = mapped_column(String(64), nullable=False, default="CRA")
    form_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    form_category: Mapped[str] = mapped_column(String(32), nullable=False, default="federal")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_preparation_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("tax_preparations.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft_generated", index=True)
    rule_version: Mapped[str] = mapped_column(String(48), nullable=False, default="CA-QC-2026.1")
    currency_code: Mapped[str] = mapped_column(String(8), nullable=False, default="CAD")
    source_hash: Mapped[str] = mapped_column(String(128), nullable=False, default="")

    # Résumé public (sans NAS/BN en clair) + charge complète chiffrée au repos
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    payload_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    missing_fields_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    anomalies_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    reconciliation_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    justifications_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)

    approved_by_user_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaxAuditEvent(Base):
    """Journal d'audit immuable des préparations, validations, amendements et exports fiscaux."""

    __tablename__ = "tax_audit_events"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    preparation_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("tax_preparations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    rule_version: Mapped[str] = mapped_column(String(48), nullable=False, default="")
    # Jamais de NAS, NIF ou clé secrète en clair dans safe_metadata
    safe_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
