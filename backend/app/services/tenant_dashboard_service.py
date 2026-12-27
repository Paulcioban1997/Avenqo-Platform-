from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from backend.app.ai.tools.business.analytics import (
    compute_conversion_rate,
    compute_dimension_split,
    parse_business_datetime,
)
from backend.app.services.business_metrics_service import BusinessMetricsService
from backend.app.services.data_freshness_service import DataFreshnessService
from backend.app.services.tenant_analytics_service import (
    BUSINESS_METRIC_FIELDS,
    TenantAnalyticsSnapshot,
    TenantAnalyticsService,
)
from backend.app.services.tenant_recommendations_service import TenantRecommendationsService
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.dataset_ingestion.prepared_dataset import PreparedCompanyDataset


@dataclass(frozen=True, slots=True)
class DashboardKPI:
    key: str
    state: str
    value: float | int | None
    previous_value: float | int | None
    absolute_change: float | int | None
    change_percent: float | None
    currency: str | None
    available: bool
    metric: dict[str, object] | None = None


class TenantDashboardService:
    """Builds one tenant dashboard from READY Phase 4A outputs only."""

    def __init__(
        self,
        analytics: TenantAnalyticsService,
        recommendations: TenantRecommendationsService,
    ) -> None:
        self._analytics = analytics
        self._recommendations = recommendations

    def build(
        self,
        tenant: TenantContext,
        period_key: str | None = None,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        """Single-flight wrapper: concurrent identical requests compute once."""
        from backend.app.core.cache import tenant_cache

        coalesce_key = f"{period_key or 'all'}:{date_from or ''}:{date_to or ''}"
        with tenant_cache.coalesce("dashboard_view_sf", tenant.company_id, coalesce_key):
            return self._build_impl(tenant, period_key, date_from=date_from, date_to=date_to)

    def _build_impl(
        self,
        tenant: TenantContext,
        period_key: str | None = None,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        import copy
        from sqlalchemy import func, select
        from backend.app.core.cache import tenant_cache
        from backend.app.models.dataset import Dataset
        from backend.app.services.dashboard_dynamic_kpi_builder import build_dashboard_dynamic_kpis

        ds_fp = ""
        session_for_fp = getattr(self._analytics, "_session", None)
        if session_for_fp is not None:
            try:
                rows_fp = session_for_fp.execute(
                    select(Dataset.id, Dataset.status, Dataset.rows_count, Dataset.uploaded_at)
                    .where(Dataset.company_id == tenant.company_id)
                ).all()
                ds_fp = "|".join(
                    sorted(f"{r[0]}:{getattr(r[1], 'value', r[1])}:{r[2]}:{r[3]}" for r in rows_fp)
                )
            except Exception:
                ds_fp = ""

        dash_cache_key = f"{period_key or 'all'}:{date_from.isoformat() if date_from else ''}:{date_to.isoformat() if date_to else ''}:{hash(ds_fp) if ds_fp else 'empty'}"
        if session_for_fp is not None:
            cached_dash = tenant_cache.get("dashboard_view", tenant.company_id, dash_cache_key)
            if cached_dash is not None:
                return copy.deepcopy(cached_dash)

        snapshot = self._analytics.load_for_dashboard(tenant)
        metrics_service = BusinessMetricsService()
        timezone_name = getattr(snapshot.company, "timezone", None) or "UTC"
        period_source = snapshot.source_for(
            BUSINESS_METRIC_FIELDS["revenue"] | BUSINESS_METRIC_FIELDS["orders"]
        )
        period = metrics_service.resolve_period(
            period_key,
            timezone_name=timezone_name,
            now=datetime.now(timezone.utc),
            date_from=date_from,
            date_to=date_to,
            source=period_source,
        )
        if period_key == "all" and snapshot.retail_summaries:
            cached_periods = [
                summary.get("period", {}) for summary in snapshot.retail_summaries
            ]
            starts = [
                datetime.fromisoformat(value)
                for item in cached_periods
                if (value := item.get("start"))
            ]
            ends = [
                datetime.fromisoformat(value)
                for item in cached_periods
                if (value := item.get("end"))
            ]
            period["start"] = min(starts) if starts else None
            period["end"] = max(ends) if ends else None
        kpis = [
            self._kpi(key, snapshot, snapshot.effective_currency, period, period_key, metrics_service)
            for key in BUSINESS_METRIC_FIELDS
        ]
        recommendations = self._recommendations.build_from_snapshot(
            tenant,
            snapshot,
            period_key=period_key,
            period_bounds=period,
        )["recommendations"]
        trend_source = snapshot.source_for(
            BUSINESS_METRIC_FIELDS["revenue"] | BUSINESS_METRIC_FIELDS["orders"]
        )
        granularity = "day" if period_key == "last_7_days" else "week" if period_key == "last_30_days" else "month"
        cached_trend_points = [
            point
            for summary in snapshot.retail_summaries
            for point in (summary.get("period_trends", {}).get(period_key or "last_30_days") or [])
        ]
        trend = metrics_service.sales_trend(
            snapshot,
            trend_source,
            period_start=None if period_key == "all" else period["start"],
            period_end=None if period_key == "all" else period["end"],
            granularity=granularity,
        ) if trend_source is not None else {"points": []}
        if not trend.get("points") and cached_trend_points:
            trend = {"points": cached_trend_points}
        if not trend.get("points") and period_key == "all":
            values = {item.key: item.value for item in kpis}
            revenue = float(values.get("revenue") or 0)
            orders = int(values.get("orders") or 0)
            if revenue or orders:
                trend = {
                    "points": [{
                        "period": "All",
                        "revenue": revenue,
                        "orders": orders,
                        "change_percent": None,
                    }]
                }
        priorities_payload = [
            {
                "id": item["id"],
                "type": item["type"],
                "title": item["title"],
                "explanation": item["explanation"],
                "severity": item["priority"],
                "source_capability": item["source_capability"],
                "evidence": item["evidence"],
                "suggested_action": item["suggested_action"],
                "action_route": item["action_route"],
            }
            for item in recommendations[:3]
        ]
        conversion_payload = self._conversion(snapshot, period, period_key)
        legacy_kpis_dicts = [asdict(kpi) for kpi in kpis]
        dynamic_bundle = build_dashboard_dynamic_kpis(
            session=getattr(self._analytics, "_session", None),
            tenant=tenant,
            snapshot=snapshot,
            legacy_kpis=legacy_kpis_dicts,
            conversion_payload=conversion_payload,
            priorities=priorities_payload,
            period_bounds=period,
            period_key=period_key,
        )
        payload = {
            "status": snapshot.status,
            "generated_at": datetime.now(timezone.utc),
            "company": {
                "currency": snapshot.effective_currency,
                "plan_code": snapshot.company.subscription_plan if snapshot.company is not None else "",
            },
            "period": period,
            "capabilities": sorted(snapshot.capabilities),
            "kpis": legacy_kpis_dicts,
            "visible_kpis": dynamic_bundle["visible_kpis"],
            "kpi_library": dynamic_bundle["kpi_library"],
            "preferences": dynamic_bundle["preferences"],
            "presets_available": dynamic_bundle["presets_available"],
            "data_date_span": dynamic_bundle["data_date_span"],
            "metrics": [kpi.metric for kpi in kpis if kpi.metric is not None],
            "data_freshness": DataFreshnessService().for_snapshot(snapshot).as_dict(),
            "priorities": priorities_payload,
            "trend": {"points": trend.get("points", [])},
            "category_split": self._dimension_split(
                snapshot, period, period_key, "product_category"
            ),
            "regional_split": self._dimension_split(
                snapshot, period, period_key, "customer_region",
                fallback_canonical="customer_country",
            ),
            "conversion": conversion_payload,
            "connections": {
                "total": len(snapshot.statuses),
                "ready": snapshot.statuses.count("ready"),
                "analyzing": snapshot.statuses.count("analyzing"),
                "preparing_data": snapshot.training_statuses.count("preparing_data"),
                "training_ai": snapshot.training_statuses.count("training_ai"),
                "training_failed": snapshot.training_statuses.count("training_failed"),
                "attention_required": snapshot.statuses.count("attention_required"),
                "failed": snapshot.statuses.count("failed"),
            },
            "recent_activity": [
                {
                    "kind": "dataset_imported",
                    "title": dataset.name,
                    "occurred_at": self._aware(dataset.uploaded_at),
                }
                for dataset in snapshot.datasets[:5]
            ]
            + [
                {
                    "kind": "model_activated",
                    "title": model.task_code,
                    "occurred_at": self._aware(model.created_at),
                }
                for model in snapshot.active_models[:5]
            ],
        }
        session = getattr(self._analytics, "_session", None)
        if session is not None:
            from backend.app.services.company_sector_dashboard import apply_company_sector_dashboard
            from backend.app.services.source_module_bridge import attach_bridge_to_dashboard

            payload = apply_company_sector_dashboard(
                payload,
                session,
                tenant,
                snapshot=snapshot,
                period_bounds=period,
                period_key=period_key,
            )
            payload["source_scope"] = self._source_scope(snapshot)
            payload = attach_bridge_to_dashboard(
                payload,
                session,
                tenant,
                snapshot=snapshot,
            )
            tenant_cache.set("dashboard_view", tenant.company_id, dash_cache_key, copy.deepcopy(payload), ttl_seconds=45)
            return payload
        payload["source_scope"] = self._source_scope(snapshot)
        tenant_cache.set("dashboard_view", tenant.company_id, dash_cache_key, copy.deepcopy(payload), ttl_seconds=45)
        return payload

    @staticmethod
    def _source_scope(snapshot: TenantAnalyticsSnapshot) -> dict[str, Any]:
        from backend.app.services.company_sector_dashboard import dashboard_source_scope
        from backend.app.services.source_module_bridge import scope_indication

        source_type = snapshot.active_source_type
        if source_type == "connector":
            source_id = snapshot.active_source_connection_id
        elif source_type == "dataset":
            source_id = snapshot.active_source_dataset_id
        else:
            source_id = None
        from backend.app.services.source_module_bridge import scope_labels

        mode = dashboard_source_scope(snapshot)
        code, consolidated = scope_indication(mode)
        label_fr, label_en = scope_labels(code)
        return {
            "mode": mode,
            "code": code,
            "is_consolidated": consolidated,
            "label_fr": label_fr,
            "label_en": label_en,
            "source_type": source_type,
            "source_id": str(source_id) if source_id is not None else None,
            "source_name": snapshot.active_source_name,
            "dataset_ids": sorted(str(item.dataset_id) for item in snapshot.prepared),
        }

    @staticmethod
    def _empty_split(reason: str = "missing_dimension") -> dict[str, object]:
        return {"available": False, "reason": reason, "items": []}

    def _dimension_split(
        self,
        snapshot: TenantAnalyticsSnapshot,
        period: dict[str, datetime | None],
        period_key: str | None,
        canonical: str,
        fallback_canonical: str | None = None,
    ) -> dict[str, object]:
        summary_key = period_key or "last_30_days"
        for summary in snapshot.retail_summaries:
            cached = ((summary.get("period_splits") or {}).get(summary_key) or {}).get(canonical)
            if isinstance(cached, dict) and cached.get("available"):
                return cached
            if fallback_canonical:
                cached_fallback = ((summary.get("period_splits") or {}).get(summary_key) or {}).get(fallback_canonical)
                if isinstance(cached_fallback, dict) and cached_fallback.get("available"):
                    return cached_fallback
        source = snapshot.source_for(BUSINESS_METRIC_FIELDS["revenue"])
        if source is None:
            return self._empty_split()
        date_from = None if period_key == "all" else period.get("start")
        date_to = None if period_key == "all" else period.get("end")
        result = compute_dimension_split(source, canonical, date_from=date_from, date_to=date_to)
        if result.get("available"):
            return result
        if fallback_canonical:
            fallback = compute_dimension_split(
                source, fallback_canonical, date_from=date_from, date_to=date_to
            )
            if fallback.get("available"):
                return fallback
        return result

    def _conversion(
        self,
        snapshot: TenantAnalyticsSnapshot,
        period: dict[str, datetime | None],
        period_key: str | None,
    ) -> dict[str, object]:
        summary_key = period_key or "last_30_days"
        for summary in snapshot.retail_summaries:
            cached = ((summary.get("period_conversions") or {}).get(summary_key))
            if isinstance(cached, dict) and cached.get("available") and cached.get("value") is not None:
                return cached
            if summary_key in {"last_30_days", "source_current"} and isinstance(summary.get("conversion"), dict) and summary["conversion"].get("available"):
                return summary["conversion"]
        source = snapshot.source_for(BUSINESS_METRIC_FIELDS["orders"])
        if source is not None:
            date_from = None if period_key == "all" else period.get("start")
            date_to = None if period_key == "all" else period.get("end")
            conv = compute_conversion_rate(source, date_from=date_from, date_to=date_to)
            if conv.get("available") and conv.get("value") is not None:
                return conv
        return {"available": False, "reason": "missing_sessions_or_customers", "value": None}

    def _kpi(
        self,
        key: str,
        snapshot: TenantAnalyticsSnapshot,
        currency: str,
        period: dict[str, datetime | None],
        period_key: str | None,
        metrics_service: BusinessMetricsService,
    ) -> DashboardKPI:
        summary_key = period_key or "last_30_days"
        for summary in snapshot.retail_summaries:
            metrics = (
                summary.get("current")
                if period_key is None
                else summary.get("period_metrics", {}).get(summary_key)
            )
            if metrics is not None and key in metrics:
                current = metrics[key]
                monetary = key in {"revenue", "average_order_value"}
                metric = metrics_service.metric_envelope(
                    snapshot,
                    None,
                    key,
                    current,
                    "currency" if monetary else "count",
                    period.get("start"),
                    period.get("end"),
                    int(metrics.get("orders") or 0),
                    state="AVAILABLE",
                )
                return DashboardKPI(
                    key,
                    "AVAILABLE",
                    current,
                    None,
                    None,
                    None,
                    currency if monetary else None,
                    True,
                    metric,
                )
        required = BUSINESS_METRIC_FIELDS[key]
        source = snapshot.source_for(required)
        if source is None:
            processing = snapshot.status == "processing" or any(
                status == "analyzing" for status in snapshot.statuses
            ) or any(
                status in {"preparing_data", "training_ai"}
                for status in snapshot.training_statuses
            )
            metric = metrics_service.metric_envelope(
                snapshot, None, key, None, "currency" if key in {"revenue", "average_order_value"} else "count",
                period.get("start"), period.get("end"), 0, state="SOURCE_UNAVAILABLE" if "SOURCE_UNAVAILABLE" in snapshot.retail_states else "UNAVAILABLE",
            )
            return DashboardKPI(
                key,
                "SOURCE_UNAVAILABLE" if "SOURCE_UNAVAILABLE" in snapshot.retail_states else "PROCESSING" if processing or "PROCESSING" in snapshot.retail_states else "UNAVAILABLE",
                None,
                None,
                None,
                None,
                None,
                False,
                metric,
            )

        current_overview = metrics_service.business_overview(
            snapshot,
            source,
            period_start=period.get("start"),
            period_end=period.get("end"),
        )
        current = current_overview[key]
        previous_overview = None
        if period.get("comparison_start") is not None and period.get("comparison_end") is not None:
            previous_overview = metrics_service.business_overview(
                snapshot,
                source,
                period_start=period["comparison_start"],
                period_end=period["comparison_end"],
            )
        previous_sample_size = int(previous_overview["orders"]) if previous_overview else 0
        previous = previous_overview[key] if (previous_overview is not None and previous_sample_size) else None
        absolute = current - previous if previous is not None else None
        change = round((absolute / previous) * 100, 2) if (absolute is not None and previous is not None and previous != 0) else None
        monetary = key in {"revenue", "average_order_value"}
        metric = next(item for item in current_overview["metrics"] if item["metric_id"] == key)
        return DashboardKPI(
            key,
            "AVAILABLE",
            current,
            previous,
            absolute,
            change,
            currency if monetary else None,
            True,
            metric,
        )

    @staticmethod
    def _period(
        prepared: tuple[PreparedCompanyDataset, ...], period_key: str | None
    ) -> dict[str, datetime | None]:
        if period_key is None:
            timestamps: list[datetime] = []
            for dataset in prepared:
                date_column = next(
                    (source for source, canonical in dataset.canonical_columns.items()
                     if canonical == "order_timestamp"),
                    None,
                )
                if date_column is None:
                    continue
                for row in dataset.rows:
                    timestamp = parse_business_datetime(row.get(date_column))
                    if timestamp is not None:
                        timestamps.append(
                            timestamp.replace(tzinfo=timezone.utc)
                            if timestamp.tzinfo is None
                            else timestamp.astimezone(timezone.utc)
                        )
            if not timestamps:
                return {"start": None, "end": None, "comparison_start": None, "comparison_end": None}
            end = max(timestamps)
            start = end - timedelta(days=29)
            return {
                "start": start,
                "end": end,
                "comparison_start": start - timedelta(days=30),
                "comparison_end": start - timedelta(microseconds=1),
            }
        now = datetime.now(timezone.utc)
        if period_key == "all":
            timestamps = TenantDashboardService._timestamps(prepared)
            return {
                "start": min(timestamps) if timestamps else None,
                "end": max(timestamps) if timestamps else None,
                "comparison_start": None,
                "comparison_end": None,
            }
        if period_key == "last_7_days":
            start = now - timedelta(days=7)
            comparison_start = start - timedelta(days=7)
            comparison_end = start - timedelta(microseconds=1)
        elif period_key == "last_30_days":
            start = now - timedelta(days=30)
            comparison_start = start - timedelta(days=30)
            comparison_end = start - timedelta(microseconds=1)
        elif period_key == "current_quarter":
            quarter_month = ((now.month - 1) // 3) * 3 + 1
            start = now.replace(month=quarter_month, day=1, hour=0, minute=0, second=0, microsecond=0)
            previous_quarter_month = ((quarter_month - 4) % 12) + 1
            previous_quarter_year = now.year - (1 if quarter_month == 1 else 0)
            comparison_start = datetime(
                previous_quarter_year, previous_quarter_month, 1, tzinfo=timezone.utc
            )
            comparison_end = start - timedelta(microseconds=1)
        else:
            raise ValueError("Unsupported dashboard period")
        return {
            "start": start,
            "end": now,
            "comparison_start": comparison_start,
            "comparison_end": comparison_end,
        }

    @staticmethod
    def _timestamps(
        prepared: tuple[PreparedCompanyDataset, ...],
    ) -> list[datetime]:
        timestamps = []
        for dataset in prepared:
            date_column = next(
                (source for source, canonical in dataset.canonical_columns.items()
                 if canonical == "order_timestamp"),
                None,
            )
            date_candidates = [date_column] if date_column else []
            for alt in ("Order Date", "Ship Date", "order_date", "ship_date", "date", "Date", "created_at", "timestamp", "transaction_date"):
                if alt not in date_candidates:
                    date_candidates.append(alt)
            for row in dataset.rows:
                raw_val = None
                for c in date_candidates:
                    if c in row and row[c] not in (None, ""):
                        raw_val = row[c]
                        break
                timestamp = parse_business_datetime(raw_val) if raw_val is not None else None
                if timestamp is not None:
                    timestamps.append(
                        timestamp.replace(tzinfo=timezone.utc)
                        if timestamp.tzinfo is None
                        else timestamp.astimezone(timezone.utc)
                    )
        return timestamps

    @staticmethod
    def _period_rows(
        prepared: PreparedCompanyDataset,
        period: dict[str, datetime | None],
        period_key: str | None,
    ) -> tuple[tuple[dict[str, object], ...], tuple[dict[str, object], ...]]:
        if period_key == "all":
            return prepared.rows, ()
        if period_key is None and period["start"] is None:
            return prepared.rows, ()
        reverse = {canonical: source for source, canonical in prepared.canonical_columns.items()}
        date_column = reverse.get("order_timestamp")
        date_candidates = [date_column] if date_column else []
        for alt in ("Order Date", "Ship Date", "order_date", "ship_date", "date", "Date", "created_at", "timestamp", "transaction_date"):
            if alt not in date_candidates:
                date_candidates.append(alt)

        def between(row: dict[str, object], start: datetime, end: datetime) -> bool:
            raw_val = None
            for c in date_candidates:
                if c in row and row[c] not in (None, ""):
                    raw_val = row[c]
                    break
            timestamp = parse_business_datetime(raw_val) if raw_val is not None else None
            if timestamp is None:
                return False
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            else:
                timestamp = timestamp.astimezone(timezone.utc)
            return start <= timestamp <= end

        p_start = period["start"]
        p_end = period["end"]
        comparison_start = period["comparison_start"]
        comparison_end = period["comparison_end"]
        return (
            tuple(row for row in prepared.rows if between(row, p_start, p_end))
            if p_start is not None and p_end is not None else (),
            tuple(
                row
                for row in prepared.rows
                if comparison_start is not None
                and comparison_end is not None
                and between(row, comparison_start, comparison_end)
            ) if comparison_start is not None and comparison_end is not None else (),
        )

    @staticmethod
    def _with_rows(
        prepared: PreparedCompanyDataset, rows: tuple[dict[str, object], ...]
    ) -> PreparedCompanyDataset:
        return PreparedCompanyDataset(
            company_id=prepared.company_id,
            dataset_id=prepared.dataset_id,
            version=prepared.version,
            canonical_columns=prepared.canonical_columns,
            rows=rows,
            profile=prepared.profile,
            mapping=prepared.mapping,
            cleaning_report=prepared.cleaning_report,
            quality=prepared.quality,
            capability_readiness=prepared.capability_readiness,
        )

    @staticmethod
    def _aware(value: datetime) -> datetime:
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
