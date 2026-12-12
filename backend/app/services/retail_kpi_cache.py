"""Fixed-size dashboard summaries, built outside the request path.

The ingestion path primes the cache; existing imports are queued lazily. Only
immutable source descriptors cross into the worker, never SQLAlchemy sessions.
One worker and a bounded queue limit concurrent work. Source rows are streamed;
exact distinct-ID sets live only in the worker, not in dashboard requests.
Atomic publication and identity checks prevent partial or stale cache reads.
Interrupted work is safely queued again after a process restart.
"""
from __future__ import annotations

import csv
import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Any

from backend.app.ai.tools.business.analytics import (
    parse_business_datetime,
    resolve_canonical_source_column,
    split_from_dimension_totals,
)

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="retail-kpi")
_lock = Lock()
_pending: set[str] = set()
_failed: dict[str, float] = {}
_FAILURE_RETRY_SECONDS = 60.0
_log = logging.getLogger(__name__)


def current_version(dataset):
    versions = [v for v in dataset.versions if v.is_current]
    return versions[0] if len(versions) == 1 else None


def descriptor(tenant, dataset):
    if dataset.company_id != tenant.company_id:
        return None
    version = current_version(dataset)
    if version is None or not version.artifact_path:
        return None
    path = Path(version.artifact_path)
    try:
        stat = path.stat()
        if not path.is_file():
            return None
    except OSError:
        return None
    return {
        "format": 8, "company": str(tenant.company_id), "dataset": str(dataset.id),
        "version": version.version_number, "version_id": version.id,
        "artifact": str(path.resolve()), "checksum": version.checksum,
        "size": stat.st_size, "mtime": stat.st_mtime_ns,
        "mapping": dict(dataset.mapping.mapping_json.get("accepted") or {}),
    }


def cache_path(spec):
    digest = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
    return Path(spec["artifact"]).parent / f"retail-kpi-{digest}.json"


def read_or_schedule(tenant, dataset):
    spec = descriptor(tenant, dataset)
    if spec is None:
        return "SOURCE_UNAVAILABLE", None
    path = cache_path(spec)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if (payload["source"] == spec
                and isinstance(payload.get("current"), dict)
                and isinstance(payload.get("previous"), dict)
                and isinstance(payload.get("period"), dict)
                and set(payload["period"]) == {"start", "end", "comparison_start", "comparison_end"}):
            return "AVAILABLE", payload
    except (OSError, ValueError, KeyError, TypeError):
        pass
    key = str(path)
    with _lock:
        failed_at = _failed.get(key)
        if failed_at is not None:
            if time.monotonic() - failed_at < _FAILURE_RETRY_SECONDS:
                return "SOURCE_UNAVAILABLE", None
            _failed.pop(key, None)
        if key not in _pending and len(_pending) < 16:
            _pending.add(key)
            try:
                _pool.submit(_run, spec, key)
            except RuntimeError:
                _pending.discard(key)
                return "SOURCE_UNAVAILABLE", None
    return "PROCESSING", None


def _run(spec, key):
    try:
        build(spec)
    except Exception:
        _log.exception("Retail KPI preparation failed for dataset %s", spec["dataset"])
        with _lock:
            _failed[key] = time.monotonic()
    finally:
        with _lock:
            _pending.discard(key)


def rows(path):
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            yield from csv.DictReader(handle)
    elif path.suffix.lower() in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            sheet = book.active or (book.worksheets[0] if book.worksheets else None)
            if sheet is not None:
                stream = sheet.iter_rows(values_only=True)
                names = next(stream, ())
                for values in stream:
                    yield dict(zip(names, values))
        finally:
            book.close()
    elif path.suffix.lower() == ".parquet":
        import pyarrow.parquet as pq
        for batch in pq.ParquetFile(path).iter_batches(batch_size=8192):
            yield from batch.to_pylist()
    else:
        raise ValueError("Unsupported large retail artifact format")


