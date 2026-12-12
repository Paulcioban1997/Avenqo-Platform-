"""Automatic link between imported sources, data modes, modules and IA Central.

Extends the source profiling from company_sector_dashboard (#199) and the
company sector profile (#201). Does not invent a parallel selection model:
RetailSourceService remains the selection authority, Voice Master stays
fail-closed on selected sources, and Accounting keeps resolve_accounting_dataset_scope.

Data modes (technical ids):
- global  — company sites / locations (not file or connector rows)
- live    — commerce connectors and live operational feeds
- history — imported datasets (snapshots) and historical prepared rows

Modules only receive sources that are both compatible with the file and
authorized (active) for the company. Selected-source vs consolidated is
always labelled explicitly; never mix the two silently.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.services.company_sector_dashboard import (
    SourceBusinessProfile,
    dashboard_source_scope,
    profile_prepared_source,
)
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.retail_source_service import RetailSource, RetailSourceService
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)

DATA_MODES = ("global", "live", "history")

SCOPE_SELECTED = "selected_source"
SCOPE_CONSOLIDATED = "consolidated_active_sources"
SCOPE_CUSTOM = "custom_set"
SCOPE_NONE = "no_selection"
SCOPE_COMPANY = "company_fallback"

_SCOPE_LABELS: dict[str, tuple[str, str]] = {
    SCOPE_SELECTED: (
        "Source sélectionnée uniquement",
        "Selected source only",
    ),
    SCOPE_CONSOLIDATED: (
        "Toutes les sources actives (consolidé)",
        "All active sources (consolidated)",
    ),
    SCOPE_CUSTOM: (
        "Ensemble personnalisé de sources",
        "Custom set of sources",
    ),
    SCOPE_NONE: (
        "Aucune source sélectionnée",
        "No source selected",
    ),
    SCOPE_COMPANY: (
        "Périmètre entreprise (sans source importée)",
        "Company scope (no imported source)",
    ),
}

# Modules that may consume imported tabular / connector data when compatible.
_DATA_CONSUMING_MODULES = frozenset({
    "retail",
    "crm",
    "marketing",
    "accounting",
    "hr",
    "voice",
})


@dataclass(frozen=True, slots=True)
class SourceModuleLink:
    """One analyzed source mapped to modes and authorized modules."""

    source_id: str
    source_type: str
    source_name: str
    dataset_id: str | None
    selected: bool
    enabled: bool
    status: str
    data_modes: tuple[str, ...]
    sector_code: str
    compatible_modules: tuple[str, ...]
    authorized_modules: tuple[str, ...]
    business_indicators: tuple[str, ...]
    domains: dict[str, bool] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "source_type": self.source_type,
            "source_name": self.source_name,
            "dataset_id": self.dataset_id,
            "selected": self.selected,
            "enabled": self.enabled,
            "status": self.status,
            "data_modes": list(self.data_modes),
            "sector_code": self.sector_code,
            "compatible_modules": list(self.compatible_modules),
            "authorized_modules": list(self.authorized_modules),
            "business_indicators": list(self.business_indicators),
            "domains": dict(self.domains),
        }


@dataclass(frozen=True, slots=True)
class ModuleSourceAccess:
    """What one authorized module may read for the current selection."""

    module_key: str
    authorized: bool
    source_ids: tuple[str, ...]
    dataset_ids: tuple[str, ...]
    data_modes: tuple[str, ...]
    scope_code: str
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "module_key": self.module_key,
            "authorized": self.authorized,
            "source_ids": list(self.source_ids),
            "dataset_ids": list(self.dataset_ids),
            "data_modes": list(self.data_modes),
            "scope_code": self.scope_code,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class SourceModuleBridge:
    """Tenant-scoped automatic connection snapshot."""

    company_id: str
    scope_mode: str
    scope_code: str
    is_consolidated: bool
    selection_state: str
    data_mode: str | None
    links: tuple[SourceModuleLink, ...]
    modules: tuple[ModuleSourceAccess, ...]
    active_modules: tuple[str, ...]
    selected_source_ids: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        fr, en = scope_labels(self.scope_code)
        return {
            "company_id": self.company_id,
            "scope": {
                "mode": self.scope_mode,
                "code": self.scope_code,
                "is_consolidated": self.is_consolidated,
                "label_fr": fr,
                "label_en": en,
                "selection_state": self.selection_state,
                "selected_source_ids": list(self.selected_source_ids),
            },
            "data_mode": self.data_mode,
            "active_modules": list(self.active_modules),
            "links": [link.as_dict() for link in self.links],
            "modules": [item.as_dict() for item in self.modules],
            "ia_central": self.ia_central_payload(),
        }

    def ia_central_payload(self) -> dict[str, Any]:
        """Sources and module links IA Central may cite; never silent consolidation."""
        fr, en = scope_labels(self.scope_code)
        visible = [link for link in self.links if link.selected and link.status.upper() == "READY"]
        if self.data_mode in DATA_MODES:
            visible = [link for link in visible if self.data_mode in link.data_modes]
        return {
            "scope_code": self.scope_code,
            "is_consolidated": self.is_consolidated,
            "scope_label_fr": fr,
            "scope_label_en": en,
            "data_mode": self.data_mode,
            "sources": [
                {
                    "source_id": link.source_id,
                    "name": link.source_name,
                    "source_type": link.source_type,
                    "data_modes": list(link.data_modes),
                    "authorized_modules": list(link.authorized_modules),
                    "sector_code": link.sector_code,
                }
                for link in visible
            ],
            "module_access": {
                item.module_key: {
                    "authorized": item.authorized,
                    "source_ids": list(item.source_ids),
                    "scope_code": item.scope_code,
                }
                for item in self.modules
                if item.module_key in _DATA_CONSUMING_MODULES
            },
        }


def classify_source_data_modes(source: RetailSource) -> tuple[str, ...]:
    """Map a RetailSource to the data modes it can feed."""
    kind = (source.source_type or "").strip().lower()
    if kind == "dataset":
        return ("history",)
    if kind == "connector":
        # Live sync feed; historical synced rows remain available in history mode.
        return ("live", "history")
    return ()


def scope_indication(scope_mode: str) -> tuple[str, bool]:
    """Return (scope_code, is_consolidated) for an explicit selected vs consolidated label."""
    mode = (scope_mode or "").strip().lower()
    if mode in {"all", "all_sources"}:
        return SCOPE_CONSOLIDATED, True
    if mode in {"custom_set", "custom"}:
        return SCOPE_CUSTOM, True
    if mode in {"none"}:
        return SCOPE_NONE, False
    if mode in {"company"}:
        return SCOPE_COMPANY, False
    if mode in {"single", "dataset", "connector"}:
        return SCOPE_SELECTED, False
    return SCOPE_SELECTED, False


def scope_labels(scope_code: str) -> tuple[str, str]:
    """French and English labels for an explicit scope code."""
    return _SCOPE_LABELS.get(scope_code, _SCOPE_LABELS[SCOPE_SELECTED])


def enrich_profile_with_data_modes(
    profile: SourceBusinessProfile,
    *,
    source_type: str,
) -> dict[str, Any]:
    """Extend a #199 profile dict with data-mode classification (no parallel profile)."""
    payload = profile.as_dict()
    if source_type == "connector":
        payload["data_modes"] = ["live", "history"]
    elif source_type == "dataset":
        payload["data_modes"] = ["history"]
    else:
        payload["data_modes"] = []
    return payload


