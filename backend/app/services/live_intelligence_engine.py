"""AVENQO Global Real-Time Business Intelligence Engine.

Provides multi-sector real-time event ingestion with transactional outbox,
idempotency & deduplication, out-of-order tracking, immutable cancel/correct/reconcile
revisions, HMAC-SHA256 webhook verification with replay protection & rate limiting,
strict Accounting & Tax accrual separation (never auto-confirming cash without
settlement proof), SSE real-time stream snapshots, and Voice Master live queries.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import math
import hashlib
import hmac
import json
import os
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import desc, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.permissions import is_executive_role, resolve_verified_staff_role
from backend.app.models.accounting import AccountingTransaction
from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.commerce_connection import CommerceConnection
from backend.app.models.company import Company
from backend.app.models.dataset import Dataset
from backend.app.models.live_intelligence import (
    LiveAlertRule,
    LiveBusinessEvent,
    LiveDataSource,
    LiveEventDeadLetter,
    LiveEventOutbox,
    LiveIndustryProfile,
)
from backend.app.models.tax_intelligence import TaxEstablishment
from backend.app.models.user import User
from backend.app.services.industry_intelligence_catalog import (
    INDUSTRY_SECTOR_MAP,
    INDUSTRY_SECTORS,
    resolve_sector_from_text,
    serialize_sector,
)
from backend.app.services.live_event_bus import LIVE_EVENT_BUS
from backend.app.services.tax_intelligence_engine import TaxIntelligenceEngine
from shared.ai_engine.contracts import TenantContext

SUPPORTED_EVENT_TYPES: frozenset[str] = frozenset({
    "SaleCreated",
    "PaymentAuthorized",
    "PaymentReceived",
    "PaymentSettled",
    "PaymentRefunded",
    "DeliveryCompleted",
    "ShipmentDispatched",
    "AppointmentBooked",
    "AppointmentCompleted",
    "InventoryUpdated",
    "EmployeeShiftCompleted",
    "InvoiceCreated",
    "ExpenseRecorded",
    "SubscriptionRenewed",
    "CustomBusinessEvent",
    "EventCancelled",
    "EventCorrected",
    "EventReconciled",
})

SUPPORTED_SOURCE_MODES: frozenset[str] = frozenset({
    "file_import",
    "connector_sync",
    "direct_entry",
    "webhook_api",
})

_DEFAULT_REPLAY_WINDOW_SEC = 300
_WEBHOOK_BUCKET: dict[str, list[float]] = defaultdict(list)

def _get_live_fernet() -> Fernet:
    import base64
    from backend.app.config.settings import get_settings
    raw = os.getenv("LIVE_WEBHOOK_SECRET_KEY") or get_settings().auth_jwt_secret
    if not raw or len(raw.strip()) < 32 or raw in {"avenqo-sandbox-live-key", "change-me-in-production", "development-only-change-this-jwt-secret"}:
        raise ValueError("A configured secret of at least 32 characters is required for Live webhooks")
    key_bytes = base64.urlsafe_b64encode(hashlib.sha256(raw.encode("utf-8")).digest())
    return Fernet(key_bytes)


def encrypt_webhook_secret(secret: str) -> str:
    return _get_live_fernet().encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_webhook_secret(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _get_live_fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return None


def _utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _is_historical_live_row(row: LiveBusinessEvent) -> bool:
    """Imported snapshots belong to historical mode, never to the live event feed."""
    if (row.source_mode or "") == "file_import":
        return True
    provenance = str(row.provenance or "").lower()
    return "historical_import" in provenance or provenance.startswith("dataset:")


def _is_demo_live_row(row: LiveBusinessEvent) -> bool:
    """Synthetic demo ops never feed real KPIs or accounting."""
    provenance = str(row.provenance or "").lower()
    if "live_demo" in provenance or "demo_simulation" in provenance:
        return True
    payload = row.payload_json if isinstance(row.payload_json, dict) else {}
    return bool(payload.get("is_demo") or payload.get("demo_mode"))


MODULE_DEEP_LINKS: dict[str, str] = {
    "retail": "/retail",
    "crm": "/crm",
    "accounting": "/accounting?mode=live",
    "marketing": "/marketing",
    "voice": "/voice",
    "hr": "/hr",
    "ocr": "/ocr",
    "legal": "/legal",
    "chatbots": "/chatbots",
    "workflow": "/automations",
    "trading": "/trading",
    "connections": "/connections",
    "settings_live": "/settings/live",
}


def _freshness_state(last_event_at: datetime | None, last_sync_at: datetime | None, *, mode: str) -> dict[str, Any]:
    """Never label an idle source without recent real events as Live."""
    now = datetime.now(timezone.utc)
    ref = last_event_at or last_sync_at
    if last_event_at is None:
        return {
            "status": "idle" if mode != "webhook_api" else "waiting_events",
            "is_live": False,
            "freshness_label_fr": "En attente d'opérations réelles (non Live)",
            "freshness_label_en": "Waiting for real events (not Live)",
            "seconds_since_last": None,
        }
    age_sec = max(0.0, (now - _utc(ref)).total_seconds())
    if age_sec <= 300:
        return {
            "status": "connected",
            "is_live": True,
            "freshness_label_fr": "Données fraîches (Temps réel)",
            "freshness_label_en": "Fresh data (Real-time)",
            "seconds_since_last": round(age_sec, 1),
        }
    if age_sec <= 3600:
        return {
            "status": "delayed",
            "is_live": False,
            "freshness_label_fr": "Actualisation retardée (>5 min)",
            "freshness_label_en": "Delayed (>5 min)",
            "seconds_since_last": round(age_sec, 1),
        }
    return {
        "status": "stale",
        "is_live": False,
        "freshness_label_fr": "Données périmées (>1 h)",
        "freshness_label_en": "Stale data (>1h)",
        "seconds_since_last": round(age_sec, 1),
    }


class LiveIntelligenceEngine:
    """Tenant-isolated real-time operational, commercial, accounting, and financial BI engine."""

    def __init__(self, db: Session) -> None:
        self._db = db

    # ------------------------------------------------------------------
    # 1. Industry Intelligence Engine (Multi-Sector Catalog)
    # ------------------------------------------------------------------
    def list_sector_catalog(self) -> list[dict[str, Any]]:
        return [serialize_sector(s) for s in INDUSTRY_SECTORS]

    def get_company_sectors(self, company_id: UUID) -> list[dict[str, Any]]:
        rows = list(
            self._db.scalars(
                select(LiveIndustryProfile)
                .where(
                    LiveIndustryProfile.company_id == company_id,
                    LiveIndustryProfile.is_active.is_(True),
                )
                .order_by(desc(LiveIndustryProfile.is_primary), LiveIndustryProfile.sector_code)
            ).all()
        )
        if not rows:
            from backend.app.services.company_sector_profile import primary_engine_sector

            company = self._db.get(Company, company_id)
            inferred = INDUSTRY_SECTOR_MAP[primary_engine_sector(self._db, company)]
            base = serialize_sector(inferred)
            base["is_primary"] = True
            base["custom_name"] = getattr(company, "industry", None) if inferred.sector_code == "custom" else None
            return [base]

        out: list[dict[str, Any]] = []
        for row in rows:
            sec = INDUSTRY_SECTOR_MAP.get(row.sector_code, INDUSTRY_SECTOR_MAP["custom"])
            item = serialize_sector(sec)
            item["id"] = str(row.id)
            item["sector_code"] = row.sector_code
            item["custom_name"] = row.custom_name
            item["industry_code"] = row.industry_code
            item["is_primary"] = row.is_primary
            if row.kpi_config_json:
                item["kpi_definitions"] = row.kpi_config_json
            if row.workflow_config_json:
                item["workflow_templates"] = row.workflow_config_json
            if row.operational_form_schema_json:
                item["operational_fields"] = row.operational_form_schema_json.get("fields", item["operational_fields"])
            out.append(item)
        return out

    def set_company_sectors(
        self,
        tenant: TenantContext,
        actor_user_id: UUID,
        sectors: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not sectors:
            raise ValueError("At least one sector is required")
        existing = list(
            self._db.scalars(
                select(LiveIndustryProfile).where(LiveIndustryProfile.company_id == tenant.company_id)
            ).all()
        )
        by_code = {r.sector_code: r for r in existing}
        for row in existing:
            row.is_active = False
            row.is_primary = False

        any_primary = any(bool(s.get("is_primary")) for s in sectors)
        for idx, item in enumerate(sectors):
            raw_code = str(item.get("sector_code") or "").strip().lower()
            sec = INDUSTRY_SECTOR_MAP.get(raw_code) or resolve_sector_from_text(item.get("custom_name") or raw_code)
            code = raw_code if raw_code in INDUSTRY_SECTOR_MAP else sec.sector_code
            is_prim = bool(item.get("is_primary")) if any_primary else (idx == 0)
            row = by_code.get(code)
            if row is None:
                row = LiveIndustryProfile(
                    company_id=tenant.company_id,
                    sector_code=code,
                )
                self._db.add(row)
            row.custom_name = str(item.get("custom_name") or "").strip() or None
            row.is_primary = is_prim
            row.is_active = True
            if isinstance(item.get("kpi_config"), list):
                row.kpi_config_json = item["kpi_config"]
            if isinstance(item.get("workflow_config"), list):
                row.workflow_config_json = item["workflow_config"]
            if isinstance(item.get("operational_fields"), list):
                row.operational_form_schema_json = {"fields": item["operational_fields"]}

        self._db.add(
            AuditLogEntry(
                actor_user_id=actor_user_id,
                action="live.sectors_updated",
                target_type="company",
                target_id=str(tenant.company_id),
                company_id=tenant.company_id,
                safe_metadata={"sector_count": len(sectors)},
            )
        )
        self._db.flush()
        from backend.app.services.company_sector_profile import sync_from_engine_rows

        sync_from_engine_rows(self._db, tenant.company_id, source="live_settings")
        self._db.commit()
        return self.get_company_sectors(tenant.company_id)

    # ------------------------------------------------------------------
    # 2. AVENQO Live Data Hub (Hybrid 4 Modes + Honest Freshness)
    # ------------------------------------------------------------------
    def list_sources(self, company_id: UUID) -> list[dict[str, Any]]:
        sources = list(
            self._db.scalars(
                select(LiveDataSource)
                .where(LiveDataSource.company_id == company_id)
                .order_by(desc(LiveDataSource.created_at))
            ).all()
        )
        out: list[dict[str, Any]] = []
        for s in sources:
            fresh = _freshness_state(s.last_event_at, s.last_sync_at, mode=s.mode)
            eff_status = "error" if (s.error_count or 0) > 0 and s.last_error else fresh["status"]
            out.append({
                "id": str(s.id),
                "name": s.name,
                "mode": s.mode,
                "provider": s.provider,
                "establishment_id": str(s.establishment_id) if s.establishment_id else None,
                "connection_status": eff_status,
                "is_live": fresh["is_live"],
                "freshness_label_fr": fresh["freshness_label_fr"],
                "freshness_label_en": fresh["freshness_label_en"],
                "refresh_frequency_sec": s.refresh_frequency_sec,
                "last_sync_at": s.last_sync_at.isoformat() if s.last_sync_at else None,
                "last_event_at": s.last_event_at.isoformat() if s.last_event_at else None,
                "events_processed_count": s.events_processed_count,
                "error_count": s.error_count,
                "last_error": s.last_error,
                "webhook_secret_prefix": s.webhook_secret_prefix,
                "webhook_endpoint": f"/api/v1/live/webhooks/{s.id}" if s.mode == "webhook_api" else None,
            })

        # Surface hybrid legacy datasets & commerce connectors honestly (never labeled Live without live events)
        datasets = list(
            self._db.scalars(
                select(Dataset).where(Dataset.company_id == company_id).order_by(desc(Dataset.uploaded_at)).limit(10)
            ).all()
        )
        for ds in datasets:
            out.append({
                "id": f"dataset:{ds.id}",
                "name": ds.name,
                "mode": "file_import",
                "provider": "dataset_import",
                "establishment_id": None,
                "connection_status": "historical_import",
                "is_live": False,
                "freshness_label_fr": "Importation historique statique (non Live)",
                "freshness_label_en": "Static historical import (not Live)",
                "refresh_frequency_sec": 0,
                "last_sync_at": ds.uploaded_at.isoformat() if ds.uploaded_at else None,
                "last_event_at": None,
                "events_processed_count": int(ds.rows_count or 0),
                "error_count": 0,
                "last_error": None,
                "webhook_secret_prefix": None,
                "webhook_endpoint": None,
            })

        conns = list(
            self._db.scalars(
                select(CommerceConnection).where(CommerceConnection.company_id == company_id)
            ).all()
        )
        for c in conns:
            synced_at = c.last_successful_sync or c.sync_completed_at
            event_at = self._db.scalar(select(func.max(LiveBusinessEvent.received_at)).where(
                LiveBusinessEvent.company_id == company_id,
                LiveBusinessEvent.provenance == f"connector:{c.provider}:{c.id}",
            ))
            fresh = _freshness_state(event_at, synced_at, mode="connector_sync")
            out.append({
                "id": f"connector:{c.id}",
                "name": f"{str(c.provider).title()} ({c.external_account_id})",
                "mode": "connector_sync",
                "provider": str(c.provider),
                "establishment_id": None,
                "connection_status": "disconnected" if str(c.status).lower() == "disconnected" else fresh["status"],
                "is_live": fresh["is_live"],
                "freshness_label_fr": fresh["freshness_label_fr"],
                "freshness_label_en": fresh["freshness_label_en"],
                "refresh_frequency_sec": 300,
                "last_sync_at": synced_at.isoformat() if synced_at else None,
                "last_event_at": event_at.isoformat() if event_at else None,
                "events_processed_count": int(c.records_processed or 0),
                "error_count": int(c.records_failed or 0),
                "last_error": c.sync_error_message,
                "webhook_secret_prefix": None,
                "webhook_endpoint": None,
            })
        return out

    def create_source(
        self,
        tenant: TenantContext,
        actor_user_id: UUID,
        *,
        name: str,
        mode: str,
        provider: str = "avenqo_direct",
        establishment_id: UUID | None = None,
        refresh_frequency_sec: int = 0,
    ) -> dict[str, Any]:
        norm_mode = mode.strip().lower()
        if norm_mode not in SUPPORTED_SOURCE_MODES:
            raise ValueError(f"Unsupported source mode: {mode}")
        plain_secret: str | None = None
        enc_secret: str | None = None
        prefix: str | None = None
        if norm_mode == "webhook_api":
            import secrets
            plain_secret = "whsec_" + secrets.token_urlsafe(32)
            enc_secret = encrypt_webhook_secret(plain_secret)
            prefix = plain_secret[:12]

        src = LiveDataSource(
            company_id=tenant.company_id,
            name=name.strip()[:180],
            mode=norm_mode,
            provider=provider.strip()[:64] or "avenqo_direct",
            establishment_id=establishment_id,
            connection_status="waiting_events" if norm_mode == "webhook_api" else "configured",
            refresh_frequency_sec=max(0, int(refresh_frequency_sec)),
            webhook_secret_encrypted=enc_secret,
            webhook_secret_prefix=prefix,
        )
        self._db.add(src)
        self._db.flush()
        self._db.add(
            AuditLogEntry(
                actor_user_id=actor_user_id,
                action="live.source_created",
                target_type="live_data_source",
                target_id=str(src.id),
                company_id=tenant.company_id,
                safe_metadata={"mode": norm_mode, "provider": src.provider},
            )
        )
        self._db.commit()
        self._db.refresh(src)
        return {
            "id": str(src.id),
            "name": src.name,
            "mode": src.mode,
            "provider": src.provider,
            "connection_status": src.connection_status,
            "webhook_secret": plain_secret,
            "webhook_secret_prefix": src.webhook_secret_prefix,
            "webhook_endpoint": f"/api/v1/live/webhooks/{src.id}" if norm_mode == "webhook_api" else None,
        }

    def rotate_source_secret(self, tenant: TenantContext, actor_user_id: UUID, source_id: UUID) -> dict[str, Any]:
        src = self._db.scalar(
            select(LiveDataSource).where(LiveDataSource.id == source_id, LiveDataSource.company_id == tenant.company_id)
        )
        if src is None:
            raise KeyError("Live source not found")
        import secrets
        plain_secret = "whsec_" + secrets.token_urlsafe(32)
        src.webhook_secret_encrypted = encrypt_webhook_secret(plain_secret)
        src.webhook_secret_prefix = plain_secret[:12]
        self._db.add(
            AuditLogEntry(
                actor_user_id=actor_user_id,
                action="live.webhook_secret_rotated",
                target_type="live_data_source",
                target_id=str(src.id),
                company_id=tenant.company_id,
                safe_metadata={"prefix": src.webhook_secret_prefix},
            )
        )
        self._db.commit()
        return {"id": str(src.id), "webhook_secret": plain_secret, "webhook_secret_prefix": src.webhook_secret_prefix}

    # ------------------------------------------------------------------
    # 3. Universal Event Engine + Outbox + Idempotency + Accounting Bridge
    # ------------------------------------------------------------------
    def _lock_tenant_events(self, company_id: UUID) -> None:
        # Transaction lock serializes allocation AND commit order across workers.
        if self._db.get_bind().dialect.name == "postgresql":
            lock_id = int.from_bytes(hashlib.sha256(f"live:{company_id}".encode()).digest()[:8], "big", signed=True)
            self._db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_id})

    def _next_seq_id(self, company_id: UUID) -> int:
        self._lock_tenant_events(company_id)
        cur_max = self._db.scalar(
            select(func.max(LiveBusinessEvent.seq_id)).where(LiveBusinessEvent.company_id == company_id)
        )
        return int(cur_max or 0) + 1

    @staticmethod
    def _wave_kind(event_type: str, status: str) -> str:
        st = (status or "").lower()
        if st in {"failed", "error", "cancelled", "rejected"} or event_type == "EventCancelled":
            return "error"
        if st in {"warning", "delayed", "pending_review", "attention"} or event_type in {"PaymentRefunded", "InventoryUpdated"}:
            return "warning"
        if event_type in {"PaymentReceived", "PaymentSettled", "PaymentAuthorized"}:
            return "payment"
        if event_type in {"DeliveryCompleted", "ShipmentDispatched"}:
            return "delivery"
        return "sale"

    @staticmethod
    def _extract_optional_geo(payload: Any) -> dict[str, Any] | None:
        if not isinstance(payload, dict):
            return None
        country = payload.get("country")
        region = payload.get("region")
        city = payload.get("city")
        lat = payload.get("latitude")
        lng = payload.get("longitude")
        loc_kind = payload.get("location_kind")
        allowed_kinds = {"establishment", "delivery", "shipment", "customer_authorized", "other"}
        geo: dict[str, Any] = {}
        if isinstance(country, str) and country.strip():
            geo["country"] = country.strip()[:80]
        if isinstance(region, str) and region.strip():
            geo["region"] = region.strip()[:120]
        if isinstance(city, str) and city.strip():
            geo["city"] = city.strip()[:120]
        if lat is not None and lng is not None:
            try:
                lat_f, lng_f = float(lat), float(lng)
                if math.isfinite(lat_f) and math.isfinite(lng_f) and -90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0:
                    geo["latitude"] = lat_f
                    geo["longitude"] = lng_f
            except (TypeError, ValueError):
                pass
        if isinstance(loc_kind, str) and loc_kind in allowed_kinds:
            geo["location_kind"] = loc_kind
        if "latitude" in geo and "longitude" in geo:
            from backend.app.services.geo_resolver import resolve_coordinates

            resolved = resolve_coordinates(geo["latitude"], geo["longitude"])
            if resolved is not None:
                geo.setdefault("country", resolved.country)
                geo.setdefault("region", resolved.region)
                geo.setdefault("city", resolved.city)
                geo["timezone"] = resolved.timezone
                geo["country_code"] = resolved.country_code
        elif geo.get("city") or geo.get("country"):
            from backend.app.services.geo_resolver import resolve_place

            resolved = resolve_place(geo.get("city"), geo.get("region"), geo.get("country"))
            if resolved is not None:
                geo["latitude"] = resolved.latitude
                geo["longitude"] = resolved.longitude
                geo["timezone"] = resolved.timezone
                geo["country_code"] = resolved.country_code
        return geo or None

    def _serialize_event(self, ev: LiveBusinessEvent) -> dict[str, Any]:
        payload = ev.payload_json if isinstance(ev.payload_json, dict) else {}
        doc_ref = payload.get("document_ref")
        return {
            "id": str(ev.id),
            "seq_id": ev.seq_id,
            "company_id": str(ev.company_id),
            "source_id": str(ev.source_id) if ev.source_id else None,
            "event_type": ev.event_type,
            "wave_kind": self._wave_kind(ev.event_type, ev.status),
            "sector_code": ev.sector_code,
            "source_mode": ev.source_mode,
            "external_id": ev.external_id,
            "idempotency_key": ev.idempotency_key,
            "employee_user_id": str(ev.employee_user_id) if ev.employee_user_id else None,
            "establishment_id": str(ev.establishment_id) if ev.establishment_id else None,
            "product_or_service": ev.product_or_service,
            "occurred_at": ev.occurred_at.isoformat(),
            "received_at": ev.received_at.isoformat() if ev.received_at else None,
            "amount": ev.amount,
            "currency": ev.currency,
            "status": ev.status,
            "version": ev.version,
            "parent_event_id": str(ev.parent_event_id) if ev.parent_event_id else None,
            "out_of_order": ev.out_of_order,
            "provenance": ev.provenance,
            "geo": self._extract_optional_geo(payload),
            "document_ref": str(doc_ref)[:160] if isinstance(doc_ref, str) and doc_ref.strip() else None,
            "schema_version": "2.0",
            "validation_info": ev.validation_info_json,
            "payload": ev.payload_json,
            "accounting_transaction_id": str(ev.accounting_transaction_id) if ev.accounting_transaction_id else None,
        }

    def _create_accounting_proposal_for_event(
        self,
        ev: LiveBusinessEvent,
    ) -> UUID | None:
        """Strictly distinguish sales/deliveries/authorizations/receipts vs confirmed settlement."""
        if ev.amount is None or float(ev.amount) <= 0.0:
            return None
        etype = ev.event_type
        if etype in {
            "SaleCreated",
            "DeliveryCompleted",
            "AppointmentCompleted",
            "InvoiceCreated",
            "PaymentAuthorized",
            "PaymentReceived",
            "SubscriptionRenewed",
        }:
            tx_type = "income"
            confirmed = False  # NEVER auto-confirm cash or AR ledger entries before settlement/review
            paid_proof = False
            acct_status = "proposed"
            verif_status = "to_verify"
            cat = "sales"
        elif etype == "PaymentSettled":
            tx_type = "income"
            # An event name (or HMAC from a customer source) is not bank evidence.
            # Confirmation remains in the authorized accounting review workflow.
            confirmed = False
            paid_proof = False
            acct_status = "proposed"
            verif_status = "to_verify"
            cat = "settlement"
        elif etype == "PaymentRefunded":
            tx_type = "expense"
            confirmed = False
            paid_proof = False
            acct_status = "proposed"
            verif_status = "to_verify"
            cat = "refund"
        elif etype == "ExpenseRecorded":
            tx_type = "expense"
            confirmed = False
            paid_proof = False
            acct_status = "proposed"
            verif_status = "to_verify"
            cat = "operations"
        else:
            return None

        tx = AccountingTransaction(
            company_id=ev.company_id,
            transaction_date=ev.occurred_at,
            transaction_type=tx_type,
            entry_kind=f"live_{etype.lower()}",
            category=cat,
            description=f"{etype} · {ev.product_or_service or ev.sector_code}"[:240],
            amount=float(ev.amount),
            subtotal_amount=float(ev.amount),
            currency=ev.currency,
            status="reconciled" if paid_proof else "proposed",
            is_confirmed=confirmed,
            tax_amount=float((ev.payload_json or {}).get("tax_amount") or 0.0),
            reference_id=ev.external_id or str(ev.id),
            source_module="live_event_engine",
            external_id=ev.external_id,
            idempotency_key=f"live:{ev.company_id}:{ev.idempotency_key}",
            verification_status=verif_status,
            accounting_status=acct_status,
            classification_rationale=f"Auto-staged from verified Live event {etype} ({ev.provenance})",
            extra_data={
                "live_event_id": str(ev.id),
                "live_event_type": etype,
                "payment_verified": paid_proof,
                "receivable_verified": False,
                "economic_date": ev.occurred_at.date().isoformat(),
                "sector_code": ev.sector_code,
            },
        )
        self._db.add(tx)
        self._db.flush()
        return tx.id

    def ingest_event(
        self,
        tenant: TenantContext,
        *,
        event_type: str,
        sector_code: str | None = None,
        source_id: UUID | None = None,
        source_mode: str = "direct_entry",
        external_id: str | None = None,
        idempotency_key: str | None = None,
        employee_user_id: UUID | None = None,
        establishment_id: UUID | None = None,
        product_or_service: str | None = None,
        occurred_at: datetime | None = None,
        amount: float | None = None,
        currency: str | None = None,
        provenance: str = "direct_entry",
        validation_info: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
        parent_event_id: UUID | None = None,
        simulate_outbox_failure: bool = False,
        create_accounting_proposal: bool = True,
    ) -> dict[str, Any]:
        t0 = perf_counter()
        norm_type = event_type.strip()
        if norm_type not in SUPPORTED_EVENT_TYPES:
            raise ValueError(f"Unsupported event_type: {event_type}")

        company = self._db.get(Company, tenant.company_id)
        if company is None:
            raise ValueError("Company not found")

        eff_sector = (sector_code or "").strip().lower()
        if not eff_sector or eff_sector not in INDUSTRY_SECTOR_MAP:
            sectors = self.get_company_sectors(tenant.company_id)
            eff_sector = sectors[0]["sector_code"] if sectors else "retail"

        ext_norm = str(external_id).strip()[:180] if external_id else None
        idem = (str(idempotency_key).strip()[:180] if idempotency_key else "")
        if not idem:
            if ext_norm and source_id:
                idem = f"ext:{source_id}:{ext_norm}"
            elif ext_norm:
                idem = f"ext:{norm_type}:{ext_norm}"
            else:
                idem = f"auto:{uuid4()}"

        self._lock_tenant_events(tenant.company_id)
        if amount is not None and (not math.isfinite(amount) or amount < 0):
            raise ValueError("Amount must be finite and nonnegative")
        for model, ref in ((LiveDataSource, source_id), (TaxEstablishment, establishment_id), (User, employee_user_id)):
            if ref is not None:
                related = self._db.get(model, ref)
                if related is None or related.company_id != tenant.company_id:
                    raise ValueError("Referenced resource is outside the tenant")
        # Deduplication fast path
        dup = self._db.scalar(
            select(LiveBusinessEvent).where(
                LiveBusinessEvent.company_id == tenant.company_id,
                LiveBusinessEvent.idempotency_key == idem,
            )
        )
        if dup is None and ext_norm and source_id is not None:
            dup = self._db.scalar(
                select(LiveBusinessEvent).where(
                    LiveBusinessEvent.company_id == tenant.company_id,
                    LiveBusinessEvent.source_id == source_id,
                    LiveBusinessEvent.external_id == ext_norm,
                )
            )
        if dup is not None:
            if tenant.user_id is not None and dup.employee_user_id != tenant.user_id:
                actor = self._db.get(User, tenant.user_id)
                if actor is None or not is_executive_role(resolve_verified_staff_role(
                    self._db, tenant.company_id, tenant.user_id, fallback_role=actor.role,
                )):
                    raise PermissionError("Idempotency key belongs to another operational scope")
            LIVE_EVENT_BUS.record_duplicate(tenant.company_id)
            return {"duplicate": True, "event": self._serialize_event(dup)}

        occ_utc = _utc(occurred_at)
        latest_occ = self._db.scalar(
            select(func.max(LiveBusinessEvent.occurred_at)).where(LiveBusinessEvent.company_id == tenant.company_id)
        )
        is_ooo = bool(latest_occ is not None and occ_utc < _utc(latest_occ))

        eff_currency = (currency or getattr(company, "currency_code", None) or "CAD").upper()[:8]
        if eff_currency != (company.currency_code or "CAD").upper():
            raise ValueError("Event currency must match the company reporting currency; conversion is not configured")
        val_info = dict(validation_info or {})
        val_info.setdefault("validated_at", datetime.now(timezone.utc).isoformat())
        val_info["financial_effect"] = "staged_proposal_or_operational"

        ev = LiveBusinessEvent(
            seq_id=self._next_seq_id(tenant.company_id),
            company_id=tenant.company_id,
            source_id=source_id,
            event_type=norm_type,
            sector_code=eff_sector,
            source_mode=source_mode if source_mode in SUPPORTED_SOURCE_MODES else "direct_entry",
            external_id=ext_norm,
            idempotency_key=idem,
            employee_user_id=employee_user_id or tenant.user_id,
            establishment_id=establishment_id,
            product_or_service=(product_or_service.strip()[:180] if product_or_service else None),
            occurred_at=occ_utc,
            amount=float(amount) if amount is not None else None,
            currency=eff_currency,
            status="validated",
            version=1,
            parent_event_id=parent_event_id,
            out_of_order=is_ooo,
            provenance=provenance[:120],
            validation_info_json=val_info,
            payload_json=dict(payload or {}),
        )
        self._db.add(ev)
        try:
            self._db.flush()
        except IntegrityError:
            self._db.rollback()
            existing_race = self._db.scalar(
                select(LiveBusinessEvent).where(
                    LiveBusinessEvent.company_id == tenant.company_id,
                    LiveBusinessEvent.idempotency_key == idem,
                )
            )
            if existing_race is not None:
                LIVE_EVENT_BUS.record_duplicate(tenant.company_id)
                return {"duplicate": True, "event": self._serialize_event(existing_race)}
            raise

        # Demo / synthetic ops never stage accounting proposals or touch the ledger.
        is_demo_op = _is_demo_live_row(ev) or bool((payload or {}).get("is_demo"))
        if is_demo_op:
            create_accounting_proposal = False
            if "live_demo" not in (ev.provenance or "").lower():
                ev.provenance = f"{(ev.provenance or 'direct_entry')[:100]}|live_demo"
        # Stage accounting proposal / settlement (never double-counted thanks to idempotency guard above)
        acct_tx_id = self._create_accounting_proposal_for_event(ev) if create_accounting_proposal else None
        if acct_tx_id is not None:
            ev.accounting_transaction_id = acct_tx_id

        # Update source stats
        if source_id is not None:
            src_obj = self._db.get(LiveDataSource, source_id)
            if src_obj is not None and src_obj.company_id == tenant.company_id:
                src_obj.last_event_at = datetime.now(timezone.utc)
                src_obj.last_sync_at = datetime.now(timezone.utc)
                src_obj.connection_status = "connected"
                src_obj.events_processed_count = int(src_obj.events_processed_count or 0) + 1

        ser = self._serialize_event(ev)

        # Transactional Outbox entry written atomically in the exact same PostgreSQL commit
        outbox = LiveEventOutbox(
            company_id=tenant.company_id,
            event_id=ev.id,
            topic="live.dashboard",
            payload_json=ser,
            status="failed" if simulate_outbox_failure else "pending",
            attempts=1,
            last_error="Simulated outbox dispatch failure" if simulate_outbox_failure else None,
            dispatched_at=None,
        )
        self._db.add(outbox)
        if simulate_outbox_failure:
            self._db.add(
                LiveEventDeadLetter(
                    company_id=tenant.company_id,
                    source_id=source_id,
                    event_id=ev.id,
                    error_code="outbox_dispatch_failed",
                    error_message="Simulated outbox dispatch failure",
                    raw_payload_json=ser,
                    status="failed",
                    retry_count=1,
                )
            )

        self._db.commit()
        # A committed operation may change accounting proposals, ledgers and dashboard KPIs:
        # drop this tenant's cached views so the next read reflects the real state immediately.
        from backend.app.core.cache import tenant_cache

        tenant_cache.invalidate_tenant(tenant.company_id)
        latency_ms = (perf_counter() - t0) * 1000.0
        if not simulate_outbox_failure:
            self.dispatch_pending(tenant.company_id, latency_ms=latency_ms)
        return {"duplicate": False, "event": ser, "latency_ms": round(latency_ms, 2)}

    def dispatch_pending(self, company_id: UUID, *, latency_ms: float = 0.0) -> int:
        """Retry committed outbox work; crashes leave pending rows, never false receipts.

        SSE also reads the durable event log, so process-local bus loss is recoverable.
        Called on ingestion and stream catch-up, including after a server restart.
        """
        rows = list(self._db.scalars(select(LiveEventOutbox).where(
            LiveEventOutbox.company_id == company_id,
            LiveEventOutbox.status == "pending",
        ).order_by(LiveEventOutbox.created_at).limit(100).with_for_update(skip_locked=True)).all())
        delivered = 0
        for row in rows:
            row.attempts = int(row.attempts or 0) + 1
            try:
                LIVE_EVENT_BUS.publish(company_id, row.payload_json, latency_ms=latency_ms)
            except Exception as exc:
                row.last_error = type(exc).__name__
            else:
                row.status = "dispatched"
                row.dispatched_at = datetime.now(timezone.utc)
                row.last_error = None
                delivered += 1
        self._db.commit()
        return delivered

    def revise_event(
        self,
        tenant: TenantContext,
        actor_user_id: UUID,
        event_id: UUID,
        *,
        action: str,  # "cancel" | "correct" | "reconcile"
        reason: str = "",
        corrected_amount: float | None = None,
        external_reference: str | None = None,
    ) -> dict[str, Any]:
        self._lock_tenant_events(tenant.company_id)
        orig = self._db.scalar(
            select(LiveBusinessEvent).where(
                LiveBusinessEvent.id == event_id,
                LiveBusinessEvent.company_id == tenant.company_id,
            )
        )
        if orig is None:
            raise KeyError("Event not found")
        if action not in {"cancel", "correct", "reconcile"}:
            raise ValueError(f"Unsupported event revision action: {action}")

        actor = self._db.get(User, actor_user_id)
        if actor is None or actor.company_id != tenant.company_id:
            raise PermissionError("Invalid actor")
        role = resolve_verified_staff_role(self._db, tenant.company_id, actor_user_id, fallback_role=actor.role)
        executive = is_executive_role(role)
        if not executive and orig.employee_user_id != actor_user_id:
            raise PermissionError("Event is outside your operational scope")
        if action == "reconcile" and not executive:
            raise PermissionError("Reconciliation requires an executive role")
        if orig.event_type.startswith("Event") or orig.status == "cancelled":
            raise ValueError("Revise an active business event, not a revision record")
        tx = self._db.get(AccountingTransaction, orig.accounting_transaction_id) if orig.accounting_transaction_id else None
        if tx is not None and (tx.company_id != tenant.company_id or tx.is_confirmed):
            raise ValueError("Confirmed accounting records require the accounting reversal workflow")
        previous_amount = orig.amount
        if action == "correct":
            if corrected_amount is None or not math.isfinite(corrected_amount) or corrected_amount < 0:
                raise ValueError("A finite nonnegative corrected amount is required")
            orig.amount = corrected_amount
            orig.version += 1
            if tx is not None:
                tx.amount = corrected_amount
                tx.subtotal_amount = corrected_amount
        if action == "cancel" and tx is not None:
            tx.status = "rejected"
            tx.accounting_status = "rejected"
            tx.is_confirmed = False
        if action == "cancel":
            orig.status = "cancelled"
            new_type = "EventCancelled"
            amt = None
        elif action == "correct":
            orig.status = "corrected"
            new_type = "EventCorrected"
            amt = corrected_amount if corrected_amount is not None else orig.amount
        else:
            orig.status = "reconciled"
            new_type = "EventReconciled"
            amt = orig.amount

        rev = self.ingest_event(
            tenant,
            event_type=new_type,
            sector_code=orig.sector_code,
            source_id=orig.source_id,
            source_mode=orig.source_mode,
            idempotency_key=f"rev:{action}:{orig.id}:{uuid4()}",
            employee_user_id=actor_user_id,
            establishment_id=orig.establishment_id,
            product_or_service=orig.product_or_service,
            occurred_at=datetime.now(timezone.utc),
            amount=amt,
            currency=orig.currency,
            provenance=f"revision:{action}",
            validation_info={"reason": reason.strip(), "target_event_id": str(orig.id), "external_reference": external_reference, "previous_amount": previous_amount},
            payload={"parent_event_id": str(orig.id), "action": action, "reason": reason.strip()},
            parent_event_id=orig.id,
        )
        return {"original_status": orig.status, "revision_event": rev["event"]}

    def verify_and_ingest_webhook(
        self,
        source_id: UUID,
        *,
        raw_body: bytes,
        signature_header: str | None,
        timestamp_header: str | None,
    ) -> dict[str, Any]:
        src = self._db.scalar(select(LiveDataSource).where(LiveDataSource.id == source_id))
        if src is None:
            raise KeyError("Webhook source not found")

        # Per-source sliding 60s rate limiting
        now_ts = datetime.now(timezone.utc).timestamp()
        bucket = _WEBHOOK_BUCKET[str(source_id)]
        bucket[:] = [t for t in bucket if now_ts - t <= 60.0]
        if len(bucket) >= max(1, int(src.rate_limit_per_min or 240)):
            raise PermissionError("Webhook rate limit exceeded")
        bucket.append(now_ts)

        secret = decrypt_webhook_secret(src.webhook_secret_encrypted)
        if not secret or not signature_header:
            self._record_dead_letter(src, "invalid_signature", "Missing webhook signature or secret", raw_body)
            raise PermissionError("Invalid webhook signature")

        # Replay window protection (X-Avenqo-Timestamp must be within +-300s)
        if not timestamp_header:
            self._record_dead_letter(src, "missing_timestamp", "Missing X-Avenqo-Timestamp header", raw_body)
            raise PermissionError("Missing webhook timestamp")
        try:
            req_ts = int(timestamp_header)
        except ValueError as exc:
            self._record_dead_letter(src, "invalid_timestamp", "Malformed timestamp header", raw_body)
            raise PermissionError("Invalid webhook timestamp") from exc
        if abs(now_ts - req_ts) > _DEFAULT_REPLAY_WINDOW_SEC:
            self._record_dead_letter(src, "replay_window_expired", "Webhook timestamp outside 300s replay window", raw_body)
            raise PermissionError("Webhook timestamp expired")

        signed_payload = f"{timestamp_header}.".encode("utf-8") + raw_body
        expected_hex = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
        provided = signature_header.removeprefix("sha256=").strip()
        if not hmac.compare_digest(expected_hex, provided):
            self._record_dead_letter(src, "signature_mismatch", "HMAC-SHA256 verification failed", raw_body)
            raise PermissionError("Invalid webhook signature")

        try:
            body = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            self._record_dead_letter(src, "invalid_json", str(exc)[:200], raw_body)
            raise ValueError("Invalid JSON webhook payload") from exc

        tenant = TenantContext(company_id=src.company_id)
        from backend.app.dependencies.subscription import require_active_subscription
        require_active_subscription(tenant=tenant, db=self._db)
        if not isinstance(body, dict):
            raise ValueError("Webhook payload must be an object")
        if str(body.get("event_type", "")).startswith("Event"):
            raise ValueError("Use the authorized revision endpoint")
        occ_dt = None
        if body.get("occurred_at"):
            occ_dt = datetime.fromisoformat(str(body["occurred_at"]).replace("Z", "+00:00"))
        return self.ingest_event(
            tenant,
            event_type=str(body.get("event_type") or "CustomBusinessEvent"),
            sector_code=body.get("sector_code"),
            source_id=src.id,
            source_mode="webhook_api",
            external_id=body.get("external_id"),
            idempotency_key=body.get("idempotency_key"),
            establishment_id=src.establishment_id,
            product_or_service=body.get("product_or_service"),
            occurred_at=occ_dt,
            amount=float(body["amount"]) if body.get("amount") is not None else None,
            currency=body.get("currency"),
            provenance=f"webhook:{src.provider}",
            validation_info={"hmac_verified": True, "timestamp": req_ts},
            payload=body.get("payload") if isinstance(body.get("payload"), dict) else body,
        )

    def _record_dead_letter(self, src: LiveDataSource, code: str, message: str, raw_body: bytes) -> None:
        try:
            parsed = json.loads(raw_body.decode("utf-8", errors="replace"))
            if not isinstance(parsed, dict):
                parsed = {"raw": str(parsed)[:500]}
        except Exception:
            parsed = {"raw": raw_body.decode("utf-8", errors="replace")[:500]}
        src.error_count = int(src.error_count or 0) + 1
        src.last_error = f"{code}: {message}"[:500]
        self._db.add(
            LiveEventDeadLetter(
                company_id=src.company_id,
                source_id=src.id,
                error_code=code,
                error_message=message[:500],
                raw_payload_json=parsed,
                status="failed",
                retry_count=0,
            )
        )
        self._db.commit()

    def retry_dead_letter(self, tenant: TenantContext, dead_letter_id: UUID) -> dict[str, Any]:
        dlq = self._db.scalar(
            select(LiveEventDeadLetter).where(
                LiveEventDeadLetter.id == dead_letter_id,
                LiveEventDeadLetter.company_id == tenant.company_id,
            )
        )
        if dlq is None:
            raise KeyError("Dead letter not found")
        if dlq.event_id is not None:
            ev = self._db.get(LiveBusinessEvent, dlq.event_id)
            outbox = self._db.scalar(
                select(LiveEventOutbox).where(
                    LiveEventOutbox.event_id == dlq.event_id,
                    LiveEventOutbox.company_id == tenant.company_id,
                )
            )
            if ev is not None and outbox is not None:
                ser = self._serialize_event(ev)
                LIVE_EVENT_BUS.publish(tenant.company_id, ser)
                outbox.status = "dispatched"
                outbox.attempts = int(outbox.attempts or 0) + 1
                outbox.dispatched_at = datetime.now(timezone.utc)
                outbox.last_error = None
                dlq.status = "resolved"
                dlq.retry_count = int(dlq.retry_count or 0) + 1
                dlq.resolved_at = datetime.now(timezone.utc)
                self._db.commit()
                return {"resolved": True, "event": ser}
        dlq.retry_count = int(dlq.retry_count or 0) + 1
        self._db.commit()
        return {"resolved": False, "dead_letter_id": str(dlq.id)}

    def list_events_since(self, company_id: UUID, after_seq_id: int = 0, limit: int = 100, employee_user_id: UUID | None = None) -> list[dict[str, Any]]:
        rows = list(
            self._db.scalars(
                select(LiveBusinessEvent)
                .where(
                    LiveBusinessEvent.company_id == company_id,
                    LiveBusinessEvent.seq_id > after_seq_id,
                    *([LiveBusinessEvent.employee_user_id == employee_user_id] if employee_user_id is not None else []),
                )
                .order_by(LiveBusinessEvent.seq_id)
                .limit(limit)
            ).all()
        )
        return [self._serialize_event(r) for r in rows]

    # ------------------------------------------------------------------
    # 4. Real-Time Dashboard + Funnel + Alerts + Voice Master Summary
    # ------------------------------------------------------------------
    def _aggregate_events(
        self,
        events: list[LiveBusinessEvent],
    ) -> dict[str, Any]:
        metrics: dict[str, float] = {
            "total_events": 0.0,
            "sales_count": 0.0,
            "live_revenue": 0.0,
            "invoiced_amount": 0.0,
            "payment_authorized": 0.0,
            "payment_received": 0.0,
            "confirmed_cash": 0.0,
            "refund_amount": 0.0,
            "expenses_total": 0.0,
            "deliveries_completed": 0.0,
            "shipments_dispatched": 0.0,
            "appointments_booked": 0.0,
            "appointments_completed": 0.0,
            "inventory_updates": 0.0,
            "subscriptions_renewed": 0.0,
        }
        active_emp_ids: set[str] = set()
        buckets: dict[str, dict[str, Any]] = {}

        for ev in events:
            if ev.status == "cancelled" or ev.event_type in {"EventCancelled", "EventCorrected", "EventReconciled"}:
                continue
            metrics["total_events"] += 1.0
            if ev.employee_user_id:
                active_emp_ids.add(str(ev.employee_user_id))
            amt = float(ev.amount or 0.0)
            bkey = _utc(ev.occurred_at).date().isoformat()
            b = buckets.setdefault(bkey, {"period": bkey, "revenue": 0.0, "settled": 0.0, "events": 0})
            b["events"] += 1

            et = ev.event_type
            if et == "SaleCreated":
                metrics["sales_count"] += 1.0
                metrics["live_revenue"] += amt
                b["revenue"] += amt
            elif et == "InvoiceCreated":
                metrics["invoiced_amount"] += amt
            elif et == "PaymentAuthorized":
                metrics["payment_authorized"] += amt
            elif et == "PaymentReceived":
                metrics["payment_received"] += amt
            elif et == "PaymentSettled":
                # A declared settlement remains unverified until accounting review.
                tx = self._db.get(AccountingTransaction, ev.accounting_transaction_id) if ev.accounting_transaction_id else None
                if tx is not None and tx.company_id == ev.company_id and tx.is_confirmed:
                    from backend.app.services.accounting_dynamic_engine import is_payment_verified
                    if is_payment_verified(tx):
                        metrics["confirmed_cash"] += amt
                        b["settled"] += amt
            elif et == "PaymentRefunded":
                metrics["refund_amount"] += amt
            elif et == "ExpenseRecorded":
                metrics["expenses_total"] += amt
            elif et == "DeliveryCompleted":
                metrics["deliveries_completed"] += 1.0
                if amt > 0:
                    metrics["live_revenue"] += amt
                    b["revenue"] += amt
            elif et == "ShipmentDispatched":
                metrics["shipments_dispatched"] += 1.0
            elif et == "AppointmentBooked":
                metrics["appointments_booked"] += 1.0
            elif et == "AppointmentCompleted":
                metrics["appointments_completed"] += 1.0
                if amt > 0:
                    metrics["live_revenue"] += amt
                    b["revenue"] += amt
            elif et == "InventoryUpdated":
                metrics["inventory_updates"] += 1.0
            elif et == "SubscriptionRenewed":
                metrics["subscriptions_renewed"] += 1.0
                metrics["live_revenue"] += amt
                b["revenue"] += amt
            elif et == "CustomBusinessEvent" and amt > 0:
                metrics["live_revenue"] += amt
                b["revenue"] += amt

        metrics["active_drivers"] = float(len(active_emp_ids))
        series = [buckets[k] for k in sorted(buckets.keys())]
        for row in series:
            row["revenue"] = round(row["revenue"], 2)
            row["settled"] = round(row["settled"], 2)
        return {"metrics": {k: round(v, 2) for k, v in metrics.items()}, "series": series}

    def _scoped_rows(
        self,
        tenant: TenantContext,
        actor_user: User | None,
        *,
        start: datetime,
        end: datetime,
        establishment_id: UUID | None = None,
        employee_user_id: UUID | None = None,
        product_or_service: str | None = None,
        sector_code: str | None = None,
        source_id: UUID | None = None,
    ) -> list[LiveBusinessEvent]:
        """Authorised, company-scoped live rows (company_id only ever comes from the server context)."""
        stmt = select(LiveBusinessEvent).where(
            LiveBusinessEvent.company_id == tenant.company_id,
            LiveBusinessEvent.occurred_at >= start,
            LiveBusinessEvent.occurred_at <= end,
        )
        # Non-executive staff only see their own operational events
        if actor_user is not None:
            staff_role = resolve_verified_staff_role(self._db, tenant.company_id, actor_user.id, fallback_role=actor_user.role)
            if not is_executive_role(staff_role):
                stmt = stmt.where(LiveBusinessEvent.employee_user_id == actor_user.id)
        if establishment_id is not None:
            stmt = stmt.where(LiveBusinessEvent.establishment_id == establishment_id)
        if employee_user_id is not None:
            stmt = stmt.where(LiveBusinessEvent.employee_user_id == employee_user_id)
        if product_or_service:
            stmt = stmt.where(LiveBusinessEvent.product_or_service == product_or_service)
        if sector_code:
            stmt = stmt.where(LiveBusinessEvent.sector_code == sector_code)
        if source_id is not None:
            stmt = stmt.where(LiveBusinessEvent.source_id == source_id)
        return list(self._db.scalars(stmt.order_by(desc(LiveBusinessEvent.seq_id))).all())

    def build_live_dashboard(
        self,
        tenant: TenantContext,
        actor_user: User | None = None,
        *,
        window_days: int = 30,
        calendar_today: bool = False,
        establishment_id: UUID | None = None,
        employee_user_id: UUID | None = None,
        product_or_service: str | None = None,
        sector_code: str | None = None,
        source_id: UUID | None = None,
    ) -> dict[str, Any]:
        company = self._db.get(Company, tenant.company_id)
        if company is None:
            raise ValueError("Company not found")

        now = datetime.now(timezone.utc)
        cur_start = now - timedelta(days=max(1, window_days))
        prev_start = cur_start - timedelta(days=max(1, window_days))
        if calendar_today:
            try:
                tz = ZoneInfo(company.timezone or "UTC")
            except ZoneInfoNotFoundError:
                tz = ZoneInfo("UTC")
            local_midnight = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
            cur_start = local_midnight.astimezone(timezone.utc)
            prev_start = (local_midnight - timedelta(days=1)).astimezone(timezone.utc)

        scope_filters: dict[str, Any] = {
            "establishment_id": establishment_id,
            "employee_user_id": employee_user_id,
            "sector_code": sector_code,
            "source_id": source_id,
        }
        all_rows = self._scoped_rows(
            tenant,
            actor_user,
            start=prev_start,
            end=now,
            product_or_service=product_or_service,
            **scope_filters,
        )
        # Filter menus must list every option inside the same authorised scope, even when
        # one product is already selected; otherwise the user could never switch back.
        option_rows = (
            self._scoped_rows(tenant, actor_user, start=prev_start, end=now, product_or_service=None, **scope_filters)
            if product_or_service
            else all_rows
        )
        # Historical imports are never Live; demo/synthetic ops never affect real KPIs.
        operational_rows = [
            r for r in all_rows
            if not _is_historical_live_row(r) and not _is_demo_live_row(r)
        ]
        demo_rows = [r for r in all_rows if _is_demo_live_row(r) and not _is_historical_live_row(r)]
        cur_rows = [r for r in operational_rows if _utc(r.occurred_at) >= cur_start]
        prev_rows = [r for r in operational_rows if _utc(r.occurred_at) < cur_start]
        demo_cur_rows = [r for r in demo_rows if _utc(r.occurred_at) >= cur_start]

        # Historical foreign-currency events are excluded, never relabelled as local money.
        reporting_currency = (company.currency_code or "CAD").upper()
        cur_agg = self._aggregate_events([r for r in cur_rows if r.currency == reporting_currency])
        prev_agg = self._aggregate_events([r for r in prev_rows if r.currency == reporting_currency])
        # Same authorized, filtered event set as the dashboard; never just the
        # latest 40 rows shown in the activity feed. UTC buckets remain unambiguous
        # across daylight-saving changes; the client formats them locally.
        hourly_counts: dict[str, int] = {}
        for event in cur_rows:
            if event.status == "cancelled" or event.event_type in {"EventCancelled", "EventCorrected", "EventReconciled"}:
                continue
            hour = _utc(event.occurred_at).replace(minute=0, second=0, microsecond=0).isoformat()
            hourly_counts[hour] = hourly_counts.get(hour, 0) + 1

        sectors = self.get_company_sectors(tenant.company_id)
        active_sector = (
            INDUSTRY_SECTOR_MAP[sector_code]
            if sector_code and sector_code in INDUSTRY_SECTOR_MAP
            else INDUSTRY_SECTOR_MAP.get(sectors[0]["sector_code"], INDUSTRY_SECTOR_MAP["retail"])
        )

        from backend.app.services.company_sector_dashboard import kpi_allowed_for_sector

        kpis: list[dict[str, Any]] = []
        for kdef in active_sector.kpi_definitions:
            if not kpi_allowed_for_sector(active_sector.sector_code, kdef):
                continue
            key = kdef["key"]
            cur_v = cur_agg["metrics"].get(key, 0.0)
            prev_v = prev_agg["metrics"].get(key, 0.0)
            # A zero with no prior observation is the absence of a measurement.
            if cur_v == 0 and prev_v == 0:
                continue
            delta_pct = round(((cur_v - prev_v) / prev_v) * 100.0, 2) if prev_v > 0 else None
            kpis.append({
                "key": key,
                "label_fr": kdef["label_fr"],
                "label_en": kdef["label_en"],
                "unit": kdef["unit"],
                "value": cur_v,
                "previous_value": prev_v,
                "delta_percent": delta_pct,
                "currency": company.currency_code or "CAD" if kdef["unit"] == "currency" else None,
            })

        # Fallback: never return kpi_keys: [] when real events were recorded for any sector.
        if not kpis and cur_agg["metrics"].get("total_events", 0.0) > 0:
            _canonical_fallbacks = (
                ("payment_received", "Paiements reçus", "Payments Received", "currency"),
                ("live_revenue", "Revenus enregistrés", "Recorded Revenue", "currency"),
                ("invoiced_amount", "Montant facturé", "Invoiced Amount", "currency"),
                ("confirmed_cash", "Encaissements confirmés", "Confirmed Cash", "currency"),
                ("deliveries_completed", "Livraisons complétées", "Completed Deliveries", "count"),
                ("appointments_completed", "Rendez-vous complétés", "Completed Appointments", "count"),
                ("sales_count", "Ventes enregistrées", "Recorded Sales", "count"),
                ("total_events", "Événements enregistrés", "Recorded Events", "count"),
            )
            for key, lfr, len_, unit in _canonical_fallbacks:
                cur_v = cur_agg["metrics"].get(key, 0.0)
                if cur_v <= 0:
                    continue
                prev_v = prev_agg["metrics"].get(key, 0.0)
                kpis.append({
                    "key": key,
                    "label_fr": lfr,
                    "label_en": len_,
                    "unit": unit,
                    "value": cur_v,
                    "previous_value": prev_v,
                    "delta_percent": round(((cur_v - prev_v) / prev_v) * 100.0, 2) if prev_v > 0 else None,
                    "currency": company.currency_code or "CAD" if unit == "currency" else None,
                })

        last_ev_at = _utc(operational_rows[0].received_at) if operational_rows else None
        sources_payload = self.list_sources(tenant.company_id)

        def _parse_iso(value: Any) -> datetime | None:
            if value is None:
                return None
            if isinstance(value, datetime):
                return _utc(value)
            try:
                return _utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
            except ValueError:
                return None

        last_sync_candidates = [
            parsed
            for src in sources_payload
            if src.get("mode") != "file_import" and src.get("connection_status") != "historical_import"
            for parsed in [_parse_iso(src.get("last_sync_at"))]
            if parsed is not None
        ]
        last_sync_at = max(last_sync_candidates) if last_sync_candidates else last_ev_at
        fresh = _freshness_state(last_ev_at, last_sync_at, mode="direct_entry")

        # Alert evaluation (real ops metrics only)
        rules = list(
            self._db.scalars(
                select(LiveAlertRule).where(
                    LiveAlertRule.company_id == tenant.company_id,
                    LiveAlertRule.is_active.is_(True),
                )
            ).all()
        )
        triggered_alerts: list[dict[str, Any]] = []
        for rule in rules:
            val = float(cur_agg["metrics"].get(rule.metric_key, 0.0))
            hit = (
                (rule.operator == "gt" and val > rule.threshold)
                or (rule.operator == "lt" and val < rule.threshold)
                or (rule.operator == "gte" and val >= rule.threshold)
                or (rule.operator == "lte" and val <= rule.threshold)
            )
            if hit:
                triggered_alerts.append({
                    "id": str(rule.id),
                    "name": rule.name,
                    "metric_key": rule.metric_key,
                    "current_value": val,
                    "threshold": rule.threshold,
                    "severity": rule.severity,
                    "kind": "rule",
                })

        # AI-style recommendations derived only from real operational signals (never invented KPIs).
        recommendations = self._build_ops_recommendations(
            company=company,
            cur_metrics=cur_agg["metrics"],
            prev_metrics=prev_agg["metrics"],
            cur_rows=cur_rows,
            sources=sources_payload,
            triggered_alerts=triggered_alerts,
            window_days=window_days,
        )

        establishments = TaxIntelligenceEngine(self._db).list_establishments(tenant.company_id)
        dead_letters = list(
            self._db.scalars(
                select(LiveEventDeadLetter)
                .where(LiveEventDeadLetter.company_id == tenant.company_id, LiveEventDeadLetter.status == "failed")
                .order_by(desc(LiveEventDeadLetter.created_at))
                .limit(20)
            ).all()
        )

        from backend.app.services.company_sector_profile import company_sector_profile as build_company_sector_profile

        locale = (company.preferred_language or "en")
        sector_profile = build_company_sector_profile(self._db, tenant.company_id, locale=locale)
        authorized_modules = list(sector_profile.get("recommended_modules") or [])
        module_links = [
            {"module": key, "href": MODULE_DEEP_LINKS[key]}
            for key in authorized_modules
            if key in MODULE_DEEP_LINKS
        ]
        # Always offer connections + live settings for feed setup (not invented modules).
        for extra in ("connections", "settings_live"):
            if not any(link["module"] == extra for link in module_links):
                module_links.append({"module": extra, "href": MODULE_DEEP_LINKS[extra]})

        comparisons = self._build_period_comparisons(
            operational_rows=[r for r in operational_rows if r.currency == reporting_currency],
            now=now,
            company_tz=company.timezone or "UTC",
        )
        distributions = self._build_distributions(cur_rows, establishments)

        latest_seq = max((r.seq_id for r in all_rows if not _is_demo_live_row(r)), default=0)
        has_real_ops = len(cur_rows) > 0
        return {
            "company_id": str(company.id),
            "company_name": company.name,
            "actor_user_id": str(actor_user.id) if actor_user else None,
            "excluded_currency_events": sum(r.currency != reporting_currency for r in cur_rows),
            "currency": company.currency_code or "CAD",
            "window_days": window_days,
            "latest_seq_id": latest_seq,
            "live_status": fresh["status"],
            "is_live": fresh["is_live"],
            "freshness_label_fr": fresh["freshness_label_fr"],
            "freshness_label_en": fresh["freshness_label_en"],
            "last_sync_at": last_sync_at.isoformat() if last_sync_at else None,
            "seconds_since_last": fresh.get("seconds_since_last"),
            "active_sectors": sectors,
            "primary_sector": serialize_sector(active_sector),
            "company_sector_profile": sector_profile,
            "kpis": kpis,
            "financial_lifecycle": {
                "operations_count": int(cur_agg["metrics"]["total_events"]),
                "sales_recorded": cur_agg["metrics"]["live_revenue"],
                "invoices_issued": cur_agg["metrics"]["invoiced_amount"],
                "payment_authorized": cur_agg["metrics"]["payment_authorized"],
                "payment_received": cur_agg["metrics"]["payment_received"],
                "confirmed_bank_settlement": cur_agg["metrics"]["confirmed_cash"],
                "refunds": cur_agg["metrics"]["refund_amount"],
                "expenses": cur_agg["metrics"]["expenses_total"],
            },
            "series": cur_agg["series"],
            "hourly_activity": [{"period": hour, "events": hourly_counts[hour]} for hour in sorted(hourly_counts)],
            "comparisons": comparisons,
            "distributions": distributions,
            "filter_options": self._build_filter_options(option_rows, sources_payload),
            "recent_events": [self._serialize_event(r) for r in cur_rows[:40]],
            "demo_events": [self._serialize_event(r) for r in demo_cur_rows[:20]],
            "sources": sources_payload,
            "establishments": establishments,
            "triggered_alerts": triggered_alerts,
            "recommendations": recommendations,
            "module_links": module_links,
            "setup_assistant": {
                "steps": [
                    {"id": "connect_software", "href": "/connections"},
                    {"id": "payment_system", "href": "/connections"},
                    {"id": "api_webhook", "href": "/settings/live"},
                    {"id": "manual_operation", "href": "/dashboard?mode=live"},
                    {"id": "compatible_connector", "href": "/connections"},
                ],
                "has_live_source": any(
                    src.get("mode") in {"connector_sync", "webhook_api", "direct_entry"}
                    and src.get("connection_status") != "historical_import"
                    for src in sources_payload
                ),
                "has_real_ops": has_real_ops,
            },
            "demo_mode": {
                "enabled": False,
                "isolated": True,
                "affects_kpis": False,
                "accounting_writes": False,
                "demo_event_count": len(demo_cur_rows),
            },
            "open_dead_letters_count": len(dead_letters),
            "metrics": LIVE_EVENT_BUS.snapshot_metrics(tenant.company_id),
            "empty": not has_real_ops,
        }

    def _build_filter_options(
        self,
        rows: list[LiveBusinessEvent],
        sources: list[dict[str, Any]],
    ) -> dict[str, Any]:
        counts: dict[str, int] = defaultdict(int)
        for ev in rows:
            if _is_historical_live_row(ev) or _is_demo_live_row(ev) or ev.status == "cancelled":
                continue
            name = (ev.product_or_service or "").strip()
            if name:
                counts[name] += 1
        ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:100]
        return {
            "products": [{"key": key, "count": count} for key, count in ranked],
            "sources": [
                {"id": src["id"], "name": src["name"], "mode": src["mode"]}
                for src in sources
                if src.get("mode") != "file_import" and src.get("connection_status") != "historical_import"
            ],
        }

    DRILLDOWN_DIMENSIONS = ("hour", "day", "product", "event_type", "site", "category")

    def build_live_drilldown(
        self,
        tenant: TenantContext,
        actor_user: User | None = None,
        *,
        dimension: str,
        value: str,
        window_days: int = 30,
        establishment_id: UUID | None = None,
        product_or_service: str | None = None,
        sector_code: str | None = None,
        source_id: UUID | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Real operations behind one chart bucket; same scope, exclusions and currency rules as the dashboard."""
        if dimension not in self.DRILLDOWN_DIMENSIONS:
            raise ValueError(f"Unsupported drill-down dimension: {dimension}")
        company = self._db.get(Company, tenant.company_id)
        if company is None:
            raise ValueError("Company not found")
        now = datetime.now(timezone.utc)
        start = now - timedelta(days=max(1, window_days))
        rows = self._scoped_rows(
            tenant,
            actor_user,
            start=start,
            end=now,
            establishment_id=establishment_id,
            product_or_service=product_or_service,
            sector_code=sector_code,
            source_id=source_id,
        )
        rows = [
            r for r in rows
            if not _is_historical_live_row(r)
            and not _is_demo_live_row(r)
            and r.status != "cancelled"
            and r.event_type not in {"EventCancelled", "EventCorrected", "EventReconciled"}
        ]

        est_labels = {
            str(e.get("id")): str(e.get("label") or e.get("id"))
            for e in TaxIntelligenceEngine(self._db).list_establishments(tenant.company_id)
        }

        def _site_label(ev: LiveBusinessEvent) -> str:
            site_key = str(ev.establishment_id) if ev.establishment_id else "company"
            return est_labels.get(site_key, site_key)

        wanted = value.strip()
        if dimension == "hour":
            try:
                target = _utc(datetime.fromisoformat(wanted.replace("Z", "+00:00"))).replace(minute=0, second=0, microsecond=0)
            except ValueError as exc:
                raise ValueError("Invalid hour bucket") from exc
            matched = [r for r in rows if _utc(r.occurred_at).replace(minute=0, second=0, microsecond=0) == target]
        elif dimension == "day":
            matched = [r for r in rows if _utc(r.occurred_at).date().isoformat() == wanted[:10]]
        elif dimension == "product":
            matched = [r for r in rows if ((r.product_or_service or "").strip() or "—") == wanted]
        elif dimension == "event_type":
            matched = [r for r in rows if r.event_type == wanted]
        elif dimension == "site":
            matched = [r for r in rows if _site_label(r) == wanted or (str(r.establishment_id) if r.establishment_id else "company") == wanted]
        else:
            matched = [r for r in rows if r.sector_code == wanted]

        reporting_currency = (company.currency_code or "CAD").upper()
        agg = self._aggregate_events([r for r in matched if r.currency == reporting_currency])
        by_event_type: dict[str, int] = defaultdict(int)
        for r in matched:
            by_event_type[r.event_type] += 1
        capped = max(1, min(int(limit), 200))
        return {
            "dimension": dimension,
            "value": wanted,
            "window_days": window_days,
            "currency": reporting_currency,
            "total_events": len(matched),
            "revenue": round(float(agg["metrics"]["live_revenue"]), 2),
            "by_event_type": [
                {"key": key, "value": count}
                for key, count in sorted(by_event_type.items(), key=lambda item: (-item[1], item[0]))[:8]
            ],
            "events": [self._serialize_event(r) for r in matched[:capped]],
            "truncated": len(matched) > capped,
        }

    def _build_period_comparisons(
        self,
        *,
        operational_rows: list[LiveBusinessEvent],
        now: datetime,
        company_tz: str,
    ) -> dict[str, Any]:
        try:
            tz = ZoneInfo(company_tz)
        except ZoneInfoNotFoundError:
            tz = ZoneInfo("UTC")
        local_now = now.astimezone(tz)

        def _window(start: datetime, end: datetime) -> list[LiveBusinessEvent]:
            return [r for r in operational_rows if start <= _utc(r.occurred_at) < end]

        hour_start = local_now.replace(minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        prev_hour_start = hour_start - timedelta(hours=1)
        day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        prev_day_start = day_start - timedelta(days=1)
        week_start = (local_now - timedelta(days=local_now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0,
        ).astimezone(timezone.utc)
        prev_week_start = week_start - timedelta(days=7)
        month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        prev_month_end = month_start
        prev_month_start = (month_start.astimezone(tz) - timedelta(days=1)).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0,
        ).astimezone(timezone.utc)

        def _pack(cur: list[LiveBusinessEvent], prev: list[LiveBusinessEvent]) -> dict[str, Any]:
            cur_m = self._aggregate_events(cur)["metrics"]
            prev_m = self._aggregate_events(prev)["metrics"]
            cur_events = int(cur_m["total_events"])
            prev_events = int(prev_m["total_events"])
            cur_rev = float(cur_m["live_revenue"])
            prev_rev = float(prev_m["live_revenue"])
            return {
                "events": cur_events,
                "previous_events": prev_events,
                "events_delta_percent": (
                    round(((cur_events - prev_events) / prev_events) * 100.0, 2) if prev_events > 0 else None
                ),
                "revenue": round(cur_rev, 2),
                "previous_revenue": round(prev_rev, 2),
                "revenue_delta_percent": (
                    round(((cur_rev - prev_rev) / prev_rev) * 100.0, 2) if prev_rev > 0 else None
                ),
            }

        return {
            "hour": _pack(_window(hour_start, now), _window(prev_hour_start, hour_start)),
            "day": _pack(_window(day_start, now), _window(prev_day_start, day_start)),
            "week": _pack(_window(week_start, now), _window(prev_week_start, week_start)),
            "month": _pack(_window(month_start, now), _window(prev_month_start, prev_month_end)),
        }

    def _build_distributions(
        self,
        cur_rows: list[LiveBusinessEvent],
        establishments: list[dict[str, Any]],
    ) -> dict[str, Any]:
        est_labels = {str(e.get("id")): str(e.get("label") or e.get("id")) for e in establishments}

        def _top(counter: dict[str, float], *, limit: int = 8) -> list[dict[str, Any]]:
            ranked = sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:limit]
            return [{"key": key, "value": round(val, 2)} for key, val in ranked]

        by_product: dict[str, float] = defaultdict(float)
        by_event_type: dict[str, float] = defaultdict(float)
        by_site: dict[str, float] = defaultdict(float)
        by_category: dict[str, float] = defaultdict(float)
        for ev in cur_rows:
            if ev.status == "cancelled" or ev.event_type in {"EventCancelled", "EventCorrected", "EventReconciled"}:
                continue
            weight = float(ev.amount) if ev.amount is not None else 1.0
            product = (ev.product_or_service or "").strip() or "—"
            by_product[product] += weight
            by_event_type[ev.event_type] += 1.0
            site_key = str(ev.establishment_id) if ev.establishment_id else "company"
            by_site[est_labels.get(site_key, site_key)] += 1.0
            by_category[ev.sector_code] += 1.0
        return {
            "by_product_or_service": _top(by_product),
            "by_event_type": _top(by_event_type),
            "by_site": _top(by_site),
            "by_category": _top(by_category),
        }

    def _build_ops_recommendations(
        self,
        *,
        company: Company,
        cur_metrics: dict[str, float],
        prev_metrics: dict[str, float],
        cur_rows: list[LiveBusinessEvent],
        sources: list[dict[str, Any]],
        triggered_alerts: list[dict[str, Any]],
        window_days: int,
    ) -> list[dict[str, Any]]:
        """Recommendations grounded only in observed ops — no invented KPI values."""
        out: list[dict[str, Any]] = []
        live_sources = [
            s for s in sources
            if s.get("mode") != "file_import" and s.get("connection_status") != "historical_import"
        ]
        if not live_sources:
            out.append({
                "id": "connect_source",
                "severity": "info",
                "code": "no_live_source",
                "href": "/connections",
            })
        if not cur_rows:
            out.append({
                "id": "awaiting_ops",
                "severity": "info",
                "code": "no_real_ops",
                "href": "/dashboard?mode=live",
            })
            return out

        sales = float(cur_metrics.get("live_revenue") or 0.0)
        settled = float(cur_metrics.get("confirmed_cash") or 0.0)
        refunds = float(cur_metrics.get("refund_amount") or 0.0)
        prev_sales = float(prev_metrics.get("live_revenue") or 0.0)
        if sales > 0 and settled < sales * 0.5:
            out.append({
                "id": "settlement_gap",
                "severity": "warning",
                "code": "settlement_lag",
                "observed": {"sales": round(sales, 2), "settled": round(settled, 2)},
                "href": "/accounting?mode=live",
            })
        if refunds > 0 and sales > 0 and refunds / sales >= 0.15:
            out.append({
                "id": "refund_pressure",
                "severity": "warning",
                "code": "high_refund_ratio",
                "observed": {"refunds": round(refunds, 2), "sales": round(sales, 2)},
                "href": "/retail",
            })
        if prev_sales > 0 and sales < prev_sales * 0.7:
            out.append({
                "id": "volume_drop",
                "severity": "warning",
                "code": "volume_drop_vs_prior",
                "observed": {
                    "current": round(sales, 2),
                    "previous": round(prev_sales, 2),
                    "window_days": window_days,
                },
                "href": "/dashboard?mode=live",
            })
        delayed_sources = [
            s for s in live_sources
            if s.get("connection_status") in {"delayed", "stale", "error", "disconnected"}
        ]
        if delayed_sources:
            out.append({
                "id": "source_health",
                "severity": "warning",
                "code": "source_needs_attention",
                "observed": {"count": len(delayed_sources), "names": [s.get("name") for s in delayed_sources[:3]]},
                "href": "/connections",
            })
        for alert in triggered_alerts[:5]:
            out.append({
                "id": f"alert:{alert['id']}",
                "severity": alert.get("severity") or "warning",
                "code": "configured_alert",
                "observed": {
                    "name": alert.get("name"),
                    "metric_key": alert.get("metric_key"),
                    "current_value": alert.get("current_value"),
                    "threshold": alert.get("threshold"),
                },
                "href": "/dashboard?mode=live",
            })
        currency = (company.currency_code or "CAD").upper()
        _ = currency  # kept for future localized recommendation payloads
        return out

    def create_alert_rule(
        self,
        tenant: TenantContext,
        *,
        name: str,
        metric_key: str,
        operator: str,
        threshold: float,
        severity: str = "warning",
    ) -> dict[str, Any]:
        if operator not in {"gt", "lt", "gte", "lte"}:
            raise ValueError("Unsupported alert operator")
        rule = LiveAlertRule(
            company_id=tenant.company_id,
            name=name.strip()[:160],
            metric_key=metric_key.strip()[:64],
            operator=operator,
            threshold=float(threshold),
            severity=severity.strip()[:24] or "warning",
        )
        self._db.add(rule)
        self._db.commit()
        self._db.refresh(rule)
        return {
            "id": str(rule.id),
            "name": rule.name,
            "metric_key": rule.metric_key,
            "operator": rule.operator,
            "threshold": rule.threshold,
            "severity": rule.severity,
        }

    def query_live_for_voice(
        self,
        tenant: TenantContext,
        actor_user: User | None = None,
    ) -> dict[str, Any]:
        """Return today's live operational snapshot with explicit staleness notice for Voice Master."""
        dash = self.build_live_dashboard(tenant, actor_user=actor_user, window_days=1, calendar_today=True)
        stale_warning = not dash["is_live"]
        return {
            "is_live": dash["is_live"],
            "stale_warning": stale_warning,
            "freshness_label_fr": dash["freshness_label_fr"],
            "freshness_label_en": dash["freshness_label_en"],
            "currency": dash["currency"],
            "today_event_count": dash["financial_lifecycle"]["operations_count"],
            "financial_lifecycle": dash["financial_lifecycle"],
            "kpis": dash["kpis"],
            "triggered_alerts": dash["triggered_alerts"],
            "open_dead_letters_count": dash["open_dead_letters_count"],
        }
