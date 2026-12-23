"""Service for persistent, versioned Adaptive Business Engine configuration & org positions.

STRICT SECURITY INVARIANT: Job titles & custom positions NEVER escalate User.role
or effective_permissions.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.company import Company
from backend.app.models.sector_engine import CompanyOrgPosition, CompanySectorConfiguration
from backend.app.models.user import User
from shared.adaptive_business_engine import (
    ENGINE_VERSION,
    get_sector_blueprint,
    list_all_sector_blueprints,
)


class AdaptiveBusinessEngineService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def catalog(self) -> dict[str, Any]:
        items = list_all_sector_blueprints()
        return {
            "engine_version": ENGINE_VERSION,
            "sectors_count": len(items),
            "sectors": items,
        }

    def get_company_config(self, company_id: UUID) -> dict[str, Any]:
        company = self._db.get(Company, company_id)
        if company is None:
            raise ValueError("Entreprise introuvable")
        sector_code = (company.sector_code or "custom").strip().lower()
        bp = get_sector_blueprint(sector_code)
        row = self._db.scalar(
            select(CompanySectorConfiguration).where(
                CompanySectorConfiguration.company_id == company_id,
                CompanySectorConfiguration.sector_code == sector_code,
            )
        )
        return {
            "company_id": str(company_id),
            "sector_code": sector_code,
            "subsector_code": row.subsector_code if row else company.subsector_code,
            "engine_version": row.engine_version if row else ENGINE_VERSION,
            "enabled_features": list(row.enabled_features_json) if row and row.enabled_features_json else list(bp.features),
            "kpis": list(row.kpi_keys_json) if row and row.kpi_keys_json else list(bp.kpis),
            "procedures": list(row.procedures_json) if row and row.procedures_json else [],
            "recommended_positions": list(bp.positions),
            "recommended_connectors": list(bp.connectors),
            "human_validations": list(bp.human_validations),
            "ai_context": (row.ai_context_notes if row and row.ai_context_notes else bp.ai_context),
            "maturity": bp.maturity,
        }

    def update_company_config(
        self,
        company_id: UUID,
        *,
        actor_user_id: UUID,
        enabled_features: list[str] | None = None,
        kpi_keys: list[str] | None = None,
        procedures: list[str] | None = None,
        ai_context_notes: str | None = None,
        subsector_code: str | None = None,
    ) -> dict[str, Any]:
        company = self._db.get(Company, company_id)
        if company is None:
            raise ValueError("Entreprise introuvable")
        sector_code = (company.sector_code or "custom").strip().lower()
        bp = get_sector_blueprint(sector_code)
        row = self._db.scalar(
            select(CompanySectorConfiguration).where(
                CompanySectorConfiguration.company_id == company_id,
                CompanySectorConfiguration.sector_code == sector_code,
            )
        )
        if row is None:
            row = CompanySectorConfiguration(
                company_id=company_id,
                sector_code=sector_code,
                subsector_code=subsector_code or company.subsector_code,
                engine_version=ENGINE_VERSION,
                enabled_features_json=list(enabled_features if enabled_features is not None else bp.features),
                kpi_keys_json=list(kpi_keys if kpi_keys is not None else bp.kpis),
                procedures_json=list(procedures if procedures is not None else []),
                ai_context_notes=ai_context_notes,
                updated_by_user_id=actor_user_id,
            )
            self._db.add(row)
        else:
            if enabled_features is not None:
                row.enabled_features_json = list(enabled_features)
            if kpi_keys is not None:
                row.kpi_keys_json = list(kpi_keys)
            if procedures is not None:
                row.procedures_json = list(procedures)
            if ai_context_notes is not None:
                row.ai_context_notes = ai_context_notes
            if subsector_code is not None:
                row.subsector_code = subsector_code.strip().lower() or None
            row.updated_by_user_id = actor_user_id
        self._db.commit()
        return self.get_company_config(company_id)

    def list_positions(self, company_id: UUID) -> list[dict[str, Any]]:
        rows = self._db.scalars(
            select(CompanyOrgPosition)
            .where(CompanyOrgPosition.company_id == company_id, CompanyOrgPosition.is_active.is_(True))
            .order_by(CompanyOrgPosition.title)
        ).all()
        return [
            {
                "id": str(r.id),
                "title": r.title,
                "department": r.department,
                "site_name": r.site_name,
                "reports_to_position_id": str(r.reports_to_position_id) if r.reports_to_position_id else None,
                "missions": list(r.missions_json or []),
                "scoped_permissions": list(r.scoped_permissions_json or []),
                "assigned_user_id": str(r.assigned_user_id) if r.assigned_user_id else None,
            }
            for r in rows
        ]

    def create_position(
        self,
        company_id: UUID,
        *,
        title: str,
        department: str | None = None,
        site_name: str | None = None,
        reports_to_position_id: UUID | None = None,
        missions: list[str] | None = None,
        scoped_permissions: list[str] | None = None,
        assigned_user_id: UUID | None = None,
    ) -> dict[str, Any]:
        # ANTI-ESCALATION: assigning a position NEVER alters User.role or User.permission_grants.
        if assigned_user_id is not None:
            member = self._db.scalar(
                select(User).where(User.id == assigned_user_id, User.company_id == company_id)
            )
            if member is None:
                raise ValueError("Utilisateur introuvable dans cette entreprise")
        pos = CompanyOrgPosition(
            company_id=company_id,
            title=title.strip(),
            department=department.strip() if department else None,
            site_name=site_name.strip() if site_name else None,
            reports_to_position_id=reports_to_position_id,
            missions_json=list(missions or []),
            scoped_permissions_json=list(scoped_permissions or []),
            assigned_user_id=assigned_user_id,
            is_active=True,
        )
        self._db.add(pos)
        self._db.commit()
        return {
            "id": str(pos.id),
            "title": pos.title,
            "department": pos.department,
            "site_name": pos.site_name,
            "missions": list(pos.missions_json or []),
            "scoped_permissions": list(pos.scoped_permissions_json or []),
            "assigned_user_id": str(pos.assigned_user_id) if pos.assigned_user_id else None,
            "role_escalated": False,
        }