def timestamp(value):
    parsed = parse_business_datetime(value)
    if parsed is None:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def build(spec):
    path = Path(spec["artifact"])
    reverse = {v: k for k, v in spec["mapping"].items()}
    date_col = reverse.get("order_timestamp")
    date_candidates = [date_col] if date_col else []
    for alt in ("Order Date", "Ship Date", "order_date", "ship_date", "date", "Date", "created_at", "timestamp", "transaction_date"):
        if alt not in date_candidates:
            date_candidates.append(alt)

    def _extract_row_ts(r: Mapping[Any, Any]) -> datetime | None:
        for c in date_candidates:
            if c in r and r[c] not in (None, ""):
                val = timestamp(r[c])
                if val is not None:
                    return val
        return None

    end = None
    for row in rows(path):
        val = _extract_row_ts(row)
        if val is not None:
            end = max(end, val) if end else val
    start = end - timedelta(days=29) if end else None
    comparison_start = start - timedelta(days=30) if start else None
    comparison_end = start - timedelta(microseconds=1) if start else None
    now = datetime.now(timezone.utc)
    quarter_start = datetime(
        now.year,
        ((now.month - 1) // 3) * 3 + 1,
        1,
        tzinfo=timezone.utc,
    )
    ranges = {
        "all": (None, None),
        "last_7_days": (now - timedelta(days=7), now),
        "last_30_days": (now - timedelta(days=30), now),
        "current_quarter": (quarter_start, now),
        "source_current": (start, end),
        "source_previous": (comparison_start, comparison_end),
    }
    buckets = {
        name: {
            "revenue": Decimal(0),
            "orders": set(),
            "customers": set(),
            "customer_orders": {},
            "sessions": set(),
            "rows": 0,
        }
        for name in ranges
    }
    overall_customer_orders: dict[str, set[str]] = {}
    trend_buckets: dict[str, dict[str, dict[str, Any]]] = {
        name: {} for name in ranges
    }
    split_buckets: dict[str, dict[str, dict[str, dict[str, float | int]]]] = {
        name: {"product_category": {}, "customer_region": {}, "customer_country": {}}
        for name in ranges
    }
    category_col = reverse.get("product_category")
    region_col = reverse.get("customer_region")
    country_col = reverse.get("customer_country")
    session_col = reverse.get("session_id")
    header_resolved = False
    for row in rows(path):
        if not header_resolved:
            sample = list(row.keys())
            mapping = spec.get("mapping") or {}
            category_col = category_col or resolve_canonical_source_column(
                "product_category", mapping, sample
            )
            region_col = region_col or resolve_canonical_source_column(
                "customer_region", mapping, sample
            )
            country_col = country_col or resolve_canonical_source_column(
                "customer_country", mapping, sample
            )
            session_col = session_col or resolve_canonical_source_column(
                "session_id", mapping, sample, extra_aliases=("session_id", "session", "visit_id", "ga_session_id")
            )
            header_resolved = True
        value = _extract_row_ts(row)
        if end:
            if value is None:
                continue
        included = [
            name
            for name, (range_start, range_end) in ranges.items()
            if range_start is None
            or value is None
            or range_start <= value <= range_end
        ]
        if value is None:
            included = ["all", "source_current"]
        try:
            raw_amount = row.get(reverse.get("total_amount"))
            if raw_amount is None or raw_amount == "":
                amount = Decimal(str(row.get(reverse.get("quantity")))) * Decimal(
                    str(row.get(reverse.get("unit_price")))
                )
            else:
                amount = Decimal(str(raw_amount))
            if not amount.is_finite():
                amount = Decimal(0)
        except (InvalidOperation, ValueError, TypeError):
            amount = Decimal(0)
        order_column = reverse.get("order_id")
        customer_column = reverse.get("customer_id")
        order_value = row.get(order_column) if order_column else None
        customer_value = row.get(customer_column) if customer_column else None
        session_value = row.get(session_col) if session_col else None
        for bucket_name in included:
            bucket = buckets[bucket_name]
            bucket["rows"] += 1
            bucket["revenue"] += amount
            if order_value is not None and str(order_value).strip():
                bucket["orders"].add(str(order_value).strip())
            if customer_value is not None and str(customer_value).strip():
                cid = str(customer_value).strip()
                bucket["customers"].add(cid)
                if order_value is not None and str(order_value).strip():
                    oid = str(order_value).strip()
                    bucket["customer_orders"].setdefault(cid, set()).add(oid)
                    overall_customer_orders.setdefault(cid, set()).add(oid)
                else:
                    bucket["customer_orders"].setdefault(cid, set()).add(f"r_{bucket['rows']}")
                    overall_customer_orders.setdefault(cid, set()).add(f"r_{buckets['all']['rows']}")
            if session_value is not None and str(session_value).strip():
                bucket["sessions"].add(str(session_value).strip())
            if value is not None:
                granularity = (
                    "day" if bucket_name == "last_7_days"
                    else "week" if bucket_name == "last_30_days"
                    else "month"
                )
                period = (
                    value.strftime("%Y-%m-%d")
                    if granularity == "day"
                    else (value - timedelta(days=value.weekday())).strftime("%Y-%m-%d")
                    if granularity == "week"
                    else value.strftime("%Y-%m")
                )
                point: dict[str, Any] = trend_buckets[bucket_name].setdefault(
                    period, {"revenue": Decimal(0), "orders": set(), "rows": 0, "customers": set(), "sessions": set()}
                )
                point["revenue"] = (point["revenue"] if isinstance(point["revenue"], Decimal) else Decimal(str(point["revenue"]))) + amount
                point["rows"] = int(point["rows"]) + 1
                if order_value is not None and str(order_value).strip():
                    point["orders"].add(str(order_value).strip())
                if customer_value is not None and str(customer_value).strip():
                    point["customers"].add(str(customer_value).strip())
                if session_value is not None and str(session_value).strip():
                    point["sessions"].add(str(session_value).strip())
            for field_name, column in (
                ("product_category", category_col),
                ("customer_region", region_col),
                ("customer_country", country_col),
            ):
                if not column:
                    continue
                label = str(row.get(column) or "").strip()
                if not label:
                    continue
                stats = split_buckets[bucket_name][field_name].setdefault(
                    label, {"revenue": 0.0, "orders": 0}
                )
                stats["revenue"] = float(stats["revenue"]) + float(amount)
                stats["orders"] = int(stats["orders"]) + 1
    fields = set(reverse)
    revenue_ready = "total_amount" in fields or {"quantity", "unit_price"} <= fields
    available = {"revenue": revenue_ready, "orders": "order_id" in fields,
                 "customers": "customer_id" in fields, "average_order_value": revenue_ready and "order_id" in fields}
    def metrics(bucket: dict[str, Any]) -> dict[str, Any]:
        orders = len(bucket["orders"])
        bucket_rev = bucket["revenue"] if isinstance(bucket["revenue"], Decimal) else Decimal(str(bucket["revenue"]))
        values = {"revenue": float(round(bucket_rev, 2)), "orders": orders,
                  "customers": len(bucket["customers"]),
                  "average_order_value": float(round(bucket_rev / orders, 2)) if orders else 0.0}
        return {key: value for key, value in values.items() if available[key]}
    customer_column_present = "customer_id" in fields

    def trend(bucket_name: str) -> list[dict[str, Any]]:
        points = []
        for period, point in sorted(trend_buckets[bucket_name].items()):
            p_rev = point["revenue"] if isinstance(point["revenue"], Decimal) else Decimal(str(point["revenue"]))
            order_count = len(point["orders"]) or int(point["rows"])
            item: dict[str, Any] = {
                "period": period,
                "revenue": float(round(p_rev, 2)),
                "orders": order_count,
                "change_percent": None,
            }
            if customer_column_present:
                item["customers"] = len(point["customers"]) or None
            if session_col:
                item["conversion_rate"] = round(order_count / len(point["sessions"]) * 100, 1) if point["sessions"] else None
            points.append(item)
        if not points and bucket_name in {"all", "source_current"} and buckets[bucket_name]["rows"]:
            bucket = buckets[bucket_name]
            b_rev = bucket["revenue"] if isinstance(bucket["revenue"], Decimal) else Decimal(str(bucket["revenue"]))
            points.append({
                "period": "All",
                "revenue": float(round(b_rev, 2)),
                "orders": len(bucket["orders"]) or int(bucket["rows"]),
                "change_percent": None,
            })
        return points
    def conversion_for(bucket: dict[str, Any]) -> dict[str, Any]:
        if bucket["sessions"]:
            orders_count = len(bucket["orders"]) or bucket["rows"]
            rate = round((orders_count / len(bucket["sessions"])) * 100, 1)
            return {
                "available": True,
                "reason": None,
                "value": rate,
                "type": "sessions",
                "basis": "orders_per_session",
                "label": "Taux de conversion",
            }
        total_customers = len(bucket["customers"])
        if total_customers > 0:
            repeat_count = sum(
                1 for cid in bucket["customers"]
                if len(overall_customer_orders.get(cid, set())) >= 2
                or len(bucket["customer_orders"].get(cid, set())) >= 2
            )
            repeat_rate = round((repeat_count / total_customers) * 100, 1)
            return {
                "available": True,
                "reason": None,
                "value": repeat_rate,
                "type": "repeat_customers",
                "basis": "repeat_purchase_rate",
                "label": "Taux de conversion",
            }
        return {
            "available": False,
            "reason": "missing_sessions_or_customers",
            "value": None,
            "type": None,
            "basis": None,
            "label": None,
        }
    payload = {"source": spec,
               "period_metrics": {
                   key: metrics(bucket) for key, bucket in buckets.items()
               },
               "period_conversions": {
                   key: conversion_for(bucket) for key, bucket in buckets.items()
               },
               "conversion": conversion_for(buckets["source_current"]),
               "current": metrics(buckets["source_current"]),
               "period_trends": {key: trend(key) for key in ranges},
               "period_splits": {
                   key: {
                       dimension: split_from_dimension_totals(totals)
                       for dimension, totals in split_buckets[key].items()
                   }
                   for key in ranges
               },
               "previous": metrics(buckets["source_previous"])
               if buckets["source_previous"]["rows"] else {},
               "period": {key: value.isoformat() if value else None for key, value in
                          dict(start=start, end=end, comparison_start=comparison_start, comparison_end=comparison_end).items()}}
    stat = path.stat()
    if (stat.st_size, stat.st_mtime_ns) != (spec["size"], spec["mtime"]):
        raise ValueError("Artifact changed during KPI preparation")
    target = cache_path(spec)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as handle:
        temporary = Path(handle.name)
        json.dump(payload, handle, separators=(",", ":"))
    try:
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return payload
