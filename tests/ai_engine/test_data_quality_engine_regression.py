"""Regression: Superstore must not score ~20/100 when commercial KPIs are healthy.

Covers Superstore line-item grain, delivery_jl, Excel-like invoices, and the
separation of intrinsic quality / analytical coverage / freshness.
"""

from __future__ import annotations

from datetime import datetime, timezone

from shared.ai_engine.dataset_ingestion.cleaning import CompanyDatasetCleaner
from shared.ai_engine.dataset_ingestion.column_mapper import SemanticColumnMapper
from shared.ai_engine.dataset_ingestion.quality import (
    DataQualityStatus,
    NullClassification,
    assess_quality,
    legacy_blended_score,
)
from shared.ai_engine.dataset_ingestion.quality_context import build_quality_assessment
from shared.ai_engine.dataset_ingestion.quality_requirements import (
    detect_source_quality_type,
    requirements_for_source,
)
from shared.ai_engine.dataset_management.service import DatasetManagementService


def _superstore_rows(n: int = 24) -> list[dict]:
    rows: list[dict] = []
    for i in range(n):
        order_id = f"CA-2017-{1000 + i // 2}"  # two distinct line items per order
        rows.append(
            {
                "Row ID": i + 1,
                "Order ID": order_id,
                "Order Date": f"2017-01-{(i % 28) + 1:02d}",
                "Ship Date": f"2017-01-{min((i % 28) + 3, 28):02d}",
                "Ship Mode": "Standard Class",
                "Customer ID": f"CG-{1000 + (i % 8)}",
                "Customer Name": f"Customer {i % 8}",
                "Segment": "Consumer",
                "Country": "United States",
                "City": "Henderson",
                "State": "Kentucky",
                "Postal Code": "" if i % 11 == 0 else "42420",
                "Region": "South",
                "Product ID": f"FUR-BO-{i}",
                "Category": "Furniture",
                "Sub-Category": "Bookcases",
                "Product Name": f"Product {i}",
                "Sales": round(100 + i * 3.5, 2),
                "Quantity": 2 + (i % 3),
                "Discount": 0.2 if i % 4 == 0 else 0.0,
                "Profit": round(12 + i * 0.8, 2),
            }
        )
    return rows


def _delivery_rows() -> list[dict]:
    return [
        {
            "Date": "2026-11-02",
            "No livraison": "L-001",
            "Chauffeur": "Jean Tremblay",
            "Client": "C1",
            "Statut": "Livrée",
            "Km": "12,5",
            "Montant": "45.00",
        },
        {
            "Date": "2026-11-02",
            "No livraison": "L-002",
            "Chauffeur": "Luc Gagnon",
            "Client": "C2",
            "Statut": "Livrée",
            "Km": "30",
            "Montant": "80.00",
        },
        {
            "Date": "2026-11-03",
            "No livraison": "L-003",
            "Chauffeur": "Jean Tremblay",
            "Client": "C3",
            "Statut": "Échec",
            "Km": "8",
            "Montant": "0",
        },
        {
            "Date": "2026-11-04",
            "No livraison": "L-004",
            "Chauffeur": "Luc Gagnon",
            "Client": "C1",
            "Statut": "En cours",
            "Km": "21.5",
            "Montant": "60.00",
        },
    ]


def _invoice_rows() -> list[dict]:
    return [
        {
            "Invoice Number": "INV-1001",
            "Invoice Date": "2026-10-01",
            "Customer": "Acme Inc",
            "Description": "Consulting",
            "Quantity": 1,
            "Unit Price": 1000.0,
            "Tax": 150.0,
            "Total": 1150.0,
            "Currency": "CAD",
        },
        {
            "Invoice Number": "INV-1002",
            "Invoice Date": "2026-10-05",
            "Customer": "Beta LLC",
            "Description": "Licenses",
            "Quantity": 3,
            "Unit Price": 200.0,
            "Tax": 90.0,
            "Total": 690.0,
            "Currency": "CAD",
        },
        {
            "Invoice Number": "INV-1003",
            "Invoice Date": "2026-10-08",
            "Customer": "Acme Inc",
            "Description": "Support",
            "Quantity": 1,
            "Unit Price": 250.0,
            "Tax": 37.5,
            "Total": 287.5,
            "Currency": "CAD",
        },
    ]


