"""Dépendances FastAPI de l'import de datasets."""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

from fastapi import Depends
from sqlalchemy.orm import Session

from backend.app.config.settings import get_settings
from backend.app.database import get_db
from backend.app.dependencies.training import get_training_dispatcher
from backend.app.dependencies.ai_engine import get_ai_model_registry
from backend.app.repositories import SQLAlchemyModuleEntitlements
from backend.app.services.artifact_service import ArtifactService
from backend.app.services.audit_log_service import AuditLogService
from backend.app.services.automatic_company_dataset_ingestion_service import (
    AutomaticCompanyDatasetIngestionService,
)
from backend.app.services.capability_execution_gate import CapabilityExecutionGate
from backend.app.services.company_dataset_ingestion_service import CompanyDatasetIngestionService
from backend.app.services.data_import_policy import DataImportPolicy
from backend.app.services.dataset_cleaning_service import DatasetCleaningService
from backend.app.services.dataset_import_service import DatasetImportService
from backend.app.services.training_dispatcher import TrainingDispatcher
from modules.entitlements import ModuleAccessService
from shared.ai_engine.dataset_ingestion.storage import (
    DatasetStorage,
    LocalDatasetStorage,
    S3DatasetStorage,
)
from shared.ai_engine.registry.registry import ModelRegistry


def get_data_import_policy(db: Session = Depends(get_db)) -> DataImportPolicy:
    settings = get_settings()
    s3_storage: S3DatasetStorage | None = None
    s3_enabled = getattr(settings, "dataset_s3_enabled", False)
    if callable(s3_enabled):
        s3_enabled = s3_enabled()
    s3_bucket = getattr(settings, "dataset_s3_bucket", None)
    if s3_enabled and s3_bucket:
        local_fallback = LocalDatasetStorage(Path(settings.artifact_root) / "company_datasets")
        s3_storage = S3DatasetStorage(
            bucket=str(s3_bucket),
            access_key=settings.dataset_s3_access_key or "",
            secret_key=settings.dataset_s3_secret_key or "",
            endpoint_url=getattr(settings, "dataset_s3_endpoint_url", None),
            region=getattr(settings, "dataset_s3_region", "auto"),
            local_fallback=local_fallback,
        )
    return DataImportPolicy(db, Path(settings.artifact_root), s3_storage=s3_storage)


def get_dataset_import_service(
    db: Session = Depends(get_db),
    quota: DataImportPolicy = Depends(get_data_import_policy),
    model_registry: ModelRegistry = Depends(get_ai_model_registry),
) -> DatasetImportService:
    settings = get_settings()
    return DatasetImportService(
        session=db,
        artifacts=ArtifactService(Path(settings.artifact_root)),
        quota=quota,
        max_upload_bytes=settings.dataset_max_upload_mb * 1024 * 1024,
        model_registry=model_registry,
        audit_log=AuditLogService(db),
    )


def get_company_dataset_ingestion_service(
    db: Session = Depends(get_db),
    quota: DataImportPolicy = Depends(get_data_import_policy),
    dispatcher: TrainingDispatcher | None = Depends(get_training_dispatcher),
) -> CompanyDatasetIngestionService:
    return build_company_dataset_ingestion_service(db, quota=quota, dispatcher=dispatcher)


def build_company_dataset_ingestion_service(
    db: Session,
    *,
    quota: DataImportPolicy | None = None,
    dispatcher: TrainingDispatcher | None = None,
) -> CompanyDatasetIngestionService:
    """Same storage wiring as the route dependency, usable outside a request graph."""
    settings = get_settings()
    if quota is None:
        quota = get_data_import_policy(db)
    local_storage = LocalDatasetStorage(Path(settings.artifact_root) / "company_datasets")
    storage_status = getattr(settings, "dataset_storage_status", "LOCAL_PERSISTENCE")
    if storage_status == "STORAGE_CONFIGURATION_MISSING":
        logger.warning(
            "dataset_storage_configuration_incomplete: Paramètres DATASET_S3_* partiels détectés. "
            "Refus strict de basculement vers BACKUP_S3 pour préserver l'isolation des sauvegardes. "
            "Repli sécurisé sur LocalDatasetStorage."
        )

    s3_enabled = getattr(settings, "dataset_s3_enabled", False)
    if callable(s3_enabled):
        s3_enabled = s3_enabled()
    storage: DatasetStorage
    if s3_enabled:
        storage = S3DatasetStorage(
            bucket=settings.dataset_s3_bucket or "",
            access_key=settings.dataset_s3_access_key or "",
            secret_key=settings.dataset_s3_secret_key or "",
            endpoint_url=settings.dataset_s3_endpoint_url,
            region=settings.dataset_s3_region or "auto",
            local_fallback=local_storage,
        )
    else:
        # Strictly local_storage! Aucun fallback vers backup_s3 pour étanchéité absolue.
        storage = local_storage

    return AutomaticCompanyDatasetIngestionService(
        session=db,
        storage=storage,
        quota=quota,
        max_upload_bytes=settings.dataset_max_upload_mb * 1024 * 1024,
        dispatcher=dispatcher,
    )


def get_capability_execution_gate(
    db: Session = Depends(get_db),
    service: CompanyDatasetIngestionService = Depends(get_company_dataset_ingestion_service),
) -> CapabilityExecutionGate:
    return CapabilityExecutionGate(
        service,
        access=ModuleAccessService(SQLAlchemyModuleEntitlements(db)),
    )


def get_dataset_cleaning_service(
    service: CompanyDatasetIngestionService = Depends(get_company_dataset_ingestion_service),
) -> DatasetCleaningService:
    return DatasetCleaningService(service)
