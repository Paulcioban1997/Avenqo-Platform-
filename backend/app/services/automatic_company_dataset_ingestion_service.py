"""Automatic orchestration for the universal company-data pipeline.

Phase 26 deliberately kept ambiguous semantic mappings behind a manual review
state.  That is a safe foundation, but it is not the product experience Avenqo
wants: importing business data must continue automatically whenever ambiguity
is limited to optional/low-confidence columns.

This service layers production orchestration on top of the conservative
``CompanyDatasetIngestionService`` without weakening its core guarantees:

* EXACT/HIGH mappings remain accepted by the Phase 26 service.
* MEDIUM mappings are auto-accepted when they are type-compatible.
* LOW mappings are accepted only when the score is still strong enough and the
  mapper did not flag a semantic type incompatibility.
* UNRESOLVED/type-incompatible columns are ignored instead of blocking the
  whole dataset. They remain visible in mapping metadata for audit/manual
  correction later.
* A READY universal dataset is materialized as a canonical training CSV so the
  existing TrainingDispatcher can consume CSV/XLSX/JSON/Parquet imports through
  its proven training -> evaluation -> ModelRegistry -> activation pipeline.

The raw uploaded artifact is never overwritten. ``DatasetVersion.artifact_path``
continues to point at the original tenant-isolated file; ``Dataset.source`` is
updated to the generated training CSV only after the dataset is READY.
"""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Dataset, DatasetStatus, JobStatus, TrainingJob
from backend.app.services.company_dataset_ingestion_service import (
    CompanyDatasetIngestionService,
    InvalidMappingError,
)
from backend.app.services.data_import_policy import DataImportPolicy
from backend.app.services.dataset_relationship_service import DatasetRelationshipService
from backend.app.services.training_dispatcher import TrainingDispatcher
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_ingestion.column_mapper import MappingConfidence, MappingProvenance
from shared.ai_engine.dataset_ingestion.storage import DatasetStorage, LocalDatasetStorage

logger = logging.getLogger(__name__)


