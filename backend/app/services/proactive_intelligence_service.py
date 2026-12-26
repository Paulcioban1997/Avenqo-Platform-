"""AVENQO Phase 9.2 — Deterministic-First Proactive Business Intelligence Service.

Detects operational risks, revenue drops, margin leakage, growth opportunities,
overdue receivables/payables, CRM cancellations/open slots, stockout risks, and
delivery delays purely from authorized tenant data (0 AI credits consumed).

Epistemological & Security Guarantees:
- Never invents missing data or treats unavailable metrics as zero.
- Distinguishes clearly: `imported`, `synced`, `posted`, `forecast`.
- Never double-counts overlapping sources (uses the active selected source scope).
- Respects active module entitlements & RBAC (`accounting:read`, `crm:appointments:read`).
- Enforces strict PostgreSQL FORCE RLS via `apply_tenant_rls`.
- Optional generative synthesis (`synthesize_briefing`) runs ONLY on explicit user
  request via `AvenqoAIGateway` with reserve -> generate -> settle/release metering.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import logging
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.ai.tools.business.analytics import (
    compute_sales_summary,
    filter_rows_by_date,
    parse_business_datetime,
    with_dataset_rows,
)
from backend.app.core.permission_grants import effective_permissions
from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.models.company import Company
from backend.app.models.crm import CRMAppointment
from backend.app.models.user import User
from backend.app.services.business_metrics_service import BusinessMetricsService
from backend.app.services.company_sector_profile import primary_company_sector_code
from backend.app.services.dynamic_kpi_engine import (
    SemanticDatasetFinancialAnalyzer,
    parse_decimal_amount,
    quantize_money,
)
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.tenant_analytics_service import (
    BUSINESS_METRIC_FIELDS,
    TenantAnalyticsService,
    TenantAnalyticsSnapshot,
)
from backend.app.services.tenant_rls import apply_tenant_rls
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)


MODULE_DIMENSION_MATRIX: list[dict[str, str]] = [
    {"module": "dashboard", "global_scope": "yes", "realtime": "yes", "historical": "yes"},
    {"module": "enterprise_intelligence", "global_scope": "yes", "realtime": "yes", "historical": "yes"},
    {"module": "accounting", "global_scope": "consolidated", "realtime": "yes", "historical": "yes"},
    {"module": "crm", "global_scope": "permission_scoped", "realtime": "yes", "historical": "yes"},
    {"module": "transport", "global_scope": "yes", "realtime": "yes", "historical": "yes"},
    {"module": "hr", "global_scope": "permission_scoped", "realtime": "yes", "historical": "yes"},
    {"module": "my_day", "global_scope": "no", "realtime": "yes", "historical": "when_relevant"},
    {"module": "documents_data", "global_scope": "no", "realtime": "sync_status", "historical": "file_history"},
    {"module": "super_admin", "global_scope": "authorized_saas", "realtime": "yes", "historical": "yes"},
]


def _safe_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        dec = parse_decimal_amount(value)
        return float(dec) if dec is not None else None
    except Exception:
        return None


def _role_label(user: User) -> str:
    role_val = getattr(user.role, "value", str(user.role or "user")).lower()
    title = str(getattr(user, "job_title", "") or "").lower()
    if any(k in title for k in ("comptable", "cpa", "accountant", "auditeur", "fiscal")):
        return "accountant"
    if any(k in title for k in ("chauffeur", "driver", "livreur", "dispatch", "flotte")):
        return "operations"
    if any(k in title for k in ("vente", "sales", "commercial", "marketing")):
        return "commercial"
    if role_val in {"owner", "admin"}:
        return "executive"
    return role_val or "staff"


def _source_type_from_snapshot(snapshot: TenantAnalyticsSnapshot) -> str:
    stype = str(getattr(snapshot, "active_source_type", "") or "").lower()
    if stype in {"connector", "live", "realtime", "api", "oauth"}:
        return "synced"
    return "imported"


def _dataset_date_span(snapshot: TenantAnalyticsSnapshot) -> tuple[datetime | None, datetime | None]:
    tz_name = getattr(snapshot.company, "timezone", None) or "UTC"
    all_ts: list[datetime] = []
    for prep in snapshot.prepared:
        norm = BusinessMetricsService.normalize_source_timezone(prep, tz_name)
        all_ts.extend(BusinessMetricsService._timestamps(norm, tz_name))
    if not all_ts:
        return None, None
    return min(all_ts), max(all_ts)


def _compute_period_window_totals(
    snapshot: TenantAnalyticsSnapshot,
    start: datetime,
    end: datetime,
) -> tuple[float, int]:
    tz_name = getattr(snapshot.company, "timezone", None) or "UTC"
    total_rev = 0.0
    order_ids: set[str] = set()
    row_orders = 0
    for prep in snapshot.prepared:
        norm = BusinessMetricsService.normalize_source_timezone(prep, tz_name)
        reverse = {canonical: orig for orig, canonical in norm.canonical_columns.items()}
        rows = filter_rows_by_date(norm.rows, reverse, start, end)
        if not rows:
            continue
        rev_col = reverse.get("revenue") or reverse.get("sales_amount") or reverse.get("total_amount")
        ord_col = reverse.get("order_id") or reverse.get("transaction_id")
        for r in rows:
            if rev_col:
                amt = _safe_float(r.get(rev_col))
                if amt is not None:
                    total_rev += amt
            if ord_col and r.get(ord_col) is not None and str(r.get(ord_col)).strip():
                order_ids.add(str(r.get(ord_col)).strip())
            else:
                row_orders += 1
    return round(total_rev, 2), (len(order_ids) if order_ids else row_orders)


def _build_comparable_series(
    snapshot: TenantAnalyticsSnapshot,
    *,
    source_name: str,
    currency: str,
    window_days: int = 90,
) -> dict[str, Any]:
    """Build real current vs previous comparable-period series (never fabricated)."""
    min_dt, max_dt = _dataset_date_span(snapshot)
    if min_dt is None or max_dt is None:
        return {
            "available": False,
            "is_forecast": False,
            "currency": currency,
            "source_name": source_name,
            "period_label": None,
            "comparison_label": None,
            "points": [],
        }

    span_days = max(1, (max_dt.date() - min_dt.date()).days)
    # Pick a meaningful bucket granularity based on the available data span
    if span_days >= 180:
        # Compare last 6 months vs preceding 6 months (or split monthly within last 12 months)
        buckets = 6
        bucket_days = 30
        label_prefix = "M"
    elif span_days >= 42:
        buckets = 6
        bucket_days = 7
        label_prefix = "S"
    else:
        buckets = min(7, max(2, span_days // 2))
        bucket_days = max(1, span_days // (buckets * 2))
        label_prefix = "J"

    curr_end = max_dt.replace(hour=23, minute=59, second=59, microsecond=999999)
    curr_start = curr_end - timedelta(days=buckets * bucket_days - 1)
    prev_end = curr_start - timedelta(seconds=1)
    prev_start = prev_end - timedelta(days=buckets * bucket_days - 1)

    tz_name = getattr(snapshot.company, "timezone", None) or "UTC"
    curr_vals = [0.0] * buckets
    prev_vals = [0.0] * buckets
    curr_labels: list[str] = []

    for i in range(buckets):
        b_start = curr_start + timedelta(days=i * bucket_days)
        b_end = min(curr_end, b_start + timedelta(days=bucket_days) - timedelta(seconds=1))
        if bucket_days >= 28:
            curr_labels.append(b_start.strftime("%Y-%m"))
        else:
            curr_labels.append(f"{b_start.strftime('%d/%m')}")
        pb_start = prev_start + timedelta(days=i * bucket_days)
        pb_end = min(prev_end, pb_start + timedelta(days=bucket_days) - timedelta(seconds=1))
        c_rev, _ = _compute_period_window_totals(snapshot, b_start, b_end)
        p_rev, _ = _compute_period_window_totals(snapshot, pb_start, pb_end)
        curr_vals[i] = c_rev
        prev_vals[i] = p_rev

    has_signal = any(v != 0.0 for v in curr_vals) or any(v != 0.0 for v in prev_vals)
    if not has_signal:
        return {
            "available": False,
            "is_forecast": False,
            "currency": currency,
            "source_name": source_name,
            "period_label": None,
            "comparison_label": None,
            "points": [],
        }

    return {
        "available": True,
        "is_forecast": False,
        "currency": currency,
        "source_name": source_name,
        "granularity": "month" if bucket_days >= 28 else ("week" if bucket_days >= 7 else "day"),
        "period_label": f"{curr_start.date().isoformat()} → {curr_end.date().isoformat()}",
        "comparison_label": f"{prev_start.date().isoformat()} → {prev_end.date().isoformat()}",
        "bucket_prefix": label_prefix,
        "points": [
            {
                "label": curr_labels[i],
                "current": round(curr_vals[i], 2),
                "previous": round(prev_vals[i], 2),
            }
            for i in range(buckets)
        ],
    }


def _detect_column_signals(snapshot: TenantAnalyticsSnapshot, company_currency: str) -> dict[str, Any]:
    """Scan active dataset rows deterministically for margins, stock, delivery delays, and currency."""
    result: dict[str, Any] = {
        "currency": company_currency,
        "currency_confirmed": False,
        "currency_provenance": "company_default_unconfirmed",
        "loss_products": [],
        "loss_total": 0.0,
        "top_products": [],
        "profit_total": None,
        "sales_total": None,
        "low_stock_items": [],
        "stock_column_found": False,
        "delayed_deliveries": 0,
        "delivery_total": 0,
        "delivery_column_found": False,
        "top_region": None,
        "row_count": 0,
    }
    if not snapshot.prepared:
        return result

    product_profit: dict[str, float] = defaultdict(float)
    product_sales: dict[str, float] = defaultdict(float)
    region_sales: dict[str, float] = defaultdict(float)
    has_profit = False
    sales_acc = 0.0
    profit_acc = 0.0

    for prep in snapshot.prepared:
        rows = list(prep.rows)
        if not rows:
            continue
        result["row_count"] += len(rows)
        cols = list(rows[0].keys())
        ds_obj = next((d for d in snapshot.datasets if d.id == prep.dataset_id), None)
        analysis = SemanticDatasetFinancialAnalyzer.analyze_rows(
            dataset_id=str(prep.dataset_id),
            dataset_name=(ds_obj.name if ds_obj else (snapshot.active_source_name or "Source active")),
            source_format=(getattr(ds_obj, "type", "csv") or "csv"),
            columns=cols,
            rows=rows,
            company_default_currency=company_currency,
            existing_canonical=prep.canonical_columns,
        )
        result["currency"] = analysis.currency
        result["currency_confirmed"] = analysis.currency_confirmed
        result["currency_provenance"] = analysis.currency_provenance
        if analysis.sales_total is not None:
            sales_acc += float(analysis.sales_total)
        if analysis.profit_total is not None:
            has_profit = True
            profit_acc += float(analysis.profit_total)

        lower_map = {str(c).strip().lower(): c for c in cols}
        prod_col = next(
            (lower_map[k] for k in ("product name", "product_name", "product", "produit", "sku", "item", "sub-category", "category") if k in lower_map),
            None,
        )
        sales_col = next(
            (lower_map[k] for k in ("sales", "revenue", "amount", "total", "chiffre d'affaires", "montant") if k in lower_map),
            None,
        )
        profit_col = next(
            (lower_map[k] for k in ("profit", "net profit", "benefice", "bénéfice", "margin_amount") if k in lower_map),
            None,
        )
        stock_col = next(
            (lower_map[k] for k in ("stock", "inventory", "stock_qty", "inventory_qty", "qty_on_hand", "quantity_on_hand") if k in lower_map),
            None,
        )
        region_col = next(
            (lower_map[k] for k in ("region", "city", "state", "ville", "province", "country") if k in lower_map),
            None,
        )
        order_date_col = next(
            (lower_map[k] for k in ("order date", "order_date", "date_commande") if k in lower_map),
            None,
        )
        ship_date_col = next(
            (lower_map[k] for k in ("ship date", "ship_date", "delivery date", "delivery_date") if k in lower_map),
            None,
        )

        if stock_col:
            result["stock_column_found"] = True
            low_seen: dict[str, float] = {}
            for r in rows:
                qty = _safe_float(r.get(stock_col))
                if qty is not None and qty <= 5:
                    label = str(r.get(prod_col) or "Article").strip()[:80] if prod_col else "Article"
                    if label not in low_seen or qty < low_seen[label]:
                        low_seen[label] = qty
            result["low_stock_items"] = [
                {"product": k, "stock": v}
                for k, v in sorted(low_seen.items(), key=lambda x: x[1])[:5]
            ]

        if order_date_col and ship_date_col:
            result["delivery_column_found"] = True
            for r in rows:
                od = parse_business_datetime(r.get(order_date_col))
                sd = parse_business_datetime(r.get(ship_date_col))
                if od and sd:
                    result["delivery_total"] += 1
                    if (sd - od).days > 5:
                        result["delayed_deliveries"] += 1

        for r in rows:
            s_val = _safe_float(r.get(sales_col)) if sales_col else None
            p_val = _safe_float(r.get(profit_col)) if profit_col else None
            if prod_col:
                pname = str(r.get(prod_col) or "").strip()
                if pname:
                    if s_val is not None:
                        product_sales[pname] += s_val
                    if p_val is not None:
                        product_profit[pname] += p_val
            if region_col and s_val is not None:
                rname = str(r.get(region_col) or "").strip()
                if rname:
                    region_sales[rname] += s_val

    if sales_acc > 0 or result["row_count"] > 0:
        result["sales_total"] = round(sales_acc, 2)
    if has_profit:
        result["profit_total"] = round(profit_acc, 2)

    if product_profit:
        losses = [
            {"product": k, "profit": round(v, 2), "sales": round(product_sales.get(k, 0.0), 2)}
            for k, v in product_profit.items()
            if v < 0
        ]
        losses.sort(key=lambda x: x["profit"])
        result["loss_products"] = losses[:5]
        result["loss_total"] = round(sum(x["profit"] for x in losses), 2)
        result["loss_products_count"] = len(losses)

    if product_sales:
        tops = [
            {
                "product": k,
                "sales": round(v, 2),
                "profit": round(product_profit[k], 2) if k in product_profit else None,
            }
            for k, v in sorted(product_sales.items(), key=lambda x: x[1], reverse=True)[:5]
        ]
        result["top_products"] = tops

    if region_sales:
        top_r, top_v = max(region_sales.items(), key=lambda x: x[1])
        total_r = sum(region_sales.values()) or 1.0
        result["top_region"] = {
            "name": top_r,
            "sales": round(top_v, 2),
            "share_pct": round(top_v / total_r * 100.0, 1),
        }

    return result


class ProactiveIntelligenceService:
    """Builds the unified, role- and sector-adapted proactive briefing."""

    def __init__(self, db: Session, analytics: TenantAnalyticsService | None = None) -> None:
        self._db = db
        self._analytics = analytics

    def build_briefing(
        self,
        tenant: TenantContext,
        user: User,
    ) -> dict[str, Any]:
        apply_tenant_rls(self._db, tenant.company_id)
        company = self._db.get(Company, tenant.company_id)
        now = datetime.now(timezone.utc)
        sector_code = primary_company_sector_code(self._db, company) if company else "custom"
        role_key = _role_label(user)
        perms = set(effective_permissions(user))

        entitlements = ModuleEntitlementService(self._db)
        accounting_active = entitlements.can_use_module(tenant, "accounting")
        crm_active = entitlements.can_use_module(tenant, "crm")
        can_read_accounting = accounting_active and (
            "accounting:read" in perms or "accounting:write" in perms or bool(getattr(user, "is_platform_admin", False))
        )
        can_read_crm = crm_active and (
            "crm:appointments:read" in perms or "crm:clients:read" in perms or "data:read" in perms
        )

        # Load active source analytics strictly once (zero double-counting across overlapping sources)
        analytics = self._analytics
        if analytics is None:
            from backend.app.dependencies.datasets import (
                get_company_dataset_ingestion_service,
                get_data_import_policy,
            )

            policy = get_data_import_policy(self._db)
            ingestion = get_company_dataset_ingestion_service(self._db, policy)
            analytics = TenantAnalyticsService(self._db, ingestion)
        snapshot = analytics.load_for_dashboard(tenant)
        company_currency = (getattr(company, "currency_code", None) or snapshot.currency or "CAD").upper()
        source_name = snapshot.active_source_name or None
        source_type = _source_type_from_snapshot(snapshot)
        synced_at = now.isoformat()
        if snapshot.datasets:
            uploaded_dates: list[datetime] = [
                ts
                for d in snapshot.datasets
                if isinstance((ts := getattr(d, "uploaded_at", None)), datetime)
            ]
            if uploaded_dates:
                synced_at = max(uploaded_dates).isoformat()

        signals = _detect_column_signals(snapshot, company_currency)
        currency = signals["currency"] or company_currency
        min_dt, max_dt = _dataset_date_span(snapshot)
        period_label = (
            f"{min_dt.date().isoformat()} → {max_dt.date().isoformat()}"
            if min_dt and max_dt
            else None
        )

        # Window-over-window revenue & order comparison (uses real dates inside the active source)
        curr_rev: float | None = None
        prev_rev: float | None = None
        rev_change_pct: float | None = None
        curr_orders: int | None = None
        prev_orders: int | None = None
        if min_dt and max_dt:
            span_days = max(1, (max_dt.date() - min_dt.date()).days)
            win_days = 30 if span_days >= 60 else max(1, span_days // 2)
            c_end = max_dt.replace(hour=23, minute=59, second=59, microsecond=999999)
            c_start = c_end - timedelta(days=win_days - 1)
            p_end = c_start - timedelta(seconds=1)
            p_start = p_end - timedelta(days=win_days - 1)
            curr_rev, curr_orders = _compute_period_window_totals(snapshot, c_start, c_end)
            prev_rev, prev_orders = _compute_period_window_totals(snapshot, p_start, p_end)
            if prev_rev and prev_rev > 0:
                rev_change_pct = round((curr_rev - prev_rev) / prev_rev * 100.0, 1)

        total_sales = signals["sales_total"]
        total_orders: int | None = None
        if snapshot.prepared:
            ord_src = snapshot.source_for(BUSINESS_METRIC_FIELDS["orders"])
            if ord_src is not None:
                try:
                    summary = compute_sales_summary(
                        ord_src,
                        date_from=None,
                        date_to=None,
                        product=None,
                    )
                    raw_ord = summary.get("orders")
                    if isinstance(raw_ord, (int, float)):
                        total_orders = int(raw_ord)
                except Exception:
                    total_orders = None
            if total_orders is None:
                total_orders = signals["row_count"] or None

        # --- Collect deterministic proactive items ---
        alerts: list[dict[str, Any]] = []

        # 1. Sales drop or surge
        if rev_change_pct is not None and curr_rev is not None and prev_rev is not None:
            if rev_change_pct <= -10.0:
                alerts.append({
                    "id": "sales-drop-comparable",
                    "category": "risk",
                    "severity": "critical" if rev_change_pct <= -25.0 else "warning",
                    "title_fr": "Baisse des ventes sur la période récente",
                    "title_en": "Recent sales drop detected",
                    "detail_fr": f"Évolution de {rev_change_pct:+.1f} % ({curr_rev:,.2f} {currency} vs {prev_rev:,.2f} {currency} sur la période comparable précédente).".replace(",", " "),
                    "detail_en": f"{rev_change_pct:+.1f}% change ({curr_rev:,.2f} {currency} vs {prev_rev:,.2f} {currency} in the prior comparable period).",
                    "evidence": {"current": curr_rev, "previous": prev_rev, "change_percent": rev_change_pct, "currency": currency},
                    "source_type": source_type,
                    "source_name": source_name,
                    "action_label_fr": "Analyser les ventes →",
                    "action_label_en": "Analyze sales →",
                    "action_route": "/dashboard?mode=history",
                })
            elif rev_change_pct >= 15.0:
                alerts.append({
                    "id": "sales-surge-opportunity",
                    "category": "opportunity",
                    "severity": "positive",
                    "title_fr": "Opportunité commerciale — Hausse de la demande",
                    "title_en": "Commercial opportunity — Rising demand",
                    "detail_fr": f"Les ventes progressent de {rev_change_pct:+.1f} % ({curr_rev:,.2f} {currency} vs {prev_rev:,.2f} {currency} sur la période comparable).".replace(",", " "),
                    "detail_en": f"Sales increased {rev_change_pct:+.1f}% ({curr_rev:,.2f} {currency} vs {prev_rev:,.2f} {currency} in the comparable period).",
                    "evidence": {"current": curr_rev, "previous": prev_rev, "change_percent": rev_change_pct, "currency": currency},
                    "source_type": source_type,
                    "source_name": source_name,
                    "action_label_fr": "Voir le détail →",
                    "action_label_en": "View details →",
                    "action_route": "/enterprise-intelligence",
                })

        # 2. Loss-making products (margin leakage)
        loss_products = signals.get("loss_products") or []
        if loss_products:
            loss_count = int(signals.get("loss_products_count") or len(loss_products))
            loss_total = abs(float(signals.get("loss_total") or 0.0))
            worst = loss_products[0]
            alerts.append({
                "id": "margin-leakage-products",
                "category": "risk",
                "severity": "warning",
                "title_fr": f"{loss_count} produit(s) vendus à perte",
                "title_en": f"{loss_count} loss-making product(s)",
                "detail_fr": (
                    f"Perte cumulée de {loss_total:,.2f} {currency}. Principal impact : « {worst['product'][:48]} » ({worst['profit']:,.2f} {currency})."
                ).replace(",", " "),
                "detail_en": (
                    f"Cumulative loss of {loss_total:,.2f} {currency}. Largest impact: \"{worst['product'][:48]}\" ({worst['profit']:,.2f} {currency})."
                ),
                "evidence": {"loss_products_count": loss_count, "loss_total": round(-loss_total, 2), "worst_product": worst},
                "source_type": source_type,
                "source_name": source_name,
                "action_label_fr": "Inspecter les marges →",
                "action_label_en": "Inspect margins →",
                "action_route": "/enterprise-intelligence",
            })

        # 3. Stockout risk (only if real stock column exists)
        low_stock = signals.get("low_stock_items") or []
        if signals.get("stock_column_found") and low_stock:
            alerts.append({
                "id": "stockout-risk",
                "category": "risk",
                "severity": "warning",
                "title_fr": "Risque de rupture de stock",
                "title_en": "Stockout risk detected",
                "detail_fr": f"{len(low_stock)} article(s) ont un niveau de stock ≤ 5 unités (ex. « {low_stock[0]['product']} » : {int(low_stock[0]['stock'])}).",
                "detail_en": f"{len(low_stock)} item(s) have stock <= 5 units (e.g. \"{low_stock[0]['product']}\": {int(low_stock[0]['stock'])}).",
                "evidence": {"items": low_stock},
                "source_type": source_type,
                "source_name": source_name,
                "action_label_fr": "Vérifier l'inventaire →",
                "action_label_en": "Check inventory →",
                "action_route": "/enterprise-intelligence",
            })

        # 4. Delivery delays (only if real order/ship dates exist)
        if signals.get("delivery_column_found") and signals.get("delivery_total", 0) > 0:
            delayed = int(signals["delayed_deliveries"])
            total_del = int(signals["delivery_total"])
            delay_pct = round(delayed / total_del * 100.0, 1)
            if delay_pct >= 10.0 and delayed > 0:
                alerts.append({
                    "id": "delivery-delay-rate",
                    "category": "risk",
                    "severity": "warning" if delay_pct < 30.0 else "critical",
                    "title_fr": "Délais d'expédition élevés (> 5 jours)",
                    "title_en": "Elevated shipping lead times (> 5 days)",
                    "detail_fr": f"{delayed} commande(s) sur {total_del} ({delay_pct:.1f} %) dépassent 5 jours entre commande et expédition.",
                    "detail_en": f"{delayed} of {total_del} orders ({delay_pct:.1f}%) exceeded 5 days from order to shipment.",
                    "evidence": {"delayed": delayed, "total": total_del, "delay_pct": delay_pct},
                    "source_type": source_type,
                    "source_name": source_name,
                    "action_label_fr": "Voir la logistique →",
                    "action_label_en": "Review fulfillment →",
                    "action_route": "/dashboard?mode=global",
                })

        # 5. Top growth/revenue opportunity
        if signals.get("top_products"):
            top_p = signals["top_products"][0]
            alerts.append({
                "id": "top-product-opportunity",
                "category": "opportunity",
                "severity": "positive",
                "title_fr": "Produit leader identifié",
                "title_en": "Leading product identified",
                "detail_fr": f"« {top_p['product'][:52]} » génère {top_p['sales']:,.2f} {currency} de ventes dans la source active.".replace(",", " "),
                "detail_en": f"\"{top_p['product'][:52]}\" generates {top_p['sales']:,.2f} {currency} in the active source.",
                "evidence": top_p,
                "source_type": source_type,
                "source_name": source_name,
                "action_label_fr": "Explorer les produits →",
                "action_label_en": "Explore products →",
                "action_route": "/enterprise-intelligence",
            })

        # 6. Accounting — Confirmed Cash, AR/AP, Unusual Expenses (STRICT: only when active & permitted)
        cash_available: float | None = None
        cash_currency = currency
        cash_reason_fr = "Module Comptabilité non activé ou aucun compte bancaire rapproché."
        cash_reason_en = "Accounting module inactive or no reconciled bank account connected."
        overdue_ar_count = 0
        overdue_ar_amount = 0.0
        due_ap_count = 0
        due_ap_amount = 0.0

        if can_read_accounting:
            cash_reason_fr = "Aucun relevé bancaire ou encaissement confirmé dans le Grand Livre."
            cash_reason_en = "No bank statement or confirmed settlement posted to the General Ledger."
            confirmed_cash_txs = list(
                self._db.scalars(
                    select(AccountingTransaction).where(
                        AccountingTransaction.company_id == tenant.company_id,
                        AccountingTransaction.is_confirmed.is_(True),
                        AccountingTransaction.entry_kind.in_(("payment_collected", "settlement", "cash_receipt", "bank_transfer")),
                    )
                ).all()
            )
            if confirmed_cash_txs:
                cash_available = round(
                    sum(float(t.amount or 0.0) if t.transaction_type != "expense" else -float(t.amount or 0.0) for t in confirmed_cash_txs),
                    2,
                )
                cash_currency = confirmed_cash_txs[0].currency or currency

            unpaid_invs = list(
                self._db.scalars(
                    select(AccountingInvoice).where(
                        AccountingInvoice.company_id == tenant.company_id,
                        AccountingInvoice.is_confirmed.is_(True),
                        AccountingInvoice.status.in_(("unpaid", "overdue", "partial")),
                    )
                ).all()
            )
            for inv in unpaid_invs:
                rem = max(0.0, float(inv.total_amount or 0.0) - float(inv.paid_amount or 0.0))
                if rem <= 0:
                    continue
                due = inv.due_date
                if due and due.tzinfo is None:
                    due = due.replace(tzinfo=timezone.utc)
                if inv.invoice_type == "receivable":
                    if inv.status == "overdue" or (due and due <= now + timedelta(days=7)):
                        overdue_ar_count += 1
                        overdue_ar_amount += rem
                elif inv.invoice_type == "payable":
                    if inv.status == "overdue" or (due and due <= now + timedelta(days=7)):
                        due_ap_count += 1
                        due_ap_amount += rem

            if overdue_ar_count > 0:
                alerts.append({
                    "id": "accounting-receivables-due",
                    "category": "receivables",
                    "severity": "info",
                    "title_fr": "Paiements à recevoir",
                    "title_en": "Payments due to receive",
                    "detail_fr": f"{overdue_ar_count} facture(s) client(s) échue(s) ou à échéance sous 7 jours ({overdue_ar_amount:,.2f} {currency}).".replace(",", " "),
                    "detail_en": f"{overdue_ar_count} customer invoice(s) overdue or due within 7 days ({overdue_ar_amount:,.2f} {currency}).",
                    "evidence": {"count": overdue_ar_count, "amount": round(overdue_ar_amount, 2), "currency": currency},
                    "source_type": "posted",
                    "source_name": "Grand Livre",
                    "action_label_fr": "Ouvrir Ventes & Reçus →",
                    "action_label_en": "Open Sales & Receipts →",
                    "action_route": "/accounting?tab=sales",
                })
            if due_ap_count > 0:
                alerts.append({
                    "id": "accounting-payables-due",
                    "category": "risk",
                    "severity": "warning",
                    "title_fr": "Factures fournisseurs à régler",
                    "title_en": "Supplier bills coming due",
                    "detail_fr": f"{due_ap_count} facture(s) fournisseur(s) à échéance sous 7 jours ({due_ap_amount:,.2f} {currency}).".replace(",", " "),
                    "detail_en": f"{due_ap_count} supplier bill(s) due within 7 days ({due_ap_amount:,.2f} {currency}).",
                    "evidence": {"count": due_ap_count, "amount": round(due_ap_amount, 2), "currency": currency},
                    "source_type": "posted",
                    "source_name": "Grand Livre",
                    "action_label_fr": "Voir la comptabilité →",
                    "action_label_en": "Open accounting →",
                    "action_route": "/accounting",
                })

            # Unusual expense spike check (trailing 30d vs preceding 30d)
            d30 = now - timedelta(days=30)
            d60 = now - timedelta(days=60)
            exp_recent = float(
                self._db.scalar(
                    select(func.coalesce(func.sum(AccountingTransaction.amount), 0.0)).where(
                        AccountingTransaction.company_id == tenant.company_id,
                        AccountingTransaction.is_confirmed.is_(True),
                        AccountingTransaction.transaction_type == "expense",
                        AccountingTransaction.transaction_date >= d30,
                    )
                ) or 0.0
            )
            exp_prev = float(
                self._db.scalar(
                    select(func.coalesce(func.sum(AccountingTransaction.amount), 0.0)).where(
                        AccountingTransaction.company_id == tenant.company_id,
                        AccountingTransaction.is_confirmed.is_(True),
                        AccountingTransaction.transaction_type == "expense",
                        AccountingTransaction.transaction_date >= d60,
                        AccountingTransaction.transaction_date < d30,
                    )
                ) or 0.0
            )
            if exp_prev > 0 and exp_recent > exp_prev * 1.25:
                exp_delta = round((exp_recent - exp_prev) / exp_prev * 100.0, 1)
                alerts.append({
                    "id": "unusual-expense-spike",
                    "category": "risk",
                    "severity": "warning",
                    "title_fr": "Dépenses inhabituelles détectées",
                    "title_en": "Unusual expense spike detected",
                    "detail_fr": f"Les dépenses confirmées sur 30 jours augmentent de +{exp_delta:.1f} % ({exp_recent:,.2f} vs {exp_prev:,.2f} {currency}).".replace(",", " "),
                    "detail_en": f"Confirmed 30-day expenses rose +{exp_delta:.1f}% ({exp_recent:,.2f} vs {exp_prev:,.2f} {currency}).",
                    "evidence": {"recent_30d": round(exp_recent, 2), "previous_30d": round(exp_prev, 2), "delta_pct": exp_delta},
                    "source_type": "posted",
                    "source_name": "Grand Livre",
                    "action_label_fr": "Auditer les dépenses →",
                    "action_label_en": "Audit expenses →",
                    "action_route": "/accounting?tab=audit",
                })
        elif not accounting_active:
            alerts.append({
                "id": "accounting-module-inactive-hint",
                "category": "action",
                "severity": "info",
                "title_fr": "Module Comptabilité désactivé",
                "title_en": "Accounting module inactive",
                "detail_fr": "Activez Comptabilité pour débloquer le suivi de trésorerie, les factures à payer et les rapprochements bancaires.",
                "detail_en": "Enable Accounting to unlock cash flow tracking, bills due, and bank reconciliations.",
                "evidence": {"module": "accounting", "active": False},
                "source_type": "system",
                "source_name": "AVENQO",
                "action_label_fr": "Gérer les modules →",
                "action_label_en": "Manage modules →",
                "action_route": "/workspace/modules",
            })

        # 7. CRM — Recent cancellations / no-shows (STRICT: only when active & permitted)
        if can_read_crm:
            d14 = now - timedelta(days=14)
            cancelled_count = int(
                self._db.scalar(
                    select(func.count(CRMAppointment.id)).where(
                        CRMAppointment.company_id == tenant.company_id,
                        CRMAppointment.is_deleted.is_(False),
                        CRMAppointment.status.in_(("cancelled", "no_show")),
                        CRMAppointment.start_time >= d14,
                    )
                ) or 0
            )
            if cancelled_count > 0:
                alerts.append({
                    "id": "crm-cancelled-appointments",
                    "category": "risk",
                    "severity": "warning",
                    "title_fr": "Rendez-vous annulés ou manqués",
                    "title_en": "Cancelled or missed appointments",
                    "detail_fr": f"{cancelled_count} rendez-vous annulé(s) ou non présenté(s) sur les 14 derniers jours.",
                    "detail_en": f"{cancelled_count} cancelled or no-show appointment(s) in the last 14 days.",
                    "evidence": {"cancelled_14d": cancelled_count},
                    "source_type": "synced",
                    "source_name": "CRM",
                    "action_label_fr": "Ouvrir l'agenda CRM →",
                    "action_label_en": "Open CRM calendar →",
                    "action_route": "/crm?tab=appointments",
                })

        # Build 4 verifiable headline KPIs
        priority_actions_count = sum(1 for a in alerts if a["category"] in {"risk", "receivables", "action"})
        headline_kpis = [
            {
                "key": "revenue",
                "label_fr": "Chiffre d'affaires (source active)",
                "label_en": "Revenue (active source)",
                "value": total_sales,
                "previous_value": prev_rev,
                "change_percent": rev_change_pct,
                "currency": currency,
                "available": total_sales is not None,
                "unavailable_reason_fr": "Aucune source de ventes sélectionnée." if total_sales is None else None,
                "unavailable_reason_en": "No sales source selected." if total_sales is None else None,
                "source_type": source_type if total_sales is not None else "unavailable",
                "source_name": source_name,
                "period_label": period_label,
                "synced_at": synced_at,
                "formula": "SUM(sales) on active selected source",
            },
            {
                "key": "cash_available",
                "label_fr": "Trésorerie disponible",
                "label_en": "Available cash",
                "value": cash_available,
                "previous_value": None,
                "change_percent": None,
                "currency": cash_currency,
                "available": cash_available is not None,
                "unavailable_reason_fr": cash_reason_fr if cash_available is None else None,
                "unavailable_reason_en": cash_reason_en if cash_available is None else None,
                "source_type": "posted" if cash_available is not None else "unavailable",
                "source_name": "Grand Livre" if cash_available is not None else None,
                "period_label": "Actuel" if cash_available is not None else None,
                "synced_at": synced_at if cash_available is not None else None,
                "formula": "SUM(confirmed cash/bank receipts - disbursements)",
            },
            {
                "key": "orders",
                "label_fr": "Commandes / opérations",
                "label_en": "Orders / operations",
                "value": total_orders,
                "previous_value": prev_orders,
                "change_percent": (
                    round((curr_orders - prev_orders) / prev_orders * 100.0, 1)
                    if curr_orders is not None and prev_orders and prev_orders > 0
                    else None
                ),
                "currency": None,
                "available": total_orders is not None,
                "unavailable_reason_fr": "Aucune source opérationnelle sélectionnée." if total_orders is None else None,
                "unavailable_reason_en": "No operational source selected." if total_orders is None else None,
                "source_type": source_type if total_orders is not None else "unavailable",
                "source_name": source_name,
                "period_label": period_label,
                "synced_at": synced_at,
                "formula": "COUNT(DISTINCT order_id) on active selected source",
            },
            {
                "key": "priority_actions",
                "label_fr": "Actions prioritaires",
                "label_en": "Priority actions",
                "value": priority_actions_count,
                "previous_value": None,
                "change_percent": None,
                "currency": None,
                "available": True,
                "unavailable_reason_fr": None,
                "unavailable_reason_en": None,
                "source_type": "synced",
                "source_name": "Moteur proactif AVENQO",
                "period_label": "Temps réel",
                "synced_at": now.isoformat(),
                "formula": "COUNT(active deterministic risk/receivable/action signals)",
            },
        ]

        # Build the 5 core executive questions adapted by sector & role
        executive_questions = [
            {
                "id": "health",
                "question_fr": (
                    "Comment va ma trésorerie et ma rentabilité ?"
                    if role_key == "accountant"
                    else "Comment va mon entreprise ?"
                ),
                "question_en": (
                    "How are cash flow and profitability?"
                    if role_key == "accountant"
                    else "How is my business doing?"
                ),
                "answer_fr": (
                    f"{total_sales:,.2f} {currency} de ventes sur « {source_name} » ({total_orders or 0} commandes).".replace(",", " ")
                    if total_sales is not None and source_name
                    else "Connectez une source de données ou importez un fichier pour obtenir un diagnostic chiffré."
                ),
                "answer_en": (
                    f"{total_sales:,.2f} {currency} in sales from \"{source_name}\" ({total_orders or 0} orders)."
                    if total_sales is not None and source_name
                    else "Connect a data source or import a file for a quantified diagnostic."
                ),
                "status": "positive" if (total_sales or 0) > 0 and (rev_change_pct is None or rev_change_pct >= 0) else ("attention" if total_sales is not None else "unavailable"),
                "action_route": "/dashboard?mode=history",
            },
            {
                "id": "now",
                "question_fr": "Qu'est-ce qui se passe actuellement ?",
                "question_en": "What is happening right now?",
                "answer_fr": (
                    f"Variation récente des ventes : {rev_change_pct:+.1f} % vs période comparable."
                    if rev_change_pct is not None
                    else f"Source active : {source_name or 'aucune'} ({'donnée importée — instantané' if source_type == 'imported' else 'synchronisation active'})."
                ),
                "answer_en": (
                    f"Recent sales change: {rev_change_pct:+.1f}% vs comparable period."
                    if rev_change_pct is not None
                    else f"Active source: {source_name or 'none'} ({'imported snapshot' if source_type == 'imported' else 'live sync'})."
                ),
                "status": "positive" if (rev_change_pct or 0) > 0 else ("risk" if (rev_change_pct or 0) <= -10 else "attention"),
                "action_route": "/dashboard?mode=live",
            },
            {
                "id": "leakage",
                "question_fr": "Où est-ce que je perds de l'argent ?",
                "question_en": "Where am I losing money?",
                "answer_fr": (
                    f"{len(loss_products)} produit(s) majeurs en perte ({abs(float(signals.get('loss_total') or 0)):,.2f} {currency} cumulés).".replace(",", " ")
                    if loss_products
                    else (
                        f"{due_ap_count} facture(s) fournisseur à payer ({due_ap_amount:,.2f} {currency}).".replace(",", " ")
                        if due_ap_count > 0
                        else "Aucune perte critique détectée dans les colonnes disponibles."
                    )
                ),
                "answer_en": (
                    f"{len(loss_products)} key loss-making product(s) ({abs(float(signals.get('loss_total') or 0)):,.2f} {currency} total)."
                    if loss_products
                    else (
                        f"{due_ap_count} supplier bill(s) due ({due_ap_amount:,.2f} {currency})."
                        if due_ap_count > 0
                        else "No critical leakage detected in available columns."
                    )
                ),
                "status": "risk" if loss_products else ("attention" if due_ap_count > 0 else "positive"),
                "action_route": "/enterprise-intelligence" if loss_products else "/accounting",
            },
            {
                "id": "risks",
                "question_fr": "Quels problèmes risquent de survenir ?",
                "question_en": "What problems might occur?",
                "answer_fr": (
                    f"{priority_actions_count} signal(aux) prioritaire(s) actif(s) nécessitent une vérification."
                    if priority_actions_count > 0
                    else "Aucun risque immédiat détecté dans les données autorisées."
                ),
                "answer_en": (
                    f"{priority_actions_count} active priority signal(s) require attention."
                    if priority_actions_count > 0
                    else "No immediate risk detected in authorized data."
                ),
                "status": "attention" if priority_actions_count > 0 else "positive",
                "action_route": alerts[0]["action_route"] if alerts else "/connections",
            },
            {
                "id": "next_action",
                "question_fr": "Que dois-je faire maintenant ?",
                "question_en": "What should I do now?",
                "answer_fr": alerts[0]["title_fr"] if alerts else "Vérifiez vos connexions temps réel pour suivre l'activité continue.",
                "answer_en": alerts[0]["title_en"] if alerts else "Review your real-time connections to track continuous activity.",
                "status": "attention" if alerts else "positive",
                "action_route": alerts[0]["action_route"] if alerts else "/connections",
            },
        ]

        performance_series = _build_comparable_series(
            snapshot,
            source_name=source_name or "Source active",
            currency=currency,
        )

        return {
            "generated_at_utc": now.isoformat(),
            "ai_credits_consumed": 0,
            "sector_code": sector_code,
            "role_lens": role_key,
            "currency": currency,
            "currency_confirmed": signals["currency_confirmed"],
            "currency_provenance": signals["currency_provenance"],
            "source_context": {
                "source_name": source_name,
                "source_type": source_type,
                "is_realtime": source_type == "synced",
                "period_label": period_label,
                "synced_at": synced_at,
                "row_count": signals["row_count"],
                "note_fr": (
                    "Instantané importé : pas une connexion temps réel."
                    if source_type == "imported" and source_name
                    else ("Connexion synchronisée." if source_type == "synced" else "Aucune source active.")
                ),
                "note_en": (
                    "Imported snapshot: not a live real-time stream."
                    if source_type == "imported" and source_name
                    else ("Synchronized connection." if source_type == "synced" else "No active source.")
                ),
            },
            "data_dimensions": {
                "scope": {"global": True, "label_fr": "Données globales (Portée)", "label_en": "Global data (Scope)"},
                "temporality": {
                    "live": {"label_fr": "Temps réel (Opérationnel)", "label_en": "Real-time (Operational)"},
                    "history": {"label_fr": "Données historiques (Analytique)", "label_en": "Historical data (Analytical)"},
                },
                "module_matrix": MODULE_DIMENSION_MATRIX,
            },
            "headline_kpis": headline_kpis,
            "proactive_items": alerts,
            "executive_questions": executive_questions,
            "performance_series": performance_series,
            "top_region": signals.get("top_region"),
            "accounting_module_active": accounting_active,
            "crm_module_active": crm_active,
        }

    async def synthesize_briefing(
        self,
        tenant: TenantContext,
        user: User,
        *,
        locale: str = "fr",
        gateway: Any = None,
        usage_service: Any = None,
    ) -> dict[str, Any]:
        """Opt-in executive synthesis via AvenqoAIGateway with strict credit reservation/settlement."""
        briefing = self.build_briefing(tenant, user)
        company = self._db.get(Company, tenant.company_id)
        plan_code = getattr(company, "subscription_plan", "base") if company else "base"

        if gateway is None:
            from backend.app.ai.llm.factory import LLMProviderFactory
            from backend.app.config.settings import get_settings

            cfg = get_settings()
            gateway = LLMProviderFactory.create_gateway(cfg)

        request_id = f"proactive-synth:{uuid4()}"
        estimated_credits = 8
        reserved = False
        if usage_service is not None:
            usage_service.reserve_credits(
                tenant.company_id,
                plan_code,
                request_id,
                estimated_credits,
            )
            reserved = True

        lang_name = "French" if str(locale or "fr").lower().startswith("fr") else "English"
        sys_instruction = (
            f"You are AVENQO Proactive Executive Advisor. Write a concise, strictly evidence-grounded "
            f"briefing in {lang_name}. NEVER invent numbers, customers, or forecasts not present in the JSON. "
            "Respond as STRICT JSON: {\"summary\": str (2-3 sentences), \"priorities\": list[str] (3 concrete actions)}."
        )
        safe_facts = {
            "sector_code": briefing["sector_code"],
            "role_lens": briefing["role_lens"],
            "source_name": briefing["source_context"]["source_name"],
            "source_type": briefing["source_context"]["source_type"],
            "currency": briefing["currency"],
            "kpis": [
                {"key": k["key"], "value": k["value"], "change_percent": k["change_percent"], "available": k["available"]}
                for k in briefing["headline_kpis"]
            ],
            "alerts": [
                {"category": a["category"], "title": a["title_fr"] if lang_name == "French" else a["title_en"], "detail": a["detail_fr"] if lang_name == "French" else a["detail_en"]}
                for a in briefing["proactive_items"][:6]
            ],
        }
        try:
            gen = await gateway.generate(
                system_instruction=sys_instruction,
                prompt=json.dumps(safe_facts, ensure_ascii=False),
            )
            attempts = tuple(getattr(gen, "attempts", ()) or ())
            raw = str(getattr(gen, "content", "") or getattr(gen, "text", "") or "").strip()
            if raw.startswith("```"):
                raw = raw.strip("`")
                if raw.lower().startswith("json"):
                    raw = raw[4:].strip()
            parsed: dict[str, Any] = {}
            try:
                s = raw.find("{")
                e = raw.rfind("}")
                if s != -1 and e > s:
                    parsed = json.loads(raw[s : e + 1])
            except ValueError:
                parsed = {"summary": raw[:600], "priorities": []}

            credits_charged = 0
            if reserved and usage_service is not None:
                res = usage_service.settle_reservation(
                    tenant.company_id,
                    plan_code,
                    request_id,
                    tokens=int((getattr(gen, "token_usage", {}) or {}).get("total_tokens", 0) or 0),
                    attempts=attempts,
                    count_request=True,
                )
                credits_charged = int(getattr(res, "actual_credits", 0) or 0)

            return {
                "summary": str(parsed.get("summary") or raw[:600]).strip(),
                "priorities": [str(x).strip() for x in (parsed.get("priorities") or []) if str(x).strip()][:5],
                "provider": getattr(gen, "provider", None),
                "model": getattr(gen, "model", None),
                "ai_credits_consumed": credits_charged,
                "request_id": request_id,
                "grounded_on_source": briefing["source_context"]["source_name"],
            }
        except Exception:
            if reserved and usage_service is not None:
                try:
                    usage_service.release_reservation(
                        tenant.company_id,
                        request_id,
                        reason="proactive_synthesis_failed",
                    )
                except Exception:
                    logger.warning("Failed releasing proactive synthesis credit reservation %s", request_id)
            raise
