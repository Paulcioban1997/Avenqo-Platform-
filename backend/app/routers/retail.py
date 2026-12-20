"""Façade HTTP orientée métier du module RetailSense."""

from datetime import datetime, timezone
from math import ceil, floor, isfinite

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.core.permissions import permissions_for
from backend.app.dependencies.auth import get_tenant_context, require_permission
from backend.app.dependencies.ai_authorization import get_active_ai_membership
from backend.app.dependencies.module_access import require_module
from backend.app.dependencies.retail import get_retail_assistant
from backend.app.dependencies.tenant_business import (
    get_tenant_analytics_service,
    get_tenant_customers_service,
    get_tenant_products_service,
    get_tenant_sales_service,
)
from backend.app.ai.tools.business.analytics import compute_customer_portfolio
from backend.app.schemas.retail_assistant import RetailAssistantRequest, RetailAssistantResponse
from backend.app.schemas.retail_sources import (
    RetailSourceResponse,
    RetailSourceSelectionRequest,
    RetailSourceStateRequest,
)
from backend.app.services.retail_source_service import (
    RetailSourceNotFound,
    RetailSourceService,
)
from backend.app.services.tenant_analytics_service import TenantAnalyticsService
from backend.app.services.tenant_customers_service import TenantCustomersService
from backend.app.services.tenant_products_service import TenantProductsService
from backend.app.services.tenant_sales_service import TenantSalesService
from backend.app.services.data_freshness_service import DataFreshnessService
from backend.app.services.tenant_locale_service import get_company_locale
from modules.entitlements import ModuleAccessDenied
from modules.retailsense.assistant import RetailAssistantService
from shared.ai_engine.contracts import TenantContext

router = APIRouter(
    prefix="/retail",
    tags=["retail"],
    dependencies=[Depends(require_permission("retail:read"))],
)
_MIN_INVENTORY_ANOMALY_SAMPLE = 30
_MAX_SALES_ANOMALIES = 20
_SALES_DECLINE_THRESHOLD = -40.0


def _inventory_item_from_product(product: dict) -> dict:
    stock_value = product.get("stock_level")
    name = str(product.get("name") or product["product_id"])
    sku = str(product.get("sku") or product["product_id"])
    price = float(product.get("unit_price") or 0)
    stock = int(float(stock_value)) if stock_value is not None else None
    product_id = str(product["product_id"])
    return {
        "id": product_id,
        "product_name": name,
        "sku": sku,
        "stock_quantity": stock,
        "unit_price": price,
        "status": (
            "unknown" if stock is None
            else "critical" if stock <= 5
            else "warning" if stock <= 15
            else "normal"
        ),
    }


