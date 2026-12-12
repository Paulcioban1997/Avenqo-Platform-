from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import (
    CommerceConnection,
    CommerceConnectionStatus,
    Dataset,
    DatasetRelationship,
    DatasetStatus,
    NormalizedCommerceRecord,
    RetailActiveSource,
    RetailSourceState,
    UserSourceSelection,
)
from backend.app.services.commerce_normalized_source import (
    connection_has_normalized_records,
)
from shared.ai_engine.contracts import TenantContext


class RetailSourceNotFound(ValueError):
    pass


class CrossTenantSourceAccessDenied(PermissionError):
    pass


@dataclass(frozen=True, slots=True)
class RetailSource:
    source_type: str
    source_id: UUID
    dataset_id: UUID | None
    connection_id: UUID | None
    display_name: str
    provider: str | None
    status: str
    last_synchronized_at: datetime | None
    active: bool
    enabled: bool = False
    diagnostic_code: str | None = None
    diagnostic_message_fr: str | None = None
    diagnostic_message_en: str | None = None
    entity_counts: dict[str, int] | None = None
    error_category: str | None = None

    @property
    def id(self) -> UUID:
        return self.source_id


class RetailSourceService:
    def __init__(self, session: Session, *, fresh_reads: bool = False) -> None:
        self._session = session
        self._fresh_reads = fresh_reads

    def list_sources(
        self, tenant: TenantContext, *, preserve_selection: bool = False
    ) -> tuple[RetailSource, ...]:
        connections = tuple(
            self._session.scalars(
                select(CommerceConnection)
                .execution_options(populate_existing=self._fresh_reads)
                .where(
                    CommerceConnection.company_id == tenant.company_id,
                    CommerceConnection.status
                    != CommerceConnectionStatus.DISCONNECTED.value,
                )
                .order_by(
                    CommerceConnection.last_successful_sync.desc(),
                    CommerceConnection.created_at.desc(),
                )
            ).all()
        )
        datasets = tuple(
            self._session.scalars(
                select(Dataset)
                .execution_options(populate_existing=self._fresh_reads)
                .where(
                    Dataset.company_id == tenant.company_id,
                    Dataset.status == DatasetStatus.READY,
                )
                .order_by(Dataset.uploaded_at.desc())
            ).all()
        )
        connector_dataset_ids = {
            dataset_id
            for connection in connections
            if (dataset_id := self._connection_dataset_id(connection)) is not None
        }
        active = self._user_selection(tenant)
        if active is None and not preserve_selection:
            active = self._resolve_active(TenantContext(tenant.company_id), connections, datasets)
        activation_default = self._company_selection(tenant)
        user_selection = self._user_selection(tenant)
        if active is None:
            active = activation_default
        states = {
            state.source_key: state.enabled
            for state in self._session.scalars(
                select(RetailSourceState).execution_options(populate_existing=self._fresh_reads).where(
                    RetailSourceState.company_id == tenant.company_id
                )
            ).all()
        }
        sources = [
            self._connection_source(connection, active)
            for connection in connections
        ]
        sources.extend(
            self._dataset_source(dataset, active)
            for dataset in datasets
            if dataset.id not in connector_dataset_ids
        )
        return tuple(
            replace(
                source,
                enabled=states.get(
                    self._source_key(source.source_type, source.source_id),
                    bool(
                        self._selection_targets_source(user_selection, source)
                        or activation_default is None
                        or (activation_default.source_type or "").lower() == "all"
                        or (
                            getattr(activation_default, "selection_mode", "") == "CUSTOM_SET"
                            and str(source.source_id) in (getattr(activation_default, "selected_source_ids", None) or [])
                        )
                        or (
                            activation_default.source_type == source.source_type
                            and (
                                activation_default.connection_id == source.connection_id
                                if source.source_type == "connector"
                                else activation_default.dataset_id == source.dataset_id
                            )
                        )
                        or (
                            getattr(activation_default, "selection_mode", "") == "SINGLE"
                            and (
                                activation_default.connection_id == source.connection_id
                                if source.source_type == "connector"
                                else activation_default.dataset_id == source.dataset_id
                            )
                        )
                    ),
                ),
            )
            for source in sources
        )

    def set_source_enabled(
        self,
        tenant: TenantContext,
        *,
        source_type: str,
        source_id: UUID,
        enabled: bool,
    ) -> RetailSource:
        from backend.app.core.cache import tenant_cache

        source = next(
            (
                item
                for item in self.list_sources(tenant)
                if item.source_type == source_type and item.source_id == source_id
            ),
            None,
        )
        if source is None:
            raise RetailSourceNotFound("Retail source not found")

        states = list(
            self._session.scalars(
                select(RetailSourceState).where(
                    RetailSourceState.company_id == tenant.company_id
                )
            ).all()
        )
        state_by_key = {item.source_key: item for item in states}
        if not states:
            active = self._session.scalar(
                select(RetailActiveSource).where(
                    RetailActiveSource.company_id == tenant.company_id
                )
            )
            for existing_source in self.list_sources(tenant):
                source_key = self._source_key(
                    existing_source.source_type, existing_source.source_id
                )
                initially_enabled = bool(
                    active
                    and (
                        active.source_type == "all"
                        or existing_source.active
                    )
                )
                state = RetailSourceState(
                    company_id=tenant.company_id,
                    source_key=source_key,
                    dataset_id=existing_source.dataset_id,
                    connection_id=existing_source.connection_id,
                    enabled=initially_enabled,
                )
                self._session.add(state)
                state_by_key[source_key] = state

        key = self._source_key(source_type, source_id)
        state = state_by_key.get(key)
        if state is None:
            state = RetailSourceState(
                company_id=tenant.company_id,
                source_key=key,
                dataset_id=source.dataset_id,
                connection_id=source.connection_id,
                enabled=enabled,
            )
            self._session.add(state)
        else:
            state.enabled = enabled
        self._session.commit()
        tenant_cache.invalidate_tenant(tenant.company_id)
        return next(
            item
            for item in self.list_sources(tenant)
            if item.source_type == source_type and item.source_id == source_id
        )

    def enabled_dataset_ids(self, tenant: TenantContext) -> frozenset[UUID] | None:
        states = tuple(
            self._session.scalars(
                select(RetailSourceState).where(
                    RetailSourceState.company_id == tenant.company_id,
                    RetailSourceState.enabled.is_(True),
                )
            ).all()
        )
        has_state = self._session.scalar(
            select(RetailSourceState.id)
            .where(RetailSourceState.company_id == tenant.company_id)
            .limit(1)
        )
        if has_state is None:
            return None
        dataset_ids = {
            state.dataset_id
            for state in states
            if state.dataset_id is not None and state.connection_id is None
        }
        connection_ids = {state.connection_id for state in states if state.connection_id is not None}
        if connection_ids:
            dataset_ids.update(
                dataset_id
                for connection in self._session.scalars(
                    select(CommerceConnection).where(
                        CommerceConnection.company_id == tenant.company_id,
                        CommerceConnection.id.in_(connection_ids),
                        CommerceConnection.status
                        != CommerceConnectionStatus.DISCONNECTED.value,
                    )
                ).all()
                if (dataset_id := self._connection_dataset_id(connection)) is not None
            )
        return frozenset(dataset_ids)

    @staticmethod
    def _selection_targets_source(
        selection: UserSourceSelection | RetailActiveSource | None,
        source: RetailSource,
    ) -> bool:
        """A source the user explicitly picked is always enabled for that user."""
        if selection is None:
            return False
        kind = (selection.source_type or "").strip().lower()
        if kind != source.source_type:
            return False
        if kind == "connector":
            return selection.connection_id is not None and selection.connection_id == source.connection_id
        if kind == "dataset":
            return selection.dataset_id is not None and selection.dataset_id == source.dataset_id
        return False

    def select_source(
        self,
        tenant: TenantContext,
        *,
        source_type: str,
        source_id: UUID | None = None,
    ) -> RetailSource:
        from backend.app.core.cache import tenant_cache

        if source_type == "none":
            self._store_selection(
                tenant,
                source_type="none",
                dataset_id=None,
                connection_id=None,
            )
            tenant_cache.invalidate_tenant(tenant.company_id)
            return RetailSource(
                source_type="none",
                source_id=source_id or UUID(int=0),
                dataset_id=None,
                connection_id=None,
                display_name="Aucune source sélectionnée",
                provider=None,
                status="NO_SELECTION",
                last_synchronized_at=None,
                active=False,
                enabled=False,
            )

        if source_type == "all":
            selection = self._store_selection(
                tenant,
                source_type="all",
                dataset_id=None,
                connection_id=None,
            )
            tenant_cache.invalidate_tenant(tenant.company_id)
            return RetailSource(
                source_type="all",
                source_id=source_id or UUID(int=0),
                dataset_id=None,
                connection_id=None,
                display_name="Toutes les sources",
                provider=None,
                status="ready",
                last_synchronized_at=None,
                active=True,
            )

        if source_type == "connector":
            connection = self._session.scalar(
                select(CommerceConnection).where(
                    CommerceConnection.id == source_id,
                    CommerceConnection.company_id == tenant.company_id,
                    CommerceConnection.status
                    != CommerceConnectionStatus.DISCONNECTED.value,
                )
            )
            if connection is None:
                raise RetailSourceNotFound("Retail source not found")
            if tenant.user_id is not None and not self._connector_is_readable(connection):
                raise RetailSourceNotFound("Retail source is unavailable")
            dataset_id = self._connection_dataset_id(connection)
            selection = self._store_selection(
                tenant,
                source_type="connector",
                dataset_id=dataset_id,
                connection_id=connection.id,
            )
            self._ensure_source_state_enabled(
                company_id=tenant.company_id,
                source_type="connector",
                source_id=connection.id,
                dataset_id=dataset_id,
                connection_id=connection.id,
            )
            tenant_cache.invalidate_tenant(tenant.company_id)
            return replace(self._connection_source(connection, selection), enabled=True)
        if source_type == "dataset":
            dataset = self._session.scalar(
                select(Dataset).where(
                    Dataset.id == source_id,
                    Dataset.company_id == tenant.company_id,
                    Dataset.status == DatasetStatus.READY,
                )
            )
            if dataset is None:
                raise RetailSourceNotFound("Retail source not found")
            if tenant.user_id is not None and self._dataset_source(dataset, None).status.upper() != "READY":
                raise RetailSourceNotFound("Retail source is unavailable")
            selection = self._store_selection(
                tenant,
                source_type="dataset",
                dataset_id=dataset.id,
                connection_id=None,
            )
            self._ensure_source_state_enabled(
                company_id=tenant.company_id,
                source_type="dataset",
                source_id=dataset.id,
                dataset_id=dataset.id,
                connection_id=None,
            )
            tenant_cache.invalidate_tenant(tenant.company_id)
            return replace(self._dataset_source(dataset, selection), enabled=True)
        raise RetailSourceNotFound("Retail source not found")

    def active_selection(self, tenant: TenantContext) -> UserSourceSelection | RetailActiveSource | None:
        user_selection = self._user_selection(tenant)
        if user_selection is not None:
            # A missing artifact does not change the user's selection.
            return user_selection
        if tenant.user_id is not None:
            inherited = self._session.scalar(select(RetailActiveSource).execution_options(populate_existing=self._fresh_reads).where(RetailActiveSource.company_id == tenant.company_id))
            if inherited is None:
                inherited = self.active_selection(TenantContext(tenant.company_id))
            if inherited is not None:
                return self._store_selection(tenant, source_type=inherited.source_type, dataset_id=inherited.dataset_id, connection_id=inherited.connection_id)
            return None
        selection = self._session.scalar(
            select(RetailActiveSource).where(
                RetailActiveSource.company_id == tenant.company_id
            )
        )
        if selection is not None:
            self.list_sources(tenant)
            return self._session.scalar(
                select(RetailActiveSource).where(
                    RetailActiveSource.company_id == tenant.company_id
                )
            )
        connections = tuple(
            self._session.scalars(
                select(CommerceConnection)
                .where(
                    CommerceConnection.company_id == tenant.company_id,
                    CommerceConnection.status
                    != CommerceConnectionStatus.DISCONNECTED.value,
                )
                .order_by(
                    CommerceConnection.last_successful_sync.desc(),
                    CommerceConnection.created_at.desc(),
                )
            ).all()
        )
        datasets = tuple(
            self._session.scalars(
                select(Dataset)
                .where(
                    Dataset.company_id == tenant.company_id,
                    Dataset.status == DatasetStatus.READY,
                )
                .order_by(Dataset.uploaded_at.desc())
            ).all()
        )
        ready_connections = tuple(
            item for item in connections if item.status == CommerceConnectionStatus.READY.value
        )
        connector_dataset_ids = {
            dataset_id for item in connections
            if (dataset_id := self._connection_dataset_id(item)) is not None
        }
        datasets = tuple(item for item in datasets if item.id not in connector_dataset_ids)
        total_valid_sources = len(ready_connections) + len(datasets)
        if total_valid_sources == 0:
            return None
        if total_valid_sources == 1:
            if ready_connections:
                ready_connection = ready_connections[0]
                return self._store_selection(
                    tenant,
                    source_type="connector",
                    dataset_id=self._connection_dataset_id(ready_connection),
                    connection_id=ready_connection.id,
                )
            return self._store_selection(
                tenant,
                source_type="dataset",
                dataset_id=datasets[0].id,
                connection_id=None,
            )
        return self._store_selection(
            tenant,
            source_type="all",
            dataset_id=None,
            connection_id=None,
        )

    def _resolve_active(
        self,
        tenant: TenantContext,
        connections: tuple[CommerceConnection, ...],
        datasets: tuple[Dataset, ...],
    ) -> UserSourceSelection | RetailActiveSource | None:
        selection = self._session.scalar(
            select(RetailActiveSource).where(
                RetailActiveSource.company_id == tenant.company_id
            )
        )
        connections_by_id = {item.id: item for item in connections}
        datasets_by_id = {item.id: item for item in datasets}
        if selection is not None and selection.source_type == "connector":
            connection = (
                connections_by_id.get(selection.connection_id)
                if selection.connection_id is not None
                else None
            )
            if connection is not None:
                current_dataset_id = self._connection_dataset_id(connection)
                if selection.dataset_id != current_dataset_id:
                    selection.dataset_id = current_dataset_id
                    self._session.commit()
                return selection
            # Selected connection is no longer present
            self._session.delete(selection)
            self._session.commit()
            return None
        elif (
            selection is not None
            and selection.source_type == "dataset"
        ):
            if selection.dataset_id is not None and selection.dataset_id in datasets_by_id:
                return selection
            # Selected dataset is no longer present
            self._session.delete(selection)
            self._session.commit()
            return None
        elif (
            selection is not None
            and selection.source_type.lower() in ("all", "custom", "custom_set", "single", "none")
        ):
            return selection

        ready_connections = [
            item
            for item in connections
            if item.status == CommerceConnectionStatus.READY.value
        ]
        if ready_connections:
            connection = ready_connections[0]
            return self._store_selection(
                tenant,
                source_type="connector",
                dataset_id=self._connection_dataset_id(connection),
                connection_id=connection.id,
            )
        # Zero silent fallback to datasets if commerce connections exist
        if not connections and datasets:
            has_relationships = self._session.scalar(
                select(DatasetRelationship.id).where(
                    DatasetRelationship.company_id == tenant.company_id
                ).limit(1)
            ) is not None
            if has_relationships:
                return self._store_selection(
                    tenant,
                    source_type="all",
                    dataset_id=None,
                    connection_id=None,
                )
            return self._store_selection(
                tenant,
                source_type="dataset",
                dataset_id=datasets[0].id,
                connection_id=None,
            )
        if selection is not None:
            self._session.delete(selection)
            self._session.commit()
        return None

    def _store_selection(
        self,
        tenant: TenantContext,
        *,
        source_type: str,
        dataset_id: UUID | None,
        connection_id: UUID | None,
    ) -> UserSourceSelection | RetailActiveSource:
        if tenant.user_id is not None:
            selection = self._user_selection(tenant)
            if selection is None:
                selection = UserSourceSelection(company_id=tenant.company_id, user_id=tenant.user_id, source_type=source_type)
                self._session.add(selection)
            selection.source_type = source_type
            selection.dataset_id = dataset_id
            selection.connection_id = connection_id
            self._session.commit()
            return selection
        selection = self._session.scalar(
            select(RetailActiveSource).where(
                RetailActiveSource.company_id == tenant.company_id
            )
        )
        if selection is None:
            selection = RetailActiveSource(
                company_id=tenant.company_id,
                source_type=source_type,
            )
            self._session.add(selection)
        selection.source_type = source_type
        selection.dataset_id = dataset_id
        selection.connection_id = connection_id
        self._session.commit()
        return selection

    def _user_selection(self, tenant: TenantContext):
        if tenant.user_id is None:
            return None
        return self._session.get(UserSourceSelection, (tenant.company_id, tenant.user_id), populate_existing=self._fresh_reads)

    def _company_selection(self, tenant: TenantContext) -> RetailActiveSource | None:
        return self._session.scalar(
            select(RetailActiveSource).where(RetailActiveSource.company_id == tenant.company_id)
        )

    def explicit_selection(self, tenant: TenantContext) -> UserSourceSelection | RetailActiveSource | None:
        """Return the persisted selection only — never invent or auto-create one."""
        return self._user_selection(tenant) or self._company_selection(tenant)

    def selected_ready_sources(
        self,
        tenant: TenantContext,
        *,
        allow_auto_default: bool = False,
    ) -> tuple[RetailSource, ...]:
        """Connected ∩ Currently Selected ∩ Enabled ∩ READY.

        Fail-closed when no explicit selection exists unless ``allow_auto_default``
        is set (legacy Data Hub paths). Voice must keep the default False so
        private data is never auto-consulted from every connected source.
        """
        selection = self.explicit_selection(tenant)
        if selection is None:
            if not allow_auto_default:
                return ()
            selection = self.active_selection(tenant)
            if selection is None:
                return ()

        sources = self.list_sources(tenant, preserve_selection=True)
        selected_ids = self._selected_source_id_set(selection, sources)
        if selected_ids is not None and not selected_ids:
            return ()

        ready: list[RetailSource] = []
        for source in sources:
            if selected_ids is not None and str(source.source_id) not in selected_ids:
                continue
            if not source.enabled:
                continue
            if source.status.upper() != "READY":
                continue
            if source.dataset_id is None and source.source_type != "connector":
                continue
            ready.append(source)
        return tuple(ready)

    @staticmethod
    def _selected_source_id_set(
        selection: UserSourceSelection | RetailActiveSource,
        sources: tuple[RetailSource, ...],
    ) -> set[str] | None:
        """None means every enabled ready source is in scope (explicit ALL mode)."""
        mode = (selection.source_type or "").strip().lower()
        if mode == "none":
            return set()
        selection_mode = (
            getattr(selection, "selection_mode", None)
            or ("ALL" if mode in {"all", "all_sources"} else "CUSTOM_SET" if mode in {"custom_set", "custom"} else "SINGLE")
        )
        if str(selection_mode).upper() == "NONE":
            return set()
        if str(selection_mode).upper() == "ALL" or mode in {"all", "all_sources"}:
            return None
        if str(selection_mode).upper() == "CUSTOM_SET" or mode in {"custom_set", "custom"}:
            return {str(item) for item in (getattr(selection, "selected_source_ids", None) or []) if item}
        if mode == "connector" and selection.connection_id is not None:
            return {str(selection.connection_id)}
        if mode == "dataset" and selection.dataset_id is not None:
            return {str(selection.dataset_id)}
        # SINGLE workspace mode (or classic single via connection/dataset fields)
        single_id = selection.connection_id or selection.dataset_id
        if single_id is None:
            raw = getattr(selection, "selected_source_ids", None) or []
            if raw:
                single_id = raw[0]
        if single_id is None:
            return set()
        return {str(single_id)}

    def context(self, tenant: TenantContext, *, preserve_selection: bool = False) -> dict:
        selection = None
        if preserve_selection:
            selection = self.explicit_selection(tenant)
        if selection is None:
            selection = self.active_selection(tenant)
        sources = self.list_sources(tenant, preserve_selection=preserve_selection)
        if selection is None:
            return {"state": "NO_SOURCES", "source_type": None, "source_id": None, "sources": sources}

        mode = (selection.source_type or "").strip().lower()
        selection_mode = getattr(selection, "selection_mode", None)
        if mode == "none" or str(selection_mode or "").upper() == "NONE":
            return {
                "state": "NO_SELECTION",
                "source_type": "none",
                "source_id": None,
                "sources": sources,
                "selected_source_ids": [],
            }
        is_all = mode in {"all", "all_sources"} or str(selection_mode or "").upper() == "ALL"
        is_multi = mode in {"custom_set", "custom"} or str(selection_mode or "").upper() == "CUSTOM_SET"
        is_single_workspace = mode == "single" or (
            str(selection_mode or "").upper() == "SINGLE" and mode not in {"connector", "dataset"}
        )

        if is_all or is_multi or is_single_workspace:
            selected_ids = self._selected_source_id_set(selection, sources)
            selected_ready = [
                source for source in sources
                if (selected_ids is None or str(source.source_id) in selected_ids)
                and source.enabled
                and source.status.upper() == "READY"
                and (source.dataset_id is not None or source.source_type == "connector")
            ]
            if is_all:
                normalized_type = "all"
                source_id = None
            elif is_multi:
                normalized_type = "custom_set"
                source_id = None
            else:
                # SINGLE workspace → expose the concrete connector/dataset type for downstream tools.
                target = selected_ready[0] if selected_ready else next(
                    (item for item in sources if selected_ids is not None and str(item.source_id) in selected_ids),
                    None,
                )
                if target is None:
                    return {
                        "state": "SOURCE_UNAVAILABLE",
                        "source_type": "single",
                        "source_id": next(iter(selected_ids), None) if selected_ids else None,
                        "sources": sources,
                        "selected_source_ids": sorted(selected_ids or []),
                    }
                normalized_type = target.source_type
                source_id = target.source_id
            state = "READY" if selected_ready else ("NO_SOURCES" if not sources else "SOURCE_UNAVAILABLE")
            return {
                "state": state,
                "source_type": normalized_type,
                "source_id": source_id,
                "sources": sources,
                "selected_source_ids": (
                    sorted(str(item.source_id) for item in selected_ready)
                    if selected_ids is None
                    else sorted(selected_ids or [])
                ),
            }

        source_id = selection.connection_id if selection.source_type == "connector" else selection.dataset_id
        source = next((item for item in sources if item.source_type == selection.source_type and item.source_id == source_id), None)
        readable = source is not None and source.status.upper() == "READY" and (
            source.dataset_id is not None or selection.source_type == "connector"
        )
        state = "READY" if readable else "SOURCE_UNAVAILABLE"
        reauthorization_required = False
        reauthorization_provider = None
        reauthorization_shop = None
        if selection.source_type == "connector":
            connection = self._session.scalar(select(CommerceConnection).where(CommerceConnection.id == selection.connection_id, CommerceConnection.company_id == tenant.company_id))
            if connection is not None and connection.status == "DISCONNECTED":
                state = "SOURCE_DISCONNECTED"
            elif connection is not None and connection.status == CommerceConnectionStatus.REAUTH_REQUIRED.value:
                reauthorization_required = True
                reauthorization_provider = connection.provider
                reauthorization_shop = connection.external_account_id
                if not readable:
                    state = "SOURCE_ERROR"
            elif connection is not None and connection.status in {"ERROR", "FAILED"}:
                state = "SOURCE_ERROR"
        return {
            "state": state,
            "source_type": selection.source_type,
            "source_id": source_id,
            "sources": sources,
            "selected_source_ids": [str(source_id)] if source_id is not None else [],
            "reauthorization_required": reauthorization_required,
            "reauthorization_provider": reauthorization_provider,
            "reauthorization_shop": reauthorization_shop,
            "authorize_path": (
                f"/api/v1/connectors/{reauthorization_provider}/authorize"
                if reauthorization_provider
                else None
            ),
            "diagnostic_code": getattr(source, "diagnostic_code", None),
            "diagnostic_message_fr": getattr(source, "diagnostic_message_fr", None),
            "diagnostic_message_en": getattr(source, "diagnostic_message_en", None),
            "entity_counts": getattr(source, "entity_counts", None),
            "error_category": getattr(source, "error_category", None),
        }

    def _ensure_source_state_enabled(
        self,
        *,
        company_id: UUID,
        source_type: str,
        source_id: UUID,
        dataset_id: UUID | None,
        connection_id: UUID | None,
        commit: bool = True,
    ) -> None:
        has_state = self._session.scalar(
            select(RetailSourceState.id)
            .where(RetailSourceState.company_id == company_id)
            .limit(1)
        )
        if has_state is None:
            return
        key = self._source_key(source_type, source_id)
        existing = self._session.scalar(
            select(RetailSourceState).where(
                RetailSourceState.company_id == company_id,
                RetailSourceState.source_key == key,
            )
        )
        if existing is None:
            self._session.add(
                RetailSourceState(
                    company_id=company_id,
                    source_key=key,
                    dataset_id=dataset_id,
                    connection_id=connection_id,
                    enabled=True,
                )
            )
        elif not existing.enabled:
            existing.enabled = True
        if commit:
            self._session.commit()

    def _connection_entity_counts(self, connection: CommerceConnection) -> dict[str, int]:
        rows = self._session.execute(
            select(
                NormalizedCommerceRecord.entity_type,
                func.count(NormalizedCommerceRecord.id),
            )
            .where(
                NormalizedCommerceRecord.company_id == connection.company_id,
                NormalizedCommerceRecord.connection_id == connection.id,
                NormalizedCommerceRecord.deleted.is_(False),
            )
            .group_by(NormalizedCommerceRecord.entity_type)
        ).all()
        return {str(entity): int(count or 0) for entity, count in rows if entity}

    @staticmethod
    def _source_key(source_type: str, source_id: UUID) -> str:
        return f"{source_type}:{source_id}"

    @staticmethod
    def _connection_dataset_id(connection: CommerceConnection) -> UUID | None:
        raw_value = (connection.dataset_ids or {}).get("retail")
        if not raw_value:
            return None
        try:
            return UUID(str(raw_value))
        except ValueError:
            return None

    def _connector_artifact_ready(self, connection: CommerceConnection) -> bool:
        dataset_id = self._connection_dataset_id(connection)
        if dataset_id is None:
            return False
        dataset = self._session.scalar(
            select(Dataset).where(
                Dataset.id == dataset_id,
                Dataset.company_id == connection.company_id,
                Dataset.status == DatasetStatus.READY,
            )
        )
        return dataset is not None and self._dataset_source(dataset, None).status.upper() == "READY"

    def _connector_is_readable(self, connection: CommerceConnection) -> bool:
        if connection.status == CommerceConnectionStatus.DISCONNECTED.value:
            return False
        if self._connector_artifact_ready(connection):
            return True
        return connection_has_normalized_records(self._session, connection)

    def _connection_source(
        self,
        connection: CommerceConnection,
        active: UserSourceSelection | RetailActiveSource | None,
    ) -> RetailSource:
        counts = self._connection_entity_counts(connection)
        readable = self._connector_is_readable(connection)
        if connection.status == CommerceConnectionStatus.DISCONNECTED.value:
            status = connection.status
        elif readable:
            status = "READY"
        elif connection.status == CommerceConnectionStatus.READY.value:
            status = "SOURCE_UNAVAILABLE"
        else:
            status = connection.status

        orders_count = int(counts.get("orders", 0))
        total_records = sum(counts.values())
        error_category = getattr(connection, "error_category", None)
        provider_label = (connection.provider or "commerce").capitalize()

        if connection.status == CommerceConnectionStatus.DISCONNECTED.value:
            diag_code = "DISCONNECTED"
            diag_fr = f"Le connecteur {provider_label} est déconnecté."
            diag_en = f"{provider_label} connector is disconnected."
        elif connection.status == CommerceConnectionStatus.REAUTH_REQUIRED.value or error_category in {
            "reauthorization_required",
            "authorization_failed",
            "insufficient_permissions",
        }:
            diag_code = (
                "INSUFFICIENT_PERMISSIONS"
                if error_category == "insufficient_permissions"
                else "REAUTH_REQUIRED"
            )
            diag_fr = (
                f"Autorisation ou permissions API insuffisantes sur {provider_label}."
                if diag_code == "INSUFFICIENT_PERMISSIONS"
                else f"Réautorisation requise pour synchroniser les nouvelles données {provider_label}."
            )
            diag_en = (
                f"Insufficient API permissions on {provider_label}."
                if diag_code == "INSUFFICIENT_PERMISSIONS"
                else f"Reauthorization required to sync new {provider_label} data."
            )
        elif connection.status in {
            CommerceConnectionStatus.SYNCING.value,
            CommerceConnectionStatus.PROCESSING.value,
        } and not readable:
            diag_code = "SYNC_IN_PROGRESS"
            diag_fr = f"Synchronisation {provider_label} en cours."
            diag_en = f"{provider_label} synchronization in progress."
        elif connection.status in {
            CommerceConnectionStatus.FAILED.value,
            CommerceConnectionStatus.ERROR.value,
        } and not readable:
            diag_code = "SYNC_FAILED"
            diag_fr = f"La dernière synchronisation {provider_label} a échoué."
            diag_en = f"The latest {provider_label} synchronization failed."
        elif readable and orders_count > 0:
            diag_code = "READY_WITH_ORDERS"
            diag_fr = f"Connecteur {provider_label} synchronisé ({orders_count} commandes normalisées)."
            diag_en = f"{provider_label} connector synced ({orders_count} normalized orders)."
        elif readable and total_records > 0:
            diag_code = "CONNECTED_NO_ORDERS"
            diag_fr = (
                f"Boutique {provider_label} connectée et synchronisée (catalogue actif, 0 commande enregistrée)."
            )
            diag_en = f"{provider_label} store connected and synced (active catalog, 0 orders recorded)."
        elif readable:
            diag_code = "READY_SNAPSHOT"
            diag_fr = f"Connecteur {provider_label} prêt."
            diag_en = f"{provider_label} connector ready."
        elif connection.last_successful_sync is not None and total_records == 0 and self._connection_dataset_id(connection) is None:
            diag_code = "CONNECTED_EMPTY_STORE"
            diag_fr = f"Boutique {provider_label} connectée et synchronisée, mais aucune donnée n'est présente dans la boutique."
            diag_en = f"{provider_label} store is connected and synced, but contains no records yet."
        else:
            diag_code = "MISSING_ARTIFACT"
            diag_fr = f"Les données synchronisées de {provider_label} doivent être actualisées."
            diag_en = f"{provider_label} synchronized data requires a refresh."

        return RetailSource(
            source_type="connector",
            source_id=connection.id,
            dataset_id=self._connection_dataset_id(connection),
            connection_id=connection.id,
            display_name=connection.display_name or connection.external_account_id,
            provider=connection.provider,
            status=status,
            last_synchronized_at=connection.last_successful_sync,
            active=bool(
                active
                and active.source_type == "connector"
                and active.connection_id == connection.id
            ),
            diagnostic_code=diag_code,
            diagnostic_message_fr=diag_fr,
            diagnostic_message_en=diag_en,
            entity_counts=counts,
            error_category=error_category,
        )

    @staticmethod
    def _dataset_source(
        dataset: Dataset,
        active: UserSourceSelection | RetailActiveSource | None,
    ) -> RetailSource:
        from pathlib import Path
        version = next((version for version in dataset.versions if version.is_current), None)
        unavailable = bool(version and version.artifact_path and not Path(version.artifact_path).is_file())
        row_count = int(getattr(dataset, "row_count", 0) or 0)
        if unavailable:
            diag_code = "MISSING_ARTIFACT"
            diag_fr = "Le fichier source d'origine n'est plus présent sur le stockage et doit être réimporté."
            diag_en = "The original source file is missing from storage and must be re-uploaded."
        elif dataset.status != DatasetStatus.READY:
            diag_code = f"DATASET_{dataset.status.value.upper()}"
            diag_fr = f"Le jeu de données '{dataset.name}' est à l'état {dataset.status.value}."
            diag_en = f"Dataset '{dataset.name}' is in state {dataset.status.value}."
        elif row_count == 0 and getattr(dataset, "row_count", None) is not None:
            diag_code = "EMPTY_DATASET"
            diag_fr = f"Le fichier '{dataset.name}' a été importé mais contient 0 ligne exploitable."
            diag_en = f"File '{dataset.name}' was imported but contains 0 usable rows."
        else:
            diag_code = "READY_DATASET"
            diag_fr = f"Fichier '{dataset.name}' prêt à l'analyse."
            diag_en = f"File '{dataset.name}' ready for analysis."
        return RetailSource(
            source_type="dataset",
            source_id=dataset.id,
            dataset_id=dataset.id,
            connection_id=None,
            display_name=dataset.name,
            provider=None,
            status="SOURCE_UNAVAILABLE" if unavailable else dataset.status.value,
            last_synchronized_at=dataset.uploaded_at,
            active=bool(
                active
                and active.source_type == "dataset"
                and active.dataset_id == dataset.id
            ),
            diagnostic_code=diag_code,
            diagnostic_message_fr=diag_fr,
            diagnostic_message_en=diag_en,
            entity_counts={"rows": row_count} if getattr(dataset, "row_count", None) is not None else None,
        )

    def get_workspace_selection(self, tenant: TenantContext) -> dict:
        """Retourne la configuration multi-sources actuelle de l'entreprise."""
        available = self.list_sources(tenant)
        active = self._session.scalar(
            select(RetailActiveSource).where(
                RetailActiveSource.company_id == tenant.company_id
            )
        )
        mode = "ALL"
        raw_selected_ids: set[str] = set()

        if active is not None and (active.source_type or "").upper() in ("ALL", "CUSTOM_SET", "SINGLE"):
            mode = active.source_type.upper()
            if mode == "ALL":
                raw_selected_ids = {
                    str(s.source_id) for s in available
                    if s.status.upper() != CommerceConnectionStatus.DISCONNECTED.value
                }
            elif mode == "CUSTOM_SET":
                raw_selected_ids = set(getattr(active, "selected_source_ids", None) or [])
            elif mode == "SINGLE":
                single_id = active.connection_id or active.dataset_id
                if not single_id and getattr(active, "selected_source_ids", None):
                    single_id = active.selected_source_ids[0]
                if single_id:
                    raw_selected_ids = {str(single_id)}
        else:
            raw_selected_ids = {
                str(s.source_id) for s in available
                if s.status.upper() != CommerceConnectionStatus.DISCONNECTED.value
            }

        items = []
        selected_items = []
        selected_ids_list = []
        for s in available:
            is_sel = str(s.source_id) in raw_selected_ids
            if mode == "ALL":
                is_sel = s.status.upper() != CommerceConnectionStatus.DISCONNECTED.value
            item = {
                "id": s.source_id,
                "source_type": s.source_type,
                "display_name": s.display_name,
                "provider": s.provider,
                "status": s.status,
                "enabled": s.enabled,
                "last_synchronized_at": s.last_synchronized_at,
                "is_selected": is_sel,
            }
            items.append(item)
            if is_sel:
                selected_items.append(item)
                selected_ids_list.append(s.source_id)

        return {
            "mode": mode,
            "selected_source_ids": selected_ids_list,
            "selected_sources": selected_items,
            "available_sources": items,
            "effective_count": len(selected_items),
        }

    def set_workspace_selection(
        self,
        tenant: TenantContext,
        *,
        mode: str,
        selected_source_ids: list[UUID],
    ) -> dict:
        """Met à jour le mode et la sélection multi-sources pour l'entreprise."""
        normalized_mode = (mode or "").strip().upper()
        if normalized_mode not in ("ALL", "CUSTOM_SET", "SINGLE", "NONE"):
            raise ValueError(
                f"Mode de sélection invalide: '{mode}'. Doit être 'ALL', 'CUSTOM_SET', 'SINGLE' ou 'NONE'."
            )

        available_sources = self.list_sources(tenant)
        available_by_id = {s.source_id: s for s in available_sources}

        # 1. Validation de cardinalité
        if normalized_mode == "SINGLE":
            if len(selected_source_ids) != 1:
                raise ValueError("Le mode SINGLE requiert exactement un identifiant de source sélectionné.")
        elif normalized_mode == "CUSTOM_SET":
            if len(selected_source_ids) < 1:
                raise ValueError("Le mode CUSTOM_SET requiert au moins un identifiant de source sélectionné.")

        # 2. Validation d'étanchéité multi-tenant & de déconnexion
        valid_selected_ids: list[UUID] = []
        if normalized_mode in ("SINGLE", "CUSTOM_SET"):
            for sid in selected_source_ids:
                if sid not in available_by_id:
                    # Vérifier si l'ID existe sur un autre tenant pour lever CrossTenantSourceAccessDenied
                    other_conn = self._session.get(CommerceConnection, sid)
                    other_ds = self._session.get(Dataset, sid)
                    if (other_conn and other_conn.company_id != tenant.company_id) or (
                        other_ds and other_ds.company_id != tenant.company_id
                    ):
                        raise CrossTenantSourceAccessDenied(
                            "Refus d'accès : la source demandée appartient à une autre entreprise."
                        )
                    if other_conn and other_conn.status.upper() == CommerceConnectionStatus.DISCONNECTED.value:
                        raise ValueError(
                            f"Impossible de sélectionner la source déconnectée '{other_conn.display_name or other_conn.external_account_id}'."
                        )
                    raise RetailSourceNotFound(f"Source avec l'identifiant '{sid}' introuvable.")

                source = available_by_id[sid]
                if source.status.upper() == CommerceConnectionStatus.DISCONNECTED.value:
                    raise ValueError(f"Impossible de sélectionner la source déconnectée '{source.display_name}'.")

                valid_selected_ids.append(sid)

        # 3. Persistance dans RetailActiveSource
        active = self._session.scalar(
            select(RetailActiveSource).where(
                RetailActiveSource.company_id == tenant.company_id
            )
        )
        if active is None:
            active = RetailActiveSource(
                company_id=tenant.company_id,
                source_type=normalized_mode,
            )
            self._session.add(active)

        active.source_type = normalized_mode
        active.selected_source_ids = [str(sid) for sid in valid_selected_ids]

        if normalized_mode == "SINGLE" and valid_selected_ids:
            target = available_by_id[valid_selected_ids[0]]
            active.connection_id = target.connection_id
            active.dataset_id = target.dataset_id
        else:
            active.connection_id = None
            active.dataset_id = None

        if tenant.user_id is not None:
            user_sel = self._user_selection(tenant)
            if normalized_mode == "NONE":
                if user_sel is None:
                    user_sel = UserSourceSelection(
                        company_id=tenant.company_id,
                        user_id=tenant.user_id,
                        source_type="none",
                    )
                    self._session.add(user_sel)
                user_sel.source_type = "none"
                user_sel.dataset_id = None
                user_sel.connection_id = None
            elif normalized_mode == "ALL":
                if user_sel is not None:
                    user_sel.source_type = "all"
                    user_sel.dataset_id = None
                    user_sel.connection_id = None
            elif normalized_mode == "SINGLE" and valid_selected_ids:
                target = available_by_id[valid_selected_ids[0]]
                if user_sel is not None:
                    user_sel.source_type = target.source_type
                    user_sel.dataset_id = target.dataset_id
                    user_sel.connection_id = target.connection_id
            elif normalized_mode == "CUSTOM_SET" and user_sel is not None:
                self._session.delete(user_sel)

        if normalized_mode in ("SINGLE", "CUSTOM_SET") and valid_selected_ids:
            for sid in valid_selected_ids:
                target = available_by_id[sid]
                self._ensure_source_state_enabled(
                    company_id=tenant.company_id,
                    source_type=target.source_type,
                    source_id=target.source_id,
                    dataset_id=target.dataset_id,
                    connection_id=target.connection_id,
                    commit=False,
                )

        self._session.commit()
        from backend.app.core.cache import tenant_cache

        tenant_cache.invalidate_tenant(tenant.company_id)
        return self.get_workspace_selection(tenant)