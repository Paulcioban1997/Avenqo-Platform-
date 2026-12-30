"""Routes minces d'import et de consultation des datasets."""

import logging
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from backend.app.config.settings import get_settings
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.schemas.retail_sources import RetailSourceResponse, RetailSourceSelectionRequest
from backend.app.services.retail_source_service import RetailSourceNotFound, RetailSourceService
from backend.app.dependencies.datasets import (
    get_capability_execution_gate,
    get_company_dataset_ingestion_service,
    get_data_import_policy,
    get_dataset_cleaning_service,
    get_dataset_import_service,
)
from backend.app.dependencies.training import get_training_dispatcher
from backend.app.models import DatasetStatus, JobStatus
from backend.app.schemas.company_datasets import (
    CapabilityDatasetResponse,
    CapabilityReadinessResponse,
    ColumnMappingSuggestionResponse,
    ColumnProfileResponse,
    CompanyDatasetProfileResponse,
    CompanyDatasetUploadResponse,
    DatasetCleaningDetailResponse,
    DatasetReconciliationResponse,
    MappingOverrideRequest,
    MappingOverrideResponse,
)
from backend.app.schemas.datasets import (
    DatasetDeleteSelectionRequest,
    DatasetDeleteSelectionResponse,
    DatasetResponse,
)
from backend.app.services.capability_execution_gate import CapabilityExecutionGate
from backend.app.services.company_dataset_ingestion_service import (
    CompanyDatasetIngestionService,
    DatasetNotFoundError as CompanyDatasetNotFoundError,
    InvalidMappingError,
)
from backend.app.services.data_import_policy import (
    DataImportFileTooLargeError,
    DataImportPolicy,
    DataImportQuotaExceeded,
    DataImportStorageUnavailableError,
)
from backend.app.services.upload_streaming import spool_progressive_upload
from backend.app.services.dataset_cleaning_service import (
    DatasetCleaningService,
    DatasetNotReadyForExport,
    DatasetSourceUnavailable,
    UnsupportedDatasetExport,
)
from backend.app.services.dataset_export_service import (
    DatasetExportPermissionError,
    DatasetExportService,
)
from backend.app.services.dataset_quality_recompute_service import (
    DatasetQualityRecomputeService,
)
from backend.app.services.dataset_import_service import (
    DatasetAccessDeniedError,
    DatasetImportError,
    DatasetImportService,
    DatasetNotFoundError,
)
from backend.app.services.training_dispatcher import TrainingDispatcher
from modules.entitlements import ModuleAccessDenied
from shared.ai_engine.capability_dataset.exceptions import CapabilityNotReady, UnknownCapability
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_ingestion.exceptions import DatasetIngestionError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/datasets", tags=["datasets"])


def require_dataset_read(
    identity: CurrentIdentity = Depends(get_current_identity),
) -> CurrentIdentity:
    from backend.app.core.permission_grants import effective_permissions

    if not {"data:read", "data:manage"}.intersection(effective_permissions(identity.user)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission insuffisante",
        )
    return identity


def require_dataset_manage(
    identity: CurrentIdentity = Depends(get_current_identity),
) -> CurrentIdentity:
    from backend.app.core.permission_grants import effective_permissions

    if "data:manage" not in set(effective_permissions(identity.user)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission insuffisante",
        )
    return identity


def get_dataset_quality_service(
    ingestion: CompanyDatasetIngestionService = Depends(get_company_dataset_ingestion_service),
) -> DatasetQualityRecomputeService:
    return DatasetQualityRecomputeService(ingestion)


@router.post("/quality/recompute")
def recompute_company_dataset_quality(
    dry_run: bool = Query(default=False),
    tenant: TenantContext = Depends(get_tenant_context),
    _: CurrentIdentity = Depends(require_dataset_manage),
    service: DatasetQualityRecomputeService = Depends(get_dataset_quality_service),
) -> dict[str, object]:
    """Recompute the quality pillars of every dataset of the caller's company.

    Idempotent and non-destructive: original files are never modified.
    """
    results = service.recompute_company(tenant, apply=not dry_run)
    return {
        "dry_run": dry_run,
        "count": len(results),
        "results": [item.to_dict() for item in results],
    }


@router.get("/{dataset_id}/quality")
def get_dataset_quality_explanation(
    dataset_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    _: CurrentIdentity = Depends(require_dataset_read),
    service: DatasetQualityRecomputeService = Depends(get_dataset_quality_service),
) -> dict[str, object]:
    """Quality / completeness / coverage / freshness, each explained (language-neutral codes)."""
    try:
        return service.explain(tenant, dataset_id)
    except CompanyDatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatasetIngestionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/{dataset_id}/quality/recompute")