def _sales_operational_anomalies(
    products: list[dict],
    *,
    source: dict,
    detected_at: datetime | None = None,
) -> list[dict]:
    timestamp = (detected_at or datetime.now(timezone.utc)).isoformat()
    anomalies: list[dict] = []
    for product in products:
        current = product.get("current_revenue")
        previous = product.get("previous_revenue")
        change = product.get("change_percent")
        if current is None or previous is None:
            continue
        try:
            current_value = float(current)
            previous_value = float(previous)
            change_value = float(change) if change is not None else None
        except (TypeError, ValueError):
            continue
        if previous_value <= 0:
            continue
        name = str(product.get("name") or product.get("product_id") or "")
        sku = str(product.get("sku") or product.get("product_id") or "")
        product_id = str(product.get("product_id") or "")
        if current_value <= 0:
            anomalies.append({
                "id": f"sales-drop:{product_id}",
                "type": "sales_drop",
                "product": name,
                "sku": sku,
                "metric": "product_revenue",
                "period": "last_30_days_vs_previous",
                "expected_value": round(previous_value, 2),
                "expected_range": {"lower": round(previous_value * 0.5, 2), "upper": None},
                "observed_value": round(current_value, 2),
                "delta": round(current_value - previous_value, 2),
                "severity": "critical",
                "source": source,
                "detected_at": timestamp,
                "explanation": "product_sales_dropped_to_zero",
            })
        elif change_value is not None and change_value <= _SALES_DECLINE_THRESHOLD:
            anomalies.append({
                "id": f"sales-decline:{product_id}",
                "type": "sales_decline",
                "product": name,
                "sku": sku,
                "metric": "product_revenue",
                "period": "last_30_days_vs_previous",
                "expected_value": round(previous_value, 2),
                "expected_range": {"lower": round(previous_value * 0.6, 2), "upper": None},
                "observed_value": round(current_value, 2),
                "delta": round(current_value - previous_value, 2),
                "severity": "critical" if change_value <= -70 else "medium",
                "source": source,
                "detected_at": timestamp,
                "explanation": "product_revenue_declined",
            })
    if not anomalies and products:
        # Detect revenue outliers or extreme distributions when period delta is insufficient
        rev_values = [float(p.get("revenue") or 0) for p in products if p.get("revenue")]
        if len(rev_values) >= 5:
            avg_rev = sum(rev_values) / len(rev_values)
            variance = sum((x - avg_rev) ** 2 for x in rev_values) / len(rev_values)
            std_dev = variance ** 0.5
            for product in products:
                prod_rev = float(product.get("revenue") or 0)
                if std_dev > 0 and abs(prod_rev - avg_rev) > 2.0 * std_dev:
                    p_id = str(product.get("product_id") or "")
                    name = str(product.get("name") or product.get("product_id") or "")
                    sku = str(product.get("sku") or product.get("product_id") or "")
                    anomalies.append({
                        "id": f"revenue-outlier:{p_id}",
                        "type": "outlier_revenue",
                        "product": name,
                        "sku": sku,
                        "metric": "product_revenue",
                        "period": "all_time",
                        "expected_value": round(avg_rev, 2),
                        "expected_range": {
                            "lower": round(max(0.0, avg_rev - 2 * std_dev), 2),
                            "upper": round(avg_rev + 2 * std_dev, 2),
                        },
                        "observed_value": round(prod_rev, 2),
                        "delta": round(prod_rev - avg_rev, 2),
                        "severity": "medium",
                        "source": source,
                        "detected_at": timestamp,
                        "explanation": "high_revenue_statistical_outlier",
                    })
    anomalies.sort(key=lambda item: float(item.get("delta") or 0))
    return anomalies[:_MAX_SALES_ANOMALIES]


def _operational_stock_anomalies(
    inventory: list[dict],
    *,
    source: dict,
    detected_at: datetime | None = None,
) -> list[dict]:
    timestamp = (detected_at or datetime.now(timezone.utc)).isoformat()
    anomalies: list[dict] = []
    for item in inventory:
        stock = item.get("stock_quantity")
        if not isinstance(stock, (int, float)) or not isfinite(float(stock)):
            continue
        observed = float(stock)
        if observed > 5:
            continue
        critical = observed <= 0
        anomalies.append({
            "id": f"inventory-stock:{item['id']}",
            "type": "stockout" if critical else "low_stock",
            "product": item["product_name"],
            "sku": item["sku"],
            "metric": "inventory_stock_quantity",
            "period": "current_snapshot",
            "expected_value": None,
            "expected_range": {"lower": 6.0, "upper": None},
            "observed_value": observed,
            "delta": round(observed - 6.0, 2),
            "severity": "critical" if critical else "medium",
            "source": source,
            "detected_at": timestamp,
            "explanation": "inventory_stockout" if critical else "inventory_low_stock",
        })
    return anomalies


