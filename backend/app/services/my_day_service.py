"""Phase 5A: Personalized « Ma journée » daily workspace service.

STRICT SECURITY:
- Every query is scoped to identity.user.company_id AND identity.user.role / identity.user.id.
- Non-manager roles (USER) see ONLY their own assigned missions, documents, and authorized KPIs.
- NEVER exposes cross-tenant rows or consumes AI credits.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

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
from backend.app.models.workforce_v2 import WorkforceTask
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

        elif sector_code in {"retail", "retail_ecommerce", "ecommerce", "commerce", "wholesale"}:
            # Strictly retail/commerce operational KPIs & items (never fleet/dispatch/ELD)
            from backend.app.models.accounting import AccountingTransaction
            from backend.app.models.dataset import Dataset
            from backend.app.models.retail_active_source import RetailActiveSource
            from backend.app.models.commercial_documents import CommercialSale

            active_src = self._db.scalar(
                select(RetailActiveSource).where(RetailActiveSource.company_id == company_id)
            )
            sales_count = len(
                self._db.scalars(
                    select(CommercialSale.id)
                    .where(CommercialSale.company_id == company_id)
                    .limit(500)
                ).all()
            )
            tx_rows = list(
                self._db.scalars(
                    select(AccountingTransaction)
                    .where(AccountingTransaction.company_id == company_id)
                    .order_by(AccountingTransaction.transaction_date.desc())
                    .limit(8)
                ).all()
            )
            for tx in tx_rows:
                if tx.transaction_type in {"order", "revenue"}:
                    missions.append({
                        "id": str(tx.id),
                        "reference": tx.reference_id or tx.external_id or "Vente",
                        "title": tx.description or "Transaction commerciale",
                        "subtitle": f"{tx.amount:,.2f} {tx.currency}".replace(",", " "),
                        "status": tx.status or "confirmed",
                        "due_at": tx.transaction_date.isoformat() if tx.transaction_date else None,
                        "href": "/transactions",
                    })
            ds_name = None
            if active_src and active_src.dataset_id:
                ds = self._db.get(Dataset, active_src.dataset_id)
                if ds and ds.company_id == company_id:
                    ds_name = ds.name
                    authorized_kpis.append({"label": "Lignes source active", "value": int(ds.rows_count or 0)})
            authorized_kpis.append({"label": "Ventes & commandes", "value": sales_count or len(missions)})
            authorized_kpis.append({"label": "Source active", "value": ds_name or "Aucune"})
            if ds_name:
                required_documents.append({
                    "id": str(active_src.dataset_id) if active_src and active_src.dataset_id else "retail-source",
                    "title": f"Catalogue / source : {ds_name}",
                    "status": "ready",
                    "href": "/enterprise-intelligence",
                })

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

        today_str = datetime.now(timezone.utc).date().isoformat()
        task_stmt = select(WorkforceTask).where(WorkforceTask.company_id == company_id)
        if not is_manager:
            task_stmt = task_stmt.where(WorkforceTask.assignee_user_id == user.id)
        wt_rows = list(
            self._db.scalars(
                task_stmt.order_by(WorkforceTask.scheduled_date.asc(), WorkforceTask.start_time.asc()).limit(100)
            ).all()
        )
        serialized_tasks = [self._serialize_task(t) for t in wt_rows]
        done_count = sum(1 for t in serialized_tasks if t["status"] == "done")
        blocked_count = sum(1 for t in serialized_tasks if t["status"] == "blocked")
        if blocked_count > 0:
            alerts.insert(0, {
                "severity": "warning",
                "title": f"{blocked_count} tâche(s) signalée(s) comme bloquée(s)",
                "href": "/my-day",
            })

        team_members: list[dict[str, str]] = []
        if is_manager:
            members = self._db.scalars(
                select(User).where(User.company_id == company_id, User.is_active.is_(True)).order_by(User.first_name.asc())
            ).all()
            team_members = [
                {"id": str(m.id), "name": f"{m.first_name} {m.last_name}".strip(), "role": m.role.value}
                for m in members
            ]

        # Real CRM appointments of the day (strictly tenant-scoped, 0 AI credit)
        crm_appointments_today: list[dict[str, Any]] = []
        try:
            from datetime import timedelta as _td
            from backend.app.models.crm import CRMAppointment
            day_start = datetime.combine(datetime.now(timezone.utc).date(), datetime.min.time(), tzinfo=timezone.utc)
            day_end = day_start + _td(days=1)
            apt_rows = list(
                self._db.scalars(
                    select(CRMAppointment)
                    .where(
                        CRMAppointment.company_id == company_id,
                        CRMAppointment.is_deleted.is_(False),
                        CRMAppointment.status != "cancelled",
                        CRMAppointment.start_time >= day_start,
                        CRMAppointment.start_time < day_end,
                    )
                    .order_by(CRMAppointment.start_time.asc())
                    .limit(20)
                ).all()
            )
            for a in apt_rows:
                st = a.start_time.replace(tzinfo=timezone.utc) if a.start_time.tzinfo is None else a.start_time
                crm_appointments_today.append({
                    "id": str(a.id),
                    "title": a.title,
                    "start_time": st.strftime("%H:%M"),
                    "status": a.status,
                    "href": "/crm",
                })
        except Exception:
            crm_appointments_today = []

        return {
            "date_utc": today_str,
            "user": {
                "id": str(user.id),
                "name": f"{user.first_name} {user.last_name}".strip(),
                "role": user.role.value,
                "job_title": position.title if position else (user.job_title or user.role.value),
                "department": position.department if position else None,
                "is_supervisor": is_manager,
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
            "progress": {
                "done": done_count,
                "total": len(serialized_tasks),
                "blocked": blocked_count,
            },
            "tasks": serialized_tasks,
            "appointments": crm_appointments_today,
            "team_members": team_members,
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

    @staticmethod
    def _serialize_task(task: WorkforceTask) -> dict[str, Any]:
        return {
            "id": str(task.id),
            "assignee_user_id": str(task.assignee_user_id),
            "created_by_user_id": str(task.created_by_user_id),
            "title": task.title,
            "description": task.description,
            "scheduled_date": task.scheduled_date,
            "start_time": task.start_time,
            "end_time": task.end_time,
            "duration_minutes": int(task.duration_minutes or 30),
            "priority": task.priority,
            "status": task.status,
            "blocker_reason": task.blocker_reason,
            "checklist": list(task.checklist_json or []),
            "linked_document_ids": list(task.linked_document_ids or []),
            "completed_at": task.completed_at.isoformat() if task.completed_at else None,
        }

    def create_task(
        self,
        *,
        actor: User,
        title: str,
        assignee_user_id: UUID | None = None,
        description: str | None = None,
        scheduled_date: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        duration_minutes: int = 30,
        priority: str = "medium",
        checklist: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        is_manager = actor.role in {UserRole.OWNER, UserRole.ADMIN, UserRole.MANAGER}
        target_id = assignee_user_id or actor.id
        if target_id != actor.id and not is_manager:
            raise PermissionError("Seul un superviseur peut assigner une tâche à un autre collaborateur.")
        if target_id != actor.id:
            target_user = self._db.get(User, target_id)
            if target_user is None or target_user.company_id != actor.company_id:
                raise ValueError("Collaborateur introuvable dans cette entreprise.")
        task = WorkforceTask(
            company_id=actor.company_id,
            assignee_user_id=target_id,
            created_by_user_id=actor.id,
            title=title.strip()[:220],
            description=(description or "").strip() or None,
            scheduled_date=(scheduled_date or datetime.now(timezone.utc).date().isoformat())[:10],
            start_time=start_time,
            end_time=end_time,
            duration_minutes=max(5, min(720, int(duration_minutes or 30))),
            priority=priority if priority in {"low", "medium", "high", "urgent"} else "medium",
            status="todo",
            checklist_json=list(checklist or []),
            linked_document_ids=[],
        )
        self._db.add(task)
        self._db.commit()
        self._db.refresh(task)
        return self._serialize_task(task)

    def update_task(
        self,
        *,
        actor: User,
        task_id: UUID,
        status: str | None = None,
        blocker_reason: str | None = None,
        checklist: list[dict[str, Any]] | None = None,
        title: str | None = None,
        start_time: str | None = None,
    ) -> dict[str, Any]:
        is_manager = actor.role in {UserRole.OWNER, UserRole.ADMIN, UserRole.MANAGER}
        task = self._db.scalar(
            select(WorkforceTask).where(
                WorkforceTask.id == task_id,
                WorkforceTask.company_id == actor.company_id,
            )
        )
        if task is None:
            raise FileNotFoundError("Tâche introuvable.")
        if task.assignee_user_id != actor.id and not is_manager:
            raise PermissionError("Permission insuffisante pour modifier cette tâche.")
        if status and status in {"todo", "in_progress", "blocked", "done"}:
            task.status = status
            task.completed_at = datetime.now(timezone.utc) if status == "done" else None
        if blocker_reason is not None:
            task.blocker_reason = blocker_reason.strip() or None
        if checklist is not None:
            task.checklist_json = list(checklist)
        if title is not None and title.strip():
            task.title = title.strip()[:220]
        if start_time is not None:
            task.start_time = start_time
        self._db.commit()
        self._db.refresh(task)
        return self._serialize_task(task)

    def build_deterministic_brief(self, actor: User) -> dict[str, Any]:
        """Deterministic daily digest consuming ZERO AI credits unless user triggers external LLM."""
        ws = self.build_workspace(actor)
        tasks = ws["tasks"]
        pending = [t for t in tasks if t["status"] != "done"]
        blocked = [t for t in tasks if t["status"] == "blocked"]
        next_t = pending[0]["title"] if pending else None
        lines = [
            f"{ws['progress']['done']}/{ws['progress']['total']} tâche(s) complétée(s) aujourd'hui.",
        ]
        if next_t:
            lines.append(f"Prochaine priorité : « {next_t} ».")
        if blocked:
            lines.append(f"Attention : {len(blocked)} blocage(s) signalé(s) à débloquer.")
        if not pending:
            lines.append("Votre journée planifiée est à jour.")
        return {
            "summary": " ".join(lines),
            "next_task": next_t,
            "blocked_count": len(blocked),
            "ai_mode": "deterministic_zero_credit",
            "ai_credits_consumed": 0,
        }
