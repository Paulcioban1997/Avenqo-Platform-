"""Autonomous Account Settings, Branding Context, Data Export & Audited Deletion/Closure.

Endpoints (mounted under ``/api/v1/account``):
- ``GET /settings`` — Full persisted snapshot for the 10 Settings sections.
- ``PATCH /profile`` — Update user identity fields.
- ``PATCH /company`` — Update company profile fields (never modifies sector or plan).
- ``PUT /notifications`` — Persist boolean notification preferences in ``User.ui_preferences``.
- ``PUT /privacy`` — Persist AI data-access permissions in ``CompanyOnboarding.draft_payload``.
- ``POST /password`` — Change password with current-password verification & optional session revocation.
- ``POST /export`` — Download strictly tenant-scoped company export (JSON or CSV, zero secrets).
- ``POST /delete-user`` — Deactivate/delete the signed-in user (distinct from company closure).
- ``POST /close-company`` — Request audited company closure (OWNER only, platform tenants protected).
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from backend.app.core.security import hash_password, verify_password
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context, require_permission
from backend.app.dependencies.billing import get_billing_provider_optional
from backend.app.services.stripe_gateway import BillingProvider
from backend.app.models.audit_log import AuditLogEntry
from backend.app.schemas.billing import CHECKOUT_CONSENT_REVISION
from backend.app.models.auth_session import AuthSession
from backend.app.models.base import CompanyStatus, UserRole
from backend.app.models.billing import BillingAccount
from backend.app.models.company import Company
from backend.app.models.company_contract import CompanyContract
from backend.app.models.company_onboarding import CompanyOnboarding
from backend.app.models.dataset import Dataset
from backend.app.models.live_intelligence import LiveBusinessEvent
from backend.app.models.user import User
from backend.app.services.onboarding_service import OnboardingService
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/account", tags=["account"])

DEFAULT_NOTIFICATIONS: dict[str, bool] = {
    "transactions": True,
    "deliveries": True,
    "alerts": True,
    "appointments": True,
    "emails": True,
}

DEFAULT_PRIVACY: dict[str, Any] = {
    "ai_access_datasets": False,
    "ai_access_documents": False,
    "ai_access_transactions": False,
    "retention_days": 365,
}


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key="avenqo_access_token", path="/")
    response.delete_cookie(key="avenqo_refresh_token", path="/api/v1/auth")
    response.delete_cookie(key="avenqo_refresh_token", path="/")
    response.delete_cookie(key="avenqo_csrf", path="/")


def _get_or_create_onboarding(db: Session, company_id) -> CompanyOnboarding:
    record = db.scalar(select(CompanyOnboarding).where(CompanyOnboarding.company_id == company_id))
    if record is None:
        record = CompanyOnboarding(company_id=company_id, draft_payload={})
        db.add(record)
        db.flush()
    return record


def _safe_slug(name: str) -> str:
    cleaned = "".join(c.lower() if c.isalnum() else "-" for c in (name or "avenqo"))
    return "-".join(part for part in cleaned.split("-") if part)[:60] or "avenqo"


def _role_value(user: User) -> str:
    return str(getattr(user.role, "value", user.role)).lower()


class ProfileUpdateRequest(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, max_length=32)
    job_title: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=120)


class CompanyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    website: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=100)
    timezone: str | None = Field(default=None, max_length=100)
    billing_email: str | None = Field(default=None, max_length=255)
    public_description: str | None = Field(default=None, max_length=500)


class NotificationsUpdateRequest(BaseModel):
    transactions: bool = True
    deliveries: bool = True
    alerts: bool = True
    appointments: bool = True
    emails: bool = True


class MarketingConsentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    marketing_email: StrictBool
    marketing_sms: StrictBool


def _marketing_consents(db: Session, tenant: TenantContext, user: User) -> dict[str, bool]:
    # Read only this member's decisions in the active tenant. Historical
    # operational notification preferences never imply marketing opt-in.
    entry = db.scalar(
        select(AuditLogEntry).where(
            AuditLogEntry.company_id == tenant.company_id,
            AuditLogEntry.actor_user_id == user.id,
            AuditLogEntry.action.in_((
                "billing.checkout_consents_recorded", "account.marketing_consents_updated",
            )),
        ).order_by(AuditLogEntry.created_at.desc(), AuditLogEntry.id.desc()).limit(1)
    )
    values = entry.safe_metadata if entry is not None else {}
    return {
        "marketing_email": values.get("marketing_email") is True,
        "marketing_sms": values.get("marketing_sms") is True,
    }


class PrivacyUpdateRequest(BaseModel):
    ai_access_datasets: bool = False
    ai_access_documents: bool = False
    ai_access_transactions: bool = False
    retention_days: int = Field(default=365, ge=30, le=3650)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=10, max_length=256)
    revoke_other_sessions: bool = True


class DataExportRequest(BaseModel):
    format: Literal["json", "csv"] = "json"


class DeleteUserRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    confirmation_text: str = Field(min_length=1, max_length=32)


class CloseCompanyRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    confirmation_company_name: str = Field(min_length=1, max_length=255)
    confirm_consequences: bool = False


@router.get("/settings")
def get_account_settings(
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = identity.user
    company = db.get(Company, tenant.company_id)
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entreprise introuvable.")

    branding = OnboardingService(db).get_tenant_branding(tenant)
    ui_prefs = _parse_json_dict(user.ui_preferences)
    raw_notif = ui_prefs.get("notifications")
    stored_notif: dict[str, Any] = raw_notif if isinstance(raw_notif, dict) else {}
    notifications = {key: bool(stored_notif.get(key, default)) for key, default in DEFAULT_NOTIFICATIONS.items()}

    onboarding = db.scalar(select(CompanyOnboarding).where(CompanyOnboarding.company_id == tenant.company_id))
    draft = dict(onboarding.draft_payload or {}) if onboarding is not None else {}
    raw_privacy = draft.get("privacy")
    stored_privacy: dict[str, Any] = raw_privacy if isinstance(raw_privacy, dict) else {}
    privacy = {
        "ai_access_datasets": bool(stored_privacy.get("ai_access_datasets", False)),
        "ai_access_documents": bool(stored_privacy.get("ai_access_documents", False)),
        "ai_access_transactions": bool(stored_privacy.get("ai_access_transactions", False)),
        "retention_days": int(stored_privacy.get("retention_days", 365)),
    }

    now = datetime.now(timezone.utc)
    active_sessions_count = int(
        len(
            db.scalars(
                select(AuthSession.id).where(
                    AuthSession.user_id == user.id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > now,
                )
            ).all()
        )
    )

    billing = db.scalar(select(BillingAccount).where(BillingAccount.company_id == tenant.company_id))
    price_schedule = str(getattr(billing, "price_schedule", "current") or "current")
    closure_request = draft.get("closure_request") if isinstance(draft.get("closure_request"), dict) else None

    return {
        "profile": {
            "id": str(user.id),
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "phone": user.phone or "",
            "job_title": user.job_title or "",
            "department": user.department or "",
            "role": _role_value(user),
            "is_platform_admin": bool(user.is_platform_admin),
        },
        "company": {
            "id": str(company.id),
            "name": company.name,
            "slug": company.slug,
            "email": company.email,
            "billing_email": company.billing_email or "",
            "phone": company.phone or "",
            "website": company.website or "",
            "city": company.city or "",
            "country": company.country or "",
            "timezone": company.timezone or "UTC",
            "public_description": company.public_description or "",
            "sector_code": company.sector_code,
            "subsector_code": company.subsector_code,
            "industry": company.industry,
            "ai_analysis_mode": company.ai_analysis_mode,
            "status": str(getattr(company.status, "value", company.status)),
            "company_logo_url": company.logo_url or branding.get("company_logo_url") or "",
            "company_emblem_url": branding.get("company_emblem_url") or "",
            "logo_placement": branding.get("logo_placement") or "both",
            "closure_request": closure_request,
        },
        "preferences": {
            "preferred_language": company.preferred_language,
            "user_locale": ui_prefs.get("locale"),
            "display_currency": company.display_currency or company.currency_code,
            "currency_code": company.currency_code,
            "timezone": company.timezone,
            "theme_id": branding.get("theme_id"),
            "mode": branding.get("mode") or "dark",
        },
        "notifications": notifications,
        "marketing_consents": _marketing_consents(db, tenant, user),
        "privacy": privacy,
        "security": {
            "mfa_enabled": bool(user.mfa_enabled),
            "active_sessions_count": active_sessions_count,
        },
        "subscription": {
            "plan_code": billing.plan_code if billing else company.subscription_plan,
            "status": billing.status if billing else "inactive",
            "cancel_at_period_end": bool(billing.cancel_at_period_end) if billing else False,
            "current_period_end": (
                billing.current_period_end.isoformat() if billing and billing.current_period_end else None
            ),
            "acquired_monthly_ai_credits": billing.acquired_monthly_ai_credits if billing else None,
            "is_legacy_schedule": price_schedule.startswith("legacy"),
            "has_stripe_subscription": bool(billing and billing.stripe_subscription_id),
        },
    }


@router.patch("/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, identity.user.id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

    updated_fields: list[str] = []
    for field in ("first_name", "last_name", "phone", "job_title", "department"):
        val = getattr(payload, field)
        if val is not None:
            cleaned = val.strip()
            setattr(user, field, cleaned if field in {"first_name", "last_name", "job_title"} else (cleaned or None))
            updated_fields.append(field)

    db.add(
        AuditLogEntry(
            actor_user_id=user.id,
            company_id=user.company_id,
            action="account.profile_updated",
            target_type="user",
            target_id=str(user.id),
            safe_metadata={"fields": updated_fields},
        )
    )
    db.commit()
    db.refresh(user)
    return {
        "id": str(user.id),
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "phone": user.phone or "",
        "job_title": user.job_title or "",
        "department": user.department or "",
        "role": _role_value(user),
    }


@router.patch("/company")
def update_company_info(
    payload: CompanyUpdateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    _: object = Depends(require_permission("company:manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    company = db.get(Company, tenant.company_id)
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entreprise introuvable.")

    updated_fields: list[str] = []
    for field in ("name", "phone", "website", "city", "country", "timezone", "billing_email", "public_description"):
        val = getattr(payload, field)
        if val is not None:
            cleaned = val.strip()
            if field in {"name", "country", "timezone"} and not cleaned:
                continue
            if field == "billing_email":
                setattr(company, field, cleaned)
            else:
                setattr(company, field, cleaned if field in {"name", "country", "timezone"} else (cleaned or None))
            updated_fields.append(field)

    db.add(
        AuditLogEntry(
            actor_user_id=identity.user.id,
            company_id=company.id,
            action="account.company_updated",
            target_type="company",
            target_id=str(company.id),
            safe_metadata={"fields": updated_fields},
        )
    )
    db.commit()
    db.refresh(company)
    return {
        "id": str(company.id),
        "name": company.name,
        "phone": company.phone or "",
        "website": company.website or "",
        "city": company.city or "",
        "country": company.country or "",
        "timezone": company.timezone,
        "billing_email": company.billing_email or "",
        "public_description": company.public_description or "",
        "sector_code": company.sector_code,
        "subsector_code": company.subsector_code,
    }


class LocaleUpdateRequest(BaseModel):
    locale: str = Field(..., min_length=2, max_length=16, pattern=r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,4})?$")


@router.put("/locale")
def update_user_locale(
    payload: LocaleUpdateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Persist individual user UI language (0 AI credits). Never alters company tax, country, or currency."""
    user = db.get(User, identity.user.id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")
    prefs = _parse_json_dict(user.ui_preferences)
    clean_locale = payload.locale.strip().replace("_", "-")
    prefs["locale"] = clean_locale
    user.ui_preferences = json.dumps(prefs, ensure_ascii=False)
    db.add(
        AuditLogEntry(
            actor_user_id=user.id,
            company_id=user.company_id,
            action="account.locale_updated",
            target_type="user",
            target_id=str(user.id),
            safe_metadata={"locale": clean_locale},
        )
    )
    db.commit()
    return {"locale": clean_locale, "ai_credits_consumed": 0}


@router.put("/notifications")
def update_notifications(
    payload: NotificationsUpdateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    user = db.get(User, identity.user.id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")
    prefs = _parse_json_dict(user.ui_preferences)
    notif = {
        "transactions": bool(payload.transactions),
        "deliveries": bool(payload.deliveries),
        "alerts": bool(payload.alerts),
        "appointments": bool(payload.appointments),
        "emails": bool(payload.emails),
    }
    prefs["notifications"] = notif
    user.ui_preferences = json.dumps(prefs, ensure_ascii=False)
    db.add(
        AuditLogEntry(
            actor_user_id=user.id,
            company_id=user.company_id,
            action="account.notifications_updated",
            target_type="user",
            target_id=str(user.id),
            safe_metadata=notif,
        )
    )
    db.commit()
    return notif


@router.put("/marketing-consents")
def update_marketing_consents(
    payload: MarketingConsentUpdateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    if tenant.company_id != identity.user.company_id or tenant.user_id != identity.user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid tenant identity")
    values = payload.model_dump()
    db.add(AuditLogEntry(
        actor_user_id=identity.user.id, company_id=tenant.company_id,
        action="account.marketing_consents_updated", target_type="user",
        target_id=str(identity.user.id),
        safe_metadata={"revision": CHECKOUT_CONSENT_REVISION, **values},
    ))
    db.commit()
    return values


@router.put("/privacy")
def update_privacy(
    payload: PrivacyUpdateRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    _: object = Depends(require_permission("company:manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    record = _get_or_create_onboarding(db, tenant.company_id)
    draft = dict(record.draft_payload or {})
    privacy = {
        "ai_access_datasets": bool(payload.ai_access_datasets),
        "ai_access_documents": bool(payload.ai_access_documents),
        "ai_access_transactions": bool(payload.ai_access_transactions),
        "retention_days": int(payload.retention_days),
    }
    draft["privacy"] = privacy
    record.draft_payload = draft
    flag_modified(record, "draft_payload")
    db.add(
        AuditLogEntry(
            actor_user_id=identity.user.id,
            company_id=tenant.company_id,
            action="account.privacy_updated",
            target_type="company",
            target_id=str(tenant.company_id),
            safe_metadata=privacy,
        )
    )
    db.commit()
    return privacy


@router.post("/password")
def change_password(
    payload: PasswordChangeRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, identity.user.id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Mot de passe actuel incorrect.")
    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le nouveau mot de passe doit être différent de l'actuel.",
        )

    user.password_hash = hash_password(payload.new_password)
    revoked = 0
    if payload.revoke_other_sessions:
        now = datetime.now(timezone.utc)
        current_session_id = identity.auth_session.id if identity.auth_session is not None else None
        sessions = db.scalars(
            select(AuthSession).where(
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
            )
        ).all()
        for sess in sessions:
            if current_session_id is not None and sess.id == current_session_id:
                continue
            sess.revoked_at = now
            revoked += 1

    db.add(
        AuditLogEntry(
            actor_user_id=user.id,
            company_id=user.company_id,
            action="account.password_changed",
            target_type="user",
            target_id=str(user.id),
            safe_metadata={"revoked_other_sessions": revoked},
        )
    )
    db.commit()
    return {"updated": True, "revoked_other_sessions": revoked}


@router.post("/export")
def export_company_data(
    payload: DataExportRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> Response:
    company = db.get(Company, tenant.company_id)
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entreprise introuvable.")

    user = identity.user
    billing = db.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    members = db.scalars(select(User).where(User.company_id == company.id)).all()
    datasets = db.scalars(select(Dataset).where(Dataset.company_id == company.id)).all()
    contracts = db.scalars(select(CompanyContract).where(CompanyContract.company_id == company.id)).all()
    events = db.scalars(
        select(LiveBusinessEvent)
        .where(LiveBusinessEvent.company_id == company.id)
        .order_by(LiveBusinessEvent.occurred_at.desc())
        .limit(500)
    ).all()

    bundle = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "requested_by": {"id": str(user.id), "email": user.email},
        "company": {
            "id": str(company.id),
            "name": company.name,
            "slug": company.slug,
            "country": company.country,
            "city": company.city,
            "timezone": company.timezone,
            "sector_code": company.sector_code,
            "subsector_code": company.subsector_code,
            "currency_code": company.currency_code,
            "display_currency": company.display_currency,
            "ai_analysis_mode": company.ai_analysis_mode,
            "subscription_plan": company.subscription_plan,
            "status": str(getattr(company.status, "value", company.status)),
        },
        "subscription": {
            "plan_code": billing.plan_code if billing else company.subscription_plan,
            "status": billing.status if billing else "inactive",
            "cancel_at_period_end": bool(billing.cancel_at_period_end) if billing else False,
            "current_period_end": (
                billing.current_period_end.isoformat() if billing and billing.current_period_end else None
            ),
        },
        "team_members": [
            {
                "id": str(m.id),
                "email": m.email,
                "first_name": m.first_name,
                "last_name": m.last_name,
                "role": _role_value(m),
                "job_title": m.job_title,
                "department": m.department,
                "is_active": bool(m.is_active),
            }
            for m in members
        ],
        "datasets": [
            {
                "id": str(d.id),
                "name": getattr(d, "name", None),
                "file_name": getattr(d, "original_filename", None),
                "row_count": getattr(d, "row_count", None),
                "created_at": d.uploaded_at.isoformat() if d.uploaded_at else None,
            }
            for d in datasets
        ],
        "contracts": [
            {
                "id": str(c.id),
                "contract_type": c.contract_type,
                "title": c.title,
                "status": c.status,
                "version": c.version,
                "signed_at": c.signed_at.isoformat() if c.signed_at else None,
            }
            for c in contracts
        ],
        "recent_events": [
            {
                "id": str(e.id),
                "event_type": e.event_type,
                "occurred_at": e.occurred_at.isoformat() if e.occurred_at else None,
                "amount": e.amount,
                "currency": e.currency,
                "status": e.status,
            }
            for e in events
        ],
    }

    db.add(
        AuditLogEntry(
            actor_user_id=user.id,
            company_id=company.id,
            action="account.data_exported",
            target_type="company",
            target_id=str(company.id),
            safe_metadata={
                "format": payload.format,
                "members": len(members),
                "datasets": len(datasets),
                "contracts": len(contracts),
                "events": len(events),
            },
        )
    )
    db.commit()

    slug = _safe_slug(company.slug or company.name)
    headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if payload.format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["section", "id", "label", "status_or_role", "value", "timestamp"])
        writer.writerow(["company", bundle["company"]["id"], company.name, bundle["company"]["status"], company.sector_code or "", bundle["exported_at"]])
        for m in bundle["team_members"]:
            writer.writerow(["member", m["id"], m["email"], m["role"], "active" if m["is_active"] else "inactive", ""])
        for d in bundle["datasets"]:
            writer.writerow(["dataset", d["id"], d["name"] or d["file_name"] or "", "", d["row_count"] or "", d["created_at"] or ""])
        for c in bundle["contracts"]:
            writer.writerow(["contract", c["id"], c["title"], c["status"], c["version"], c["signed_at"] or ""])
        for e in bundle["recent_events"]:
            writer.writerow(["event", e["id"], e["event_type"], e["status"], f"{e['amount']} {e['currency']}" if e["amount"] is not None else "", e["occurred_at"] or ""])
        headers["Content-Disposition"] = f'attachment; filename="avenqo-export-{slug}.csv"'
        return Response(content=buf.getvalue().encode("utf-8"), media_type="text/csv; charset=utf-8", headers=headers)

    headers["Content-Disposition"] = f'attachment; filename="avenqo-export-{slug}.json"'
    return Response(
        content=json.dumps(bundle, ensure_ascii=False, indent=2).encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers=headers,
    )


@router.post("/delete-user")
def delete_current_user(
    payload: DeleteUserRequest,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, identity.user.id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")
    if user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Le compte administrateur plateforme ne peut pas être supprimé depuis cet espace.",
        )
    if payload.confirmation_text.strip().upper() not in {"SUPPRIMER", "DELETE"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Saisissez SUPPRIMER ou DELETE pour confirmer.",
        )
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Mot de passe actuel incorrect.")

    if _role_value(user) == "owner":
        other_owners = db.scalars(
            select(User.id).where(
                User.company_id == user.company_id,
                User.id != user.id,
                User.role == UserRole.OWNER,
                User.is_active.is_(True),
            )
        ).all()
        if not other_owners:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Transférez la propriété ou utilisez la demande de fermeture d'entreprise.",
            )

    now = datetime.now(timezone.utc)
    user.is_active = False
    sessions = db.scalars(
        select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
    ).all()
    for sess in sessions:
        sess.revoked_at = now

    db.add(
        AuditLogEntry(
            actor_user_id=user.id,
            company_id=user.company_id,
            action="account.user_deleted",
            target_type="user",
            target_id=str(user.id),
            safe_metadata={"revoked_sessions": len(sessions), "soft_deactivated": True},
        )
    )
    db.commit()
    _clear_auth_cookies(response)
    return {"deleted": True, "user_id": str(user.id)}


@router.post("/close-company")
def close_company(
    payload: CloseCompanyRequest,
    response: Response,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    provider: BillingProvider | None = Depends(get_billing_provider_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, identity.user.id)
    company = db.get(Company, tenant.company_id)
    if user is None or company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Compte ou entreprise introuvable.")

    if _role_value(user) != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Seul le propriétaire autorisé peut demander la fermeture de l'entreprise.",
        )

    has_platform_admin = db.scalars(
        select(User.id).where(User.company_id == company.id, User.is_platform_admin.is_(True))
    ).first()
    if has_platform_admin is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Entreprise plateforme protégée.",
        )

    if not payload.confirm_consequences:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Veuillez confirmer que vous comprenez les conséquences de la fermeture.",
        )
    if payload.confirmation_company_name.strip() != company.name.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le nom exact de l'entreprise ne correspond pas.",
        )
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Mot de passe actuel incorrect.")

    stripe_cancelled = False
    billing = db.scalar(select(BillingAccount).where(BillingAccount.company_id == company.id))
    if billing is not None and not billing.cancel_at_period_end:
        if provider is not None and billing.stripe_subscription_id:
            try:
                provider.cancel_subscription(billing.stripe_subscription_id)
                stripe_cancelled = True
            except Exception:
                stripe_cancelled = False
        billing.cancel_at_period_end = True

    now = datetime.now(timezone.utc)
    company.status = CompanyStatus.SUSPENDED

    onboarding = _get_or_create_onboarding(db, company.id)
    draft = dict(onboarding.draft_payload or {})
    draft["closure_request"] = {
        "requested_at": now.isoformat(),
        "requested_by_user_id": str(user.id),
        "stripe_auto_renew_cancelled": stripe_cancelled,
        "retention_notice": "Les données fiscales et journaux d'audit sont conservés selon les obligations légales applicables.",
    }
    onboarding.draft_payload = draft
    flag_modified(onboarding, "draft_payload")

    company_user_ids = db.scalars(select(User.id).where(User.company_id == company.id)).all()
    sessions = (
        db.scalars(
            select(AuthSession).where(
                AuthSession.user_id.in_(company_user_ids),
                AuthSession.revoked_at.is_(None),
            )
        ).all()
        if company_user_ids
        else []
    )
    for sess in sessions:
        sess.revoked_at = now

    db.add(
        AuditLogEntry(
            actor_user_id=user.id,
            company_id=company.id,
            action="account.company_closure_requested",
            target_type="company",
            target_id=str(company.id),
            safe_metadata={
                "stripe_auto_renew_cancelled": stripe_cancelled,
                "revoked_sessions": len(sessions),
            },
        )
    )
    db.commit()
    try:
        from backend.app.config.settings import get_settings
        from backend.app.dependencies.auth import get_account_notifier
        from backend.app.services.admin_notification_service import dispatch_admin_commercial_notification

        dispatch_admin_commercial_notification(
            db,
            get_settings(),
            get_account_notifier(),
            event_type="company_deletion_requested",
            event_key=f"company_deletion:{company.id}:{now.strftime('%Y-%m-%d')}",
            category="deletion",
            priority="action_required",
            title=f"Demande de suppression d'entreprise — {company.name}",
            summary="Le propriétaire autorisé a demandé la fermeture de son entreprise et la suspension du compte.",
            company_id=company.id,
            company_name=company.name,
            details=(
                ("Demandeur", f"{user.first_name} {user.last_name}".strip() or user.email),
                ("Renouvellement Stripe annulé", "Oui" if stripe_cancelled else "Non / aucun abonnement actif"),
                ("Sessions révoquées", str(len(sessions))),
                ("Date UTC", now.strftime("%Y-%m-%d %H:%M UTC")),
            ),
            callout_title="Action administrative à suivre",
            callout_body="Les données fiscales et journaux d'audit sont conservés selon les obligations légales applicables.",
            callout_tone="warning",
            safe_metadata={
                "status": "closure_requested",
                "stripe_auto_renew_cancelled": stripe_cancelled,
                "revoked_sessions": len(sessions),
            },
            commit=True,
        )
    except Exception:
        pass
    _clear_auth_cookies(response)
    return {
        "closure_requested": True,
        "company_id": str(company.id),
        "status": str(getattr(company.status, "value", company.status)),
        "requested_at": now.isoformat(),
    }
