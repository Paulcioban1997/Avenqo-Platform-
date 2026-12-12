"""Language-neutral, user-facing explanation of every data-quality score.

The payload contains only stable codes, numbers and parameters. The web and
Flutter clients render the sentences in the user's locale (44 locales); the
backend never ships translated prose so a score can always be explained in the
language of the viewer.

Four scores are explained separately and never merged:

* ``quality``      – intrinsic reliability of the values present (headline).
* ``completeness`` – share of *applicable* cells that are filled.
* ``coverage``     – analytical coverage of the fields needed by Avenqo modules.
* ``freshness``    – age of the newest business date (historical files are not
  penalised in ``quality``).
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from datetime import date, datetime, timezone
from typing import Any

from shared.ai_engine.dataset_ingestion.quality import (
    DataQualityAssessment,
    freshness_score_for_age,
)

QUALITY_ENGINE_VERSION = "quality-v2"

HISTORICAL_AGE_DAYS = 90

SCORE_KEYS = ("quality", "completeness", "coverage", "freshness")

_LEVELS = ((90.0, "excellent"), (80.0, "good"), (65.0, "fair"), (45.0, "warning"))


def quality_level(value: float | None) -> str:
    if value is None:
        return "not_computed"
    for threshold, level in _LEVELS:
        if value >= threshold:
            return level
    return "poor"


def _reason(code: str, **params: Any) -> dict[str, Any]:
    return {"code": code, "params": params}


def build_quality_explanation(assessment: DataQualityAssessment) -> dict[str, Any]:
    """Return the explanation payload persisted in metadata and served by the API."""
    facts: Mapping[str, Any] = dict(assessment.facts)
    dimensions = assessment.dimensions
    pillars = assessment.pillars
    dims: dict[str, float] = (
        {name: float(getattr(dimensions, name)) for name in dimensions.__slots__}
        if dimensions is not None
        else {}
    )
    null_counts = {kind.value: count for kind, count in assessment.null_counts}
    anomalies = {item.code: item for item in assessment.anomalies}

    intrinsic = float(pillars.intrinsic if pillars else assessment.score)
    coverage = float(pillars.analytical_coverage if pillars else 0.0)
    freshness = float(pillars.freshness if pillars else 0.0)
    completeness = float(dims.get("completeness", intrinsic))

    basis = str(facts.get("freshness_basis") or "no_rows")
    age_days = facts.get("age_days")
    historical = basis == "age" and isinstance(age_days, int) and age_days > HISTORICAL_AGE_DAYS

    quality_reasons: list[dict[str, Any]] = []
    required_missing = int(null_counts.get("required_missing", 0))
    if required_missing:
        quality_reasons.append(_reason("required_missing", n=required_missing))
    duplicates = int(facts.get("duplicates_removed") or 0)
    if duplicates:
        quality_reasons.append(_reason("exact_duplicates", n=duplicates))
    invalid = int(facts.get("invalid_values") or 0)
    if invalid:
        quality_reasons.append(_reason("invalid_values", n=invalid))
    for code in ("date_incoherence", "amount_incoherence", "blank_identifiers", "grain_duplicates"):
        item = anomalies.get(code)
        if item is not None:
            quality_reasons.append(_reason(code, n=int(item.count)))
    structural = int(facts.get("structural_nulls_excluded") or 0)
    if structural:
        quality_reasons.append(_reason("excluded_nulls", n=structural))
    if historical:
        quality_reasons.append(_reason("historical_not_penalised", days=age_days))
    if not any(r["code"] not in {"excluded_nulls", "historical_not_penalised"} for r in quality_reasons):
        quality_reasons.insert(0, _reason("no_issue"))

    completeness_reasons: list[dict[str, Any]] = []
    optional_missing = int(null_counts.get("optional_missing", 0)) + int(null_counts.get("unknown", 0))
    if required_missing:
        completeness_reasons.append(_reason("required_missing", n=required_missing))
    if optional_missing:
        completeness_reasons.append(_reason("optional_missing", n=optional_missing))
    if structural:
        completeness_reasons.append(_reason("excluded_nulls", n=structural))
    if not completeness_reasons:
        completeness_reasons.append(_reason("no_issue"))

    coverage_reasons: list[dict[str, Any]] = []
    missing_fields = [str(f) for f in (facts.get("missing_required_fields") or ())]
    if missing_fields:
        coverage_reasons.append(_reason("schema_gap", fields=missing_fields))
    else:
        coverage_reasons.append(
            _reason(
                "required_mapped",
                mapped=int(facts.get("required_mapped") or 0),
                total=int(facts.get("required_total") or 0),
            )
        )

    freshness_reasons: list[dict[str, Any]] = []
    if basis == "age":
        freshness_reasons.append(
            _reason("age_days", days=age_days, date=facts.get("newest_business_date"))
        )
        if historical:
            freshness_reasons.append(_reason("historical_not_penalised", days=age_days))
    elif basis == "no_date_column":
        freshness_reasons.append(_reason("no_date_column"))
    elif basis == "unparseable":
        freshness_reasons.append(_reason("dates_unparseable"))
    else:
        freshness_reasons.append(_reason("no_rows"))

    def entry(
        key: str,
        value: float,
        components: dict[str, float],
        reasons: list[dict[str, Any]],
        *,
        affects_headline: bool,
        applicable: bool = True,
    ) -> dict[str, Any]:
        return {
            "key": key,
            "value": round(value, 1),
            "level": quality_level(value) if applicable else "not_applicable",
            "applicable": applicable,
            "affects_headline": affects_headline,
            "components": [{"code": name, "value": round(val, 1)} for name, val in components.items()],
            "reasons": reasons,
        }

    scores = {
        "quality": entry(
            "quality",
            intrinsic,
            {
                name: dims[name]
                for name in (
                    "completeness",
                    "validity",
                    "consistency",
                    "uniqueness",
                    "type_accuracy",
                    "id_integrity",
                )
                if name in dims
            },
            quality_reasons,
            affects_headline=True,
        ),
        "completeness": entry(
            "completeness",
            completeness,
            {},
            completeness_reasons,
            affects_headline=True,
        ),
        "coverage": entry(
            "coverage",
            coverage,
            {
                name: dims[name]
                for name in ("schema_coverage", "mapping_confidence", "business_readiness")
                if name in dims
            },
            coverage_reasons,
            affects_headline=False,
        ),
        "freshness": entry(
            "freshness",
            freshness,
            {},
            freshness_reasons,
            affects_headline=False,
            applicable=basis == "age",
        ),
    }
    if basis != "age":
        scores["freshness"]["value"] = None

    return {
        "engine_version": QUALITY_ENGINE_VERSION,
        "headline": round(float(assessment.score), 1),
        "status": assessment.status.value,
        "source_type": assessment.source_type,
        "historical": historical,
        "rows": int(facts.get("rows_after") or 0),
        "scores": scores,
        "recommendations": [
            {"code": item.code, "priority": item.priority} for item in assessment.recommendations
        ],
    }


def refresh_explanation_freshness(
    explanation: Mapping[str, Any],
    *,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Re-age a persisted explanation so freshness reflects today, not the persist day.

    Only the freshness pillar is touched; the headline quality score is immutable
    here because it depends on the data, not on the calendar.
    """
    result = copy.deepcopy(dict(explanation))
    freshness = (result.get("scores") or {}).get("freshness")
    if not freshness or not freshness.get("applicable"):
        return result
    reasons = freshness.get("reasons") or []
    age_reason = next((r for r in reasons if r.get("code") == "age_days"), None)
    newest_raw = (age_reason or {}).get("params", {}).get("date")
    if not newest_raw:
        return result
    try:
        newest = date.fromisoformat(str(newest_raw))
    except ValueError:
        return result
    now = as_of or datetime.now(timezone.utc)
    age_days = max(0, (now.date() - newest).days)
    value = freshness_score_for_age(age_days)
    freshness["value"] = round(value, 1)
    freshness["level"] = quality_level(value)
    historical = age_days > HISTORICAL_AGE_DAYS
    freshness["reasons"] = [_reason("age_days", days=age_days, date=str(newest_raw))]
    if historical:
        freshness["reasons"].append(_reason("historical_not_penalised", days=age_days))
    result["historical"] = historical
    quality_reasons = [
        r
        for r in (result.get("scores", {}).get("quality", {}).get("reasons") or [])
        if r.get("code") != "historical_not_penalised"
    ]
    if historical:
        quality_reasons.append(_reason("historical_not_penalised", days=age_days))
    if "quality" in result.get("scores", {}):
        result["scores"]["quality"]["reasons"] = quality_reasons
    return result