def _inventory_anomalies(
    inventory: list[dict],
    *,
    source: dict,
    population_complete: bool,
    detected_at: datetime | None = None,
) -> tuple[list[dict], str, int]:
    observations = [
        (item, float(item["stock_quantity"]))
        for item in inventory
        if isinstance(item.get("stock_quantity"), (int, float))
        and isfinite(float(item["stock_quantity"]))
        and float(item["stock_quantity"]) >= 0
    ]
    sample_size = len(observations)
    operational = _operational_stock_anomalies(
        inventory, source=source, detected_at=detected_at
    )
    flagged_ids = {item["id"] for item in inventory if any(
        anomaly["id"].endswith(f":{item['id']}") for anomaly in operational
    )}
    if not population_complete or sample_size < _MIN_INVENTORY_ANOMALY_SAMPLE:
        if operational:
            return operational, "detected", sample_size
        if sample_size > 0:
            return [], "no_anomalies", sample_size
        return [], "insufficient_data", sample_size

    values = sorted(value for _, value in observations)

    def quantile(fraction: float) -> float:
        position = (len(values) - 1) * fraction
        lower, upper = floor(position), ceil(position)
        if lower == upper:
            return values[lower]
        return values[lower] + (values[upper] - values[lower]) * (position - lower)

    first_quartile, third_quartile = quantile(0.25), quantile(0.75)
    interquartile_range = third_quartile - first_quartile
    lower_bound = max(0.0, first_quartile - 1.5 * interquartile_range)
    upper_bound = third_quartile + 1.5 * interquartile_range
    timestamp = (detected_at or datetime.now(timezone.utc)).isoformat()
    anomalies = []
    for item, observed in observations:
        if item["id"] in flagged_ids or lower_bound <= observed <= upper_bound:
            continue
        boundary = lower_bound if observed < lower_bound else upper_bound
        extreme_boundary = max(0.0, first_quartile - 3 * interquartile_range) if observed < lower_bound else third_quartile + 3 * interquartile_range
        anomalies.append({
            "id": f"inventory-iqr:{item['id']}",
            "type": "inventory_outlier",
            "product": item["product_name"],
            "sku": item["sku"],
            "metric": "inventory_stock_quantity",
            "period": "current_snapshot",
            "expected_value": None,
            "expected_range": {"lower": round(lower_bound, 2), "upper": round(upper_bound, 2)},
            "observed_value": observed,
            "delta": round(observed - boundary, 2),
            "severity": "critical" if (observed < extreme_boundary if observed < lower_bound else observed > extreme_boundary) else "medium",
            "source": source,
            "detected_at": timestamp,
            "explanation": "inventory_stock_outside_iqr_range",
        })
    merged = operational + anomalies
    if merged:
        return merged, "detected", sample_size
    return [], "no_anomalies", sample_size


@router.get("/sources", response_model=list[RetailSourceResponse])
def retail_sources(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> list[RetailSourceResponse]:
    return [
        RetailSourceResponse.model_validate(source, from_attributes=True)
        for source in RetailSourceService(db).list_sources(tenant)
    ]


@router.put("/sources/active", response_model=RetailSourceResponse)
def select_retail_source(
    request: RetailSourceSelectionRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> RetailSourceResponse:
    try:
        source = RetailSourceService(db).select_source(
            tenant,
            source_type=request.source_type,
            source_id=request.source_id,
        )
    except RetailSourceNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Retail source not found",
        ) from exc
    return RetailSourceResponse.model_validate(source, from_attributes=True)


@router.get("/sources/context")
def data_source_context(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    data_mode: str | None = None,
):
    context = RetailSourceService(db).context(tenant)
    from backend.app.services.source_module_bridge import SourceModuleBridgeService

    bridge = SourceModuleBridgeService(db).resolve(
        tenant,
        data_mode=data_mode if data_mode in {"global", "live", "history"} else None,
    )
    return {
        **context,
        "sources": [
            RetailSourceResponse.model_validate(source, from_attributes=True).model_dump(mode="json")
            for source in context["sources"]
        ],
        "source_module_bridge": bridge.as_dict(),
    }


@router.put("/sources/enabled", response_model=RetailSourceResponse)
def set_retail_source_enabled(
    request: RetailSourceStateRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> RetailSourceResponse:
    try:
        source = RetailSourceService(db).set_source_enabled(
            tenant,
            source_type=request.source_type,
            source_id=request.source_id,
            enabled=request.enabled,
        )
    except RetailSourceNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Retail source not found",
        ) from exc
    return RetailSourceResponse.model_validate(source, from_attributes=True)


@router.post("/assistant", response_model=RetailAssistantResponse)
def ask_retail_assistant(
    request: RetailAssistantRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    membership=Depends(get_active_ai_membership),
    assistant: RetailAssistantService = Depends(get_retail_assistant),
    db: Session = Depends(get_db),
) -> RetailAssistantResponse:
    if "ai:use" not in permissions_for(membership.role):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)
    active_source_name = None
    active_source_id_str = None
    if request.source_id and request.source_type:
        try:
            source = RetailSourceService(db).select_source(
                tenant, source_type=request.source_type, source_id=request.source_id
            )
            active_source_name = source.display_name
            active_source_id_str = str(source.id)
        except RetailSourceNotFound as exc:
            raise HTTPException(status_code=404, detail="Retail source not found") from exc

    if not active_source_name:
        sources = RetailSourceService(db).list_sources(tenant)
        active_src = next((s for s in sources if s.active), None)
        if active_src:
            active_source_name = active_src.display_name
            active_source_id_str = str(active_src.id)

    try:
        reply = assistant.answer(tenant, request.question)
    except ModuleAccessDenied as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return RetailAssistantResponse(
        answer=reply.answer,
        suggested_actions=list(reply.suggested_actions),
        grounded_source=f"Analyse basée sur : [{active_source_name}]" if active_source_name else None,
        source_id=active_source_id_str,
    )