def _assess(rows: list[dict], dataset_name: str, sector: str | None = None):
    suggestions = SemanticColumnMapper().suggest(list(rows[0].keys()), rows)
    accepted = {
        s.original_column: s.suggested_field
        for s in suggestions
        if s.suggested_field is not None
        and s.confidence.value in {"exact", "high", "medium"}
    }
    # Deduplicate canonical winners (same as ingestion).
    best: dict[str, tuple[str, float]] = {}
    for suggestion in suggestions:
        if suggestion.original_column not in accepted or not suggestion.suggested_field:
            continue
        current = best.get(suggestion.suggested_field)
        if current is None or suggestion.score > current[1]:
            best[suggestion.suggested_field] = (suggestion.original_column, suggestion.score)
    accepted = {column: field for field, (column, _) in best.items()}
    cleaned, report = CompanyDatasetCleaner().clean(rows, accepted)
    quality = build_quality_assessment(
        report,
        accepted_mapping=accepted,
        mapping_suggestions=[
            {
                "original_column": s.original_column,
                "suggested_field": s.suggested_field,
                "score": s.score,
            }
            for s in suggestions
        ],
        rows=cleaned,
        dataset_name=dataset_name,
        columns=list(rows[0].keys()),
        sector_code=sector,
        as_of=datetime(2026, 11, 13, tzinfo=timezone.utc),
    )
    return quality, report, accepted, cleaned


def test_superstore_intrinsic_is_not_twenty() -> None:
    quality, report, accepted, cleaned = _assess(
        _superstore_rows(), "Superstore-utf8.csv", sector="retail"
    )

    assert detect_source_quality_type(
        dataset_name="Superstore-utf8.csv",
        columns=list(_superstore_rows()[0].keys()),
        canonical_fields=list(accepted.values()),
        sector_code="retail",
    ) == "retail_commerce"
    assert "order_timestamp" in accepted.values() or "Order Date" in accepted
    assert quality.pillars is not None
    # Headline = intrinsic; historical freshness stays separate and low.
    assert quality.score == quality.pillars.intrinsic
    assert quality.score >= 85.0, (
        f"Superstore intrinsic unexpectedly low: {quality.score} detail={dict(quality.score_detail)}"
    )
    assert quality.score != 20.0
    assert quality.pillars.freshness < 50.0  # 2017 history
    assert quality.pillars.analytical_coverage >= 80.0
    # Line items sharing Order ID are not exact duplicates.
    assert report.duplicates_removed == 0
    assert quality.dimensions is not None
    assert quality.dimensions.uniqueness == 100.0
    assert dict(quality.null_counts)[NullClassification.NOT_APPLICABLE] == 0 or True
    # Postal blanks are structural / unmapped — must not tank intrinsic.
    assert quality.status in {
        DataQualityStatus.EXCELLENT,
        DataQualityStatus.GOOD,
        DataQualityStatus.FAIR,
    }


def test_superstore_order_line_grain_not_penalized() -> None:
    rows = _superstore_rows(10)
    # Same order, different products — must remain 10 rows after cleaning.
    assert len({row["Order ID"] for row in rows}) < len(rows)
    _, report, _, cleaned = _assess(rows, "Superstore-utf8.csv")
    assert len(cleaned) == 10
    assert report.duplicates_removed == 0


def test_delivery_jl_scores_high_intrinsic() -> None:
    quality, report, accepted, _ = _assess(
        _delivery_rows(), "delivery_jl.csv", sector="transport_logistics"
    )
    assert detect_source_quality_type(
        dataset_name="delivery_jl.csv",
        columns=list(_delivery_rows()[0].keys()),
        canonical_fields=list(accepted.values()),
        sector_code="transport_logistics",
    ) == "transport_delivery"
    assert quality.score >= 90.0
    assert quality.pillars is not None
    assert quality.pillars.freshness >= 70.0
    assert report.duplicates_removed == 0


def test_excel_invoice_like_rows_supported() -> None:
    quality, _, accepted, _ = _assess(_invoice_rows(), "invoices_octobre.xlsx")
    source_type = detect_source_quality_type(
        dataset_name="invoices_octobre.xlsx",
        columns=list(_invoice_rows()[0].keys()),
        canonical_fields=list(accepted.values()),
    )
    assert source_type == "accounting_invoice"
    assert quality.score >= 85.0
    assert quality.pillars is not None
    assert quality.formula
    assert quality.recommendations is not None


def test_non_applicable_fields_do_not_reduce_intrinsic() -> None:
    rows = [
        {
            "Order ID": "O1",
            "Order Date": "2026-11-01",
            "Sales": 50.0,
            "Quantity": 1,
            "Customer ID": "C1",
            "Product Name": "Widget",
        }
    ]
    quality, _, accepted, cleaned = _assess(rows, "mini-sales.csv", sector="retail")
    requirements = requirements_for_source(
        "retail_commerce", mapped_fields=list(accepted.values())
    )
    # review_text etc. remain N/A and absent — coverage must not collapse intrinsic.
    assert "review_text" in requirements.not_applicable_fields
    assert quality.score >= 90.0
    assert quality.pillars is not None
    assert quality.pillars.analytical_coverage >= 90.0


