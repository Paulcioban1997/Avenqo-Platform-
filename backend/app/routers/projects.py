"""Projects (Projets) API router — module entitlement + RBAC + tenant RLS."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.projects_service import ProjectsError, ProjectsService
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/projects", tags=["projects"])


def _require(perm: str):
    def dep(
        identity: CurrentIdentity = Depends(get_current_identity),
        db: Session = Depends(get_db),
    ) -> CurrentIdentity:
        if perm not in effective_permissions(identity.user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
        if not ModuleEntitlementService(db).can_use_module(TenantContext(identity.user.company_id), "projects"):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Module Projets non activé")
        return identity
    return dep


@router.get("/overview")
def projects_overview(identity: CurrentIdentity = Depends(_require("projects:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    return ProjectsService(db).overview(TenantContext(identity.user.company_id))


@router.get("")
def list_projects(identity: CurrentIdentity = Depends(_require("projects:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"projects": ProjectsService(db).list_projects(TenantContext(identity.user.company_id))}


@router.get("/{project_id}")
def get_project(project_id: UUID, identity: CurrentIdentity = Depends(_require("projects:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ProjectsService(db).get_project(TenantContext(identity.user.company_id), project_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("", status_code=201)
def create_project(payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("projects:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ProjectsService(db).create_project(TenantContext(identity.user.company_id), identity.user.id, payload)
    except ProjectsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/{project_id}/tasks", status_code=201)
def create_task(project_id: UUID, payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("projects:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ProjectsService(db).create_task(TenantContext(identity.user.company_id), project_id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProjectsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.patch("/tasks/{task_id}/status")
def update_task_status(task_id: UUID, payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("projects:write")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ProjectsService(db).update_task_status(TenantContext(identity.user.company_id), task_id, str(payload.get("status") or ""))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProjectsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/{project_id}/time-entries", status_code=201)
def log_time_entry(project_id: UUID, payload: dict[str, Any], identity: CurrentIdentity = Depends(_require("projects:read")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ProjectsService(db).log_time(TenantContext(identity.user.company_id), project_id, identity.user.id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProjectsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
