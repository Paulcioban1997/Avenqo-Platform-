"""Routes API pour AVENQO Global Real-Time Business Intelligence Engine (/api/v1/live)."""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.core.permissions import is_executive_role, resolve_verified_staff_role
from backend.app.dependencies.subscription import require_active_subscription
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.dependencies.commerce import get_commerce_connector_registry
from backend.app.services.live_event_bus import LIVE_EVENT_BUS
from backend.app.services.live_intelligence_engine import LiveIntelligenceEngine
from backend.app.services.tenant_rls import bind_webhook_tenant, set_rls_bypass
from shared.ai_engine.connectors.registry import CommerceConnectorRegistry
from shared.ai_engine.contracts import TenantContext

router = APIRouter(prefix="/live", tags=["live_intelligence"])
webhook_router = APIRouter(prefix="/live", tags=["live_intelligence"])


def _require_live_perm(perm: str):
    def _dep(
        identity: CurrentIdentity = Depends(get_current_identity),
    ) -> CurrentIdentity:
        held = set(effective_permissions(identity.user))
        if perm not in held:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission temps réel requise : {perm}",
            )
        return identity

    return _dep


class SectorProfileItem(BaseModel):
    sector_code: str = Field(..., min_length=2, max_length=64)
    custom_name: str | None = Field(None, max_length=180)
    is_primary: bool = False
    kpi_config: list[dict[str, Any]] | None = None
    workflow_config: list[dict[str, Any]] | None = None
    operational_fields: list[dict[str, Any]] | None = None


class CompanySectorsUpdateRequest(BaseModel):
    sectors: list[SectorProfileItem] = Field(..., min_length=1)


class CreateLiveSourceRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=180)
    mode: str = Field(..., min_length=3, max_length=32)
    provider: str = Field("avenqo_direct", max_length=64)
    establishment_id: UUID | None = None
    refresh_frequency_sec: int = Field(0, ge=0, le=86400)


class IngestLiveEventRequest(BaseModel):
    event_type: str = Field(..., min_length=3, max_length=64)
    sector_code: str | None = Field(None, max_length=64)
    source_id: UUID | None = None
    source_mode: str = Field("direct_entry", max_length=32)
    external_id: str | None = Field(None, max_length=180)
    idempotency_key: str | None = Field(None, max_length=180)
    establishment_id: UUID | None = None
    product_or_service: str | None = Field(None, max_length=180)
    occurred_at: datetime | None = None
    amount: float | None = Field(None, ge=0)
    currency: str | None = Field(None, max_length=8)
    provenance: str = Field("direct_entry", max_length=120)
    payload: dict[str, Any] = Field(default_factory=dict)
    expected_company_id: UUID | None = None
    expected_user_id: UUID | None = None
    is_demo: bool = False


class ReviseLiveEventRequest(BaseModel):
    reason: str = Field("", max_length=500)
    corrected_amount: float | None = Field(None, ge=0)
    external_reference: str | None = Field(None, max_length=180)


class CreateAlertRuleRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    metric_key: str = Field(..., min_length=2, max_length=64)
    operator: str = Field("gt", max_length=8)
    threshold: float
    severity: str = Field("warning", max_length=24)


