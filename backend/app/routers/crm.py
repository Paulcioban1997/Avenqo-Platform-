"""Routes API pour le module CRM AI (Production Multi-Tenant CRM Suite)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
from urllib.parse import urlencode, urlsplit
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config.settings import get_settings
from backend.app.core.security import hash_token
from backend.app.core.permission_grants import effective_permissions
from backend.app.core.permissions import permissions_for
from backend.app.models.base import UserRole
from backend.app.database import get_db
from backend.app.services.tenant_rls import apply_tenant_rls
from backend.app.dependencies.module_access import require_module
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.dependencies.ai_authorization import get_active_ai_membership
from backend.app.dependencies.commerce import get_connector_secret_cipher
from backend.app.models.crm import (
    CRMActivity,
    CRMAppointment,
    CRMAddress,
    CRMCalendarConnection,
    CRMClient,
    CRMCustomFieldDefinition,
    CRMContact,
    CRMLead,
    CRMOpportunity,
    CRMService as CRMServiceModel,
)
from backend.app.models.commerce_connection import CommerceOAuthState
from backend.app.services.calendar.google_provider import GoogleCalendarProvider
from backend.app.services.calendar.base import CalendarProviderError, CalendarTokenRevokedError, requires_calendar_reconnect
from backend.app.services.calendar.outlook_provider import OutlookCalendarProvider
from backend.app.services.connector_secret_cipher import ConnectorSecretCipher
from backend.app.services.crm_availability_service import AvailabilityUnavailable, CRMAvailabilityService
from backend.app.models.company import Company
from backend.app.services.crm_intelligence_service import CRMIntelligenceService
from backend.app.services.crm_search_service import CRMSearchService
from backend.app.services.crm_service import CRMService
from backend.app.services.audit_log_service import AuditLogService
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.ai.request_identity import resolve_ai_request_id
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)

def guard_crm_access(
    request: Request,
    identity: CurrentIdentity = Depends(get_current_identity),
) -> None:
    """Sépare le dossier client des rendez-vous. Un titre ne suffit pas."""

    path = request.url.path
    writing = request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
    perms = set(effective_permissions(identity.user))
    if any(bit in path for bit in ("/clients", "/global-intelligence", "/search", "/kpis", "/summary", "/notes", "/pipelines", "/opportunities")):
        needed = "crm:clients:write" if writing else "crm:clients:read"
    elif "/custom-fields" in path or "/automations" in path or "/calendar" in path:
        needed = "modules:manage"
    elif "/business-hours" in path or "/services" in path:
        needed = "modules:manage" if writing else "crm:appointments:read"
    else:
        needed = "crm:appointments:write" if writing else "crm:appointments:read"
    if needed not in perms:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")


router = APIRouter(
    prefix="/crm",
    tags=["crm"],
    dependencies=[Depends(require_module("crm")), Depends(guard_crm_access)],
)
google_oauth_callback_router = APIRouter(prefix="/crm", tags=["crm-oauth"])


class BusinessHoursRequest(BaseModel):
    timezone: str
    hours: dict[str, list[dict[str, str]]] = Field(default_factory=dict)
    date_overrides: dict[str, list[dict[str, str]]] | None = None
    verification_date: date | None = None
    employee_id: UUID | None = None

    @model_validator(mode="after")
    def validate_schedule(self):
        from datetime import time
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(self.timezone)
        except Exception as exc:
            raise ValueError("Invalid timezone") from exc
        days = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
        if not set(self.hours).issubset(days):
            raise ValueError("Invalid weekday")
        for periods in self.hours.values():
            if len(periods) > 8 or any(set(period) != {"open", "close"} for period in periods):
                raise ValueError("Invalid working periods")
            previous = None
            for period in periods:
                opened, closed = time.fromisoformat(period["open"]), time.fromisoformat(period["close"])
                if opened >= closed or (previous is not None and opened < previous):
                    raise ValueError("Invalid or overlapping working hours")
                previous = closed
        if self.date_overrides:
            for day_str, periods in self.date_overrides.items():
                try:
                    date.fromisoformat(day_str)
                except ValueError as exc:
                    raise ValueError("Invalid date in date_overrides") from exc
                for period in periods:
                    if set(period) != {"open", "close"}:
                        raise ValueError("Invalid working periods in date_overrides")
                    opened, closed = time.fromisoformat(period["open"]), time.fromisoformat(period["close"])
                    if opened >= closed:
                        raise ValueError("Invalid open/close interval in date_overrides")
        if self.verification_date and not datetime.now(ZoneInfo(self.timezone)).date() < self.verification_date <= datetime.now(ZoneInfo(self.timezone)).date() + timedelta(days=14):
            raise ValueError("Verification date must be bounded and future")
        return self


@router.get("/settings/business-hours")
def get_business_hours(tenant: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db), employee_id: UUID | None = None):
    company = db.get(Company, tenant.company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    if employee_id:
        from backend.app.models.crm import CRMEmployee
        employee = db.get(CRMEmployee, employee_id)
        if employee is None or employee.company_id != tenant.company_id or not employee.is_active:
            raise HTTPException(status_code=404)
        hours = {day: [{"open": period["start"], "close": period["end"]} for period in (periods if isinstance(periods, list) else [periods])]
                 for day, periods in employee.working_hours.items()}
        return {"timezone": company.timezone, "hours": hours}
    return {"timezone": company.timezone, "hours": (company.business_hours or {}).get("weekly", {}),
            "date_overrides": (company.business_hours or {}).get("date_overrides", {}),
            "schedule": company.business_hours or {}}


@router.put("/settings/business-hours")
def save_business_hours(payload: BusinessHoursRequest, tenant: TenantContext = Depends(get_tenant_context),
                        identity: CurrentIdentity = Depends(get_current_identity),
                        membership=Depends(get_active_ai_membership), db: Session = Depends(get_db)):
    if "crm:appointments:write" not in permissions_for(membership.role) or membership.company_id != tenant.company_id or membership.user_id != identity.user.id:
        raise HTTPException(status_code=403)
    company = db.get(Company, tenant.company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    if payload.employee_id:
        from backend.app.models.crm import CRMEmployee
        employee = db.get(CRMEmployee, payload.employee_id)
        if employee is None or employee.company_id != tenant.company_id or not employee.is_active:
            raise HTTPException(status_code=404)
        if payload.timezone != company.timezone or payload.verification_date:
            raise HTTPException(status_code=422)
        employee.working_hours = {day: [{"start": period["open"], "end": period["close"]} for period in periods] for day, periods in payload.hours.items()}
        db.commit()
        return get_business_hours(tenant, db, payload.employee_id)
    company.timezone = payload.timezone
    if payload.verification_date:
        weekday = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")[payload.verification_date.weekday()]
        company.business_hours = {"weekly": {}, "date_overrides": {payload.verification_date.isoformat(): payload.hours.get(weekday, [])}, "verification_only": True}
    else:
        new_bh: dict[str, Any] = {"weekly": payload.hours} if payload.hours else {}
        if payload.date_overrides is not None:
            new_bh["date_overrides"] = payload.date_overrides
        elif company.business_hours and "date_overrides" in company.business_hours:
            new_bh["date_overrides"] = company.business_hours["date_overrides"]
        company.business_hours = new_bh
    db.commit()
    return get_business_hours(tenant, db)


def _google_oauth_state(
    tenant_id: UUID,
    user_id: UUID,
    secret: str,
    return_origin: str | None = None,
    redirect_uri: str | None = None,
) -> str:
    payload = {
        "tenant_id": str(tenant_id),
        "user_id": str(user_id),
        "provider": "google_calendar",
        "nonce": secrets.token_urlsafe(24),
        "expires_at": int(datetime.now(timezone.utc).timestamp()) + 600,
    }
    if return_origin:
        payload["return_origin"] = return_origin
    if redirect_uri:
        payload["redirect_uri"] = redirect_uri
    encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    signature = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def _verify_google_oauth_state(state: str, secret: str) -> dict[str, str]:
    try:
        encoded, signature = state.split(".", 1)
        expected = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("invalid signature")
        payload = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        if payload.get("provider") != "google_calendar":
            raise ValueError("unexpected provider")
        if not payload.get("tenant_id") or not payload.get("user_id") or not payload.get("nonce"):
            raise ValueError("missing oauth context")
        if int(payload["expires_at"]) < int(datetime.now(timezone.utc).timestamp()):
            raise ValueError("expired state")
        return payload
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="État OAuth Google invalide ou expiré.") from exc


_SANDBOX_RENDER_ORIGIN = "https://avenqo-sandbox-web.onrender.com"
_SANDBOX_CUSTOM_ORIGIN = "https://sandbox.avenqo.ca"
_SANDBOX_CUSTOM_HOSTS = frozenset({"sandbox.avenqo.ca"})


def _is_sandbox(settings) -> bool:
    return str(getattr(settings, "environment", "")).lower() == "sandbox"


def _is_production_avenqo_host(host: str) -> bool:
    h = host.strip().lower()
    if h in _SANDBOX_CUSTOM_HOSTS:
        return False
    return h == "avenqo.ca" or h.endswith(".avenqo.ca")


def _allowed_calendar_origins(settings) -> set[str]:
    allowed = {str(settings.frontend_url).rstrip("/"), *getattr(settings, "cors_origins", [])}
    allowed.update(
        item.strip().rstrip("/")
        for item in str(getattr(settings, "google_calendar_return_origins", "")).split(",")
        if item.strip()
    )
    if _is_sandbox(settings):
        allowed.add(_SANDBOX_RENDER_ORIGIN)
        allowed.add(_SANDBOX_CUSTOM_ORIGIN)
    return {item for item in allowed if item}


def _calendar_return_origin(settings, origin: str) -> str:
    """Exact operator-managed allowlist; never trust arbitrary forwarded hosts."""
    origin = origin.rstrip("/")
    parsed = urlsplit(origin)
    allowed = _allowed_calendar_origins(settings)
    if origin not in allowed or parsed.scheme != "https" or parsed.netloc != parsed.hostname or parsed.path or parsed.query or parsed.fragment:
        raise HTTPException(status_code=400, detail="Origine de retour Calendar non autorisée.")
    if _is_sandbox(settings) and _is_production_avenqo_host(parsed.hostname or ""):
        raise HTTPException(status_code=400, detail="Origine de retour Calendar non autorisée.")
    return origin


def _sandbox_registered_redirect(configured: str) -> str | None:
    """Sandbox Google client callback. Production hosts are never acceptable."""
    parsed = urlsplit(configured)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme == "https"
        and host
        and host != "avenqo.ca"
        and not host.endswith(".avenqo.ca")
        and parsed.path
        and not parsed.query
        and not parsed.fragment
    ):
        return configured
    return None


def _google_redirect_uri(settings, request: Request | None = None, return_origin: str | None = None) -> str:
    """OAuth redirect sent to Google. Sandbox uses its registered API callback, never the web relay."""
    del return_origin  # Browser return origin is stored separately and is not the Google redirect.
    configured = str(getattr(settings, "google_calendar_redirect_uri", "") or "").strip()
    if _is_sandbox(settings):
        registered = _sandbox_registered_redirect(configured)
        if registered is None:
            raise HTTPException(status_code=503, detail="URI de redirection Google Sandbox absente ou non autorisée.")
        return registered
    if configured:
        return configured
    if request:
        base = str(request.base_url).rstrip("/")
        return f"{base}/api/v1/crm/calendar/google/callback"
    return "https://api.avenqo.ca/api/v1/crm/calendar/google/callback"


def _outlook_oauth_state(tenant_id: UUID, user_id: UUID, secret: str) -> str:
    payload = {
        "tenant_id": str(tenant_id),
        "user_id": str(user_id),
        "provider": "outlook_calendar",
        "nonce": secrets.token_urlsafe(24),
        "expires_at": int(datetime.now(timezone.utc).timestamp()) + 600,
    }
    encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    signature = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def _verify_outlook_oauth_state(state: str, secret: str) -> dict[str, str]:
    try:
        encoded, signature = state.split(".", 1)
        expected = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("invalid signature")
        payload = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        if payload.get("provider") != "outlook_calendar":
            raise ValueError("unexpected provider")
        if int(payload["expires_at"]) < int(datetime.now(timezone.utc).timestamp()):
            raise ValueError("expired state")
        return payload
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="État OAuth Outlook invalide ou expiré.") from exc


_OAUTH_BIND_COOKIE = "avenqo_oauth_bind"
_OAUTH_BIND_PATH = "/api/v1/crm/calendar"


def _oauth_bind_value(state: str) -> str:
    return hash_token(state)


def _set_oauth_bind_cookie(response: Response, state: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=_OAUTH_BIND_COOKIE,
        value=_oauth_bind_value(state),
        max_age=600,
        httponly=True,
        secure=settings.is_secure_cookie,
        samesite="lax",
        path=_OAUTH_BIND_PATH,
    )


def _require_oauth_bind(request: Request, state: str) -> None:
    cookie = request.cookies.get(_OAUTH_BIND_COOKIE)
    expected = _oauth_bind_value(state)
    if not cookie or not hmac.compare_digest(cookie, expected):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Liaison OAuth navigateur manquante ou invalide.",
        )


def _sandbox_calendar_redirect(settings, origin: str | None, *, ok: bool) -> RedirectResponse:
    """Browser destination after Sandbox Calendar OAuth. Never the production site."""
    target = _SANDBOX_RENDER_ORIGIN
    if origin:
        try:
            target = _calendar_return_origin(settings, origin)
        except HTTPException:
            target = _SANDBOX_RENDER_ORIGIN
    parsed = urlsplit(target)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or _is_production_avenqo_host(host):
        target = _SANDBOX_RENDER_ORIGIN
    flag = "connected" if ok else "failed"
    return RedirectResponse(
        url=f"{target}/crm?tab=connections&calendar_oauth={flag}",
        status_code=303,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


def _outlook_redirect_uri(settings) -> str:
    return settings.microsoft_calendar_redirect_uri or (
        "https://api.avenqo.ca/api/v1/crm/calendar/outlook/callback"
    )


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _get_crm_service(db: Session = Depends(get_db)) -> CRMService:
    cipher: ConnectorSecretCipher | None = None
    try:
        cipher = get_connector_secret_cipher()
    except Exception:
        pass
    return CRMService(db, cipher)


# --- Request & Response Schemas ---

class CreateLeadRequest(BaseModel):
    first_name: str
    last_name: str
    email: str
    phone: str | None = None
    company_name: str | None = None
    job_title: str | None = None
    source: str = "website"
    status: str = "new"
    score: int = 50
    estimated_value: float = 0.0
    conversion_probability: float = 0.2
    next_step: str | None = None
    notes: str | None = None


class CreateClientRequest(BaseModel):
    first_name: str
    last_name: str
    email: str | None = None
    phone: str | None = None
    preferred_language: str | None = None
    company_name: str | None = None
    industry_type: str = "general"
    industry_metadata: dict[str, Any] = Field(default_factory=dict)
    status: str = "active"
    tags: list[str] = Field(default_factory=list)


class CRMCustomFieldDefinitionRequest(BaseModel):
    entity_type: str = Field(default="appointment", min_length=1, max_length=50)
    field_key: str = Field(min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=1, max_length=200)
    field_type: str = Field(default="text", pattern=r"^(text|textarea|number|currency|date|datetime|boolean|select|multi_select|phone|email)$")
    required: bool = False
    options: list[str] = Field(default_factory=list)
    industry_template: str | None = Field(default=None, max_length=80)


class UpdateClientRequest(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    phone: str | None = None
    preferred_language: str | None = None
    company_name: str | None = None
    industry_type: str | None = None
    industry_metadata: dict[str, Any] | None = None
    status: str | None = None
    tags: list[str] | None = None


class CreateAppointmentRequest(BaseModel):
    client_id: UUID
    service_id: UUID | None = None
    employee_id: UUID | None = None
    title: str | None = None
    start_time: datetime
    duration_minutes: int = 60
    end_time: datetime | None = None
    price: float = 0.0
    notes: str | None = None
    industry_data: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=255)

    @field_validator("service_id", "employee_id", mode="before")
    @classmethod
    def empty_str_to_none(cls, v: Any) -> Any:
        if v == "" or (isinstance(v, str) and not v.strip()):
            return None
        return v


class UpdateAppointmentRequest(BaseModel):
    service_id: UUID | None = None
    title: str | None = None
    start_time: datetime | None = None
    duration_minutes: int | None = None
    end_time: datetime | None = None
    employee_id: UUID | None = None
    status: str | None = None
    price: float | None = None
    notes: str | None = None
    industry_data: dict[str, Any] | None = None

    @field_validator("employee_id", "service_id", mode="before")
    @classmethod
    def empty_str_to_none_update(cls, v: Any) -> Any:
        if v == "" or (isinstance(v, str) and not v.strip()):
            return None
        return v


class CreateServiceRequest(BaseModel):
    name: str
    description: str | None = None
    duration_minutes: int = 60
    price: float = 0.0
    currency: str = "CAD"
    category: str | None = None
    color_hex: str = "#0076FF"
    buffer_before_minutes: int = 0
    buffer_after_minutes: int = 0


class CreateEmployeeRequest(BaseModel):
    name: str
    email: str | None = None
    phone: str | None = None
    role_title: str | None = None
    color_hex: str = "#00D4FF"
    working_hours: dict[str, Any] = Field(default_factory=dict)


class CreateNoteRequest(BaseModel):
    client_id: UUID | None = None
    appointment_id: UUID | None = None
    content: str
    pinned: bool = False


class CreateOpportunityRequest(BaseModel):
    title: str
    company_name: str
    amount: float
    currency: str = "CAD"
    stage: str = "discovery"
    probability: float = 0.2
    lead_id: UUID | None = None
    expected_close_date: datetime | None = None
    notes: str | None = None


# --- KPI & Summary Endpoints ---

@router.get("/kpis")
def get_crm_kpis(
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    """Retourne les KPIs réels calculés directement depuis la base du tenant."""
    return service.get_kpis(tenant.company_id)


@router.get("/summary")
def get_crm_summary(
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Combine les KPI opérationnels et l'intelligence pipeline du tenant."""
    kpis = service.get_kpis(tenant.company_id)
    intelligence = CRMIntelligenceService(db).get_crm_summary(tenant.company_id)
    return {
        **kpis,
        **intelligence,
        "pending_tasks_count": intelligence.get("pending_follow_ups", 0),
        "available": True,
    }


