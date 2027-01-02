"""Transactional building blocks, disabled until central auth mandate checks exist.

The invitation helper creates only an explicitly external, read-only affiliation.
The future HTTP layer must authenticate each actor, bind tenant scope, enforce
RLS, write audit events and commit/rollback. No general session is issued.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from uuid import UUID

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.core.platform_privacy import is_platform_operator
from backend.app.models.base import UserRole
from backend.app.models.company_membership import CompanyMembership
from backend.app.models.finance_accountant_mandate import FinanceAccountantMandate as Mandate, FinanceCPAEvent
from backend.app.models.user import User
from backend.app.services.finance_cpa_policy import AccountantMandate, CPA_READ_PERMISSIONS, mandate_permissions, validate_mandate_terms
from backend.app.services.tenant_rls import apply_tenant_rls


def _audit(db: Session, *, company_id: UUID, mandate_id: UUID, actor_id: UUID,
           action: str, now: datetime, period_id: UUID | None = None) -> None:
    db.add(FinanceCPAEvent(company_id=company_id, mandate_id=mandate_id, actor_id=actor_id,
        action=action, occurred_at=now, period_id=period_id))
    db.flush()


def _aware(value: datetime | None) -> datetime | None:
    # SQLite drops the timezone marker on read; PostgreSQL stores timestamptz.
    return value if value is None or value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _policy(row: Mandate) -> AccountantMandate:
    raw = json.loads(row.permissions_json)
    if not isinstance(raw, list) or any(not isinstance(p, str) for p in raw):
        raise ValueError("invalid_mandate_permissions")
    start, end = _aware(row.starts_at), _aware(row.expires_at)
    if start is None or end is None:
        raise ValueError("invalid_mandate_dates")
    return AccountantMandate(row.company_id, row.user_id, row.owner_id, start, end,
                             _aware(row.accepted_at), _aware(row.revoked_at), frozenset(raw))


def _actor(db: Session, uid: UUID) -> User:
    actor = db.get(User, uid, populate_existing=True)
    if actor is None or not actor.is_active or actor.email_verified_at is None or is_platform_operator(actor):
        raise ValueError("mandate_access_denied")
    return actor


def _owner(db: Session, company_id: UUID, uid: UUID) -> User:
    actor = _actor(db, uid)
    if (actor.company_id != company_id or actor.role != UserRole.OWNER
            or not {"users:manage", "accounting:read"}.issubset(effective_permissions(actor))):
        raise ValueError("mandate_access_denied")
    membership = db.scalar(select(CompanyMembership).where(
        CompanyMembership.company_id == company_id, CompanyMembership.user_id == uid,
    ))
    if membership is not None and (not membership.is_active or membership.is_external_accountant):
        raise ValueError("mandate_access_denied")
    return actor


def _require_paid_target(db: Session, company_id: UUID) -> None:
    """Use the same commercial eligibility as ordinary accounting access.

    External accountants must not access an expired client's paid modules just
    because their own session is active. No billing state is returned to them.
    This executes only within the explicitly authorized target tenant scope.
    """
    from backend.app.dependencies.subscription import ALLOWED_SUBSCRIPTION_STATUSES
    from backend.app.models.billing import BillingAccount
    status = db.scalar(select(BillingAccount.status).where(BillingAccount.company_id == company_id))
    if status is None or status.strip().lower() not in ALLOWED_SUBSCRIPTION_STATUSES:
        raise ValueError("mandate_subscription_inactive")


def _scoped_member(db: Session, company_id: UUID, uid: UUID, permissions: frozenset[str] | None = None) -> CompanyMembership:
    _actor(db, uid)
    member = db.scalar(select(CompanyMembership).where(
        CompanyMembership.company_id == company_id, CompanyMembership.user_id == uid,
    ).with_for_update().execution_options(populate_existing=True))
    if (member is None or not member.is_active or member.role != UserRole.VIEWER
            or not member.permission_scope_initialized or not member.is_external_accountant):
        raise ValueError("mandate_membership_not_scoped")
    raw = json.loads(member.permission_grants or "null")
    if not isinstance(raw, list) or any(not isinstance(p, str) for p in raw) or not frozenset(raw) <= CPA_READ_PERMISSIONS or "accounting:read" not in raw or (permissions is not None and frozenset(raw) != permissions):
        raise ValueError("mandate_membership_not_scoped")
    return member


def issue_mandate(db: Session, *, company_id: UUID, owner_id: UUID, accountant_id: UUID,
                  starts_at: datetime, expires_at: datetime, permissions: frozenset[str],
                  request_key: str, now: datetime) -> Mandate:
    owner = _owner(db, company_id, owner_id)
    _require_paid_target(db, company_id)
    if not permissions <= frozenset(effective_permissions(owner)):
        raise ValueError("mandate_permission_not_held_by_owner")
    if not 1 <= len(request_key.strip()) <= 128 or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("mandate_request_invalid")
    proposed = AccountantMandate(company_id, accountant_id, owner_id, starts_at, expires_at, None, None, permissions)
    validate_mandate_terms(proposed)
    _scoped_member(db, company_id, accountant_id, permissions)
    previous = db.scalar(select(Mandate).where(Mandate.company_id == company_id, Mandate.request_key == request_key))
    if previous is not None:
        prior = _policy(previous)
        if (prior.company_id, prior.user_id, prior.owner_id, prior.starts_at, prior.expires_at, prior.permissions) != (
                proposed.company_id, proposed.user_id, proposed.owner_id, proposed.starts_at, proposed.expires_at, proposed.permissions):
            raise ValueError("mandate_idempotency_conflict")
        return previous
    if starts_at < now:
        raise ValueError("mandate_starts_in_past")
    active = db.scalar(select(Mandate.id).where(Mandate.company_id == company_id, Mandate.user_id == accountant_id,
        Mandate.revoked_at.is_(None), Mandate.expires_at > starts_at, Mandate.starts_at < expires_at).limit(1))
    if active is not None:
        raise ValueError("mandate_overlap")
    row = Mandate(company_id=company_id, owner_id=owner_id, user_id=accountant_id, request_key=request_key,
                  permissions_json=json.dumps(sorted(permissions)), starts_at=starts_at, expires_at=expires_at)
    db.add(row)
    db.flush()
    _audit(db,company_id=company_id,mandate_id=row.id,actor_id=owner_id,action="issued",now=now)
    return row


def invite_existing_accountant(db: Session, *, company_id: UUID, owner_id: UUID, accountant_id: UUID,
                               duration_days: int, request_key: str, now: datetime) -> Mandate:
    """Pending invite for an existing verified user; no credentials or general access.

    Explicit UUID is supplied by the owner via a future authenticated invitation
    flow. Never convert an existing staff membership into an external mandate.
    Not an HTTP endpoint; the caller must deliver the invite securely and audit.
    """
    _owner(db, company_id, owner_id)
    if type(duration_days) is not int or not 1 <= duration_days <= 365:
        raise ValueError("mandate_duration_invalid")
    if company_id == _actor(db, accountant_id).company_id or accountant_id == owner_id:
        raise ValueError("mandate_access_denied")
    permissions = frozenset({"accounting:read"})
    # Lock the existing account so simultaneous first invitations do not insert
    # duplicate membership. Only the intended client membership is queried.
    with db.begin_nested():
        db.scalar(select(User.id).where(User.id == accountant_id).with_for_update())
        member = db.scalar(select(CompanyMembership).where(
            CompanyMembership.company_id == company_id, CompanyMembership.user_id == accountant_id,
        ).with_for_update().execution_options(populate_existing=True))
        if member is None:
            db.add(CompanyMembership(company_id=company_id, user_id=accountant_id, role=UserRole.VIEWER,
                is_active=True, is_external_accountant=True, permission_scope_initialized=True,
                permission_grants=json.dumps(sorted(permissions))))
            db.flush()
        else:
            _scoped_member(db, company_id, accountant_id, permissions)
        existing = db.scalar(select(Mandate).where(Mandate.company_id == company_id, Mandate.request_key == request_key))
        # Replays use the original start instant, not a new invitation window.
        starts_at = _policy(existing).starts_at if existing is not None else now
        return issue_mandate(db, company_id=company_id, owner_id=owner_id, accountant_id=accountant_id,
            starts_at=starts_at, expires_at=starts_at+timedelta(days=duration_days), permissions=permissions, request_key=request_key, now=now)


def accept_mandate(db: Session, *, company_id: UUID, mandate_id: UUID, actor_id: UUID, now: datetime) -> Mandate:
    _scoped_member(db, company_id, actor_id)
    row = db.scalar(select(Mandate).where(Mandate.id == mandate_id, Mandate.company_id == company_id,
        Mandate.user_id == actor_id).with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise ValueError("mandate_not_found")
    policy = _policy(row)
    _scoped_member(db, company_id, actor_id, policy.permissions)
    if (now.tzinfo is None or now.utcoffset() is None or policy.revoked_at is not None
            or not policy.starts_at <= now < policy.expires_at):
        raise ValueError("mandate_not_accepting")
    if row.accepted_at is None:
        row.accepted_at = now
        db.flush()
        _audit(db,company_id=company_id,mandate_id=row.id,actor_id=actor_id,action="accepted",now=now)
    return row


def revoke_mandate(db: Session, *, company_id: UUID, mandate_id: UUID, owner_id: UUID, now: datetime) -> Mandate:
    _owner(db, company_id, owner_id)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("mandate_utc_instant_required")
    row = db.scalar(select(Mandate).where(Mandate.id == mandate_id, Mandate.company_id == company_id)
        .with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise ValueError("mandate_not_found")
    if row.revoked_at is None:
        row.revoked_at, row.revoked_by = now, owner_id
        db.flush()
        _audit(db,company_id=company_id,mandate_id=row.id,actor_id=owner_id,action="revoked",now=now)
    return row


def list_owner_mandates(db: Session, *, company_id: UUID, owner_id: UUID, now: datetime,
                        offset: int = 0, limit: int = 25) -> dict:
    """Only the verified client owner may list their own company's explicit mandates.

    No cross-company lookup or user directory enumeration. Expired and revoked
    records remain visible for audit; module entitlement is not required to revoke.
    """
    _owner(db, company_id, owner_id)
    if db.new or db.dirty or db.deleted or now.tzinfo is None or now.utcoffset() is None or not 1 <= limit <= 50 or offset < 0:
        raise ValueError("mandate_access_denied")
    rows = db.scalars(select(Mandate).where(Mandate.company_id == company_id)
        .order_by(Mandate.created_at.desc(), Mandate.id.desc()).offset(offset).limit(limit+1)).all()
    items = []
    for row in rows[:limit]:
        policy = _policy(row)
        state = "revoked" if policy.revoked_at is not None else "expired" if now >= policy.expires_at else "scheduled" if now < policy.starts_at else "pending" if policy.accepted_at is None else "accepted"
        items.append({"company_id": str(company_id), "mandate_id": str(row.id), "accountant_id": str(row.user_id),
                      "starts_at": policy.starts_at.isoformat(), "expires_at": policy.expires_at.isoformat(), "state": state})
    return {"items": items, "offset": offset, "limit": limit, "has_more": len(rows) > limit}


def evaluate_mandate(db: Session, *, company_id: UUID, mandate_id: UUID, actor_id: UUID,
                     now: datetime) -> frozenset[str]:
    try:
        _scoped_member(db, company_id, actor_id)
        row = db.scalar(select(Mandate).where(Mandate.id == mandate_id, Mandate.company_id == company_id,
            Mandate.user_id == actor_id).with_for_update().execution_options(populate_existing=True))
        if row is None:
            return frozenset()
        policy = _policy(row)
        _scoped_member(db, company_id, actor_id, policy.permissions)
        return mandate_permissions(policy, actor_id=actor_id, company_id=company_id, now=now,
            membership_active=True, user_active=True, is_platform_operator=False)
    except (TypeError, ValueError):
        return frozenset()


def accept_portal_invitation(db: Session, *, source_company_id: UUID, company_id: UUID,
                             actor_id: UUID, mandate_id: UUID, now: datetime) -> Mandate:
    """Accept only an explicit invitation as the existing, verified recipient."""
    if db.new or db.dirty or db.deleted or source_company_id == company_id:
        raise ValueError("mandate_access_denied")
    actor = _actor(db, actor_id)
    if actor.company_id != source_company_id:
        raise ValueError("mandate_access_denied")
    source_member = db.scalar(select(CompanyMembership).where(CompanyMembership.company_id == source_company_id,
        CompanyMembership.user_id == actor_id).execution_options(populate_existing=True))
    if source_member is not None and (not source_member.is_active or source_member.is_external_accountant):
        raise ValueError("mandate_access_denied")
    _scoped_member(db, company_id, actor_id)
    try:
        with db.begin_nested():
            apply_tenant_rls(db, company_id, bypass=False)
            row = accept_mandate(db, company_id=company_id, mandate_id=mandate_id, actor_id=actor_id, now=now)
        return row
    finally:
        apply_tenant_rls(db, source_company_id, bypass=False)


def list_portal_mandates(db: Session, *, source_company_id: UUID, actor_id: UUID,
                         now: datetime, offset: int = 0, limit: int = 25) -> dict:
    """Bounded list of the recipient's explicit external affiliations only.

    A pending invitation is visible to its recipient without providing any
    financial data. Each company is queried under its own RLS scope. The client
    must not equate an invitation listing with an active data-access grant.
    """
    from backend.app.models.company import Company
    if db.new or db.dirty or db.deleted or not 1 <= limit <= 50 or offset < 0:
        raise ValueError("mandate_access_denied")
    actor = _actor(db, actor_id)
    if actor.company_id != source_company_id or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("mandate_access_denied")
    source_member = db.scalar(select(CompanyMembership).where(CompanyMembership.company_id == source_company_id,
        CompanyMembership.user_id == actor_id).execution_options(populate_existing=True))
    if source_member is not None and (not source_member.is_active or source_member.is_external_accountant):
        raise ValueError("mandate_access_denied")
    targets = db.scalars(select(CompanyMembership.company_id).where(CompanyMembership.user_id==actor_id,
        CompanyMembership.is_external_accountant.is_(True),CompanyMembership.is_active.is_(True),
        CompanyMembership.company_id!=source_company_id).order_by(CompanyMembership.company_id).offset(offset).limit(limit+1)).all()
    items=[]
    for cid in targets[:limit]:
        try:
            _scoped_member(db,cid,actor_id)
        except (TypeError,ValueError):
            continue
        try:
            with db.begin_nested():
                apply_tenant_rls(db,cid,bypass=False)
                # A newly issued future mandate must not hide a currently
                # usable (or currently awaiting acceptance) mandate.
                priority = case(
                    ((Mandate.revoked_at.is_(None)) & (Mandate.starts_at <= now) & (Mandate.expires_at > now), 0),
                    ((Mandate.revoked_at.is_(None)) & (Mandate.starts_at > now), 1),
                    else_=2,
                )
                row=db.scalar(select(Mandate).where(Mandate.company_id==cid,Mandate.user_id==actor_id)
                    .order_by(priority, Mandate.created_at.desc(), Mandate.id.desc()).limit(1))
                if row is None:
                    continue
                policy=_policy(row)
                company=db.get(Company,cid,populate_existing=True)
                if company is None:
                    continue
                state="revoked" if policy.revoked_at is not None else "expired" if now>=policy.expires_at else "scheduled" if now<policy.starts_at else "pending" if policy.accepted_at is None else "accepted"
                items.append({"company_id":str(cid),"company_name":company.name,"mandate_id":str(row.id),
                    "starts_at":policy.starts_at.isoformat(),"expires_at":policy.expires_at.isoformat(),"state":state})
        finally:
            apply_tenant_rls(db,source_company_id,bypass=False)
    return {"items":items,"offset":offset,"limit":limit,"has_more":len(targets)>limit}


@contextmanager
def _portal_accounting_scope(db: Session, *, source_company_id: UUID, company_id: UUID,
                             actor_id: UUID, mandate_id: UUID, now: datetime):
    """Revalidate the read-only mandate while scoped to the target tenant."""
    from backend.app.services.module_entitlement_service import ModuleEntitlementService
    from shared.ai_engine.contracts import TenantContext

    if db.new or db.dirty or db.deleted or source_company_id == company_id:
        raise ValueError("mandate_access_denied")
    actor = _actor(db, actor_id)
    if actor.company_id != source_company_id:
        raise ValueError("mandate_access_denied")
    source_member = db.scalar(select(CompanyMembership).where(
        CompanyMembership.company_id == source_company_id,
        CompanyMembership.user_id == actor_id).execution_options(populate_existing=True))
    if source_member is not None and (not source_member.is_active or source_member.is_external_accountant):
        raise ValueError("mandate_access_denied")
    _scoped_member(db, company_id, actor_id)
    try:
        # Savepoint prevents a report SQL error from poisoning source scope.
        with db.begin_nested():
            apply_tenant_rls(db, company_id, bypass=False)
            rights = evaluate_mandate(db, company_id=company_id, mandate_id=mandate_id, actor_id=actor_id, now=now)
            if "accounting:read" not in rights:
                raise ValueError("mandate_access_denied")
            _require_paid_target(db, company_id)
            if not ModuleEntitlementService(db).can_use_module(TenantContext(company_id=company_id, user_id=actor_id), "accounting"):
                raise ValueError("mandate_module_inactive")
            yield
    finally:
        apply_tenant_rls(db, source_company_id, bypass=False)


def read_portal_movements(db: Session, *, source_company_id: UUID, company_id: UUID,
                          actor_id: UUID, mandate_id: UUID, period_id: UUID, now: datetime) -> dict:
    """Dedicated bounded report; never issues a general tenant session."""
    from backend.app.services.finance_journal_reports import financial_movements
    with _portal_accounting_scope(db,source_company_id=source_company_id,company_id=company_id,
                                  actor_id=actor_id,mandate_id=mandate_id,now=now):
        report=financial_movements(db,company_id=company_id,period_id=period_id)
        _audit(db,company_id=company_id,mandate_id=mandate_id,actor_id=actor_id,
               action="report_read",now=now,period_id=period_id)
        return report


def list_portal_periods(db: Session, *, source_company_id: UUID, company_id: UUID,
                        actor_id: UUID, mandate_id: UUID, now: datetime,
                        offset: int = 0, limit: int = 25) -> dict:
    """Discover only the authorized tenant's accounting periods, not its raw data."""
    from backend.app.models.finance_journal import FinanceJournalPeriod
    if not 1 <= limit <= 50 or offset < 0:
        raise ValueError("mandate_access_denied")
    with _portal_accounting_scope(db,source_company_id=source_company_id,company_id=company_id,
                                  actor_id=actor_id,mandate_id=mandate_id,now=now):
        rows=db.scalars(select(FinanceJournalPeriod).where(FinanceJournalPeriod.company_id==company_id)
            .order_by(FinanceJournalPeriod.period_start.desc(),FinanceJournalPeriod.id.desc())
            .offset(offset).limit(limit+1)).all()
        _audit(db,company_id=company_id,mandate_id=mandate_id,actor_id=actor_id,
               action="periods_read",now=now)
        return {"items":[{"id":str(row.id),"starts_on":row.period_start.isoformat(),
            "ends_on":row.period_end.isoformat(),"closed":row.closed,"currency":row.currency}
            for row in rows[:limit]],"offset":offset,"limit":limit,"has_more":len(rows)>limit}