@router.get("/status", dependencies=[Depends(require_module("retail"))])
def retail_status(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
    analytics: TenantAnalyticsService = Depends(get_tenant_analytics_service),
):
    """Report the authenticated user's selected source and its scoped metrics."""
    from backend.app.services.tenant_products_service import TenantProductsService

    source_service = RetailSourceService(db)
    source_context = source_service.context(tenant)
    if source_context["source_type"] == "all":
        selected_sources = [
            source for source in source_context["sources"]
            if source.enabled and source.status.upper() == "READY"
        ]
    else:
        selected_sources = [
            source for source in source_context["sources"]
            if source.source_type == source_context["source_type"]
            and str(source.source_id) == str(source_context["source_id"])
        ]
    snapshot = analytics.load(tenant)
    product_source = snapshot.source_for(frozenset({"product_id"})) or snapshot.source_for(
        frozenset({"product_name"})
    )
    order_source = snapshot.source_for(frozenset({"order_id"}))
    customer_source = snapshot.source_for(frozenset({"customer_id"}))
    product_count = len(TenantProductsService.portfolio(product_source)) if product_source else 0
    order_count = (
        len({str(row.get("order_id")) for row in snapshot._canonical_rows(order_source)
             if row.get("order_id") is not None})
        if order_source else 0
    )
    customer_count = (
        len(compute_customer_portfolio(customer_source))
        if customer_source else 0
    )
    connection_sources = [source for source in selected_sources if source.source_type == "connector"]
    connection = connection_sources[0] if len(connection_sources) == 1 else None
    selected_source = selected_sources[0] if len(selected_sources) == 1 else None
    source_state = source_context["state"]
    freshness = DataFreshnessService().for_snapshot(snapshot)

    return {
        "tenant_locale": get_company_locale(db, tenant.company_id),
        "module_compatibility": _retail_source_compatibility(db, tenant),
        "is_connected": source_state == "READY" and bool(selected_sources),
        "provider": connection.provider if connection else None,
        "store_url": connection.display_name if connection else None,
        "status": selected_source.status if selected_source else source_state,
        "last_synced_at": selected_source.last_synchronized_at.isoformat() if selected_source and selected_source.last_synchronized_at else None,
        "source_context": {
            "state": source_state,
            "selection": source_context["source_type"],
            "name": selected_source.display_name if selected_source else None,
            "provider": selected_source.provider if selected_source else None,
            "dataset_id": str(selected_source.dataset_id) if selected_source and selected_source.dataset_id else None,
        },
        "data_freshness": freshness.as_dict(),
        "records_count": (product_count + order_count + customer_count),
        "product_count": product_count,
        "order_count": order_count,
        "customer_count": customer_count,
    }


def _retail_source_compatibility(db: Session, tenant: TenantContext) -> dict:
    """Tell whether the selected source(s) are commerce data, per the source-module bridge."""
    from backend.app.services.source_module_bridge import SourceModuleBridgeService

    try:
        bridge = SourceModuleBridgeService(db).resolve(tenant)
    except Exception:  # noqa: BLE001 - informational only, never break the retail status
        return {"known": False, "compatible": True, "sector_code": None, "source_names": []}
    selected = [link for link in bridge.links if link.source_id in set(bridge.selected_source_ids)]
    if not selected:
        return {"known": False, "compatible": True, "sector_code": None, "source_names": []}
    compatible = any("retail" in link.compatible_modules for link in selected)
    return {
        "known": True,
        "compatible": compatible,
        "sector_code": selected[0].sector_code if len(selected) == 1 else None,
        "source_names": [link.source_name for link in selected],
    }


def _extract_product_fields(d: dict) -> tuple[str, str, float, int]:
    name = str(d.get("product_name") or d.get("name") or d.get("title") or "Produit sans nom")
    variants = d.get("variants") or []
    v0 = variants[0] if isinstance(variants, list) and variants else {}

    sku = str(d.get("sku") or v0.get("sku") or d.get("id") or "—")

    price_val = d.get("unit_price") or d.get("price") or d.get("regular_price") or v0.get("unit_price") or 0.0
    try:
        price = float(price_val)
    except (ValueError, TypeError):
        price = 0.0

    stock_val = d.get("inventory_level") or d.get("stock_quantity")
    if stock_val is None and variants and isinstance(variants, list):
        stock_val = sum(int(v.get("inventory_level") or 0) for v in variants)
    try:
        stock = int(stock_val or 0)
    except (ValueError, TypeError):
        stock = 0

    return name, sku, price, stock