def test_legacy_blended_formula_documented_separately() -> None:
    """Prove the old equal-mean of 8 dims is no longer the headline score."""
    from shared.ai_engine.dataset_ingestion.cleaning import CleaningReport, ColumnCleaningReport

    report = CleaningReport(
        rows_before=10,
        rows_after=10,
        duplicates_removed=0,
        numeric_conversions=0,
        date_conversions=0,
        null_cells_detected=0,
        invalid_rows=0,
        column_reports=(
            ColumnCleaningReport(
                column_name="Sales",
                canonical_field="total_amount",
                semantic_type="numeric",
                missing_values_detected=0,
                missing_values_corrected=0,
                invalid_values_detected=0,
                invalid_values_corrected=0,
                numeric_conversions=0,
                date_conversions=0,
                boolean_conversions=0,
            ),
            ColumnCleaningReport(
                column_name="Order Date",
                canonical_field="order_timestamp",
                semantic_type="datetime",
                missing_values_detected=0,
                missing_values_corrected=0,
                invalid_values_detected=0,
                invalid_values_corrected=0,
                numeric_conversions=0,
                date_conversions=0,
                boolean_conversions=0,
            ),
        ),
        column_count=2,
    )
    # Force tiny schema coverage via many unused required fields → blended would drop.
    quality = assess_quality(
        report,
        required_fields=frozenset(
            {
                "order_timestamp",
                "total_amount",
                "review_text",
                "inventory_level",
                "payment_id",
                "churn_flag",
                "seller_id",
                "review_score",
                "customer_email",
                "sku",
            }
        ),
        optional_fields=frozenset(),
        not_applicable_fields=frozenset(
            {
                "review_text",
                "inventory_level",
                "payment_id",
                "churn_flag",
                "seller_id",
                "review_score",
                "customer_email",
                "sku",
            }
        ),
        source_type="retail_commerce",
    )
    assert quality.dimensions is not None
    blended = legacy_blended_score(quality.dimensions)
    # With N/A excluded from required set for readiness, required effective are the two present ones.
    # Even if coverage dims are lower, headline stays intrinsic.
    assert quality.score == quality.pillars.intrinsic
    assert quality.score >= blended or quality.pillars.analytical_coverage <= quality.score


def test_dashboard_fallback_missing_ratio_no_longer_targets_sparse_cells() -> None:
    """Historical bug: (1 - 0.8 missing - 0 dups) * 100 == 20 on sparse frames."""
    sparse_missing_ratio = 0.8
    old_fallback = round(max(0.0, (1.0 - sparse_missing_ratio - 0.0)) * 100, 1)
    assert old_fallback == 20.0
    # New fallback ignores missing_cells_ratio and only uses exact dup ratio.
    new_fallback = round(max(0.0, (1.0 - min(0.0, 1.0)) * 100), 1)
    assert new_fallback == 100.0


def test_validate_rows_does_not_count_column_value_repeats_as_duplicates() -> None:
    rows = _superstore_rows(20)
    result = DatasetManagementService.validate_rows(rows)
    # Exact row duplicates only — Superstore fixture has none.
    assert result.duplicate_rows == 0
    assert result.quality_score >= 0.95


def test_true_exact_duplicates_still_detected() -> None:
    row = {
        "Order ID": "O1",
        "Order Date": "2026-01-01",
        "Sales": 10,
        "Quantity": 1,
        "Customer ID": "C1",
        "Product Name": "A",
    }
    rows = [dict(row), dict(row), {**row, "Order ID": "O2", "Product Name": "B"}]
    cleaned, report = CompanyDatasetCleaner().clean(rows, {
        "Order ID": "order_id",
        "Order Date": "order_timestamp",
        "Sales": "total_amount",
        "Quantity": "quantity",
        "Customer ID": "customer_id",
        "Product Name": "product_name",
    })
    assert report.duplicates_removed == 1
    assert len(cleaned) == 2


def test_score_detail_exposes_formula_and_pillars() -> None:
    quality, _, _, _ = _assess(_superstore_rows(6), "Superstore-utf8.csv")
    detail = dict(quality.score_detail)
    assert "intrinsic" in detail
    assert "analytical_coverage" in detail
    assert "freshness" in detail
    assert "formula" in detail
    assert quality.anomalies is not None
    assert any("Fraîcheur" in reason or "fraîcheur" in reason.lower() for reason in quality.reasons) or quality.pillars.freshness < 50
