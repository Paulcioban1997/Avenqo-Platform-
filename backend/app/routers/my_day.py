"""Phase 5A & Phase 7 Wave 3: Personalized « Ma journée » API route."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.services.my_day_service import MyDayService
from backend.app.services.tenant_rls import apply_tenant_rls

router = APIRouter(prefix="/my-day", tags=["my-day"])


class WorkforceTaskCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=220)
    description: str | None = Field(default=None, max_length=2000)
    assignee_user_id: UUID | None = None
    scheduled_date: str | None = Field(default=None, max_length=10)
    start_time: str | None = Field(default=None, max_length=5)
    end_time: str | None = Field(default=None, max_length=5)
    duration_minutes: int = Field(default=30, ge=5, le=720)
    priority: str = Field(default="medium", pattern="^(low|medium|high|urgent)$")
    checklist: list[dict[str, Any]] = Field(default_factory=list)


class WorkforceTaskUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=220)
    status: str | None = Field(default=None, pattern="^(todo|in_progress|blocked|done)$")
    blocker_reason: str | None = Field(default=None, max_length=1000)
    start_time: str | None = Field(default=None, max_length=5)
    checklist: list[dict[str, Any]] | None = None


class WorkforceBlockerRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=1000)


@router.get("")
def get_my_day(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return MyDayService(db).build_workspace(identity.user)


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
def create_my_day_task(
    payload: WorkforceTaskCreateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return MyDayService(db).create_task(
            actor=identity.user,
            title=payload.title,
            description=payload.description,
            assignee_user_id=payload.assignee_user_id,
            scheduled_date=payload.scheduled_date,
            start_time=payload.start_time,
            end_time=payload.end_time,
            duration_minutes=payload.duration_minutes,
            priority=payload.priority,
            checklist=payload.checklist,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.patch("/tasks/{task_id}")
def update_my_day_task(
    task_id: UUID,
    payload: WorkforceTaskUpdateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return MyDayService(db).update_task(
            actor=identity.user,
            task_id=task_id,
            status=payload.status,
            blocker_reason=payload.blocker_reason,
            checklist=payload.checklist,
            title=payload.title,
            start_time=payload.start_time,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/tasks/{task_id}/blocker")
def report_my_day_blocker(
    task_id: UUID,
    payload: WorkforceBlockerRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    try:
        return MyDayService(db).update_task(
            actor=identity.user,
            task_id=task_id,
            status="blocked",
            blocker_reason=payload.reason,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/ai-brief")
def get_my_day_ai_brief(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return MyDayService(db).build_deterministic_brief(identity.user)
