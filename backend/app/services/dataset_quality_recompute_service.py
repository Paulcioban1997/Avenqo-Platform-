"""Safe, idempotent, tenant-scoped recomputation of dataset quality scores.

Why this exists
---------------
``data_quality_reports.quality_score`` is persisted at import time. Datasets
imported before the quality engine fix (PR #202) still carry the old value
(for example Superstore at 0.20 from a sparse-cell fallback). The engine fix
only applies to *new* persists, so existing rows must be recomputed.

Guarantees
----------
* Tenant-scoped: every lookup goes through ``CompanyDatasetIngestionService.get``
  with the caller's ``TenantContext`` (``company_id`` is never read from input).
* Original files are only read. The raw upload, the prepared rows and the
  canonical entities are never rewritten or deleted.
* Only two things can change: the ``data_quality_reports`` row of the dataset and
  the ``quality_*`` keys of ``metadata.json`` (written atomically, every other key
  preserved).
* Idempotent: when the freshly computed pillars equal what is stored, nothing is
  written (``unchanged``). Re-running never drifts.
* Honest: scores come from the engine. Nothing is forced to 100, and a missing
  or unreadable source never overwrites the stored score
  (``source_unavailable``). Historical files are not penalised: freshness is a
  separate pillar.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from backend.app.models import DataQualityReport, Dataset
from backend.app.services.company_dataset_ingestion_service import (
    CompanyDatasetIngestionService,
    DatasetNotFoundError,
)
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_ingestion.column_mapper import MappingConfidence
from shared.ai_engine.dataset_ingestion.exceptions import DatasetIngestionError
from shared.ai_engine.dataset_ingestion.quality import DataQualityAssessment
from shared.ai_engine.dataset_ingestion.quality_context import build_quality_assessment
from shared.ai_engine.dataset_ingestion.quality_explanation import (
    QUALITY_ENGINE_VERSION,
    build_quality_explanation,
    refresh_explanation_freshness,
)

logger = logging.getLogger(__name__)

_AUTO_ACCEPTED = (MappingConfidence.EXACT, MappingConfidence.HIGH, MappingConfidence.MEDIUM)
_SCORE_TOLERANCE = 0.05

STATUS_UPDATED = "updated"
STATUS_WOULD_UPDATE = "would_update"
STATUS_UNCHANGED = "unchanged"
STATUS_SOURCE_UNAVAILABLE = "source_unavailable"
STATUS_EMPTY = "empty"
STATUS_NO_VERSION = "no_current_version"
STATUS_ERROR = "error"


@dataclass(slots=True)
class QualityRecomputeResult:
    dataset_id: UUID
    name: str
    status: str
    applied: bool
    previous_score: float | None = None
    new_score: float | None = None
    previous_engine_version: str | None = None
    pillars: dict[str, float | None] = field(default_factory=dict)
    metadata_updated: bool = False
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["dataset_id"] = str(self.dataset_id)
        return payload


@dataclass(slots=True)
class LiveQuality:
    assessment: DataQualityAssessment
    quality_after: DataQualityAssessment
    explanation: dict[str, Any]
    null_counts: dict[str, int]
    duplicates_removed: int
    cleaning_report: Any


class DatasetQualityRecomputeService:
    def __init__(self, ingestion: CompanyDatasetIngestionService) -> None:
        self._ingestion = ingestion

    # ------------------------------------------------------------------ read
    def explain(
        self,
        tenant: TenantContext,
        dataset_id: UUID,
        *,
        as_of: datetime | None = None,
    ) -> dict[str, Any]:
        """Explanation for the UI/API. Never writes."""
        dataset = self._ingestion.get(tenant, dataset_id)
        stored_pct = self._stored_score_pct(dataset)
        metadata = self._read_metadata(tenant, dataset)
        persisted = metadata.get("quality_explanation")
        if (
            isinstance(persisted, dict)
            and persisted.get("engine_version") == QUALITY_ENGINE_VERSION
            and stored_pct is not None
            and abs(float(persisted.get("headline", -1)) - stored_pct) <= 0.1
        ):
            explanation = refresh_explanation_freshness(persisted, as_of=as_of)
            return self._envelope(dataset, explanation, source="persisted", stored_pct=stored_pct)

        live = self._compute_live(tenant, dataset, as_of=as_of)
        if live is None:
            return self._envelope(
                dataset,
                None,
                source="unavailable",
                stored_pct=stored_pct,
            )
        explanation = live.explanation
        return self._envelope(dataset, explanation, source="live", stored_pct=stored_pct)

    def _envelope(
        self,
        dataset: Dataset,
        explanation: dict[str, Any] | None,
        *,
        source: str,
        stored_pct: float | None,
    ) -> dict[str, Any]:
        headline = float(explanation.get("headline") or 0.0) if explanation else None
        recompute_recommended = bool(
            headline is not None
            and (stored_pct is None or abs(headline - stored_pct) > 0.1)
        )
        return {
            "dataset_id": str(dataset.id),
            "name": dataset.name,
            "source": source,
            "stored_score": stored_pct,
            "recompute_recommended": recompute_recommended,
            "explanation": explanation,
        }

    # ------------------------------------------------------------- recompute
    def recompute(
        self,
        tenant: TenantContext,
        dataset_id: UUID,
        *,
        apply: bool = True,
        as_of: datetime | None = None,
    ) -> QualityRecomputeResult:
        dataset = self._ingestion.get(tenant, dataset_id)
        return self._recompute_dataset(tenant, dataset, apply=apply, as_of=as_of)

    def recompute_company(
        self,
        tenant: TenantContext,
        *,
        apply: bool = True,
        dataset_ids: set[UUID] | None = None,
        name_contains: str | None = None,
        as_of: datetime | None = None,
    ) -> list[QualityRecomputeResult]:
        from sqlalchemy import select

        session = self._ingestion._session
        stmt = (
            select(Dataset)
            .where(Dataset.company_id == tenant.company_id)
            .order_by(Dataset.uploaded_at.asc(), Dataset.id.asc())
        )
        results: list[QualityRecomputeResult] = []
        for dataset in list(session.scalars(stmt)):
            if dataset_ids is not None and dataset.id not in dataset_ids:
                continue
            if name_contains and name_contains.casefold() not in (dataset.name or "").casefold():
                continue
            results.append(self._recompute_dataset(tenant, dataset, apply=apply, as_of=as_of))
        return results

    def _recompute_dataset(
        self,
        tenant: TenantContext,
        dataset: Dataset,
        *,
        apply: bool,
        as_of: datetime | None,
    ) -> QualityRecomputeResult:
        if dataset.company_id != tenant.company_id:
            raise DatasetNotFoundError("Dataset introuvable")
        previous_pct = self._stored_score_pct(dataset)
        metadata = self._read_metadata(tenant, dataset)
        base = QualityRecomputeResult(
            dataset_id=dataset.id,
            name=dataset.name,
            status=STATUS_ERROR,
            applied=False,
            previous_score=previous_pct,
            previous_engine_version=metadata.get("quality_engine_version"),
        )
        version = next((v for v in dataset.versions if v.is_current), None)
        if version is None:
            base.status = STATUS_NO_VERSION
            return base
        try:
            live = self._compute_live(tenant, dataset, as_of=as_of)
        except DatasetIngestionError as exc:
            base.detail = str(exc)
            return base
        if live is None:
            expected = self._ingestion._expected_row_count(dataset)
            base.status = STATUS_SOURCE_UNAVAILABLE if expected > 0 else STATUS_EMPTY
            base.detail = (
                "Original file unreadable; stored score left untouched."
                if expected > 0
                else "Dataset has no rows; nothing to score."
            )
            return base

        quality = live.assessment
        pillars = quality.pillars
        base.new_score = round(float(quality.score), 2)
        base.pillars = {
            "intrinsic": pillars.intrinsic if pillars else None,
            "analytical_coverage": pillars.analytical_coverage if pillars else None,
            "freshness": pillars.freshness if pillars else None,
        }

        if self._is_up_to_date(dataset, metadata, live, previous_pct):
            base.status = STATUS_UNCHANGED
            return base

        if not apply:
            base.status = STATUS_WOULD_UPDATE
            return base

        report = dataset.quality_report
        relevant_missing = sum(
            live.null_counts.get(kind, 0)
            for kind in ("required_missing", "optional_missing", "unknown")
        )
        if report is None:
            dataset.quality_report = DataQualityReport(
                duplicates=live.duplicates_removed,
                missing_values=relevant_missing,
                invalid_dates=0,
                negative_values=0,
                quality_score=float(quality.score) / 100.0,
            )
        else:
            report.duplicates = live.duplicates_removed
            report.missing_values = relevant_missing
            report.quality_score = float(quality.score) / 100.0

        metadata_updated = self._write_metadata(tenant, dataset, version.version_number, live)
        session = self._ingestion._session
        session.add(dataset)
        session.commit()
        try:
            from backend.app.core.cache import tenant_cache

            tenant_cache.invalidate_tenant(tenant.company_id)
        except Exception:  # pragma: no cover - cache is best effort
            logger.warning("quality_recompute: tenant cache invalidation failed", exc_info=True)
        base.status = STATUS_UPDATED
        base.applied = True
        base.metadata_updated = metadata_updated
        return base

    # --------------------------------------------------------------- helpers
    def _compute_live(
        self,
        tenant: TenantContext,
        dataset: Dataset,
        *,
        as_of: datetime | None,
    ) -> LiveQuality | None:
        ingestion = self._ingestion
        rows = ingestion._reload_current_version_rows(dataset)
        if not rows:
            return None
        columns = tuple(dict.fromkeys(key for row in rows for key in row))
        accepted, suggestions = self._mapping_for(dataset, columns, rows)
        cleaned_rows, cleaning_report = ingestion._cleaner.clean(rows, accepted)
        assessment = build_quality_assessment(
            cleaning_report,
            accepted_mapping=accepted,
            mapping_suggestions=suggestions,
            rows=cleaned_rows,
            dataset_name=dataset.name,
            columns=columns,
            as_of=as_of,
        )
        _, post_report = ingestion._cleaner.clean([dict(r) for r in cleaned_rows], accepted)
        quality_after = build_quality_assessment(
            post_report,
            accepted_mapping=accepted,
            mapping_suggestions=suggestions,
            rows=cleaned_rows,
            dataset_name=dataset.name,
            columns=columns,
            as_of=as_of,
        )
        return LiveQuality(
            assessment=assessment,
            quality_after=quality_after,
            explanation=build_quality_explanation(assessment),
            null_counts={kind.value: count for kind, count in assessment.null_counts},
            duplicates_removed=cleaning_report.duplicates_removed,
            cleaning_report=cleaning_report,
        )

    def _mapping_for(
        self,
        dataset: Dataset,
        columns: tuple[str, ...],
        rows: list[dict],
    ) -> tuple[dict[str, str], list[dict[str, Any]]]:
        """Stored mapping when present; otherwise the same auto-mapping as ingestion.

        The derived mapping is used for scoring only and is never persisted.
        """
        if dataset.mapping is not None:
            payload = dict(dataset.mapping.mapping_json or {})
            accepted = {str(k): str(v) for k, v in dict(payload.get("accepted") or {}).items()}
            return accepted, list(payload.get("suggestions") or [])
        suggestions = self._ingestion._mapper.suggest(columns, rows)
        raw = {
            s.original_column: s.suggested_field
            for s in suggestions
            if s.confidence in _AUTO_ACCEPTED and s.suggested_field is not None
        }
        best: dict[str, tuple[str, float]] = {}
        for s in suggestions:
            if s.original_column in raw and s.suggested_field:
                canon = s.suggested_field
                if canon not in best or s.score > best[canon][1]:
                    best[canon] = (s.original_column, s.score)
        accepted = {col: canon for canon, (col, _) in best.items()}
        return accepted, [self._ingestion._suggestion_to_dict(s) for s in suggestions]

    @staticmethod
    def _stored_score_pct(dataset: Dataset) -> float | None:
        report = dataset.quality_report
        if report is None or report.quality_score is None:
            return None
        raw = float(report.quality_score)
        return round(raw * 100.0 if raw <= 1.0 else raw, 2)

    def _is_up_to_date(
        self,
        dataset: Dataset,
        metadata: dict[str, Any],
        live: LiveQuality,
        previous_pct: float | None,
    ) -> bool:
        if previous_pct is None:
            return False
        if metadata.get("quality_engine_version") != QUALITY_ENGINE_VERSION:
            return False
        if abs(previous_pct - float(live.assessment.score)) > _SCORE_TOLERANCE:
            return False
        stored = metadata.get("quality_pillars") or {}
        pillars = live.assessment.pillars
        if pillars is None:
            return False
        # Freshness is calendar-dependent and refreshed on read; it never triggers a write.
        return (
            abs(float(stored.get("intrinsic", -1)) - pillars.intrinsic) <= _SCORE_TOLERANCE
            and abs(float(stored.get("analytical_coverage", -1)) - pillars.analytical_coverage)
            <= _SCORE_TOLERANCE
        )

    def _read_metadata(self, tenant: TenantContext, dataset: Dataset) -> dict[str, Any]:
        version = next((v for v in dataset.versions if v.is_current), None)
        if version is None:
            return {}
        path = self._ingestion._storage.metadata_path(
            tenant.company_id, dataset.id, version.version_number
        )
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _write_metadata(
        self,
        tenant: TenantContext,
        dataset: Dataset,
        version_number: int,
        live: LiveQuality,
    ) -> bool:
        """Merge ``quality_*`` keys into an existing metadata file; never create one.

        A dataset without pipeline metadata is rebuilt by ``ensure_cleaning_artifacts``;
        fabricating a partial file here could mask that need.
        """
        metadata = self._read_metadata(tenant, dataset)
        if not metadata:
            return False
        quality = live.assessment
        null_counts = live.null_counts
        patch: dict[str, Any] = {
            "quality_engine_version": QUALITY_ENGINE_VERSION,
            "quality_recomputed_at": datetime.now(timezone.utc).isoformat(),
            "quality_status": quality.status.value,
            "quality_score": quality.score,
            "quality_score_before": quality.score,
            "quality_score_after": live.quality_after.score,
            "quality_reasons": list(quality.reasons),
            "quality_formula": quality.formula,
            "quality_source_type": quality.source_type,
            "quality_pillars": (
                {
                    "intrinsic": quality.pillars.intrinsic,
                    "analytical_coverage": quality.pillars.analytical_coverage,
                    "freshness": quality.pillars.freshness,
                }
                if quality.pillars is not None
                else {}
            ),
            "quality_score_detail": dict(quality.score_detail),
            "quality_anomalies": [
                {
                    "code": item.code,
                    "severity": item.severity,
                    "message": item.message,
                    "field": item.field,
                    "count": item.count,
                }
                for item in quality.anomalies
            ],
            "quality_recommendations": [
                {"code": item.code, "message": item.message, "priority": item.priority}
                for item in quality.recommendations
            ],
            "quality_dimensions": (
                {name: getattr(quality.dimensions, name) for name in quality.dimensions.__slots__}
                if quality.dimensions is not None
                else {}
            ),
            "null_classification": null_counts,
            "quality_explanation": live.explanation,
        }
        merged = {**metadata, **patch}
        cleaning = dict(metadata.get("cleaning_report") or {})
        if cleaning:
            cleaning.update(
                {
                    "structural_nulls": null_counts.get("structural_null", 0),
                    "not_applicable_fields": null_counts.get("not_applicable", 0),
                    "required_values_missing": null_counts.get("required_missing", 0),
                    "optional_values_missing": null_counts.get("optional_missing", 0),
                    "quality_score_before": quality.score,
                    "quality_score_after": live.quality_after.score,
                }
            )
            merged["cleaning_report"] = cleaning
        self._ingestion._storage.save_metadata(
            tenant.company_id, dataset.id, version_number, merged
        )
        return True