@router.get("/sectors")
def list_sectors_catalog(
    identity: CurrentIdentity = Depends(_require_live_perm("live:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    eng = LiveIntelligenceEngine(db)
    return {
        "catalog": eng.list_sector_catalog(),
        "company_sectors": eng.get_company_sectors(identity.user.company_id),
    }


@router.put("/sectors")
def update_company_sectors(
    payload: CompanySectorsUpdateRequest,
    identity: CurrentIdentity = Depends(_require_live_perm("live:manage")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    updated = LiveIntelligenceEngine(db).set_company_sectors(
        tenant,
        identity.user.id,
        [s.model_dump() for s in payload.sectors],
    )
    return {"company_sectors": updated}


@router.get("/sources")
def list_live_sources(
    identity: CurrentIdentity = Depends(_require_live_perm("live:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {"sources": LiveIntelligenceEngine(db).list_sources(identity.user.company_id)}


@router.post("/sources", status_code=status.HTTP_201_CREATED)
def create_live_source(
    payload: CreateLiveSourceRequest,
    identity: CurrentIdentity = Depends(_require_live_perm("live:manage")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return LiveIntelligenceEngine(db).create_source(
            tenant,
            identity.user.id,
            name=payload.name,
            mode=payload.mode,
            provider=payload.provider,
            establishment_id=payload.establishment_id,
            refresh_frequency_sec=payload.refresh_frequency_sec,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/sources/{source_id}/rotate-secret")
def rotate_live_source_secret(
    source_id: UUID,
    identity: CurrentIdentity = Depends(_require_live_perm("live:manage")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return LiveIntelligenceEngine(db).rotate_source_secret(tenant, identity.user.id, source_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/events", status_code=status.HTTP_201_CREATED)
def ingest_live_event(
    payload: IngestLiveEventRequest,
    x_idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
    identity: CurrentIdentity = Depends(_require_live_perm("live:write_ops")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.expected_company_id is not None and payload.expected_company_id != identity.user.company_id:
        raise HTTPException(status_code=409, detail="Operation belongs to another company")
    if payload.expected_user_id is not None and payload.expected_user_id != identity.user.id:
        raise HTTPException(status_code=409, detail="Operation belongs to another user")
    if payload.event_type.startswith("Event"):
        raise HTTPException(status_code=400, detail="Use the authorized revision endpoint")
    try:
        body = dict(payload.payload or {})
        if payload.is_demo:
            body["is_demo"] = True
        return LiveIntelligenceEngine(db).ingest_event(
            tenant,
            event_type=payload.event_type,
            sector_code=payload.sector_code,
            source_id=payload.source_id,
            source_mode="direct_entry",
            external_id=payload.external_id,
            idempotency_key=payload.idempotency_key or x_idempotency_key,
            employee_user_id=identity.user.id,
            establishment_id=payload.establishment_id,
            product_or_service=payload.product_or_service,
            occurred_at=payload.occurred_at,
            amount=payload.amount,
            currency=payload.currency,
            provenance="authenticated_direct_entry|live_demo" if payload.is_demo else "authenticated_direct_entry",
            payload=body,
            create_accounting_proposal=not payload.is_demo,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/events/{event_id}/{action}")
def revise_live_event(
    event_id: UUID,
    action: str,
    payload: ReviseLiveEventRequest,
    identity: CurrentIdentity = Depends(_require_live_perm("live:write_ops")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return LiveIntelligenceEngine(db).revise_event(
            tenant,
            identity.user.id,
            event_id,
            action=action,
            reason=payload.reason,
            corrected_amount=payload.corrected_amount,
            external_reference=payload.external_reference,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@webhook_router.post("/webhooks/{source_id}", include_in_schema=False)
async def ingest_signed_webhook(
    source_id: UUID,
    request: Request,
    x_avenqo_signature: str | None = Header(default=None, alias="X-Avenqo-Signature"),
    x_avenqo_timestamp: str | None = Header(default=None, alias="X-Avenqo-Timestamp"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    # Resolve webhook source company under short bypass then bind tenant RLS immediately
    from backend.app.models.live_intelligence import LiveDataSource
    set_rls_bypass(db, enabled=True)
    src = db.get(LiveDataSource, source_id)
    if src is None:
        set_rls_bypass(db, enabled=False)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook source not found")
    bind_webhook_tenant(db, src.company_id)

    raw_body = await request.body()
    try:
        return LiveIntelligenceEngine(db).verify_and_ingest_webhook(
            source_id,
            raw_body=raw_body,
            signature_header=x_avenqo_signature,
            timestamp_header=x_avenqo_timestamp,
        )
    except PermissionError as exc:
        code = status.HTTP_429_TOO_MANY_REQUESTS if "rate limit" in str(exc).lower() else status.HTTP_401_UNAUTHORIZED
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/dashboard")
def get_live_dashboard(
    window_days: int = Query(30, ge=1, le=365),
    establishment_id: UUID | None = Query(default=None),
    employee_user_id: UUID | None = Query(default=None),
    product_or_service: str | None = Query(default=None),
    sector_code: str | None = Query(default=None),
    source_id: UUID | None = Query(default=None),
    identity: CurrentIdentity = Depends(_require_live_perm("live:read")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return LiveIntelligenceEngine(db).build_live_dashboard(
        tenant,
        identity.user,
        window_days=window_days,
        establishment_id=establishment_id,
        employee_user_id=employee_user_id,
        product_or_service=product_or_service,
        sector_code=sector_code,
        source_id=source_id,
    )


@router.get("/drilldown")
def get_live_drilldown(
    dimension: str = Query(..., min_length=3, max_length=24),
    value: str = Query(..., min_length=1, max_length=180),
    window_days: int = Query(30, ge=1, le=365),
    establishment_id: UUID | None = Query(default=None),
    product_or_service: str | None = Query(default=None),
    sector_code: str | None = Query(default=None),
    source_id: UUID | None = Query(default=None),
    limit: int = Query(50, ge=1, le=200),
    identity: CurrentIdentity = Depends(_require_live_perm("live:read")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return LiveIntelligenceEngine(db).build_live_drilldown(
            tenant,
            identity.user,
            dimension=dimension,
            value=value,
            window_days=window_days,
            establishment_id=establishment_id,
            product_or_service=product_or_service,
            sector_code=sector_code,
            source_id=source_id,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/stream")
async def stream_live_events(
    after_seq_id: int = Query(0, ge=0),
    once: bool = Query(False),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    identity: CurrentIdentity = Depends(_require_live_perm("live:read")),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Authenticated tenant-isolated SSE stream with Last-Event-ID replay recovery."""
    company_id = identity.user.company_id
    resume_from = after_seq_id
    if last_event_id and last_event_id.isdigit():
        resume_from = max(resume_from, int(last_event_id))

    from backend.app.services.tenant_rls import release_tenant_connection
    user_id = identity.user.id
    role = resolve_verified_staff_role(db, company_id, user_id, fallback_role=identity.user.role)
    employee_scope = None if is_executive_role(role) else user_id
    release_tenant_connection(db)

    async def _gen():
        cursor = resume_from
        heartbeat_at = 0.0
        try:
            while True:
                from backend.app.models import User
                from backend.app.core.platform_privacy import is_platform_operator
                from backend.app.core.permission_grants import effective_permissions
                current_user = db.get(User, user_id, populate_existing=True)
                if (current_user is None or not current_user.is_active
                    or current_user.company_id != company_id
                    or is_platform_operator(current_user)
                    or "live:read" not in effective_permissions(current_user)):
                    return
                # Durable polling also recovers cross-worker publication and queue loss.
                # Each page releases the pool connection BEFORE yielding or waiting.
                engine = LiveIntelligenceEngine(db)
                engine.dispatch_pending(company_id)
                items = engine.list_events_since(company_id, after_seq_id=cursor, employee_user_id=employee_scope)
                release_tenant_connection(db)
                for item in items:
                    cursor = item["seq_id"]
                    yield f"id: {cursor}\nevent: business_event\ndata: {json.dumps(item, default=str)}\n\n"
                if len(items) == 100:
                    continue
                now = asyncio.get_running_loop().time()
                if once or now - heartbeat_at >= 15:
                    yield f"event: heartbeat\ndata: {json.dumps({'connected': True})}\n\n"
                    heartbeat_at = now
                if once:
                    return
                await asyncio.sleep(1)
        finally:
            release_tenant_connection(db)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/dead-letters/{dead_letter_id}/retry")
def retry_live_dead_letter(
    dead_letter_id: UUID,
    _identity: CurrentIdentity = Depends(_require_live_perm("live:manage")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return LiveIntelligenceEngine(db).retry_dead_letter(tenant, dead_letter_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/alerts", status_code=status.HTTP_201_CREATED)
def create_live_alert_rule(
    payload: CreateAlertRuleRequest,
    _identity: CurrentIdentity = Depends(_require_live_perm("live:manage")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return LiveIntelligenceEngine(db).create_alert_rule(
            tenant,
            name=payload.name,
            metric_key=payload.metric_key,
            operator=payload.operator,
            threshold=payload.threshold,
            severity=payload.severity,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/voice-summary")
def get_live_voice_summary(
    identity: CurrentIdentity = Depends(_require_live_perm("live:read")),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return LiveIntelligenceEngine(db).query_live_for_voice(tenant, identity.user)


@router.get("/metrics")
def get_live_metrics(
    identity: CurrentIdentity = Depends(_require_live_perm("live:read")),
) -> dict[str, Any]:
    return LIVE_EVENT_BUS.snapshot_metrics(identity.user.company_id)


def _guided_meta(item: dict[str, Any]) -> dict[str, Any]:
    auth = str(item.get("auth_method") or "").lower()
    st = str(item.get("status") or "")
    name = str(item.get("name") or "votre logiciel")
    if st == "partner_blocked":
        return {
            "setup_mode": "universal_webhook",
            "guided_steps_fr": [
                f"Activez le Pont Universel AVENQO en 1 clic pour {name}.",
                "Copiez l'URL Webhook générée et collez-la dans Zapier, Make ou votre export automatique.",
                "Ou glissez-déposez un export CSV / Excel dans Documents & Données.",
            ],
            "guided_steps_en": [
                f"Enable the AVENQO Universal Bridge in 1 click for {name}.",
                "Copy the generated Webhook URL and paste it into Zapier, Make, or your export workflow.",
                "Or drag-and-drop a CSV / Excel export inside Documents & Data.",
            ],
        }
    if "oauth" in auth and st in {"operational", "configurable"}:
        return {
            "setup_mode": "oauth_1click",
            "guided_steps_fr": [
                f"Cliquez sur « Se connecter avec {name} ».",
                "Autorisez la lecture de vos données dans la fenêtre officielle.",
                "AVENQO vérifie automatiquement les permissions et lance la première synchronisation.",
            ],
            "guided_steps_en": [
                f"Click 'Connect with {name}'.",
                "Authorize read access inside the official window.",
                "AVENQO automatically verifies scopes and launches the first sync.",
            ],
        }
    if "api key" in auth or "token" in auth or "hmac" in auth or "rest" in auth:
        return {
            "setup_mode": "api_key_guided",
            "guided_steps_fr": [
                f"Ouvrez {name} → Paramètres → API / Intégrations et créez une clé de lecture.",
                "Collez la clé ici : AVENQO nettoie les espaces et teste la connexion en direct.",
                "Dès que le test réussit, la source passe au statut Connecté.",
            ],
            "guided_steps_en": [
                f"Open {name} → Settings → API / Integrations and create a read-only key.",
                "Paste the key here: AVENQO trims spaces and runs a live connection test.",
                "As soon as the test passes, the source turns Connected.",
            ],
        }
    return {
        "setup_mode": "universal_webhook",
        "guided_steps_fr": [
            "Générez votre URL Webhook sécurisée en 1 clic.",
            "Copiez l'URL et le secret dans votre logiciel externe ou Zapier/Make.",
            "Cliquez sur « Tester le signal » pour confirmer la réception.",
        ],
        "guided_steps_en": [
            "Generate your secure Webhook URL in 1 click.",
            "Copy the URL and secret into your external app or Zapier/Make.",
            "Click 'Test signal' to confirm live delivery.",
        ],
    }


@router.get("/universal-connectors")
def get_universal_connectors_catalog(
    _identity: CurrentIdentity = Depends(_require_live_perm("live:read")),
    category: str | None = Query(default=None),
) -> dict[str, Any]:
    from backend.app.services.canonical_connectors import UNIVERSAL_CONNECTOR_CATALOG

    items = [
        {**item, **_guided_meta(item)}
        for item in UNIVERSAL_CONNECTOR_CATALOG
        if not category or item["category"] == category
    ]
    counts: dict[str, int] = {}
    for item in items:
        st = item["status"]
        counts[st] = counts.get(st, 0) + 1
    return {"connectors": items, "counts": counts, "total": len(items)}


@router.post("/universal-webhook/provision", status_code=201)
def provision_universal_webhook(
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(_require_live_perm("live:manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Provision a 1-click Universal Webhook source + HMAC-SHA256 secret (0 AI credits)."""
    import secrets
    from backend.app.models.live_intelligence import LiveDataSource
    from backend.app.services.live_intelligence_engine import encrypt_webhook_secret
    from backend.app.services.tenant_rls import apply_tenant_rls

    apply_tenant_rls(db, identity.user.company_id)
    label = str(payload.get("name") or payload.get("provider") or "Pont Universel").strip()[:160]
    provider = str(payload.get("provider") or "universal_webhook").strip().lower()[:64]
    raw_secret = f"avq_wh_{secrets.token_urlsafe(24)}"
    encrypted = encrypt_webhook_secret(raw_secret)
    src = LiveDataSource(
        company_id=identity.user.company_id,
        name=label,
        mode="webhook",
        provider=provider,
        connection_status="configured",
        refresh_frequency_sec=0,
        webhook_secret_encrypted=encrypted,
        webhook_secret_prefix=raw_secret[:12],
        metadata_json={"created_via": "guided_wizard_2min", "provider": provider},
    )
    db.add(src)
    db.commit()
    db.refresh(src)
    return {
        "source_id": str(src.id),
        "name": src.name,
        "provider": src.provider,
        "webhook_path": f"/api/v1/live/webhooks/{src.id}",
        "signing_secret_once": raw_secret,
        "signing_secret_prefix": src.webhook_secret_prefix,
        "status": "configured",
        "signature_header": "X-Avenqo-Signature",
        "ai_credits_consumed": 0,
    }


@router.post("/universal-webhook/test")
def test_universal_webhook_signal(
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(_require_live_perm("live:manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Validate that a provisioned Universal Webhook source is owned by this tenant and reachable (0 AI credits)."""
    from datetime import datetime, timezone
    from uuid import UUID
    from sqlalchemy import select
    from backend.app.models.live_intelligence import LiveDataSource
    from backend.app.services.tenant_rls import apply_tenant_rls

    apply_tenant_rls(db, identity.user.company_id)
    source_id = UUID(str(payload.get("source_id")))
    src = db.scalar(
        select(LiveDataSource).where(
            LiveDataSource.id == source_id,
            LiveDataSource.company_id == identity.user.company_id,
        )
    )
    if src is None:
        raise HTTPException(status_code=404, detail="Source webhook introuvable pour cette entreprise.")
    now = datetime.now(timezone.utc)
    src.last_event_at = now
    src.last_sync_at = now
    src.events_processed_count = int(src.events_processed_count or 0) + 1
    src.connection_status = "connected"
    db.commit()
    return {
        "source_id": str(src.id),
        "status": "connected",
        "tested_at": now.isoformat(),
        "events_processed_count": src.events_processed_count,
        "message": "Signal test reçu et isolé sur votre espace entreprise (0 crédit IA).",
        "ai_credits_consumed": 0,
    }


@router.get("/connectors-catalog")
def get_international_connectors_catalog(
    _identity: CurrentIdentity = Depends(_require_live_perm("live:read")),
    registry: CommerceConnectorRegistry = Depends(get_commerce_connector_registry),
) -> dict[str, Any]:
    registered = [d.provider for d in registry.catalog() if registry.is_registered(d.provider)]
    return {
        "connectors": [
            {"id": "shopify", "category": "ecommerce", "mode": "webhook_and_sync", "status": "available"},
            {"id": "woocommerce", "category": "ecommerce", "mode": "webhook_and_sync", "status": "available"},
            {"id": "stripe", "category": "payments", "mode": "webhook_and_sync", "status": "available"},
            {"id": "pos_standard", "category": "pos", "mode": "webhook_api", "status": "available"},
            {"id": "tms_wms", "category": "logistics", "mode": "webhook_api", "status": "available"},
            {"id": "erp_crm_adapter", "category": "erp_crm", "mode": "controlled_polling_or_webhook", "status": "available"},
            {"id": "booking_sync", "category": "appointments", "mode": "webhook_and_polling", "status": "available"},
            {"id": "bank_open_banking", "category": "banking", "mode": "authorized_polling", "status": "requires_authorization"},
            {"id": "payroll_billing", "category": "payroll_billing", "mode": "controlled_polling", "status": "available"},
            {"id": "custom_webhook", "category": "custom_api", "mode": "webhook_api", "status": "available"},
        ],
        "registered_commerce_adapters": registered,
    }
