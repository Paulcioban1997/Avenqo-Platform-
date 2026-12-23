"""AVENQO Dashboard Dynamic 21-KPI Engine (Sections 7, 8, 9 + Dynamic KPI Visibility).

Enforces:
1. Strict separation of `repeat_purchase_rate` (Taux de réachat),
   `lead_conversion_rate` (Taux de conversion commerciale CRM), and
   `ecommerce_conversion_rate` (Taux de conversion e-commerce sessions).
2. Zero "À calculer", "Non disponible", "N/A", "Données insuffisantes", or
   artificial zero cards on the main Dashboard grid (`visible = calculable and enabled_by_user`).
3. Genuine mathematical zeros (e.g. `0` commandes in last 30 days on a covered source,
   or `0` produits déficitaires when Profit column exists) remain valid and visible.
4. Full formula, provenance, period, and currency metadata for every card.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.accounting import AccountingTenantPolicy
from backend.app.models.crm import CRMLead
from backend.app.services.company_sector_dashboard import company_wide_kpis_allowed
from backend.app.services.dynamic_kpi_engine import (
    DetectedFinancialDatasetAnalysis,
    DynamicKPICard,
    KPIPreferencesService,
    SemanticDatasetFinancialAnalyzer,
    apply_kpi_preferences,
    parse_decimal_amount,
    quantize_money,
    quantize_pct,
)
from backend.app.services.tenant_analytics_service import TenantAnalyticsSnapshot
from shared.ai_engine.contracts import TenantContext


def build_dashboard_dynamic_kpis(
    *,
    session: Session | None,
    tenant: TenantContext,
    snapshot: TenantAnalyticsSnapshot,
    legacy_kpis: list[dict[str, Any]],
    conversion_payload: dict[str, Any],
    priorities: list[dict[str, Any]],
    period_bounds: dict[str, datetime | None],
    period_key: str | None,
) -> dict[str, Any]:
    company_currency = snapshot.currency
    p_start = None if period_key == "all" else period_bounds.get("start")
    p_end = None if period_key == "all" else period_bounds.get("end")

    prefs: dict[str, Any] = {
        "module": "dashboard",
        "preset": "default",
        "enabled_keys": [],
        "disabled_keys": [],
        "order": [],
    }
    if session is not None:
        try:
            prefs = KPIPreferencesService(session).get_preferences(
                tenant.company_id, tenant.user_id, "dashboard"
            )
        except Exception:
            pass

    # Analyze prepared datasets semantically for extended columns (Profit, Cost, Returns, Inventory, Budget, Sessions)
    analyses: list[DetectedFinancialDatasetAnalysis] = []
    for prep in snapshot.prepared:
        ds_obj = next((d for d in snapshot.datasets if d.id == prep.dataset_id), None)
        ds_name = ds_obj.name if ds_obj is not None else (snapshot.active_source_name or "Source active")
        cols = list(prep.rows[0].keys()) if prep.rows else list(prep.canonical_columns.keys())
        analyses.append(
            SemanticDatasetFinancialAnalyzer.analyze_rows(
                dataset_id=str(prep.dataset_id),
                dataset_name=ds_name,
                source_format=getattr(ds_obj, "type", "csv") or "csv",
                columns=cols,
                rows=list(prep.rows),
                company_default_currency=company_currency,
                existing_canonical=prep.canonical_columns,
                period_start=p_start,
                period_end=p_end,
            )
        )

    primary = analyses[0] if analyses else None
    src_name = snapshot.active_source_name or (primary.dataset_name if primary else "Source sélectionnée")
    currency = primary.currency if (primary and primary.currency_confirmed) else company_currency
    currency_confirmed = primary.currency_confirmed if primary else True
    currency_prov = primary.currency_provenance if primary else "company_default"

    legacy_map = {item["key"]: item for item in legacy_kpis}
    rev_kpi = legacy_map.get("revenue", {})
    ord_kpi = legacy_map.get("orders", {})
    cust_kpi = legacy_map.get("customers", {})
    aov_kpi = legacy_map.get("average_order_value", {})

    rev_val = rev_kpi.get("value") if rev_kpi.get("available") else None
    ord_val = ord_kpi.get("value") if ord_kpi.get("available") else None
    cust_val = cust_kpi.get("value") if cust_kpi.get("available") else None
    aov_val = (
        aov_kpi.get("value")
        if (aov_kpi.get("available") and ord_val is not None and int(ord_val) > 0)
        else None
    )

    # Revenue growth: use comparison change_percent if available, or latest-vs-previous month in `all`
    rev_growth_val: float | None = rev_kpi.get("change_percent")
    if rev_growth_val is None and primary and len(primary.monthly_series) >= 2:
        m_last = primary.monthly_series[-1].get("sales")
        m_prev = primary.monthly_series[-2].get("sales")
        if m_last is not None and m_prev is not None and m_prev > 0:
            rev_growth_val = quantize_pct(((Decimal(str(m_last)) - Decimal(str(m_prev))) / Decimal(str(m_prev))) * Decimal("100"))

    # Profit & Margin (strictly when Profit column exists in selected source!)
    profit_val: float | None = None
    margin_val: float | None = None
    if primary and primary.profit_total is not None:
        profit_val = quantize_money(primary.profit_total)
        if rev_val is not None and float(rev_val) > 0:
            margin_val = quantize_pct((primary.profit_total / Decimal(str(rev_val))) * Decimal("100"))

    # Distinct Conversion Metrics (NEVER conflated!)
    repeat_rate_val: float | None = None
    if conversion_payload.get("available") and conversion_payload.get("type") == "repeat_customers" and cust_val and int(cust_val) > 0:
        repeat_rate_val = float(conversion_payload["value"])
    elif primary and primary.repeat_customers_count is not None and primary.distinct_customers and primary.distinct_customers > 0:
        repeat_rate_val = quantize_pct((Decimal(primary.repeat_customers_count) / Decimal(primary.distinct_customers)) * Decimal("100"))

    ecom_conv_val: float | None = None
    if conversion_payload.get("available") and conversion_payload.get("type") == "sessions":
        ecom_conv_val = float(conversion_payload["value"])
    elif primary and primary.sessions_total and primary.sessions_total > 0:
        conv_num = primary.converted_sessions_total if primary.converted_sessions_total is not None else (primary.distinct_orders or 0)
        ecom_conv_val = quantize_pct((Decimal(conv_num) / Decimal(primary.sessions_total)) * Decimal("100"))

    lead_conv_val: float | None = None
    if (
        session is not None
        and snapshot.company is not None
        and snapshot.status != "no_data"
        and company_wide_kpis_allowed(snapshot)
    ):
        try:
            lead_stmt = select(CRMLead).where(CRMLead.company_id == snapshot.company.id)
            leads = list(session.scalars(lead_stmt).all())
            if p_start is not None or p_end is not None:
                filtered_leads = []
                for ld in leads:
                    created = getattr(ld, "created_at", None)
                    if created is None:
                        continue
                    c_utc = created if created.tzinfo is not None else created.replace(tzinfo=timezone.utc)
                    if p_start is not None and c_utc < p_start:
                        continue
                    if p_end is not None and c_utc > p_end:
                        continue
                    filtered_leads.append(ld)
                leads = filtered_leads
            if leads:
                won = sum(1 for ld in leads if str(getattr(ld, "status", "")).lower() in {"qualified", "converted", "won"})
                lead_conv_val = quantize_pct((Decimal(won) / Decimal(len(leads))) * Decimal("100"))
        except Exception:
            lead_conv_val = None

    # New vs Returning customers & Historical CLV
    new_cust_val: int | None = primary.new_customers_count if (primary and cust_val is not None and int(cust_val) > 0) else None
    ret_cust_val: int | None = primary.repeat_customers_count if (primary and cust_val is not None and int(cust_val) > 0) else None
    clv_val: float | None = None
    if rev_val is not None and cust_val is not None and int(cust_val) > 0:
        clv_val = quantize_money(Decimal(str(rev_val)) / Decimal(int(cust_val)))

    # Product Profitability & Loss-making products
    prof_prods_count: int | None = None
    loss_prods_count: int | None = None
    top_prof_sub_fr: str | None = None
    top_prof_sub_en: str | None = None
    if primary and "profit_amount" in primary.detected_columns and "product_name" in primary.detected_columns and primary.row_count > 0:
        prof_prods_count = len(primary.profitable_products)
        loss_prods_count = len(primary.loss_making_products)
        if primary.profitable_products:
            top_name = primary.profitable_products[0]["product"]
            top_prof_sub_fr = f"N°1 : {top_name[:28]}"
            top_prof_sub_en = f"#1: {top_name[:28]}"

    # Revenue concentration
    conc_val: float | None = None
    conc_sub_fr = "Part Top 5 clients"
    conc_sub_en = "Top 5 customers share"
    if primary and primary.top_5_customer_share_pct is not None:
        conc_val = quantize_pct(primary.top_5_customer_share_pct)
    elif primary and primary.top_product_share_pct is not None:
        conc_val = quantize_pct(primary.top_product_share_pct)
        conc_sub_fr = "Part produit N°1"
        conc_sub_en = "Top 1 product share"

    # Return rate
    return_rate_val: float | None = None
    if primary and primary.returned_orders_count is not None and ord_val is not None and int(ord_val) > 0:
        return_rate_val = quantize_pct((Decimal(primary.returned_orders_count) / Decimal(int(ord_val))) * Decimal("100"))

    # Inventory turnover
    inv_turn_val: float | None = None
    if primary and primary.inventory_units_total is not None and primary.inventory_units_total > Decimal("0"):
        if primary.cost_total is not None and primary.inventory_value_total and primary.inventory_value_total > Decimal("0"):
            inv_turn_val = quantize_pct(primary.cost_total / primary.inventory_value_total)
        elif ord_val is not None and int(ord_val) > 0:
            inv_turn_val = quantize_pct(Decimal(int(ord_val)) / primary.inventory_units_total)

    # Goals vs actuals (% attainment)
    goals_pct_val: float | None = None
    if rev_val is not None:
        target_dec = primary.budget_total if primary else None
        if target_dec is None and session is not None:
            pol = session.scalar(
                select(AccountingTenantPolicy).where(AccountingTenantPolicy.company_id == tenant.company_id)
            )
            if pol and isinstance(pol.extra_config, dict):
                target_dec = parse_decimal_amount((pol.extra_config.get("budgets") or {}).get("revenue_target"))
        if target_dec is not None and target_dec > Decimal("0"):
            goals_pct_val = quantize_pct((Decimal(str(rev_val)) / target_dec) * Decimal("100"))

    # Sales forecast (30d): ONLY when recent (< 60 days stale) & >= 3 monthly points exist
    sales_fc_val: float | None = None
    now_utc = datetime.now(timezone.utc)
    if (
        primary
        and primary.max_date is not None
        and (now_utc - primary.max_date).days <= 60
        and len(primary.monthly_series) >= 3
    ):
        recent_3 = [Decimal(str(m["sales"])) for m in primary.monthly_series[-3:] if m.get("sales") is not None]
        if len(recent_3) == 3:
            sales_fc_val = quantize_money(sum(recent_3, Decimal("0")) / Decimal("3"))

    # Data quality score (0..100) = intrinsic quality only.
    # Never use raw missing_cells_ratio + dup_ratio as a headline score: that path
    # penalizes non-applicable sparse cells and can report ~20/100 on clean Superstore.
    quality_val: float | None = None
    if snapshot.datasets and snapshot.status not in {"no_data", "source_unavailable"}:
        scores = []
        for ds in snapshot.datasets:
            qr = getattr(ds, "quality_report", None)
            q_score = getattr(qr, "quality_score", None) if qr is not None else None
            if q_score is not None:
                raw_q = float(q_score)
                scores.append(raw_q * 100 if raw_q <= 1.0 else raw_q)
        if scores:
            quality_val = round(sum(scores) / len(scores), 1)
        elif primary is not None and primary.row_count > 0:
            # Conservative intrinsic fallback: exact-row duplicates only, no sparse-cell penalty.
            dup_ratio = primary.duplicate_rows_count / max(primary.row_count, 1)
            quality_val = round(max(0.0, (1.0 - min(dup_ratio, 1.0)) * 100), 1)

    # AI opportunities count (period-synchronized real priorities excluding purely informational freshness notices)
    actionable_priorities = [
        p for p in priorities
        if p.get("type") not in {"data_freshness_notice", "period_empty_notice"}
    ]
    ai_opp_val: int | None = (
        len(actionable_priorities)
        if (ord_val is not None and int(ord_val) >= 5) or len(actionable_priorities) > 0
        else None
    )

    def mk(
        key: str,
        cat: str,
        label_fr: str,
        label_en: str,
        unit: str,
        val: float | int | None,
        *,
        change: float | None = None,
        prev: float | None = None,
        formula_fr: str,
        formula_en: str,
        unavail_fr: str,
        unavail_en: str,
        badge_fr: str | None = None,
        badge_en: str | None = None,
        sub_fr: str | None = None,
        sub_en: str | None = None,
        is_est: bool = False,
        tiers: list[str] | None = None,
        priority_rank: int = 30,
    ) -> DynamicKPICard:
        calc = val is not None
        return DynamicKPICard(
            key=key,
            category=cat,
            epistemological_tier="ai_estimate" if is_est else "operational_metric",
            label_fr=label_fr,
            label_en=label_en,
            unit=unit,
            calculable=calc,
            visible=calc,
            value=val if calc else None,
            previous_value=prev if calc else None,
            change_percent=change if (calc and val not in {0, 0.0}) else None,
            currency=currency if unit == "currency" else None,
            currency_confirmed=currency_confirmed,
            currency_provenance=currency_prov,
            formula_fr=formula_fr,
            formula_en=formula_en,
            provenance_fr=f"Source « {src_name} »",
            provenance_en=f"Source '{src_name}'",
            unavailable_reason_fr=unavail_fr,
            unavailable_reason_en=unavail_en,
            enterprise_tiers=tiers or ["essential", "growth", "enterprise"],
            is_estimate=is_est,
            badge_fr=badge_fr,
            badge_en=badge_en,
            sub_value_fr=sub_fr,
            sub_value_en=sub_en,
            priority_rank=priority_rank,
            provenance_details=dict(primary.provenance_details) if (primary and primary.provenance_details) else {
                "adapter": "dashboard_analytics",
                "source_name": src_name,
            },
        )

    cards: list[DynamicKPICard] = [
        mk(
            "revenue",
            "commercial_growth",
            "Chiffre d'affaires",
            "Revenue",
            "currency",
            rev_val,
            change=rev_kpi.get("change_percent"),
            prev=rev_kpi.get("previous_value"),
            formula_fr="Somme des ventes retenues sur la période sélectionnée.",
            formula_en="Sum of retained sales across the selected period.",
            unavail_fr="Aucune colonne de ventes/montant disponible ou période hors couverture de la source.",
            unavail_en="No sales/amount column available or selected period outside source coverage.",
            tiers=["essential", "growth", "enterprise"],
            priority_rank=1,
            sub_fr=f"Source · {src_name}",
            sub_en=f"Source · {src_name}",
        ),
        mk(
            "revenue_growth",
            "commercial_growth",
            "Croissance du CA",
            "Revenue Growth",
            "percent",
            rev_growth_val,
            formula_fr="((CA période courante − CA période précédente) ÷ CA période précédente) × 100",
            formula_en="((Current Period Revenue − Previous Period Revenue) ÷ Previous Period Revenue) × 100",
            unavail_fr="Nécessite au moins 2 périodes comparables avec un chiffre d'affaires positif.",
            unavail_en="Requires at least 2 comparable periods with positive base revenue.",
            tiers=["growth", "enterprise"],
            priority_rank=15,
        ),
        mk(
            "orders",
            "commercial_growth",
            "Commandes",
            "Orders",
            "count",
            ord_val,
            change=ord_kpi.get("change_percent"),
            prev=ord_kpi.get("previous_value"),
            formula_fr="Nombre distinct d'identifiants de commandes dans la période sélectionnée.",
            formula_en="Distinct count of order identifiers within the selected period.",
            unavail_fr="Aucune colonne d'identifiant de commande disponible dans la source sélectionnée.",
            unavail_en="No order identifier column available in the selected source.",
            tiers=["essential", "growth", "enterprise"],
            priority_rank=4,
        ),
        mk(
            "active_customers",
            "customer_intelligence",
            "Clients actifs",
            "Active Customers",
            "count",
            cust_val,
            change=cust_kpi.get("change_percent"),
            prev=cust_kpi.get("previous_value"),
            formula_fr="Clients distincts ayant passé au moins une commande durant la période.",
            formula_en="Distinct customers with at least one order during the selected period.",
            unavail_fr="Aucune colonne d'identifiant client disponible dans la source sélectionnée.",
            unavail_en="No customer identifier column available in the selected source.",
            tiers=["essential", "growth", "enterprise"],
            priority_rank=6,
        ),
        mk(
            "average_order_value",
            "commercial_growth",
            "Panier moyen",
            "Average Order Value",
            "currency",
            aov_val,
            change=aov_kpi.get("change_percent"),
            prev=aov_kpi.get("previous_value"),
            formula_fr="Chiffre d'affaires retenu ÷ Nombre distinct de commandes",
            formula_en="Retained Revenue ÷ Distinct Order Count",
            unavail_fr="Nécessite au moins une commande valide (> 0) dans la période sélectionnée.",
            unavail_en="Requires at least one valid order (> 0) in the selected period.",
            tiers=["essential", "growth", "enterprise"],
            priority_rank=5,
        ),
        mk(
            "profit_total",
            "commercial_growth",
            "Profit commercial (source)",
            "Source Commercial Profit",
            "currency",
            profit_val,
            formula_fr="Somme exacte de la colonne Profit détectée dans la source sélectionnée (avant écritures comptables).",
            formula_en="Exact sum of the Profit column detected in the selected source (pre-ledger).",
            unavail_fr="Aucune colonne Profit présente dans la source sélectionnée.",
            unavail_en="No Profit column present in the selected source.",
            tiers=["essential", "growth", "enterprise"],
            priority_rank=2,
            badge_fr="Source",
            badge_en="Source",
            sub_fr=f"Marge nette : {margin_val:.1f} %" if margin_val is not None else None,
            sub_en=f"Net margin: {margin_val:.1f}%" if margin_val is not None else None,
        ),
        mk(
            "profit_margin",
            "commercial_growth",
            "Marge bénéficiaire",
            "Profit Margin",
            "percent",
            margin_val,
            formula_fr="(Profit total ÷ Chiffre d'affaires) × 100",
            formula_en="(Total Profit ÷ Revenue) × 100",
            unavail_fr="Nécessite une colonne Profit et un chiffre d'affaires strictement positif.",
            unavail_en="Requires a Profit column and strictly positive revenue.",
            tiers=["essential", "growth", "enterprise"],
            priority_rank=3,
        ),
        mk(
            "repeat_purchase_rate",
            "customer_intelligence",
            "Taux de réachat",
            "Repeat Purchase Rate",
            "percent",
            repeat_rate_val,
            formula_fr="(Clients ayant ≥ 2 commandes ÷ Clients ayant commandé) × 100",
            formula_en="(Customers with ≥ 2 orders ÷ Ordering customers) × 100",
            unavail_fr="Nécessite des clients actifs et des numéros de commandes distincts dans la période.",
            unavail_en="Requires active customers and distinct order IDs in the selected period.",
            tiers=["essential", "growth", "enterprise"],
            sub_fr="Fidélisation client",
            sub_en="Customer retention",
        ),
        mk(
            "lead_conversion_rate",
            "customer_intelligence",
            "Taux de conversion commerciale",
            "CRM Lead Conversion Rate",
            "percent",
            lead_conv_val,
            formula_fr="(Prospects CRM convertis/qualifiés ÷ Prospects CRM éligibles de la période) × 100",
            formula_en="(Converted/qualified CRM leads ÷ Eligible CRM leads in period) × 100",
            unavail_fr="Aucun prospect CRM éligible enregistré sur la période sélectionnée.",
            unavail_en="No eligible CRM leads recorded in the selected period.",
            tiers=["growth", "enterprise"],
            sub_fr="Cohorte CRM",
            sub_en="CRM cohort",
        ),
        mk(
            "ecommerce_conversion_rate",
            "commercial_growth",
            "Taux de conversion e-commerce",
            "E-Commerce Conversion Rate",
            "percent",
            ecom_conv_val,
            formula_fr="(Sessions ayant converti ÷ Sessions web éligibles) × 100",
            formula_en="(Converted sessions ÷ Eligible web sessions) × 100",
            unavail_fr="Aucune donnée de visites ou sessions web dans la source sélectionnée (jamais extrapolé depuis un simple fichier de ventes).",
            unavail_en="No web visit/session data in the selected source (never extrapolated from sales-only files).",
            tiers=["growth", "enterprise"],
            sub_fr="Sessions web",
            sub_en="Web sessions",
        ),
        mk(
            "new_customers",
            "customer_intelligence",
            "Nouveaux clients",
            "New Customers",
            "count",
            new_cust_val,
            formula_fr="Clients effectuant leur première commande observée durant la période.",
            formula_en="Customers placing their first observed order during the period.",
            unavail_fr="Aucun client actif sur la période sélectionnée.",
            unavail_en="No active customers in the selected period.",
            tiers=["growth", "enterprise"],
        ),
        mk(
            "returning_customers",
            "customer_intelligence",
            "Clients récurrents",
            "Returning Customers",
            "count",
            ret_cust_val,
            formula_fr="Clients totalisant au moins 2 commandes distinctes.",
            formula_en="Customers with at least 2 distinct orders.",
            unavail_fr="Aucun client actif sur la période sélectionnée.",
            unavail_en="No active customers in the selected period.",
            tiers=["growth", "enterprise"],
        ),
        mk(
            "clv_historical",
            "customer_intelligence",
            "Valeur vie client (CLV)",
            "Customer Lifetime Value (Historical)",
            "currency",
            clv_val,
            formula_fr="Chiffre d'affaires cumulé observé ÷ Nombre de clients distincts",
            formula_en="Observed Cumulative Revenue ÷ Distinct Customers",
            unavail_fr="Nécessite des ventes et des identifiants clients dans la période.",
            unavail_en="Requires sales and customer IDs in the selected period.",
            badge_fr="Historique",
            badge_en="Historical",
            tiers=["growth", "enterprise"],
        ),
        mk(
            "top_profitable_products",
            "product_intelligence",
            "Produits rentables",
            "Profitable Products",
            "count",
            prof_prods_count,
            formula_fr="Nombre de produits générant un profit net strictement positif.",
            formula_en="Count of products generating strictly positive net profit.",
            unavail_fr="Nécessite les colonnes Produit et Profit dans la source sélectionnée.",
            unavail_en="Requires both Product and Profit columns in the selected source.",
            sub_fr=top_prof_sub_fr,
            sub_en=top_prof_sub_en,
            tiers=["enterprise"],
        ),
        mk(
            "loss_making_products",
            "product_intelligence",
            "Produits déficitaires",
            "Loss-Making Products",
            "count",
            loss_prods_count,
            formula_fr="Nombre de produits dont le profit cumulé sur la période est négatif (< 0).",
            formula_en="Count of products with negative cumulative profit (< 0) in the period.",
            unavail_fr="Nécessite les colonnes Produit et Profit dans la source sélectionnée.",
            unavail_en="Requires both Product and Profit columns in the selected source.",
            tiers=["enterprise"],
        ),
        mk(
            "revenue_concentration",
            "commercial_growth",
            "Concentration des revenus",
            "Revenue Concentration",
            "percent",
            conc_val,
            formula_fr="(Chiffre d'affaires du Top 5 clients ÷ Chiffre d'affaires total) × 100",
            formula_en="(Top 5 Customers Revenue ÷ Total Revenue) × 100",
            unavail_fr="Nécessite au moins 2 clients ou produits distincts avec un chiffre d'affaires positif.",
            unavail_en="Requires at least 2 distinct customers or products with positive revenue.",
            sub_fr=conc_sub_fr,
            sub_en=conc_sub_en,
            tiers=["growth", "enterprise"],
        ),
        mk(
            "return_rate",
            "operations",
            "Taux de retour",
            "Return Rate",
            "percent",
            return_rate_val,
            formula_fr="(Commandes retournées ÷ Commandes totales) × 100",
            formula_en="(Returned Orders ÷ Total Orders) × 100",
            unavail_fr="Aucune colonne de statut de retour détectée dans la source sélectionnée.",
            unavail_en="No return status column detected in the selected source.",
            tiers=["enterprise"],
        ),
        mk(
            "inventory_turnover",
            "operations",
            "Rotation des stocks",
            "Inventory Turnover",
            "ratio",
            inv_turn_val,
            formula_fr="Coût des ventes (ou unités vendues) ÷ Niveau de stock disponible",
            formula_en="Cost of Sales (or Units Sold) ÷ Available Stock Level",
            unavail_fr="Aucune colonne de stock / inventaire disponible dans la source sélectionnée.",
            unavail_en="No stock / inventory column available in the selected source.",
            tiers=["enterprise"],
        ),
        mk(
            "goals_vs_actuals",
            "commercial_growth",
            "Objectifs vs Résultats",
            "Goals vs Actuals",
            "percent",
            goals_pct_val,
            formula_fr="(Chiffre d'affaires réalisé ÷ Objectif budgétaire) × 100",
            formula_en="(Actual Revenue ÷ Budget Target) × 100",
            unavail_fr="Aucun objectif de ventes ou budget configuré pour cette entreprise.",
            unavail_en="No sales target or budget configured for this company.",
            tiers=["growth", "enterprise"],
        ),
        mk(
            "sales_forecast",
            "commercial_growth",
            "Prévisions de ventes (30 j)",
            "30-Day Sales Forecast",
            "currency",
            sales_fc_val,
            formula_fr="Projection glissante sur les 3 derniers mois récents observés (< 60 jours d'ancienneté).",
            formula_en="Rolling projection from the 3 latest recent observed months (< 60 days stale).",
            unavail_fr="Historique récent insuffisant ou données historiques anciennes (aucune prévision artificielle).",
            unavail_en="Insufficient recent history or historical dataset (zero synthetic forecasts).",
            is_est=True,
            badge_fr="Estimation IA",
            badge_en="AI Estimate",
            tiers=["growth", "enterprise"],
        ),
        mk(
            "data_quality_score",
            "operations",
            "Qualité des données",
            "Data Quality Score",
            "score",
            quality_val,
            formula_fr=(
                "Score intrinsèque (complétude applicable, validité, cohérence dates/montants, "
                "unicité au grain métier, intégrité des identifiants). "
                "Couverture analytique et fraîcheur sont séparées et n'inflatent pas ce score."
            ),
            formula_en=(
                "Intrinsic score (applicable completeness, validity, date/amount coherence, "
                "business-grain uniqueness, identifier integrity). "
                "Analytical coverage and freshness are reported separately and do not inflate this score."
            ),
            unavail_fr="Aucun jeu de données actif pour évaluer la qualité.",
            unavail_en="No active dataset to evaluate data quality.",
            tiers=["growth", "enterprise"],
        ),
        mk(
            "ai_opportunities",
            "commercial_growth",
            "Opportunités IA détectées",
            "AI Opportunities Detected",
            "count",
            ai_opp_val,
            formula_fr="Nombre de signaux d'optimisation commerciale détectés sur la période sélectionnée.",
            formula_en="Count of commercial optimization signals detected for the selected period.",
            unavail_fr="Volume de commandes insuffisant sur la période pour extraire des opportunités statistiques fiables.",
            unavail_en="Insufficient order volume in the selected period to extract reliable statistical opportunities.",
            tiers=["essential", "growth", "enterprise"],
        ),
    ]
    for card in cards:
        if card.key == "lead_conversion_rate":
            card.provenance_fr = "Module CRM · toutes les sources actives"
            card.provenance_en = "CRM module · all active sources"
            card.provenance_details = {"adapter": "crm_leads", "scope": "all"}
            card.unavailable_reason_fr = (
                card.unavailable_reason_fr
                if company_wide_kpis_allowed(snapshot)
                else "Indicateur CRM de l'entreprise : disponible en mode « Toutes les sources actives », pas sur un fichier seul."
            )
            card.unavailable_reason_en = (
                card.unavailable_reason_en
                if company_wide_kpis_allowed(snapshot)
                else "Company CRM indicator: available in the \"All active sources\" mode, not on a single file."
            )

    visible_cards, library_cards = apply_kpi_preferences(cards, prefs)
    return {
        "preferences": prefs,
        "presets_available": [
            {
                "key": "essential",
                "label_fr": "Essentiel (PME)",
                "label_en": "Essential (SMB)",
                "description_fr": "CA, commandes, clients actifs, panier moyen, profit, marge et fidélisation.",
                "description_en": "Revenue, orders, active customers, AOV, profit, margin, and retention.",
            },
            {
                "key": "growth",
                "label_fr": "Croissance (Moyenne)",
                "label_en": "Growth (Mid-Market)",
                "description_fr": "Inclut croissance, CLV, nouveaux/récurrents, conversions, concentration et qualité.",
                "description_en": "Adds growth, CLV, new/returning, conversions, concentration, and quality.",
            },
            {
                "key": "enterprise",
                "label_fr": "Entreprise (Complet)",
                "label_en": "Enterprise (Full)",
                "description_fr": "Ensemble complet des 21+ indicateurs calculables selon vos données actives.",
                "description_en": "Complete set of 21+ indicators calculable from your active data.",
            },
        ],
        "visible_kpis": [c.to_dict() for c in visible_cards],
        "kpi_library": [c.to_dict() for c in library_cards],
        "data_date_span": {
            "min_date": primary.min_date.date().isoformat() if (primary and primary.min_date) else None,
            "max_date": primary.max_date.date().isoformat() if (primary and primary.max_date) else None,
        },
    }
