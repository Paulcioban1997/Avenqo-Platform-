from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.app.ai.tools.business.analytics import (
    compute_sales_summary,
    compute_sales_trend,
    parse_business_datetime,
)
from backend.app.services.portfolio_decision_service import (
    PortfolioAnalysisUnavailable,
    build_sales_forecast_signal,
)
from backend.app.services.business_metrics_service import BusinessMetricsService
from backend.app.services.data_freshness_service import DataFreshnessService
from backend.app.services.tenant_analytics_service import TenantAnalyticsService
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.prediction.service import PredictionService


logger = logging.getLogger(__name__)

_SALES_FIELDS = frozenset({"total_amount"})
_VALID_PERIODS = frozenset({
    "all",
    "last_7_days",
    "last_30_days",
    "current_quarter",
    "current_month",
    "last_90_days",
    "year_to_date",
    "custom",
})


class InvalidSalesPeriod(ValueError):
    pass


class TenantSalesService:
    def __init__(
        self,
        session: Session,
        analytics: TenantAnalyticsService,
        prediction_service: PredictionService,
    ) -> None:
        self._session = session
        self._analytics = analytics
        self._prediction_service = prediction_service

    def build(
        self,
        tenant: TenantContext,
        *,
        period_key: str = "last_30_days",
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        self._validate_period(period_key, date_from, date_to)
        snapshot = self._analytics.load(tenant)
        source = snapshot.source_for(_SALES_FIELDS)
        if (
            source is not None
            and snapshot.active_source_provider == "shopify"
            and not self._has_shopify_orders(source)
        ):
            source = None
        freshness = DataFreshnessService().for_snapshot(snapshot)
        base = {
            "status": snapshot.status,
            "available": source is not None,
            "currency": snapshot.effective_currency,
            "capabilities": sorted(snapshot.capabilities),
            "data_freshness": freshness.as_dict(),
            "source_context": {
                "selection": snapshot.active_source_type,
                "provider": snapshot.active_source_provider,
                "name": snapshot.active_source_name,
                "dataset_id": str(snapshot.active_source_dataset_id)
                if snapshot.active_source_dataset_id is not None else None,
            },
        }
        if source is None:
            return {
                **base,
                "period": self._empty_period(period_key),
                "summary": None,
                "trend": {"granularity": "month", "points": []},
                "strongest_period": None,
                "weakest_period": None,
                "forecast": None,
                "forecast_unavailable_reason": "no_sales_source",
                "metrics": [],
            }

        metrics_service = BusinessMetricsService()
        timezone_name = getattr(snapshot.company, "timezone", None) or "UTC"
        source = metrics_service.normalize_source_timezone(source, timezone_name)
        bounds = self._resolve_period(
            source, period_key, date_from, date_to, timezone_name=timezone_name
        )
        current_result = metrics_service.sales_summary(
            snapshot,
            source,
            period_start=bounds["start"],
            period_end=bounds["end"],
        )
        current = {key: current_result[key] for key in (
            "revenue", "orders", "average_order_value", "rows_considered"
        )}
        previous = (
            metrics_service.sales_summary(
                snapshot,
                source,
                period_start=bounds["comparison_start"],
                period_end=bounds["comparison_end"],
                product=None,
            )
            if bounds["comparison_start"] is not None
            else None
        )
        # An uncovered reporting period has unknown values, not zero sales.
        # Preserve None instead of coercing it into a number or crashing.
        current["data_covered"] = current_result.get("data_covered", True)
        current["coverage_message"] = current_result.get("coverage_message")
        current["revenue_change_percent"] = (
            self._change(current["revenue"], previous["revenue"] if previous else None)
            if current["revenue"] is not None else None
        )
        current["orders_change_percent"] = (
            self._change(current["orders"], previous["orders"] if previous else None)
            if current["orders"] is not None else None
        )
        current["previous_revenue"] = previous["revenue"] if previous is not None else None
        current["previous_orders"] = previous["orders"] if previous is not None else None
        previous_values = {
            "revenue": previous["revenue"] if previous is not None else None,
            "orders": previous["orders"] if previous is not None else None,
            "average_order_value": previous["average_order_value"] if previous is not None else None,
        }
        structured_metrics = []
        for metric in current_result["metrics"]:
            previous_value = previous_values.get(metric["metric_id"])
            metric_value = metric["value"]
            metric["previous_value"] = previous_value
            metric["absolute_change"] = (
                metric_value - previous_value
                if metric_value is not None and previous_value is not None else None
            )
            metric["change_percent"] = (
                self._change(metric_value, previous_value)
                if metric_value is not None and previous_value is not None else None
            )
            structured_metrics.append(metric)

        trend = compute_sales_trend(
            source,
            date_from=bounds["start"],
            date_to=bounds["end"],
            granularity=bounds["granularity"],
        )
        points = trend["points"]
        strongest = max(points, key=lambda item: item["revenue"]) if points else None
        weakest = min(points, key=lambda item: item["revenue"]) if points else None
        forecast = self._forecast(tenant, snapshot, period_key=period_key)
        return {
            **base,
            "period": {"key": period_key, **bounds},
            "summary": current,
            "trend": trend,
            "strongest_period": strongest,
            "weakest_period": weakest,
            "forecast": forecast,
            "forecast_unavailable_reason": None if forecast else "insufficient_weekly_history",
            "metrics": structured_metrics,
        }

    @staticmethod
    def _has_shopify_orders(source) -> bool:
        order_column = next(
            (
                original
                for original, canonical in source.canonical_columns.items()
                if canonical == "order_id"
            ),
            None,
        )
        return bool(
            order_column
            and any(str(row.get(order_column) or "").strip() for row in source.rows)
        )

    def _forecast(
        self,
        tenant: TenantContext,
        snapshot,
        period_key: str = "last_30_days",
    ) -> dict[str, Any] | None:
        if any(model.task_code == "weekly_forecast" for model in snapshot.active_models):
            try:
                signal = build_sales_forecast_signal(
                    self._session,
                    tenant,
                    "retail",
                    self._prediction_service,
                )
            except (PortfolioAnalysisUnavailable, OSError, ValueError, TypeError, KeyError):
                logger.warning(
                    "Trained weekly forecast unavailable for company %s; using dataset history",
                    tenant.company_id,
                    exc_info=True,
                )
            else:
                points = list(signal.metadata.get("forecast_points") or ())
                return {
                    "granularity": "week",
                    "method": "trained_model",
                    "forecasted_total": signal.value,
                    "points": [
                        {"period": str(index + 1), "value": value}
                        for index, value in enumerate(points)
                    ],
                }

        source = snapshot.source_for(frozenset({"total_amount", "order_timestamp"}))
        if source is None:
            return None
        reverse = {canonical: original for original, canonical in source.canonical_columns.items()}
        date_column = reverse.get("order_timestamp")
        date_candidates = [date_column] if date_column else []
        for alt in ("Order Date", "Ship Date", "order_date", "ship_date", "date", "Date", "created_at", "timestamp", "transaction_date"):
            if alt not in date_candidates:
                date_candidates.append(alt)

        def _row_date(r: dict[str, object]) -> datetime | None:
            for c in date_candidates:
                if c in r and r[c] not in (None, ""):
                    val = parse_business_datetime(r[c])
                    if val is not None:
                        return val
            return None

        timestamps = [
            val
            for row in source.rows
            if (val := _row_date(row)) is not None
        ]
        if not timestamps:
            return None
        end = max(timestamps)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        is_historical = end < datetime.now(timezone.utc) - timedelta(days=14)
        history = compute_sales_trend(
            source,
            date_from=end - timedelta(days=28),
            date_to=end,
            granularity="week",
        )["points"]
        observations = [float(point["revenue"]) for point in history[-4:]]
        order_observations = [int(point.get("orders") or 0) for point in history[-4:]]
        if len(observations) < 1 or sum(observations) <= 0:
            return None
        weekly_baseline = sum(observations) / len(observations)
        weekly_orders_baseline = sum(order_observations) / len(order_observations) if order_observations else 0.0
        variance = (
            sum((x - weekly_baseline) ** 2 for x in observations) / (len(observations) - 1)
            if len(observations) > 1
            else (weekly_baseline * 0.15) ** 2
        )
        std_err = (variance / len(observations)) ** 0.5

        if period_key in ("last_7_days", "7d", "week"):
            horizon = 7
            granularity = "day"
            horizon_days = 7
            daily_baseline = round(weekly_baseline / 7.0, 2)
            daily_orders = round(weekly_orders_baseline / 7.0, 1)
            daily_std_err = (variance / len(observations)) ** 0.5 / (7.0 ** 0.5)
            point_lower = max(0.0, round(daily_baseline - 1.96 * daily_std_err, 2))
            point_upper = round(daily_baseline + 1.96 * daily_std_err, 2)
            forecast_points = [daily_baseline] * 7
            order_points = [daily_orders] * 7
            point_periods = [f"J+{i + 1}" for i in range(7)]
            total_lower = max(0.0, round(weekly_baseline - 1.96 * std_err, 2))
            total_upper = round(weekly_baseline + 1.96 * std_err, 2)
        elif period_key in ("last_90_days", "90d", "quarter", "last_quarter"):
            horizon = 12
            granularity = "week"
            horizon_days = 90
            point_lower = max(0.0, round(weekly_baseline - 1.96 * std_err, 2))
            point_upper = round(weekly_baseline + 1.96 * std_err, 2)
            forecast_points = [round(weekly_baseline, 2)] * 12
            order_points = [round(weekly_orders_baseline, 1)] * 12
            point_periods = [str(i + 1) for i in range(12)]
            total_lower = max(0.0, round(weekly_baseline * 12 - 1.96 * std_err * (12.0 ** 0.5), 2))
            total_upper = round(weekly_baseline * 12 + 1.96 * std_err * (12.0 ** 0.5), 2)
        else:
            horizon = 4
            granularity = "week"
            horizon_days = 30
            point_lower = max(0.0, round(weekly_baseline - 1.96 * std_err, 2))
            point_upper = round(weekly_baseline + 1.96 * std_err, 2)
            forecast_points = [round(weekly_baseline, 2)] * 4
            order_points = [round(weekly_orders_baseline, 1)] * 4
            point_periods = [str(i + 1) for i in range(4)]
            total_lower = max(0.0, round(weekly_baseline * 4 - 1.96 * std_err * (4.0 ** 0.5), 2))
            total_upper = round(weekly_baseline * 4 + 1.96 * std_err * (4.0 ** 0.5), 2)

        method = "historical_weekly_mean"
        historical_context = (
            f"Prévision chronologique basée sur l'historique du jeu de données (fin d'historique : {end.strftime('%Y-%m-%d')}) • Horizon : {horizon_days} jours"
            if is_historical
            else None
        )
        return {
            "granularity": granularity,
            "method": method,
            "horizon": horizon,
            "forecasted_total": round(sum(forecast_points), 2),
            "forecasted_orders": round(sum(order_points), 0),
            "lower_bound": total_lower,
            "upper_bound": total_upper,
            "historical_context": historical_context,
            "points": [
                {
                    "period": point_periods[index],
                    "value": value,
                    "orders_volume": order_points[index],
                    "lower_bound": point_lower,
                    "upper_bound": point_upper,
                }
                for index, value in enumerate(forecast_points)
            ],
        }

    @staticmethod
    def _resolve_period(source, key: str, date_from: date | None, date_to: date | None, *, timezone_name: str = "UTC"):
        resolved = BusinessMetricsService.resolve_period(
            key,
            timezone_name=timezone_name,
            date_from=date_from,
            date_to=date_to,
            source=source,
        )
        reverse = {canonical: original for original, canonical in source.canonical_columns.items()}
        date_column = reverse.get("order_timestamp")
        date_candidates = [date_column] if date_column else []
        for alt in ("Order Date", "Ship Date", "order_date", "ship_date", "date", "Date", "created_at", "timestamp", "transaction_date"):
            if alt not in date_candidates:
                date_candidates.append(alt)

        def _row_date(r: dict[str, object]) -> datetime | None:
            for c in date_candidates:
                if c in r and r[c] not in (None, ""):
                    val = parse_business_datetime(r[c])
                    if val is not None:
                        return val
            return None

        timestamps = [
            val
            for row in source.rows
            if (val := _row_date(row)) is not None
        ]
        start, end = resolved["start"], resolved["end"]
        duration = end - start if start is not None and end is not None else timedelta(0)
        days = max(1, duration.days + 1)
        granularity = "day" if days <= 31 else "week" if days <= 120 else "month"
        return {
            **resolved,
            "date_filter_available": bool(date_column and timestamps),
            "granularity": granularity,
        }

    @staticmethod
    def _validate_period(key: str, date_from: date | None, date_to: date | None) -> None:
        if key not in _VALID_PERIODS:
            raise InvalidSalesPeriod("Unsupported sales period")
        if key == "custom" and (
            date_from is None or date_to is None or date_from > date_to
        ):
            raise InvalidSalesPeriod("A valid custom date range is required")

    @staticmethod
    def _change(current: float | int, previous: float | int | None) -> float | None:
        if previous is None or previous == 0:
            return None
        return round(((current - previous) / previous) * 100, 2)

    @staticmethod
    def _empty_period(key: str) -> dict[str, Any]:
        return {
            "key": key,
            "start": None,
            "end": None,
            "comparison_start": None,
            "comparison_end": None,
            "date_filter_available": False,
            "granularity": "month",
        }

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )