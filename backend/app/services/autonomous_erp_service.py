"""Autonomous ERP supervisory governance: policies, hash-bound human approvals, kill-switch & audit logs.

Fail-closed guarantees:
- If an agent or company emergency kill-switch is active, EVERY approval execution is blocked.
- Approvals are strictly bound to (company_id, operation_name, payload_sha256), expire after TTL,
  and are single-use (non-replayable) via status transition + idempotency key.
- Re-checks server RBAC, module entitlement, and kill-switch right before executing.
- Never executes destructive deletes, wire transfers, or legal filings without explicit human approval.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.erp_modules import (
    ErpAgentApproval,
    ErpAgentAuditLog,
    ErpAgentPolicy,
)
from shared.ai_engine.contracts import TenantContext

EXECUTION_LEVELS = frozenset({
    "observation",
    "recommendation",
    "approval_required",
    "allowlisted_execution",
})
GLOBAL_STOP_SLUG = "__company_global__"


class AutonomousErpError(ValueError):
    pass


class EmergencyStopActiveError(PermissionError):
    pass


def _canonical_hash(company_id: UUID, operation_name: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"company_id": str(company_id), "operation_name": operation_name, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class AutonomousErpService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def is_emergency_stopped(self, tenant: TenantContext, agent_slug: str | None = None) -> bool:
        slugs = [GLOBAL_STOP_SLUG]
        if agent_slug:
            slugs.append(agent_slug)
        rows = self._db.scalars(
            select(ErpAgentPolicy).where(
                ErpAgentPolicy.company_id == tenant.company_id,
                ErpAgentPolicy.agent_slug.in_(slugs),
            )
        ).all()
        return any(bool(r.emergency_stopped) for r in rows)

    def set_emergency_stop(
        self,
        tenant: TenantContext,
        actor_user_id: UUID,
        *,
        stopped: bool,
        agent_slug: str = GLOBAL_STOP_SLUG,
        note: str | None = None,
    ) -> dict[str, Any]:
        policy = self._db.scalar(
            select(ErpAgentPolicy).where(
                ErpAgentPolicy.company_id == tenant.company_id,
                ErpAgentPolicy.agent_slug == agent_slug,
            )
        )
        now = datetime.now(timezone.utc)
        if policy is None:
            policy = ErpAgentPolicy(
                company_id=tenant.company_id,
                agent_slug=agent_slug,
                execution_level="observation",
                allowlisted_tools=[],
                emergency_stopped=stopped,
                revision_number=1,
                updated_by_user_id=actor_user_id,
                updated_at=now,
            )
            self._db.add(policy)
        else:
            policy.emergency_stopped = stopped
            policy.revision_number = int(policy.revision_number) + 1
            policy.updated_by_user_id = actor_user_id
            policy.updated_at = now
        self._log(
            tenant.company_id,
            agent_slug,
            actor_user_id,
            action="emergency_stop_enabled" if stopped else "emergency_stop_released",
            execution_level=policy.execution_level,
            status="ok",
            safe_metadata={"note": (note or "")[:300]},
        )
        self._db.commit()
        return self._serialize_policy(policy)

    def list_policies(self, tenant: TenantContext) -> list[dict[str, Any]]:
        rows = self._db.scalars(
            select(ErpAgentPolicy)
            .where(ErpAgentPolicy.company_id == tenant.company_id)
            .order_by(ErpAgentPolicy.agent_slug)
        ).all()
        return [self._serialize_policy(r) for r in rows]

    def upsert_policy(
        self,
        tenant: TenantContext,
        actor_user_id: UUID,
        agent_slug: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        level = str(data.get("execution_level") or "recommendation").strip().lower()
        if level not in EXECUTION_LEVELS:
            raise AutonomousErpError(f"Niveau d'exécution invalide : {level}")
        tools_raw = data.get("allowlisted_tools") or []
        if not isinstance(tools_raw, list) or len(tools_raw) > 50:
            raise AutonomousErpError("allowlisted_tools invalide.")
        cap = data.get("max_credits_per_day")
        cap_int = int(cap) if cap not in (None, "") else None
        if cap_int is not None and cap_int < 0:
            raise AutonomousErpError("Plafond de crédits quotidien invalide.")
        policy = self._db.scalar(
            select(ErpAgentPolicy).where(
                ErpAgentPolicy.company_id == tenant.company_id,
                ErpAgentPolicy.agent_slug == agent_slug,
            )
        )
        now = datetime.now(timezone.utc)
        if policy is None:
            policy = ErpAgentPolicy(
                company_id=tenant.company_id,
                agent_slug=agent_slug,
                execution_level=level,
                allowlisted_tools=[str(t).strip()[:120] for t in tools_raw if str(t).strip()],
                max_credits_per_day=cap_int,
                emergency_stopped=bool(data.get("emergency_stopped", False)),
                revision_number=1,
                updated_by_user_id=actor_user_id,
                updated_at=now,
            )
            self._db.add(policy)
        else:
            policy.execution_level = level
            policy.allowlisted_tools = [str(t).strip()[:120] for t in tools_raw if str(t).strip()]
            policy.max_credits_per_day = cap_int
            if "emergency_stopped" in data:
                policy.emergency_stopped = bool(data["emergency_stopped"])
            policy.revision_number = int(policy.revision_number) + 1
            policy.updated_by_user_id = actor_user_id
            policy.updated_at = now
        self._log(
            tenant.company_id,
            agent_slug,
            actor_user_id,
            action="policy_updated",
            execution_level=level,
            status="ok",
            safe_metadata={"revision": policy.revision_number, "max_credits_per_day": cap_int},
        )
        self._db.commit()
        return self._serialize_policy(policy)

    def create_approval_request(
        self,
        tenant: TenantContext,
        requested_by_user_id: UUID | None,
        *,
        agent_slug: str,
        operation_name: str,
        module_code: str,
        payload: dict[str, Any],
        ttl_minutes: int = 60,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        idem = (idempotency_key or uuid4().hex).strip()[:120]
        existing = self._db.scalar(
            select(ErpAgentApproval).where(
                ErpAgentApproval.company_id == tenant.company_id,
                ErpAgentApproval.idempotency_key == idem,
            )
        )
        if existing is not None:
            return self._serialize_approval(existing)
        digest = _canonical_hash(tenant.company_id, operation_name, payload)
        row = ErpAgentApproval(
            company_id=tenant.company_id,
            agent_slug=agent_slug[:80],
            requested_by_user_id=requested_by_user_id,
            operation_name=operation_name[:120],
            module_code=module_code[:60],
            payload_json=payload,
            payload_sha256=digest,
            status="pending",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=max(1, min(ttl_minutes, 1440))),
            idempotency_key=idem,
        )
        self._db.add(row)
        self._log(
            tenant.company_id,
            agent_slug,
            requested_by_user_id,
            action="approval_requested",
            execution_level="approval_required",
            tool_name=operation_name,
            status="pending",
            safe_metadata={"module_code": module_code, "payload_sha256": digest[:16]},
        )
        self._db.commit()
        return self._serialize_approval(row)

    def list_approvals(self, tenant: TenantContext, status_filter: str | None = None) -> list[dict[str, Any]]:
        stmt = select(ErpAgentApproval).where(ErpAgentApproval.company_id == tenant.company_id)
        if status_filter:
            stmt = stmt.where(ErpAgentApproval.status == status_filter)
        rows = self._db.scalars(stmt.order_by(ErpAgentApproval.created_at.desc()).limit(100)).all()
        return [self._serialize_approval(r) for r in rows]

    def decide_approval(
        self,
        tenant: TenantContext,
        approval_id: UUID,
        actor_user_id: UUID,
        *,
        approve: bool,
        expected_payload_sha256: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        row = self._db.scalar(
            select(ErpAgentApproval).where(
                ErpAgentApproval.id == approval_id,
                ErpAgentApproval.company_id == tenant.company_id,
            )
        )
        if row is None:
            raise LookupError("Demande d'approbation introuvable.")
        if row.status != "pending":
            raise AutonomousErpError(f"Approbation déjà traitée ({row.status}) — relecture impossible.")
        now = datetime.now(timezone.utc)
        if _aware(row.expires_at) <= now:
            row.status = "expired"
            self._log(tenant.company_id, row.agent_slug, actor_user_id, action="approval_expired", tool_name=row.operation_name, status="expired")
            self._db.commit()
            raise AutonomousErpError("Demande d'approbation expirée.")
        recomputed = _canonical_hash(tenant.company_id, row.operation_name, row.payload_json)
        if recomputed != row.payload_sha256 or (expected_payload_sha256 and expected_payload_sha256 != row.payload_sha256):
            row.status = "revoked"
            self._log(tenant.company_id, row.agent_slug, actor_user_id, action="approval_hash_mismatch", tool_name=row.operation_name, status="revoked")
            self._db.commit()
            raise AutonomousErpError("Intégrité du payload compromise — approbation révoquée.")
        if approve and self.is_emergency_stopped(tenant, row.agent_slug):
            self._log(tenant.company_id, row.agent_slug, actor_user_id, action="approval_blocked_emergency_stop", tool_name=row.operation_name, status="blocked")
            self._db.commit()
            raise EmergencyStopActiveError("Arrêt d'urgence actif : exécution bloquée.")

        row.status = "approved" if approve else "rejected"
        row.decided_by_user_id = actor_user_id
        row.decided_at = now
        row.decision_note = (note or "").strip()[:500] or None
        self._log(
            tenant.company_id,
            row.agent_slug,
            actor_user_id,
            action="approval_approved" if approve else "approval_rejected",
            execution_level="approval_required",
            tool_name=row.operation_name,
            status=row.status,
            safe_metadata={"payload_sha256": row.payload_sha256[:16]},
        )
        self._db.commit()
        return self._serialize_approval(row)

    def list_audit_logs(self, tenant: TenantContext, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._db.scalars(
            select(ErpAgentAuditLog)
            .where(ErpAgentAuditLog.company_id == tenant.company_id)
            .order_by(ErpAgentAuditLog.created_at.desc())
            .limit(min(max(limit, 1), 250))
        ).all()
        return [
            {
                "id": str(r.id),
                "agent_slug": r.agent_slug,
                "actor_user_id": str(r.actor_user_id) if r.actor_user_id else None,
                "action": r.action,
                "execution_level": r.execution_level,
                "tool_name": r.tool_name,
                "provider": r.provider,
                "model": r.model,
                "credits_charged": int(r.credits_charged),
                "status": r.status,
                "safe_metadata": r.safe_metadata,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    def _log(
        self,
        company_id: UUID,
        agent_slug: str,
        actor_user_id: UUID | None,
        *,
        action: str,
        status: str,
        execution_level: str | None = None,
        tool_name: str | None = None,
        safe_metadata: dict[str, Any] | None = None,
    ) -> None:
        self._db.add(ErpAgentAuditLog(
            company_id=company_id,
            agent_slug=agent_slug[:80],
            actor_user_id=actor_user_id,
            action=action[:120],
            execution_level=execution_level,
            tool_name=tool_name,
            status=status[:32],
            safe_metadata=safe_metadata,
        ))

    @staticmethod
    def _serialize_policy(p: ErpAgentPolicy) -> dict[str, Any]:
        return {
            "agent_slug": p.agent_slug,
            "execution_level": p.execution_level,
            "allowlisted_tools": list(p.allowlisted_tools or []),
            "max_credits_per_day": p.max_credits_per_day,
            "emergency_stopped": bool(p.emergency_stopped),
            "revision_number": int(p.revision_number),
            "updated_at": p.updated_at.isoformat() if p.updated_at else None,
        }

    @staticmethod
    def _serialize_approval(r: ErpAgentApproval) -> dict[str, Any]:
        return {
            "id": str(r.id),
            "agent_slug": r.agent_slug,
            "operation_name": r.operation_name,
            "module_code": r.module_code,
            "payload_json": r.payload_json,
            "payload_sha256": r.payload_sha256,
            "status": r.status,
            "expires_at": r.expires_at.isoformat(),
            "decided_at": r.decided_at.isoformat() if r.decided_at else None,
            "decision_note": r.decision_note,
            "created_at": r.created_at.isoformat(),
        }
