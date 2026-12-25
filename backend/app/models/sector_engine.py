"""Phase 5 tenant-scoped models: Universal Adaptive Business Engine, Transport ELD/Dispatch & Pharmacy Prototype."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base, TimestampMixin


class CompanySectorConfiguration(TimestampMixin, Base):
    """Per-company versioned adaptive sector configuration."""

    __tablename__ = "company_sector_configurations"
    __table_args__ = (
        UniqueConstraint("company_id", "sector_code", name="uq_company_sector_cfg_company_sector"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    sector_code: Mapped[str] = mapped_column(String(64), nullable=False)
    subsector_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    engine_version: Mapped[str] = mapped_column(String(16), nullable=False, default="v1")
    enabled_features_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    kpi_keys_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    procedures_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    ai_context_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class CompanyOrgPosition(TimestampMixin, Base):
    """Customizable department, site, job title & scoped permissions.

    NOTE: Job titles NEVER automatically escalate User.role or effective_permissions.
    """

    __tablename__ = "company_org_positions"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    site_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reports_to_position_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("company_org_positions.id", ondelete="SET NULL"), nullable=True)
    missions_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    scoped_permissions_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    assigned_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TransportEldSnapshot(TimestampMixin, Base):
    """Canonical read-only HOS/ELD snapshot imported from an authorized provider (never alters official ELD logs)."""

    __tablename__ = "transport_eld_snapshots"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    driver_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    driver_name: Mapped[str] = mapped_column(String(160), nullable=False)
    vehicle_code: Mapped[str] = mapped_column(String(64), nullable=False)
    duty_status: Mapped[str] = mapped_column(String(16), nullable=False, default="OFF")  # OFF | SB | D | ON
    driving_remaining_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    on_duty_remaining_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    break_remaining_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cycle_remaining_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rest_period_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    regulatory_regime: Mapped[str] = mapped_column(String(64), nullable=False, default="CA_SOUTH_70H_7D")
    source_provider: Mapped[str] = mapped_column(String(64), nullable=False, default="manual_snapshot")
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    daily_history_json: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)


class TransportDispatch(TimestampMixin, Base):
    """Fleet dispatch mission — final assignment decision always belongs to a human dispatcher."""

    __tablename__ = "transport_dispatches"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    reference: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    driver_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    driver_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    vehicle_code: Mapped[str] = mapped_column(String(64), nullable=False)
    trailer_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    origin_city: Mapped[str] = mapped_column(String(120), nullable=False)
    origin_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    origin_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    destination_city: Mapped[str] = mapped_column(String(120), nullable=False)
    destination_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    destination_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="planned")
    eta_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class TransportDocument(TimestampMixin, Base):
    """BOL / POD transport documents linked to OCR and accounting reconciliation."""

    __tablename__ = "transport_documents"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    dispatch_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("transport_dispatches.id", ondelete="CASCADE"), nullable=False, index=True)
    doc_type: Mapped[str] = mapped_column(String(16), nullable=False)  # BOL | POD
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    signed_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ocr_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    ocr_extracted_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    accounting_reconciled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    accounting_entry_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)


class PharmacyInventoryItem(TimestampMixin, Base):
    """SYNTHETIC PROTOTYPE inventory item — requires human validation before any stock adjustment."""

    __tablename__ = "pharmacy_inventory_items"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    lot_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    on_hand_units: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    proposed_vision_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vision_count_status: Mapped[str] = mapped_column(String(32), nullable=False, default="none")  # none | pending_human_review | confirmed
    is_synthetic_prototype: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_confirmed_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class PharmacyPrepTask(TimestampMixin, Base):
    """SYNTHETIC PROTOTYPE administrative prescription preparation queue.

    No diagnosis, drug selection, dosage calculation, or automatic dispensing authorization.
    """

    __tablename__ = "pharmacy_prep_tasks"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    reference: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    workflow_stage: Mapped[str] = mapped_column(String(48), nullable=False, default="received")  # received | tech_prep | pharmacist_review_required | ready_for_pickup
    notes_admin: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_synthetic_prototype: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    reviewed_by_pharmacist_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CompanyEnterpriseConfiguration(TimestampMixin, Base):
    """Phase 5A: Versioned, per-company organizational configuration (distinct from industry sector).

    NEVER stores a manual team size override — seat quotas always derive from BillingAccount/PlanLimitsService.
    NEVER auto-grants sensitive RBAC privileges without explicit owner approval.
    """

    __tablename__ = "company_enterprise_configurations"
    __table_args__ = (
        UniqueConstraint("company_id", name="uq_company_enterprise_cfg_company"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    sector_code: Mapped[str] = mapped_column(String(64), nullable=False)
    template_id: Mapped[str] = mapped_column(String(80), nullable=False)
    template_version: Mapped[str] = mapped_column(String(16), nullable=False, default="v1")
    config_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    org_structure: Mapped[str] = mapped_column(String(48), nullable=False, default="hierarchical_departments")
    departments_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    divisions_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    sites_json: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    site_organization: Mapped[str] = mapped_column(String(32), nullable=False, default="single_site")
    work_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="hybrid_mobile")
    approval_workflows_json: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    business_processes_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    deferred_setup: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    customizations_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class CompanyEnterpriseConfigAudit(TimestampMixin, Base):
    """Immutable audit log of every enterprise configuration change."""

    __tablename__ = "company_enterprise_config_audits"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    config_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("company_enterprise_configurations.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)  # created | updated | template_applied
    changes_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class CompanyWorkspaceConfig(TimestampMixin, Base):
    """Phase 8: Versioned AI-recommended or manual workspace configuration snapshot.

    AI proposals stay in status='draft' until explicitly approved by an owner/admin.
    Sensitive permissions are NEVER granted directly by AI.
    """

    __tablename__ = "company_workspace_configs"
    __table_args__ = (
        UniqueConstraint("company_id", "version", name="uq_company_workspace_configs_company_version"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    economic_activity_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    classification_system: Mapped[str | None] = mapped_column(String(32), nullable=True)
    secondary_activity_codes_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    headcount_bracket: Mapped[str | None] = mapped_column(String(32), nullable=True)
    exact_headcount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    site_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    org_geography: Mapped[str | None] = mapped_column(String(32), nullable=True)
    departments_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    roles_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    recommended_modules_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    recommended_kpis_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    recommended_tasks_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    recommended_connectors_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    ai_justifications_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    missing_capabilities_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ai_model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    approved_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
