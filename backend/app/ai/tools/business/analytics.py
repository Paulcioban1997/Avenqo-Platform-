"""Agrégations business en lecture seule, calculées sur `PreparedCompanyDataset`.

Aucune donnée fictive : tout est calculé depuis les lignes réelles du
tenant (Phase 26/27). Aucun entraînement de modèle n'est déclenché ici.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from typing import Any

from shared.ai_engine.dataset_ingestion.canonical_fields import CANONICAL_FIELD_ALIASES
from shared.ai_engine.dataset_ingestion.prepared_dataset import PreparedCompanyDataset

TOP_PRODUCTS_METRICS = ("revenue", "quantity", "orders")
_COLUMN_NORMALIZE = re.compile(r"[^a-z0-9]")
_SESSION_ALIASES = ("session_id", "session", "visit_id", "ga_session_id")
_SPLIT_LIMIT = 6


def normalize_column_name(name: str) -> str:
    return _COLUMN_NORMALIZE.sub("", str(name).lower())


def resolve_canonical_source_column(
    canonical: str,
    canonical_columns: dict[str, str],
    sample_columns: Iterable[str] | None = None,
    extra_aliases: tuple[str, ...] = (),
) -> str | None:
    reverse = _reverse_mapping(canonical_columns)
    mapped = reverse.get(canonical)
    if mapped:
        return mapped
    alias_order = [
        normalize_column_name(canonical),
        *(normalize_column_name(alias) for alias in CANONICAL_FIELD_ALIASES.get(canonical, ())),
        *(normalize_column_name(alias) for alias in extra_aliases),
    ]
    wanted = {alias: index for index, alias in enumerate(alias_order)}
    candidates: list[str] = []
    for source in canonical_columns:
        if source not in candidates:
            candidates.append(source)
    if sample_columns is not None:
        for source in sample_columns:
            if source not in candidates:
                candidates.append(str(source))
    ranked = [
        (wanted[key], column)
        for column in candidates
        if (key := normalize_column_name(column)) in wanted
    ]
    ranked.sort()
    return ranked[0][1] if ranked else None


def split_from_dimension_totals(
    totals: dict[str, dict[str, float | int]],
    *,
    limit: int = _SPLIT_LIMIT,
) -> dict[str, Any]:
    ranked = sorted(
        (
            (label, stats)
            for label, stats in totals.items()
            if str(label).strip()
        ),
        key=lambda item: (-float(item[1].get("revenue") or 0), str(item[0])),
    )
    if not ranked:
        return {"available": False, "reason": "missing_dimension", "items": []}
    top, rest = ranked[:limit], ranked[limit:]
    grand = sum(float(stats.get("revenue") or 0) for _, stats in ranked)

    def as_item(label: str, stats: dict[str, float | int]) -> dict[str, Any]:
        revenue = round(float(stats.get("revenue") or 0), 2)
        return {
            "label": label,
            "revenue": revenue,
            "orders": int(stats.get("orders") or 0),
            "share": round((revenue / grand) * 100, 1) if grand else 0.0,
        }

    items = [as_item(str(label), stats) for label, stats in top]
    if rest:
        other_revenue = sum(float(stats.get("revenue") or 0) for _, stats in rest)
        other_orders = sum(int(stats.get("orders") or 0) for _, stats in rest)
        items.append(as_item("Other", {"revenue": other_revenue, "orders": other_orders}))
    return {"available": True, "reason": None, "items": items}


def compute_dimension_split(
    prepared: PreparedCompanyDataset,
    canonical: str,
    *,
    date_from: datetime | None,
    date_to: datetime | None,
    extra_aliases: tuple[str, ...] = (),
) -> dict[str, Any]:
    reverse = _reverse_mapping(prepared.canonical_columns)
    sample = prepared.rows[0].keys() if prepared.rows else ()
    column = resolve_canonical_source_column(
        canonical, prepared.canonical_columns, sample, extra_aliases
    )
    if column is None:
        return {"available": False, "reason": "missing_dimension", "items": []}
    rows = filter_rows_by_date(prepared.rows, reverse, date_from, date_to)
    totals: dict[str, dict[str, float | int]] = {}
    for row in rows:
        label = str(row.get(column) or "").strip()
        if not label:
            continue
        stats = totals.setdefault(label, {"revenue": 0.0, "orders": 0})
        amount = _as_float(_value(row, reverse, "total_amount"))
        if amount is None:
            quantity = _as_float(_value(row, reverse, "quantity"))
            unit_price = _as_float(_value(row, reverse, "unit_price"))
            if quantity is not None and unit_price is not None:
                amount = quantity * unit_price
        stats["revenue"] = float(stats["revenue"]) + (amount or 0.0)
        stats["orders"] = int(stats["orders"]) + 1
    return split_from_dimension_totals(totals)


def compute_conversion_rate(
    prepared: PreparedCompanyDataset,
    *,
    date_from: datetime | None,
    date_to: datetime | None,
) -> dict[str, Any]:
    reverse = _reverse_mapping(prepared.canonical_columns)
    sample = prepared.rows[0].keys() if prepared.rows else ()
    session_column = resolve_canonical_source_column(
        "session_id",
        prepared.canonical_columns,
        sample,
        extra_aliases=_SESSION_ALIASES,
    )
    rows = filter_rows_by_date(prepared.rows, reverse, date_from, date_to)
    if not rows:
        return {"available": False, "reason": "no_data", "value": None}

    if session_column is not None:
        sessions: set[str] = set()
        orders: set[str] = set()
        order_rows = 0
        for row in rows:
            session = row.get(session_column)
            if session not in {None, ""}:
                sessions.add(str(session).strip())
            order_id = _value(row, reverse, "order_id")
            if order_id is not None and str(order_id).strip():
                orders.add(str(order_id).strip())
            else:
                order_rows += 1

        if sessions:
            order_count = len(orders) or order_rows
            return {
                "available": True,
                "reason": None,
                "value": round((order_count / len(sessions)) * 100, 1),
                "type": "sessions",
                "basis": "orders_per_session",
                "label": "Taux de conversion",
            }

    # If sessions are not available, evaluate customer repeat purchase conversion rate
    customer_column = resolve_canonical_source_column(
        "customer_id",
        prepared.canonical_columns,
        sample,
        extra_aliases=_CUSTOMER_ID_FALLBACK_COLUMNS,
    )
    has_customer_data = customer_column is not None or "customer_id" in reverse or any(
        col in sample for col in _CUSTOMER_ID_FALLBACK_COLUMNS
    )
    if has_customer_data:
        customer_orders: dict[str, set[str]] = {}
        customer_order_rows: dict[str, int] = {}
        for row in rows:
            cust = _value(row, reverse, "customer_id")
            if cust is None or str(cust).strip() == "":
                continue
            cid = str(cust).strip()
            order_id = _value(row, reverse, "order_id")
            if order_id is not None and str(order_id).strip():
                customer_orders.setdefault(cid, set()).add(str(order_id).strip())
            else:
                customer_order_rows[cid] = customer_order_rows.get(cid, 0) + 1

        total_customers = len(customer_orders) or len(customer_order_rows)
        if total_customers > 0:
            if customer_orders:
                repeat_count = sum(1 for ords in customer_orders.values() if len(ords) >= 2)
            else:
                repeat_count = sum(1 for cnt in customer_order_rows.values() if cnt >= 2)
            repeat_rate = round((repeat_count / total_customers) * 100, 1)
            return {
                "available": True,
                "reason": None,
                "value": repeat_rate,
                "type": "repeat_customers",
                "basis": "repeat_purchase_rate",
                "label": "Taux de conversion",
            }

    return {"available": False, "reason": "missing_sessions_or_customers", "value": None}


def with_dataset_rows(prepared: PreparedCompanyDataset, rows) -> PreparedCompanyDataset:
    return PreparedCompanyDataset(
        company_id=prepared.company_id, dataset_id=prepared.dataset_id,
        version=prepared.version, canonical_columns=prepared.canonical_columns,
        rows=tuple(rows), profile=prepared.profile, mapping=prepared.mapping,
        cleaning_report=prepared.cleaning_report, quality=prepared.quality,
        capability_readiness=prepared.capability_readiness,
    )


def _reverse_mapping(canonical_columns: dict[str, str]) -> dict[str, str]:
    return {canonical: original for original, canonical in canonical_columns.items()}


_DATE_FALLBACK_COLUMNS: tuple[str, ...] = (
    "Order Date",
    "Ship Date",
    "order_date",
    "ship_date",
    "date",
    "Date",
    "created_at",
    "timestamp",
    "transaction_date",
    "InvoiceDate",
    "sale_date",
)

_ORDER_ID_FALLBACK_COLUMNS: tuple[str, ...] = (
    "Order ID",
    "order_id",
    "InvoiceNo",
    "id",
    "Transaction ID",
    "transaction_id",
)

_CUSTOMER_ID_FALLBACK_COLUMNS: tuple[str, ...] = (
    "Customer ID",
    "customer_id",
    "CustomerID",
    "client_id",
    "user_id",
)

_TOTAL_AMOUNT_FALLBACK_COLUMNS: tuple[str, ...] = (
    "Sales",
    "total_amount",
    "Total",
    "amount",
    "revenue",
    "price",
    "Price",
)


def _value(row: dict[str, Any], reverse: dict[str, str], field: str) -> Any:
    original = reverse.get(field)
    if original is not None and original in row:
        val = row[original]
        if val not in (None, ""):
            return val
    # Fallback to alternate column names if mapped column is missing or empty
    if field == "order_timestamp":
        for col in _DATE_FALLBACK_COLUMNS:
            if col in row and row[col] not in (None, ""):
                return row[col]
    elif field == "order_id":
        for col in _ORDER_ID_FALLBACK_COLUMNS:
            if col in row and row[col] not in (None, ""):
                return row[col]
    elif field == "customer_id":
        for col in _CUSTOMER_ID_FALLBACK_COLUMNS:
            if col in row and row[col] not in (None, ""):
                return row[col]
    elif field == "total_amount":
        for col in _TOTAL_AMOUNT_FALLBACK_COLUMNS:
            if col in row and row[col] not in (None, ""):
                return row[col]
    return row.get(original) if original in row else None


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def parse_business_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    if value is None or not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        pass
    for pattern in (
        "%Y/%m/%d",
        "%m/%d/%Y",
        "%d/%m/%Y",
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%m-%d-%Y",
        "%Y%m%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%m/%d/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%m/%d/%y",
        "%d/%m/%y",
        "%b %d, %Y",
        "%d %b %Y",
        "%d-%b-%Y",
    ):
        try:
            return datetime.strptime(normalized, pattern)
        except ValueError:
            continue
    return None


def filter_rows_by_date(
    rows: tuple[dict[str, Any], ...],
    reverse: dict[str, str],
    date_from: datetime | None,
    date_to: datetime | None,
) -> tuple[dict[str, Any], ...]:
    if date_from is None and date_to is None:
        return rows
    filtered = []

    def utc(value: datetime) -> datetime:
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )

    for row in rows:
        timestamp = parse_business_datetime(_value(row, reverse, "order_timestamp"))
        if timestamp is None:
            continue
        timestamp = utc(timestamp)
        if date_from is not None and timestamp < utc(date_from):
            continue
        if date_to is not None and timestamp > utc(date_to):
            continue
        filtered.append(row)
    return tuple(filtered)


def compute_business_overview(prepared: PreparedCompanyDataset) -> dict[str, Any]:
    reverse = _reverse_mapping(prepared.canonical_columns)
    revenue = 0.0
    order_ids: set[object] = set()
    customer_ids: set[object] = set()
    timestamps: list[datetime] = []

    for row in prepared.rows:
        amount = _as_float(_value(row, reverse, "total_amount"))
        if amount is not None:
            revenue += amount
        order_id = _value(row, reverse, "order_id")
        if order_id is not None:
            order_ids.add(order_id)
        customer_id = _value(row, reverse, "customer_id")
        if customer_id is not None:
            customer_ids.add(customer_id)
        timestamp = parse_business_datetime(_value(row, reverse, "order_timestamp"))
        if timestamp is not None:
            timestamps.append(timestamp)

    orders = len(order_ids)
    period = None
    if timestamps:
        period = min(timestamps).strftime("%Y-%m") if len(set(t.strftime("%Y-%m") for t in timestamps)) == 1 else f"{min(timestamps).strftime('%Y-%m-%d')} to {max(timestamps).strftime('%Y-%m-%d')}"

    return {
        "period": period,
        "revenue": round(revenue, 2),
        "orders": orders,
        "customers": len(customer_ids),
        "average_order_value": round(revenue / orders, 2) if orders else 0.0,
    }


def compute_sales_summary(
    prepared: PreparedCompanyDataset,
    *,
    date_from: datetime | None,
    date_to: datetime | None,
    product: str | None,
) -> dict[str, Any]:
    reverse = _reverse_mapping(prepared.canonical_columns)
    rows = filter_rows_by_date(prepared.rows, reverse, date_from, date_to)
    if product is not None:
        product_field = "product_id" if "product_id" in reverse else "product_name"
        rows = tuple(
            row for row in rows if str(_value(row, reverse, product_field) or "") == product
        )

    revenue = 0.0
    order_ids: set[object] = set()
    for row in rows:
        amount = _as_float(_value(row, reverse, "total_amount"))
        if amount is not None:
            revenue += amount
        order_id = _value(row, reverse, "order_id")
        if order_id is not None:
            order_ids.add(order_id)

    orders = len(order_ids) if order_ids else len(rows)
    return {
        "revenue": round(revenue, 2),
        "orders": orders,
        "average_order_value": round(revenue / orders, 2) if orders else 0.0,
        "rows_considered": len(rows),
    }


def compute_sales_trend(
    prepared: PreparedCompanyDataset,
    *,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    granularity: str = "month",
    product: str | None = None,
) -> dict[str, Any]:
    reverse = _reverse_mapping(prepared.canonical_columns)
    rows = filter_rows_by_date(prepared.rows, reverse, date_from, date_to)
    if product is not None:
        product_field = "product_id" if "product_id" in reverse else "product_name"
        rows = tuple(
            row for row in rows if str(_value(row, reverse, product_field) or "") == product
        )
    revenue_by_period: dict[str, float] = defaultdict(float)
    orders_by_period: dict[str, set[object]] = defaultdict(set)
    row_count_by_period: dict[str, int] = defaultdict(int)
    customers_by_period: dict[str, set[str]] = defaultdict(set)
    sessions_by_period: dict[str, set[str]] = defaultdict(set)
    sample = prepared.rows[0].keys() if prepared.rows else ()
    session_column = resolve_canonical_source_column(
        "session_id", prepared.canonical_columns, sample, extra_aliases=_SESSION_ALIASES
    )
    has_customer_column = "customer_id" in reverse or any(
        column in sample for column in _CUSTOMER_ID_FALLBACK_COLUMNS
    )

    for row in rows:
        timestamp = parse_business_datetime(_value(row, reverse, "order_timestamp"))
        if timestamp is None:
            continue
        if granularity == "day":
            period = timestamp.strftime("%Y-%m-%d")
        elif granularity == "week":
            period = (timestamp - timedelta(days=timestamp.weekday())).strftime("%Y-%m-%d")
        else:
            period = timestamp.strftime("%Y-%m")
        amount = _as_float(_value(row, reverse, "total_amount")) or 0.0
        revenue_by_period[period] += amount
        order_id = _value(row, reverse, "order_id")
        if order_id is not None:
            orders_by_period[period].add(order_id)
        row_count_by_period[period] += 1
        if has_customer_column:
            customer = _value(row, reverse, "customer_id")
            if customer is not None and str(customer).strip():
                customers_by_period[period].add(str(customer).strip())
        if session_column is not None:
            session = row.get(session_column)
            if session not in {None, ""}:
                sessions_by_period[period].add(str(session).strip())

    points = []
    for period, revenue in sorted(revenue_by_period.items()):
        order_count = len(orders_by_period[period]) or row_count_by_period[period]
        point: dict[str, Any] = {"period": period, "revenue": round(revenue, 2), "orders": order_count}
        # Per-period series exist only when the source really carries the signal; they are never estimated.
        if has_customer_column:
            point["customers"] = len(customers_by_period[period]) or None
        if session_column is not None:
            sessions = len(sessions_by_period[period])
            point["conversion_rate"] = round(order_count / sessions * 100, 1) if sessions else None
        points.append(point)
    for index, point in enumerate(points):
        point["change_percent"] = None
        if index == 0:
            continue
        previous = points[index - 1]
        if granularity == "month":
            current_date = datetime.strptime(point["period"], "%Y-%m")
            previous_date = datetime.strptime(previous["period"], "%Y-%m")
            consecutive = (current_date.year * 12 + current_date.month) - (previous_date.year * 12 + previous_date.month) == 1
        else:
            gap = (datetime.fromisoformat(point["period"]) - datetime.fromisoformat(previous["period"])).days
            consecutive = gap == (7 if granularity == "week" else 1)
        if consecutive and previous["revenue"] != 0:
            point["change_percent"] = round((point["revenue"] - previous["revenue"]) / abs(previous["revenue"]) * 100, 2)
    return {"granularity": granularity, "points": points}


def compute_sales_comparison(
    prepared: PreparedCompanyDataset,
    *,
    current_from: datetime,
    current_to: datetime,
    previous_from: datetime,
    previous_to: datetime,
) -> dict[str, Any]:
    reverse = _reverse_mapping(prepared.canonical_columns)

    def revenue_between(start: datetime, end: datetime) -> float:
        rows = filter_rows_by_date(prepared.rows, reverse, start, end)
        return sum(_as_float(_value(row, reverse, "total_amount")) or 0.0 for row in rows)

    current = revenue_between(current_from, current_to)
    previous = revenue_between(previous_from, previous_to)
    absolute_change = current - previous
    percentage_change = round((absolute_change / previous) * 100, 2) if previous else None

    return {
        "current": round(current, 2),
        "previous": round(previous, 2),
        "absolute_change": round(absolute_change, 2),
        "percentage_change": percentage_change,
    }


def compute_top_products(
    prepared: PreparedCompanyDataset,
    *,
    top_n: int,
    metric: str,
    date_from: datetime | None,
    date_to: datetime | None,
    sort_order: str = "desc",
) -> dict[str, Any]:
    reverse = _reverse_mapping(prepared.canonical_columns)
    rows = filter_rows_by_date(prepared.rows, reverse, date_from, date_to)

    totals: dict[str, float] = defaultdict(float)
    orders_by_product: dict[str, set[str]] = defaultdict(set)
    names: dict[str, str] = {}
    for row in rows:
        product_id = _value(row, reverse, "product_id")
        if product_id is None:
            continue
        product_key = str(product_id)
        name = _value(row, reverse, "product_name")
        if name:
            names[product_key] = str(name)
        if metric == "revenue":
            totals[product_key] += _as_float(_value(row, reverse, "total_amount")) or 0.0
        elif metric == "quantity":
            totals[product_key] += _as_float(_value(row, reverse, "quantity")) or 0.0
        else:  # "orders"
            order_id = _value(row, reverse, "order_id")
            if order_id is not None:
                orders_by_product[product_key].add(str(order_id))
                totals[product_key] = float(len(orders_by_product[product_key]))

    ranked = sorted(totals.items(), key=lambda item: item[1], reverse=(sort_order != "asc"))[:top_n]
    return {
        "metric": metric,
        "products": [
            {"product_id": product_id, "value": round(value, 2), **({"product_name": names[product_id]} if product_id in names else {})} for product_id, value in ranked
        ],
    }


def compute_product_portfolio(
    prepared: PreparedCompanyDataset,
) -> list[dict[str, Any]]:
    """Aggregate safe product entities while reusing the shared sales formula."""

    reverse = _reverse_mapping(prepared.canonical_columns)
    entity_field = "product_id" if "product_id" in reverse else "product_name"
    if entity_field not in reverse:
        return []
    has_revenue = "total_amount" in reverse
    has_unit_price = "unit_price" in reverse

    by_product: dict[str, dict[str, Any]] = {}
    for row_index, row in enumerate(prepared.rows):
        raw_entity = _value(row, reverse, entity_field)
        if raw_entity is None:
            continue
        product_id = str(raw_entity)
        product = by_product.setdefault(
            product_id,
            {
                "product_id": product_id,
                "name": None,
                "category": None,
                "quantity": 0.0 if "quantity" in reverse else None,
                "revenue": 0.0 if has_revenue else None,
                "order_ids": set(),
                "row_count": 0,
                "customer_ids": set(),
                "unit_price_total": 0.0,
                "unit_price_count": 0,
                "last_activity": None,
                "latest_row_index": -1,
                "stock_level": None,
            },
        )
        name = _value(row, reverse, "product_name")
        if name is not None:
            product["name"] = str(name)
        category = _value(row, reverse, "product_category")
        if category is not None:
            product["category"] = str(category)
        quantity = _as_float(_value(row, reverse, "quantity"))
        if quantity is not None and product["quantity"] is not None:
            product["quantity"] = float(product["quantity"]) + quantity
        amount = _as_float(_value(row, reverse, "total_amount"))
        if amount is not None and product["revenue"] is not None:
            product["revenue"] = float(product["revenue"]) + amount
        order_id = _value(row, reverse, "order_id")
        if order_id is not None:
            order_ids = product["order_ids"]
            assert isinstance(order_ids, set)
            order_ids.add(order_id)
        product["row_count"] = int(product["row_count"]) + 1
        customer_id = _value(row, reverse, "customer_id")
        if customer_id is not None:
            customer_ids = product["customer_ids"]
            assert isinstance(customer_ids, set)
            customer_ids.add(customer_id)
        unit_price = _as_float(_value(row, reverse, "unit_price"))
        if unit_price is not None:
            product["unit_price_total"] = float(product["unit_price_total"]) + unit_price
            product["unit_price_count"] = int(product["unit_price_count"]) + 1
        timestamp = parse_business_datetime(_value(row, reverse, "order_timestamp"))
        last_activity = product["last_activity"]
        if timestamp is not None and (
            last_activity is None or timestamp >= last_activity
        ):
            product["last_activity"] = timestamp
            product["latest_row_index"] = row_index
            stock = _as_float(_value(row, reverse, "inventory_level"))
            if stock is not None:
                product["stock_level"] = stock
        elif timestamp is None and int(product["latest_row_index"]) < row_index:
            product["latest_row_index"] = row_index
            stock = _as_float(_value(row, reverse, "inventory_level"))
            if stock is not None:
                product["stock_level"] = stock

    result: list[dict[str, object]] = []
    for product in by_product.values():

        quantity = product["quantity"]
        revenue = round(float(product["revenue"]), 2) if has_revenue else None
        average_price = (
            round(revenue / float(quantity), 2)
            if revenue is not None and quantity not in {None, 0, 0.0}
            else None
        )
        unit_price_count = int(product.pop("unit_price_count"))
        unit_price_total = float(product.pop("unit_price_total"))
        if average_price is None and has_unit_price and unit_price_count:
            average_price = round(unit_price_total / unit_price_count, 2)
        order_ids = product.pop("order_ids")
        row_count = int(product.pop("row_count"))
        customer_ids = product.pop("customer_ids")
        product.pop("latest_row_index")
        assert isinstance(order_ids, set)
        assert isinstance(customer_ids, set)
        product.update(
            {
                "revenue": revenue,
                "orders": len(order_ids) if order_ids else row_count,
                "average_price": average_price,
                "customer_reach": len(customer_ids) if "customer_id" in reverse else None,
            }
        )
        if quantity is not None:
            product["quantity"] = round(float(quantity), 2)
        result.append(product)
    return result


def compute_product_period_revenue(
    prepared: PreparedCompanyDataset,
    *,
    current_from: datetime | None,
    current_to: datetime | None,
    previous_from: datetime | None,
    previous_to: datetime | None,
) -> dict[str, dict[str, float]]:
    """Aggregate current and previous revenue for every product in one pass."""

    reverse = _reverse_mapping(prepared.canonical_columns)
    entity_field = "product_id" if "product_id" in reverse else "product_name"
    if entity_field not in reverse:
        return {}
    totals: dict[str, dict[str, float]] = defaultdict(
        lambda: {"current": 0.0, "previous": 0.0}
    )
    for row in prepared.rows:
        raw_entity = _value(row, reverse, entity_field)
        amount = _as_float(_value(row, reverse, "total_amount"))
        if raw_entity is None or amount is None:
            continue
        timestamp = parse_business_datetime(_value(row, reverse, "order_timestamp"))
        if current_from is None or current_to is None:
            totals[str(raw_entity)]["current"] += amount
        elif timestamp is not None and current_from <= timestamp <= current_to:
            totals[str(raw_entity)]["current"] += amount
        elif (
            timestamp is not None
            and previous_from is not None
            and previous_to is not None
            and previous_from <= timestamp <= previous_to
        ):
            totals[str(raw_entity)]["previous"] += amount
    return {
        product_id: {
            "current": round(values["current"], 2),
            "previous": round(values["previous"], 2),
        }
        for product_id, values in totals.items()
    }


def compute_customer_summary(prepared: PreparedCompanyDataset) -> dict[str, Any]:
    customers = compute_customer_portfolio(prepared)
    total_customers = len(customers)
    returning_customers = sum(1 for customer in customers if customer["orders"] > 1)
    new_customers = total_customers - returning_customers
    return {
        "total_customers": total_customers,
        "returning_customers": returning_customers,
        "new_customers": new_customers,
        "average_orders_per_customer": round(
            sum(int(customer["orders"]) for customer in customers) / total_customers, 2
        )
        if total_customers
        else 0.0,
    }


def compute_customer_portfolio(
    prepared: PreparedCompanyDataset,
) -> list[dict[str, Any]]:
    reverse = _reverse_mapping(prepared.canonical_columns)
    by_customer: dict[str, dict[str, Any]] = {}

    for row_index, row in enumerate(prepared.rows):
        customer_id = _value(row, reverse, "customer_id")
        if customer_id is None:
            continue
        key = str(customer_id)
        customer = by_customer.setdefault(
            key,
            {
                "customer_id": key,
                "order_ids": set(),
                "row_count": 0,
                "total_value": 0.0,
                "first_purchase": None,
                "last_purchase": None,
                "latest_row": row,
                "latest_row_index": row_index,
            },
        )
        customer["row_count"] = int(customer["row_count"]) + 1
        order_id = _value(row, reverse, "order_id")
        if order_id is not None:
            order_ids = customer["order_ids"]
            assert isinstance(order_ids, set)
            order_ids.add(order_id)
        customer["total_value"] = float(customer["total_value"]) + (
            _as_float(_value(row, reverse, "total_amount")) or 0.0
        )
        timestamp = parse_business_datetime(_value(row, reverse, "order_timestamp"))
        if timestamp is not None:
            first = customer["first_purchase"]
            last = customer["last_purchase"]
            if first is None or timestamp < first:
                customer["first_purchase"] = timestamp
            if last is None or timestamp >= last:
                customer["last_purchase"] = timestamp
                customer["latest_row"] = row
                customer["latest_row_index"] = row_index

    result = []
    for customer in by_customer.values():
        order_ids = customer.pop("order_ids")
        row_count = int(customer.pop("row_count"))
        assert isinstance(order_ids, set)
        customer["orders"] = len(order_ids) or row_count
        customer["total_value"] = round(float(customer["total_value"]), 2)
        result.append(customer)
    return result
