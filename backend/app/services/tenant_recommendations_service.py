from __future__ import annotations

from dataclasses import replace as dc_replace
from datetime import datetime, timezone
from datetime import timedelta
from typing import Any
from urllib.parse import quote

from backend.app.ai.tools.business.analytics import (
    compute_sales_summary,
    filter_rows_by_date,
    parse_business_datetime,
    with_dataset_rows,
)
from backend.app.services.business_metrics_service import BusinessMetricsService
from backend.app.services.prediction_runtime import build_decision_service, resolve_executor
from backend.app.services.recommendation_severity import RecommendationSeverityPolicy
from backend.app.services.tenant_analytics_service import TenantAnalyticsService, TenantAnalyticsSnapshot
from backend.app.services.data_freshness_service import DataFreshnessService
from backend.app.services.business_metrics_service import BusinessMetricsService
from backend.app.services.tenant_products_service import TenantProductsService
from shared.ai_engine.contracts import TenantContext
from shared.ai_engine.decision_intelligence.contracts import (
    BusinessSignal,
    DecisionContext,
    SignalDirection,
)
from shared.ai_engine.prediction.service import PredictionService


_MAX_SYNCHRONOUS_RECOMMENDATION_CUSTOMERS = 25
_MIN_RECOMMENDATION_ORDERS = 5


