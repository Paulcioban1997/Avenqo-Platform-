from __future__ import annotations

from typing import TYPE_CHECKING

from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, Enum as SAEnum, Float, Integer, JSON, String, Text, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base, CompanyStatus, TimestampMixin


if TYPE_CHECKING:
    from backend.app.models.ai_job import AIJob
    from backend.app.models.company_contract import CompanyContract
    from backend.app.models.company_legal_profile import CompanyLegalProfile
    from backend.app.models.company_locale_profile import CompanyLocaleProfile
    from backend.app.models.company_module import CompanyModule
    from backend.app.models.company_onboarding import CompanyOnboarding
    from backend.app.models.dataset import Dataset
    from backend.app.models.model_registry import ModelRegistry
    from backend.app.models.prediction import Prediction
    from backend.app.models.training_job import TrainingJob
    from backend.app.models.user import User


class Company(TimestampMixin, Base):
    """Représente l'entreprise locataire propriétaire de ses ressources."""

    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint(
            "latitude IS NULL OR latitude BETWEEN -90 AND 90",
            name="ck_company_latitude",
        ),
        CheckConstraint(
            "longitude IS NULL OR longitude BETWEEN -180 AND 180",
            name="ck_company_longitude",
        ),
        CheckConstraint(
            "ai_analysis_mode IN ('classic', 'on_demand', 'proactive')",
            name="ck_company_ai_analysis_mode",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    billing_email: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    geocoding_source: Mapped[str | None] = mapped_column(String(80), nullable=True)
    location_precision: Mapped[str | None] = mapped_column(String(40), nullable=True)
    timezone: Mapped[str] = mapped_column(String(100), nullable=False)
    business_hours: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    industry: Mapped[str] = mapped_column(String(120), nullable=False)
    # Canonical primary sector code (shared/company_sectors.py): SaaS metadata
    # readable by the platform role; `industry` keeps the declared wording.
    sector_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Nested under sector_code. Null means the company has not chosen a subsector.
    subsector_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # Phase 8 worldwide organizational & economic activity classification metadata (nullable additive)
    headcount_bracket: Mapped[str | None] = mapped_column(String(32), nullable=True)
    exact_headcount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    site_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    org_geography: Mapped[str | None] = mapped_column(String(32), nullable=True)
    primary_activity_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    primary_classification_system: Mapped[str | None] = mapped_column(String(32), nullable=True)
    secondary_activity_codes_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    business_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_mode: Mapped[str | None] = mapped_column(String(24), nullable=True)
    # classic: no automatic connector analysis. on_demand: owner-triggered only.
    # proactive: scheduler may evaluate due connector datasets.
    ai_analysis_mode: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="classic",
        server_default=text("'classic'"),
    )
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    public_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    platform_globe_visible: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    region: Mapped[str] = mapped_column(String(100), nullable=False, default="North America")
    company_size: Mapped[str] = mapped_column(String(50), nullable=False, default="1-10")
    preferred_language: Mapped[str] = mapped_column(String(10), nullable=False, default="fr")
    # Devise ISO-4217 de règlement (factures, Stripe). Ne jamais la remplacer
    # par une conversion d'affichage.
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    # Devise de rapport choisie par l'entreprise. N'affecte pas les montants stockés.
    display_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    subscription_plan: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[CompanyStatus] = mapped_column(
        SAEnum(CompanyStatus, name="company_status"),
        default=CompanyStatus.ACTIVE,
        nullable=False,
    )

    users: Mapped[list["User"]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )
    datasets: Mapped[list["Dataset"]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )
    company_modules: Mapped[list["CompanyModule"]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )
    ai_jobs: Mapped[list["AIJob"]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )
    training_jobs: Mapped[list["TrainingJob"]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )
    model_registries: Mapped[list["ModelRegistry"]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )
    predictions: Mapped[list["Prediction"]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )
    onboarding: Mapped["CompanyOnboarding | None"] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
        uselist=False,
    )
    locale_profile: Mapped["CompanyLocaleProfile | None"] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
        uselist=False,
    )
    contracts: Mapped[list["CompanyContract"]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )
    legal_profile: Mapped["CompanyLegalProfile | None"] = relationship(
        "CompanyLegalProfile",
        back_populates="company",
        cascade="all, delete-orphan",
        uselist=False,
    )
