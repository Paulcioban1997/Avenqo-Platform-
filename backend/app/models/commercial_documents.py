"""Phase 5B & 5B.1 tenant-scoped models: White-Label Commercial Receipts & Universal Document Vault.

SECURITY & ACCOUNTING INVARIANTS:
- Every table is strictly isolated by company_id with forced PostgreSQL RLS.
- Payment records store ONLY masked card_last4 (NEVER full PAN, CVV, PIN, or track data).
- UniqueConstraint(company_id, source_provider, external_sale_id) guarantees atomic idempotency.
- Company identity snapshot is frozen on issuance so later logo/address edits never rewrite history.
- CompanyVaultDocument serves as the single canonical reference across all modules (no duplicate storage).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin


class CommercialSale(TimestampMixin, Base):
    """Canonical white-label commercial sale record."""

    __tablename__ = "commercial_sales"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "source_provider",
            "external_sale_id",
            name="uq_commercial_sales_company_source_ext",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    external_sale_id: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    invoice_number: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    source_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="realtime")  # realtime | historical | demo
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="pos")  # pos | ecommerce | invoice
    establishment_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    cashier_register: Mapped[str | None] = mapped_column(String(80), nullable=True)
    customer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    customer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    shipping_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tax_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tip_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    refunded_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="paid")  # paid | partially_paid | partially_refunded | refunded | voided
    sector_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    items_json: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    taxes_json: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    company_identity_snapshot_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    template_version: Mapped[str] = mapped_column(String(16), nullable=False, default="wl_v1")
    original_document_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    accounting_transaction_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    accounting_invoice_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class CommercialSalePayment(TimestampMixin, Base):
    """Individual payment leg attached to a CommercialSale (supports split & partial payments)."""

    __tablename__ = "commercial_sale_payments"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sale_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("commercial_sales.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    method: Mapped[str] = mapped_column(String(48), nullable=False)  # interac | cash | card | gift_card | transfer | other
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    # Strictly separates approved, received, refunded, and confirmed bank settlement
    payment_status: Mapped[str] = mapped_column(String(32), nullable=False, default="received")
    card_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    card_brand: Mapped[str | None] = mapped_column(String(32), nullable=True)
    auth_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    terminal_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    receipt_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CompanyVaultDocument(TimestampMixin, Base):
    """Phase 5B.1: Single canonical document reference for Documents & Stockage across all modules."""

    __tablename__ = "company_vault_documents"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_module: Mapped[str] = mapped_column(String(48), nullable=False, index=True)  # receipts | accounting | retail | crm | hr | contracts | ocr | transport | manual
    category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)  # invoice | receipt | payment_slip | contract | bol_pod | tax | hr | general
    document_kind: Mapped[str | None] = mapped_column(String(48), nullable=True)  # invoice_client | invoice_merchant | payment_slip_client | payment_slip_merchant | original | upload
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False, default="application/pdf")
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_backend: Mapped[str] = mapped_column(String(24), nullable=False, default="local_volume")  # s3 | local_volume
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_document_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("company_vault_documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    linked_sale_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("commercial_sales.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    linked_payment_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("commercial_sale_payments.id", ondelete="SET NULL"),
        nullable=True,
    )
    linked_entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    linked_entity_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_original: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    visibility_roles_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    uploaded_by_user_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Phase 9: Soft-delete trash & restore support
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deleted_by_user_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
