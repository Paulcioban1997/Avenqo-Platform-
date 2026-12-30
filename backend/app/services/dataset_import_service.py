"""Importe et profile les datasets sans entraîner de modèle."""

from collections import Counter
from collections.abc import Sequence
import csv
from datetime import datetime
from io import StringIO
from pathlib import Path
import shutil
from uuid import UUID, uuid4

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from backend.app.models import (
    CommerceConnection,
    ConnectorDatasetEvaluation,
    DataQualityReport,
    Dataset,
    DatasetProfile,
    DatasetRelationship,
    DatasetStatus,
    DatasetVersion,
    DatasetVersionStatus,
    Mapping,
    NormalizedCommerceRecord,
    RetailActiveSource,
    RetailSourceState,
    TrainingJob,
    UserSourceSelection,
)
from backend.app.services.artifact_service import ArtifactService
from backend.app.services.audit_log_service import AuditLogService
from backend.app.services.data_import_policy import DataImportPolicy
from modules.catalog import MODULES_BY_CODE
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_management.service import DatasetManagementService
from shared.ai_engine.registry.registry import ModelRegistry
from shared.ai_engine.schema_detection.detector import SchemaDetector
from shared.ai_engine.versioning.service import invalidate_dataset_versions


class DatasetImportError(ValueError):
    """Signale un fichier vide, invalide ou non supporté."""


class DatasetNotFoundError(ValueError):
    """Masque aussi les datasets appartenant à un autre tenant."""


class DatasetAccessDeniedError(ValueError):
    """Signale une tentative de suppression d'un dataset d'un autre tenant."""


