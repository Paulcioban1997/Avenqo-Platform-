"""Authoritative per-dataset currency declaration service (zero migration required).

Stores user-confirmed dataset currency inside DatasetProfile.schema_json['_currency_config']
(and mirrors into Mapping.mapping_json['_currency_config'] when a Mapping exists).

Strict guarantees:
- Validates against ISO-4217 codes (never accepts 'XXX' or blank).
- NEVER infers currency from UI language or company country.
- Enforces tenant isolation (Dataset.company_id == tenant.company_id).
- Records an AuditLogEntry for every currency confirmation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.dataset import Dataset
from backend.app.models.dataset_profile import DatasetProfile
from backend.app.models.mapping import Mapping
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_ingestion.type_inference import _ISO_CURRENCY_CODES

_VALID_ISO_CURRENCIES = frozenset(c.upper() for c in _ISO_CURRENCY_CODES if c and c.upper() != "XXX")
CONFIG_KEY = "_currency_config"


def normalize_currency_code(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    code = raw.strip().upper()
    if len(code) != 3 or code not in _VALID_ISO_CURRENCIES:
        return None
    return code


def get_dataset_declared_currency(session: Session, dataset_id: UUID) -> str | None:
    """Return user-confirmed currency code for a dataset, or None if not declared."""
    profile = session.scalar(select(DatasetProfile).where(DatasetProfile.dataset_id == dataset_id))
    if profile is not None and isinstance(profile.schema_json, dict):
        cfg = profile.schema_json.get(CONFIG_KEY)
        if isinstance(cfg, dict):
            code = normalize_currency_code(cfg.get("currency_code"))
            if code:
                return code

    mapping = session.scalar(select(Mapping).where(Mapping.dataset_id == dataset_id))
    if mapping is not None and isinstance(mapping.mapping_json, dict):
        cfg = mapping.mapping_json.get(CONFIG_KEY)
        if isinstance(cfg, dict):
            code = normalize_currency_code(cfg.get("currency_code"))
            if code:
                return code
    return None


def get_dataset_currency_config(session: Session, dataset_id: UUID) -> dict[str, Any] | None:
    """Return full metadata dict for a dataset's declared currency, if present."""
    profile = session.scalar(select(DatasetProfile).where(DatasetProfile.dataset_id == dataset_id))
    if profile is not None and isinstance(profile.schema_json, dict):
        cfg = profile.schema_json.get(CONFIG_KEY)
        if isinstance(cfg, dict) and normalize_currency_code(cfg.get("currency_code")):
            return dict(cfg)
    mapping = session.scalar(select(Mapping).where(Mapping.dataset_id == dataset_id))
    if mapping is not None and isinstance(mapping.mapping_json, dict):
        cfg = mapping.mapping_json.get(CONFIG_KEY)
        if isinstance(cfg, dict) and normalize_currency_code(cfg.get("currency_code")):
            return dict(cfg)
    return None


def set_dataset_declared_currency(
    session: Session,
    tenant: TenantContext,
    dataset_id: UUID,
    currency_code: str,
    actor_user_id: UUID | None = None,
) -> dict[str, Any]:
    """Persist user-confirmed currency for a tenant-owned dataset and audit it."""
    code = normalize_currency_code(currency_code)
    if code is None:
        raise ValueError(f"Unsupported or invalid ISO-4217 currency code: {currency_code!r}")

    ds = session.scalar(
        select(Dataset).where(
            Dataset.id == dataset_id,
            Dataset.company_id == tenant.company_id,
        )
    )
    if ds is None:
        raise LookupError("dataset_not_found")

    confirmed_at = datetime.now(timezone.utc).isoformat()
    payload: dict[str, Any] = {
        "currency_code": code,
        "confirmed_by_user_id": str(actor_user_id) if actor_user_id else None,
        "confirmed_at": confirmed_at,
        "source": "user_confirmed_import",
    }

    profile = session.scalar(select(DatasetProfile).where(DatasetProfile.dataset_id == dataset_id))
    if profile is None:
        profile = DatasetProfile(
            id=uuid4(),
            dataset_id=dataset_id,
            module_code="general",
            numerical_columns=0,
            categorical_columns=0,
            schema_json={CONFIG_KEY: payload, "columns": []},
            distribution_json={},
        )
        session.add(profile)
    else:
        schema_copy: dict[str, Any] = dict(profile.schema_json) if isinstance(profile.schema_json, dict) else {"columns": []}
        schema_copy[CONFIG_KEY] = payload
        profile.schema_json = schema_copy

    mapping = session.scalar(select(Mapping).where(Mapping.dataset_id == dataset_id))
    if mapping is not None:
        mapping_copy = dict(mapping.mapping_json) if isinstance(mapping.mapping_json, dict) else {}
        mapping_copy[CONFIG_KEY] = payload
        mapping.mapping_json = mapping_copy

    session.add(
        AuditLogEntry(
            actor_user_id=actor_user_id,
            action="dataset.currency_confirmed",
            target_type="dataset",
            target_id=str(dataset_id),
            company_id=tenant.company_id,
            safe_metadata={"currency": code, "dataset_name": ds.name},
        )
    )
    session.commit()

    # Invalidate tenant-scoped analytics caches immediately
    try:
        from backend.app.core.cache import tenant_cache

        tenant_cache.invalidate_tenant(tenant.company_id)
    except Exception:
        pass

    return {
        "dataset_id": str(dataset_id),
        "currency": code,
        "currency_confirmed": True,
        "source": "user_confirmed_import",
        "confirmed_at": confirmed_at,
    }
