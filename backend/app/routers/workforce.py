"""AVENQO Adaptive Workforce Intelligence API (Phase 9).

Provides:
- Multilingual searchable international occupation catalog + free-text custom titles.
- Role analysis returning grounded workspace proposals (never auto-grants RBAC!).
- Owner collaborator creation & invitation with single-use expiring code/token.
- Collaborator profile update & instant revocation.
- Authenticated user's resolved personalized workspace.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity
from backend.app.models.auth_session import AuthSession
from backend.app.models.base import UserRole
from backend.app.models.company import Company
from backend.app.models.user import User
from backend.app.models.workspace import EmployeeInvitation, EmployeeWorkspaceProfile
from backend.app.services.plan_limits_service import PlanLimitReached, PlanLimitsService
from backend.app.services.tenant_rls import apply_tenant_rls
from backend.app.services.workforce_intelligence_service import (
    analyze_role,
    analyze_role_with_ai,
    resolve_user_workspace,
    search_occupations,
)

router = APIRouter(prefix="/workforce", tags=["workforce-intelligence"])

_ALLOWED_GRANT_KEYS = frozenset({
    "data:read",
    "ai:use",
    "accounting:read",
    "accounting:write",
    "crm:clients:read",
    "crm:appointments:read",
    "marketing:read",
    "team:manage",
    "company:manage",
})


class AnalyzeRoleRequest(BaseModel):
    job_title: str = Field(min_length=2, max_length=160)
    department: str | None = Field(default=None, max_length=120)
    workplace: str | None = Field(default=None, max_length=180)
    responsibilities: list[str] = Field(default_factory=list, max_length=15)
    language: str = Field(default="fr", max_length=12)
    use_ai: bool = Field(default=False)


class CreateCollaboratorInviteRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=5, max_length=255)
    job_title: str = Field(min_length=2, max_length=160)
    occupation_code: str | None = Field(default=None, max_length=64)
    department: str | None = Field(default=None, max_length=120)
    workplace: str | None = Field(default=None, max_length=180)
    manager_user_id: UUID | None = None
    responsibilities: list[str] = Field(default_factory=list, max_length=15)
    recurring_missions: list[str] = Field(default_factory=list, max_length=15)
    work_schedule: dict[str, Any] = Field(default_factory=dict)
    approved_permissions: list[str] = Field(default_factory=list, max_length=20)
    data_scope: dict[str, Any] = Field(default_factory=lambda: {"scope": "own_assigned"})
    role: str = Field(default="user", max_length=24)


class UpdateCollaboratorProfileRequest(BaseModel):
    job_title: str | None = Field(default=None, min_length=2, max_length=160)
    department: str | None = Field(default=None, max_length=120)
    workplace: str | None = Field(default=None, max_length=180)
    responsibilities: list[str] | None = None
    work_schedule: dict[str, Any] | None = None
    approved_permissions: list[str] | None = None
    data_scope: dict[str, Any] | None = None


def _require_owner_or_admin(identity: CurrentIdentity) -> None:
    if identity.user.role not in {UserRole.OWNER, UserRole.ADMIN} and not identity.user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Seul le propriétaire ou un administrateur autorisé peut gérer les collaborateurs.",
        )


def _sanitize_grants(raw: list[str]) -> list[str]:
    return sorted({g.strip() for g in raw if g.strip() in _ALLOWED_GRANT_KEYS})


@router.get("/occupations")
def list_occupations(
    q: str = Query(default="", max_length=120),
    locale: str = Query(default="fr", max_length=12),
    limit: int = Query(default=30, ge=1, le=100),
    _identity: CurrentIdentity = Depends(get_current_identity),
) -> dict[str, Any]:
    return search_occupations(query=q, locale=locale, limit=limit)


@router.post("/analyze-role")
def analyze_role_endpoint(
    payload: AnalyzeRoleRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner_or_admin(identity)
    apply_tenant_rls(db, identity.user.company_id)
    company = db.get(Company, identity.user.company_id)
    return analyze_role_with_ai(
        job_title=payload.job_title,
        sector_code=(company.sector_code or "custom") if company else "custom",
        country=(company.country or "CA") if company else "CA",
        language=payload.language or ((company.preferred_language or "fr") if company else "fr"),
        department=payload.department,
        workplace=payload.workplace,
        responsibilities=payload.responsibilities,
        force_ai=payload.use_ai,
    )


@router.get("/my-workspace")
def get_my_workspace(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apply_tenant_rls(db, identity.user.company_id)
    return resolve_user_workspace(db, identity.user)


@router.get("/collaborators")
def list_collaborators(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_owner_or_admin(identity)
    apply_tenant_rls(db, identity.user.company_id)
    cid = identity.user.company_id
    users = db.scalars(
        select(User).where(User.company_id == cid).order_by(User.created_at.asc())
    ).all()
    profiles = {
        str(p.user_id): p
        for p in db.scalars(select(EmployeeWorkspaceProfile).where(EmployeeWorkspaceProfile.company_id == cid)).all()
    }
    invitations = db.scalars(
        select(EmployeeInvitation)
        .where(
            EmployeeInvitation.company_id == cid,
            EmployeeInvitation.accepted_at.is_(None),
            EmployeeInvitation.revoked_at.is_(None),
        )
        .order_by(EmployeeInvitation.created_at.desc())
    ).all()
    return {
        "members": [
            {
                "id": str(u.id),
                "first_name": u.first_name,
                "last_name": u.last_name,
                "email": u.email,
                "role": u.role.value,
                "job_title": (profiles[str(u.id)].job_title if str(u.id) in profiles else u.job_title),
                "department": (profiles[str(u.id)].department if str(u.id) in profiles else u.department),
                "workplace": (profiles[str(u.id)].workplace if str(u.id) in profiles else None),
                "is_active": bool(u.is_active),
                "must_change_password": bool(getattr(u, "must_change_password", False)),
                "permission_grants": u.permission_grants,
                "responsibilities": (profiles[str(u.id)].responsibilities_json if str(u.id) in profiles else []),
                "workspace_home": (
                    (profiles[str(u.id)].workspace_layout_json or {}).get("home_label")
                    if str(u.id) in profiles
                    else None
                ),
            }
            for u in users
        ],
        "pending_invitations": [
            {
                "id": str(inv.id),
                "email": inv.email,
                "first_name": inv.first_name,
                "last_name": inv.last_name,
                "job_title": inv.job_title,
                "department": inv.department,
                "role": inv.role,
                "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
            }
            for inv in invitations
        ],
    }


@router.post("/collaborators", status_code=status.HTTP_201_CREATED)
def create_collaborator_invitation(
    payload: CreateCollaboratorInviteRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a secure single-use invitation with owner-approved permissions & workspace profile."""
    import json as _json

    _require_owner_or_admin(identity)
    apply_tenant_rls(db, identity.user.company_id)
    cid = identity.user.company_id
    clean_email = payload.email.strip().lower()
    if "@" not in clean_email or "." not in clean_email.split("@", 1)[-1]:
        raise HTTPException(status_code=422, detail="Adresse courriel invalide.")

    # Enforce subscription seat quota server-side
    try:
        PlanLimitsService(db).ensure_user_capacity(cid, adding=1)
    except PlanLimitReached as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    existing = db.scalar(select(User).where(User.email == clean_email))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Un compte existe déjà avec cette adresse courriel.")

    # Never allow non-owner to create OWNER accounts; job title NEVER elevates role!
    target_role = payload.role.strip().lower() if payload.role else "user"
    if target_role not in {"user", "analyst", "manager", "admin"}:
        target_role = "user"
    if target_role == "admin" and identity.user.role != UserRole.OWNER:
        raise HTTPException(status_code=403, detail="Seul le propriétaire peut inviter un administrateur.")

    company = db.get(Company, cid)
    proposal = analyze_role(
        job_title=payload.job_title,
        sector_code=(company.sector_code or "custom") if company else "custom",
        country=(company.country or "CA") if company else "CA",
        language=(company.preferred_language or "fr") if company else "fr",
        department=payload.department,
        workplace=payload.workplace,
        responsibilities=payload.responsibilities,
    )

    # STRICT: Only explicitly owner-approved permissions are persisted!
    approved_grants = _sanitize_grants(payload.approved_permissions)
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    raw_code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
    code_salt = secrets.token_hex(8)
    code_hash = hashlib.sha256(f"{code_salt}:{raw_code}".encode("utf-8")).hexdigest()

    now = datetime.now(timezone.utc)
    inv = EmployeeInvitation(
        id=uuid4(),
        company_id=cid,
        invited_by_user_id=identity.user.id,
        email=clean_email,
        role=target_role,
        job_title=payload.job_title.strip()[:160],
        department=(payload.department or "").strip()[:120] or None,
        permission_grants=_json.dumps(approved_grants),
        token_hash=token_hash,
        code_hash=code_hash,
        code_salt=code_salt,
        failed_attempts=0,
        expires_at=now + timedelta(days=7),
        first_name=payload.first_name.strip()[:100],
        last_name=payload.last_name.strip()[:100],
        occupation_code=(payload.occupation_code or "").strip()[:64] or None,
        workplace=(payload.workplace or "").strip()[:180] or None,
        manager_user_id=payload.manager_user_id,
        responsibilities_json=list(payload.responsibilities or []),
        recurring_missions_json=list(payload.recurring_missions or proposal["recurring_missions"]),
        work_schedule_json=dict(payload.work_schedule or {}),
        data_scope_json=dict(payload.data_scope or {"scope": "own_assigned"}),
        workspace_profile_json=proposal,
    )
    db.add(inv)
    db.commit()

    # Never log/store plaintext password. Return one-time setup link/code solely to the inviting owner at creation.
    return {
        "invitation_id": str(inv.id),
        "email": inv.email,
        "job_title": inv.job_title,
        "role": inv.role,
        "approved_permissions": approved_grants,
        "expires_at": inv.expires_at.isoformat(),
        "setup_code": raw_code,
        "setup_token": raw_token,
        "accept_url": f"/accept-invite?token={raw_token}",
        "workspace_preview": proposal,
        "must_set_personal_password": True,
    }


