"""Suivi de l'usage IA par tenant, indépendant du fournisseur LLM.

Chaque ligne agrège l'usage d'un tenant pour une période de facturation
(mensuelle, ex. "2025-06") et un plan d'abonnement donné. Les compteurs sont
incrémentés après chaque appel IA réussi (message envoyé/streamé, tokens LLM
consommés, outils exécutés, prédictions générées) et jamais avant, afin de ne
refléter que l'usage réellement effectué.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base, TimestampMixin


if TYPE_CHECKING:
    from backend.app.models.company import Company


class TenantAIUsage(Base, TimestampMixin):
    """Compteurs d'usage IA Avenqo pour un tenant et une période donnée."""

    __tablename__ = "tenant_ai_usage"
    __table_args__ = (
        UniqueConstraint("company_id", "billing_period", name="uq_tenant_ai_usage_company_period"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    billing_period: Mapped[str] = mapped_column(String(7), nullable=False)  # "YYYY-MM"
    subscription_plan: Mapped[str] = mapped_column(String(100), nullable=False)

    ai_requests_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    llm_tokens_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tool_calls_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    predictive_requests_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    company: Mapped["Company"] = relationship()


class TenantAICreditBalance(Base, TimestampMixin):
    """Allocation incluse et crédits achetés persistants d'un tenant."""

    __tablename__ = "tenant_ai_credit_balances"
    __table_args__ = (
        CheckConstraint("monthly_used >= 0", name="ck_ai_credit_monthly_used_nonnegative"),
        CheckConstraint("purchased_balance >= 0", name="ck_ai_credit_purchased_nonnegative"),
        CheckConstraint("included_reserved >= 0", name="ck_ai_credit_included_reserved_nonnegative"),
        CheckConstraint("purchased_reserved >= 0", name="ck_ai_credit_purchased_reserved_nonnegative"),
        CheckConstraint("purchased_reserved <= purchased_balance", name="ck_ai_credit_purchased_reserved_available"),
    )

    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        primary_key=True,
    )
    monthly_period: Mapped[str] = mapped_column(String(7), nullable=False)
    monthly_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    purchased_balance: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    included_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    purchased_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    company: Mapped["Company"] = relationship()


class TenantAICreditReservation(Base):
    """Réservation atomique de crédits pour une requête IA tenant-scopée."""

    __tablename__ = "tenant_ai_credit_reservations"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "avenqo_request_id",
            name="uq_ai_credit_reservation_company_request",
        ),
        CheckConstraint("estimated_credits > 0", name="ck_ai_credit_reservation_estimate_positive"),
        CheckConstraint("reserved_included >= 0", name="ck_ai_credit_reservation_included_nonnegative"),
        CheckConstraint("reserved_purchased >= 0", name="ck_ai_credit_reservation_purchased_nonnegative"),
        CheckConstraint("actual_credits >= 0", name="ck_ai_credit_reservation_actual_nonnegative"),
        CheckConstraint("settled_included >= 0", name="ck_ai_credit_reservation_settled_included_nonnegative"),
        CheckConstraint("settled_purchased >= 0", name="ck_ai_credit_reservation_settled_purchased_nonnegative"),
        CheckConstraint("unfunded_credits >= 0", name="ck_ai_credit_reservation_unfunded_nonnegative"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    avenqo_request_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    billing_period: Mapped[str] = mapped_column(String(7), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="reserved")
    estimated_credits: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_included: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reserved_purchased: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    actual_credits: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    settled_included: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    settled_purchased: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unfunded_credits: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    purchase_allocations: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    company: Mapped["Company"] = relationship()


class TenantAICreditInternalLimit(Base, TimestampMixin):
    """Owner-defined credit cap for one employee or department, inside company rights."""

    __tablename__ = "tenant_ai_credit_internal_limits"
    __table_args__ = (
        UniqueConstraint("company_id", "scope_type", "scope_key", name="uq_ai_credit_internal_limit_scope"),
        CheckConstraint("monthly_cap >= 0", name="ck_ai_credit_internal_limit_nonnegative"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_key: Mapped[str] = mapped_column(String(100), nullable=False)
    monthly_cap: Mapped[int] = mapped_column(Integer, nullable=False)

    company: Mapped["Company"] = relationship()


class TenantAICreditAlertSettings(Base, TimestampMixin):
    """Company-configurable consumption alert thresholds, inside 0-100."""

    __tablename__ = "tenant_ai_credit_alert_settings"

    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        primary_key=True,
    )
    thresholds: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=lambda: [50, 75, 90, 100])

    company: Mapped["Company"] = relationship()


class TenantAICreditLedgerEntry(Base):
    """Mouvement immuable du portefeuille IA d'un tenant."""

    __tablename__ = "tenant_ai_credit_ledger"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    reference_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    billing_period: Mapped[str] = mapped_column(String(7), nullable=False)
    included_delta: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    purchased_delta: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    included_reserved_delta: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    purchased_reserved_delta: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    monthly_used_after: Mapped[int] = mapped_column(Integer, nullable=False)
    purchased_balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    included_reserved_after: Mapped[int] = mapped_column(Integer, nullable=False)
    purchased_reserved_after: Mapped[int] = mapped_column(Integer, nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    company: Mapped["Company"] = relationship()


class TenantAIProviderAttempt(Base):
    """Immutable provider-cost snapshot for one tenant-scoped LLM attempt."""

    __tablename__ = "tenant_ai_provider_attempts"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "avenqo_request_id",
            "attempt_number",
            name="uq_ai_provider_attempt_company_request_number",
        ),
        CheckConstraint("attempt_number > 0", name="ck_ai_provider_attempt_number_positive"),
        CheckConstraint("provider_cost_usd >= 0", name="ck_ai_provider_attempt_cost_nonnegative"),
        CheckConstraint("avenqo_credits >= 0", name="ck_ai_provider_attempt_credits_nonnegative"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    avenqo_request_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    provider_request_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True, index=True)
    conversation_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True, index=True)
    agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    module_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    operation: Mapped[str] = mapped_column(String(50), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(255), nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    failure_category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cached_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text_input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cached_text_input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reasoning_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cached_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    audio_input_units: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=0)
    cached_audio_input_units: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=0)
    audio_output_units: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=0)
    audio_input_seconds: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    request_status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    fallback_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    provider_cost_usd: Mapped[Decimal] = mapped_column(Numeric(20, 12), nullable=False)
    input_cost_per_million_usd: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    cached_input_cost_per_million_usd: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    output_cost_per_million_usd: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    cached_output_cost_per_million_usd: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=0)
    reasoning_cost_per_million_usd: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=0)
    audio_input_cost_per_million_usd: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=0)
    cached_audio_input_cost_per_million_usd: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=0)
    audio_output_cost_per_million_usd: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=0)
    audio_input_cost_per_second_usd: Mapped[Decimal] = mapped_column(Numeric(20, 12), nullable=False, default=0)
    tool_call_cost_usd: Mapped[Decimal] = mapped_column(Numeric(20, 12), nullable=False)
    pricing_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    pricing_source: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pricing_effective_from: Mapped[str | None] = mapped_column(String(32), nullable=True)
    avenqo_credits: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avenqo_credits_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avenqo_credits_charged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avenqo_credits_released: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    company: Mapped["Company"] = relationship()
