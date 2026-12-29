"""Projects (Projets) domain service — tasks, Kanban status, time entries & budget vs actual."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.erp_modules import ErpProject, ErpProjectTask, ErpProjectTimeEntry
from shared.ai_engine.contracts import TenantContext

ALLOWED_PROJECT_STATUSES = frozenset({"planning", "active", "on_hold", "completed", "archived"})
ALLOWED_TASK_STATUSES = frozenset({"todo", "in_progress", "review", "done", "blocked"})


class ProjectsError(ValueError):
    pass


class ProjectsService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def overview(self, tenant: TenantContext) -> dict[str, Any]:
        projects = self._db.scalars(select(ErpProject).where(ErpProject.company_id == tenant.company_id)).all()
        tasks_rows = self._db.execute(
            select(ErpProjectTask.status, func.count(ErpProjectTask.id))
            .where(ErpProjectTask.company_id == tenant.company_id)
            .group_by(ErpProjectTask.status)
        ).all()
        hours = self._db.scalar(
            select(func.coalesce(func.sum(ErpProjectTimeEntry.hours), 0)).where(
                ErpProjectTimeEntry.company_id == tenant.company_id
            )
        ) or 0
        budget_by_currency: dict[str, int] = {}
        actual_by_currency: dict[str, int] = {}
        by_status: dict[str, int] = {}
        for p in projects:
            by_status[p.status] = by_status.get(p.status, 0) + 1
            cur = p.currency.upper()
            budget_by_currency[cur] = budget_by_currency.get(cur, 0) + int(p.budget_cents)
            actual_by_currency[cur] = actual_by_currency.get(cur, 0) + int(p.actual_cost_cents)
        return {
            "projects_count": len(projects),
            "projects_by_status": by_status,
            "tasks_by_status": {str(st): int(c) for st, c in tasks_rows},
            "total_logged_hours": float(hours),
            "budget_cents_by_currency": budget_by_currency,
            "actual_cost_cents_by_currency": actual_by_currency,
        }

    def list_projects(self, tenant: TenantContext) -> list[dict[str, Any]]:
        rows = self._db.scalars(
            select(ErpProject)
            .where(ErpProject.company_id == tenant.company_id)
            .order_by(ErpProject.created_at.desc())
        ).all()
        return [self._serialize_project(r) for r in rows]

    def get_project(self, tenant: TenantContext, project_id: UUID) -> dict[str, Any]:
        project = self._db.scalar(
            select(ErpProject).where(ErpProject.id == project_id, ErpProject.company_id == tenant.company_id)
        )
        if project is None:
            raise LookupError("Projet introuvable.")
        tasks = self._db.scalars(
            select(ErpProjectTask)
            .where(ErpProjectTask.project_id == project.id, ErpProjectTask.company_id == tenant.company_id)
            .order_by(ErpProjectTask.position_order, ErpProjectTask.created_at)
        ).all()
        entries = self._db.scalars(
            select(ErpProjectTimeEntry)
            .where(ErpProjectTimeEntry.project_id == project.id, ErpProjectTimeEntry.company_id == tenant.company_id)
            .order_by(ErpProjectTimeEntry.work_date.desc(), ErpProjectTimeEntry.created_at.desc())
        ).all()
        out = self._serialize_project(project)
        out["tasks"] = [self._serialize_task(t) for t in tasks]
        out["time_entries"] = [
            {
                "id": str(e.id),
                "task_id": str(e.task_id) if e.task_id else None,
                "user_id": str(e.user_id),
                "work_date": e.work_date.isoformat(),
                "hours": float(e.hours),
                "billable": e.billable,
                "hourly_rate_cents": int(e.hourly_rate_cents),
                "currency": e.currency,
                "notes": e.notes,
            }
            for e in entries
        ]
        return out

    def create_project(self, tenant: TenantContext, actor_user_id: UUID, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name") or "").strip()[:180]
        if not name:
            raise ProjectsError("Nom du projet requis.")
        code = str(data.get("code") or f"PRJ-{uuid4().hex[:6].upper()}").strip().upper()[:40]
        if self._db.scalar(select(ErpProject).where(ErpProject.company_id == tenant.company_id, ErpProject.code == code)):
            raise ProjectsError(f"Code projet déjà utilisé : {code}")
        status_val = str(data.get("status") or "planning").strip().lower()
        if status_val not in ALLOWED_PROJECT_STATUSES:
            raise ProjectsError("Statut de projet invalide.")
        project = ErpProject(
            company_id=tenant.company_id,
            code=code,
            name=name,
            description=(str(data.get("description") or "").strip() or None),
            crm_client_id=UUID(str(data["crm_client_id"])) if data.get("crm_client_id") else None,
            manager_user_id=UUID(str(data["manager_user_id"])) if data.get("manager_user_id") else actor_user_id,
            status=status_val,
            currency=str(data.get("currency") or "CAD").strip().upper()[:3],
            budget_cents=max(0, int(data.get("budget_cents") or 0)),
            actual_cost_cents=0,
            start_date=date.fromisoformat(str(data["start_date"])) if data.get("start_date") else None,
            target_end_date=date.fromisoformat(str(data["target_end_date"])) if data.get("target_end_date") else None,
        )
        self._db.add(project)
        self._db.commit()
        return self.get_project(tenant, project.id)

    def create_task(self, tenant: TenantContext, project_id: UUID, data: dict[str, Any]) -> dict[str, Any]:
        project = self._db.scalar(
            select(ErpProject).where(ErpProject.id == project_id, ErpProject.company_id == tenant.company_id)
        )
        if project is None:
            raise LookupError("Projet introuvable.")
        title = str(data.get("title") or "").strip()[:200]
        if not title:
            raise ProjectsError("Titre de tâche requis.")
        status_val = str(data.get("status") or "todo").strip().lower()
        if status_val not in ALLOWED_TASK_STATUSES:
            raise ProjectsError("Statut de tâche invalide.")
        task = ErpProjectTask(
            company_id=tenant.company_id,
            project_id=project.id,
            title=title,
            description=(str(data.get("description") or "").strip() or None),
            status=status_val,
            priority=str(data.get("priority") or "medium").strip().lower()[:16],
            assignee_user_id=UUID(str(data["assignee_user_id"])) if data.get("assignee_user_id") else None,
            estimated_hours=max(Decimal("0"), Decimal(str(data.get("estimated_hours") or 0))),
            logged_hours=Decimal("0"),
            due_date=date.fromisoformat(str(data["due_date"])) if data.get("due_date") else None,
            position_order=int(data.get("position_order") or 0),
        )
        self._db.add(task)
        self._db.commit()
        self._db.refresh(task)
        return self._serialize_task(task)

    def update_task_status(self, tenant: TenantContext, task_id: UUID, status_val: str) -> dict[str, Any]:
        task = self._db.scalar(
            select(ErpProjectTask).where(ErpProjectTask.id == task_id, ErpProjectTask.company_id == tenant.company_id)
        )
        if task is None:
            raise LookupError("Tâche introuvable.")
        norm = status_val.strip().lower()
        if norm not in ALLOWED_TASK_STATUSES:
            raise ProjectsError("Statut de tâche invalide.")
        task.status = norm
        self._db.commit()
        self._db.refresh(task)
        return self._serialize_task(task)

    def log_time(self, tenant: TenantContext, project_id: UUID, actor_user_id: UUID, data: dict[str, Any]) -> dict[str, Any]:
        project = self._db.scalar(
            select(ErpProject).where(ErpProject.id == project_id, ErpProject.company_id == tenant.company_id)
        )
        if project is None:
            raise LookupError("Projet introuvable.")
        hours = Decimal(str(data.get("hours") or 0))
        if hours <= 0 or hours > 24:
            raise ProjectsError("Le nombre d'heures doit être compris entre 0 et 24.")
        rate_cents = max(0, int(data.get("hourly_rate_cents") or 0))
        task: ErpProjectTask | None = None
        if data.get("task_id"):
            task = self._db.scalar(
                select(ErpProjectTask).where(
                    ErpProjectTask.id == UUID(str(data["task_id"])),
                    ErpProjectTask.project_id == project.id,
                    ErpProjectTask.company_id == tenant.company_id,
                )
            )
            if task is None:
                raise LookupError("Tâche introuvable dans ce projet.")
        entry = ErpProjectTimeEntry(
            company_id=tenant.company_id,
            project_id=project.id,
            task_id=task.id if task else None,
            user_id=actor_user_id,
            work_date=date.fromisoformat(str(data["work_date"])) if data.get("work_date") else datetime.now(timezone.utc).date(),
            hours=hours,
            billable=bool(data.get("billable", True)),
            hourly_rate_cents=rate_cents,
            currency=str(data.get("currency") or project.currency).strip().upper()[:3],
            notes=(str(data.get("notes") or "").strip() or None),
        )
        self._db.add(entry)
        if task is not None:
            task.logged_hours = task.logged_hours + hours
        if entry.currency == project.currency:
            project.actual_cost_cents = int(project.actual_cost_cents) + int(round(float(hours * Decimal(rate_cents))))
        self._db.commit()
        return self.get_project(tenant, project.id)

    @staticmethod
    def _serialize_project(p: ErpProject) -> dict[str, Any]:
        return {
            "id": str(p.id),
            "code": p.code,
            "name": p.name,
            "description": p.description,
            "crm_client_id": str(p.crm_client_id) if p.crm_client_id else None,
            "manager_user_id": str(p.manager_user_id) if p.manager_user_id else None,
            "status": p.status,
            "currency": p.currency,
            "budget_cents": int(p.budget_cents),
            "actual_cost_cents": int(p.actual_cost_cents),
            "start_date": p.start_date.isoformat() if p.start_date else None,
            "target_end_date": p.target_end_date.isoformat() if p.target_end_date else None,
        }

    @staticmethod
    def _serialize_task(t: ErpProjectTask) -> dict[str, Any]:
        return {
            "id": str(t.id),
            "project_id": str(t.project_id),
            "title": t.title,
            "description": t.description,
            "status": t.status,
            "priority": t.priority,
            "assignee_user_id": str(t.assignee_user_id) if t.assignee_user_id else None,
            "estimated_hours": float(t.estimated_hours),
            "logged_hours": float(t.logged_hours),
            "due_date": t.due_date.isoformat() if t.due_date else None,
            "position_order": t.position_order,
        }