class TenantRecommendationsService:
    def __init__(
        self,
        analytics: TenantAnalyticsService,
        products: TenantProductsService,
        predictions: PredictionService | None,
        severity_policy: RecommendationSeverityPolicy | None = None,
    ) -> None:
        self._analytics = analytics
        self._products = products
        self._predictions = predictions
        self._severity_policy = severity_policy or RecommendationSeverityPolicy()

    def build(self, tenant: TenantContext) -> dict[str, Any]:
        snapshot = self._analytics.load(tenant)
        return self.build_from_snapshot(tenant, snapshot)

    def build_from_snapshot(
        self,
        tenant: TenantContext,
        snapshot: TenantAnalyticsSnapshot,
        *,
        period_key: str | None = None,
        period_bounds: dict[str, datetime | None] | None = None,
    ) -> dict[str, Any]:
        generated_at = datetime.now(timezone.utc)
        freshness = DataFreshnessService().for_snapshot(snapshot, queried_at=generated_at)

        effective_snapshot = snapshot
        p_start = period_bounds.get("start") if period_bounds else None
        p_end = period_bounds.get("end") if period_bounds else None
        is_explicit_window = bool(
            period_key is not None
            and period_key != "all"
            and (p_start is not None or p_end is not None)
        )
        if is_explicit_window and snapshot.prepared:
            tz_name = getattr(snapshot.company, "timezone", None) or "UTC"
            scoped_prepared = []
            for prep in snapshot.prepared:
                norm_prep = BusinessMetricsService.normalize_source_timezone(prep, tz_name)
                reverse = {canonical: orig for orig, canonical in norm_prep.canonical_columns.items()}
                filtered = filter_rows_by_date(norm_prep.rows, reverse, p_start, p_end)
                scoped_prepared.append(with_dataset_rows(norm_prep, filtered))
            effective_snapshot = dc_replace(snapshot, prepared=tuple(scoped_prepared))

        source = self._products.source_for(effective_snapshot)
        order_count = self._distinct_order_count(effective_snapshot)
        all_time_order_count = self._distinct_order_count(snapshot) if is_explicit_window else order_count

        # Strict Section 11 guarantee: When the selected period contains 0 transactions
        # (e.g., last 30 calendar days on a historical dataset), never leak stale all-time
        # product/sales priorities and never fabricate a sales drop!
        if is_explicit_window and order_count == 0:
            notice_recs: list[dict[str, Any]] = []
            if all_time_order_count > 0:
                all_src = snapshot.source_for(frozenset({"order_timestamp"}))
                tz_name = getattr(snapshot.company, "timezone", None) or "UTC"
                ts = BusinessMetricsService._timestamps(all_src, tz_name) if all_src else []
                max_dt_str = max(ts).date().isoformat() if ts else None
                min_dt_str = min(ts).date().isoformat() if ts else None
                span_txt = f"{min_dt_str} → {max_dt_str}" if (min_dt_str and max_dt_str) else "historique"
                notice_recs.append({
                    "id": f"data_freshness_notice:{period_key}",
                    "type": "data_freshness_notice",
                    "severity": "informational",
                    "priority": "informational",
                    "title": "Aucune transaction sur la période sélectionnée",
                    "description": (
                        f"La source active (« {snapshot.active_source_name or 'Dataset'} ») couvre la plage {span_txt} "
                        f"et ne contient aucune commande dans la fenêtre sélectionnée. Sélectionnez « Toute la période » "
                        f"ou « 30 j fin de fichier », ou importez des données récentes."
                    ),
                    "explanation": (
                        f"La source active (« {snapshot.active_source_name or 'Dataset'} ») couvre la plage {span_txt} "
                        f"et ne contient aucune commande dans la fenêtre sélectionnée. Sélectionnez « Toute la période » "
                        f"ou « 30 j fin de fichier », ou importez des données récentes."
                    ),
                    "source_capability": "data_freshness",
                    "metric": "orders",
                    "period": period_key,
                    "evidence": {
                        "period": period_key,
                        "orders_in_period": 0,
                        "historical_orders_total": all_time_order_count,
                        "dataset_min_date": min_dt_str,
                        "dataset_max_date": max_dt_str,
                    },
                    "suggested_action": "Sélectionner Toute la période ou importer des données récentes",
                    "recommended_action": "Sélectionner Toute la période ou importer des données récentes",
                    "action_route": "/data",
                    "generated_at": generated_at,
                    "lifecycle": "active",
                })
            return {
                "status": snapshot.status,
                "currency": snapshot.effective_currency,
                "generated_at": generated_at,
                "recommendation_state": "PERIOD_EMPTY",
                "order_count": 0,
                "min_orders_required": _MIN_RECOMMENDATION_ORDERS,
                "data_freshness": freshness.as_dict(),
                "recommendations": notice_recs,
            }

        signals: list[BusinessSignal] = []
        metadata_by_key: dict[tuple[str, str], dict[str, Any]] = {}
        if order_count >= _MIN_RECOMMENDATION_ORDERS:
            self._sales_signal(
                tenant,
                snapshot if period_key in {None, "all", "dataset_last_30_days"} else effective_snapshot,
                generated_at,
                signals,
                metadata_by_key,
                explicit_bounds=period_bounds if is_explicit_window else None,
                explicit_period_key=period_key,
            )
        if source is not None:
            products = self._products.portfolio(
                BusinessMetricsService.normalize_source_timezone(
                    source, getattr(effective_snapshot.company, "timezone", None) or "UTC"
                )
            )
            if order_count >= _MIN_RECOMMENDATION_ORDERS:
                self._product_signals(tenant, products, generated_at, signals, metadata_by_key)
            if not is_explicit_window or order_count >= _MIN_RECOMMENDATION_ORDERS:
                self._model_signal(tenant, effective_snapshot, source, generated_at, signals, metadata_by_key)

        if not signals:
            return {
                "status": snapshot.status,
                "currency": snapshot.effective_currency,
                "generated_at": generated_at,
                "recommendation_state": "INSUFFICIENT_DATA" if order_count < _MIN_RECOMMENDATION_ORDERS else "NO_RECOMMENDATIONS",
                "order_count": order_count,
                "min_orders_required": _MIN_RECOMMENDATION_ORDERS,
                "data_freshness": freshness.as_dict(),
                "recommendations": [],
            }

        decisions = build_decision_service("retail").build_bundle(
            DecisionContext(company_id=tenant.company_id, module_code="retail"),
            signals,
        ).decisions
        recommendations = []
        source_context = {
            "selection": snapshot.active_source_type,
            "provider": snapshot.active_source_provider,
            "name": snapshot.active_source_name,
            "dataset_id": str(snapshot.active_source_dataset_id)
            if snapshot.active_source_dataset_id is not None else None,
        }
        seen: set[tuple[str, str]] = set()
        for decision in decisions:
            signal = decision.insight.signals[0]
            key = (signal.task_code, signal.entity)
            if key in seen:
                continue
            seen.add(key)
            metadata = metadata_by_key[key]
            assessment = metadata.get("severity_assessment")
            recommendations.append(
                {
                    "id": f"{signal.task_code}:{signal.entity}",
                    "type": signal.task_code,
                    "severity": assessment.severity if assessment is not None else decision.priority.value,
                    "title": metadata["title"],
                    "description": metadata["explanation"],
                    "explanation": metadata["explanation"],
                    "priority": assessment.severity if assessment is not None else decision.priority.value,
                    "severity_reason": assessment.reason if assessment is not None else "decision_intelligence_policy",
                    "severity_score": assessment.score if assessment is not None else None,
                    "severity_factors": {
                        "absolute_impact": assessment.absolute_impact,
                        "revenue_share": assessment.revenue_share,
                    } if assessment is not None else {},
                    "source_capability": signal.capability,
                    "metric": signal.metric,
                    "period": metadata.get("period", metadata["evidence"].get("period")),
                    "source": source_context,
                    "freshness_status": freshness.freshness_status,
                    "freshness_timestamp": freshness.last_updated_at,
                    "evidence": metadata["evidence"],
                    "affected_entity": signal.entity,
                    "confidence": signal.confidence,
                    "estimated_impact": metadata.get("estimated_impact"),
                    "affected_product": metadata.get("affected_product"),
                    "suggested_action": metadata["suggested_action"],
                    "recommended_action": metadata["suggested_action"],
                    "action_route": metadata["action_route"],
                    "generated_at": generated_at,
                    "source_model_version": metadata.get("source_model_version"),
                    "lifecycle": "active",
                }
            )
        return {
            "status": snapshot.status,
            "currency": snapshot.effective_currency,
            "generated_at": generated_at,
            "recommendation_state": "READY",
            "data_freshness": freshness.as_dict(),
            "recommendations": self._rank_and_limit(recommendations),
        }

    @staticmethod
    def _distinct_order_count(snapshot: TenantAnalyticsSnapshot) -> int:
        source = snapshot.source_for(frozenset({"order_id"}))
        if source is None:
            return 0
        return len({
            str(row["order_id"]).strip()
            for row in snapshot._canonical_rows(source)
            if row.get("order_id") is not None and str(row["order_id"]).strip()
        })

    def _sales_signal(
        self,
        tenant,
        snapshot,
        generated_at,
        signals,
        metadata_by_key,
        *,
        explicit_bounds: dict[str, datetime | None] | None = None,
        explicit_period_key: str | None = None,
    ) -> None:
        source = snapshot.source_for(frozenset({"total_amount", "order_timestamp"}))
        if source is None:
            return
        metrics_service = BusinessMetricsService()
        tz_name = getattr(snapshot.company, "timezone", None) or "UTC"
        if explicit_bounds is not None and explicit_bounds.get("comparison_start") is not None:
            bounds = explicit_bounds
        else:
            timestamps = BusinessMetricsService._timestamps(source, tz_name)
            is_historical = bool(timestamps and max(timestamps) < generated_at - timedelta(days=30))
            period_key = None if (is_historical or explicit_period_key in {"all", "dataset_last_30_days"}) else "last_30_days"
            bounds = metrics_service.resolve_period(
                period_key,
                timezone_name=tz_name,
                now=generated_at,
                source=source,
            )
        current = metrics_service.sales_summary(
            snapshot,
            source,
            period_start=bounds["start"],
            period_end=bounds["end"],
            queried_at=generated_at,
        )
        previous = metrics_service.sales_summary(
            snapshot,
            source,
            period_start=bounds["comparison_start"],
            period_end=bounds["comparison_end"],
            queried_at=generated_at,
        )
        current_revenue = float(current["revenue"])
        previous_revenue = float(previous["revenue"])
        if previous_revenue == 0:
            return
        change = round(
            ((current_revenue - previous_revenue) / previous_revenue) * 100,
            2,
        )
        if abs(change) < 10:
            return
        declining = change < 0
        task_code = "revenue_decline" if declining else "revenue_growth"
        signal = BusinessSignal(
            company_id=tenant.company_id,
            module_code="retail",
            task_code=task_code,
            capability="revenue",
            entity="tenant_business",
            metric="revenue",
            value=current_revenue,
            previous_value=previous_revenue,
            direction=SignalDirection.DOWN if declining else SignalDirection.UP,
            confidence=1.0,
            timestamp=generated_at,
        )
        signals.append(signal)
        assessment = self._severity_policy.assess_revenue_change(
            current=current_revenue,
            previous=previous_revenue,
            tenant_revenue=max(abs(current_revenue), abs(previous_revenue)),
        )
        metadata_by_key[(task_code, signal.entity)] = {
            "title": task_code,
            "explanation": "revenue_changed_materially",
            "evidence": {
                "current": current_revenue,
                "comparison": previous_revenue,
                "change_percent": change,
                "period": "last_30_days_vs_previous",
            },
            "severity_assessment": assessment,
            "estimated_impact": round(current_revenue - previous_revenue, 2),
            "suggested_action": "review_sales_performance",
            "action_route": "/retail/sales",
        }

    def _product_signals(self, tenant, products, generated_at, signals, metadata_by_key) -> None:
        revenue_products = [item for item in products if item["revenue"] is not None]
        tenant_revenue = max(
            sum(float(item.get("current_revenue") or 0) for item in revenue_products),
            sum(float(item.get("previous_revenue") or 0) for item in revenue_products),
        )
        for product in revenue_products:
            change = product.get("change_percent")
            if change is None or abs(float(change)) < 10:
                continue
            declining = float(change) < 0
            task_code = "product_decline" if declining else "product_growth"
            signal = BusinessSignal(
                company_id=tenant.company_id,
                module_code="retail",
                task_code=task_code,
                capability="revenue",
                entity=str(product["product_id"]),
                metric="product_revenue",
                value=float(product["current_revenue"]),
                previous_value=float(product["previous_revenue"]),
                direction=SignalDirection.DOWN if declining else SignalDirection.UP,
                confidence=1.0,
                timestamp=generated_at,
            )
            signals.append(signal)
            assessment = self._severity_policy.assess_revenue_change(
                current=float(product["current_revenue"]),
                previous=float(product["previous_revenue"]),
                tenant_revenue=tenant_revenue,
            )
            product_id = str(product["product_id"])
            affected_product = {
                "id": product_id,
                "name": product.get("name"),
                "category": product.get("category"),
            }
            metadata_by_key[(task_code, signal.entity)] = {
                "title": task_code,
                "explanation": "product_revenue_changed",
                "period": "dataset_last_30_days_vs_previous",
                "evidence": {
                    "product_id": product_id,
                    "product_name": product.get("name"),
                    "category": product.get("category"),
                    "current": product["current_revenue"],
                    "comparison": product["previous_revenue"],
                    "absolute_change": round(
                        float(product["current_revenue"]) - float(product["previous_revenue"]),
                        2,
                    ),
                    "change_percent": change,
                    "revenue_share_percent": round(assessment.revenue_share * 100, 2),
                    "period": product["comparison_period"],
                },
                "severity_assessment": assessment,
                "estimated_impact": round(
                    float(product["current_revenue"]) - float(product["previous_revenue"]),
                    2,
                ),
                "affected_product": affected_product,
                "suggested_action": "review_product_performance",
                "action_route": f"/retail/products?product_id={quote(product_id, safe='')}",
            }

        total_revenue = sum(float(item["revenue"]) for item in revenue_products)
        if len(revenue_products) > 1 and total_revenue > 0:
            top = max(revenue_products, key=lambda item: float(item["revenue"]))
            share = float(top["revenue"]) / total_revenue
            if share >= 0.5:
                signal = BusinessSignal(
                    company_id=tenant.company_id,
                    module_code="retail",
                    task_code="product_concentration",
                    capability="product_concentration",
                    entity=str(top["product_id"]),
                    metric="revenue_share",
                    value=share,
                    direction=SignalDirection.RISK,
                    confidence=1.0,
                    timestamp=generated_at,
                )
                signals.append(signal)
                metadata_by_key[(signal.task_code, signal.entity)] = {
                    "title": "product_concentration",
                    "explanation": "product_revenue_concentrated",
                    "evidence": {
                        "product_id": str(top["product_id"]),
                        "product_name": top.get("name"),
                        "category": top.get("category"),
                        "current": round(share * 100, 2),
                        "revenue_share": round(share * 100, 2),
                        "period": "all_ready_data",
                    },
                    "affected_product": {
                        "id": str(top["product_id"]),
                        "name": top.get("name"),
                        "category": top.get("category"),
                    },
                    "suggested_action": "review_product_concentration",
                    "action_route": f"/retail/products?product_id={quote(str(top['product_id']), safe='')}",
                }

    @staticmethod
    def _rank_and_limit(recommendations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        priority = {"critical": 0, "high": 1, "medium": 2, "low": 3, "informational": 4}
        ranked = sorted(
            recommendations,
            key=lambda item: (
                priority.get(item["priority"], 5),
                -abs(float(item.get("estimated_impact") or 0)),
                item["id"],
            ),
        )
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        per_type: dict[str, int] = {}
        for item in ranked:
            if item["id"] in seen or per_type.get(item["type"], 0) >= 5:
                continue
            seen.add(item["id"])
            per_type[item["type"]] = per_type.get(item["type"], 0) + 1
            result.append(item)
            if len(result) == 12:
                break
        return result

    def _model_signal(self, tenant, snapshot, source, generated_at, signals, metadata_by_key) -> None:
        if self._predictions is None:
            return
        model = next(
            (
                item
                for item in snapshot.active_models
                if item.task_code == "recommendation"
                and item.training_job.dataset_id == source.dataset_id
            ),
            None,
        )
        reverse = {canonical: original for original, canonical in source.canonical_columns.items()}
        customer_column = reverse.get("customer_id")
        if model is None or customer_column is None:
            return
        customers = sorted({str(row[customer_column]) for row in source.rows if row.get(customer_column) is not None})
        if len(customers) > _MAX_SYNCHRONOUS_RECOMMENDATION_CUSTOMERS:
            return
        opportunity_count = 0
        confidence_values: list[float] = []
        executor = resolve_executor(model.model_type)
        for customer_id in customers:
            try:
                outcome = self._predictions.predict(
                    tenant,
                    model.module_code,
                    "recommendation",
                    {"customer_id": customer_id, "top_k": 5},
                    executor,
                )
            except Exception:
                continue
            if outcome.get("result"):
                opportunity_count += 1
                if outcome.get("confidence") is not None:
                    confidence_values.append(float(outcome["confidence"]))
        if opportunity_count == 0:
            return
        confidence = sum(confidence_values) / len(confidence_values) if confidence_values else 0.6
        signal = BusinessSignal(
            company_id=tenant.company_id,
            module_code=model.module_code,
            task_code="cross_sell_opportunity",
            capability="recommendation",
            entity="customer_portfolio",
            metric="customers_with_recommendations",
            value=float(opportunity_count),
            direction=SignalDirection.OPPORTUNITY,
            confidence=confidence,
            timestamp=generated_at,
        )
        signals.append(signal)
        metadata_by_key[(signal.task_code, signal.entity)] = {
            "title": "cross_sell_opportunity",
            "explanation": "cross_sell_available",
            "evidence": {"current": opportunity_count, "period": "current_ready_dataset"},
            "suggested_action": "review_cross_sell_opportunities",
            "action_route": "/retail/customers",
            "source_model_version": model.version,
        }