def recompute_dataset_quality(
    dataset_id: UUID,
    dry_run: bool = Query(default=False),
    tenant: TenantContext = Depends(get_tenant_context),
    _: CurrentIdentity = Depends(require_dataset_manage),
    service: DatasetQualityRecomputeService = Depends(get_dataset_quality_service),
) -> dict[str, object]:
    try:
        result = service.recompute(tenant, dataset_id, apply=not dry_run)
    except CompanyDatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"dry_run": dry_run, **result.to_dict()}


@router.get("/sources", response_model=list[RetailSourceResponse])
def company_data_sources(
    identity: CurrentIdentity = Depends(require_dataset_read),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> list[RetailSourceResponse]:
    """Company files and commerce sources for anyone allowed to read this tenant's data."""
    del identity
    return [
        RetailSourceResponse.model_validate(source, from_attributes=True)
        for source in RetailSourceService(db).list_sources(tenant)
    ]


@router.get("/sources/context")
def company_data_source_context(
    identity: CurrentIdentity = Depends(require_dataset_read),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    data_mode: str | None = Query(default=None, pattern="^(global|live|history)$"),
) -> dict:
    del identity
    context = RetailSourceService(db).context(tenant)
    from backend.app.services.source_module_bridge import SourceModuleBridgeService

    bridge = SourceModuleBridgeService(db).resolve(tenant, data_mode=data_mode)
    return {
        **context,
        "sources": [
            RetailSourceResponse.model_validate(source, from_attributes=True).model_dump(mode="json")
            for source in context["sources"]
        ],
        "source_module_bridge": bridge.as_dict(),
    }


@router.get("/sources/module-links")
def company_source_module_links(
    identity: CurrentIdentity = Depends(require_dataset_read),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    data_mode: str | None = Query(default=None, pattern="^(global|live|history)$"),
    module: str | None = Query(default=None, min_length=1, max_length=64),
) -> dict:
    """Automatic map: imported sources ↔ data modes ↔ authorized modules ↔ IA Central."""
    del identity
    from backend.app.services.source_module_bridge import SourceModuleBridgeService

    return SourceModuleBridgeService(db).resolve(
        tenant, data_mode=data_mode, module_key=module
    ).as_dict()


@router.put("/sources/active", response_model=RetailSourceResponse)
def select_company_data_source(
    request: RetailSourceSelectionRequest,
    identity: CurrentIdentity = Depends(require_dataset_read),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> RetailSourceResponse:
    del identity
    try:
        source = RetailSourceService(db).select_source(
            tenant,
            source_type=request.source_type,
            source_id=request.source_id,
        )
    except RetailSourceNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source introuvable") from exc
    return RetailSourceResponse.model_validate(source, from_attributes=True)


def _current_source_missing(dataset) -> bool:
    """Detect a dataset whose original raw artifact is gone from storage.

    This happens for records created before persistent storage existed (the
    file lived on ephemeral container disk). It must never be reported as
    "ready" or as a semantic "attention_required" mapping issue — it is a
    distinct, honest, reprocessing-required situation.
    """
    current_version = next((item for item in dataset.versions if getattr(item, "is_current", False)), None)
    if current_version is None or not getattr(current_version, "artifact_path", None):
        return False
    expected_rows = int(getattr(current_version, "row_count", None) or getattr(dataset, "rows_count", 0) or 0)
    if expected_rows <= 0:
        return False
    # Commerce-backed datasets have NormalizedCommerceRecord in PostgreSQL as durable truth
    name = (getattr(dataset, "name", "") or "").lower()
    if any(provider in name for provider in ("shopify", "woocommerce", "etsy")):
        return False
    path = Path(current_version.artifact_path)
    if path.is_file():
        return False
    normalized_str = str(current_version.artifact_path).replace("\\", "/")
    settings = get_settings()
    bases = [
        Path(settings.artifact_root) / "company_datasets",
        Path("var/artifacts/company_datasets"),
        Path("artifacts/company_datasets"),
        Path("/data/artifacts/company_datasets"),
    ]
    if "company_datasets/" in normalized_str:
        rel = normalized_str.split("company_datasets/", 1)[1]
        for base in bases:
            if (base / rel).is_file():
                return False
    company_id = getattr(dataset, "company_id", None)
    dataset_id = getattr(dataset, "id", None)
    if company_id and dataset_id:
        fname = getattr(current_version, "file_name", None) or Path(current_version.artifact_path).name
        v_num = getattr(current_version, "version_number", 1)
        v_rel = f"{company_id}/datasets/{dataset_id}/v{v_num}/raw/{fname}"
        for base in bases:
            if (base / v_rel).is_file():
                return False
    return True


def _pipeline_status(dataset) -> str:
    if dataset.status in {DatasetStatus.FAILED, DatasetStatus.INVALID, DatasetStatus.REJECTED}:
        return "failed"
    if dataset.status == DatasetStatus.MAPPING_REQUIRED:
        return "attention_required"
    if dataset.status not in {DatasetStatus.READY, DatasetStatus.VALIDATED}:
        return "analyzing"
    if _current_source_missing(dataset):
        # Genuinely unrecoverable without a re-upload: report it as a
        # processing error rather than misleading "ready"/"attention_required"
        # (semantic-mapping) labels that do not describe the real problem.
        return "failed"
    return "ready"


def _training_status(dataset) -> str | None:
    if dataset.status not in {DatasetStatus.READY, DatasetStatus.VALIDATED}:
        return None
    if _current_source_missing(dataset):
        return None
    jobs = list(dataset.training_jobs)
    if not jobs:
        return "not_applicable"
    if any(job.status == JobStatus.RUNNING for job in jobs):
        return "training_ai"
    if any(job.status == JobStatus.PENDING for job in jobs):
        return "preparing_data"
    if any(job.status == JobStatus.FAILED for job in jobs):
        return "training_failed"
    if any(job.status == JobStatus.COMPLETED for job in jobs):
        return "ready"
    return "ready"


def dataset_response(dataset) -> DatasetResponse:
    profile = dataset.profile
    quality = dataset.quality_report
    training_status = _training_status(dataset)
    source_missing = _current_source_missing(dataset)

    if quality is None:
        quality_data = {"missing_values": 0, "duplicates": 0, "quality_score": 0.0}
    else:
        quality_data = {
            "missing_values": quality.missing_values,
            "duplicates": quality.duplicates,
            "quality_score": quality.quality_score,
        }

    # Determine source_missing_message — shown in UI as an explicit warning
    source_missing_message: str | None = None
    if source_missing:
        source_missing_message = (
            "Fichier source indisponible. Le fichier original a été perdu lors d'un redéploiement "
            "(stockage éphémère). Veuillez réimporter ce dataset pour restaurer l'analyse."
        )
        logger.warning(
            "Dataset %s (%r) has a missing source artifact — reported to UI for re-import",
            dataset.id, dataset.name,
        )

    if profile is None:
        logger.warning("Dataset %s has no profile", dataset.id)
        return DatasetResponse(
            id=dataset.id,
            name=dataset.name,
            type=dataset.type,
            file_type=dataset.type,
            module_code="unknown",
            rows_count=dataset.rows_count,
            row_count=dataset.rows_count,
            columns_count=dataset.columns_count,
            column_count=dataset.columns_count,
            numerical_columns=0,
            categorical_columns=0,
            missing_values=quality_data["missing_values"],
            duplicates=quality_data["duplicates"],
            quality_score=quality_data["quality_score"],
            status=dataset.status,
            pipeline_status="source_missing" if source_missing else _pipeline_status(dataset),
            training_status=training_status,
            training_retryable=False,
            source_missing=source_missing,
            source_missing_message=source_missing_message,
            uploaded_at=dataset.uploaded_at,
            created_at=dataset.uploaded_at,
            columns=[],
            distributions={},
        )

    return DatasetResponse(
        id=dataset.id,
        name=dataset.name,
        type=dataset.type,
        file_type=dataset.type,
        module_code=profile.module_code,
        rows_count=dataset.rows_count,
        row_count=dataset.rows_count,
        columns_count=dataset.columns_count,
        column_count=dataset.columns_count,
        numerical_columns=profile.numerical_columns,
        categorical_columns=profile.categorical_columns,
        missing_values=quality_data["missing_values"],
        duplicates=quality_data["duplicates"],
        quality_score=quality_data["quality_score"],
        status=dataset.status,
        pipeline_status="source_missing" if source_missing else _pipeline_status(dataset),
        training_status=training_status,
        training_retryable=training_status == "training_failed" and not source_missing,
        source_missing=source_missing,
        source_missing_message=source_missing_message,
        uploaded_at=dataset.uploaded_at,
        created_at=dataset.uploaded_at,
        columns=profile.schema_json["columns"],
        distributions=profile.distribution_json,
    )


@router.get("/quota")
def get_dataset_quota(
    tenant: TenantContext = Depends(get_tenant_context),
    policy: DataImportPolicy = Depends(get_data_import_policy),
) -> dict[str, object]:
    """Retourne les quotas d'import et de stockage autorisés selon le forfait."""
    return policy.storage_quota_for_tenant(tenant)


@router.post("/csv", response_model=DatasetResponse, status_code=status.HTTP_201_CREATED)
async def upload_csv(
    module_code: str = Form(),
    file: UploadFile = File(),
    currency: str | None = Form(default=None),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: DatasetImportService = Depends(get_dataset_import_service),
    dispatcher: TrainingDispatcher = Depends(get_training_dispatcher),
    policy: DataImportPolicy = Depends(get_data_import_policy),
) -> DatasetResponse:
    try:
        # Ingestion progressive par blocs de 1 Mo spoulés sur disque :
        # Empêche tout crash OOM et protège la RAM face à de volumineux fichiers.
        async with spool_progressive_upload(file, tenant, policy) as (spool_path, _):
            dataset = await run_in_threadpool(
                service.import_csv,
                tenant,
                module_code,
                file.filename or "dataset.csv",
                spool_path,
            )
    except ModuleAccessDenied as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (DataImportQuotaExceeded, DataImportFileTooLargeError, DataImportStorageUnavailableError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (DatasetImportError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception:
        logger.exception("dataset_csv_upload_failed tenant_id=%s filename=%r", tenant.company_id, file.filename)
        raise

    try:
        from backend.app.services.dataset_currency import normalize_currency_code, set_dataset_declared_currency

        if normalize_currency_code(currency):
            set_dataset_declared_currency(db, tenant, dataset.id, currency or "", actor_user_id=tenant.user_id)
    except Exception:
        db.rollback()
        logger.debug("Optional upload currency skipped for dataset %s", dataset.id, exc_info=True)

    try:
        from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine

        AccountingDynamicEngine(db).generate_journal_proposals_for_dataset(
            tenant,
            dataset.id,
            actor_user_id=tenant.user_id,
        )
    except Exception:
        db.rollback()
        logger.debug("Non-fatal accounting auto-proposal skipped for dataset %s", dataset.id, exc_info=True)

    try:
        dispatcher.dispatch(tenant, dataset)
    except Exception:
        logger.exception("Failed to dispatch automatic training for dataset %s", dataset.id)

    return dataset_response(dataset)


@router.post(
    "/upload",
    response_model=CompanyDatasetUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_company_dataset(
    module_code: str = Form(default="retail"),
    file: UploadFile = File(),
    currency: str | None = Form(default=None),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    service: CompanyDatasetIngestionService = Depends(get_company_dataset_ingestion_service),
    dispatcher: TrainingDispatcher = Depends(get_training_dispatcher),
    policy: DataImportPolicy = Depends(get_data_import_policy),
) -> CompanyDatasetUploadResponse:
    """Ingestion universelle CSV/XLSX/JSON/Parquet (Phase 26) avec streaming progressif."""

    try:
        async with spool_progressive_upload(file, tenant, policy) as (spool_path, _):
            dataset = await run_in_threadpool(
                service.upload,
                tenant,
                module_code,
                file.filename or "dataset",
                spool_path,
            )
    except ModuleAccessDenied as exc:
        logger.warning(
            "dataset_upload_denied tenant_id=%s filename=%r reason=module_entitlement detail=%s",
            tenant.company_id, file.filename, exc,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (DataImportQuotaExceeded, DataImportFileTooLargeError, DataImportStorageUnavailableError) as exc:
        logger.warning(
            "dataset_upload_denied tenant_id=%s filename=%r reason=import_quota detail=%s",
            tenant.company_id, file.filename, exc,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (DatasetIngestionError, ValueError) as exc:
        logger.warning(
            "dataset_upload_rejected tenant_id=%s filename=%r reason=file_validation detail=%s",
            tenant.company_id, file.filename, exc,
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception:
        logger.exception(
            "dataset_upload_failed tenant_id=%s filename=%r",
            tenant.company_id, file.filename,
        )
        raise

    try:
        from backend.app.services.dataset_currency import normalize_currency_code, set_dataset_declared_currency

        if normalize_currency_code(currency):
            set_dataset_declared_currency(db, tenant, dataset.id, currency or "", actor_user_id=tenant.user_id)
    except Exception:
        db.rollback()
        logger.debug("Optional upload currency skipped for dataset %s", dataset.id, exc_info=True)

    try:
        from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine

        AccountingDynamicEngine(db).generate_journal_proposals_for_dataset(
            tenant,
            dataset.id,
            actor_user_id=tenant.user_id,
        )
    except Exception:
        db.rollback()
        logger.debug("Non-fatal accounting auto-proposal skipped for dataset %s", dataset.id, exc_info=True)

    try:
        dispatcher.dispatch(tenant, dataset)
    except Exception:
        logger.exception("Failed to dispatch automatic training for dataset %s", dataset.id)

    from backend.app.core.cache import tenant_cache

    tenant_cache.invalidate_tenant(tenant.company_id)
    current_version = next((v for v in dataset.versions if v.is_current), dataset.versions[-1])
    return CompanyDatasetUploadResponse(
        dataset_id=dataset.id,
        version=current_version.version_number,
        status=dataset.status,
        rows=dataset.rows_count,
        columns=dataset.columns_count,
    )


@router.get("/{dataset_id}/profile", response_model=CompanyDatasetProfileResponse)
def get_company_dataset_profile(
    dataset_id: UUID,
    _: CurrentIdentity = Depends(require_dataset_read),
    tenant: TenantContext = Depends(get_tenant_context),
    service: CompanyDatasetIngestionService = Depends(get_company_dataset_ingestion_service),
) -> CompanyDatasetProfileResponse:
    try:
        summary = service.get_profile_summary(tenant, dataset_id)
    except CompanyDatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    mapping_payload = (
        summary.dataset.mapping.mapping_json if summary.dataset.mapping is not None else {}
    )
    return CompanyDatasetProfileResponse(
        dataset_id=summary.dataset.id,
        status=summary.dataset.status,
        uploaded_at=summary.dataset.uploaded_at,
        row_count=summary.profile.row_count,
        column_count=summary.profile.column_count,
        columns=tuple(
            ColumnProfileResponse(
                name=column.name,
                semantic_type=column.semantic_type.value,
                non_null_count=column.non_null_count,
                null_ratio=column.null_ratio,
                unique_count=column.unique_count,
                unique_ratio=column.unique_ratio,
                sample_values=column.sample_values,
                min_value=column.min_value,
                max_value=column.max_value,
                mean_value=column.mean_value,
                median_value=column.median_value,
                std_value=column.std_value,
                p25_value=column.p25_value,
                p75_value=column.p75_value,
                outlier_count=column.outlier_count,
                min_date=column.min_date,
                max_date=column.max_date,
                avg_text_length=column.avg_text_length,
            )
            for column in summary.profile.columns
        ),
        mapping_suggestions=tuple(
            ColumnMappingSuggestionResponse(
                original_column=s.original_column,
                suggested_field=s.suggested_field,
                confidence=s.confidence.value,
                score=s.score,
                alternatives=s.alternatives,
                reason=s.reason,
            )
            for s in summary.mapping_suggestions
        ),
        accepted_mapping=dict(mapping_payload.get("accepted") or {}),
        required_confirmation=tuple(
            mapping_payload.get("required_confirmation") or ()
        ),
        review_required=summary.review_required,
        quality_status=summary.quality_status.value if summary.quality_status else None,
        quality_reasons=summary.quality_reasons,
        capability_readiness=tuple(
            CapabilityReadinessResponse(
                capability=r.capability,
                ready=r.ready,
                missing_fields=r.missing_fields,
                warnings=r.warnings,
            )
            for r in summary.capability_readiness
        ),
    )


@router.post("/{dataset_id}/mapping", response_model=MappingOverrideResponse)
def submit_company_dataset_mapping(
    dataset_id: UUID,
    payload: MappingOverrideRequest,
    _: CurrentIdentity = Depends(require_dataset_manage),
    tenant: TenantContext = Depends(get_tenant_context),
    service: CompanyDatasetIngestionService = Depends(get_company_dataset_ingestion_service),
) -> MappingOverrideResponse:
    try:
        dataset = service.submit_mapping(tenant, dataset_id, payload.mapping)
    except CompanyDatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidMappingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    accepted = dataset.mapping.mapping_json.get("accepted", {}) if dataset.mapping else {}
    approved = dataset.mapping.approved if dataset.mapping else False
    from backend.app.core.cache import tenant_cache

    tenant_cache.invalidate_tenant(tenant.company_id)
    return MappingOverrideResponse(
        dataset_id=dataset.id,
        status=dataset.status,
        mapping=accepted,
        approved=approved,
    )


@router.patch("/{dataset_id}/currency")
def update_dataset_currency(
    dataset_id: UUID,
    payload: dict[str, str],
    identity: CurrentIdentity = Depends(require_dataset_manage),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Confirm or update the authoritative ISO-4217 currency for a dataset (one-time setup)."""
    from backend.app.services.dataset_currency import set_dataset_declared_currency

    raw_currency = (payload.get("currency") or payload.get("currency_code") or "").strip()
    try:
        return set_dataset_declared_currency(
            db,
            tenant,
            dataset_id,
            raw_currency,
            actor_user_id=identity.user.id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset introuvable.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/reconcile", response_model=DatasetReconciliationResponse)
def reconcile_company_datasets(
    tenant: TenantContext = Depends(get_tenant_context),
    service: CompanyDatasetIngestionService = Depends(get_company_dataset_ingestion_service),
) -> DatasetReconciliationResponse:
    datasets = service.reconcile_existing(tenant)
    return DatasetReconciliationResponse(
        reviewed=len(datasets),
        promoted_to_ready=sum(item.status == DatasetStatus.READY for item in datasets),
        attention_required=sum(
            item.status == DatasetStatus.MAPPING_REQUIRED for item in datasets
        ),
    )


@router.get("/{dataset_id}/cleaning", response_model=DatasetCleaningDetailResponse)
def get_dataset_cleaning_detail(
    dataset_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
    tenant: TenantContext = Depends(get_tenant_context),
    _: CurrentIdentity = Depends(require_dataset_read),
    service: DatasetCleaningService = Depends(get_dataset_cleaning_service),
) -> DatasetCleaningDetailResponse:
    try:
        return DatasetCleaningDetailResponse.model_validate(
            service.detail(tenant, dataset_id, offset=offset, limit=limit)
        )
    except CompanyDatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatasetSourceUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except DatasetNotReadyForExport as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


def get_dataset_export_service(
    ingestion: CompanyDatasetIngestionService = Depends(get_company_dataset_ingestion_service),
    cleaning: DatasetCleaningService = Depends(get_dataset_cleaning_service),
) -> DatasetExportService:
    return DatasetExportService(ingestion=ingestion, cleaning=cleaning)


def _extract_identity_permissions(identity: CurrentIdentity | None) -> tuple[set[str] | None, bool]:
    if identity is None or getattr(identity, "user", None) is None:
        return None, False
    from backend.app.core.permission_grants import effective_permissions

    perms = set(effective_permissions(identity.user))
    is_admin = bool(getattr(identity.user, "is_platform_admin", False))
    return perms, is_admin


@router.get("/{dataset_id}/export-options")
def get_dataset_export_options(
    dataset_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity | None = Depends(require_dataset_read),
    export_service: DatasetExportService = Depends(get_dataset_export_service),
) -> dict[str, object]:
    perms, is_admin = _extract_identity_permissions(identity)
    try:
        return export_service.get_export_options(
            tenant,
            dataset_id,
            permissions=perms,
            is_platform_admin=is_admin,
        )
    except CompanyDatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatasetExportPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get("/{dataset_id}/export")
@router.get("/{dataset_id}/export/{export_format}")
def export_cleaned_dataset(
    dataset_id: UUID,
    export_format: str = "csv",
    scope: str = Query(default="cleaned"),
    offset: int = Query(default=0, ge=0),
    limit: int | None = Query(default=None, ge=1, le=50000),
    search: str | None = Query(default=None),
    preview_row: list[int] | None = Query(default=None, max_length=500),
    preview_snapshot: str | None = Query(default=None, pattern=r"^[0-9a-f]{64}$"),
    columns: str | None = Query(default=None, description="Comma-separated column names"),
    envelope: bool = Query(default=True),
    stream: bool = Query(default=False),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity | None = Depends(require_dataset_read),
    export_service: DatasetExportService = Depends(get_dataset_export_service),
) -> Response:
    perms, is_admin = _extract_identity_permissions(identity)
    col_list = [c.strip() for c in columns.split(",") if c.strip()] if columns else None
    try:
        payload = export_service.export(
            tenant,
            dataset_id,
            export_format,
            scope=scope,
            offset=offset,
            limit=limit,
            search=search,
            preview_row_indices=preview_row,
            preview_snapshot=preview_snapshot,
            columns=col_list,
            envelope=envelope,
            stream=stream,
            permissions=perms,
            is_platform_admin=is_admin,
        )
    except CompanyDatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DatasetExportPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except DatasetSourceUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except DatasetNotReadyForExport as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except UnsupportedDatasetExport as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if payload.stream is not None:
        return StreamingResponse(
            payload.stream,
            media_type=payload.media_type,
            headers=payload.headers,
        )
    return Response(
        content=payload.content or b"",
        media_type=payload.media_type,
        headers=payload.headers,
    )


@router.get("/{dataset_id}/rows")
def get_dataset_rows(
    dataset_id: UUID,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, max_length=120),
    sort_by: str | None = Query(default=None, max_length=120),
    sort_dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    tenant: TenantContext = Depends(get_tenant_context),
    _: CurrentIdentity = Depends(require_dataset_read),
    service: CompanyDatasetIngestionService = Depends(get_company_dataset_ingestion_service),
) -> dict:
    from decimal import Decimal, InvalidOperation

    try:
        dataset = service.get(tenant, dataset_id)
    except CompanyDatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    raw_rows = []
    preview_snapshot = None
    try:
        raw_rows = list(service.get_cleaned_rows(tenant, dataset_id))
        preview_snapshot = DatasetExportService.preview_snapshot(raw_rows)
    except Exception:
        try:
            raw_rows = list(service._reload_current_version_rows(dataset))
        except Exception as exc:
            logger.warning("Could not reload rows for %s: %s", dataset_id, exc)
            raw_rows = []

    total = len(raw_rows)
    columns = list(raw_rows[0].keys()) if raw_rows else []
    lower_cols = {str(c).strip().lower(): c for c in columns}
    order_col = next(
        (lower_cols[k] for k in ("order_id", "order id", "numero_commande", "id_commande", "order_number", "commande") if k in lower_cols),
        None,
    )
    amount_col = next(
        (lower_cols[k] for k in ("sales", "total_amount", "amount", "montant", "revenue", "chiffre_affaires", "total") if k in lower_cols),
        None,
    )

    distinct_orders_set: set[str] = set()
    valid_transactions = 0
    total_revenue = Decimal("0")
    for row in raw_rows:
        if order_col is not None:
            ov = row.get(order_col)
            if ov not in (None, ""):
                distinct_orders_set.add(str(ov).strip())
        if amount_col is not None:
            av = row.get(amount_col)
            if av not in (None, ""):
                try:
                    num = Decimal(str(av).replace(",", "").strip())
                    if num.is_finite():
                        valid_transactions += 1
                        total_revenue += num
                except (InvalidOperation, ValueError):
                    pass

    working_rows = raw_rows
    if search and search.strip():
        needle = search.strip().lower()
        working_rows = [
            r for r in raw_rows
            if any(needle in str(v).lower() for v in r.values() if v is not None)
        ]

    if sort_by and sort_by in columns:
        desc = sort_dir == "desc"
        num_rows: list[tuple[float, dict]] = []
        text_rows: list[tuple[str, dict]] = []
        empty_or_invalid: list[dict] = []
        for r in working_rows:
            val = r.get(sort_by)
            if val is None or val == "":
                empty_or_invalid.append(r)
                continue
            try:
                num_rows.append((float(str(val).replace(",", "").strip()), r))
            except (TypeError, ValueError):
                text_rows.append((str(val).lower(), r))
        num_rows.sort(key=lambda item: item[0], reverse=desc)
        text_rows.sort(key=lambda item: item[0], reverse=desc)
        working_rows = [r for _, r in num_rows] + [r for _, r in text_rows] + empty_or_invalid

    filtered_total = len(working_rows)
    paged = [dict(r) for r in working_rows[offset : offset + limit]]
    return {
        "rows": paged,
        "total": total,
        "filtered_total": filtered_total,
        "limit": limit,
        "offset": offset,
        "columns": columns,
        "distinct_orders": len(distinct_orders_set) if order_col is not None else None,
        "valid_transactions": valid_transactions if amount_col is not None else None,
        "total_revenue": float(total_revenue.quantize(Decimal("0.01"))) if amount_col is not None else None,
        "order_column": order_col,
        "amount_column": amount_col,
        "preview_snapshot": preview_snapshot,
    }


@router.post(
    "/{dataset_id}/capabilities/{capability}/prepare",
    response_model=CapabilityDatasetResponse,
)
def prepare_capability_dataset(
    dataset_id: UUID,
    capability: str,
    tenant: TenantContext = Depends(get_tenant_context),
    gate: CapabilityExecutionGate = Depends(get_capability_execution_gate),
) -> CapabilityDatasetResponse:
    """Phase 27 — prépare l'entrée canonique d'UNE capacité (aucun entraînement ici).

    `tenant` vient exclusivement du contexte serveur authentifié (jamais du
    corps de la requête) : aucun `company_id` client n'est jamais accepté, et
    aucun accès cross-tenant n'est possible (`get_prepared_dataset` masque
    déjà les datasets appartenant à un autre tenant derrière un 404, comme le
    reste de l'API Phase 26).
    """

    try:
        capability_dataset = gate.prepare(tenant, dataset_id, capability)
    except CompanyDatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ModuleAccessDenied as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except UnknownCapability as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DatasetIngestionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except CapabilityNotReady as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return CapabilityDatasetResponse(
        dataset_id=capability_dataset.dataset_id,
        dataset_version=capability_dataset.dataset_version,
        capability=capability_dataset.capability,
        required_fields=capability_dataset.required_fields,
        available_fields=capability_dataset.available_fields,
        row_count=capability_dataset.row_count,
        warnings=capability_dataset.warnings,
        adapter_version=capability_dataset.adapter_version,
    )


@router.get("", response_model=list[DatasetResponse])
def list_datasets(
    tenant: TenantContext = Depends(get_tenant_context),
    service: DatasetImportService = Depends(get_dataset_import_service),
) -> list[DatasetResponse]:
    try:
        datasets = service.list(tenant)
        logger.info("List datasets: found %d datasets for tenant %s", len(datasets), tenant.company_id)
    except Exception as exc:
        logger.exception("Error listing datasets: %s", exc)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
    results = []
    for dataset in datasets:
        try:
            results.append(dataset_response(dataset))
        except Exception as exc:
            # Last-resort fallback: a partially-broken dataset must still appear
            # in the list so the user can see it and take action (re-import).
            logger.exception(
                "dataset_response failed for %s (%r): %s — returning minimal stub",
                dataset.id, dataset.name, exc,
            )
            try:
                uploaded_at_val = getattr(dataset, "uploaded_at", None) or getattr(dataset, "created_at", None)
                fallback_uploaded_at: datetime = (
                    uploaded_at_val
                    if isinstance(uploaded_at_val, datetime)
                    else datetime.now(timezone.utc)
                )
                results.append(DatasetResponse(
                    id=dataset.id,
                    name=getattr(dataset, "name", "Dataset"),
                    type=getattr(dataset, "type", "unknown"),
                    module_code="unknown",
                    rows_count=getattr(dataset, "rows_count", 0),
                    columns_count=getattr(dataset, "columns_count", 0),
                    numerical_columns=0,
                    categorical_columns=0,
                    missing_values=0,
                    duplicates=0,
                    quality_score=0.0,
                    status=getattr(dataset, "status", DatasetStatus.FAILED),
                    pipeline_status="source_missing",
                    training_status=None,
                    training_retryable=False,
                    source_missing=True,
                    source_missing_message=(
                        "Fichier source indisponible. Veuillez réimporter ce dataset."
                    ),
                    uploaded_at=fallback_uploaded_at,
                    created_at=fallback_uploaded_at,
                    row_count=getattr(dataset, "rows_count", 0),
                    column_count=getattr(dataset, "columns_count", 0),
                    file_type=getattr(dataset, "type", "unknown"),
                    columns=[],
                    distributions={},
                ))
            except Exception:
                logger.exception("Could not build stub for dataset %s — omitting", getattr(dataset, "id", "unknown"))
    return results



@router.post("/delete-selection", response_model=DatasetDeleteSelectionResponse)
def delete_dataset_selection(
    request: DatasetDeleteSelectionRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    service: DatasetImportService = Depends(get_dataset_import_service),
) -> DatasetDeleteSelectionResponse:
    try:
        deleted_ids = service.delete_many(
            tenant,
            request.dataset_ids,
            actor_user_id=identity.user.id,
        )
    except DatasetAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return DatasetDeleteSelectionResponse(
        deleted_ids=list(deleted_ids),
        deleted_count=len(deleted_ids),
    )


@router.delete("/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(
    dataset_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    service: DatasetImportService = Depends(get_dataset_import_service),
) -> Response:
    """Supprime un fichier/dataset du tenant courant et ses artefacts locaux."""

    try:
        service.delete(
            tenant,
            dataset_id,
            actor_user_id=identity.user.id,
        )
    except DatasetAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{dataset_id}", response_model=DatasetResponse)
def get_dataset(
    dataset_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    service: DatasetImportService = Depends(get_dataset_import_service),
) -> DatasetResponse:
    try:
        return dataset_response(service.get(tenant, dataset_id))
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