class DatasetImportService:
    """Valide, stocke, profile et persiste un CSV pour un tenant."""

    def __init__(
        self,
        session: Session,
        artifacts: ArtifactService,
        quota: DataImportPolicy,
        max_upload_bytes: int,
        model_registry: ModelRegistry | None = None,
        audit_log: AuditLogService | None = None,
    ) -> None:
        self._session = session
        self._artifacts = artifacts
        self._quota = quota
        self._max_upload_bytes = max_upload_bytes
        self._model_registry = model_registry
        self._audit_log = audit_log

    def import_csv(
        self,
        tenant: TenantContext,
        module_code: str,
        filename: str,
        content: bytes | Path,
    ) -> Dataset:
        if module_code not in MODULES_BY_CODE:
            raise DatasetImportError("Module Avenqo inconnu")
        self._quota.check_dataset_quota(tenant)
        incoming_len = content.stat().st_size if isinstance(content, Path) else (len(content) if content else 0)
        self._quota.check_storage_quota(tenant, incoming_bytes=incoming_len)
        if not filename.lower().endswith(".csv"):
            raise DatasetImportError("Seuls les fichiers CSV sont acceptés à cette étape")
        max_upload_bytes = self._quota.max_upload_bytes(tenant, self._max_upload_bytes)
        if incoming_len == 0 or incoming_len > max_upload_bytes:
            raise DatasetImportError("Fichier vide ou taille maximale dépassée")
        _STREAM_PROFILE_LIMIT_ROWS = 50000
        sample_rows: list[dict] = []
        total_rows = 0
        seen_hashes: set[int] = set()
        duplicate_rows_stream = 0
        fieldnames: list[str] = []
        try:
            if isinstance(content, Path):
                fh = open(content, "r", encoding="utf-8-sig", newline="")
            else:
                fh = StringIO(content.decode("utf-8-sig"))
            with fh as f:
                reader = csv.DictReader(f)
                fieldnames = list(reader.fieldnames or [])
                for row in reader:
                    total_rows += 1
                    if len(sample_rows) < _STREAM_PROFILE_LIMIT_ROWS:
                        sample_rows.append(row)
                    # Bounded duplicate tracking for exact rows up to 200k rows
                    if total_rows <= 200_000:
                        row_h = hash(tuple(sorted((k, v) for k, v in row.items())))
                        if row_h in seen_hashes:
                            duplicate_rows_stream += 1
                        else:
                            seen_hashes.add(row_h)
        except (UnicodeDecodeError, csv.Error) as exc:
            raise DatasetImportError("CSV invalide ou encodage non supporté") from exc
        if total_rows == 0 or not fieldnames:
            raise DatasetImportError("Le CSV doit contenir un en-tête et au moins une ligne")

        normalized = [{key: self._coerce(value) for key, value in row.items()} for row in sample_rows]
        report = SchemaDetector().detect(normalized)
        validation = DatasetManagementService.validate_rows(normalized)
        actual_row_count = total_rows
        actual_dup_count = duplicate_rows_stream if total_rows > _STREAM_PROFILE_LIMIT_ROWS else report.duplicate_count
        missing_values = sum(field.missing_count for field in report.fields)
        total_cells = max(report.row_count * len(report.fields), 1)
        # Exact duplicate rows count once each — do not multiply by column count
        # (that previously crushed line-item datasets such as Superstore).
        error_cells = missing_values + report.duplicate_count
        quality_score = max(0.0, round(1 - error_cells / total_cells, 4))
        dataset_id = uuid4()
        artifact_path: Path | None = None
        try:
            artifact_path = self._artifacts.save_dataset(
                tenant,
                dataset_id,
                filename,
                content,
            )
            schema_json = [
                {
                    "name": field.name,
                    "inferred_type": field.inferred_type,
                    "nullable": field.nullable,
                    "missing_count": field.missing_count,
                    "distinct_count": field.distinct_count,
                }
                for field in report.fields
            ]
            numerical = sum(
                field.inferred_type in {"integer", "number"} for field in report.fields
            )
            dataset = Dataset(
                id=dataset_id,
                company_id=tenant.company_id,
                name=Path(filename).name,
                type="csv",
                source=str(artifact_path),
                rows_count=actual_row_count,
                columns_count=len(report.fields),
                status=DatasetStatus.VALIDATED,
            )
            dataset.profile = DatasetProfile(
                module_code=module_code,
                numerical_columns=numerical,
                categorical_columns=len(report.fields) - numerical,
                schema_json={"columns": schema_json},
                distribution_json=self._distributions(normalized, report.fields),
            )
            dataset.quality_report = DataQualityReport(
                duplicates=actual_dup_count,
                missing_values=missing_values,
                invalid_dates=0,
                negative_values=self._negative_values(normalized),
                quality_score=quality_score,
            )
            version_record = DatasetVersion(
                dataset_id=dataset.id,
                version_number=1,
                name=f"{Path(filename).stem}-v1",
                status=DatasetVersionStatus.READY,
                is_current=True,
                file_name=filename,
                artifact_path=str(artifact_path),
                row_count=actual_row_count,
                column_count=len(report.fields),
                checksum=DatasetManagementService.build_version_record(
                    dataset_id=str(dataset.id),
                    version_number=1,
                    module_code=module_code,
                    filename=filename,
                    source_uri=str(artifact_path),
                    content=content,
                    metadata={
                        "validation_status": validation.status.value,
                        "quality_score": quality_score,
                        "sampled_rows": len(sample_rows),
                        "total_rows": actual_row_count,
                    },
                ).checksum,
            )
            dataset.versions = [version_record]
            self._session.add(dataset)
            self._session.commit()
            from backend.app.core.cache import tenant_cache

            tenant_cache.invalidate_tenant(tenant.company_id)
            return dataset
        except Exception:
            self._session.rollback()
            if artifact_path is not None:
                self._artifacts.delete(artifact_path)
            raise

    def list(self, tenant: TenantContext) -> list[Dataset]:
        return list(self._session.scalars(
            select(Dataset)
            .where(Dataset.company_id == tenant.company_id)
            .order_by(Dataset.uploaded_at.desc())
        ))

    def get(self, tenant: TenantContext, dataset_id: UUID) -> Dataset:
        dataset = self._session.scalar(select(Dataset).where(
            Dataset.id == dataset_id,
            Dataset.company_id == tenant.company_id,
        ))
        if dataset is None:
            raise DatasetNotFoundError("Dataset introuvable")
        return dataset

    def delete(
        self,
        tenant: TenantContext,
        dataset_id: UUID,
        *,
        actor_user_id: UUID | None = None,
    ) -> None:
        self.delete_many(
            tenant,
            [dataset_id],
            actor_user_id=actor_user_id,
        )

    def delete_many(
        self,
        tenant: TenantContext,
        dataset_ids: Sequence[UUID],
        *,
        actor_user_id: UUID | None = None,
    ) -> Sequence[UUID]:
        """Supprime atomiquement des datasets et leurs données dérivées tenant-scoped."""

        unique_ids = list(dict.fromkeys(dataset_ids))
        if not unique_ids:
            return []
        datasets = list(
            self._session.scalars(
                select(Dataset).where(
                    Dataset.id.in_(unique_ids),
                    Dataset.company_id == tenant.company_id,
                ).with_for_update()
            )
        )
        found_ids = {dataset.id for dataset in datasets}
        if found_ids != set(unique_ids):
            existing_ids = set(
                self._session.scalars(
                    select(Dataset.id).where(Dataset.id.in_(unique_ids))
                )
            )
            if existing_ids - found_ids:
                raise DatasetAccessDeniedError("Accès interdit à ce dataset")
            raise DatasetNotFoundError("Dataset introuvable")

        artifact_roots = {
            root
            for dataset in datasets
            for root in self._dataset_artifact_roots(dataset)
        }
        linked_connections = []
        connector_metadata: dict[UUID, list[dict[str, str]]] = {
            dataset_id: [] for dataset_id in unique_ids
        }
        for connection in self._session.scalars(
            select(CommerceConnection).where(
                CommerceConnection.company_id == tenant.company_id
            ).with_for_update()
        ):
            references = dict(connection.dataset_ids or {})
            matching_keys = {
                key
                for key, value in references.items()
                if self._reference_matches(value, found_ids)
            }
            if not matching_keys:
                continue
            connection.dataset_ids = {
                key: value
                for key, value in references.items()
                if key not in matching_keys
            }
            connection.sync_cursor = {}
            connection.records_processed = 0
            connection.current_entity = None
            linked_connections.append(connection)
            for dataset_id in found_ids:
                if any(
                    self._reference_matches(value, {dataset_id})
                    for value in references.values()
                ):
                    connector_metadata[dataset_id].append(
                        {
                            "connection_id": str(connection.id),
                            "provider": connection.provider,
                        }
                    )

        try:
            # Nettoyage transactionnel complet et ordonné des tables dépendantes
            # pour ce tenant uniquement, avant suppression du Dataset.
            self._session.execute(
                delete(TrainingJob).where(
                    TrainingJob.dataset_id.in_(unique_ids),
                    TrainingJob.company_id == tenant.company_id,
                )
            )
            self._session.execute(
                delete(ConnectorDatasetEvaluation).where(
                    ConnectorDatasetEvaluation.dataset_id.in_(unique_ids),
                    ConnectorDatasetEvaluation.company_id == tenant.company_id,
                )
            )
            self._session.execute(
                delete(DatasetRelationship).where(
                    or_(
                        DatasetRelationship.left_dataset_id.in_(unique_ids),
                        DatasetRelationship.right_dataset_id.in_(unique_ids),
                    ),
                    DatasetRelationship.company_id == tenant.company_id,
                )
            )
            for connection in linked_connections:
                self._session.execute(
                    delete(NormalizedCommerceRecord).where(
                        NormalizedCommerceRecord.company_id == tenant.company_id,
                        NormalizedCommerceRecord.connection_id == connection.id,
                    )
                )
                self._session.execute(
                    delete(RetailActiveSource).where(
                        RetailActiveSource.company_id == tenant.company_id,
                        RetailActiveSource.connection_id == connection.id,
                    )
                )
                self._session.execute(
                    delete(UserSourceSelection).where(
                        UserSourceSelection.company_id == tenant.company_id,
                        UserSourceSelection.connection_id == connection.id,
                    )
                )
                self._session.execute(
                    delete(RetailSourceState).where(
                        RetailSourceState.company_id == tenant.company_id,
                        RetailSourceState.connection_id == connection.id,
                    )
                )
            self._session.execute(
                delete(RetailActiveSource).where(
                    RetailActiveSource.company_id == tenant.company_id,
                    RetailActiveSource.dataset_id.in_(unique_ids),
                )
            )
            self._session.execute(
                delete(UserSourceSelection).where(
                    UserSourceSelection.company_id == tenant.company_id,
                    UserSourceSelection.dataset_id.in_(unique_ids),
                )
            )
            self._session.execute(
                delete(RetailSourceState).where(
                    RetailSourceState.company_id == tenant.company_id,
                    RetailSourceState.dataset_id.in_(unique_ids),
                )
            )
            deleted_id_strings = {str(uid) for uid in unique_ids} | {
                str(conn.id) for conn in linked_connections
            }
            active_ws = self._session.scalar(
                select(RetailActiveSource).where(
                    RetailActiveSource.company_id == tenant.company_id
                )
            )
            if active_ws is not None and getattr(active_ws, "selected_source_ids", None):
                remaining = [
                    sid for sid in active_ws.selected_source_ids if str(sid) not in deleted_id_strings
                ]
                if len(remaining) != len(active_ws.selected_source_ids):
                    if not remaining and (active_ws.source_type or "").upper() in ("SINGLE", "CUSTOM_SET"):
                        self._session.delete(active_ws)
                    else:
                        active_ws.selected_source_ids = remaining
            self._session.execute(
                delete(DatasetProfile).where(
                    DatasetProfile.dataset_id.in_(unique_ids)
                )
            )
            self._session.execute(
                delete(DataQualityReport).where(
                    DataQualityReport.dataset_id.in_(unique_ids)
                )
            )
            self._session.execute(
                delete(Mapping).where(
                    Mapping.dataset_id.in_(unique_ids)
                )
            )
            self._session.execute(
                delete(DatasetVersion).where(
                    DatasetVersion.dataset_id.in_(unique_ids)
                )
            )
            for dataset in datasets:
                self._session.delete(dataset)
            if actor_user_id is not None and self._audit_log is not None:
                for dataset_id in unique_ids:
                    connectors = connector_metadata[dataset_id]
                    self._audit_log.record(
                        actor_user_id=actor_user_id,
                        action="dataset_deleted",
                        target_type="dataset",
                        target_id=str(dataset_id),
                        company_id=tenant.company_id,
                        metadata={
                            "result": "success",
                            "source_type": "synchronized" if connectors else "uploaded",
                            "connectors": connectors,
                        },
                        commit=False,
                    )
            self._session.commit()
            from backend.app.core.cache import tenant_cache

            tenant_cache.invalidate_tenant(tenant.company_id)
        except Exception:
            self._session.rollback()
            raise

        if self._model_registry is not None:
            for dataset_id in unique_ids:
                invalidate_dataset_versions(self._model_registry, tenant, str(dataset_id))

        for root in artifact_roots:
            shutil.rmtree(root, ignore_errors=True)
        return unique_ids

    @staticmethod
    def _reference_matches(value: object, dataset_ids: set[UUID]) -> bool:
        try:
            return UUID(str(value)) in dataset_ids
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _dataset_artifact_roots(dataset: Dataset) -> set[Path]:
        raw_paths = [dataset.source]
        raw_paths.extend(
            version.artifact_path
            for version in dataset.versions
            if version.artifact_path
        )
        roots: set[Path] = set()
        expected_dataset = str(dataset.id)
        expected_company = str(dataset.company_id)

        for raw_path in raw_paths:
            if not raw_path:
                continue
            path = Path(raw_path).resolve()
            for parent in (path, *path.parents):
                if parent.name != expected_dataset:
                    continue
                datasets_dir = parent.parent
                company_dir = datasets_dir.parent
                if datasets_dir.name == "datasets" and company_dir.name == expected_company:
                    roots.add(parent)
                break
        return roots

    @staticmethod
    def _coerce(value: str | None) -> object:
        if value is None or not value.strip():
            return None
        stripped = value.strip()
        lowered = stripped.lower()
        if lowered in {"true", "false"}:
            return lowered == "true"
        try:
            return int(stripped)
        except ValueError:
            pass
        try:
            return float(stripped)
        except ValueError:
            pass
        try:
            return datetime.fromisoformat(stripped)
        except ValueError:
            return stripped

    @staticmethod
    def _distributions(rows, fields) -> dict[str, dict[str, int]]:
        return {
            field.name: dict(Counter(
                "<missing>" if row.get(field.name) is None else str(row.get(field.name))
                for row in rows
            ).most_common(20))
            for field in fields
        }

    @staticmethod
    def _negative_values(rows) -> int:
        return sum(
            isinstance(value, (int, float)) and not isinstance(value, bool) and value < 0
            for row in rows
            for value in row.values()
        )