# --- Global CRM Search ---

@router.get("/search")
def search_crm(
    q: str = Query(default="", description="Recherche globale sur les entités CRM"),
    limit: int = Query(default=5, ge=1, le=20),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Moteur de recherche globale tolérant aux accents et strictement isolé au tenant."""
    search_service = CRMSearchService(db)
    return search_service.search_all(tenant.company_id, q, limit_per_group=limit)


# --- Client Endpoints ---

@router.get("/clients")
def list_clients(
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    query: str | None = Query(default=None),
    limit: int = Query(default=50, le=100),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> list[dict[str, Any]]:
    search_term = search or query
    clients = service.list_clients(tenant.company_id, status=status, search=search_term, limit=limit, offset=offset)
    return [
        {
            "id": str(c.id),
            "full_name": c.full_name,
            "first_name": c.first_name,
            "last_name": c.last_name,
            "email": c.email,
            "phone": c.phone,
            "preferred_language": c.preferred_language,
            "company_name": c.company_name,
            "industry_type": c.industry_type,
            "industry_metadata": c.industry_metadata,
            "status": c.status,
            "tags": c.tags,
            "total_revenue": c.total_revenue,
            "attendance_rate": c.attendance_rate,
            "appointments_count": c.appointments_count,
            "created_at": c.created_at.isoformat(),
        }
        for c in clients
    ]


def stored_company_site_marker(company: Company) -> dict[str, Any] | None:
    """One marker for this company's stored site. Missing coordinates produce none."""
    latitude = company.latitude
    longitude = company.longitude
    if latitude is None or longitude is None:
        return None
    if not (-90 <= float(latitude) <= 90 and -180 <= float(longitude) <= 180):
        return None
    return {
        "id": str(company.id),
        "name": company.name,
        "city": company.city,
        "country": company.country,
        "timezone": company.timezone,
        "latitude": float(latitude),
        "longitude": float(longitude),
    }


@router.get("/global-intelligence/markers")
def list_global_intelligence_markers(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    company = db.scalar(select(Company).where(Company.id == tenant.company_id))
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="company_not_found")
    marker = stored_company_site_marker(company)
    return {
        "scope": "tenant_company_sites",
        "generated_at": datetime.now(timezone.utc),
        "workspace": {
            "industry": company.industry,
            "timezone": company.timezone,
            "city": company.city,
            "country": company.country,
        },
        "markers": [marker] if marker else [],
    }


@router.post("/clients", status_code=status.HTTP_201_CREATED)
def create_client(
    payload: CreateClientRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    client = service.create_client(tenant.company_id, payload.model_dump())
    return {
        "id": str(client.id),
        "full_name": client.full_name,
        "first_name": client.first_name,
        "last_name": client.last_name,
        "email": client.email,
        "phone": client.phone,
        "preferred_language": client.preferred_language,
        "company_name": client.company_name,
    }


@router.get("/clients/{client_id}")
def get_client(
    client_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    client = service.get_client(tenant.company_id, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client introuvable.")
    return {
        "id": str(client.id),
        "full_name": client.full_name,
        "first_name": client.first_name,
        "last_name": client.last_name,
        "email": client.email,
        "phone": client.phone,
        "company_name": client.company_name,
        "industry_type": client.industry_type,
        "industry_metadata": client.industry_metadata,
        "status": client.status,
        "tags": client.tags,
        "total_revenue": client.total_revenue,
        "attendance_rate": client.attendance_rate,
        "appointments_count": client.appointments_count,
        "created_at": client.created_at.isoformat(),
    }


@router.put("/clients/{client_id}")
def update_client(
    client_id: UUID,
    payload: UpdateClientRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    updated = service.update_client(tenant.company_id, client_id, payload.model_dump(exclude_unset=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Client introuvable.")
    return {
        "id": str(updated.id),
        "full_name": updated.full_name,
        "email": updated.email,
        "phone": updated.phone,
        "preferred_language": updated.preferred_language,
        "status": updated.status,
    }


@router.get("/clients/{client_id}/360")
def get_client_360(
    client_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    """Profil Client 360 complet : rendez-vous passés, notes, communications, chiffre d'affaires."""
    profile = service.get_client_360(tenant.company_id, client_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Client introuvable.")
    return profile


# --- Appointment & Calendar Endpoints ---

@router.get("/custom-fields")
def list_custom_field_definitions(
    entity_type: str = Query(default="appointment", max_length=50),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    fields = db.scalars(
        select(CRMCustomFieldDefinition).where(
            CRMCustomFieldDefinition.company_id == tenant.company_id,
            CRMCustomFieldDefinition.entity_type == entity_type,
            CRMCustomFieldDefinition.is_active.is_(True),
        ).order_by(CRMCustomFieldDefinition.created_at.asc())
    ).all()
    return [
        {
            "id": str(field.id),
            "entity_type": field.entity_type,
            "field_key": field.field_key,
            "label": field.label,
            "field_type": field.field_type,
            "required": field.required,
            "options": field.options,
            "industry_template": field.industry_template,
        }
        for field in fields
    ]


@router.post("/custom-fields", status_code=status.HTTP_201_CREATED)
def create_custom_field_definition(
    payload: CRMCustomFieldDefinitionRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    existing = db.scalar(select(CRMCustomFieldDefinition).where(
        CRMCustomFieldDefinition.company_id == tenant.company_id,
        CRMCustomFieldDefinition.entity_type == payload.entity_type,
        CRMCustomFieldDefinition.field_key == payload.field_key,
    ))
    if existing:
        raise HTTPException(status_code=409, detail="Ce champ personnalisé existe déjà.")
    field = CRMCustomFieldDefinition(company_id=tenant.company_id, **payload.model_dump())
    db.add(field)
    db.commit()
    return {"id": str(field.id), **payload.model_dump()}

@router.get("/appointments/context")
def get_appointment_context(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from backend.app.services.crm_booking_context import booking_context

    return booking_context(db, tenant.company_id)


@router.get("/appointments")
def list_appointments(
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    status: str | None = Query(default=None),
    employee_id: UUID | None = Query(default=None),
    client_id: UUID | None = Query(default=None),
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> list[dict[str, Any]]:
    return service.list_appointments(
        tenant.company_id,
        start_date=start_date,
        end_date=end_date,
        status=status,
        employee_id=employee_id,
        client_id=client_id,
    )


@router.post("/appointments", status_code=status.HTTP_201_CREATED)
async def create_appointment(
    payload: CreateAppointmentRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    data = payload.model_dump()
    if idempotency_key and not data.get("idempotency_key"):
        data["idempotency_key"] = idempotency_key
    apt, error = await service.create_appointment(tenant.company_id, data)
    if error:
        if "GOOGLE_BUSY" in error or "CRM_BUSY" in error:
            raise HTTPException(status_code=409, detail={"code": "APPOINTMENT_CONFLICT"})
        raise HTTPException(status_code=400, detail=error)
    if apt is None:
        raise HTTPException(status_code=400, detail="Failed to create appointment")
    calendar_sync, sync_error = CRMService.calendar_sync_state(apt)
    response = {
        "id": str(apt.id),
        "title": apt.title,
        "start_time": apt.start_time.isoformat(),
        "end_time": apt.end_time.isoformat(),
        "status": apt.status,
        "calendar_provider": apt.calendar_provider,
        "external_event_id": apt.external_event_id,
        "calendar_synced": calendar_sync == "synced" or bool(apt.external_event_id),
        "calendar_sync": calendar_sync,
    }
    if calendar_sync == "failed" and sync_error:
        response["calendar_sync_error"] = sync_error
    return response


@router.put("/appointments/{appointment_id}")
async def update_appointment(
    appointment_id: UUID,
    payload: UpdateAppointmentRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    apt, error = await service.update_appointment(
        tenant.company_id, appointment_id, payload.model_dump(exclude_unset=True)
    )
    if error:
        if "GOOGLE_BUSY" in error or "CRM_BUSY" in error:
            raise HTTPException(status_code=409, detail={"code": "APPOINTMENT_CONFLICT"})
        raise HTTPException(status_code=400, detail=error)
    if apt is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    return {
        "id": str(apt.id),
        "title": apt.title,
        "start_time": apt.start_time.isoformat(),
        "end_time": apt.end_time.isoformat(),
        "status": apt.status,
    }


@router.post("/appointments/{appointment_id}/cancel")
async def cancel_appointment(
    appointment_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    result = await service.cancel_appointment_detailed(tenant.company_id, appointment_id)
    if result.appointment is None:
        raise HTTPException(status_code=404, detail=result.error or "Rendez-vous introuvable.")
    response = {
        "id": str(appointment_id),
        "status": "cancelled",
        "calendar_sync": result.calendar_sync,
    }
    if result.error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={**response, "error": result.error},
        )
    return response


@router.delete("/appointments/{appointment_id}")
async def delete_appointment(
    appointment_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    result = await service.delete_appointment(tenant.company_id, appointment_id)
    if result.appointment is None:
        raise HTTPException(status_code=404, detail=result.error or "Rendez-vous introuvable.")
    if result.error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"id": str(appointment_id), "calendar_sync": result.calendar_sync, "error": result.error},
        )
    return {"id": str(appointment_id), "status": "deleted", "calendar_sync": result.calendar_sync}


@router.get("/availability/slots")
async def get_available_slots(
    target_date: date = Query(..., description="Date cible au format YYYY-MM-DD"),
    service_id: UUID | None = Query(default=None),
    employee_id: UUID | None = Query(default=None),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cipher: ConnectorSecretCipher | None = None
    try:
        cipher = get_connector_secret_cipher()
    except Exception:
        pass
    avail = CRMAvailabilityService(db, cipher)
    try:
        slots = await avail.list_available_slots(
            tenant.company_id, target_date, service_id=service_id, employee_id=employee_id
        )
    except AvailabilityUnavailable as exc:
        state_code = "UNCONFIGURED" if str(exc) == "BUSINESS_HOURS_NOT_CONFIGURED" else str(exc)
        return {
            "target_date": target_date.isoformat(),
            "count": 0,
            "slots": [],
            "state": state_code,
            "reason": str(exc),
            "available": False,
        }
    return {
        "target_date": target_date.isoformat(),
        "count": len(slots),
        "slots": slots,
    }


# --- Services & Employees Endpoints ---

@router.get("/services")
def list_services(
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> list[dict[str, Any]]:
    services = service.list_services(tenant.company_id)
    return [
        {
            "id": str(s.id),
            "name": s.name,
            "description": s.description,
            "duration_minutes": s.duration_minutes,
            "price": s.price,
            "currency": s.currency,
            "category": s.category,
            "color_hex": s.color_hex,
            "is_approved_by_owner": bool(getattr(s, "is_approved_by_owner", False)),
            "is_published": bool(getattr(s, "is_published", False)),
        }
        for s in services
    ]


@router.post("/services", status_code=status.HTTP_201_CREATED)
def create_service(
    payload: CreateServiceRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    perms = set(effective_permissions(identity.user))
    if "company:manage" not in perms and "data:manage" not in perms:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission insuffisante pour créer une prestation.",
        )
    svc = service.create_service(tenant.company_id, payload.model_dump())
    # Auto-approve & publish when created by an OWNER/ADMIN through the CRM UI
    # while keeping CRMService.create_service fail-closed by default for drafts/AI.
    if identity.user.role in {UserRole.OWNER, UserRole.ADMIN}:
        approved = service.toggle_service_approval(tenant.company_id, svc.id)
        if approved is not None:
            svc = approved
            AuditLogService(service._session).record(
                actor_user_id=identity.user.id,
                action="crm_service_approval_toggled",
                target_type="crm_service",
                target_id=str(svc.id),
                company_id=tenant.company_id,
                metadata={
                    "service_name": svc.name,
                    "is_approved_by_owner": True,
                    "is_published": True,
                    "auto_approved_on_owner_create": True,
                },
            )
    return {
        "id": str(svc.id),
        "name": svc.name,
        "price": svc.price,
        "is_approved_by_owner": bool(getattr(svc, "is_approved_by_owner", False)),
        "is_published": bool(getattr(svc, "is_published", False)),
    }


@router.post("/services/{service_id}/toggle-approval")
def toggle_service_approval(
    service_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    perms = set(effective_permissions(identity.user))
    if "company:manage" not in perms and identity.user.role != UserRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Seul le propriétaire peut approuver ou publier un service.",
        )
    svc = service.toggle_service_approval(tenant.company_id, service_id)
    if not svc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prestation introuvable.")

    is_approved = bool(getattr(svc, "is_approved_by_owner", False))
    is_published = bool(getattr(svc, "is_published", False))

    AuditLogService(service._session).record(
        actor_user_id=identity.user.id,
        action="crm_service_approval_toggled",
        target_type="crm_service",
        target_id=str(svc.id),
        company_id=tenant.company_id,
        metadata={
            "service_name": svc.name,
            "is_approved_by_owner": is_approved,
            "is_published": is_published,
        },
    )

    return {
        "id": str(svc.id),
        "name": svc.name,
        "is_approved_by_owner": is_approved,
        "is_published": is_published,
    }


@router.get("/assistant/slots")
def list_free_slots_deterministic(
    duration_minutes: int = Query(default=60, ge=15, le=240),
    days: int = Query(default=2, ge=1, le=7),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Deterministic (0 AI credit) free slot finder for CRM Assistant based on real appointments."""
    from datetime import timedelta as _td
    from backend.app.models.crm import CRMAppointment

    now = datetime.now(timezone.utc)
    today = now.date()
    end_date = today + _td(days=days)
    appts = list(
        db.scalars(
            select(CRMAppointment).where(
                CRMAppointment.company_id == tenant.company_id,
                CRMAppointment.is_deleted.is_(False),
                CRMAppointment.status != "cancelled",
                CRMAppointment.start_time >= datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc),
                CRMAppointment.start_time < datetime.combine(end_date, datetime.min.time(), tzinfo=timezone.utc),
            )
        ).all()
    )
    busy: list[tuple[datetime, datetime]] = []
    for a in appts:
        s = a.start_time.replace(tzinfo=timezone.utc) if a.start_time.tzinfo is None else a.start_time.astimezone(timezone.utc)
        e = a.end_time.replace(tzinfo=timezone.utc) if a.end_time.tzinfo is None else a.end_time.astimezone(timezone.utc)
        busy.append((s, e))

    slots: list[dict[str, str]] = []
    step = _td(minutes=duration_minutes)
    for d_off in range(days):
        day = today + _td(days=d_off)
        cursor = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc) + _td(hours=9)
        day_end = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc) + _td(hours=17)
        while cursor + step <= day_end and len(slots) < 8:
            slot_end = cursor + step
            if cursor >= now + _td(minutes=15):
                overlap = any(cursor < b_end and slot_end > b_start for b_start, b_end in busy)
                if not overlap:
                    slots.append({
                        "date": day.isoformat(),
                        "start_time": cursor.strftime("%H:%M"),
                        "end_time": slot_end.strftime("%H:%M"),
                        "start_iso": cursor.isoformat(),
                        "end_iso": slot_end.isoformat(),
                    })
            cursor += _td(minutes=30)

    return {
        "slots": slots,
        "duration_minutes": duration_minutes,
        "ai_credits_consumed": 0,
        "appointments_checked": len(busy),
    }


@router.get("/employees")
def list_employees(
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> list[dict[str, Any]]:
    employees = service.list_employees(tenant.company_id)
    return [
        {
            "id": str(e.id),
            "name": e.name,
            "email": e.email,
            "phone": e.phone,
            "role_title": e.role_title,
            "color_hex": e.color_hex,
            "working_hours": e.working_hours,
        }
        for e in employees
    ]


@router.post("/employees", status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: CreateEmployeeRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    emp = service.create_employee(tenant.company_id, payload.model_dump())
    return {"id": str(emp.id), "name": emp.name}


# --- Notes Endpoints ---

@router.post("/notes", status_code=status.HTTP_201_CREATED)
def create_note(
    payload: CreateNoteRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    try:
        note = service.create_note(tenant.company_id, payload.model_dump(), author_name="Utilisateur")
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    return {"id": str(note.id), "content": note.content}


# --- Pipelines & Opportunities ---

@router.get("/pipelines")
def list_pipelines(
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> list[dict[str, Any]]:
    return service.list_pipelines(tenant.company_id)


@router.post("/opportunities", status_code=status.HTTP_201_CREATED)
def create_opportunity(
    payload: CreateOpportunityRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    opp = CRMOpportunity(
        company_id=tenant.company_id,
        title=payload.title,
        company_name=payload.company_name,
        amount=payload.amount,
        currency=payload.currency,
        stage=payload.stage,
        probability=payload.probability,
        lead_id=payload.lead_id,
        expected_close_date=payload.expected_close_date,
        notes=payload.notes,
    )
    db.add(opp)
    db.commit()
    return {"id": str(opp.id), "title": opp.title, "stage": opp.stage}


# --- Automations ---

@router.get("/automations")
def list_automations(
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> list[dict[str, Any]]:
    autos = service.list_automations(tenant.company_id)
    return [
        {
            "id": str(a.id),
            "name": a.name,
            "trigger_type": a.trigger_type,
            "action_type": a.action_type,
            "is_active": a.is_active,
            "execution_count": a.execution_count,
        }
        for a in autos
    ]


@router.post("/automations/{automation_id}/toggle")
def toggle_automation(
    automation_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    is_active = service.toggle_automation(tenant.company_id, automation_id)
    return {"id": str(automation_id), "is_active": is_active}


# --- Google Calendar OAuth & Synchronization ---

@router.get("/calendar/connection")
def get_calendar_connection(
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    conn = service.get_calendar_connection(tenant.company_id)
    if not conn:
        return {
            "connected": False,
            "provider": None,
            "account_email": None,
            "requires_reconnect": False,
            "reconnect_message": None,
        }
    requires_reconnect = requires_calendar_reconnect(conn.sync_status, conn.sync_error)
    connection_status = "CONNECTED" if conn.sync_status == "connected" else "RECONNECT_REQUIRED" if requires_reconnect else "DISCONNECTED" if conn.sync_status == "disconnected" else "ERROR"
    return {
        "connected": conn.sync_status == "connected",
        "connection_status": connection_status,
        "provider": conn.provider,
        "account_email": conn.account_email,
        "calendar_id": conn.calendar_id,
        "sync_status": conn.sync_status,
        "sync_error": conn.sync_error,
        "requires_reconnect": requires_reconnect,
        "reconnect_message": (
            "Reconnectez Google Calendar pour reprendre les réservations"
            if requires_reconnect
            else None
        ),
        "last_synced_at": conn.last_synced_at.isoformat() if conn.last_synced_at else None,
    }


@router.get("/calendar/google/auth-url")
def get_google_calendar_auth_url(
    request: Request,
    response: Response,
    tenant: TenantContext = Depends(get_tenant_context),
    identity=Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    return_origin = _calendar_return_origin(settings, request.headers.get("x-avenqo-calendar-return-origin") or settings.frontend_url)
    redirect_uri = _google_redirect_uri(settings, request)
    if not (settings.google_calendar_client_id and settings.google_calendar_client_secret):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth non configuré sur cet environnement Sandbox (identifiants client manquants).",
        )
    provider = GoogleCalendarProvider(
        client_id=settings.google_calendar_client_id,
        client_secret=settings.google_calendar_client_secret,
        redirect_uri=redirect_uri,
    )
    state = _google_oauth_state(
        tenant.company_id,
        identity.user.id,
        settings.auth_jwt_secret,
        return_origin=return_origin,
        redirect_uri=redirect_uri,
    )
    now = datetime.now(timezone.utc)
    previous_states = db.scalars(
        select(CommerceOAuthState).where(
            CommerceOAuthState.company_id == tenant.company_id,
            CommerceOAuthState.actor_user_id == identity.user.id,
            CommerceOAuthState.provider == "google_calendar",
            CommerceOAuthState.consumed_at.is_(None),
        )
    ).all()
    for previous_state in previous_states:
        previous_state.consumed_at = now
    db.add(
        CommerceOAuthState(
            company_id=tenant.company_id,
            actor_user_id=identity.user.id,
            provider="google_calendar",
            external_account_id="google_calendar",
            state_hash=hash_token(state),
            expires_at=now + timedelta(minutes=10),
        )
    )
    db.commit()
    auth_url = provider.get_auth_url(state)
    _set_oauth_bind_cookie(response, state)
    return {"auth_url": auth_url}


@google_oauth_callback_router.get("/calendar/google/callback")
async def google_calendar_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    settings = get_settings()
    sandbox = _is_sandbox(settings)
    try:
        state_data = _verify_google_oauth_state(state, settings.auth_jwt_secret)
    except HTTPException:
        if sandbox:
            logging.getLogger("avenqo.calendar").warning(
                "sandbox calendar callback rejected state request_id=%s",
                getattr(request.state, "request_id", None),
            )
            return _sandbox_calendar_redirect(settings, None, ok=False)
        raise
    tenant_id = UUID(state_data["tenant_id"])
    user_id = UUID(state_data["user_id"])
    now = datetime.now(timezone.utc)
    raw_origin = state_data.get("return_origin")
    return_origin = None
    if raw_origin:
        try:
            return_origin = _calendar_return_origin(settings, raw_origin)
        except HTTPException:
            if sandbox:
                return _sandbox_calendar_redirect(settings, None, ok=False)
            raise
    if sandbox and not return_origin:
        return_origin = _SANDBOX_RENDER_ORIGIN
    # Google returns the browser to the API host. The binding cookie was set on
    # the web origin, so a cookie on this host must not block the handoff.
    if return_origin and request.headers.get("x-avenqo-calendar-relay") != "1" and (
        sandbox or not request.cookies.get(_OAUTH_BIND_COOKIE)
    ):
        return RedirectResponse(
            url=f"{return_origin}/api/v1/crm/calendar/google/relay?{urlencode({'code': code, 'state': state})}",
            status_code=303,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    apply_tenant_rls(db, tenant_id)
    oauth_state = db.scalar(
        select(CommerceOAuthState)
        .where(
            CommerceOAuthState.provider == "google_calendar",
            CommerceOAuthState.state_hash == hash_token(state),
            CommerceOAuthState.consumed_at.is_(None),
        )
        .with_for_update()
    )
    if (
        oauth_state is None
        or _as_utc(oauth_state.expires_at) <= now
        or oauth_state.company_id != tenant_id
        or oauth_state.actor_user_id != user_id
    ):
        raise HTTPException(status_code=400, detail="État OAuth Google invalide ou déjà utilisé.")
    # The browser binding cookie is checked only on the web-origin relay hop.
    _require_oauth_bind(request, state)
    apply_tenant_rls(db, tenant_id)
    oauth_state.consumed_at = now
    db.add(oauth_state)
    db.commit()

    cipher = get_connector_secret_cipher()
    provider = GoogleCalendarProvider(
        client_id=settings.google_calendar_client_id,
        client_secret=settings.google_calendar_client_secret,
        redirect_uri=state_data.get("redirect_uri") or _google_redirect_uri(settings, request),
    )
    tokens = await provider.exchange_code(code)
    # Verify real Calendar access before recording CONNECTED; no event writes.
    if not tokens.get("access_token") or not tokens.get("account_email"):
        raise HTTPException(status_code=502, detail="Identité du compte Google non confirmée.")
    await provider.list_calendars(tokens)
    encrypted_creds = cipher.encrypt(tokens)
    email = tokens.get("account_email") or "compte-google@avenqo.ca"

    conn = db.scalars(
        select(CRMCalendarConnection).where(
            CRMCalendarConnection.company_id == tenant_id,
            CRMCalendarConnection.provider == "google",
        )
    ).first()
    if conn:
        if conn.account_email.strip().lower() != email.strip().lower() and db.scalar(
            select(CRMAppointment.id).where(
                CRMAppointment.company_id == tenant_id,
                CRMAppointment.calendar_provider == "google",
                CRMAppointment.external_event_id.is_not(None),
                CRMAppointment.is_deleted.is_(False),
            ).limit(1)
        ) is not None:
            raise HTTPException(status_code=409, detail={"code": "CALENDAR_HAS_LINKED_APPOINTMENTS"})
        conn.provider = "google"
        conn.user_id = user_id
        conn.account_email = email
        conn.encrypted_credentials = encrypted_creds
        conn.sync_status = "connected"
        conn.last_synced_at = now
        conn.sync_error = None
    else:
        conn = CRMCalendarConnection(
            company_id=tenant_id,
            user_id=user_id,
            provider="google",
            account_email=email,
            calendar_id="primary",
            encrypted_credentials=encrypted_creds,
            sync_status="connected",
            last_synced_at=now,
        )
        db.add(conn)

    db.commit()
    if sandbox:
        redirect = _sandbox_calendar_redirect(settings, return_origin, ok=True)
    else:
        redirect = RedirectResponse(
            url=f"{return_origin or settings.frontend_url.rstrip('/')}/crm?tab=connections&integration=google_calendar",
            status_code=303,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    redirect.delete_cookie(_OAUTH_BIND_COOKIE, path=_OAUTH_BIND_PATH)
    return redirect


@router.get("/calendar/outlook/auth-url")
def get_outlook_calendar_auth_url(
    response: Response,
    tenant: TenantContext = Depends(get_tenant_context),
    identity=Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    if not all(
        (
            settings.microsoft_calendar_client_id,
            settings.microsoft_calendar_client_secret,
            settings.microsoft_calendar_redirect_uri,
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Microsoft Outlook OAuth non configuré sur ce serveur.",
        )
    provider = OutlookCalendarProvider(
        client_id=settings.microsoft_calendar_client_id,
        client_secret=settings.microsoft_calendar_client_secret,
        redirect_uri=_outlook_redirect_uri(settings),
    )
    state = _outlook_oauth_state(tenant.company_id, identity.user.id, settings.auth_jwt_secret)
    now = datetime.now(timezone.utc)
    previous_states = db.scalars(
        select(CommerceOAuthState).where(
            CommerceOAuthState.company_id == tenant.company_id,
            CommerceOAuthState.actor_user_id == identity.user.id,
            CommerceOAuthState.provider == "outlook_calendar",
            CommerceOAuthState.consumed_at.is_(None),
        )
    ).all()
    for previous_state in previous_states:
        previous_state.consumed_at = now
    db.add(
        CommerceOAuthState(
            company_id=tenant.company_id,
            actor_user_id=identity.user.id,
            provider="outlook_calendar",
            external_account_id="outlook_calendar",
            state_hash=hash_token(state),
            expires_at=now + timedelta(minutes=10),
        )
    )
    db.commit()
    auth_url = provider.get_auth_url(state)
    _set_oauth_bind_cookie(response, state)
    return {"auth_url": auth_url}


@google_oauth_callback_router.get("/calendar/outlook/callback")
async def outlook_calendar_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    _require_oauth_bind(request, state)
    settings = get_settings()
    state_data = _verify_outlook_oauth_state(state, settings.auth_jwt_secret)
    tenant_id = UUID(state_data["tenant_id"])
    user_id = UUID(state_data["user_id"])
    now = datetime.now(timezone.utc)
    oauth_state = db.scalar(
        select(CommerceOAuthState)
        .where(
            CommerceOAuthState.provider == "outlook_calendar",
            CommerceOAuthState.state_hash == hash_token(state),
            CommerceOAuthState.consumed_at.is_(None),
        )
        .with_for_update()
    )
    if (
        oauth_state is None
        or _as_utc(oauth_state.expires_at) <= now
        or oauth_state.company_id != tenant_id
        or oauth_state.actor_user_id != user_id
    ):
        raise HTTPException(status_code=400, detail="État OAuth Outlook invalide ou déjà utilisé.")
    apply_tenant_rls(db, tenant_id)
    oauth_state.consumed_at = now
    db.commit()
    provider = OutlookCalendarProvider(
        client_id=settings.microsoft_calendar_client_id,
        client_secret=settings.microsoft_calendar_client_secret,
        redirect_uri=_outlook_redirect_uri(settings),
    )
    tokens = await provider.exchange_code(code)
    encrypted_creds = get_connector_secret_cipher().encrypt(tokens)
    email = tokens.get("account_email") or ""
    if not email:
        raise HTTPException(400, "Microsoft n'a pas renvoyé l'adresse du compte.")
    conn = db.scalars(
        select(CRMCalendarConnection).where(
            CRMCalendarConnection.company_id == tenant_id,
            CRMCalendarConnection.provider == "outlook",
        )
    ).first()
    if conn:
        conn.user_id = user_id
        conn.account_email = email
        conn.encrypted_credentials = encrypted_creds
        conn.sync_status = "connected"
        conn.last_synced_at = now
        conn.sync_error = None
    else:
        db.add(
            CRMCalendarConnection(
                company_id=tenant_id,
                user_id=user_id,
                provider="outlook",
                account_email=email,
                calendar_id="primary",
                encrypted_credentials=encrypted_creds,
                sync_status="connected",
                last_synced_at=now,
            )
        )
    db.commit()
    redirect = RedirectResponse(
        url=f"{settings.frontend_url.rstrip('/')}/integrations?integration=outlook_calendar&status=connected",
        status_code=303,
    )
    redirect.delete_cookie(_OAUTH_BIND_COOKIE, path=_OAUTH_BIND_PATH)
    return redirect


@router.get("/calendar/google/calendars")
async def list_google_calendars(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conn = db.scalars(
        select(CRMCalendarConnection).where(
            CRMCalendarConnection.company_id == tenant.company_id,
            CRMCalendarConnection.provider == "google",
            CRMCalendarConnection.sync_status == "connected",
        )
    ).first()
    if not conn:
        raise HTTPException(status_code=404, detail="Google Calendar non connecté.")
    try:
        credentials = get_connector_secret_cipher().decrypt(conn.encrypted_credentials)
        provider = GoogleCalendarProvider(
            client_id=get_settings().google_calendar_client_id,
            client_secret=get_settings().google_calendar_client_secret,
            redirect_uri=get_settings().google_calendar_redirect_uri,
        )
        try:
            calendars = await provider.list_calendars(credentials)
        except CalendarProviderError as exc:
            if "401" not in str(exc) or not credentials.get("refresh_token"):
                raise
            refreshed = await provider.refresh_access_token(credentials["refresh_token"])
            credentials = {**credentials, **refreshed}
            calendars = await provider.list_calendars(credentials)
            conn.encrypted_credentials = get_connector_secret_cipher().encrypt(credentials)
            db.commit()
        return {"selected_calendar_id": conn.calendar_id, "calendars": calendars}
    except CalendarTokenRevokedError as exc:
        conn.sync_status = "error"
        conn.sync_error = "Google token expired or revoked. Please reconnect."
        db.commit()
        raise HTTPException(status_code=409, detail="Reconnectez Google Calendar pour reprendre les réservations.") from exc
    except Exception as exc:
        conn.sync_status = "error"
        conn.sync_error = "Impossible de lire les calendriers Google."
        db.commit()
        raise HTTPException(status_code=502, detail="Calendriers Google indisponibles.") from exc


@router.post("/calendar/google/sync")
async def sync_google_calendar(
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, int]:
    try:
        return await service.sync_from_google(tenant.company_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Synchronisation Google Calendar indisponible.") from exc


@router.get("/calendar/google/events")
async def get_google_calendar_events(
    start: datetime | None = None,
    end: datetime | None = None,
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, list[dict[str, Any]]]:
    now = datetime.now(timezone.utc)
    try:
        events = await service.list_google_events(
            tenant.company_id,
            start_time=start or now,
            end_time=end or now + timedelta(days=365),
        )
        return {"events": events}
    except CalendarTokenRevokedError as exc:
        raise HTTPException(status_code=409, detail="Reconnectez Google Calendar pour reprendre les réservations.") from exc
    except Exception as exc:
        logger.warning("Événements Google Calendar indisponibles pour company=%s: %s", tenant.company_id, exc)
        return {"events": []}


class GoogleCalendarSelectionRequest(BaseModel):
    calendar_id: str = Field(min_length=1, max_length=255)


@router.put("/calendar/google/selection")
def select_google_calendar(
    payload: GoogleCalendarSelectionRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    conn = db.scalars(
        select(CRMCalendarConnection).where(
            CRMCalendarConnection.company_id == tenant.company_id,
            CRMCalendarConnection.provider == "google",
            CRMCalendarConnection.sync_status == "connected",
        )
    ).first()
    if not conn:
        raise HTTPException(status_code=404, detail="Google Calendar non connecté.")
    old_calendar = conn.account_email if conn.calendar_id == "primary" else conn.calendar_id
    new_calendar = conn.account_email if payload.calendar_id == "primary" else payload.calendar_id
    if old_calendar != new_calendar and db.scalar(
        select(CRMAppointment.id).where(
            CRMAppointment.company_id == tenant.company_id,
            CRMAppointment.calendar_provider == "google",
            CRMAppointment.external_event_id.is_not(None),
            CRMAppointment.is_deleted.is_(False),
        ).limit(1)
    ) is not None:
        raise HTTPException(status_code=409, detail={"code": "CALENDAR_HAS_LINKED_APPOINTMENTS"})
    conn.calendar_id = payload.calendar_id
    conn.last_synced_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "selected", "calendar_id": conn.calendar_id}


@router.post("/calendar/disconnect")
def disconnect_calendar(
    tenant: TenantContext = Depends(get_tenant_context),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    service.disconnect_calendar(tenant.company_id)
    return {"status": "disconnected"}


# --- Avenqo CRM AI Copilot Real Tool Endpoint ---

class CRMCopilotChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None
    locale: str = "fr"
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=100)
    confirmed: bool = False
    confirmation_command: str | None = Field(default=None, max_length=16)


@router.post("/copilot/chat")
async def crm_copilot_chat(
    req: CRMCopilotChatRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    membership=Depends(get_active_ai_membership),
    db: Session = Depends(get_db),
    service: CRMService = Depends(_get_crm_service),
) -> dict[str, Any]:
    permissions = frozenset(effective_permissions(identity.user))
    if "ai:use" not in permissions or not ModuleEntitlementService(db).can_use_module(tenant, "crm"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)
    msg = req.message.strip().lower()

    availability_words = ("disponib", "dispo", "créneau", "place", "available", "availability", "program liber", "disponibilidad")
    if any(word in msg for word in availability_words):
        from zoneinfo import ZoneInfo
        company = db.get(Company, tenant.company_id)
        tz_name = (company.timezone if company else None) or "America/Toronto"
        zone = ZoneInfo(tz_name)
        today = datetime.now(zone).date()
        target_day = today
        if any(word in msg for word in ("demain", "tomorrow", "mâine", "mañana")):
            target_day += timedelta(days=1)
        weekdays = (("lundi", "monday", "luni", "lunes"), ("mardi", "tuesday", "marți", "martes"),
                    ("mercredi", "wednesday", "miercuri", "miércoles"), ("jeudi", "thursday", "joi", "jueves"),
                    ("vendredi", "friday", "vineri", "viernes"), ("samedi", "saturday", "sâmbătă", "sábado"),
                    ("dimanche", "sunday", "duminică", "domingo"))
        for weekday, names in enumerate(weekdays):
            if any(name in msg for name in names):
                target_day = today + timedelta(days=(weekday - today.weekday()) % 7 or 7)
                break
        hour_match = re.search(r"(?:à|at|la|a las)\s+(\d{1,2})(?:\s*[h:]\s*(\d{2}))?", msg)
        availability = CRMAvailabilityService(db)
        try:
            if hour_match:
                start = datetime.combine(target_day, datetime.min.time()).replace(hour=int(hour_match[1]), minute=int(hour_match[2] or 0))
                result = await availability.check_availability(tenant.company_id, start)
                slots = [result] if result["available"] else []
                state = result["state"]
            else:
                slots = await availability.list_available_slots(tenant.company_id, target_day)
                if any(word in msg for word in ("afternoon", "après-midi", "după-amiaz", "tarde")):
                    slots = [slot for slot in slots if datetime.fromisoformat(slot["start_time"]).astimezone(zone).hour >= 12]
                state = "AVAILABLE" if slots else "BUSY"
        except (AvailabilityUnavailable, ValueError) as exc:
            slots, state = [], str(exc) if isinstance(exc, AvailabilityUnavailable) else "INVALID_INTERVAL"
        replies = {
            "fr": "Disponibilités vérifiées." if slots else "Aucun créneau disponible ou vérification indisponible.",
            "en": "Availability checked." if slots else "No available slot or availability could not be verified.",
            "ro": "Disponibilitatea a fost verificată." if slots else "Nu există interval disponibil sau verificarea nu este disponibilă.",
            "es": "Disponibilidad verificada." if slots else "No hay horario disponible o no se pudo verificar la disponibilidad.",
        }
        return {"reply": replies.get(req.locale.split("-")[0], replies["en"]), "status": "success" if state in ("AVAILABLE", "BUSY") else "unavailable",
                "state": state, "slots": slots, "locale": req.locale}

    # 1. Natural Language Appointment Creation (Target workflow §12)
    # Example: "Crée un rendez-vous aujourd'hui à 14h30 de physiothérapie d'une durée de 30 minutes."
    # Do not treat the letter "h" in "aujourd'hui" as a time hint — that made
    # "mes rendez-vous aujourd'hui" look like a create command (HTTP 200, wrong action).
    has_create_verb = any(k in msg for k in [
        "crée un rendez-vous", "créer un rendez-vous", "planifie", "planifier",
        "prendre rendez-vous", "nouveau rendez-vous",
        "create an appointment", "create appointment", "schedule appointment",
        "book appointment", "new appointment",
    ])
    has_time_hint = bool(
        re.search(r"\d{1,2}\s*[h:]\s*\d{0,2}", msg)
        or re.search(r"\b(heure|am|pm)\b", msg)
        or " at " in msg
    )
    is_create_intent = has_create_verb and has_time_hint

    if is_create_intent:
        if "crm:appointments:write" not in permissions:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)
        if not req.confirmed or req.confirmation_command != "/confirm":
            return {
                "reply": (
                    "Explicitly confirm this appointment creation with /confirm."
                    if req.locale == "en"
                    else "Confirmez explicitement la création du rendez-vous avec /confirm."
                ),
                "status": "confirmation_required",
                "action": "appointment_not_created",
            }
        if not req.idempotency_key:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY)
        conversation_uuid = UUID(req.conversation_id) if req.conversation_id else UUID(int=0)
        request_id = resolve_ai_request_id(
            req.idempotency_key,
            tenant_id=tenant.company_id,
            user_id=identity.user.id,
            conversation_id=conversation_uuid,
        )
        now = datetime.now(timezone.utc)
        target_date = now.date()
        date_label = "aujourd'hui" if req.locale == "fr" else "today"

        if "demain" in msg or "tomorrow" in msg:
            target_date = target_date + timedelta(days=1)
            date_label = "demain" if req.locale == "fr" else "tomorrow"

        # Extract time: 14h30, 14:30, 14h
        time_match = re.search(r"(\d{1,2})[h:](\d{2})?", msg)
        hour = 14
        minute = 30
        if time_match:
            hour = int(time_match.group(1))
            minute = int(time_match.group(2)) if time_match.group(2) else 0

        # Extract duration
        duration_match = re.search(r"(\d+)\s*(?:min|minutes?)", msg)
        duration = int(duration_match.group(1)) if duration_match else 30

        # Extract service title (dynamically defaults to company's active service or generic consultation)
        first_service = db.scalar(
            select(CRMServiceModel).where(
                CRMServiceModel.company_id == tenant.company_id,
                CRMServiceModel.is_active.is_(True),
            )
        )
        default_title = first_service.name if first_service else ("Client Consultation" if req.locale == "en" else "Consultation client")
        service_title = default_title
        if "physio" in msg:
            service_title = "Physiotherapy" if req.locale == "en" else "Physiothérapie"
        elif "massage" in msg or "massoth" in msg:
            service_title = "Massage therapy" if req.locale == "en" else "Massothérapie"
        elif "consult" in msg:
            service_title = "Consultation"
        elif "entretien" in msg or "maintenance" in msg:
            service_title = "Maintenance" if req.locale == "en" else "Entretien"
        elif "répar" in msg or "repair" in msg:
            service_title = "Repair" if req.locale == "en" else "Réparation"
        elif "démo" in msg or "demo" in msg:
            service_title = "Demo" if req.locale == "en" else "Démonstration"
        elif "vente" in msg or "sales" in msg:
            service_title = "Sales meeting" if req.locale == "en" else "Rendez-vous commercial"

        start_dt = datetime(target_date.year, target_date.month, target_date.day, hour, minute, tzinfo=timezone.utc)
        end_dt = start_dt + timedelta(minutes=duration)

        # Availability / Conflict check
        avail_svc = CRMAvailabilityService(db, cipher=get_connector_secret_cipher())
        has_conflict, conflict_reason = avail_svc.check_conflict(tenant.company_id, start_dt, end_dt)
        if has_conflict:
            return {
                "reply": (
                    f"Unable to create appointment: slot is already booked at {hour:02d}:{minute:02d} ({conflict_reason})."
                    if req.locale == "en"
                    else f"Impossible de créer le rendez-vous : créneau occupé à {hour:02d}h{minute:02d} ({conflict_reason})."
                ),
                "status": "conflict",
                "action": "conflict_detected",
                "conflict_reason": conflict_reason,
            }

        email_match = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", msg)
        phone_match = re.search(r"(?:\+?\d[\d\s().-]{7,}\d)", msg)
        id_match = re.search(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}",
            msg,
        )
        name_match = re.search(
            r"(?:pour|for)\s+(.+?)(?=\s+(?:demain|tomorrow|aujourd'hui|today|à|at|avec|with|\d{1,2}[h:])\b|$)",
            msg,
        )
        if ("mon adresse courriel" in msg or "my real email" in msg) and not email_match:
            client = None
            resolution_error = "J'ai besoin du courriel ou du numéro de téléphone du client pour identifier le bon dossier."
        else:
            requested_identifier = (
                email_match.group(0)
                if email_match
                else phone_match.group(0)
                if phone_match
                else id_match.group(0)
                if id_match
                else name_match.group(1).strip()
                if name_match
                else ""
            )
            if not requested_identifier:
                client = None
                resolution_error = "J'ai besoin du courriel ou du numéro de téléphone du client pour identifier le bon dossier."
            else:
                try:
                    client_id = UUID(requested_identifier)
                    client = service.get_client(tenant.company_id, client_id)
                    resolution_error = None if client else "Client introuvable dans ce tenant."
                except ValueError:
                    client, resolution_error = service.resolve_client_for_appointment(
                        tenant.company_id,
                        requested_identifier,
                        email=email_match.group(0) if email_match else None,
                        phone=phone_match.group(0) if phone_match else None,
                    )
        if not client:
            return {
                "reply": resolution_error
                if req.locale != "en"
                else "I need the customer's email address or phone number to identify the correct record.",
                "status": "customer_required",
                "action": "appointment_not_created",
            }
        if not service.is_valid_customer_email(client.email):
            return {
                "reply": (
                    "I need the customer's real email address before booking."
                    if req.locale == "en"
                    else "J'ai besoin du courriel réel du client avant de réserver."
                ),
                "status": "customer_required",
                "action": "appointment_not_created",
            }

        apt, err = await service.create_appointment(
            tenant.company_id,
            {
                "client_id": client.id,
                "title": service_title,
                "start_time": start_dt,
                "duration_minutes": duration,
                "notes": f"Created via Avenqo Copilot • {service_title}" if req.locale == "en" else f"Créé via Avenqo Copilot • {service_title}",
                "idempotency_key": f"crm-copilot:{request_id}",
            },
            actor_name="Avenqo Copilot",
        )
        if err or apt is None:
            return {
                "reply": f"Booking error: {err or 'Failed to create appointment'}" if req.locale == "en" else f"Erreur lors de la réservation : {err or 'Échec de la création du rendez-vous'}",
                "status": "error"
            }

        end_hour = end_dt.hour
        end_minute = end_dt.minute
        reply_msg = (
            f"{service_title} appointment created for {date_label} from {hour:02d}:{minute:02d} to {end_hour:02d}:{end_minute:02d}."
            if req.locale == "en"
            else f"Rendez-vous de {service_title.lower()} créé {date_label} de {hour:02d}h{minute:02d} à {end_hour:02d}h{end_minute:02d}."
        )
        return {
            "reply": reply_msg,
            "status": "success",
            "action": "appointment_created",
            "appointment": {
                "id": str(apt.id),
                "title": apt.title,
                "start_time": apt.start_time.isoformat(),
                "end_time": apt.end_time.isoformat(),
                "status": apt.status,
                "calendar_synced": bool(apt.external_event_id),
            },
        }

    is_en = req.locale == "en"

    # 2. Available Slots / Availability Search
    if any(k in msg for k in ["créneau", "créneaux", "disponibilité", "dispo", "slot", "slots", "libre", "available"]):
        avail_svc = CRMAvailabilityService(db)
        target_date = datetime.now(timezone.utc).date()
        if "demain" in msg or "tomorrow" in msg:
            target_date = target_date + timedelta(days=1)
        try:
            slots = await avail_svc.list_available_slots(tenant.company_id, target_date)
        except AvailabilityUnavailable as exc:
            if str(exc) == "BUSINESS_HOURS_NOT_CONFIGURED":
                msg_reply = (
                    "Your company's business hours have not been configured yet. Please configure them in the CRM via Hours & Services."
                    if is_en
                    else "Les horaires d'ouverture de votre entreprise ne sont pas encore configurés. Veuillez d'abord les configurer dans le CRM via le bouton Horaires & Services."
                )
                return {
                    "reply": msg_reply,
                    "status": "unavailable",
                    "state": "UNCONFIGURED",
                    "reason": "BUSINESS_HOURS_NOT_CONFIGURED",
                    "slots": [],
                }
            slots = []
        count = len(slots)
        if count == 0:
            date_str = target_date.strftime("%Y-%m-%d") if is_en else target_date.strftime("%d/%m/%Y")
            msg_reply = f"No available slots found for {date_str}." if is_en else f"Aucun créneau libre disponible pour le {date_str}."
            return {
                "reply": msg_reply,
                "status": "success",
                "slots": [],
            }
        sample_slots = slots[:4]
        slots_str = ", ".join([s.get("start_time", "").split("T")[-1][:5] for s in sample_slots])
        date_str = target_date.strftime("%Y-%m-%d") if is_en else target_date.strftime("%d/%m/%Y")
        msg_reply = (
            f"I found {count} available slot(s) for {date_str}. Earliest openings: {slots_str}."
            if is_en
            else f"J'ai trouvé {count} créneau(x) libre(s) pour le {date_str}. Premières disponibilités : {slots_str}."
        )
        return {
            "reply": msg_reply,
            "status": "success",
            "slots": slots,
        }

    # 3. View Today's Appointments
    if any(k in msg for k in ["mes rendez-vous", "rendez-vous aujourd'hui", "agenda", "today's appointments", "my appointments"]):
        today_date = datetime.now(timezone.utc).date()
        day_start = datetime.combine(today_date, datetime.min.time(), tzinfo=timezone.utc)
        day_end = day_start + timedelta(days=1)
        appts = service.list_appointments(
            tenant.company_id,
            start_date=day_start,
            end_date=day_end,
            limit=10,
        )
        if not appts:
            msg_reply = (
                "Your calendar is completely open for today. No appointments scheduled."
                if is_en
                else "Votre calendrier est entièrement libre pour aujourd'hui. Aucun rendez-vous prévu."
            )
            return {
                "reply": msg_reply,
                "status": "success",
                "appointments": [],
            }
        lines = [
            f"• {a['title']} ({a.get('client_name') or ('Client' if not is_en else 'Customer')}) "
            f"{'at' if is_en else 'à'} {str(a.get('start_time') or '')[11:16]}"
            for a in appts
        ]
        header = f"You have {len(appts)} appointment(s) scheduled today:\n" if is_en else f"Vous avez {len(appts)} rendez-vous prévu(s) aujourd'hui :\n"
        return {
            "reply": header + "\n".join(lines),
            "status": "success",
            "appointments": [{"id": a["id"], "title": a["title"]} for a in appts],
        }

    # 4. Search Client
    if any(k in msg for k in ["rechercher un client", "cherche client", "trouver client", "search client", "find client"]):
        query_cleaned = re.sub(r"(rechercher|cherche|trouver|un|le|la|les|client|clients|search|find)", "", msg).strip()
        clients = service.list_clients(tenant.company_id, search=query_cleaned or None, limit=5)
        if not clients:
            msg_reply = f"No clients found matching '{query_cleaned}'." if is_en else f"Aucun client trouvé pour '{query_cleaned}'."
            return {"reply": msg_reply, "status": "success", "clients": []}
        lines = [f"• {c.full_name} ({c.email or c.phone or ('Contact' if not is_en else 'No phone/email')})" for c in clients]
        header = f"{len(clients)} client(s) found:\n" if is_en else f"{len(clients)} client(s) trouvé(s) :\n"
        return {
            "reply": header + "\n".join(lines),
            "status": "success",
            "clients": [{"id": str(c.id), "name": c.full_name} for c in clients],
        }

    # 5. Generate Report / KPIs
    if any(k in msg for k in ["rapport", "kpi", "chiffres", "statistiques", "métriques", "report", "overview"]):
        kpis = service.get_kpis(tenant.company_id)
        cur = kpis.get("currency", "CAD")
        rev = kpis.get("total_revenue_generated", 0.0)
        clients_count = kpis.get("active_clients", 0)
        appts_count = kpis.get("appointments_this_month", 0)
        att_rate = kpis.get("attendance_rate_percent")
        att_display = (
            f"{att_rate:.1f} %"
            if isinstance(att_rate, (int, float))
            else ("insufficient data" if is_en else "données insuffisantes")
        )
        if is_en:
            msg_reply = (
                f"Live CRM performance overview:\n"
                f"• Active clients: {clients_count}\n"
                f"• Appointments this month: {appts_count}\n"
                f"• Attendance rate: {att_display}\n"
                f"• Revenue generated: {rev:,.2f} {cur}\n"
                f"All metrics are computed live from your tenant registry."
            )
        else:
            msg_reply = (
                f"Synthèse de vos indicateurs CRM en direct :\n"
                f"• Clients actifs : {clients_count}\n"
                f"• Rendez-vous ce mois : {appts_count}\n"
                f"• Taux de présence : {att_display}\n"
                f"• Revenus générés : {rev:,.2f} {cur}\n"
                f"Toutes ces données sont issues du registre normalisé de votre entreprise."
            )
        return {
            "reply": msg_reply,
            "status": "success",
            "kpis": kpis,
        }

    # 6. Reminders are not sent from chat. Report the tenant's automations only.
    if any(k in msg for k in ["rappels", "envoyer des rappels", "relance", "reminders", "send reminders"]):
        autos = service.list_automations(tenant.company_id)
        active = sum(1 for item in autos if item.is_active)
        if is_en:
            msg_reply = (
                f"No reminder was sent. This company has {len(autos)} automation(s), {active} active. "
                "Reminders leave only through an enabled automation."
            )
        else:
            msg_reply = (
                f"Aucun rappel n'a été envoyé. Cette entreprise a {len(autos)} automatisation(s), dont {active} active(s). "
                "Les rappels partent seulement par une automatisation activée."
            )
        return {
            "reply": msg_reply,
            "status": "success",
            "reminders_sent": 0,
            "automations": len(autos),
            "active_automations": active,
        }

    # General Contextual Help Response
    msg_reply = (
        "Hello! I am your live Avenqo Copilot connected directly to your CRM. "
        "I can check availability, schedule or reschedule appointments, search clients, or generate real-time activity reports."
        if is_en
        else "Bonjour ! Je suis votre Copilot Avenqo connecté en temps réel à votre CRM. "
        "Je peux vérifier vos disponibilités, planifier ou déplacer des rendez-vous, "
        "rechercher vos clients ou générer vos rapports d'activité."
    )
    return {
        "reply": msg_reply,
        "status": "success",
    }