class SourceModuleBridgeService:
    """Build the automatic source ↔ mode ↔ module ↔ IA Central connection."""

    def __init__(
        self,
        session: Session,
        *,
        prepared_by_dataset_id: dict[UUID, Any] | None = None,
        ingestion: Any | None = None,
    ) -> None:
        self._session = session
        self._prepared = prepared_by_dataset_id or {}
        self._ingestion = ingestion
        self._sources = RetailSourceService(session)
        self._entitlements = ModuleEntitlementService(session)

    def resolve(
        self,
        tenant: TenantContext,
        *,
        data_mode: str | None = None,
        module_key: str | None = None,
        for_voice: bool = False,
    ) -> SourceModuleBridge:
        if data_mode is not None and data_mode not in DATA_MODES:
            raise ValueError(f"Unsupported data_mode: {data_mode}")

        active_modules = self._entitlements.get_active_modules(tenant)
        # Voice Master: never widen to every connected source.
        # Permission-gated tool calls still pass require_data_read separately;
        # this snapshot matches resolve_voice_source_context (selection only).
        if for_voice:
            from backend.app.voice.selected_source_intelligence import resolve_authorized_selected_sources

            voice = resolve_authorized_selected_sources(self._session, tenant, require_data_read=False)
            context = self._sources.context(tenant, preserve_selection=True)
            selected_ids = set(voice.selected_source_ids)
            selection_state = voice.state
            scope_mode = voice.selection_mode or "none"
            if scope_mode in {"all", "all_sources"}:
                # Voice may see "all" only when that was the explicit selection and READY.
                scope_mode = "all" if voice.state == "READY" else "none"
        else:
            context = self._sources.context(tenant, preserve_selection=True)
            selection_state = str(context.get("state") or "NO_SOURCES")
            scope_mode = str(context.get("source_type") or "none")
            raw_selected = context.get("selected_source_ids")
            if raw_selected:
                selected_ids = {str(item) for item in raw_selected}
            elif context.get("source_id"):
                selected_ids = {str(context["source_id"])}
            elif scope_mode in {"all", "all_sources"}:
                selected_ids = {
                    str(item.source_id)
                    for item in (context.get("sources") or ())
                    if getattr(item, "enabled", False) and str(getattr(item, "status", "")).upper() == "READY"
                }
            else:
                selected_ids = set()

        if scope_mode in {"all", "all_sources"}:
            normalized_scope = "all"
        elif scope_mode in {"custom_set", "custom"}:
            normalized_scope = "custom_set"
        elif scope_mode in {"none"} or selection_state in {"NO_SELECTION"}:
            normalized_scope = "none"
        elif not selected_ids:
            normalized_scope = "none"
        else:
            normalized_scope = "single"

        scope_code, is_consolidated = scope_indication(normalized_scope)
        links = self._build_links(
            tenant,
            sources=tuple(context.get("sources") or ()),
            selected_ids=selected_ids,
            active_modules=active_modules,
            data_mode=data_mode,
        )

        module_access = self._module_access(
            active_modules=active_modules,
            links=links,
            scope_code=scope_code,
            data_mode=data_mode,
            only_module=module_key,
        )

        return SourceModuleBridge(
            company_id=str(tenant.company_id),
            scope_mode=normalized_scope,
            scope_code=scope_code,
            is_consolidated=is_consolidated,
            selection_state=selection_state,
            data_mode=data_mode,
            links=links,
            modules=module_access,
            active_modules=active_modules,
            selected_source_ids=tuple(sorted(selected_ids)),
        )

    def module_may_read(
        self,
        tenant: TenantContext,
        module_key: str,
        *,
        data_mode: str | None = None,
        for_voice: bool = False,
    ) -> ModuleSourceAccess:
        bridge = self.resolve(tenant, data_mode=data_mode, module_key=module_key, for_voice=for_voice)
        for item in bridge.modules:
            if item.module_key == module_key:
                return item
        return ModuleSourceAccess(
            module_key=module_key,
            authorized=False,
            source_ids=(),
            dataset_ids=(),
            data_modes=(),
            scope_code=bridge.scope_code,
            reason="module_not_active",
        )

    def accounting_scope_guard(self, tenant: TenantContext) -> dict[str, Any]:
        """Preserve Accounting rules: same dataset filter, plus explicit scope label."""
        from backend.app.services.accounting_source_scope import (
            AccountingConnectorScope,
            resolve_accounting_dataset_scope,
        )

        scope, context = resolve_accounting_dataset_scope(self._session, tenant)
        selection = str(context.get("selection") or "")
        scope_code, is_consolidated = scope_indication(
            "all" if selection == "all" else ("custom_set" if selection == "custom_set" else ("none" if not selection else "single"))
        )
        fr, en = scope_labels(scope_code)
        dataset_ids: list[str]
        if scope is None:
            dataset_ids = []
        elif isinstance(scope, AccountingConnectorScope):
            dataset_ids = sorted(str(item) for item in scope.dataset_ids)
        else:
            # frozenset[UUID] — never treat AccountingConnectorScope as iterable.
            dataset_ids = sorted(str(item) for item in scope)
        return {
            "scope_code": scope_code,
            "is_consolidated": is_consolidated,
            "label_fr": fr,
            "label_en": en,
            "dataset_ids": dataset_ids,
            "source_context": context,
        }

    def _build_links(
        self,
        tenant: TenantContext,
        *,
        sources: tuple[RetailSource, ...],
        selected_ids: set[str],
        active_modules: tuple[str, ...],
        data_mode: str | None,
    ) -> tuple[SourceModuleLink, ...]:
        links: list[SourceModuleLink] = []
        for source in sources:
            modes = classify_source_data_modes(source)
            if data_mode is not None and data_mode == "global":
                # Global mode is sites-only; imported/connector sources do not feed it.
                continue
            if data_mode is not None and data_mode not in modes:
                continue

            profile = self._profile_for(tenant, source, active_modules)
            if profile is not None:
                compatible = profile.compatible_modules
                authorized = profile.authorized_modules
                sector = profile.sector_code
                indicators = profile.business_indicators
                domains = {"commerce": profile.commerce, "delivery": profile.delivery}
            else:
                compatible, authorized, sector, indicators, domains = self._fallback_modules(source, active_modules)

            links.append(SourceModuleLink(
                source_id=str(source.source_id),
                source_type=source.source_type,
                source_name=source.display_name,
                dataset_id=str(source.dataset_id) if source.dataset_id else None,
                selected=str(source.source_id) in selected_ids,
                enabled=bool(source.enabled),
                status=str(source.status or ""),
                data_modes=modes,
                sector_code=sector,
                compatible_modules=compatible,
                authorized_modules=authorized,
                business_indicators=indicators,
                domains=domains,
            ))
        return tuple(links)

    def _profile_for(
        self,
        tenant: TenantContext,
        source: RetailSource,
        active_modules: tuple[str, ...],
    ) -> SourceBusinessProfile | None:
        dataset_id = source.dataset_id
        if dataset_id is None:
            return None
        prepared = self._prepared.get(dataset_id)
        if prepared is None:
            ingestion = self._ingestion_service()
            if ingestion is not None:
                try:
                    prepared = ingestion.get_prepared_dataset(tenant, dataset_id)
                except Exception:
                    logger.warning(
                        "source_module_bridge_profile_unavailable dataset_id=%s", dataset_id, exc_info=True
                    )
                    prepared = None
                if prepared is not None:
                    self._prepared[dataset_id] = prepared
        if prepared is None:
            return None
        return profile_prepared_source(prepared, source.display_name, active_modules)

    def _ingestion_service(self) -> Any | None:
        """Real ingestion service so every caller profiles file sources the same way."""
        if self._ingestion is None:
            try:
                from backend.app.dependencies.datasets import build_company_dataset_ingestion_service

                self._ingestion = build_company_dataset_ingestion_service(self._session)
            except Exception:
                logger.warning("source_module_bridge_ingestion_unavailable", exc_info=True)
                return None
        return self._ingestion

    @staticmethod
    def _fallback_modules(
        source: RetailSource,
        active_modules: tuple[str, ...],
    ) -> tuple[tuple[str, ...], tuple[str, ...], str, tuple[str, ...], dict[str, bool]]:
        """When rows are not prepared yet, keep a conservative module hint from source kind."""
        kind = (source.source_type or "").strip().lower()
        if kind == "connector":
            compatible = ("retail", "crm", "marketing", "accounting")
            sector = "retail"
            domains = {"commerce": True, "delivery": False}
        else:
            compatible = ("accounting",)
            sector = "unknown"
            domains = {"commerce": False, "delivery": False}
        enabled = set(active_modules)
        authorized = tuple(module for module in compatible if module in enabled)
        return compatible, authorized, sector, (), domains

    def _module_access(
        self,
        *,
        active_modules: tuple[str, ...],
        links: tuple[SourceModuleLink, ...],
        scope_code: str,
        data_mode: str | None,
        only_module: str | None,
    ) -> tuple[ModuleSourceAccess, ...]:
        keys = (only_module,) if only_module else active_modules
        # Always include requested module even if inactive, so callers get an explicit denial.
        if only_module and only_module not in keys:
            keys = (only_module,)
        if only_module and only_module not in active_modules:
            return (ModuleSourceAccess(
                module_key=only_module,
                authorized=False,
                source_ids=(),
                dataset_ids=(),
                data_modes=(),
                scope_code=scope_code,
                reason="module_not_active",
            ),)

        selected_ready = [
            link for link in links
            if link.selected and link.enabled and link.status.upper() == "READY"
        ]
        result: list[ModuleSourceAccess] = []
        for key in keys:
            if key not in active_modules:
                result.append(ModuleSourceAccess(
                    module_key=key,
                    authorized=False,
                    source_ids=(),
                    dataset_ids=(),
                    data_modes=(),
                    scope_code=scope_code,
                    reason="module_not_active",
                ))
                continue
            if key == "voice":
                # Voice Master isolation: only selected ready sources; never company-wide auto-all.
                allowed = selected_ready
                reason = None if allowed else "no_selected_source"
            elif data_mode == "global":
                allowed = []
                reason = "global_mode_uses_company_sites_only"
            else:
                allowed = [
                    link for link in selected_ready
                    if key in link.authorized_modules
                    and (data_mode is None or data_mode in link.data_modes)
                ]
                reason = None if allowed else (
                    "source_incompatible_or_unauthorized"
                    if selected_ready else "no_selected_source"
                )
            modes = tuple(sorted({mode for link in allowed for mode in link.data_modes}))
            result.append(ModuleSourceAccess(
                module_key=key,
                authorized=bool(allowed),
                source_ids=tuple(link.source_id for link in allowed),
                dataset_ids=tuple(link.dataset_id for link in allowed if link.dataset_id),
                data_modes=modes,
                scope_code=scope_code,
                reason=None if allowed else reason,
            ))
        return tuple(result)


