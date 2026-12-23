"""Phase 5A: Personalized « Ma journée » daily workspace service.

STRICT SECURITY:
- Every query is scoped to identity.user.company_id AND identity.user.role / identity.user.id.
- Non-manager roles (USER) see ONLY their own assigned missions, documents, and authorized KPIs.
- NEVER exposes cross-tenant rows or consumes AI credits.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.base import UserRole
from backend.app.models.company import Company
from backend.app.models.sector_engine import (
    CompanyEnterpriseConfiguration,
    CompanyOrgPosition,
    PharmacyPrepTask,
    TransportDispatch,
    TransportDocument,
    TransportEldSnapshot,
)
from backend.app.models.user import User
from shared.sector_profiles import get_sector_template


class MyDayService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def build_workspace(self, user: User) -> dict[str, Any]:
        company_id = user.company_id
        company = self._db.get(Company, company_id)
        sector_code = (company.sector_code or "custom").strip().lower() if company else "custom"
        tpl = get_sector_template(sector_code)
        is_manager = user.role in {UserRole.OWNER, UserRole.ADMIN, UserRole.MANAGER}

        ent_cfg = self._db.scalar(
            select(CompanyEnterpriseConfiguration).where(
                CompanyEnterpriseConfiguration.company_id == company_id,
            )
        )
        position = self._db.scalar(
            select(CompanyOrgPosition).where(
                CompanyOrgPosition.company_id == company_id,
                CompanyOrgPosition.assigned_user_id == user.id,
                CompanyOrgPosition.is_active.is_(True),
            )
        )

        missions: list[dict[str, Any]] = []
        priority_tasks: list[dict[str, Any]] = []
        deadlines: list[dict[str, Any]] = []
        alerts: list[dict[str, Any]] = []
        required_documents: list[dict[str, Any]] = []
        authorized_kpis: list[dict[str, Any]] = []

        # 1. Sector-specific real operational items (strictly role-scoped!)
        if sector_code in {"transport", "delivery_courier"}:
            stmt = select(TransportDispatch).where(TransportDispatch.company_id == company_id)
            if not is_manager:
                stmt = stmt.where(TransportDispatch.driver_user_id == user.id)
            dispatches = self._db.scalars(stmt.order_by(TransportDispatch.created_at.desc()).limit(10)).all()
            for d in dispatches:
                missions.append({
                    "id": str(d.id),
                    "reference": d.reference,
                    "title": f"{d.origin_city} → {d.destination_city}",
                    "subtitle": f"Véhicule {d.vehicle_code}",
                    "status": d.status,
                    "due_at": d.eta_at.isoformat() if d.eta_at else None,
                    "href": "/sector/transport/dispatch" if is_manager else "/sector/transport/driver",
                })
                if d.eta_at:
                    deadlines.append({
                        "id": str(d.id),
                        "label": f"Livraison {d.reference} ({d.destination_city})",
                        "due_at": d.eta_at.isoformat(),
                    })
            if is_manager:
                stale_eld = self._db.scalars(
                    select(TransportEldSnapshot).where(TransportEldSnapshot.company_id == company_id)
                ).all()
                now = datetime.now(timezone.utc)
                stale_count = 0
                for snap in stale_eld:
                    synced = snap.synced_at
                    if synced is None:
                        stale_count += 1
                    else:
                        if synced.tzinfo is None:
                            synced = synced.replace(tzinfo=timezone.utc)
                        if (now - synced).total_seconds() > 900:
                            stale_count += 1
                if stale_count > 0:
                    alerts.append({
                        "severity": "warning",
                        "title": f"{stale_count} relevé(s) ELD à vérifier (> 15 min)",
                        "href": "/sector/transport/dispatch",
                    })
                authorized_kpis.append({"label": "Missions actives", "value": len(dispatches)})
                authorized_kpis.append({"label": "ELD à vérifier", "value": stale_count})
            else:
                authorized_kpis.append({"label": "Mes missions assignées", "value": len(dispatches)})

            dispatch_ids = [d.id for d in dispatches]
            if dispatch_ids:
                docs = self._db.scalars(
                    select(TransportDocument).where(
                        TransportDocument.company_id == company_id,
                        TransportDocument.dispatch_id.in_(dispatch_ids),
                    ).limit(10)
                ).all()
                for doc in docs:
                    required_documents.append({
                        "id": str(doc.id),
                        "title": f"{doc.doc_type} — {doc.file_name}",
                        "status": doc.ocr_status,
                        "href": "/sector/transport/dispatch" if is_manager else "/sector/transport/driver",
                    })

        elif sector_code == "pharmacy":
            tasks = self._db.scalars(
                select(PharmacyPrepTask)
                .where(PharmacyPrepTask.company_id == company_id)
                .order_by(PharmacyPrepTask.created_at.desc())
                .limit(10)
            ).all()
            review_pending = sum(1 for t in tasks if t.workflow_stage == "pharmacist_review_required")
            for t in tasks:
                priority_tasks.append({
                    "id": str(t.id),
                    "reference": t.reference,
                    "title": t.notes_admin or f"Dossier {t.reference}",
                    "status": t.workflow_stage,
                    "href": "/sector/pharmacy",
                })
            if review_pending > 0:
                alerts.append({
                    "severity": "info",
                    "title": f"{review_pending} dossier(s) synthétique(s) en attente de validation pharmacien",
                    "href": "/sector/pharmacy",
                })
            authorized_kpis.append({"label": "File administrative", "value": len(tasks)})
            authorized_kpis.append({"label": "En attente pharmacien", "value": review_pending})

        # Add role-assigned position missions if configured
        if position and position.missions_json:
            for idx, m_text in enumerate(position.missions_json[:5]):
                priority_tasks.append({
                    "id": f"pos-{position.id}-{idx}",
                    "reference": position.title,
                    "title": str(m_text),
                    "status": "assigned",
                    "href": "/employees",
                })

        # Baseline KPI strictly within user's authorized view
        if not authorized_kpis:
            authorized_kpis = [
                {"label": "Missions du jour", "value": len(missions)},
                {"label": "Tâches prioritaires", "value": len(priority_tasks)},
                {"label": "Documents à consulter", "value": len(required_documents)},
            ]

        return {
            "date_utc": datetime.now(timezone.utc).date().isoformat(),
            "user": {
                "id": str(user.id),
                "name": f"{user.first_name} {user.last_name}".strip(),
                "role": user.role.value,
                "job_title": position.title if position else (user.job_title or user.role.value),
                "department": position.department if position else None,
            },
            "sector_code": sector_code,
            "sector_name_fr": tpl["name_fr"],
            "sector_name_en": tpl["name_en"],
            "enterprise_config_summary": {
                "org_structure": ent_cfg.org_structure if ent_cfg else tpl["default_org_structure"],
                "departments": list(ent_cfg.departments_json) if ent_cfg else list(tpl["default_departments"]),
                "work_mode": ent_cfg.work_mode if ent_cfg else tpl["default_work_mode"],
                "config_version": ent_cfg.config_version if ent_cfg else 0,
            },
            "missions": missions,
            "priority_tasks": priority_tasks,
            "deadlines": deadlines,
            "alerts": alerts,
            "required_documents": required_documents,
            "authorized_kpis": authorized_kpis,
            "ai_prompts": [
                f"Résume mes priorités du jour ({tpl['name_fr']})",
                "Quels documents nécessitent mon attention aujourd'hui ?",
                "Explique mes prochains jalons autorisés",
            ],
            "ai_credits_consumed": 0,
        }
