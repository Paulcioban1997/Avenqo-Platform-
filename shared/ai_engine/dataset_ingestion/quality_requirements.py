"""Sector / source-type field requirements for dataset quality assessment.

Required fields are the minimum needed to compute commercial KPIs for that
source type. Optional fields improve analysis when present. Not-applicable
fields must never penalize intrinsic quality when absent or sparse.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence


@dataclass(frozen=True, slots=True)
class SourceQualityRequirements:
    source_type: str
    required_fields: frozenset[str]
    optional_fields: frozenset[str]
    not_applicable_fields: frozenset[str]
    # Business grain for uniqueness: columns that identify a distinct fact row.
    # Shared order_id across line items is normal and must not count as a duplicate.
    grain_fields: tuple[str, ...]


_RETAIL_REQUIRED = frozenset({"order_timestamp", "total_amount"})
_RETAIL_OPTIONAL = frozenset(
    {
        "order_id",
        "customer_id",
        "product_id",
        "product_name",
        "product_category",
        "quantity",
        "unit_price",
        "discount_amount",
        "customer_region",
        "customer_country",
        "delivery_timestamp",
        "freight_amount",
        "currency",
    }
)
_RETAIL_NA = frozenset(
    {
        "review_text",
        "review_score",
        "review_id",
        "inventory_level",
        "churn_flag",
        "seller_id",
        "payment_id",
        "payment_method",
        "fulfillment_status",
        "financial_status",
        "order_status",
        "customer_email",
        "sku",
        "subtotal_amount",
        "tax_amount",
    }
)

_DELIVERY_REQUIRED = frozenset({"order_timestamp"})
_DELIVERY_OPTIONAL = frozenset(
    {
        "order_id",
        "customer_id",
        "total_amount",
        "fulfillment_status",
        "order_status",
        "delivery_timestamp",
        "customer_region",
        "freight_amount",
    }
)
_DELIVERY_NA = frozenset(
    {
        "review_text",
        "review_score",
        "inventory_level",
        "product_id",
        "product_name",
        "product_category",
        "unit_price",
        "quantity",
        "churn_flag",
        "sku",
    }
)

_INVOICE_REQUIRED = frozenset({"total_amount"})
_INVOICE_OPTIONAL = frozenset(
    {
        "order_id",
        "order_timestamp",
        "customer_id",
        "customer_email",
        "tax_amount",
        "subtotal_amount",
        "currency",
        "discount_amount",
        "unit_price",
        "quantity",
        "product_name",
    }
)
_INVOICE_NA = frozenset(
    {
        "review_text",
        "review_score",
        "inventory_level",
        "churn_flag",
        "delivery_timestamp",
        "fulfillment_status",
    }
)

_GENERIC_REQUIRED = frozenset()
_GENERIC_OPTIONAL = frozenset(
    {
        "order_id",
        "order_timestamp",
        "customer_id",
        "product_id",
        "product_name",
        "quantity",
        "total_amount",
        "unit_price",
    }
)
_GENERIC_NA = frozenset()


SOURCE_QUALITY_REQUIREMENTS: dict[str, SourceQualityRequirements] = {
    "retail_commerce": SourceQualityRequirements(
        source_type="retail_commerce",
        required_fields=_RETAIL_REQUIRED,
        optional_fields=_RETAIL_OPTIONAL,
        not_applicable_fields=_RETAIL_NA,
        grain_fields=("order_id", "product_id", "product_name", "quantity", "total_amount"),
    ),
    "transport_delivery": SourceQualityRequirements(
        source_type="transport_delivery",
        required_fields=_DELIVERY_REQUIRED,
        optional_fields=_DELIVERY_OPTIONAL,
        not_applicable_fields=_DELIVERY_NA,
        grain_fields=("order_id", "order_timestamp", "customer_id", "total_amount"),
    ),
    "accounting_invoice": SourceQualityRequirements(
        source_type="accounting_invoice",
        required_fields=_INVOICE_REQUIRED,
        optional_fields=_INVOICE_OPTIONAL,
        not_applicable_fields=_INVOICE_NA,
        grain_fields=("order_id", "total_amount", "order_timestamp"),
    ),
    "generic_tabular": SourceQualityRequirements(
        source_type="generic_tabular",
        required_fields=_GENERIC_REQUIRED,
        optional_fields=_GENERIC_OPTIONAL,
        not_applicable_fields=_GENERIC_NA,
        grain_fields=(),
    ),
}


_DELIVERY_NAME_TOKENS = (
    "delivery",
    "livraison",
    "shipping",
    "chauffeur",
    "driver",
    "km",
    "route",
    "expedition",
)
_INVOICE_NAME_TOKENS = ("invoice", "facture", "bill", "avoir", "receipt")
_RETAIL_NAME_TOKENS = ("superstore", "sales", "order", "product", "commerce", "retail", "vente")


def detect_source_quality_type(
    *,
    dataset_name: str = "",
    columns: Sequence[str] = (),
    canonical_fields: Sequence[str] = (),
    sector_code: str | None = None,
) -> str:
    """Infer the quality profile for a dataset from name, columns and mapping."""
    name = (dataset_name or "").casefold()
    col_blob = " ".join(str(c) for c in columns).casefold()
    canon = {str(f) for f in canonical_fields if f}
    sector = (sector_code or "").casefold()

    delivery_hits = sum(1 for token in _DELIVERY_NAME_TOKENS if token in name or token in col_blob)
    invoice_hits = sum(1 for token in _INVOICE_NAME_TOKENS if token in name or token in col_blob)
    retail_hits = sum(1 for token in _RETAIL_NAME_TOKENS if token in name or token in col_blob)

    has_commerce = bool(
        {"total_amount", "quantity", "product_name", "product_id", "order_id"} & canon
    ) or any(
        token in col_blob
        for token in ("sales", "quantity", "product", "order id", "customer id")
    )
    has_delivery_roles = delivery_hits >= 2 or any(
        token in col_blob for token in ("chauffeur", "driver", "km", "livraison")
    )

    if invoice_hits and not has_delivery_roles:
        return "accounting_invoice"
    if has_delivery_roles and not has_commerce:
        return "transport_delivery"
    if sector == "transport_logistics" and has_delivery_roles:
        return "transport_delivery"
    if has_commerce or retail_hits or sector in {"retail", "ecommerce", "wholesale"}:
        return "retail_commerce"
    if sector == "transport_logistics":
        return "transport_delivery"
    return "generic_tabular"


def requirements_for_source(
    source_type: str,
    *,
    mapped_fields: Sequence[str] = (),
) -> SourceQualityRequirements:
    """Return requirements, promoting N/A fields to optional when they are mapped."""
    base = SOURCE_QUALITY_REQUIREMENTS.get(
        source_type, SOURCE_QUALITY_REQUIREMENTS["generic_tabular"]
    )
    mapped = {str(f) for f in mapped_fields if f}
    promoted = base.not_applicable_fields & mapped
    if not promoted:
        return base
    return SourceQualityRequirements(
        source_type=base.source_type,
        required_fields=base.required_fields,
        optional_fields=base.optional_fields | promoted,
        not_applicable_fields=base.not_applicable_fields - promoted,
        grain_fields=base.grain_fields,
    )


def not_applicable_columns_for(
    requirements: SourceQualityRequirements,
    column_to_canonical: Mapping[str, str | None],
) -> frozenset[str]:
    """Columns whose canonical field is N/A for this source type."""
    return frozenset(
        column
        for column, field in column_to_canonical.items()
        if field in requirements.not_applicable_fields
    )