def attach_bridge_to_dashboard(
    payload: dict[str, Any],
    session: Session,
    tenant: TenantContext,
    *,
    snapshot: Any | None = None,
    prepared_by_dataset_id: dict[UUID, Any] | None = None,
) -> dict[str, Any]:
    """Enrich a dashboard payload with the bridge (extends #199 source_profiles)."""
    prepared = prepared_by_dataset_id
    if prepared is None and snapshot is not None:
        prepared = {
            item.dataset_id: item
            for item in (getattr(snapshot, "prepared", ()) or ())
            if getattr(item, "dataset_id", None) is not None
        }
    bridge = SourceModuleBridgeService(session, prepared_by_dataset_id=prepared).resolve(tenant)
    payload["source_module_bridge"] = bridge.as_dict()

    # Keep source_profiles from #199 and add data_modes without replacing them.
    profiles = payload.get("source_profiles") or []
    if profiles and snapshot is not None:
        source_type = str(getattr(snapshot, "active_source_type", "") or "dataset")
        enriched = []
        for profile in profiles:
            if isinstance(profile, dict) and "data_modes" not in profile:
                kind = "connector" if source_type == "connector" else "dataset"
                if len(profiles) > 1 and bridge.scope_mode == "all":
                    # Mixed consolidated set: prefer bridge link match by dataset_id.
                    match = next(
                        (link for link in bridge.links if link.dataset_id == profile.get("dataset_id")),
                        None,
                    )
                    kind = match.source_type if match else kind
                row = dict(profile)
                row["data_modes"] = (
                    ["live", "history"] if kind == "connector" else ["history"]
                )
                enriched.append(row)
            else:
                enriched.append(profile)
        payload["source_profiles"] = enriched

    scope = payload.get("source_scope")
    if isinstance(scope, dict):
        code, consolidated = scope_indication(str(scope.get("mode") or dashboard_source_scope(snapshot)))
        fr, en = scope_labels(code)
        scope = {
            **scope,
            "code": code,
            "is_consolidated": consolidated,
            "label_fr": fr,
            "label_en": en,
        }
        payload["source_scope"] = scope
    return payload
