"""SQLAlchemy models for Master ERP modules (Procurement, Projects, Manufacturing) and Autonomous ERP governance."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID as PyUUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin

_JSON = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- Procurement


class ErpSupplier(Base, TimestampMixin):
    __tablename__ = "erp_suppliers"
    __table_args__ = (UniqueConstraint("company_id", "code", name="uq_erp_suppliers_company_code"),)

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(140), nullable=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(60), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CAD")
    payment_terms_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ErpPurchaseOrder(Base, TimestampMixin):
    __tablename__ = "erp_purchase_orders"
    __table_args__ = (UniqueConstraint("company_id", "po_number", name="uq_erp_po_company_number"),)

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    supplier_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("erp_suppliers.id", ondelete="RESTRICT"), nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CAD")
    subtotal_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tax_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    approved_by_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class ErpPurchaseOrderLine(Base):
    __tablename__ = "erp_purchase_order_lines"

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    purchase_order_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("erp_purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(240), nullable=False)
    quantity_ordered: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_received: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    unit_cost_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)


class ErpGoodsReceipt(Base):
    __tablename__ = "erp_goods_receipts"
    __table_args__ = (UniqueConstraint("company_id", "idempotency_key", name="uq_erp_gr_company_idem"),)

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    purchase_order_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("erp_purchase_orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    receipt_number: Mapped[str] = mapped_column(String(60), nullable=False)
    received_by_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    warehouse_location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    accounting_entry_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)


# --------------------------------------------------------------------------- Projects


class ErpProject(Base, TimestampMixin):
    __tablename__ = "erp_projects"
    __table_args__ = (UniqueConstraint("company_id", "code", name="uq_erp_projects_company_code"),)

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    crm_client_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    manager_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="planning")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CAD")
    budget_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    actual_cost_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    target_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class ErpProjectTask(Base, TimestampMixin):
    __tablename__ = "erp_project_tasks"

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("erp_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="todo")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    assignee_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    estimated_hours: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("0"))
    logged_hours: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("0"))
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    position_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ErpProjectTimeEntry(Base):
    __tablename__ = "erp_project_time_entries"

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("erp_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("erp_project_tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    hours: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    billable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    hourly_rate_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="CAD")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


# --------------------------------------------------------------------------- Manufacturing


class ErpBom(Base, TimestampMixin):
    __tablename__ = "erp_boms"
    __table_args__ = (UniqueConstraint("company_id", "code", "version", name="uq_erp_boms_company_code_ver"),)

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    product_name: Mapped[str] = mapped_column(String(180), nullable=False)
    sku: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    yield_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("1"))
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default="unit")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ErpBomComponent(Base):
    __tablename__ = "erp_bom_components"

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    bom_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("erp_boms.id", ondelete="CASCADE"), nullable=False, index=True)
    component_sku: Mapped[str] = mapped_column(String(80), nullable=False)
    component_name: Mapped[str] = mapped_column(String(180), nullable=False)
    quantity_required: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default="unit")
    unit_cost_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


class ErpWorkOrder(Base, TimestampMixin):
    __tablename__ = "erp_work_orders"
    __table_args__ = (UniqueConstraint("company_id", "wo_number", name="uq_erp_wo_company_number"),)

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    wo_number: Mapped[str] = mapped_column(String(60), nullable=False)
    bom_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("erp_boms.id", ondelete="RESTRICT"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="planned")
    quantity_planned: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_produced: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    quantity_scrapped: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=Decimal("0"))
    scheduled_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    scheduled_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ErpQualityCheck(Base):
    __tablename__ = "erp_quality_checks"

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    work_order_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("erp_work_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    checkpoint_name: Mapped[str] = mapped_column(String(180), nullable=False)
    result: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    measured_value: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    inspector_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    inspected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


# --------------------------------------------------------------------------- Autonomous ERP Governance


class ErpAgentPolicy(Base):
    __tablename__ = "erp_agent_policies"
    __table_args__ = (UniqueConstraint("company_id", "agent_slug", name="uq_erp_agent_policy_company_slug"),)

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_slug: Mapped[str] = mapped_column(String(80), nullable=False)
    execution_level: Mapped[str] = mapped_column(String(32), nullable=False, default="recommendation")
    allowlisted_tools: Mapped[list[str] | None] = mapped_column(_JSON, nullable=True)
    max_credits_per_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    emergency_stopped: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class ErpAgentApproval(Base):
    __tablename__ = "erp_agent_approvals"
    __table_args__ = (UniqueConstraint("company_id", "idempotency_key", name="uq_erp_agent_approval_idem"),)

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_slug: Mapped[str] = mapped_column(String(80), nullable=False)
    requested_by_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    operation_name: Mapped[str] = mapped_column(String(120), nullable=False)
    module_code: Mapped[str] = mapped_column(String(60), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(_JSON, nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_by_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_result_json: Mapped[dict[str, Any] | None] = mapped_column(_JSON, nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ErpAgentAuditLog(Base):
    __tablename__ = "erp_agent_audit_logs"

    id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[PyUUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    actor_user_id: Mapped[PyUUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    execution_level: Mapped[str | None] = mapped_column(String(32), nullable=True)
    tool_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    credits_charged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    safe_metadata: Mapped[dict[str, Any] | None] = mapped_column(_JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
