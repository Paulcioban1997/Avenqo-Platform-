"""Catalogue des agents réellement enregistrés + gouvernance Autonomous ERP (policies, approbations, arrêt d'urgence)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.assistants.registry import AssistantRegistry, agent_entitlements
from backend.app.core.permission_grants import effective_permissions
from backend.app.database import get_db
from backend.app.dependencies.assistants import get_assistant_registry
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context, require_permission
from backend.app.services.autonomous_erp_service import (
    AutonomousErpError,
    AutonomousErpService,
    EmergencyStopActiveError,
    GLOBAL_STOP_SLUG,
)
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/agents", tags=["agents"], dependencies=[Depends(require_permission("ai:use"))])


def _require_agents_manage(identity: CurrentIdentity = Depends(get_current_identity)) -> CurrentIdentity:
    if "agents:manage" not in effective_permissions(identity.user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission de gestion des agents requise")
    return identity


@router.get("")
def list_agents(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    registry: AssistantRegistry = Depends(get_assistant_registry),
) -> dict:
    active = frozenset(ModuleEntitlementService(db).get_active_modules(tenant))
    authorized = registry.list_authorized(active)
    authorized_slugs = {item.slug for item in authorized}
    gov = AutonomousErpService(db)
    policies = {p["agent_slug"]: p for p in gov.list_policies(tenant)}
    global_stopped = gov.is_emergency_stopped(tenant)
    return {
        "active_modules": sorted(active),
        "emergency_stopped": global_stopped,
        "agents": [
            {
                "slug": item.slug,
                "name_key": item.name_key,
                "status": item.status.value,
                "module_code": item.module_code,
                "executable": item.status.is_executable and not global_stopped and not policies.get(item.slug, {}).get("emergency_stopped", False),
                "execution_level": policies.get(item.slug, {}).get("execution_level", "recommendation"),
                "emergency_stopped": bool(policies.get(item.slug, {}).get("emergency_stopped", False)),
                "max_credits_per_day": policies.get(item.slug, {}).get("max_credits_per_day"),
            }
            for item in authorized
        ],
        "unavailable_agents": [
            {
                "slug": item.slug,
                "name_key": item.name_key,
                "reason": "module_inactive",
                "required": sorted(agent_entitlements(item)),
            }
            for item in registry.list_available()
            if item.slug not in authorized_slugs
        ],
    }


@router.get("/policies")
def list_agent_policies(
    identity: CurrentIdentity = Depends(_require_agents_manage),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {"policies": AutonomousErpService(db).list_policies(TenantContext(identity.user.company_id))}


@router.put("/policies/{agent_slug}")
def upsert_agent_policy(
    agent_slug: str,
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(_require_agents_manage),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return AutonomousErpService(db).upsert_policy(
            TenantContext(identity.user.company_id), identity.user.id, agent_slug, payload
        )
    except AutonomousErpError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/emergency-stop")
def toggle_emergency_stop(
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(_require_agents_manage),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stopped = bool(payload.get("stopped", True))
    agent_slug = str(payload.get("agent_slug") or GLOBAL_STOP_SLUG).strip()[:80]
    note = str(payload.get("note") or "")[:300] or None
    return AutonomousErpService(db).set_emergency_stop(
        TenantContext(identity.user.company_id),
        identity.user.id,
        stopped=stopped,
        agent_slug=agent_slug,
        note=note,
    )


@router.get("/approvals")
def list_approvals(
    status_filter: str | None = Query(default=None, alias="status"),
    identity: CurrentIdentity = Depends(_require_agents_manage),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {"approvals": AutonomousErpService(db).list_approvals(TenantContext(identity.user.company_id), status_filter=status_filter)}


@router.post("/approvals/{approval_id}/approve")
def approve_agent_action(
    approval_id: UUID,
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(_require_agents_manage),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return AutonomousErpService(db).decide_approval(
            TenantContext(identity.user.company_id),
            approval_id,
            identity.user.id,
            approve=True,
            expected_payload_sha256=payload.get("payload_sha256"),
            note=payload.get("note"),
        )
    except EmergencyStopActiveError as exc:
        raise HTTPException(status_code=423, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AutonomousErpError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/approvals/{approval_id}/reject")
def reject_agent_action(
    approval_id: UUID,
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(_require_agents_manage),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return AutonomousErpService(db).decide_approval(
            TenantContext(identity.user.company_id),
            approval_id,
            identity.user.id,
            approve=False,
            expected_payload_sha256=payload.get("payload_sha256"),
            note=payload.get("note"),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AutonomousErpError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/audit-logs")
def list_agent_audit_logs(
    limit: int = Query(default=100, ge=1, le=250),
    identity: CurrentIdentity = Depends(_require_agents_manage),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {"audit_logs": AutonomousErpService(db).list_audit_logs(TenantContext(identity.user.company_id), limit=limit)}