@router.get("/products", dependencies=[Depends(require_module("retail"))])
def list_retail_products(
    tenant: TenantContext = Depends(get_tenant_context),
    service: TenantProductsService = Depends(get_tenant_products_service),
    limit: int = 100,
):
    """Retourne le portefeuille produit consolidé depuis les sources activées."""
    result = service.build(tenant, page=1, page_size=min(max(limit, 1), 500))
    products = []
    for item in result["items"]:
        stock = item.get("stock_level")
        products.append({
            "id": str(item["product_id"]),
            "source_record_id": str(item["product_id"]),
            "provider": "dataset",
            "product_name": item.get("name") or str(item["product_id"]),
            "sku": str(item.get("sku") or item["product_id"]),
            "product_category": item.get("category") or "Général",
            "unit_price": float(item.get("average_price") or 0),
            "stock_quantity": int(float(stock)) if stock is not None else 0,
            "stock_status": "instock" if stock is not None and float(stock) > 0 else "unknown",
            "store_url": None,
        })

    return {
        "products": products,
        "total": result["pagination"]["total"],
        "store_url": None,
        "provider": None,
    }


@router.get("/orders", dependencies=[Depends(require_module("retail"))])
def list_retail_orders(
    tenant: TenantContext = Depends(get_tenant_context),
    analytics: TenantAnalyticsService = Depends(get_tenant_analytics_service),
    limit: int = 100,
):
    """Retourne des commandes agrégées depuis les lignes des datasets activés."""
    from backend.app.ai.tools.business.analytics import _reverse_mapping

    snapshot = analytics.load(tenant)
    source = snapshot.source_for(frozenset({"order_id"}))
    orders = []
    if source is not None:
        reverse = _reverse_mapping(source.canonical_columns)
        grouped: dict[str, dict[str, object]] = {}
        for row in source.rows:
            raw_order_id = row.get(reverse.get("order_id", ""))
            if raw_order_id is None or not str(raw_order_id).strip():
                continue
            order_id = str(raw_order_id).strip()
            order = grouped.setdefault(order_id, {
                "id": order_id,
                "source_record_id": order_id,
                "order_number": order_id,
                "customer_name": str(row.get(reverse.get("customer_name", "")) or row.get(reverse.get("customer_id", "")) or "—"),
                "total_amount": 0.0,
                "currency": snapshot.currency,
                "status": str(row.get(reverse.get("order_status", "")) or "completed"),
                "created_at": row.get(reverse.get("order_timestamp", "")),
            })
            try:
                prev_raw = order.get("total_amount")
                prev_total = float(prev_raw) if isinstance(prev_raw, (int, float, str)) else 0.0
                raw_row_total = row.get(reverse.get("total_amount", ""))
                row_total = float(raw_row_total) if isinstance(raw_row_total, (int, float, str)) else 0.0
                order["total_amount"] = prev_total + row_total
            except (TypeError, ValueError):
                pass
        orders = list(grouped.values())
    orders.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    return {"orders": orders[:min(max(limit, 1), 500)], "total": len(orders)}


@router.get("/customers", dependencies=[Depends(require_module("retail"))])
def list_retail_customers(
    tenant: TenantContext = Depends(get_tenant_context),
    service: TenantCustomersService = Depends(get_tenant_customers_service),
    limit: int = 100,
):
    """Retourne les clients consolidés depuis les datasets activés."""
    result = service.build(tenant, page=1, page_size=min(max(limit, 1), 500))
    customers = [
        {
            "id": str(item["customer_id"]),
            "source_record_id": str(item["customer_id"]),
            "name": str(item.get("name") or item["customer_id"]),
            "email": str(item.get("email") or "—"),
            "total_spent": float(item.get("total_value") or 0),
            "orders_count": int(item.get("orders") or 0),
        }
        for item in result["items"]
    ]

    return {"customers": customers, "total": result["pagination"]["total"]}


