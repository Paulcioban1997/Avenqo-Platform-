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
from backend.app.models.sector_engine import (
    CompanyEnterpriseConfigAudit,
    CompanyEnterpriseConfiguration,
    CompanyOrgPosition,
    CompanySectorConfiguration,
)
from backend.app.models.user import User
from shared.adaptive_business_engine import (
    ENGINE_VERSION,
    get_sector_blueprint,
    list_all_sector_blueprints,
)
from shared.sector_profiles import (
    DEPARTMENT_OPTIONS,
    ORG_STRUCTURE_OPTIONS,
    SITE_ORGANIZATION_OPTIONS,
    WORK_MODE_OPTIONS,
    get_sector_template,
    list_sector_templates,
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

    # ------------------------------------------------------------------
    # Phase 5A: Sector Template Engine & Enterprise Configuration Engine
    # ------------------------------------------------------------------

    def list_templates(self) -> dict[str, Any]:
        templates = list_sector_templates()
        return {
            "engine_version": ENGINE_VERSION,
            "templates_count": len(templates),
            "options": {
                "org_structures": list(ORG_STRUCTURE_OPTIONS),
                "departments": list(DEPARTMENT_OPTIONS),
                "site_organizations": list(SITE_ORGANIZATION_OPTIONS),
                "work_modes": list(WORK_MODE_OPTIONS),
            },
            "templates": templates,
        }

    def get_template(self, sector_code: str) -> dict[str, Any]:
        return get_sector_template(sector_code)

    def get_enterprise_config(self, company_id: UUID) -> dict[str, Any]:
        company = self._db.get(Company, company_id)
        if company is None:
            raise ValueError("Entreprise introuvable")
        sector_code = (company.sector_code or "custom").strip().lower()
        tpl = get_sector_template(sector_code)
        row = self._db.scalar(
            select(CompanyEnterpriseConfiguration).where(
                CompanyEnterpriseConfiguration.company_id == company_id,
            )
        )
        audits = self._db.scalars(
            select(CompanyEnterpriseConfigAudit)
            .where(CompanyEnterpriseConfigAudit.company_id == company_id)
            .order_by(CompanyEnterpriseConfigAudit.version_number.desc())
            .limit(10)
        ).all()
        if row is None:
            return {
                "company_id": str(company_id),
                "sector_code": sector_code,
                "template_id": tpl["template_id"],
                "template_version": tpl["version"],
                "config_version": 0,
                "persisted": False,
                "org_structure": tpl["default_org_structure"],
                "departments": list(tpl["default_departments"]),
                "divisions": [],
                "sites": [],
                "site_organization": tpl["default_site_organization"],
                "work_mode": tpl["default_work_mode"],
                "approval_workflows": list(tpl["default_approval_workflows"]),
                "business_processes": list(tpl["implemented_functions"]),
                "deferred_setup": False,
                "customizations_locked": False,
                "audit_trail": [],
                "permissions_auto_escalated": False,
            }
        return {
            "company_id": str(company_id),
            "sector_code": row.sector_code,
            "template_id": row.template_id,
            "template_version": row.template_version,
            "config_version": row.config_version,
            "persisted": True,
            "org_structure": row.org_structure,
            "departments": list(row.departments_json or []),
            "divisions": list(row.divisions_json or []),
            "sites": list(row.sites_json or []),
            "site_organization": row.site_organization,
            "work_mode": row.work_mode,
            "approval_workflows": list(row.approval_workflows_json or []),
            "business_processes": list(row.business_processes_json or []),
            "deferred_setup": bool(row.deferred_setup),
            "customizations_locked": bool(row.customizations_locked),
            "audit_trail": [
                {
                    "version_number": a.version_number,
                    "action": a.action,
                    "actor_user_id": str(a.actor_user_id) if a.actor_user_id else None,
                    "changes": dict(a.changes_json or {}),
                    "created_at": a.created_at.isoformat() if a.created_at else None,
                }
                for a in audits
            ],
            "permissions_auto_escalated": False,
        }

    def save_enterprise_config(
        self,
        company_id: UUID,
        *,
        actor_user_id: UUID | None,
        sector_code: str | None = None,
        org_structure: str | None = None,
        departments: list[str] | None = None,
        divisions: list[str] | None = None,
        sites: list[dict[str, Any]] | None = None,
        site_organization: str | None = None,
        work_mode: str | None = None,
        approval_workflows: list[dict[str, Any]] | None = None,
        business_processes: list[str] | None = None,
        deferred_setup: bool | None = None,
        customizations_locked: bool | None = None,
        action: str | None = None,
        commit: bool = True,
    ) -> dict[str, Any]:
        company = self._db.get(Company, company_id)
        if company is None:
            raise ValueError("Entreprise introuvable")
        resolved_sector = (sector_code or company.sector_code or "custom").strip().lower()
        tpl = get_sector_template(resolved_sector)
        row = self._db.scalar(
            select(CompanyEnterpriseConfiguration).where(
                CompanyEnterpriseConfiguration.company_id == company_id,
            )
        )
        changes: dict[str, Any] = {}
        if row is None:
            final_depts = [d.strip() for d in (departments if departments is not None else tpl["default_departments"]) if str(d).strip()]
            row = CompanyEnterpriseConfiguration(
                company_id=company_id,
                sector_code=resolved_sector,
                template_id=tpl["template_id"],
                template_version=tpl["version"],
                config_version=1,
                org_structure=org_structure or tpl["default_org_structure"],
                departments_json=final_depts,
                divisions_json=[x.strip() for x in (divisions or []) if str(x).strip()],
                sites_json=list(sites or []),
                site_organization=site_organization or tpl["default_site_organization"],
                work_mode=work_mode or tpl["default_work_mode"],
                approval_workflows_json=list(
                    approval_workflows if approval_workflows is not None else tpl["default_approval_workflows"]
                ),
                business_processes_json=list(
                    business_processes if business_processes is not None else tpl["implemented_functions"]
                ),
                deferred_setup=bool(deferred_setup) if deferred_setup is not None else False,
                customizations_locked=True if customizations_locked is None else bool(customizations_locked),
                updated_by_user_id=actor_user_id,
            )
            self._db.add(row)
            self._db.flush()
            audit_action = action or "created"
            changes = {
                "org_structure": row.org_structure,
                "departments": row.departments_json,
                "site_organization": row.site_organization,
                "work_mode": row.work_mode,
                "deferred_setup": row.deferred_setup,
            }
        else:
            if org_structure is not None and org_structure != row.org_structure:
                changes["org_structure"] = {"from": row.org_structure, "to": org_structure}
                row.org_structure = org_structure
            if departments is not None:
                clean_d = [d.strip() for d in departments if str(d).strip()]
                if clean_d != list(row.departments_json or []):
                    changes["departments"] = {"from": list(row.departments_json or []), "to": clean_d}
                    row.departments_json = clean_d
            if divisions is not None:
                clean_v = [x.strip() for x in divisions if str(x).strip()]
                changes["divisions"] = clean_v
                row.divisions_json = clean_v
            if sites is not None:
                changes["sites_count"] = len(sites)
                row.sites_json = list(sites)
            if site_organization is not None and site_organization != row.site_organization:
                changes["site_organization"] = {"from": row.site_organization, "to": site_organization}
                row.site_organization = site_organization
            if work_mode is not None and work_mode != row.work_mode:
                changes["work_mode"] = {"from": row.work_mode, "to": work_mode}
                row.work_mode = work_mode
            if approval_workflows is not None:
                changes["approval_workflows_count"] = len(approval_workflows)
                row.approval_workflows_json = list(approval_workflows)
            if business_processes is not None:
                changes["business_processes"] = list(business_processes)
                row.business_processes_json = list(business_processes)
            if deferred_setup is not None:
                changes["deferred_setup"] = bool(deferred_setup)
                row.deferred_setup = bool(deferred_setup)
            if customizations_locked is not None:
                row.customizations_locked = bool(customizations_locked)
            row.config_version = int(row.config_version or 1) + 1
            row.updated_by_user_id = actor_user_id
            audit_action = action or "updated"

        self._db.add(
            CompanyEnterpriseConfigAudit(
                company_id=company_id,
                config_id=row.id,
                version_number=row.config_version,
                actor_user_id=actor_user_id,
                action=audit_action,
                changes_json=changes,
            )
        )
        if commit:
            self._db.commit()
            return self.get_enterprise_config(company_id)
        self._db.flush()
        return {"config_version": row.config_version, "persisted": True}