class AutomaticCompanyDatasetIngestionService(CompanyDatasetIngestionService):
    """Production wrapper that turns Phase 26 into a hands-off data pipeline."""

    _SAFE_LOW_SCORE = 0.70
    _AUTO_POLICY_VERSION = "automatic-business-data-v1"

    def __init__(
        self,
        session: Session,
        storage: DatasetStorage | LocalDatasetStorage,
        quota: DataImportPolicy,
        max_upload_bytes: int,
        dispatcher: TrainingDispatcher | None = None,
        dispatch_training: bool = True,
    ) -> None:
        super().__init__(
            session=session,
            storage=storage,
            quota=quota,
            max_upload_bytes=max_upload_bytes,
        )
        self._dispatcher = dispatcher
        self._dispatch_training = dispatch_training

    def upload(
        self,
        tenant: TenantContext,
        module_code: str,
        filename: str,
        content: bytes | Path,
    ) -> Dataset:
        dataset = super().upload(tenant, module_code, filename, content)

        try:
            dataset = self._hold_mapping_conflicts(tenant, dataset)
            dataset = self._resolve_mapping_without_blocking(tenant, dataset)
            if dataset.status == DatasetStatus.READY:
                dataset = self._finalize_automatic_pipeline(tenant, dataset)
        except Exception:
            # Importing company data must never be turned into a failed upload
            # merely because downstream automation could not complete. The raw
            # data and Phase 26 metadata remain persisted and diagnosable.
            logger.exception(
                "Automatic universal-data orchestration failed for company=%s dataset=%s",
                tenant.company_id,
                dataset.id,
            )

        return dataset

    def delete_if_exists(self, tenant: TenantContext, dataset_id: UUID) -> None:
        super().delete_if_exists(tenant, dataset_id)
        if self._dispatcher is not None:
            self._dispatcher.invalidate_dataset_models(tenant, dataset_id)

    def _hold_mapping_conflicts(
        self, tenant: TenantContext, dataset: Dataset
    ) -> Dataset:
        if dataset.mapping is None:
            return dataset
        payload = dict(dataset.mapping.mapping_json or {})
        accepted = dict(payload.get("accepted") or {})
        suggestions = {
            str(s.get("original_column")): s
            for s in payload.get("suggestions") or []
        }
        candidates = {
            column: str(suggestion["suggested_field"])
            for column, suggestion in suggestions.items()
            if suggestion.get("suggested_field")
            and suggestion.get("confidence") in {
                MappingConfidence.EXACT.value,
                MappingConfidence.HIGH.value,
                MappingConfidence.MEDIUM.value,
            }
        }
        conflicts = self._mapping_conflicts({**candidates, **accepted})
        if not conflicts:
            return dataset

        relationship_resolutions = DatasetRelationshipService(
            self._session
        ).resolve_mapping_conflicts(tenant, dataset, conflicts, self)
        resolved_by_field = {
            item.canonical_field: item for item in relationship_resolutions
        }
        provenance = dict(payload.get("provenance") or {})
        for conflict in conflicts:
            canonical = str(conflict.get("canonical_field") or "")
            cols = [str(c) for c in conflict.get("columns") or ()]
            relationship = resolved_by_field.get(canonical)
            if relationship is not None:
                winner = relationship.source_column
            else:
                cols.sort(
                    key=lambda c: (
                        float(suggestions.get(c, {}).get("score") or 0.0),
                        1 if c.lower().replace("_", "") == canonical.lower().replace("_", "") else 0,
                    ),
                    reverse=True,
                )
                winner = cols[0]
            for other in cols:
                if other != winner:
                    accepted.pop(other, None)
                    provenance.pop(other, None)
            accepted[winner] = canonical
            provenance[winner] = MappingProvenance.AUTO.value

        automatic = dict(payload.get("automatic_resolution") or {})
        dataset.mapping.mapping_json = {
            **payload,
            "accepted": accepted,
            "provenance": provenance,
            "required_confirmation": [],
            "automatic_resolution": {
                **automatic,
                "relationship_evidence": [
                    {
                        "canonical_field": item.canonical_field,
                        "source_column": item.source_column,
                        "peer_dataset_id": str(item.peer_dataset_id),
                        "peer_column": item.peer_column,
                        "overlap_ratio": item.overlap_ratio,
                        "confidence": item.confidence,
                    }
                    for item in relationship_resolutions
                ],
            },
        }
        dataset.mapping.approved = True
        dataset.status = DatasetStatus.READY
        self._session.add(dataset)
        self._session.commit()
        return dataset

    def submit_mapping(
        self,
        tenant: TenantContext,
        dataset_id: UUID,
        overrides: dict[str, str],
    ) -> Dataset:
        if len(set(overrides.values())) != len(overrides):
            raise InvalidMappingError(
                "Each canonical field can be assigned to only one source column."
            )
        dataset = self.get(tenant, dataset_id)
        payload = dict(dataset.mapping.mapping_json or {}) if dataset.mapping is not None else {}
        for conflict in payload.get("required_confirmation") or ():
            canonical = str(conflict.get("canonical_field") or "")
            columns = {str(column) for column in conflict.get("columns") or ()}
            selected = [column for column in overrides if column in columns]
            if canonical:
                selected = [
                    column for column in selected if overrides[column] == canonical
                ]
            if (canonical and len(selected) != 1) or (not canonical and not selected):
                raise InvalidMappingError(
                    f"Select a source column for '{canonical or 'a business concept'}'."
                )
        if dataset.mapping is not None and overrides:
            accepted = dict(payload.get("accepted") or {})
            provenance = dict(payload.get("provenance") or {})
            selected_fields = set(overrides.values())
            for column, canonical in tuple(accepted.items()):
                if canonical in selected_fields and column not in overrides:
                    accepted.pop(column)
                    provenance.pop(column, None)
            dataset.mapping.mapping_json = {
                **payload,
                "accepted": accepted,
                "provenance": provenance,
                "required_confirmation": [],
            }
        dataset = super().submit_mapping(tenant, dataset_id, overrides)
        return self._finalize_automatic_pipeline(tenant, dataset)

    def reconcile_existing(self, tenant: TenantContext) -> tuple[Dataset, ...]:
        datasets = tuple(
            self._session.scalars(
                select(Dataset).where(
                    Dataset.company_id == tenant.company_id,
                    Dataset.status.in_(
                        (DatasetStatus.MAPPING_REQUIRED, DatasetStatus.READY)
                    ),
                )
            ).all()
        )
        reconciled: list[Dataset] = []
        for dataset in datasets:
            if (
                dataset.status == DatasetStatus.READY
                and self._has_canonical_training_source(dataset)
                and self._is_pipeline_finalized(dataset)
            ):
                continue
            try:
                self.ensure_cleaning_artifacts(tenant, dataset)
                if dataset.status == DatasetStatus.MAPPING_REQUIRED:
                    self._refresh_mapping_suggestions(dataset)
                    resolved = self._resolve_mapping_without_blocking(tenant, dataset)
                else:
                    resolved = dataset
                if resolved.status == DatasetStatus.READY:
                    resolved = self._finalize_automatic_pipeline(tenant, resolved)
                reconciled.append(resolved)
            except Exception:
                logger.exception(
                    "Existing dataset reconciliation failed for company=%s dataset=%s",
                    tenant.company_id,
                    dataset.id,
                )
        return tuple(reconciled)

    def _has_canonical_training_source(self, dataset: Dataset) -> bool:
        current_version = next((item for item in dataset.versions if item.is_current), None)
        if current_version is None or not current_version.artifact_path:
            return False
        prepared = self._storage.prepared_path(
            dataset.company_id, dataset.id, current_version.version_number
        )
        metadata = self._storage.metadata_path(
            dataset.company_id, dataset.id, current_version.version_number
        )
        expected = prepared.parent / "training.csv"
        try:
            return (
                expected.is_file()
                and prepared.is_file()
                and metadata.is_file()
                and Path(dataset.source).resolve() == expected.resolve()
            )
        except (OSError, TypeError):
            return False

    @staticmethod
    def _is_pipeline_finalized(dataset: Dataset) -> bool:
        if dataset.mapping is None:
            return False
        automatic = dict(
            dataset.mapping.mapping_json.get("automatic_resolution") or {}
        )
        return bool(automatic.get("pipeline_finalized"))

    def _refresh_mapping_suggestions(self, dataset: Dataset) -> None:
        if dataset.mapping is None:
            return
        rows = self._reload_current_version_rows(dataset)
        columns = tuple(dict.fromkeys(key for row in rows for key in row)) if rows else ()
        suggestions = self._mapper.suggest(columns, rows)
        accepted = {
            item.original_column: item.suggested_field
            for item in suggestions
            if item.confidence in {MappingConfidence.EXACT, MappingConfidence.HIGH}
            and item.suggested_field is not None
        }
        dataset.mapping.mapping_json = {
            "suggestions": [self._suggestion_to_dict(item) for item in suggestions],
            "accepted": accepted,
            "provenance": {column: MappingProvenance.AUTO.value for column in accepted},
        }
        dataset.mapping.approved = False
        self._session.add(dataset)
        self._session.commit()

    def _resolve_mapping_without_blocking(
        self,
        tenant: TenantContext,
        dataset: Dataset,
    ) -> Dataset:
        """Finalize a MAPPING_REQUIRED dataset using only safe automatic choices.

        Ambiguous columns that cannot be resolved safely are deliberately left
        unmapped. They do not prevent cleaning/profiling/readiness for the
        columns that Avenqo *does* understand.
        """

        if dataset.status != DatasetStatus.MAPPING_REQUIRED or dataset.mapping is None:
            return dataset

        payload = dict(dataset.mapping.mapping_json or {})
        accepted = dict(payload.get("accepted") or {})
        provenance = dict(payload.get("provenance") or {})
        suggestions = list(payload.get("suggestions") or [])
        auto_added: list[str] = []
        ignored: list[str] = []

        conflicts = self._mapping_conflicts(accepted)
        relationship_resolutions = DatasetRelationshipService(
            self._session
        ).resolve_mapping_conflicts(tenant, dataset, conflicts, self)
        resolved_by_field = {
            item.canonical_field: item for item in relationship_resolutions
        }
        for conflict in conflicts:
            resolution = resolved_by_field.get(str(conflict.get("canonical_field") or ""))
            if resolution is None:
                continue
            for column in conflict.get("columns") or ():
                if column != resolution.source_column:
                    accepted.pop(str(column), None)
                    provenance.pop(str(column), None)
                    ignored.append(str(column))
        conflicts = self._mapping_conflicts(accepted)
        if conflicts:
            # Auto-resolve remaining conflicts by keeping the column with highest confidence
            def _col_confidence(c: str) -> float:
                for s in suggestions:
                    if str(s.get("original_column")) == c:
                        return float(s.get("confidence_score") or 0.0)
                return 0.0

            for conflict in conflicts:
                cols = list(conflict.get("columns") or [])
                cols.sort(key=_col_confidence, reverse=True)
                winner = cols[0]
                for loser in cols[1:]:
                    accepted.pop(loser, None)
                    provenance.pop(loser, None)
                    ignored.append(loser)

        used_canonical_fields = set(accepted.values())
        for suggestion in suggestions:
            original = str(suggestion.get("original_column") or "")
            canonical = suggestion.get("suggested_field")
            if not original or not canonical or original in accepted:
                continue

            if self._should_auto_accept(suggestion) and canonical not in used_canonical_fields:
                accepted[original] = canonical
                provenance[original] = MappingProvenance.AUTO.value
                used_canonical_fields.add(canonical)
                auto_added.append(original)
            else:
                ignored.append(original)

        # Assign a brand-new dict so SQLAlchemy JSON mutation tracking sees the
        # change reliably on both SQLite tests and PostgreSQL production.
        dataset.mapping.mapping_json = {
            **payload,
            "accepted": accepted,
            "provenance": provenance,
            "ignored_optional_columns": sorted(set(ignored)),
            "automatic_resolution": {
                "policy": self._AUTO_POLICY_VERSION,
                "auto_added_columns": sorted(set(auto_added)),
                "ignored_columns": sorted(set(ignored)),
                "relationship_evidence": [
                    {
                        "canonical_field": item.canonical_field,
                        "source_column": item.source_column,
                        "peer_dataset_id": str(item.peer_dataset_id),
                        "peer_column": item.peer_column,
                        "overlap_ratio": item.overlap_ratio,
                        "confidence": item.confidence,
                    }
                    for item in relationship_resolutions
                ],
            },
        }

        # submit_mapping with no manual overrides reuses the accepted AUTO map,
        # performs non-destructive cleaning + quality + prepared storage, marks
        # the mapping approved, and moves the dataset to READY.
        return super().submit_mapping(tenant, dataset.id, {})

    @staticmethod
    def _mapping_conflicts(accepted: dict[str, str]) -> list[dict[str, Any]]:
        columns_by_field: dict[str, list[str]] = {}
        for column, canonical in accepted.items():
            columns_by_field.setdefault(canonical, []).append(column)
        return [
            {"canonical_field": canonical, "columns": sorted(columns)}
            for canonical, columns in sorted(columns_by_field.items())
            if len(columns) > 1
        ]

    def _finalize_automatic_pipeline(
        self,
        tenant: TenantContext,
        dataset: Dataset,
    ) -> Dataset:
        dataset = self._materialize_canonical_training_source(tenant, dataset)
        DatasetRelationshipService(self._session).refresh_for_dataset(tenant, dataset, self)
        if self._dispatch_training_safely(tenant, dataset) and dataset.mapping is not None:
            payload = dict(dataset.mapping.mapping_json or {})
            automatic = dict(payload.get("automatic_resolution") or {})
            dataset.mapping.mapping_json = {
                **payload,
                "automatic_resolution": {
                    **automatic,
                    "pipeline_finalized": True,
                },
            }
            self._session.add(dataset)
            self._session.commit()
        return dataset

    @classmethod
    def _should_auto_accept(cls, suggestion: dict[str, Any]) -> bool:
        confidence = str(suggestion.get("confidence") or "").lower()
        score = float(suggestion.get("score") or 0.0)
        reason = str(suggestion.get("reason") or "").lower()

        if confidence == MappingConfidence.MEDIUM.value:
            # By construction SemanticColumnMapper only emits MEDIUM after the
            # semantic type compatibility guard has passed.
            return True

        if confidence == MappingConfidence.LOW.value:
            # LOW can mean either "weaker name similarity but compatible type"
            # or "strong name but incompatible semantic type". Never automate
            # the second case.
            incompatible = "incompatible" in reason or "incompatib" in reason
            return score >= cls._SAFE_LOW_SCORE and not incompatible

        return False

    def _materialize_canonical_training_source(
        self,
        tenant: TenantContext,
        dataset: Dataset,
    ) -> Dataset:
        """Create a CSV training artifact usable by the existing AI pipeline.

        Original columns are preserved and canonical aliases are added beside
        them. This keeps all information available while guaranteeing that the
        existing TaskResolution/TargetResolution/TrainingDispatcher stack can
        see standard business fields regardless of the company's source names
        or original file format.
        """

        prepared = super().get_prepared_dataset(tenant, dataset.id)
        rows = self._canonicalize_rows(list(prepared.rows), prepared.canonical_columns)
        if not rows:
            return dataset

        current_version = next((v for v in dataset.versions if v.is_current), None)
        if current_version is None or not current_version.artifact_path:
            return dataset

        raw_path = Path(current_version.artifact_path)
        prepared_dir = raw_path.parent.parent / "prepared"
        prepared_dir.mkdir(parents=True, exist_ok=True)
        destination = prepared_dir / "training.csv"

        fieldnames = list(dict.fromkeys(key for row in rows for key in row.keys()))
        temporary_path: Path | None = None
        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="",
                dir=prepared_dir,
                delete=False,
            ) as temporary:
                writer = csv.DictWriter(temporary, fieldnames=fieldnames, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
                temporary.flush()
                temporary_path = Path(temporary.name)
            temporary_path.replace(destination)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

        # Keep the raw original in DatasetVersion.artifact_path. Downstream AI
        # jobs read Dataset.source, so point that field at the canonical CSV.
        dataset.source = str(destination)
        self._session.add(dataset)
        self._session.commit()
        return dataset

    @staticmethod
    def _canonicalize_rows(
        rows: list[dict[str, Any]],
        mapping: dict[str, str],
    ) -> list[dict[str, Any]]:
        canonicalized: list[dict[str, Any]] = []
        for row in rows:
            output = dict(row)
            for original_column, canonical_field in mapping.items():
                if original_column in row and canonical_field not in output:
                    output[canonical_field] = row[original_column]
            canonicalized.append(output)
        return canonicalized

    def _dispatch_training_safely(self, tenant: TenantContext, dataset: Dataset) -> bool:
        if not self._dispatch_training:
            return True
        current_version = next(
            (version for version in dataset.versions if version.is_current),
            None,
        )
        if current_version is None:
            return False
        blocking_job = self._session.scalar(
            select(TrainingJob.id).where(
                TrainingJob.company_id == tenant.company_id,
                TrainingJob.dataset_id == dataset.id,
                TrainingJob.status.in_((JobStatus.PENDING, JobStatus.RUNNING)),
            )
        )
        if blocking_job is not None:
            return True
        processed_generation = self._session.scalar(
            select(TrainingJob.id).where(
                TrainingJob.company_id == tenant.company_id,
                TrainingJob.dataset_id == dataset.id,
                TrainingJob.dataset_generation == current_version.version_number,
                TrainingJob.status == JobStatus.COMPLETED,
            )
        )
        if processed_generation is not None:
            return True
        try:
            if self._dispatcher is None:
                return False
            self._dispatcher.dispatch(
                tenant,
                dataset,
                dataset_generation=current_version.version_number,
            )
            return True
        except Exception:
            # The upload is already READY. A scheduler/training outage must be
            # observable in logs but must not send the customer back to a
            # manual mapping screen or destroy their imported data.
            logger.exception(
                "Automatic training dispatch failed for company=%s dataset=%s",
                tenant.company_id,
                dataset.id,
            )
            return False