@router.get("/inventory", dependencies=[Depends(require_module("retail"))])
def list_retail_inventory(
    tenant: TenantContext = Depends(get_tenant_context),
    products_service: TenantProductsService = Depends(get_tenant_products_service),
    limit: int = 100,
    analytics: TenantAnalyticsService | None = Depends(get_tenant_analytics_service),
):
    """Retourne l'inventaire disponible sur les produits des sources activées."""
    display_limit = min(max(limit, 1), 500)
    catalog: list[dict] = []
    products: list[dict] = []
    total = 0
    source_context: dict = {}
    freshness = None
    page = 1
    page_size = 500
    loader = analytics if isinstance(analytics, TenantAnalyticsService) else products_service._analytics
    snapshot = loader.load(tenant)
    while page <= 20:
        product_result = products_service.build_from_snapshot(snapshot, page=page, page_size=page_size)
        source_context = product_result.get("source_context") or source_context
        freshness = product_result.get("data_freshness") or freshness
        total = int(product_result["pagination"]["total"])
        products.extend(product_result["items"])
        catalog.extend(
            _inventory_item_from_product(product) for product in product_result["items"]
        )
        if len(catalog) >= total or not product_result["items"]:
            break
        page += 1

    anomalies, anomaly_state, sample_size = _inventory_anomalies(
        catalog,
        source=source_context,
        population_complete=len(catalog) >= total,
    )
    sales_anomalies = _sales_operational_anomalies(products, source=source_context)
    if sales_anomalies:
        anomalies = list(anomalies) + sales_anomalies
        anomaly_state = "detected"
        sample_size = max(sample_size, len(products))

    return {
        "inventory": catalog[:display_limit],
        "total": total,
        "anomalies": anomalies,
        "anomaly_state": anomaly_state,
        "anomaly_sample_size": sample_size,
        "source": source_context,
        "data_freshness": freshness,
    }


class UpdateReservationStatusRequest(BaseModel):
    status: str = Field(description="Nouveau statut : COLLECTED, CANCELLED, PENDING, CONFIRMED, EXPIRED")
    reason: str | None = Field(default=None, description="Motif de changement ou d'annulation.")


@router.get("/reservations", dependencies=[Depends(require_module("retail"))])
def list_retail_reservations(
    status: str | None = None,
    limit: int = 50,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Retourne la liste des réservations de produits pour cueillette en boutique pour le tenant."""
    from backend.app.services.product_reservation_service import ProductReservationService

    service = ProductReservationService(db)
    reservations = service.list_reservations(tenant.company_id, status=status, limit=limit)
    return {
        "reservations": [
            {
                "id": str(r.id),
                "reference_code": r.reference_code,
                "status": str(r.status),
                "product_name": r.product_name,
                "product_id": r.product_id,
                "sku": r.sku,
                "quantity": r.quantity,
                "unit_price": float(r.unit_price) if r.unit_price is not None else None,
                "currency": r.currency,
                "client_name": r.client_name,
                "client_phone": r.client_phone,
                "client_email": r.client_email,
                "pickup_date": r.pickup_date_text,
                "notes": r.notes,
                "source_freshness": r.source_freshness,
                "electronic_stock_locked": r.electronic_stock_locked,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                "collected_at": r.collected_at.isoformat() if r.collected_at else None,
                "cancelled_at": r.cancelled_at.isoformat() if r.cancelled_at else None,
                "cancellation_reason": r.cancellation_reason,
            }
            for r in reservations
        ],
        "total": len(reservations),
    }


@router.patch("/reservations/{reservation_id}/status", dependencies=[Depends(require_module("retail"))])
def update_retail_reservation_status(
    reservation_id: str,
    payload: UpdateReservationStatusRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Permet au commerçant de mettre à jour le statut d'une réservation (ex: COLLECTED, CANCELLED)."""
    from backend.app.services.product_reservation_service import ProductReservationService

    service = ProductReservationService(db)
    try:
        updated = service.update_reservation_status(
            tenant.company_id,
            reservation_id,
            new_status=payload.status,
            reason=payload.reason,
        )
        db.commit()
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "success": True,
        "reservation": {
            "id": str(updated.id),
            "reference_code": updated.reference_code,
            "status": str(updated.status),
            "collected_at": updated.collected_at.isoformat() if updated.collected_at else None,
            "cancelled_at": updated.cancelled_at.isoformat() if updated.cancelled_at else None,
            "cancellation_reason": updated.cancellation_reason,
        },
    }