@router.patch("/collaborators/{user_id}/profile")
def update_collaborator_profile(
    user_id: UUID,
    payload: UpdateCollaboratorProfileRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    import json as _json

    _require_owner_or_admin(identity)
    apply_tenant_rls(db, identity.user.company_id)
    target = db.scalar(
        select(User).where(User.id == user_id, User.company_id == identity.user.company_id)
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Collaborateur introuvable.")
    if target.role == UserRole.OWNER and identity.user.role != UserRole.OWNER:
        raise HTTPException(status_code=403, detail="Impossible de modifier le compte propriétaire.")

    profile = db.scalar(
        select(EmployeeWorkspaceProfile).where(
            EmployeeWorkspaceProfile.company_id == identity.user.company_id,
            EmployeeWorkspaceProfile.user_id == target.id,
        )
    )
    if profile is None:
        profile = EmployeeWorkspaceProfile(
            id=uuid4(),
            company_id=identity.user.company_id,
            user_id=target.id,
            job_title=payload.job_title or target.job_title,
        )
        db.add(profile)

    if payload.job_title is not None:
        profile.job_title = payload.job_title.strip()[:160]
        target.job_title = profile.job_title
    if payload.department is not None:
        profile.department = payload.department.strip()[:120] or None
        target.department = profile.department
    if payload.workplace is not None:
        profile.workplace = payload.workplace.strip()[:180] or None
    if payload.responsibilities is not None:
        profile.responsibilities_json = list(payload.responsibilities)
    if payload.work_schedule is not None:
        profile.work_schedule_json = dict(payload.work_schedule)
    if payload.data_scope is not None:
        profile.data_scope_json = dict(payload.data_scope)
    if payload.approved_permissions is not None:
        target.permission_grants = _json.dumps(_sanitize_grants(payload.approved_permissions))
        profile.approved_by_user_id = identity.user.id
        profile.approved_at = datetime.now(timezone.utc)

    company = db.get(Company, identity.user.company_id)
    profile.workspace_layout_json = analyze_role(
        job_title=profile.job_title,
        sector_code=(company.sector_code or "custom") if company else "custom",
        country=(company.country or "CA") if company else "CA",
        language=(company.preferred_language or "fr") if company else "fr",
        department=profile.department,
        workplace=profile.workplace,
        responsibilities=list(profile.responsibilities_json or []),
    )
    db.commit()
    return resolve_user_workspace(db, target)


@router.post("/collaborators/{user_id}/revoke")
def revoke_collaborator(
    user_id: UUID,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Immediately disable collaborator access and revoke all active sessions."""
    _require_owner_or_admin(identity)
    apply_tenant_rls(db, identity.user.company_id)
    target = db.scalar(
        select(User).where(User.id == user_id, User.company_id == identity.user.company_id)
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Collaborateur introuvable.")
    if target.role == UserRole.OWNER:
        raise HTTPException(status_code=403, detail="Le compte propriétaire ne peut pas être révoqué.")
    now = datetime.now(timezone.utc)
    target.is_active = False
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == target.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
    return {"revoked": True, "user_id": str(target.id), "revoked_at": now.isoformat()}
