"""Build assess_quality kwargs from dataset mapping / sector / rows."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from shared.ai_engine.dataset_ingestion.cleaning import CleaningReport
from shared.ai_engine.dataset_ingestion.quality import assess_quality
from shared.ai_engine.dataset_ingestion.quality_requirements import (
    detect_source_quality_type,
    not_applicable_columns_for,
    requirements_for_source,
)


def build_quality_assessment(
    cleaning_report: CleaningReport,
    *,
    accepted_mapping: Mapping[str, str] | None = None,
    mapping_suggestions: Sequence[Mapping[str, Any]] | None = None,
    rows: Sequence[Mapping[str, Any]] = (),
    dataset_name: str = "",
    columns: Sequence[str] = (),
    sector_code: str | None = None,
    source_type: str | None = None,
    as_of: datetime | None = None,
):
    mapping = {str(k): str(v) for k, v in dict(accepted_mapping or {}).items() if v}
    mapped_fields = tuple(mapping.values())
    detected = source_type or detect_source_quality_type(
        dataset_name=dataset_name,
        columns=columns or tuple(mapping.keys()),
        canonical_fields=mapped_fields,
        sector_code=sector_code,
    )
    requirements = requirements_for_source(detected, mapped_fields=mapped_fields)
    column_to_canonical: dict[str, str | None] = dict(mapping)
    for column in cleaning_report.column_reports:
        column_to_canonical.setdefault(column.column_name, column.canonical_field)

    na_columns = not_applicable_columns_for(requirements, column_to_canonical)

    confidences: list[float] = []
    for item in mapping_suggestions or ():
        field = item.get("suggested_field")
        if not field:
            continue
        score = item.get("score")
        if score is None:
            continue
        try:
            confidences.append(float(score))
        except (TypeError, ValueError):
            continue

    return assess_quality(
        cleaning_report,
        required_fields=requirements.required_fields,
        optional_fields=requirements.optional_fields,
        not_applicable_columns=na_columns,
        not_applicable_fields=requirements.not_applicable_fields,
        mapping_confidences=tuple(confidences),
        rows=rows,
        column_to_canonical=column_to_canonical,
        grain_fields=requirements.grain_fields,
        source_type=requirements.source_type,
        as_of=as_of,
    )
