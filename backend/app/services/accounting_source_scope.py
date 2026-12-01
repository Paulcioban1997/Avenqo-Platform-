"""Résolution de la portée source active pour Accounting (même contexte que Data Hub / Retail)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, false, or_, true
from sqlalchemy.orm import Session

from .retail_source_service import RetailSourceService
from shared.ai_engine.contracts import TenantContext


@dataclass(frozen=True)
class AccountingConnectorScope:
    dataset_ids: frozenset[UUID]
    connection_ids: tuple[str, ...]


AccountingSourceFilter = frozenset[UUID] | AccountingConnectorScope | None


def resolve_accounting_dataset_scope(
    session: Session,
    tenant: TenantContext,
) -> tuple[AccountingSourceFilter, dict[str, Any]]:
    """Retourne (filtre dataset_id, source_context serialisable).

    - ``None`` : aucune restriction de source (pas encore d'état / legacy company-wide).
    - ``frozenset()`` : source sélectionnée sans dataset lisible → aucun résultat.
    - ``frozenset({...})`` : limiter les écritures/factures aux datasets du tenant.
    - ``AccountingConnectorScope`` : inclure les écritures issues des connecteurs sélectionnés.
    """
    service = RetailSourceService(session)
    context = service.context(tenant, preserve_selection=True)
    sources = context.get("sources") or ()
    selected_ids = {
        str(item) for item in (context.get("selected_source_ids") or []) if item
    }
    payload: dict[str, Any] = {
        "state": context.get("state"),
        "selection": context.get("source_type"),
        "source_id": str(context["source_id"]) if context.get("source_id") else None,
        "name": None,
        "provider": None,
        "dataset_id": None,
        "selected_source_ids": sorted(selected_ids),
        "diagnostic_code": context.get("diagnostic_code"),
        "diagnostic_message_fr": context.get("diagnostic_message_fr"),
        "diagnostic_message_en": context.get("diagnostic_message_en"),
        "entity_counts": context.get("entity_counts"),
        "error_category": context.get("error_category"),
        "reauthorization_required": bool(context.get("reauthorization_required", False)),
        "authorize_path": context.get("authorize_path"),
        "last_synchronized_at": None,
    }

    source_type = context.get("source_type")
    source_id = context.get("source_id")
    state = context.get("state")

    def _enrich_payload_from_source(item: Any) -> None:
        if item is None:
            return
        if not payload.get("name"):
            payload["name"] = getattr(item, "display_name", None)
        if not payload.get("provider"):
            payload["provider"] = getattr(item, "provider", None)
        if not payload.get("dataset_id") and getattr(item, "dataset_id", None):
            payload["dataset_id"] = str(item.dataset_id)
        if not payload.get("diagnostic_code"):
            payload["diagnostic_code"] = getattr(item, "diagnostic_code", None)
        if not payload.get("diagnostic_message_fr"):
            payload["diagnostic_message_fr"] = getattr(item, "diagnostic_message_fr", None)
        if not payload.get("diagnostic_message_en"):
            payload["diagnostic_message_en"] = getattr(item, "diagnostic_message_en", None)
        if payload.get("entity_counts") is None:
            payload["entity_counts"] = getattr(item, "entity_counts", None)
        if not payload.get("error_category"):
            payload["error_category"] = getattr(item, "error_category", None)
        last_sync = getattr(item, "last_synchronized_at", None)
        if last_sync is not None and not payload.get("last_synchronized_at"):
            payload["last_synchronized_at"] = (
                last_sync.isoformat() if hasattr(last_sync, "isoformat") else str(last_sync)
            )

    # Preserve legacy company-wide ledger only when no explicit selection exists.
    # An unavailable or empty explicit selection must never widen the query.
    if source_type is None:
        return (None if state in {None, "NO_SOURCES"} else frozenset()), payload

    if state != "READY":
        matched_unready = next(
            (
                item
                for item in sources
                if (source_id and getattr(item, "source_id", None) == source_id)
                or (selected_ids and str(getattr(item, "source_id", "")) in selected_ids)
            ),
            None,
        )
        _enrich_payload_from_source(matched_unready)
        if state == "NO_SELECTION" and not payload.get("diagnostic_code"):
            payload["diagnostic_code"] = "NO_SELECTION"
            payload["diagnostic_message_fr"] = "Aucune source active n'est sélectionnée."
            payload["diagnostic_message_en"] = "No active data source is selected."
        return frozenset(), payload

    def _is_readable(item: Any) -> bool:
        return bool(
            str(getattr(item, "status", "")).upper() == "READY"
            and (
                getattr(item, "dataset_id", None) is not None
                or getattr(item, "source_type", None) == "connector"
            )
        )

    def _is_ready(item: Any) -> bool:
        return bool(getattr(item, "enabled", False) and _is_readable(item))

    if source_type == "all":
        ready = [item for item in sources if _is_ready(item)]
        if selected_ids:
            ready = [
                item for item in ready
                if str(getattr(item, "source_id", getattr(item, "dataset_id", ""))) in selected_ids
                or str(getattr(item, "dataset_id", "")) in selected_ids
            ]
        if not ready:
            payload["state"] = "NO_SOURCES"
            payload["diagnostic_code"] = "NO_ENABLED_SOURCES"
            payload["diagnostic_message_fr"] = "Aucune source active prête n'est cochée dans Données & Nettoyage."
            payload["diagnostic_message_en"] = "No ready active source is enabled in Data Hub."
    elif source_type == "custom_set":
        ready = [
            item for item in sources
            if _is_ready(item)
            and (
                not selected_ids
                or str(getattr(item, "source_id", "")) in selected_ids
                or str(getattr(item, "dataset_id", "")) in selected_ids
            )
        ]
        if not ready:
            payload["state"] = "SOURCE_UNAVAILABLE"
    else:
        selected = next(
            (
                item
                for item in sources
                if getattr(item, "source_type", None) == source_type
                and getattr(item, "source_id", None) == source_id
            ),
            None,
        )
        if selected is None and selected_ids:
            selected = next(
                (
                    item
                    for item in sources
                    if str(getattr(item, "source_id", "")) in selected_ids
                    or str(getattr(item, "dataset_id", "")) in selected_ids
                ),
                None,
            )
        _enrich_payload_from_source(selected)
        # Explicit single-source selection (header selector / single connector or dataset)
        # matches RetailSourceService.context() and TenantAnalyticsService readability.
        if selected is not None and _is_readable(selected):
            ready = [selected]
        else:
            payload["state"] = "SOURCE_UNAVAILABLE"
            ready = []

    payload["name"] = ", ".join(
        getattr(item, "display_name", "") for item in ready if getattr(item, "display_name", None)
    ) or payload.get("name")
    if ready and not payload.get("last_synchronized_at"):
        sync_dates: list[datetime] = [
            ts
            for item in ready
            if isinstance((ts := getattr(item, "last_synchronized_at", None)), datetime)
        ]
        if sync_dates:
            payload["last_synchronized_at"] = max(sync_dates).isoformat()
        else:
            sync_strs: list[str] = [
                ts
                for item in ready
                if isinstance((ts := getattr(item, "last_synchronized_at", None)), str) and ts
            ]
            if sync_strs:
                payload["last_synchronized_at"] = max(sync_strs)
    dataset_ids = frozenset(
        item.dataset_id for item in ready if getattr(item, "dataset_id", None) is not None
    )
    connection_ids = tuple(sorted(
        str(item.source_id)
        for item in ready
        if getattr(item, "source_type", None) == "connector" and getattr(item, "source_id", None)
    ))
    payload["selected_source_ids"] = [
        str(getattr(item, "source_id", getattr(item, "dataset_id", "")))
        for item in ready
        if getattr(item, "source_id", None) is not None or getattr(item, "dataset_id", None) is not None
    ]
    scope = AccountingConnectorScope(dataset_ids, connection_ids) if connection_ids else dataset_ids
    return scope, payload


def apply_dataset_scope(model: Any, scope: AccountingSourceFilter):
    """Filter an Accounting model by dataset or server-recorded retail connection."""
    if scope is None:
        return true()
    if isinstance(scope, AccountingConnectorScope):
        return or_(
            model.dataset_id.in_(tuple(scope.dataset_ids)),
            and_(
                model.source_module == "retail",
                model.extra_data["connection_id"].as_string().in_(scope.connection_ids),
            ),
        )
    return model.dataset_id.in_(tuple(scope)) if scope else false()
