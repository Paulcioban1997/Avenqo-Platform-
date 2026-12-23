"""Provider-neutral, explainable dataset quality assessment.

Headline score = intrinsic quality only. Analytical coverage and freshness are
reported as separate pillars and must never inflate or silently drag the
headline score when commercial KPIs already compute from present columns.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any

from shared.ai_engine.dataset_ingestion.cleaning import CleaningReport, ColumnCleaningReport
from shared.ai_engine.dataset_ingestion.date_parsing import parse_date


def _coerce_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time(), tzinfo=timezone.utc)
    parsed, ok = parse_date(value)
    if not ok or parsed is None:
        return None
    if isinstance(parsed, datetime):
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    if isinstance(parsed, date) and not isinstance(parsed, datetime):
        return datetime.combine(parsed, datetime.min.time(), tzinfo=timezone.utc)
    if isinstance(parsed, str):
        try:
            dt = datetime.fromisoformat(parsed.replace("Z", "+00:00"))
        except ValueError:
            return None
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return None


class DataQualityStatus(str, Enum):
    EXCELLENT = "excellent"
    GOOD = "good"
    FAIR = "fair"
    WARNING = "warning"
    POOR = "poor"
    BLOCKED = "blocked"


class NullClassification(str, Enum):
    REQUIRED_MISSING = "required_missing"
    OPTIONAL_MISSING = "optional_missing"
    NOT_APPLICABLE = "not_applicable"
    UNKNOWN = "unknown"
    STRUCTURAL_NULL = "structural_null"


@dataclass(frozen=True, slots=True)
class QualityDimensions:
    completeness: float
    validity: float
    consistency: float
    uniqueness: float
    type_accuracy: float
    schema_coverage: float
    business_readiness: float
    mapping_confidence: float
    id_integrity: float = 100.0


@dataclass(frozen=True, slots=True)
class QualityPillars:
    intrinsic: float
    analytical_coverage: float
    freshness: float


@dataclass(frozen=True, slots=True)
class QualityAnomaly:
    code: str
    severity: str
    message: str
    field: str | None = None
    count: int = 0


@dataclass(frozen=True, slots=True)
class QualityRecommendation:
    code: str
    message: str
    priority: str = "medium"


@dataclass(frozen=True, slots=True)
class DataQualityAssessment:
    status: DataQualityStatus
    reasons: tuple[str, ...]
    score: float = 0.0
    dimensions: QualityDimensions | None = None
    null_counts: tuple[tuple[NullClassification, int], ...] = ()
    pillars: QualityPillars | None = None
    anomalies: tuple[QualityAnomaly, ...] = ()
    recommendations: tuple[QualityRecommendation, ...] = ()
    formula: str = ""
    score_detail: tuple[tuple[str, float | str], ...] = ()
    source_type: str = "generic_tabular"
    facts: tuple[tuple[str, Any], ...] = ()


_FORMULA = (
    "intrinsic = mean(completeness, validity, consistency, uniqueness, "
    "type_accuracy, id_integrity); "
    "analytical_coverage = mean(schema_coverage, mapping_confidence, business_readiness); "
    "freshness = age score from newest business date; "
    "headline_score = intrinsic (coverage & freshness reported separately)"
)

_HISTORICAL_FRESHNESS_DAYS = 90
_STALE_FRESHNESS_DAYS = 365


def assess_quality(
    cleaning_report: CleaningReport,
    *,
    required_fields: frozenset[str] = frozenset(),
    optional_fields: frozenset[str] = frozenset(),
    not_applicable_columns: frozenset[str] = frozenset(),
    not_applicable_fields: frozenset[str] = frozenset(),
    mapping_confidences: tuple[float, ...] = (),
    rows: Sequence[Mapping[str, Any]] = (),
    column_to_canonical: Mapping[str, str | None] | None = None,
    grain_fields: Sequence[str] = (),
    source_type: str = "generic_tabular",
    as_of: datetime | None = None,
) -> DataQualityAssessment:
    reasons: list[str] = []
    anomalies: list[QualityAnomaly] = []
    recommendations: list[QualityRecommendation] = []

    if cleaning_report.rows_after == 0:
        return DataQualityAssessment(
            status=DataQualityStatus.BLOCKED,
            reasons=("Aucune ligne exploitable après nettoyage.",),
            score=0.0,
            pillars=QualityPillars(intrinsic=0.0, analytical_coverage=0.0, freshness=0.0),
            anomalies=(
                QualityAnomaly(
                    code="no_rows",
                    severity="critical",
                    message="Aucune ligne exploitable après nettoyage.",
                    count=0,
                ),
            ),
            recommendations=(
                QualityRecommendation(
                    code="reimport",
                    message="Réimportez un fichier contenant au moins une ligne de données métier.",
                    priority="high",
                ),
            ),
            formula=_FORMULA,
            score_detail=(("headline", 0.0), ("intrinsic", 0.0)),
            source_type=source_type,
        )

    column_map = dict(column_to_canonical or {})
    if not column_map:
        column_map = {
            column.column_name: column.canonical_field
            for column in cleaning_report.column_reports
        }

    null_counts = {classification: 0 for classification in NullClassification}
    mapped_fields: set[str] = set()
    applicable_cells = 0
    applicable_missing = 0

    for column in cleaning_report.column_reports:
        field = column.canonical_field
        if field:
            mapped_fields.add(field)
        missing = column.missing_values_detected
        rows_n = max(cleaning_report.rows_after, 1)
        is_na_column = (
            column.column_name in not_applicable_columns
            or (field is not None and field in not_applicable_fields)
        )
        is_structural = field is None and not is_na_column

        if is_na_column:
            if missing:
                null_counts[NullClassification.NOT_APPLICABLE] += missing
            continue
        if is_structural:
            if missing:
                null_counts[NullClassification.STRUCTURAL_NULL] += missing
            continue

        # Applicable mapped column (required, optional, or other mapped business field)
        applicable_cells += rows_n
        applicable_missing += missing
        if not missing:
            continue
        if field in required_fields:
            null_counts[NullClassification.REQUIRED_MISSING] += missing
        elif field in optional_fields or field is not None:
            # Known mapped optional / contextual field: optional missing, not UNKNOWN.
            null_counts[NullClassification.OPTIONAL_MISSING] += missing
        else:
            null_counts[NullClassification.UNKNOWN] += missing

    classified = sum(null_counts.values())
    leftover = max(cleaning_report.null_cells_detected - classified, 0)
    if leftover and cleaning_report.column_reports:
        # Prefer not inventing UNKNOWN when column reports already classified nulls.
        null_counts[NullClassification.STRUCTURAL_NULL] += leftover
    elif leftover:
        null_counts[NullClassification.UNKNOWN] += leftover
        if applicable_cells == 0:
            # Reconstructed reports without column_reports: avoid treating every
            # leftover null as an applicable defect against row_count only.
            applicable_cells = max(
                cleaning_report.rows_after * max(cleaning_report.column_count, 1),
                leftover,
                1,
            )
            applicable_missing = leftover

    if applicable_cells <= 0:
        applicable_cells = max(
            cleaning_report.rows_after * max(len(cleaning_report.column_reports), cleaning_report.column_count, 1),
            1,
        )
        applicable_missing = (
            null_counts[NullClassification.REQUIRED_MISSING]
            + null_counts[NullClassification.OPTIONAL_MISSING]
            + null_counts[NullClassification.UNKNOWN]
        )

    invalid_values = cleaning_report.invalid_values_detected
    completeness = 100.0 * (1.0 - min(applicable_missing / applicable_cells, 1.0))
    validity = 100.0 * (1.0 - min(invalid_values / applicable_cells, 1.0))
    type_accuracy = validity

    # Exact-row duplicates only. Shared order_id across distinct line items is NOT a defect.
    uniqueness = 100.0 * (
        1.0 - cleaning_report.duplicates_removed / max(cleaning_report.rows_before, 1)
    )
    if cleaning_report.duplicates_removed:
        anomalies.append(
            QualityAnomaly(
                code="exact_duplicates",
                severity="medium",
                message=(
                    f"{cleaning_report.duplicates_removed} ligne(s) strictement identique(s) "
                    "supprimée(s) (grain métier respecté : lignes distinctes d'une même commande conservées)."
                ),
                count=cleaning_report.duplicates_removed,
            )
        )

    schema_coverage = (
        100.0
        if not required_fields
        else 100.0 * len(required_fields & mapped_fields) / len(required_fields)
    )
    mapping_confidence = (
        100.0 * sum(mapping_confidences) / len(mapping_confidences)
        if mapping_confidences
        else schema_coverage
    )
    required_missing = null_counts[NullClassification.REQUIRED_MISSING]
    business_readiness = (
        0.0
        if required_missing
        else min(completeness, validity, schema_coverage)
    )

    consistency, consistency_anomalies = _assess_consistency(
        rows=rows,
        column_map=column_map,
    )
    anomalies.extend(consistency_anomalies)

    id_integrity, id_anomalies = _assess_id_integrity(
        rows=rows,
        column_map=column_map,
        required_fields=required_fields,
        grain_fields=grain_fields,
    )
    anomalies.extend(id_anomalies)

    dimensions = QualityDimensions(
        completeness=round(completeness, 2),
        validity=round(validity, 2),
        consistency=round(consistency, 2),
        uniqueness=round(uniqueness, 2),
        type_accuracy=round(type_accuracy, 2),
        schema_coverage=round(schema_coverage, 2),
        business_readiness=round(business_readiness, 2),
        mapping_confidence=round(mapping_confidence, 2),
        id_integrity=round(id_integrity, 2),
    )

    intrinsic = round(
        (
            dimensions.completeness
            + dimensions.validity
            + dimensions.consistency
            + dimensions.uniqueness
            + dimensions.type_accuracy
            + dimensions.id_integrity
        )
        / 6.0,
        2,
    )
    analytical_coverage = round(
        (
            dimensions.schema_coverage
            + dimensions.mapping_confidence
            + dimensions.business_readiness
        )
        / 3.0,
        2,
    )
    freshness, freshness_anomalies, freshness_reasons, freshness_facts = _assess_freshness(
        rows=rows,
        column_map=column_map,
        source_type=source_type,
        as_of=as_of,
    )
    anomalies.extend(freshness_anomalies)
    reasons.extend(freshness_reasons)

    pillars = QualityPillars(
        intrinsic=intrinsic,
        analytical_coverage=analytical_coverage,
        freshness=round(freshness, 2),
    )
    # Headline score is intrinsic only — never inflate with coverage/freshness.
    score = intrinsic

    if required_missing:
        status = DataQualityStatus.BLOCKED
        reasons.append(f"{required_missing} valeur(s) requise(s) manquante(s).")
        anomalies.append(
            QualityAnomaly(
                code="required_missing",
                severity="critical",
                message=f"{required_missing} valeur(s) requise(s) manquante(s) pour le type {source_type}.",
                count=required_missing,
            )
        )
        recommendations.append(
            QualityRecommendation(
                code="fill_required",
                message="Complétez les champs requis du type de source (dates / montants / identifiants métier).",
                priority="high",
            )
        )
    elif score >= 90:
        status = DataQualityStatus.EXCELLENT
    elif score >= 80:
        status = DataQualityStatus.GOOD
    elif score >= 65:
        status = DataQualityStatus.FAIR
    elif score >= 45:
        status = DataQualityStatus.WARNING
    else:
        status = DataQualityStatus.POOR

    structural = (
        null_counts[NullClassification.STRUCTURAL_NULL]
        + null_counts[NullClassification.NOT_APPLICABLE]
    )
    if structural:
        reasons.append(f"{structural} valeur(s) non applicable(s)/structurelle(s) exclue(s) du score intrinsèque.")
    if cleaning_report.duplicates_removed:
        reasons.append(
            f"{cleaning_report.duplicates_removed} doublon(s) exact(s) retiré(s) "
            "(les lignes distinctes d'une même commande ne sont pas pénalisées)."
        )
    if dimensions.schema_coverage < 100 and required_fields:
        missing_req = sorted(required_fields - mapped_fields)
        anomalies.append(
            QualityAnomaly(
                code="schema_gap",
                severity="medium",
                message=(
                    "Couverture analytique incomplète : champs requis absents : "
                    + ", ".join(missing_req)
                ),
                count=len(missing_req),
            )
        )
        recommendations.append(
            QualityRecommendation(
                code="map_required",
                message="Mappez ou ajoutez les colonnes requises pour améliorer la couverture analytique (score séparé).",
                priority="medium",
            )
        )
    if dimensions.validity < 95 and invalid_values:
        recommendations.append(
            QualityRecommendation(
                code="fix_invalids",
                message="Corrigez les valeurs invalides (dates / montants) signalées dans le rapport de nettoyage.",
                priority="high",
            )
        )
    if pillars.freshness < 50 and source_type != "generic_tabular":
        recommendations.append(
            QualityRecommendation(
                code="refresh_source",
                message=(
                    "Les données sont historiques ou périmées : la fraîcheur est basse, "
                    "mais cela n'affecte pas le score intrinsèque si les lignes sont saines."
                ),
                priority="low",
            )
        )
    if not reasons:
        reasons.append("Aucune anomalie significative détectée sur la qualité intrinsèque.")

    score_detail = (
        ("headline", score),
        ("intrinsic", pillars.intrinsic),
        ("analytical_coverage", pillars.analytical_coverage),
        ("freshness", pillars.freshness),
        ("completeness", dimensions.completeness),
        ("validity", dimensions.validity),
        ("consistency", dimensions.consistency),
        ("uniqueness", dimensions.uniqueness),
        ("type_accuracy", dimensions.type_accuracy),
        ("id_integrity", dimensions.id_integrity),
        ("schema_coverage", dimensions.schema_coverage),
        ("mapping_confidence", dimensions.mapping_confidence),
        ("business_readiness", dimensions.business_readiness),
        ("source_type", source_type),
        ("formula", _FORMULA),
    )

    return DataQualityAssessment(
        status=status,
        reasons=tuple(reasons),
        score=score,
        dimensions=dimensions,
        null_counts=tuple(null_counts.items()),
        pillars=pillars,
        anomalies=tuple(anomalies),
        recommendations=tuple(recommendations),
        formula=_FORMULA,
        score_detail=score_detail,
        source_type=source_type,
        facts=tuple(
            {
                **freshness_facts,
                "rows_after": cleaning_report.rows_after,
                "applicable_cells": applicable_cells,
                "applicable_missing": applicable_missing,
                "invalid_values": invalid_values,
                "duplicates_removed": cleaning_report.duplicates_removed,
                "required_total": len(required_fields),
                "required_mapped": len(required_fields & mapped_fields),
                "missing_required_fields": tuple(sorted(required_fields - mapped_fields)),
                "structural_nulls_excluded": structural,
            }.items()
        ),
    )


def _canonical_value(
    row: Mapping[str, Any],
    column_map: Mapping[str, str | None],
    field: str,
) -> Any:
    for column, canon in column_map.items():
        if canon == field and column in row:
            return row.get(column)
    if field in row:
        return row.get(field)
    return None


def _assess_consistency(
    *,
    rows: Sequence[Mapping[str, Any]],
    column_map: Mapping[str, str | None],
) -> tuple[float, list[QualityAnomaly]]:
    if not rows:
        return 100.0, []

    sample = list(rows[:5000])
    checks = 0
    failures = 0
    date_failures = 0
    amount_failures = 0

    has_order_date = any(v == "order_timestamp" for v in column_map.values()) or any(
        "order_timestamp" in r for r in sample[:1]
    )
    has_delivery = any(v == "delivery_timestamp" for v in column_map.values())
    has_qty = any(v == "quantity" for v in column_map.values())
    has_price = any(v == "unit_price" for v in column_map.values())
    has_total = any(v == "total_amount" for v in column_map.values())

    for row in sample:
        if has_order_date and has_delivery:
            order_dt = _coerce_datetime(_canonical_value(row, column_map, "order_timestamp"))
            delivery_dt = _coerce_datetime(_canonical_value(row, column_map, "delivery_timestamp"))
            if order_dt is not None and delivery_dt is not None:
                checks += 1
                if delivery_dt.date() < order_dt.date():
                    failures += 1
                    date_failures += 1

        if has_qty and has_price and has_total:
            qty = _as_float(_canonical_value(row, column_map, "quantity"))
            price = _as_float(_canonical_value(row, column_map, "unit_price"))
            total = _as_float(_canonical_value(row, column_map, "total_amount"))
            if qty is not None and price is not None and total is not None and qty >= 0 and price >= 0:
                checks += 1
                expected = qty * price
                # Allow discount-driven divergence up to 60% or $1 absolute.
                tolerance = max(1.0, abs(expected) * 0.60)
                if abs(expected - total) > tolerance and expected > 0:
                    failures += 1
                    amount_failures += 1

    if checks == 0:
        return 100.0, []

    score = 100.0 * (1.0 - failures / checks)
    anomalies: list[QualityAnomaly] = []
    if date_failures:
        anomalies.append(
            QualityAnomaly(
                code="date_incoherence",
                severity="medium",
                message=f"{date_failures} ligne(s) avec date de livraison antérieure à la date de commande.",
                field="delivery_timestamp",
                count=date_failures,
            )
        )
    if amount_failures:
        anomalies.append(
            QualityAnomaly(
                code="amount_incoherence",
                severity="medium",
                message=(
                    f"{amount_failures} ligne(s) où quantité × prix unitaire "
                    "est incohérent avec le montant total (hors remise plausible)."
                ),
                field="total_amount",
                count=amount_failures,
            )
        )
    return score, anomalies


def _assess_id_integrity(
    *,
    rows: Sequence[Mapping[str, Any]],
    column_map: Mapping[str, str | None],
    required_fields: frozenset[str],
    grain_fields: Sequence[str],
) -> tuple[float, list[QualityAnomaly]]:
    if not rows:
        return 100.0, []

    sample = list(rows[:5000])
    id_fields = [
        field
        for field in ("order_id", "customer_id", "product_id", "payment_id", "review_id")
        if field in column_map.values() or field in required_fields
    ]
    if not id_fields and not grain_fields:
        return 100.0, []

    blank_ids = 0
    id_checks = 0
    for row in sample:
        for field in id_fields:
            value = _canonical_value(row, column_map, field)
            id_checks += 1
            if value is None or str(value).strip() == "":
                blank_ids += 1

    mapped_values = set(column_map.values())
    grain = tuple(
        field
        for field in (grain_fields or ("order_id", "product_name", "total_amount"))
        if field in mapped_values
    )
    # Require a real identifier in the grain so sparse unmapped deliveries
    # (date-only fingerprints) are not flagged as duplicates.
    id_like = {"order_id", "product_id", "payment_id", "review_id", "customer_id", "sku"}
    true_dup_grain = 0
    if grain and (id_like & set(grain)):
        seen: set[tuple[str, ...]] = set()
        for row in sample:
            fingerprint = tuple(
                str(_canonical_value(row, column_map, field) or "").strip() for field in grain
            )
            if not any(fingerprint):
                continue
            # Skip fingerprints with blank identifiers — incomplete keys are not duplicates.
            id_parts = [
                str(_canonical_value(row, column_map, field) or "").strip()
                for field in grain
                if field in id_like
            ]
            if id_parts and not any(id_parts):
                continue
            if fingerprint in seen:
                true_dup_grain += 1
            else:
                seen.add(fingerprint)

    anomalies: list[QualityAnomaly] = []
    penalty = 0.0
    if id_checks:
        blank_ratio = blank_ids / id_checks
        penalty += blank_ratio * 60.0
        if blank_ids:
            anomalies.append(
                QualityAnomaly(
                    code="blank_identifiers",
                    severity="high" if blank_ratio > 0.05 else "medium",
                    message=f"{blank_ids} identifiant(s) métier vide(s) sur les champs surveillés.",
                    count=blank_ids,
                )
            )
    if sample and true_dup_grain:
        grain_ratio = true_dup_grain / len(sample)
        penalty += min(40.0, grain_ratio * 100.0)
        anomalies.append(
            QualityAnomaly(
                code="grain_duplicates",
                severity="medium",
                message=(
                    f"{true_dup_grain} ligne(s) dupliquée(s) au grain métier "
                    f"({', '.join(grain)}), distinct des simples lignes d'une même commande."
                ),
                count=true_dup_grain,
            )
        )

    return max(0.0, 100.0 - penalty), anomalies


def freshness_score_for_age(age_days: int) -> float:
    """Banded freshness score; shared with explanation refresh so both stay aligned."""
    if age_days <= 7:
        return 100.0
    if age_days <= 30:
        return 90.0
    if age_days <= _HISTORICAL_FRESHNESS_DAYS:
        return 70.0
    if age_days <= _STALE_FRESHNESS_DAYS:
        return 40.0
    return 15.0


def _assess_freshness(
    *,
    rows: Sequence[Mapping[str, Any]],
    column_map: Mapping[str, str | None],
    source_type: str,
    as_of: datetime | None,
) -> tuple[float, list[QualityAnomaly], list[str], dict[str, Any]]:
    if not rows:
        return 100.0, [], [], {"freshness_basis": "no_rows"}

    date_fields = [
        field
        for field in ("order_timestamp", "delivery_timestamp")
        if field in column_map.values()
    ]
    if not date_fields:
        # No temporal column: freshness not applicable — neutral 100, no penalty.
        return 100.0, [], [], {"freshness_basis": "no_date_column"}

    newest: datetime | None = None
    for row in rows[:5000]:
        for field in date_fields:
            dt = _coerce_datetime(_canonical_value(row, column_map, field))
            if dt is None:
                continue
            if newest is None or dt > newest:
                newest = dt

    if newest is None:
        return 50.0, [
            QualityAnomaly(
                code="freshness_unparseable",
                severity="low",
                message="Impossible de déterminer la fraîcheur : dates métier non parsables.",
                count=0,
            )
        ], ["Fraîcheur indéterminée (dates non parsables)."], {"freshness_basis": "unparseable"}

    now = as_of or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    age_days = max(0, (now - newest).days)

    # Historical retail dumps (e.g. Superstore 2017) stay low on freshness without
    # touching intrinsic quality — that separation is the point of pillars.
    score = freshness_score_for_age(age_days)

    anomalies: list[QualityAnomaly] = []
    reasons: list[str] = []
    if score <= 40:
        anomalies.append(
            QualityAnomaly(
                code="stale_data",
                severity="low",
                message=(
                    f"Données historiques : dernière date métier il y a {age_days} jour(s) "
                    f"(type={source_type}). Fraîcheur séparée du score intrinsèque."
                ),
                field=date_fields[0],
                count=age_days,
            )
        )
        reasons.append(
            f"Fraîcheur basse ({age_days} j.) — score intrinsèque non pénalisé pour un historique CSV."
        )
    facts = {
        "freshness_basis": "age",
        "age_days": age_days,
        "newest_business_date": newest.date().isoformat(),
    }
    return score, anomalies, reasons, facts


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.replace("$", "").replace("€", "").replace(",", "").strip()
        try:
            return float(cleaned)
        except ValueError:
            return None
    return None


def legacy_blended_score(dimensions: QualityDimensions) -> float:
    """Previous equal-mean of the original 8 dimensions (for before/after reports)."""
    names = (
        "completeness",
        "validity",
        "consistency",
        "uniqueness",
        "type_accuracy",
        "schema_coverage",
        "business_readiness",
        "mapping_confidence",
    )
    return round(sum(getattr(dimensions, name) for name in names) / 8.0, 2)


def column_reports_from_dicts(
    items: Sequence[Mapping[str, Any]],
) -> tuple[ColumnCleaningReport, ...]:
    """Rebuild column reports persisted in dataset metadata."""
    reports: list[ColumnCleaningReport] = []
    for item in items:
        reports.append(
            ColumnCleaningReport(
                column_name=str(item.get("column_name") or ""),
                canonical_field=item.get("canonical_field"),
                semantic_type=str(item.get("semantic_type") or item.get("final_type") or "text"),
                missing_values_detected=int(
                    item.get("missing_values_detected")
                    or item.get("null_count_before")
                    or 0
                ),
                missing_values_corrected=int(item.get("missing_values_corrected") or 0),
                invalid_values_detected=int(item.get("invalid_values_detected") or 0),
                invalid_values_corrected=int(item.get("invalid_values_corrected") or 0),
                numeric_conversions=int(item.get("numeric_conversions") or 0),
                date_conversions=int(item.get("date_conversions") or 0),
                boolean_conversions=int(item.get("boolean_conversions") or 0),
                original_name=str(item.get("original_name") or item.get("column_name") or ""),
                original_type=str(item.get("original_type") or "text"),
                final_type=str(item.get("final_type") or item.get("semantic_type") or "text"),
                modified_count=int(item.get("modified_count") or 0),
                error_count=int(item.get("error_count") or 0),
                quality_score=float(item.get("quality_score") or 100.0),
            )
        )
    return tuple(reports)
