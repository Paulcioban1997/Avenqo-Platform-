"""Phase 9.2B — Adaptive Multi-Sector & Role Intelligence Service (« Mon activité » / « My Business »).

ARCHITECTURAL INVARIANTS:
1. Universal name (« Mon activité » / « My Business »), strictly adaptive content per sector,
   subsector, company configuration, active subscription modules, connected data sources,
   and user role/job-title permissions.
2. Zero fabricated metrics, fake connectors, or fake capabilities. Every KPI binds to a
   real backend source or honestly reports ``status='no_data'`` / ``'requires_connector'`` /
   ``'restricted'``.
3. Strict RBAC & multi-tenant isolation: job titles and AI proposals NEVER escalate
   ``identity.effective_permissions`` or grant sensitive permissions.
4. Generative synthesis for unlisted/free-text sectors runs ONLY on explicit owner request
   via ``AvenqoAIGateway`` (reserve -> generate -> settle/release), is validated and
   sanitized server-side, and is persisted in ``CompanyWorkspaceConfig`` (under FORCE RLS)
   so opening « Mon activité » consumes 0 AI credits thereafter.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.app.ai.central.safety import redact_sensitive_text, wrap_untrusted_document
from backend.app.models.commerce_connection import CommerceConnection, CommerceConnectionStatus
from backend.app.models.company import Company
from backend.app.models.company_module import CompanyModule, company_module_is_active
from backend.app.models.crm import CRMAppointment, CRMClient
from backend.app.models.dataset import Dataset
from backend.app.models.module import Module
from backend.app.models.sector_engine import (
    CompanyOrgPosition,
    CompanySectorConfiguration,
    CompanyWorkspaceConfig,
    PharmacyInventoryItem,
    PharmacyPrepTask,
    TransportDispatch,
    TransportDocument,
    TransportEldSnapshot,
)
from backend.app.models.user import User
from backend.app.services.proactive_intelligence_service import ProactiveIntelligenceService
from backend.app.services.sector_intelligence_ai_service import (
    CONNECTOR_CATALOG_STATUS,
    SENSITIVE_PERMISSIONS,
    VALID_MODULE_KEYS,
)
from backend.app.services.tenant_analytics_service import TenantAnalyticsService
from shared.ai_engine.contracts import TenantContext
from shared.company_sectors import normalize_sector_text, resolve_company_sector_code

logger = logging.getLogger("avenqo.my_business")

CLASSIFICATION_MARKER = "avenqo_my_business_v1"

ALLOWED_TAB_KINDS = frozenset({
    "overview",
    "retail_commerce",
    "transport_ops",
    "pharmacy_ops",
    "crm_appointments",
    "financial_profitability",
    "forecasts",
    "alerts_proactive",
    "sector_workspace",
})

ALLOWED_CONNECTOR_IDS = frozenset(CONNECTOR_CATALOG_STATUS.keys()) | frozenset({
    "clover",
    "lightspeed_retail",
    "lightspeed_restaurant",
    "toast",
    "touchbistro",
    "stripe",
    "sage",
    "odoo",
    "sap",
    "shipstation",
    "pos",
})

ALLOWED_ROUTE_PREFIXES = (
    "/home",
    "/dashboard",
    "/enterprise-intelligence",
    "/retail",
    "/accounting",
    "/crm",
    "/hr",
    "/my-day",
    "/documents-storage",
    "/connections",
    "/billing",
    "/settings",
    "/workspace/",
)

ALL_ROLE_LENSES = (
    "owner_executive",
    "operations_manager",
    "dispatcher",
    "driver_field",
    "fleet_manager",
    "accountant_finance",
    "frontline_staff",
)

ROLE_LENS_LABELS: dict[str, dict[str, str]] = {
    "owner_executive": {"fr": "Direction / Propriétaire", "en": "Executive / Owner"},
    "operations_manager": {"fr": "Gestion des opérations", "en": "Operations Manager"},
    "dispatcher": {"fr": "Répartition / Dispatch", "en": "Dispatcher"},
    "driver_field": {"fr": "Terrain / Chauffeur", "en": "Field / Driver"},
    "fleet_manager": {"fr": "Gestionnaire de flotte", "en": "Fleet Manager"},
    "accountant_finance": {"fr": "Comptabilité / Finance", "en": "Accounting / Finance"},
    "frontline_staff": {"fr": "Équipe opérationnelle", "en": "Frontline Staff"},
}

SAFE_INTERNAL_PERMISSIONS = frozenset({
    "data:read",
    "retail:read",
    "accounting:read",
    "crm:read",
    "ocr:read",
    "hr:read",
    "transport:dispatch",
    "transport:driver_self",
    "pharmacy:inventory",
    "pharmacy:prep_queue",
    "pharmacy:pharmacist_review",
    "marketing:read",
    "voice:read",
    "media:read",
    "legal:read",
})

EXTENDED_CONNECTOR_CATALOG: dict[str, dict[str, str]] = {
    **CONNECTOR_CATALOG_STATUS,
    "clover": {"label": "Clover POS", "status": "configuration_required", "category": "commerce"},
    "lightspeed_retail": {"label": "Lightspeed Retail", "status": "partner_approval_required", "category": "commerce"},
    "lightspeed_restaurant": {"label": "Lightspeed Restaurant", "status": "partner_approval_required", "category": "restaurant"},
    "toast": {"label": "Toast POS", "status": "partner_approval_required", "category": "restaurant"},
    "touchbistro": {"label": "TouchBistro", "status": "partner_approval_required", "category": "restaurant"},
    "stripe": {"label": "Stripe", "status": "available", "category": "payments"},
    "sage": {"label": "Sage", "status": "partner_approval_required", "category": "accounting"},
    "odoo": {"label": "Odoo", "status": "configuration_required", "category": "erp"},
    "sap": {"label": "SAP", "status": "partner_approval_required", "category": "erp"},
    "shipstation": {"label": "ShipStation", "status": "partner_approval_required", "category": "transport"},
    "pos": {"label": "POS (API / CSV)", "status": "available", "category": "commerce"},
}


@dataclass(frozen=True, slots=True)
class TabDef:
    id: str
    label_fr: str
    label_en: str
    icon: str
    kind: str
    description_fr: str
    description_en: str
    data_source_binding: str = "sector_workspace"
    retail_subtab: str | None = None
    required_permissions: tuple[str, ...] = ("data:read",)
    required_module: str | None = None
    allowed_role_lenses: tuple[str, ...] = ALL_ROLE_LENSES
    target_route: str | None = None


@dataclass(frozen=True, slots=True)
class KpiDef:
    key: str
    label_fr: str
    label_en: str
    formula: str
    source_binding: str
    unit: str = "count"  # count | currency | percent | minutes
    requires_financial_access: bool = False
    explanation_fr: str = ""
    explanation_en: str = ""


@dataclass(frozen=True, slots=True)
class BusinessObjectDef:
    id: str
    label_fr: str
    label_en: str
    icon: str
    module_route: str
    required_permission: str = "data:read"


@dataclass(frozen=True, slots=True)
class DailyProcessDef:
    id: str
    label_fr: str
    label_en: str
    target_route: str
    required_permission: str = "data:read"


@dataclass(frozen=True, slots=True)
class SectorProfileTemplate:
    sector_code: str
    label_fr: str
    label_en: str
    subtitle_fr: str
    subtitle_en: str
    main_activities_fr: tuple[str, ...]
    main_activities_en: tuple[str, ...]
    tabs: tuple[TabDef, ...]
    kpis: tuple[KpiDef, ...]
    business_objects: tuple[BusinessObjectDef, ...]
    daily_processes: tuple[DailyProcessDef, ...]
    connectors: tuple[str, ...]
    recommended_modules: tuple[str, ...]
    automations_fr: tuple[str, ...]
    automations_en: tuple[str, ...]
    capabilities_fr: tuple[str, ...]
    capabilities_en: tuple[str, ...]
    limitations_fr: tuple[str, ...]
    limitations_en: tuple[str, ...]


def _overview_tab(desc_fr: str, desc_en: str) -> TabDef:
    return TabDef(
        id="overview",
        label_fr="Vue d'ensemble",
        label_en="Overview",
        icon="layout-dashboard",
        kind="overview",
        description_fr=desc_fr,
        description_en=desc_en,
        data_source_binding="proactive_and_kpis",
    )


def _alerts_tab(desc_fr: str = "Anomalies, risques anticipés, opportunités et actions prioritaires.", desc_en: str = "Anomalies, anticipated risks, opportunities and priority actions.") -> TabDef:
    return TabDef(
        id="alerts",
        label_fr="Alertes & opportunités",
        label_en="Alerts & opportunities",
        icon="alert-triangle",
        kind="alerts_proactive",
        description_fr=desc_fr,
        description_en=desc_en,
        data_source_binding="proactive_intelligence",
    )


def _forecasts_tab(allowed: tuple[str, ...] = ("owner_executive", "operations_manager", "accountant_finance")) -> TabDef:
    return TabDef(
        id="forecasts",
        label_fr="Prévisions",
        label_en="Forecasts",
        icon="trending-up",
        kind="forecasts",
        description_fr="Tendances projetées à partir de vos données historiques autorisées.",
        description_en="Projected trends from your authorized historical data.",
        data_source_binding="enterprise_forecasts",
        allowed_role_lenses=allowed,
    )


def _profitability_tab(
    label_fr: str = "Rentabilité",
    label_en: str = "Profitability",
    desc_fr: str = "Revenus, dépenses et marges réservés aux rôles autorisés.",
    desc_en: str = "Revenue, expenses and margins restricted to authorized roles.",
) -> TabDef:
    return TabDef(
        id="profitability",
        label_fr=label_fr,
        label_en=label_en,
        icon="dollar-sign",
        kind="financial_profitability",
        description_fr=desc_fr,
        description_en=desc_en,
        data_source_binding="analytics_financials",
        required_permissions=("data:read",),
        allowed_role_lenses=("owner_executive", "accountant_finance"),
        target_route="/accounting",
    )


def _sector_tab(
    tab_id: str,
    label_fr: str,
    label_en: str,
    icon: str,
    desc_fr: str,
    desc_en: str,
    *,
    kind: str = "sector_workspace",
    binding: str = "datasets_and_docs",
    target_route: str | None = None,
    allowed: tuple[str, ...] = ALL_ROLE_LENSES,
    required_permissions: tuple[str, ...] = ("data:read",),
) -> TabDef:
    return TabDef(
        id=tab_id,
        label_fr=label_fr,
        label_en=label_en,
        icon=icon,
        kind=kind,
        description_fr=desc_fr,
        description_en=desc_en,
        data_source_binding=binding,
        allowed_role_lenses=allowed,
        required_permissions=required_permissions,
        target_route=target_route,
    )


SECTOR_TEMPLATES: dict[str, SectorProfileTemplate] = {
    "retail": SectorProfileTemplate(
        sector_code="retail",
        label_fr="Commerce de détail & e-commerce",
        label_en="Retail & E-commerce",
        subtitle_fr="Ventes, commandes, produits, clients et stocks pilotés depuis vos sources autorisées.",
        subtitle_en="Sales, orders, products, customers and inventory powered by your authorized sources.",
        main_activities_fr=("Vente au détail et en ligne", "Gestion des commandes et retours", "Pilotage des stocks et fournisseurs", "Fidélisation client"),
        main_activities_en=("Retail and online sales", "Order and return management", "Inventory and supplier management", "Customer retention"),
        tabs=(
            _overview_tab("Indicateurs commerciaux, alertes proactives et priorités du jour.", "Commercial KPIs, proactive alerts and daily priorities."),
            TabDef("sales", "Ventes & commandes", "Sales & orders", "shopping-cart", "retail_commerce", "Chiffre d'affaires, commandes, remboursements et panier moyen.", "Revenue, orders, refunds and average order value.", "retail_sales", retail_subtab="sales", allowed_role_lenses=("owner_executive", "operations_manager", "accountant_finance", "frontline_staff")),
            TabDef("products", "Produits", "Products", "package", "retail_commerce", "Catalogue, prix, marges et performance par article.", "Catalog, pricing, margins and item performance.", "retail_products", retail_subtab="products"),
            TabDef("customers", "Clients", "Customers", "users", "retail_commerce", "Profils clients, récurrence d'achat et segments.", "Customer profiles, repeat purchases and segments.", "retail_customers", retail_subtab="customers", allowed_role_lenses=("owner_executive", "operations_manager", "frontline_staff")),
            TabDef("inventory", "Stocks", "Inventory", "boxes", "retail_commerce", "Niveaux de stock, ruptures imminentes et alertes.", "Stock levels, low-stock risks and alerts.", "retail_inventory", retail_subtab="inventory"),
            _forecasts_tab(),
            _alerts_tab("Variations de ventes, risques de rupture et opportunités commerciales.", "Sales shifts, stockout risks and commercial opportunities."),
        ),
        kpis=(
            KpiDef("sales_total", "Ventes nettes", "Net sales", "SUM(order_total)", "analytics_sales_total", "currency", True, "Total issu de la source active.", "Total from the active source."),
            KpiDef("orders_count", "Commandes", "Orders", "COUNT(orders)", "analytics_orders_count", "count", False, "Nombre de commandes enregistrées.", "Number of recorded orders."),
            KpiDef("average_order_value", "Panier moyen", "Average order value", "sales_total / orders_count", "analytics_aov", "currency", True),
            KpiDef("datasets_count", "Sources actives", "Active data sources", "COUNT(datasets)", "datasets_count", "count", False),
        ),
        business_objects=(
            BusinessObjectDef("orders", "Commandes", "Orders", "shopping-cart", "/accounting?tab=sales"),
            BusinessObjectDef("products", "Produits", "Products", "package", "/enterprise-intelligence?tab=products"),
            BusinessObjectDef("customers", "Clients", "Customers", "users", "/crm"),
            BusinessObjectDef("inventory", "Stocks", "Inventory", "boxes", "/enterprise-intelligence?tab=inventory"),
        ),
        daily_processes=(
            DailyProcessDef("review_sales", "Analyser les ventes et remboursements", "Review sales and refunds", "/enterprise-intelligence?tab=sales"),
            DailyProcessDef("check_stock", "Vérifier les ruptures de stock", "Check low-stock items", "/enterprise-intelligence?tab=inventory"),
            DailyProcessDef("issue_receipt", "Émettre un reçu / facture", "Issue a receipt / invoice", "/accounting?tab=sales"),
        ),
        connectors=("shopify", "woocommerce", "square", "clover", "lightspeed_retail", "stripe"),
        recommended_modules=("retail", "crm", "marketing", "accounting"),
        automations_fr=("Détection proactive des baisses de ventes et anomalies d'inventaire (0 crédit IA)", "Synchronisation e-commerce planifiée selon consentement"),
        automations_en=("Proactive sales-drop and inventory anomaly detection (0 AI credits)", "Scheduled e-commerce sync with tenant consent"),
        capabilities_fr=("Analyse des ventes, produits, clients et stocks", "Prévisions statistiques à partir de l'historique", "Détection proactive d'anomalies et opportunités"),
        capabilities_en=("Sales, product, customer and inventory analytics", "Statistical forecasts from historical data", "Proactive anomaly and opportunity detection"),
        limitations_fr=("Les niveaux de stock temps réel nécessitent un connecteur POS ou e-commerce actif.", "Aucun chiffre n'est inventé si aucune source commerciale n'est connectée."),
        limitations_en=("Real-time stock levels require an active POS or e-commerce connector.", "No numbers are fabricated when no commercial source is connected."),
    ),
    "wholesale": SectorProfileTemplate(
        sector_code="wholesale",
        label_fr="Commerce de gros & distribution",
        label_en="Wholesale & Distribution",
        subtitle_fr="Suivi des commandes B2B, volumes clients, stocks et marges de distribution.",
        subtitle_en="B2B order tracking, customer volumes, inventory and distribution margins.",
        main_activities_fr=("Vente B2B et grands comptes", "Gestion des stocks de distribution", "Suivi des livraisons et facturation"),
        main_activities_en=("B2B and key account sales", "Distribution inventory management", "Delivery and billing tracking"),
        tabs=(
            _overview_tab("Vue consolidée des volumes B2B, stocks et alertes.", "Consolidated B2B volumes, inventory and alerts."),
            TabDef("sales", "Commandes B2B", "B2B orders", "shopping-cart", "retail_commerce", "Suivi des commandes de gros et factures.", "Wholesale orders and invoices.", "retail_sales", retail_subtab="sales"),
            TabDef("inventory", "Stocks entrepôt", "Warehouse stock", "boxes", "retail_commerce", "Disponibilités et alertes de réapprovisionnement.", "Availability and reorder alerts.", "retail_inventory", retail_subtab="inventory"),
            TabDef("customers", "Comptes clients", "Client accounts", "users", "retail_commerce", "Portefeuille clients B2B et récurrence.", "B2B account portfolio and recurrence.", "retail_customers", retail_subtab="customers"),
            _forecasts_tab(),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("sales_total", "Chiffre d'affaires B2B", "B2B revenue", "SUM(order_total)", "analytics_sales_total", "currency", True),
            KpiDef("orders_count", "Commandes expédiées", "Orders", "COUNT(orders)", "analytics_orders_count", "count", False),
            KpiDef("datasets_count", "Sources actives", "Active sources", "COUNT(datasets)", "datasets_count", "count", False),
        ),
        business_objects=(
            BusinessObjectDef("b2b_orders", "Commandes B2B", "B2B orders", "shopping-cart", "/enterprise-intelligence?tab=sales"),
            BusinessObjectDef("accounts", "Comptes clients", "Client accounts", "users", "/crm"),
            BusinessObjectDef("warehouse", "Entrepôts & stocks", "Warehouses & stock", "boxes", "/enterprise-intelligence?tab=inventory"),
        ),
        daily_processes=(
            DailyProcessDef("orders", "Valider les commandes clients", "Review client orders", "/enterprise-intelligence?tab=sales"),
            DailyProcessDef("restock", "Contrôler les seuils de stock", "Monitor reorder thresholds", "/enterprise-intelligence?tab=inventory"),
        ),
        connectors=("shopify", "woocommerce", "quickbooks", "xero", "odoo"),
        recommended_modules=("retail", "crm", "accounting", "ocr"),
        automations_fr=("Alertes automatiques de variation de volume B2B", "Rapprochement comptable sur import"),
        automations_en=("Automated B2B volume variance alerts", "Import accounting reconciliation"),
        capabilities_fr=("Suivi B2B et stocks multi-sources", "Alertes proactives sur marge et stock"),
        capabilities_en=("Multi-source B2B and stock tracking", "Proactive margin and stock alerts"),
        limitations_fr=("Les connecteurs ERP avancés (SAP/Odoo) exigent une configuration dédiée.",),
        limitations_en=("Advanced ERP connectors (SAP/Odoo) require dedicated configuration.",),
    ),
    "transport": SectorProfileTemplate(
        sector_code="transport",
        label_fr="Transport & logistique",
        label_en="Transport & Logistics",
        subtitle_fr="Livraisons, flotte, chauffeurs, itinéraires et rentabilité adaptés à chaque poste.",
        subtitle_en="Deliveries, fleet, drivers, routes and profitability adapted to every job role.",
        main_activities_fr=("Planification et répartition des livraisons", "Suivi des chauffeurs et heures ELD en lecture seule", "Gestion des BOL/POD et documents", "Suivi de la rentabilité par itinéraire"),
        main_activities_en=("Delivery planning and dispatch", "Read-only driver HOS/ELD monitoring", "BOL/POD document management", "Route profitability tracking"),
        tabs=(
            _overview_tab("Pilotage opérationnel de la flotte, missions et alertes.", "Operational overview of fleet, missions and alerts."),
            _sector_tab("deliveries", "Livraisons", "Deliveries", "truck", "Missions planifiées, en cours, livrées et preuves POD.", "Planned, active and completed deliveries with POD status.", kind="transport_ops", binding="transport_dispatches", target_route="/workspace/transport", allowed=("owner_executive", "operations_manager", "dispatcher", "driver_field")),
            _sector_tab("fleet", "Flotte", "Fleet", "shield", "Véhicules actifs, disponibilité et documents associés.", "Active vehicles, availability and linked documents.", kind="transport_ops", binding="transport_fleet", target_route="/workspace/transport", allowed=("owner_executive", "operations_manager", "dispatcher", "fleet_manager")),
            _sector_tab("drivers", "Chauffeurs", "Drivers", "users", "Statuts HOS/ELD en lecture seule et disponibilités.", "Read-only HOS/ELD statuses and driver availability.", kind="transport_ops", binding="transport_eld", target_route="/workspace/transport", allowed=("owner_executive", "operations_manager", "dispatcher", "fleet_manager")),
            _sector_tab("routes", "Itinéraires", "Routes", "map-pin", "Relations origine-destination et suivi mondial.", "Origin-destination routes and global tracking.", kind="transport_ops", binding="transport_routes", target_route="/dashboard?mode=global", allowed=("owner_executive", "operations_manager", "dispatcher", "driver_field")),
            _profitability_tab("Rentabilité", "Profitability", "Revenus, dépenses et marges de transport (accès restreint).", "Transport revenue, expenses and margins (restricted access)."),
            _alerts_tab("Retards potentiels, POD manquants et alertes opérationnelles.", "Potential delays, missing PODs and operational alerts."),
        ),
        kpis=(
            KpiDef("active_dispatches", "Missions actives", "Active dispatches", "COUNT(status IN planned,in_transit,dispatched)", "transport_active_dispatches", "count", False),
            KpiDef("completed_deliveries", "Livraisons terminées", "Completed deliveries", "COUNT(status=delivered)", "transport_completed_deliveries", "count", False),
            KpiDef("eld_drivers", "Chauffeurs suivis (ELD)", "ELD tracked drivers", "COUNT(transport_eld_snapshots)", "transport_eld_count", "count", False),
            KpiDef("transport_docs", "Documents BOL/POD", "BOL/POD documents", "COUNT(transport_documents)", "transport_docs_count", "count", False),
            KpiDef("sales_total", "Revenus transport", "Transport revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(
            BusinessObjectDef("dispatches", "Missions & livraisons", "Dispatches & deliveries", "truck", "/workspace/transport"),
            BusinessObjectDef("eld", "Statuts chauffeurs (ELD)", "Driver HOS/ELD logs", "clock", "/workspace/transport"),
            BusinessObjectDef("bol_pod", "BOL / POD", "BOL / POD documents", "file-text", "/workspace/transport"),
            BusinessObjectDef("global_map", "Carte mondiale 3D", "3D Global Map", "globe", "/dashboard?mode=global"),
        ),
        daily_processes=(
            DailyProcessDef("assign_dispatch", "Assigner une mission (validation humaine)", "Assign dispatch (human approval)", "/workspace/transport", "transport:dispatch"),
            DailyProcessDef("check_pod", "Vérifier les signatures POD et OCR", "Verify POD signatures and OCR", "/workspace/transport", "data:read"),
            DailyProcessDef("global_monitor", "Suivre les itinéraires sur le globe 3D", "Track routes on 3D globe", "/dashboard?mode=global", "data:read"),
        ),
        connectors=("samsara", "isaac_instruments", "geotab", "poc_connect", "quickbooks"),
        recommended_modules=("crm", "ocr", "voice", "hr"),
        automations_fr=("Détection des POD non rapprochés", "Alertes proactives sur missions en retard"),
        automations_en=("Unreconciled POD detection", "Proactive late-dispatch alerts"),
        capabilities_fr=("Dispatch Center avec contrôle humain obligatoire", "Lecture seule HOS/ELD (ne modifie jamais les journaux certifiés)", "Documents BOL/POD avec suivi OCR"),
        capabilities_en=("Dispatch Center with mandatory human decision", "Read-only HOS/ELD snapshots (never alters official logs)", "BOL/POD documents with OCR tracking"),
        limitations_fr=("Samsara exige une clé API configurée. ISAAC, Geotab et POC Connect nécessitent un agrément partenaire.", "Les chauffeurs ne voient jamais la rentabilité globale ni les fonctions d'administration."),
        limitations_en=("Samsara requires API configuration. ISAAC, Geotab and POC Connect require partner approval.", "Drivers never see company profitability or admin actions."),
    ),
    "delivery_courier": SectorProfileTemplate(
        sector_code="delivery_courier",
        label_fr="Livraison & messagerie",
        label_en="Delivery & Courier",
        subtitle_fr="Tournées, livraisons, preuves de remise et performance des coursiers.",
        subtitle_en="Routes, deliveries, proof of delivery and courier performance.",
        main_activities_fr=("Dispatch de tournées locales", "Suivi des preuves de livraison (POD)", "Gestion des retards et exceptions"),
        main_activities_en=("Local route dispatch", "Proof of delivery (POD) tracking", "Delay and exception handling"),
        tabs=(
            _overview_tab("Performance des tournées et livraisons en cours.", "Route performance and active deliveries."),
            _sector_tab("deliveries", "Livraisons", "Deliveries", "truck", "Missions de livraison et signatures POD.", "Delivery missions and POD signatures.", kind="transport_ops", binding="transport_dispatches", target_route="/workspace/transport"),
            _sector_tab("routes", "Itinéraires", "Routes", "map-pin", "Zones desservies et trajets.", "Service zones and routes.", kind="transport_ops", binding="transport_routes", target_route="/dashboard?mode=global"),
            _sector_tab("drivers", "Coursiers", "Couriers", "users", "Disponibilités et affectations.", "Availability and assignments.", kind="transport_ops", binding="transport_eld", allowed=("owner_executive", "operations_manager", "dispatcher", "fleet_manager")),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("active_dispatches", "Livraisons actives", "Active deliveries", "COUNT(active_dispatches)", "transport_active_dispatches", "count", False),
            KpiDef("completed_deliveries", "Livraisons complétées", "Completed", "COUNT(delivered)", "transport_completed_deliveries", "count", False),
            KpiDef("transport_docs", "POD enregistrés", "POD records", "COUNT(transport_documents)", "transport_docs_count", "count", False),
        ),
        business_objects=(
            BusinessObjectDef("dispatches", "Tournées", "Routes", "truck", "/workspace/transport"),
            BusinessObjectDef("pod", "Preuves POD", "POD proofs", "file-text", "/workspace/transport"),
        ),
        daily_processes=(
            DailyProcessDef("dispatch", "Planifier les tournées du jour", "Plan daily routes", "/workspace/transport"),
        ),
        connectors=("samsara", "poc_connect", "shipstation"),
        recommended_modules=("crm", "ocr", "voice"),
        automations_fr=("Alertes sur livraisons sans POD",),
        automations_en=("Alerts for deliveries missing POD",),
        capabilities_fr=("Suivi opérationnel des tournées et POD",),
        capabilities_en=("Operational route and POD tracking",),
        limitations_fr=("ShipStation et POC Connect nécessitent un accès partenaire vérifié.",),
        limitations_en=("ShipStation and POC Connect require verified partner access.",),
    ),
    "real_estate": SectorProfileTemplate(
        sector_code="real_estate",
        label_fr="Immobilier",
        label_en="Real Estate",
        subtitle_fr="Propriétés, locations, occupation et revenus locatifs consolidés.",
        subtitle_en="Properties, leases, occupancy and consolidated rental revenue.",
        main_activities_fr=("Gestion du portefeuille de propriétés", "Suivi des baux et renouvellements", "Taux d'occupation et visites", "Suivi des loyers et charges"),
        main_activities_en=("Property portfolio management", "Lease and renewal tracking", "Occupancy and viewings", "Rent and expense tracking"),
        tabs=(
            _overview_tab("Portefeuille immobilier, occupation et alertes prioritaires.", "Property portfolio, occupancy and priority alerts."),
            _sector_tab("properties", "Propriétés", "Properties", "building-2", "Immeubles, unités actives et documents associés.", "Buildings, active units and linked documents."),
            _sector_tab("leases", "Locations & baux", "Leases", "file-text", "Suivi des contrats, visites et demandes clients.", "Lease tracking, viewings and tenant inquiries.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("occupancy", "Occupation", "Occupancy", "pie-chart", "Capacité louée, vacances et échéances de renouvellement.", "Leased capacity, vacancies and renewal deadlines."),
            _profitability_tab("Revenus", "Revenues", "Loyers, commissions et charges autorisés.", "Authorized rents, commissions and expenses."),
            _alerts_tab("Baux arrivant à échéance, visites annulées et risques de vacance.", "Expiring leases, cancelled viewings and vacancy risks."),
        ),
        kpis=(
            KpiDef("crm_clients", "Propriétaires / locataires", "Clients / tenants", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Visites planifiées", "Scheduled viewings", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Revenus enregistrés", "Recorded revenues", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
            KpiDef("datasets_count", "Registres importés", "Imported registries", "COUNT(datasets)", "datasets_count", "count", False),
        ),
        business_objects=(
            BusinessObjectDef("properties", "Propriétés", "Properties", "building-2", "/documents-storage"),
            BusinessObjectDef("clients", "Locataires & acheteurs", "Tenants & buyers", "users", "/crm"),
            BusinessObjectDef("appointments", "Visites", "Viewings", "calendar", "/crm?tab=appointments"),
        ),
        daily_processes=(
            DailyProcessDef("viewings", "Confirmer les visites du jour", "Confirm daily viewings", "/crm?tab=appointments"),
            DailyProcessDef("leases", "Vérifier les documents de baux", "Review lease documents", "/documents-storage"),
        ),
        connectors=("google_calendar", "outlook_calendar", "quickbooks", "stripe"),
        recommended_modules=("crm", "ocr", "accounting", "marketing"),
        automations_fr=("Rappels de rendez-vous et suivi CRM", "Alertes proactives sur variations de revenus"),
        automations_en=("Appointment reminders and CRM tracking", "Proactive revenue variance alerts"),
        capabilities_fr=("Gestion des contacts, visites et coffre documentaire", "Analyse des revenus locatifs à partir des sources connectées"),
        capabilities_en=("Contacts, viewings and document vault management", "Rental revenue analysis from connected sources"),
        limitations_fr=("L'inventaire détaillé d'unités nécessite un registre importé (CSV/Excel) ou un module métier dédié.",),
        limitations_en=("Detailed unit inventory requires an imported registry (CSV/Excel) or dedicated connector.",),
    ),
    "commercial_real_estate": SectorProfileTemplate(
        sector_code="commercial_real_estate",
        label_fr="Immobilier commercial",
        label_en="Commercial Real Estate",
        subtitle_fr="Actifs commerciaux, baux corporatifs, occupation et revenus nets.",
        subtitle_en="Commercial assets, corporate leases, occupancy and net operating income.",
        main_activities_fr=("Gestion d'actifs commerciaux", "Suivi des baux et renouvellements", "Analyse des revenus et dépenses d'exploitation"),
        main_activities_en=("Commercial asset management", "Lease and renewal tracking", "Operating income and expense analysis"),
        tabs=(
            _overview_tab("Vue exécutive des actifs commerciaux et revenus.", "Executive view of commercial assets and revenues."),
            _sector_tab("properties", "Actifs & immeubles", "Assets & properties", "building-2", "Registres d'immeubles commerciaux et dossiers.", "Commercial building registries and files."),
            _sector_tab("leases", "Baux commerciaux", "Commercial leases", "file-text", "Suivi des locataires, mandats et échéances.", "Tenant, mandate and deadline tracking.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("occupancy", "Occupation", "Occupancy", "pie-chart", "Analyse des taux d'occupation importés.", "Imported occupancy rate analysis."),
            _profitability_tab("Revenus", "Revenues"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Locataires & mandants", "Tenants & mandates", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("sales_total", "Revenus commerciaux", "Commercial revenues", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
            KpiDef("datasets_count", "Portefeuilles importés", "Imported portfolios", "COUNT(datasets)", "datasets_count", "count", False),
        ),
        business_objects=(
            BusinessObjectDef("assets", "Actifs", "Assets", "building-2", "/documents-storage"),
            BusinessObjectDef("leases", "Baux", "Leases", "file-text", "/crm"),
        ),
        daily_processes=(DailyProcessDef("renewals", "Suivre les renouvellements de baux", "Track lease renewals", "/documents-storage"),),
        connectors=("google_calendar", "quickbooks", "xero", "stripe"),
        recommended_modules=("crm", "accounting", "ocr"),
        automations_fr=("Alertes sur variations financières",),
        automations_en=("Alerts on financial variances",),
        capabilities_fr=("Gestion documentaire et suivi CRM des locataires",),
        capabilities_en=("Document management and tenant CRM tracking",),
        limitations_fr=("Connecteurs spécialisés Yardi/MRI non intégrés.",),
        limitations_en=("Specialized Yardi/MRI connectors are not yet integrated.",),
    ),
    "property_management": SectorProfileTemplate(
        sector_code="property_management",
        label_fr="Gestion immobilière",
        label_en="Property Management",
        subtitle_fr="Entretien des immeubles, demandes locataires, occupation et revenus.",
        subtitle_en="Building maintenance, tenant requests, occupancy and revenues.",
        main_activities_fr=("Gestion locative quotidienne", "Suivi des entretiens et fournisseurs", "Suivi des loyers"),
        main_activities_en=("Daily rental management", "Maintenance and vendor tracking", "Rent tracking"),
        tabs=(
            _overview_tab("Vue d'ensemble locative et maintenance.", "Rental and maintenance overview."),
            _sector_tab("properties", "Immeubles", "Properties", "building-2", "Parc immobilier géré et dossiers.", "Managed properties and files."),
            _sector_tab("leases", "Locations", "Leases", "file-text", "Locataires et demandes actives.", "Tenants and active inquiries.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("maintenance", "Entretien", "Maintenance", "wrench", "Suivi des interventions et demandes.", "Maintenance requests and work orders."),
            _profitability_tab("Revenus & charges", "Revenues & expenses"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Locataires actifs", "Active tenants", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Interventions planifiées", "Scheduled visits", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Loyers enregistrés", "Recorded rents", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("units", "Unités", "Units", "building-2", "/documents-storage"), BusinessObjectDef("requests", "Demandes", "Requests", "wrench", "/crm")),
        daily_processes=(DailyProcessDef("interventions", "Planifier les interventions", "Schedule maintenance", "/crm?tab=appointments"),),
        connectors=("google_calendar", "quickbooks", "stripe"),
        recommended_modules=("crm", "accounting", "ocr", "voice"),
        automations_fr=("Rappels de visites et suivis locataires",),
        automations_en=("Visit reminders and tenant follow-ups",),
        capabilities_fr=("CRM locataires et coffre documentaire",),
        capabilities_en=("Tenant CRM and document vault",),
        limitations_fr=("Portail locataire externe non activé.",),
        limitations_en=("External tenant portal not enabled.",),
    ),
    "restaurant": SectorProfileTemplate(
        sector_code="restaurant",
        label_fr="Restauration & alimentation",
        label_en="Restaurant & Food Service",
        subtitle_fr="Réservations, menus, approvisionnements et fréquentation en un seul espace.",
        subtitle_en="Reservations, menus, supplies and footfall in one unified workspace.",
        main_activities_fr=("Gestion des réservations et tables", "Performance des menus et commandes", "Suivi des approvisionnements", "Analyse de fréquentation"),
        main_activities_en=("Table and reservation management", "Menu and order performance", "Supply tracking", "Footfall analysis"),
        tabs=(
            _overview_tab("Commandes, réservations et alertes de service.", "Orders, reservations and service alerts."),
            _sector_tab("reservations", "Réservations", "Reservations", "calendar", "Agenda des réservations et capacité de salle.", "Reservation agenda and dining capacity.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            TabDef("menus", "Menus & ventes", "Menus & sales", "shopping-cart", "retail_commerce", "Articles populaires, ticket moyen et ventes.", "Popular items, average check and sales.", "retail_sales", retail_subtab="sales"),
            TabDef("supplies", "Approvisionnements", "Supplies", "boxes", "retail_commerce", "Stocks d'ingrédients et alertes de réapprovisionnement.", "Ingredient stocks and reorder alerts.", "retail_inventory", retail_subtab="inventory"),
            _sector_tab("footfall", "Fréquentation", "Footfall", "users", "Tendance d'affluence par période et service.", "Attendance trend by period and shift."),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_appointments", "Réservations", "Reservations", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Ventes totales", "Total sales", "SUM(order_total)", "analytics_sales_total", "currency", True),
            KpiDef("average_order_value", "Ticket moyen", "Average check", "sales_total / orders_count", "analytics_aov", "currency", True),
            KpiDef("orders_count", "Commandes", "Orders", "COUNT(orders)", "analytics_orders_count", "count", False),
        ),
        business_objects=(
            BusinessObjectDef("reservations", "Réservations", "Reservations", "calendar", "/crm?tab=appointments"),
            BusinessObjectDef("menus", "Menus & articles", "Menus & items", "utensils", "/enterprise-intelligence?tab=menus"),
            BusinessObjectDef("supplies", "Approvisionnements", "Supplies", "boxes", "/enterprise-intelligence?tab=supplies"),
        ),
        daily_processes=(
            DailyProcessDef("service_check", "Vérifier les réservations du service", "Check shift reservations", "/crm?tab=appointments"),
            DailyProcessDef("stock_check", "Contrôler les stocks clés", "Check key ingredient stock", "/enterprise-intelligence?tab=supplies"),
        ),
        connectors=("toast", "lightspeed_restaurant", "touchbistro", "square", "google_calendar"),
        recommended_modules=("crm", "retail", "voice", "accounting"),
        automations_fr=("Alertes de stock et variation de ventes", "Rappels de réservations CRM"),
        automations_en=("Stock and sales variance alerts", "CRM reservation reminders"),
        capabilities_fr=("Suivi réservations CRM et ventes POS importées",),
        capabilities_en=("CRM reservation tracking and imported POS sales",),
        limitations_fr=("Toast, Lightspeed Restaurant et TouchBistro exigent un partenariat API.",),
        limitations_en=("Toast, Lightspeed Restaurant and TouchBistro require partner API access.",),
    ),
    "construction": SectorProfileTemplate(
        sector_code="construction",
        label_fr="Construction & rénovation",
        label_en="Construction & Renovation",
        subtitle_fr="Chantiers, projets, matériaux, échéances et coûts suivis au même endroit.",
        subtitle_en="Job sites, projects, materials, deadlines and costs tracked in one place.",
        main_activities_fr=("Planification et suivi de chantiers", "Suivi des devis, factures et matériaux", "Respect des échéances et jalons"),
        main_activities_en=("Job-site planning and tracking", "Quotes, invoices and materials tracking", "Deadline and milestone tracking"),
        tabs=(
            _overview_tab("Avancement des chantiers, coûts et échéances prioritaires.", "Site progress, costs and priority deadlines."),
            _sector_tab("sites", "Chantiers", "Job sites", "hard-hat", "Sites actifs, adresses autorisées et suivi terrain.", "Active sites, authorized addresses and field tracking."),
            _sector_tab("projects", "Projets", "Projects", "folder-kanban", "Dossiers projets, contrats clients et avancement.", "Project files, client contracts and progress.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("materials", "Matériaux", "Materials", "boxes", "Bons de commande, OCR factures fournisseurs et stocks.", "Purchase orders, supplier invoice OCR and stock.", target_route="/documents-storage"),
            _sector_tab("deadlines", "Échéances", "Deadlines", "clock", "Jalons clés, rendez-vous chantier et retards à anticiper.", "Key milestones, site appointments and delays.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _profitability_tab("Budget & marges", "Budget & margins"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Clients & donneurs d'ordre", "Clients & owners", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Visites / jalons planifiés", "Scheduled milestones", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Facturation enregistrée", "Recorded billing", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
            KpiDef("datasets_count", "Registres chantier", "Site registries", "COUNT(datasets)", "datasets_count", "count", False),
        ),
        business_objects=(
            BusinessObjectDef("sites", "Chantiers", "Job sites", "hard-hat", "/documents-storage"),
            BusinessObjectDef("invoices", "Factures matériaux (OCR)", "Material invoices (OCR)", "file-text", "/documents-storage"),
            BusinessObjectDef("clients", "Clients", "Clients", "users", "/crm"),
        ),
        daily_processes=(
            DailyProcessDef("upload_receipts", "Numériser les factures matériaux", "Scan material invoices", "/documents-storage"),
            DailyProcessDef("site_schedule", "Confirmer les visites chantier", "Confirm site visits", "/crm?tab=appointments"),
        ),
        connectors=("quickbooks", "sage", "xero", "google_calendar"),
        recommended_modules=("crm", "ocr", "accounting", "voice"),
        automations_fr=("Extraction OCR des factures fournisseurs", "Alertes proactives sur dépassement de coûts"),
        automations_en=("OCR extraction of supplier invoices", "Proactive cost-overrun alerts"),
        capabilities_fr=("Centralisation documentaire, CRM et suivi financier",),
        capabilities_en=("Document centralization, CRM and financial tracking",),
        limitations_fr=("Les connecteurs chantier spécialisés (Procore, Buildertrend) ne sont pas encore intégrés.",),
        limitations_en=("Specialized construction connectors (Procore, Buildertrend) are not yet integrated.",),
    ),
    "medical": SectorProfileTemplate(
        sector_code="medical",
        label_fr="Santé & cliniques",
        label_en="Healthcare & Clinics",
        subtitle_fr="Activité administrative, rendez-vous, services et capacité — zéro décision clinique.",
        subtitle_en="Administrative activity, appointments, services and capacity — zero clinical decisions.",
        main_activities_fr=("Gestion administrative des rendez-vous", "Organisation des services et horaires", "Suivi de la capacité d'accueil"),
        main_activities_en=("Administrative appointment management", "Service and schedule organization", "Reception capacity tracking"),
        tabs=(
            _overview_tab("Vue administrative de l'activité et de la capacité.", "Administrative overview of activity and capacity."),
            _sector_tab("activity", "Activité", "Activity", "activity", "Indicateurs administratifs globaux (aucune donnée clinique).", "High-level administrative metrics (no clinical data)."),
            _sector_tab("appointments", "Rendez-vous", "Appointments", "calendar", "Agenda administratif des rendez-vous et présences.", "Administrative appointment agenda and attendance.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _sector_tab("services", "Services", "Services", "briefcase", "Organisation des services offerts et créneaux.", "Offered services and time-slot organization."),
            _sector_tab("capacity", "Capacité", "Capacity", "gauge", "Charge administrative et créneaux disponibles.", "Administrative load and available slots."),
            _alerts_tab("Annulations, créneaux libres et alertes administratives.", "Cancellations, open slots and administrative alerts."),
        ),
        kpis=(
            KpiDef("crm_appointments", "Rendez-vous planifiés", "Scheduled appointments", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("crm_clients", "Dossiers administratifs", "Administrative records", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("sales_total", "Facturation administrative", "Administrative billing", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(
            BusinessObjectDef("appointments", "Rendez-vous", "Appointments", "calendar", "/crm?tab=appointments"),
            BusinessObjectDef("records", "Documents administratifs", "Admin documents", "file-text", "/documents-storage"),
        ),
        daily_processes=(DailyProcessDef("agenda", "Confirmer l'agenda du jour", "Confirm daily agenda", "/crm?tab=appointments"),),
        connectors=("google_calendar", "outlook_calendar", "quickbooks"),
        recommended_modules=("crm", "voice", "ocr"),
        automations_fr=("Rappels de rendez-vous et détection de créneaux vides",),
        automations_en=("Appointment reminders and open-slot detection",),
        capabilities_fr=("Gestion strictement administrative et calendrier",),
        capabilities_en=("Strictly administrative scheduling and operations",),
        limitations_fr=("Aucun diagnostic, recommandation clinique ni accès aux dossiers médicaux électroniques (DME).",),
        limitations_en=("No diagnosis, clinical advice or EHR/EMR access.",),
    ),
    "pharmacy": SectorProfileTemplate(
        sector_code="pharmacy",
        label_fr="Pharmacie",
        label_en="Pharmacy",
        subtitle_fr="Inventaire, file administrative de préparation et conformité humaine obligatoire.",
        subtitle_en="Inventory, administrative prep queue and mandatory human review.",
        main_activities_fr=("Inventaire pharmaceutique (prototype synthétique)", "File administrative de préparation des ordonnances", "Contrôle humain obligatoire par un pharmacien"),
        main_activities_en=("Pharmacy inventory (synthetic prototype)", "Administrative prescription prep queue", "Mandatory pharmacist human review"),
        tabs=(
            _overview_tab("Vue administrative pharmacie et files à valider.", "Administrative pharmacy overview and queues pending review."),
            _sector_tab("inventory", "Inventaire", "Inventory", "boxes", "Articles en stock et comptages assistés à valider humainement.", "Stock items and assisted counts requiring human confirmation.", kind="pharmacy_ops", binding="pharmacy_inventory", target_route="/workspace/pharmacy"),
            _sector_tab("prep_queue", "File de préparation", "Prep queue", "clipboard-list", "Suivi administratif sans décision clinique.", "Administrative workflow without clinical decisions.", kind="pharmacy_ops", binding="pharmacy_prep_queue", target_route="/workspace/pharmacy"),
            _sector_tab("compliance", "Conformité", "Compliance", "shield", "Garde-fous et validations humaines obligatoires.", "Safety guardrails and mandatory human validations.", target_route="/workspace/pharmacy"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("pharmacy_items", "Articles suivis", "Tracked items", "COUNT(pharmacy_inventory_items)", "pharmacy_items_count", "count", False),
            KpiDef("pharmacy_pending_counts", "Comptages à valider", "Counts pending review", "COUNT(pending_human_review)", "pharmacy_pending_counts", "count", False),
            KpiDef("pharmacy_prep_tasks", "File de préparation", "Prep queue tasks", "COUNT(pharmacy_prep_tasks)", "pharmacy_prep_tasks_count", "count", False),
        ),
        business_objects=(
            BusinessObjectDef("inventory", "Inventaire prototype", "Prototype inventory", "boxes", "/workspace/pharmacy"),
            BusinessObjectDef("prep", "File administrative", "Admin prep queue", "clipboard-list", "/workspace/pharmacy"),
        ),
        daily_processes=(DailyProcessDef("review", "Valider les comptages en attente", "Review pending counts", "/workspace/pharmacy"),),
        connectors=("pos", "quickbooks", "xero"),
        recommended_modules=("retail", "crm", "ocr", "voice"),
        automations_fr=("Alerte de validation humaine requise avant ajustement",),
        automations_en=("Human validation alert required before any adjustment",),
        capabilities_fr=("Prototype administratif isolé et traçable",),
        capabilities_en=("Isolated, auditable administrative prototype",),
        limitations_fr=("Interdiction absolue de diagnostic, choix de médicament, calcul de posologie ou délivrance automatique.", "Utilisez exclusivement des données synthétiques dans le prototype."),
        limitations_en=("Strictly no diagnosis, drug selection, dosage calculation or automatic dispensing.", "Use synthetic data only in the prototype."),
    ),
    "legal": SectorProfileTemplate(
        sector_code="legal",
        label_fr="Juridique & cabinets",
        label_en="Legal & Law Firms",
        subtitle_fr="Dossiers, mandats, échéances et honoraires réservés aux rôles autorisés.",
        subtitle_en="Cases, mandates, deadlines and fees scoped to authorized roles.",
        main_activities_fr=("Ouverture et suivi des dossiers clients", "Gestion des mandats et pièces OCR", "Suivi des échéances procédurales et honoraires"),
        main_activities_en=("Client case tracking", "Mandates and OCR document review", "Deadline and fee tracking"),
        tabs=(
            _overview_tab("Portefeuille de dossiers, échéances et alertes.", "Case portfolio, deadlines and alerts."),
            _sector_tab("cases", "Dossiers", "Cases", "briefcase", "Dossiers actifs et documents classés.", "Active cases and classified documents.", target_route="/documents-storage"),
            _sector_tab("mandates", "Mandats", "Mandates", "file-text", "Clients, mandats et contrats signés.", "Clients, mandates and signed contracts.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("deadlines", "Échéances", "Deadlines", "clock", "Audiences, rendez-vous et rappels critiques.", "Hearings, appointments and critical reminders.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _profitability_tab("Honoraires", "Fees", "Honoraires facturés et encaissements autorisés.", "Authorized billed fees and collections."),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Clients & mandants", "Clients & mandates", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Échéances / audiences", "Deadlines / meetings", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Honoraires enregistrés", "Recorded fees", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
            KpiDef("datasets_count", "Registres juridiques", "Legal registries", "COUNT(datasets)", "datasets_count", "count", False),
        ),
        business_objects=(
            BusinessObjectDef("cases", "Dossiers", "Cases", "briefcase", "/documents-storage"),
            BusinessObjectDef("clients", "Clients", "Clients", "users", "/crm"),
            BusinessObjectDef("deadlines", "Échéances", "Deadlines", "clock", "/crm?tab=appointments"),
        ),
        daily_processes=(DailyProcessDef("deadlines", "Vérifier les échéances à venir", "Check upcoming deadlines", "/crm?tab=appointments"),),
        connectors=("google_calendar", "outlook_calendar", "quickbooks", "xero", "stripe"),
        recommended_modules=("legal", "crm", "ocr", "accounting"),
        automations_fr=("Rappels d'échéances CRM", "Indexation documentaire OCR"),
        automations_en=("CRM deadline reminders", "OCR document indexing"),
        capabilities_fr=("Gestion confidentielle des dossiers, clients et contrats",),
        capabilities_en=("Confidential case, client and contract management",),
        limitations_fr=("L'IA ne fournit jamais de conseil juridique contraignant sans validation d'un professionnel.",),
        limitations_en=("AI never provides binding legal advice without human lawyer review.",),
    ),
    "agriculture": SectorProfileTemplate(
        sector_code="agriculture",
        label_fr="Agriculture & agroalimentaire",
        label_en="Agriculture & Agribusiness",
        subtitle_fr="Cultures, production, équipements et rendement suivis selon vos registres.",
        subtitle_en="Crops, production, equipment and yield tracked from your registries.",
        main_activities_fr=("Suivi des parcelles et cultures", "Registres de production et récoltes", "Entretien des équipements agricoles", "Analyse des coûts et rendements"),
        main_activities_en=("Field and crop tracking", "Production and harvest registries", "Equipment maintenance", "Cost and yield analysis"),
        tabs=(
            _overview_tab("Vue d'ensemble de l'exploitation et alertes saisonnières.", "Farm overview and seasonal alerts."),
            _sector_tab("crops", "Cultures", "Crops", "sprout", "Registres de parcelles, variétés et saisons.", "Field, variety and seasonal registries."),
            _sector_tab("production", "Production", "Production", "factory", "Volumes récoltés et lots documentés.", "Harvest volumes and documented batches."),
            _sector_tab("equipment", "Équipements", "Equipment", "wrench", "Inventaire matériel et entretiens planifiés.", "Equipment inventory and planned maintenance."),
            _sector_tab("yield", "Rendement", "Yield", "trending-up", "Comparaison historique des rendements et coûts.", "Historical yield and cost comparison.", allowed=("owner_executive", "operations_manager", "accountant_finance")),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("datasets_count", "Registres agricoles", "Farm registries", "COUNT(datasets)", "datasets_count", "count", False),
            KpiDef("sales_total", "Ventes de production", "Production sales", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
            KpiDef("orders_count", "Lots / expéditions", "Lots / shipments", "COUNT(orders)", "analytics_orders_count", "count", False),
        ),
        business_objects=(BusinessObjectDef("crops", "Cultures & parcelles", "Crops & fields", "sprout", "/documents-storage"), BusinessObjectDef("equipment", "Équipements", "Equipment", "wrench", "/documents-storage")),
        daily_processes=(DailyProcessDef("import_harvest", "Importer un registre de récolte", "Import harvest registry", "/documents-storage"),),
        connectors=("quickbooks", "xero", "stripe"),
        recommended_modules=("accounting", "ocr", "retail", "hr"),
        automations_fr=("Alertes sur variations de volumes ou coûts d'intrants",),
        automations_en=("Alerts on volume or input-cost variations",),
        capabilities_fr=("Analyse des registres CSV/Excel et suivi financier",),
        capabilities_en=("CSV/Excel registry analysis and financial tracking",),
        limitations_fr=("Les capteurs IoT agricoles et stations météo exigent un connecteur externe.",),
        limitations_en=("Agricultural IoT sensors and weather stations require an external connector.",),
    ),
    "manufacturing": SectorProfileTemplate(
        sector_code="manufacturing",
        label_fr="Industrie & fabrication",
        label_en="Manufacturing & Industry",
        subtitle_fr="Production, maintenance, qualité et équipements consolidés.",
        subtitle_en="Production, maintenance, quality and equipment consolidated.",
        main_activities_fr=("Planification et suivi de production", "Maintenance préventive des équipements", "Contrôle qualité des lots"),
        main_activities_en=("Production planning and tracking", "Preventive equipment maintenance", "Batch quality control"),
        tabs=(
            _overview_tab("Vue d'ensemble usine, qualité et priorités.", "Plant overview, quality and priorities."),
            _sector_tab("production", "Production", "Production", "factory", "Ordres de fabrication et cadence issue de vos sources.", "Work orders and throughput from your sources."),
            _sector_tab("maintenance", "Maintenance", "Maintenance", "wrench", "Suivi des entretiens et arrêts planifiés.", "Maintenance tracking and planned downtime."),
            _sector_tab("quality", "Qualité", "Quality", "shield", "Contrôles de lots, conformité et anomalies.", "Batch inspections, compliance and anomalies."),
            _sector_tab("equipment", "Équipements", "Equipment", "cpu", "Parc machines et documentation technique.", "Machine fleet and technical documentation."),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("datasets_count", "Rapports de production", "Production reports", "COUNT(datasets)", "datasets_count", "count", False),
            KpiDef("orders_count", "Ordres enregistrés", "Recorded orders", "COUNT(orders)", "analytics_orders_count", "count", False),
            KpiDef("sales_total", "Valeur de production vendue", "Sold production value", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("orders", "Ordres de fabrication", "Work orders", "factory", "/documents-storage"), BusinessObjectDef("quality", "Rapports qualité", "Quality reports", "shield", "/documents-storage")),
        daily_processes=(DailyProcessDef("quality_check", "Importer les contrôles qualité du lot", "Import batch quality checks", "/documents-storage"),),
        connectors=("odoo", "sap", "quickbooks", "xero"),
        recommended_modules=("retail", "ocr", "accounting", "hr"),
        automations_fr=("Détection d'écarts sur cadences et volumes importés",),
        automations_en=("Variance detection on imported throughput and volumes",),
        capabilities_fr=("Analyse des lots importés, documents techniques OCR et finance",),
        capabilities_en=("Imported batch analytics, OCR technical docs and finance",),
        limitations_fr=("Les flux SCADA/MES temps réel ne sont pas connectés nativement.",),
        limitations_en=("Real-time SCADA/MES feeds are not natively connected.",),
    ),
    "media_journalism": SectorProfileTemplate(
        sector_code="media_journalism",
        label_fr="Journalisme & médias",
        label_en="Journalism & Media",
        subtitle_fr="Publications, reportages, audience et échéances éditoriales.",
        subtitle_en="Publications, reporting assignments, audience and editorial deadlines.",
        main_activities_fr=("Planification des publications et articles", "Coordination des reportages et équipes", "Suivi de l'audience et des sources", "Respect des échéances de bouclage"),
        main_activities_en=("Publication and article planning", "Reporting assignment coordination", "Audience and source tracking", "Editorial deadline tracking"),
        tabs=(
            _overview_tab("Salle de rédaction, bouclages et alertes éditoriales.", "Newsroom overview, deadlines and editorial alerts."),
            _sector_tab("publications", "Publications", "Publications", "newspaper", "Articles, numéros et livrables éditoriaux.", "Articles, issues and editorial deliverables.", target_route="/documents-storage"),
            _sector_tab("reports", "Reportages", "Reports", "file-text", "Sujets assignés, interviews et dossiers documentaires.", "Assigned stories, interviews and documentary files.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("audience", "Audience", "Audience", "bar-chart-3", "Performance des contenus importée depuis vos sources.", "Content performance imported from your sources."),
            _sector_tab("deadlines", "Échéances", "Deadlines", "clock", "Calendrier de bouclage et rendez-vous sources.", "Editorial deadlines and source interviews.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("datasets_count", "Rapports d'audience", "Audience reports", "COUNT(datasets)", "datasets_count", "count", False),
            KpiDef("crm_appointments", "Entrevues / bouclages", "Interviews / deadlines", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Revenus médias / pub", "Media / ad revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("articles", "Dossiers & publications", "Stories & publications", "newspaper", "/documents-storage"), BusinessObjectDef("sources", "Contacts & sources", "Contacts & sources", "users", "/crm")),
        daily_processes=(DailyProcessDef("deadlines", "Vérifier les bouclages du jour", "Check today's deadlines", "/crm?tab=appointments"),),
        connectors=("google_calendar", "outlook_calendar", "stripe", "quickbooks"),
        recommended_modules=("media", "crm", "ocr", "marketing"),
        automations_fr=("Rappels de bouclage et alertes de variation d'audience",),
        automations_en=("Deadline reminders and audience variance alerts",),
        capabilities_fr=("Gestion éditoriale, calendrier d'entrevues et coffre média",),
        capabilities_en=("Editorial workflow, interview calendar and media vault",),
        limitations_fr=("Les statistiques CMS temps réel (WordPress, GA4) nécessitent un connecteur ou import CSV.",),
        limitations_en=("Real-time CMS stats (WordPress, GA4) require a connector or CSV import.",),
    ),
    "hospitality": SectorProfileTemplate(
        sector_code="hospitality",
        label_fr="Hôtellerie & hébergement",
        label_en="Hospitality & Lodging",
        subtitle_fr="Réservations, chambres, taux d'occupation et satisfaction client.",
        subtitle_en="Reservations, rooms, occupancy rate and guest satisfaction.",
        main_activities_fr=("Gestion des réservations et arrivées/départs", "Suivi des chambres et occupation", "Suivi de la satisfaction client"),
        main_activities_en=("Reservations and check-in/out", "Room and occupancy tracking", "Guest satisfaction tracking"),
        tabs=(
            _overview_tab("Arrivées du jour, occupation et alertes.", "Today's arrivals, occupancy and alerts."),
            _sector_tab("reservations", "Réservations", "Reservations", "calendar", "Réservations clients, arrivées et départs.", "Guest bookings, check-ins and check-outs.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _sector_tab("rooms", "Chambres", "Rooms", "bed", "Unités disponibles, entretien et statut opérationnel.", "Available units, housekeeping and operational status."),
            _sector_tab("occupancy", "Occupation", "Occupancy", "pie-chart", "Taux d'occupation issu des données importées.", "Occupancy rate from imported data."),
            _sector_tab("satisfaction", "Satisfaction", "Satisfaction", "star", "Retours clients et alertes de qualité de service.", "Guest feedback and service quality alerts."),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_appointments", "Réservations planifiées", "Scheduled bookings", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("crm_clients", "Clients / voyageurs", "Guests / clients", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("sales_total", "Revenus hébergement", "Lodging revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("bookings", "Réservations", "Bookings", "calendar", "/crm?tab=appointments"), BusinessObjectDef("guests", "Clients", "Guests", "users", "/crm")),
        daily_processes=(DailyProcessDef("arrivals", "Préparer les arrivées du jour", "Prepare today's arrivals", "/crm?tab=appointments"),),
        connectors=("google_calendar", "stripe", "quickbooks", "xero"),
        recommended_modules=("crm", "voice", "accounting", "marketing"),
        automations_fr=("Rappels de séjour et suivi CRM",),
        automations_en=("Stay reminders and CRM follow-up",),
        capabilities_fr=("Gestion réservations CRM et suivi financier",),
        capabilities_en=("CRM booking management and financial tracking",),
        limitations_fr=("Les PMS hôteliers (Opera, Cloudbeds) ne sont pas encore intégrés nativement.",),
        limitations_en=("Hotel PMS systems (Opera, Cloudbeds) are not yet natively integrated.",),
    ),
    "consulting": SectorProfileTemplate(
        sector_code="consulting",
        label_fr="Services professionnels & conseil",
        label_en="Professional Services & Consulting",
        subtitle_fr="Missions, clients, projets et performance opérationnelle.",
        subtitle_en="Engagements, clients, projects and operational performance.",
        main_activities_fr=("Gestion des missions et projets clients", "Relation client et rendez-vous", "Suivi des performances et facturation"),
        main_activities_en=("Client engagement and project delivery", "Client relationship and scheduling", "Performance and billing tracking"),
        tabs=(
            _overview_tab("Vue d'ensemble des missions, clients et revenus.", "Overview of engagements, clients and revenue."),
            _sector_tab("missions", "Missions", "Engagements", "briefcase", "Mandats en cours, livrables et responsables.", "Active engagements, deliverables and owners."),
            _sector_tab("clients", "Clients", "Clients", "users", "Portefeuille clients et rendez-vous.", "Client portfolio and meetings.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("projects", "Projets", "Projects", "folder-kanban", "Avancement des projets et échéances.", "Project progress and deadlines.", target_route="/documents-storage"),
            _profitability_tab("Performance", "Performance", "Facturation, marges et rendement des missions.", "Engagement billing, margins and performance."),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Clients actifs", "Active clients", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Rendez-vous planifiés", "Scheduled meetings", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Honoraires / revenus", "Fees / revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("clients", "Clients", "Clients", "users", "/crm"), BusinessObjectDef("deliverables", "Livrables", "Deliverables", "file-text", "/documents-storage")),
        daily_processes=(DailyProcessDef("meetings", "Consulter l'agenda client", "Review client agenda", "/crm?tab=appointments"),),
        connectors=("google_calendar", "outlook_calendar", "quickbooks", "xero", "stripe"),
        recommended_modules=("crm", "accounting", "ocr", "voice"),
        automations_fr=("Alertes proactives sur variation d'honoraires",),
        automations_en=("Proactive fee variance alerts",),
        capabilities_fr=("CRM, facturation, contrats et suivi des projets",),
        capabilities_en=("CRM, billing, contracts and project tracking",),
        limitations_fr=("Suivi des feuilles de temps avancé non activé dans ce module.",),
        limitations_en=("Advanced timesheet tracking is not enabled in this module.",),
    ),
    "auto": SectorProfileTemplate(
        sector_code="auto",
        label_fr="Garages & automobile",
        label_en="Automotive & Garages",
        subtitle_fr="Ordres de réparation, pièces, rendez-vous atelier et revenus.",
        subtitle_en="Work orders, parts, shop appointments and revenues.",
        main_activities_fr=("Planification atelier et rendez-vous", "Suivi des ordres de réparation", "Gestion des pièces et fournisseurs"),
        main_activities_en=("Shop scheduling and appointments", "Work order tracking", "Parts and supplier management"),
        tabs=(
            _overview_tab("Charge atelier, rendez-vous et alertes du jour.", "Shop load, appointments and daily alerts."),
            _sector_tab("work_orders", "Ordres de réparation", "Work orders", "wrench", "Réparations ouvertes, devis et livrables.", "Open repairs, estimates and handoffs."),
            TabDef("parts", "Pièces", "Parts", "boxes", "retail_commerce", "Stock de pièces détachées et alertes.", "Spare parts stock and alerts.", "retail_inventory", retail_subtab="inventory"),
            _sector_tab("appointments", "Rendez-vous", "Appointments", "calendar", "Agenda de l'atelier et clients.", "Shop agenda and customers.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _profitability_tab("Revenus", "Revenues"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_appointments", "Rendez-vous atelier", "Shop appointments", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Ventes atelier & pièces", "Shop & parts sales", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
            KpiDef("orders_count", "Ordres facturés", "Billed orders", "COUNT(orders)", "analytics_orders_count", "count", False),
        ),
        business_objects=(BusinessObjectDef("appointments", "Rendez-vous atelier", "Shop appointments", "calendar", "/crm?tab=appointments"), BusinessObjectDef("parts", "Pièces", "Parts", "boxes", "/enterprise-intelligence?tab=parts")),
        daily_processes=(DailyProcessDef("agenda", "Confirmer l'agenda de l'atelier", "Confirm shop agenda", "/crm?tab=appointments"),),
        connectors=("square", "quickbooks", "google_calendar"),
        recommended_modules=("crm", "voice", "ocr", "accounting"),
        automations_fr=("Rappels clients atelier",),
        automations_en=("Shop customer reminders",),
        capabilities_fr=("Rendez-vous atelier, CRM et facturation",),
        capabilities_en=("Shop scheduling, CRM and billing",),
        limitations_fr=("Les DMS automobiles (Reynolds, Tekion) ne sont pas intégrés.",),
        limitations_en=("Automotive DMS tools (Reynolds, Tekion) are not integrated.",),
    ),
    "education": SectorProfileTemplate(
        sector_code="education",
        label_fr="Éducation & formation",
        label_en="Education & Training",
        subtitle_fr="Cours, apprenants, sessions planifiées et capacité.",
        subtitle_en="Courses, learners, scheduled sessions and capacity.",
        main_activities_fr=("Gestion des programmes et cours", "Suivi des inscriptions et cohortes", "Planification des sessions"),
        main_activities_en=("Program and course management", "Enrollment and cohort tracking", "Session scheduling"),
        tabs=(
            _overview_tab("Vue d'ensemble des sessions, inscriptions et capacité.", "Overview of sessions, enrollments and capacity."),
            _sector_tab("courses", "Cours & programmes", "Courses", "book-open", "Catalogue des formations et documents pédagogiques.", "Course catalog and training documents."),
            _sector_tab("learners", "Apprenants", "Learners", "users", "Contacts, inscriptions et suivi CRM.", "Contacts, enrollments and CRM tracking.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("sessions", "Sessions", "Sessions", "calendar", "Calendrier des cours et ateliers.", "Class and workshop calendar.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _sector_tab("capacity", "Capacité", "Capacity", "gauge", "Taux de remplissage issu des registres.", "Fill rate from registries."),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Apprenants / contacts", "Learners / contacts", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Sessions planifiées", "Scheduled sessions", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Inscriptions facturées", "Billed tuition", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("sessions", "Sessions", "Sessions", "calendar", "/crm?tab=appointments"), BusinessObjectDef("learners", "Apprenants", "Learners", "users", "/crm")),
        daily_processes=(DailyProcessDef("sessions", "Vérifier les sessions du jour", "Check today's sessions", "/crm?tab=appointments"),),
        connectors=("google_calendar", "outlook_calendar", "stripe", "quickbooks"),
        recommended_modules=("crm", "marketing", "voice", "ocr"),
        automations_fr=("Rappels de session",),
        automations_en=("Session reminders",),
        capabilities_fr=("Calendrier, inscriptions CRM et coffre documentaire",),
        capabilities_en=("Calendar, CRM enrollment and document vault",),
        limitations_fr=("Un LMS complet (devoirs, notes) n'est pas inclus.",),
        limitations_en=("A full LMS (assignments, grades) is not included.",),
    ),
    "beauty": SectorProfileTemplate(
        sector_code="beauty",
        label_fr="Beauté, coiffure & bien-être",
        label_en="Beauty, Hair & Wellness",
        subtitle_fr="Rendez-vous, services, fidélisation client et ventes.",
        subtitle_en="Appointments, services, client retention and sales.",
        main_activities_fr=("Agenda des rendez-vous salon", "Catalogue des services et ventes produits", "Fidélisation client"),
        main_activities_en=("Salon appointment agenda", "Services catalog and product sales", "Client retention"),
        tabs=(
            _overview_tab("Rendez-vous du jour, ventes et alertes salon.", "Today's appointments, sales and salon alerts."),
            _sector_tab("appointments", "Rendez-vous", "Appointments", "calendar", "Agenda salon et confirmations clients.", "Salon agenda and client confirmations.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _sector_tab("services", "Services", "Services", "sparkles", "Prestations offertes et performance.", "Offered services and performance."),
            _sector_tab("clients", "Clients", "Clients", "users", "Historique des visites et fidélité.", "Visit history and loyalty.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _profitability_tab("Revenus", "Revenues"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_appointments", "Rendez-vous planifiés", "Scheduled appointments", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("crm_clients", "Clients fidèles", "Clients", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("sales_total", "Revenus enregistrés", "Recorded revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("bookings", "Rendez-vous", "Appointments", "calendar", "/crm?tab=appointments"), BusinessObjectDef("clients", "Clients", "Clients", "users", "/crm")),
        daily_processes=(DailyProcessDef("agenda", "Confirmer les rendez-vous du jour", "Confirm today's bookings", "/crm?tab=appointments"),),
        connectors=("square", "google_calendar", "stripe"),
        recommended_modules=("crm", "voice", "marketing"),
        automations_fr=("Rappels de rendez-vous et alertes créneaux libres",),
        automations_en=("Appointment reminders and open-slot alerts",),
        capabilities_fr=("Réservation CRM, suivi client et encaissements importés",),
        capabilities_en=("CRM booking, client tracking and imported payments",),
        limitations_fr=("Connecteurs spécialisés salon (Fresha, Booksy) non intégrés.",),
        limitations_en=("Specialized salon connectors (Fresha, Booksy) are not integrated.",),
    ),
    "it_services": SectorProfileTemplate(
        sector_code="it_services",
        label_fr="Services TI & SaaS",
        label_en="IT Services & SaaS",
        subtitle_fr="Projets, demandes clients, portefeuille et revenus récurrents.",
        subtitle_en="Projects, client tickets, portfolio and recurring revenue.",
        main_activities_fr=("Livraison de projets logiciels/TI", "Support et suivi des demandes clients", "Suivi des contrats et revenus"),
        main_activities_en=("Software/IT project delivery", "Customer support and ticket tracking", "Contract and revenue tracking"),
        tabs=(
            _overview_tab("Vue d'ensemble des projets, clients et revenus.", "Overview of projects, clients and revenues."),
            _sector_tab("projects", "Projets", "Projects", "folder-kanban", "Livraisons techniques, jalons et documents.", "Technical deliveries, milestones and docs."),
            _sector_tab("tickets", "Demandes", "Tickets", "clipboard-list", "Demandes clients et suivis ouverts.", "Client requests and open follow-ups.", kind="crm_appointments", binding="crm_appointments", target_route="/crm"),
            _sector_tab("clients", "Clients", "Clients", "users", "Comptes clients et contrats actifs.", "Customer accounts and active contracts.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _profitability_tab("Revenus", "Revenues"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Comptes clients", "Client accounts", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("datasets_count", "Sources connectées", "Connected sources", "COUNT(datasets)", "datasets_count", "count", False),
            KpiDef("sales_total", "Revenus enregistrés", "Recorded revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("clients", "Comptes clients", "Client accounts", "users", "/crm"), BusinessObjectDef("docs", "Documentation", "Documentation", "file-text", "/documents-storage")),
        daily_processes=(DailyProcessDef("triage", "Suivre les rendez-vous clients", "Review client meetings", "/crm?tab=appointments"),),
        connectors=("stripe", "quickbooks", "xero", "google_calendar"),
        recommended_modules=("crm", "accounting", "marketing", "ocr"),
        automations_fr=("Alertes sur variations de revenus et renouvellements",),
        automations_en=("Alerts on revenue variances and renewals",),
        capabilities_fr=("CRM B2B, facturation et analytics",),
        capabilities_en=("B2B CRM, billing and analytics",),
        limitations_fr=("Connecteurs Jira/Linear/GitHub client non intégrés dans cette vue.",),
        limitations_en=("Client Jira/Linear/GitHub connectors are not integrated in this view.",),
    ),
    "finance": SectorProfileTemplate(
        sector_code="finance",
        label_fr="Finance & comptabilité",
        label_en="Finance & Accounting",
        subtitle_fr="Mandats, clients, échéances fiscales et honoraires.",
        subtitle_en="Engagements, clients, tax deadlines and fees.",
        main_activities_fr=("Gestion des dossiers comptables et fiscaux", "Suivi des échéances déclaratives", "Suivi des honoraires"),
        main_activities_en=("Accounting and tax file management", "Filing deadline tracking", "Fee tracking"),
        tabs=(
            _overview_tab("Portefeuille de mandats, échéances et revenus.", "Engagement portfolio, deadlines and revenues."),
            _sector_tab("engagements", "Mandats", "Engagements", "briefcase", "Dossiers clients et clôtures en cours.", "Client files and active closings.", target_route="/accounting"),
            _sector_tab("clients", "Clients", "Clients", "users", "Organisations et contacts suivis.", "Organizations and contacts.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("deadlines", "Échéances", "Deadlines", "clock", "Échéances fiscales et rendez-vous.", "Tax deadlines and meetings.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _profitability_tab("Revenus", "Revenues"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Clients suivis", "Tracked clients", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Échéances planifiées", "Scheduled deadlines", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Honoraires enregistrés", "Recorded fees", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("ledger", "Comptabilité", "Accounting", "file-text", "/accounting"), BusinessObjectDef("clients", "Clients", "Clients", "users", "/crm")),
        daily_processes=(DailyProcessDef("tax", "Vérifier les déclarations fiscales", "Review tax filings", "/accounting?tab=tax"),),
        connectors=("quickbooks", "xero", "sage", "stripe"),
        recommended_modules=("accounting", "ocr", "crm", "voice"),
        automations_fr=("Alertes fiscales et rapprochements documentaires",),
        automations_en=("Tax alerts and document reconciliations",),
        capabilities_fr=("Grand Livre unique, OCR factures et CRM",),
        capabilities_en=("Unified ledger, invoice OCR and CRM",),
        limitations_fr=("La validation finale des déclarations relève toujours d'un professionnel habilité.",),
        limitations_en=("Final filing approval always remains with a licensed professional.",),
    ),
    "cleaning_services": SectorProfileTemplate(
        sector_code="cleaning_services",
        label_fr="Entretien & gestion d'installations",
        label_en="Cleaning & Facility Services",
        subtitle_fr="Interventions, équipes terrain, sites clients et contrats.",
        subtitle_en="Jobs, field teams, client sites and contracts.",
        main_activities_fr=("Planification des interventions terrain", "Affectation des équipes", "Suivi des contrats récurrents"),
        main_activities_en=("Field job scheduling", "Crew assignment", "Recurring contract tracking"),
        tabs=(
            _overview_tab("Vue opérationnelle des interventions et équipes.", "Operational overview of jobs and teams."),
            _sector_tab("interventions", "Interventions", "Jobs", "calendar", "Planning des visites et prestations.", "Visit and service schedule.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _sector_tab("teams", "Équipes", "Teams", "users", "Affectations terrain et horaires.", "Field assignments and schedules.", target_route="/hr"),
            _sector_tab("sites", "Sites clients", "Client sites", "building-2", "Sites desservis et consignes.", "Serviced sites and instructions.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _profitability_tab("Contrats & revenus", "Contracts & revenue"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_appointments", "Interventions planifiées", "Scheduled jobs", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("crm_clients", "Sites / clients", "Sites / clients", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("sales_total", "Revenus contrats", "Contract revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("jobs", "Interventions", "Jobs", "calendar", "/crm?tab=appointments"), BusinessObjectDef("teams", "Équipes", "Teams", "users", "/hr")),
        daily_processes=(DailyProcessDef("schedule", "Vérifier la tournée du jour", "Check today's jobs", "/crm?tab=appointments"),),
        connectors=("google_calendar", "quickbooks", "stripe"),
        recommended_modules=("crm", "hr", "accounting", "voice"),
        automations_fr=("Rappels de passage client",),
        automations_en=("Client visit reminders",),
        capabilities_fr=("Planification CRM, suivi RH et facturation",),
        capabilities_en=("CRM scheduling, HR tracking and billing",),
        limitations_fr=("Suivi GPS mobile d'équipe exige un outil externe dédié.",),
        limitations_en=("Live mobile crew GPS requires a dedicated external tool.",),
    ),
    "events": SectorProfileTemplate(
        sector_code="events",
        label_fr="Événementiel",
        label_en="Events & Productions",
        subtitle_fr="Événements, réservations, fournisseurs et revenus.",
        subtitle_en="Events, bookings, vendors and revenues.",
        main_activities_fr=("Planification des événements", "Gestion des réservations et clients", "Coordination des fournisseurs"),
        main_activities_en=("Event planning", "Bookings and client management", "Vendor coordination"),
        tabs=(
            _overview_tab("Calendrier événementiel et priorités.", "Event calendar and priorities."),
            _sector_tab("events", "Événements", "Events", "calendar", "Programmation, échéances et livrables.", "Programming, deadlines and deliverables.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _sector_tab("bookings", "Réservations", "Bookings", "users", "Clients, participants et confirmations.", "Clients, attendees and confirmations.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("vendors", "Fournisseurs", "Vendors", "truck", "Contrats, devis et factures OCR.", "Contracts, quotes and OCR invoices.", target_route="/documents-storage"),
            _profitability_tab("Revenus", "Revenues"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_appointments", "Événements planifiés", "Scheduled events", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("crm_clients", "Clients & partenaires", "Clients & partners", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("sales_total", "Revenus événements", "Event revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("events", "Événements", "Events", "calendar", "/crm?tab=appointments"), BusinessObjectDef("vendors", "Fournisseurs", "Vendors", "file-text", "/documents-storage")),
        daily_processes=(DailyProcessDef("timeline", "Contrôler les échéances à venir", "Check upcoming deadlines", "/crm?tab=appointments"),),
        connectors=("stripe", "google_calendar", "quickbooks"),
        recommended_modules=("crm", "marketing", "voice", "accounting"),
        automations_fr=("Rappels de jalons événementiels",),
        automations_en=("Event milestone reminders",),
        capabilities_fr=("Calendrier CRM, campagnes marketing et suivi budget",),
        capabilities_en=("CRM calendar, marketing campaigns and budget tracking",),
        limitations_fr=("La billetterie temps réel (Eventbrite) n'est pas intégrée nativement.",),
        limitations_en=("Real-time ticketing (Eventbrite) is not natively integrated.",),
    ),
    "fitness_gym": SectorProfileTemplate(
        sector_code="fitness_gym",
        label_fr="Sport & mise en forme",
        label_en="Fitness & Gyms",
        subtitle_fr="Abonnements, cours, fréquentation et revenus.",
        subtitle_en="Memberships, classes, attendance and revenues.",
        main_activities_fr=("Gestion des abonnements membres", "Calendrier des cours et coachs", "Suivi de la fréquentation"),
        main_activities_en=("Member subscription management", "Class and coach schedule", "Attendance tracking"),
        tabs=(
            _overview_tab("Vue d'ensemble du club, cours et alertes.", "Club overview, classes and alerts."),
            _sector_tab("memberships", "Abonnements", "Memberships", "users", "Portefeuille membres et renouvellements.", "Member portfolio and renewals.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("classes", "Cours", "Classes", "calendar", "Planning des séances collectives et privées.", "Group and private class schedule.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _sector_tab("attendance", "Fréquentation", "Attendance", "activity", "Affluence issue de vos exports.", "Attendance from your exports."),
            _profitability_tab("Revenus", "Revenues"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Membres / contacts", "Members / contacts", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Séances planifiées", "Scheduled classes", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Revenus abonnements", "Membership revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("members", "Membres", "Members", "users", "/crm"), BusinessObjectDef("classes", "Cours", "Classes", "calendar", "/crm?tab=appointments")),
        daily_processes=(DailyProcessDef("classes", "Vérifier les cours du jour", "Check today's classes", "/crm?tab=appointments"),),
        connectors=("stripe", "square", "google_calendar"),
        recommended_modules=("crm", "marketing", "voice"),
        automations_fr=("Rappels de séances et relances membres",),
        automations_en=("Class reminders and member follow-ups",),
        capabilities_fr=("CRM membres, calendrier et suivi revenus",),
        capabilities_en=("Member CRM, calendar and revenue tracking",),
        limitations_fr=("Les portiques d'accès physiques ne sont pas connectés.",),
        limitations_en=("Physical turnstile access hardware is not connected.",),
    ),
    "veterinary": SectorProfileTemplate(
        sector_code="veterinary",
        label_fr="Clinique vétérinaire",
        label_en="Veterinary Clinic",
        subtitle_fr="Rendez-vous, dossiers administratifs, inventaire et revenus.",
        subtitle_en="Appointments, administrative records, inventory and revenues.",
        main_activities_fr=("Agenda des consultations", "Suivi administratif des propriétaires", "Inventaire des fournitures"),
        main_activities_en=("Consultation agenda", "Owner administrative records", "Supply inventory"),
        tabs=(
            _overview_tab("Vue administrative de la clinique.", "Administrative clinic overview."),
            _sector_tab("appointments", "Rendez-vous", "Appointments", "calendar", "Agenda des consultations et rappels.", "Consultation agenda and reminders.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _sector_tab("patients_admin", "Dossiers clients", "Client records", "users", "Coordonnées administratives des propriétaires.", "Owner administrative contacts.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            TabDef("inventory", "Fournitures", "Supplies", "boxes", "retail_commerce", "Stocks et alertes de réapprovisionnement.", "Stocks and reorder alerts.", "retail_inventory", retail_subtab="inventory"),
            _profitability_tab("Revenus", "Revenues"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_appointments", "Consultations planifiées", "Scheduled visits", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("crm_clients", "Propriétaires inscrits", "Registered owners", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("sales_total", "Revenus enregistrés", "Recorded revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("visits", "Rendez-vous", "Appointments", "calendar", "/crm?tab=appointments"), BusinessObjectDef("clients", "Propriétaires", "Owners", "users", "/crm")),
        daily_processes=(DailyProcessDef("agenda", "Confirmer les consultations du jour", "Confirm today's visits", "/crm?tab=appointments"),),
        connectors=("google_calendar", "square", "quickbooks"),
        recommended_modules=("crm", "voice", "ocr"),
        automations_fr=("Rappels de consultation",),
        automations_en=("Consultation reminders",),
        capabilities_fr=("Gestion administrative et agenda",),
        capabilities_en=("Administrative and agenda management",),
        limitations_fr=("Aucun diagnostic vétérinaire automatisé.",),
        limitations_en=("No automated veterinary diagnosis.",),
    ),
    "insurance": SectorProfileTemplate(
        sector_code="insurance",
        label_fr="Assurances",
        label_en="Insurance",
        subtitle_fr="Polices, clients, renouvellements et commissions.",
        subtitle_en="Policies, clients, renewals and commissions.",
        main_activities_fr=("Gestion du portefeuille clients", "Suivi des renouvellements de polices", "Suivi des commissions"),
        main_activities_en=("Client portfolio management", "Policy renewal tracking", "Commission tracking"),
        tabs=(
            _overview_tab("Vue d'ensemble des polices, clients et renouvellements.", "Overview of policies, clients and renewals."),
            _sector_tab("policies", "Polices", "Policies", "shield", "Contrats et documents d'assurance.", "Insurance contracts and documents.", target_route="/documents-storage"),
            _sector_tab("clients", "Clients", "Clients", "users", "Assurés et prospects suivis.", "Policyholders and prospects.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("renewals", "Renouvellements", "Renewals", "clock", "Échéances à venir et rappels.", "Upcoming renewals and reminders.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _profitability_tab("Commissions", "Commissions"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Assurés actifs", "Active policyholders", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Renouvellements / RDV", "Renewals / meetings", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Commissions enregistrées", "Recorded commissions", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("policies", "Polices", "Policies", "shield", "/documents-storage"), BusinessObjectDef("clients", "Clients", "Clients", "users", "/crm")),
        daily_processes=(DailyProcessDef("renewals", "Contacter les renouvellements à venir", "Follow up upcoming renewals", "/crm?tab=appointments"),),
        connectors=("google_calendar", "outlook_calendar", "quickbooks", "stripe"),
        recommended_modules=("crm", "ocr", "voice", "accounting"),
        automations_fr=("Rappels CRM de renouvellement",),
        automations_en=("CRM renewal reminders",),
        capabilities_fr=("CRM courtage, coffre documentaire et suivi commissions",),
        capabilities_en=("Brokerage CRM, document vault and commission tracking",),
        limitations_fr=("Connexions directes assureurs non intégrées.",),
        limitations_en=("Direct carrier integrations are not included.",),
    ),
    "hr_recruitment": SectorProfileTemplate(
        sector_code="hr_recruitment",
        label_fr="Ressources humaines & recrutement",
        label_en="HR & Recruitment",
        subtitle_fr="Postes, candidatures, entretiens et placements.",
        subtitle_en="Open roles, candidates, interviews and placements.",
        main_activities_fr=("Gestion des mandats de recrutement", "Suivi des entretiens", "Suivi des placements"),
        main_activities_en=("Recruitment mandate management", "Interview tracking", "Placement tracking"),
        tabs=(
            _overview_tab("Mandats ouverts, entretiens et alertes.", "Open mandates, interviews and alerts."),
            _sector_tab("roles", "Postes ouverts", "Open roles", "briefcase", "Mandats clients et profils recherchés.", "Client mandates and target profiles."),
            _sector_tab("candidates", "Candidats", "Candidates", "users", "Vivier de talents et suivi.", "Talent pool and follow-ups.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("interviews", "Entretiens", "Interviews", "calendar", "Agenda des entrevues.", "Interview schedule.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _profitability_tab("Revenus", "Revenues"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Candidats / clients", "Candidates / clients", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Entretiens planifiés", "Scheduled interviews", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Placements facturés", "Billed placements", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("candidates", "Candidats", "Candidates", "users", "/crm"), BusinessObjectDef("hr", "Équipe interne", "Internal team", "briefcase", "/hr")),
        daily_processes=(DailyProcessDef("interviews", "Confirmer les entretiens du jour", "Confirm today's interviews", "/crm?tab=appointments"),),
        connectors=("google_calendar", "outlook_calendar", "quickbooks"),
        recommended_modules=("hr", "crm", "voice", "ocr"),
        automations_fr=("Rappels d'entretien CRM",),
        automations_en=("CRM interview reminders",),
        capabilities_fr=("Gestion CRM des candidats et calendrier",),
        capabilities_en=("Candidate CRM and scheduling",),
        limitations_fr=("Aucune décision automatisée d'embauche.",),
        limitations_en=("No automated hiring decisions.",),
    ),
    "telecom": SectorProfileTemplate(
        sector_code="telecom",
        label_fr="Télécommunications",
        label_en="Telecommunications",
        subtitle_fr="Abonnés, installations, support et revenus.",
        subtitle_en="Subscribers, installations, support and revenues.",
        main_activities_fr=("Suivi des abonnés et contrats", "Planification des installations", "Suivi des revenus récurrents"),
        main_activities_en=("Subscriber and contract tracking", "Installation scheduling", "Recurring revenue tracking"),
        tabs=(
            _overview_tab("Vue d'ensemble des abonnés et opérations.", "Overview of subscribers and operations."),
            _sector_tab("subscribers", "Abonnés", "Subscribers", "users", "Portefeuille clients actifs.", "Active subscriber portfolio.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("installations", "Installations", "Installations", "wrench", "Interventions planifiées.", "Scheduled field installations.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _profitability_tab("Revenus", "Revenues"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_clients", "Abonnés suivis", "Tracked subscribers", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("crm_appointments", "Installations planifiées", "Scheduled installs", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("sales_total", "Revenus enregistrés", "Recorded revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(BusinessObjectDef("clients", "Abonnés", "Subscribers", "users", "/crm"), BusinessObjectDef("installs", "Installations", "Installations", "wrench", "/crm?tab=appointments")),
        daily_processes=(DailyProcessDef("installs", "Suivre les interventions du jour", "Track today's installs", "/crm?tab=appointments"),),
        connectors=("stripe", "quickbooks", "google_calendar"),
        recommended_modules=("crm", "voice", "accounting"),
        automations_fr=("Alertes variations de revenus",),
        automations_en=("Revenue variance alerts",),
        capabilities_fr=("CRM abonnés et suivi financier",),
        capabilities_en=("Subscriber CRM and financial tracking",),
        limitations_fr=("Supervision réseau SNMP/OSS non incluse.",),
        limitations_en=("Network OSS/SNMP monitoring is not included.",),
    ),
    "public_services": SectorProfileTemplate(
        sector_code="public_services",
        label_fr="Services publics & organismes",
        label_en="Public Services & Nonprofits",
        subtitle_fr="Dossiers citoyens, programmes, rendez-vous et transparence budgétaire.",
        subtitle_en="Citizen cases, programs, appointments and budget transparency.",
        main_activities_fr=("Gestion administrative des demandes", "Coordination des programmes et rendez-vous", "Archivage documentaire"),
        main_activities_en=("Administrative request management", "Program and appointment coordination", "Document archiving"),
        tabs=(
            _overview_tab("Vue d'ensemble des programmes et demandes.", "Overview of programs and requests."),
            _sector_tab("programs", "Programmes", "Programs", "layers", "Initiatives actives et indicateurs importés.", "Active initiatives and imported indicators."),
            _sector_tab("requests", "Demandes", "Requests", "clipboard-list", "Demandes et rendez-vous citoyens.", "Citizen requests and appointments.", kind="crm_appointments", binding="crm_appointments", target_route="/crm?tab=appointments"),
            _sector_tab("documents", "Dossiers", "Files", "file-text", "Archives et documents officiels.", "Archives and official documents.", target_route="/documents-storage"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("crm_appointments", "Rendez-vous / demandes", "Appointments / requests", "COUNT(crm_appointments)", "crm_appointments_count", "count", False),
            KpiDef("datasets_count", "Registres publics", "Public registries", "COUNT(datasets)", "datasets_count", "count", False),
        ),
        business_objects=(BusinessObjectDef("requests", "Demandes", "Requests", "clipboard-list", "/crm"), BusinessObjectDef("docs", "Archives", "Archives", "file-text", "/documents-storage")),
        daily_processes=(DailyProcessDef("queue", "Traiter les demandes du jour", "Process daily requests", "/crm?tab=appointments"),),
        connectors=("google_calendar", "outlook_calendar"),
        recommended_modules=("crm", "ocr", "voice"),
        automations_fr=("Rappels de rendez-vous",),
        automations_en=("Appointment reminders",),
        capabilities_fr=("Gestion administrative et coffre sécurisé",),
        capabilities_en=("Administrative workflow and secure vault",),
        limitations_fr=("Toute décision réglementaire demeure exclusivement humaine.",),
        limitations_en=("All regulatory decisions remain strictly human.",),
    ),
}


def _alias_media_sector(raw_sector: str | None, business_description: str | None) -> str | None:
    text = normalize_sector_text(f"{raw_sector or ''} {business_description or ''}")
    if any(k in text for k in ("journalis", "media", "presse", "redaction", "newsroom", "magazine", "reportage")):
        return "media_journalism"
    return None


def _resolve_template_code(company: Company | None, override_code: str | None = None) -> str:
    raw = override_code or (getattr(company, "sector_code", None) if company else None) or (getattr(company, "industry", None) if company else None) or ""
    if str(raw).strip().lower() in SECTOR_TEMPLATES:
        return str(raw).strip().lower()
    if str(raw).strip().lower() == "custom":
        return "custom"
    media_match = _alias_media_sector(raw, getattr(company, "business_description", None) if company else None)
    if media_match and (not raw or str(raw).strip().lower() in {"other", "autre", "custom", "media", "media_journalism"}):
        return media_match
    code, method = resolve_company_sector_code(raw)
    if code in SECTOR_TEMPLATES:
        return code
    if method == "fallback" and media_match:
        return media_match
    return "consulting" if code == "custom" else code


def _default_custom_template(custom_label: str) -> SectorProfileTemplate:
    label = custom_label.strip()[:90] or "Activité personnalisée"
    return SectorProfileTemplate(
        sector_code="custom",
        label_fr=label,
        label_en=label,
        subtitle_fr="Espace adapté à votre activité déclarée. Utilisez la configuration IA pour affiner vos onglets.",
        subtitle_en="Workspace adapted to your declared activity. Use AI configuration to refine your tabs.",
        main_activities_fr=(label, "Suivi des opérations et clients", "Centralisation documentaire et financière"),
        main_activities_en=(label, "Operations and client tracking", "Document and financial centralization"),
        tabs=(
            _overview_tab("Indicateurs prioritaires et alertes proactives de votre activité.", "Priority KPIs and proactive alerts for your business."),
            _sector_tab("operations", "Opérations", "Operations", "layers", "Processus quotidiens, tâches et suivis métier.", "Daily processes, tasks and operational tracking."),
            _sector_tab("clients", "Clients & contacts", "Clients & contacts", "users", "Gestion des contacts et rendez-vous.", "Contacts and appointment management.", kind="crm_appointments", binding="crm_clients", target_route="/crm"),
            _sector_tab("documents", "Documents & sources", "Documents & sources", "file-text", "Registres importés et coffre privé.", "Imported registries and private vault.", target_route="/documents-storage"),
            _profitability_tab("Revenus & marges", "Revenue & margins"),
            _alerts_tab(),
        ),
        kpis=(
            KpiDef("datasets_count", "Sources actives", "Active sources", "COUNT(datasets)", "datasets_count", "count", False),
            KpiDef("crm_clients", "Clients suivis", "Tracked clients", "COUNT(crm_clients)", "crm_clients_count", "count", False),
            KpiDef("sales_total", "Revenus enregistrés", "Recorded revenue", "SUM(authorized_revenue)", "analytics_sales_total", "currency", True),
        ),
        business_objects=(
            BusinessObjectDef("ops", "Opérations", "Operations", "layers", "/my-day"),
            BusinessObjectDef("clients", "Clients", "Clients", "users", "/crm"),
            BusinessObjectDef("docs", "Documents", "Documents", "file-text", "/documents-storage"),
        ),
        daily_processes=(
            DailyProcessDef("connect", "Importer vos données métier", "Import business data", "/documents-storage"),
            DailyProcessDef("crm", "Suivre vos contacts clients", "Follow up client contacts", "/crm"),
        ),
        connectors=("google_calendar", "quickbooks", "xero", "stripe"),
        recommended_modules=("crm", "accounting", "ocr"),
        automations_fr=("Détection proactive d'anomalies sur vos sources connectées",),
        automations_en=("Proactive anomaly detection on connected sources",),
        capabilities_fr=("Configuration personnalisée persistée (0 crédit IA à l'ouverture)",),
        capabilities_en=("Persisted custom configuration (0 AI credits on load)",),
        limitations_fr=("Cliquez sur « Configurer mon secteur » pour générer une adaptation IA spécifique.",),
        limitations_en=("Click \"Configure my sector\" to generate a tailored AI adaptation.",),
    )


def resolve_user_role_lens(
    user: User,
    effective_permissions: set[str] | frozenset[str],
    position: CompanyOrgPosition | None = None,
) -> dict[str, Any]:
    """Map user's platform role + owner-approved job title to an experience lens.

    NEVER grants or elevates permissions.
    """
    role_val = str(getattr(user.role, "value", user.role or "user") or "user").lower()
    raw_title = (getattr(position, "title", None) or getattr(user, "job_title", None) or "").strip()
    norm = normalize_sector_text(raw_title)

    is_owner = role_val in {"owner", "admin", "super_admin", "company_admin"} or "company:manage" in effective_permissions

    if any(k in norm for k in ("chauffeur", "driver", "livreur", "courier", "camionneur")):
        lens_id = "driver_field"
    elif any(k in norm for k in ("dispatch", "repartiteur", "repartition", "planificateur")):
        lens_id = "dispatcher"
    elif any(k in norm for k in ("flotte", "fleet", "mecanicien", "mechanic", "maintenance")):
        lens_id = "fleet_manager"
    elif any(k in norm for k in ("comptable", "cpa", "accountant", "fiscal", "finance", "controleur", "tresorier")):
        lens_id = "accountant_finance"
    elif any(k in norm for k in ("caissier", "cashier", "vendeur", "reception", "secretaire", "serveur", "commis", "agent")):
        lens_id = "frontline_staff"
    elif any(k in norm for k in ("gerant", "manager", "superviseur", "supervisor", "contremaitre", "chef", "coordonnateur", "pharmacien")):
        lens_id = "owner_executive" if is_owner else "operations_manager"
    elif is_owner:
        lens_id = "owner_executive"
    else:
        lens_id = "frontline_staff"

    # Explicit safety: owners retain owner_executive unless they explicitly assigned a narrower job title AND lack company:manage
    if is_owner and lens_id in {"frontline_staff"} and not raw_title:
        lens_id = "owner_executive"

    labels = ROLE_LENS_LABELS[lens_id]
    can_view_financials = (
        lens_id in {"owner_executive", "accountant_finance"}
        and bool(
            effective_permissions
            & {"accounting:read", "billing:manage", "company:manage", "data:read"}
        )
        and (is_owner or "accounting:read" in effective_permissions or "billing:manage" in effective_permissions)
    )
    return {
        "lens_id": lens_id,
        "label_fr": labels["fr"],
        "label_en": labels["en"],
        "position_title": raw_title or labels["fr"],
        "is_owner_or_admin": is_owner,
        "can_configure_sector": "company:manage" in effective_permissions or is_owner,
        "can_view_financials": can_view_financials,
        "permissions_enforced": True,
    }


def _sanitize_route(route: Any) -> str:
    val = str(route or "/enterprise-intelligence").strip()
    if any(val.startswith(prefix) for prefix in ALLOWED_ROUTE_PREFIXES):
        return val[:180]
    return "/enterprise-intelligence"


def _sanitize_tab_id(raw: Any, fallback: str) -> str:
    norm = normalize_sector_text(raw).replace(" ", "_")
    return norm[:36] if norm else fallback


def validate_and_sanitize_sector_profile(
    candidate: dict[str, Any],
    *,
    fallback_label: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Strict anti-hallucination server validator for AI-proposed sector configurations.

    - Drops unknown/fake connectors.
    - Drops unknown module keys.
    - Drops sensitive or unknown permissions.
    - Coerces tab kinds and routes to allowlisted values.
    - Strips any invented numeric KPI values.
    """
    rejected_connectors: list[str] = []
    rejected_modules: list[str] = []
    rejected_permissions: list[str] = []
    coerced_tabs: int = 0

    label_fr = str(candidate.get("sector_label_fr") or fallback_label).strip()[:90]
    label_en = str(candidate.get("sector_label_en") or label_fr).strip()[:90]
    subtitle_fr = str(candidate.get("subtitle_fr") or f"Espace adapté à l'activité « {label_fr} ».").strip()[:220]
    subtitle_en = str(candidate.get("subtitle_en") or f"Workspace adapted to \"{label_en}\".").strip()[:220]

    # Modules
    clean_modules: list[str] = []
    for m in candidate.get("recommended_modules") or []:
        mk = str(m or "").strip().lower()
        if mk in VALID_MODULE_KEYS and mk not in clean_modules:
            clean_modules.append(mk)
        elif mk:
            rejected_modules.append(mk)

    # Connectors
    clean_connectors: list[str] = []
    for c in candidate.get("compatible_connectors") or []:
        ck = str(c.get("id") if isinstance(c, dict) else c or "").strip().lower()
        if ck in ALLOWED_CONNECTOR_IDS and ck not in clean_connectors:
            clean_connectors.append(ck)
        elif ck:
            rejected_connectors.append(ck)

    # Permissions
    clean_permissions: list[str] = ["data:read"]
    for p in candidate.get("recommended_permissions") or []:
        pk = str(p or "").strip().lower()
        if not pk:
            continue
        if pk in SENSITIVE_PERMISSIONS or pk not in SAFE_INTERNAL_PERMISSIONS:
            rejected_permissions.append(pk)
        elif pk not in clean_permissions:
            clean_permissions.append(pk)

    # Tabs (always guarantee overview + alerts)
    raw_tabs = candidate.get("tabs") or []
    clean_tabs: list[dict[str, Any]] = [
        asdict(_overview_tab(subtitle_fr, subtitle_en)),
    ]
    seen_ids = {"overview", "alerts"}
    for idx, t in enumerate(raw_tabs):
        if not isinstance(t, dict) or len(clean_tabs) >= 6:
            continue
        tid = _sanitize_tab_id(t.get("id") or t.get("label_fr") or f"tab_{idx}", f"tab_{idx}")
        if tid in seen_ids:
            continue
        kind = str(t.get("kind") or "sector_workspace").strip().lower()
        if kind not in ALLOWED_TAB_KINDS or kind in {"overview", "alerts_proactive"}:
            kind = "sector_workspace"
            coerced_tabs += 1
        allowed_lenses = [
            lens for lens in (t.get("allowed_role_lenses") or ALL_ROLE_LENSES)
            if str(lens) in ALL_ROLE_LENSES
        ] or list(ALL_ROLE_LENSES)
        if kind == "financial_profitability":
            allowed_lenses = ["owner_executive", "accountant_finance"]
        seen_ids.add(tid)
        clean_tabs.append({
            "id": tid,
            "label_fr": str(t.get("label_fr") or t.get("label_en") or tid).strip()[:40],
            "label_en": str(t.get("label_en") or t.get("label_fr") or tid).strip()[:40],
            "icon": str(t.get("icon") or "layers").strip()[:32],
            "kind": kind,
            "description_fr": str(t.get("description_fr") or subtitle_fr).strip()[:180],
            "description_en": str(t.get("description_en") or subtitle_en).strip()[:180],
            "data_source_binding": "analytics_financials" if kind == "financial_profitability" else "sector_workspace",
            "retail_subtab": None,
            "required_permissions": ["data:read"],
            "required_module": None,
            "allowed_role_lenses": allowed_lenses,
            "target_route": _sanitize_route(t.get("target_route")) if t.get("target_route") else None,
        })
    clean_tabs.append(asdict(_alerts_tab()))

    # KPIs — strip any invented numeric values, only allow real bindings or honest no_data
    allowed_kpi_bindings = {
        "analytics_sales_total",
        "analytics_orders_count",
        "analytics_aov",
        "datasets_count",
        "crm_clients_count",
        "crm_appointments_count",
        "no_data_binding",
    }
    clean_kpis: list[dict[str, Any]] = []
    for idx, k in enumerate(candidate.get("kpis") or []):
        if not isinstance(k, dict) or len(clean_kpis) >= 6:
            continue
        binding = str(k.get("source_binding") or "no_data_binding").strip().lower()
        if binding not in allowed_kpi_bindings:
            binding = "no_data_binding"
        unit = str(k.get("unit") or "count").strip().lower()
        if unit not in {"count", "currency", "percent", "minutes"}:
            unit = "count"
        clean_kpis.append({
            "key": _sanitize_tab_id(k.get("key") or f"kpi_{idx}", f"kpi_{idx}"),
            "label_fr": str(k.get("label_fr") or k.get("label_en") or f"KPI {idx+1}").strip()[:60],
            "label_en": str(k.get("label_en") or k.get("label_fr") or f"KPI {idx+1}").strip()[:60],
            "formula": str(k.get("formula") or "source_metric").strip()[:100],
            "source_binding": binding,
            "unit": unit,
            "requires_financial_access": bool(k.get("requires_financial_access") or unit == "currency"),
            "explanation_fr": str(k.get("explanation_fr") or "Mesuré uniquement lorsqu'une source autorisée est connectée.").strip()[:160],
            "explanation_en": str(k.get("explanation_en") or "Measured only when an authorized source is connected.").strip()[:160],
        })
    if not clean_kpis:
        clean_kpis = [asdict(k) for k in _default_custom_template(label_fr).kpis]

    # Business objects
    clean_objects: list[dict[str, Any]] = []
    for idx, obj in enumerate(candidate.get("business_objects") or []):
        if not isinstance(obj, dict) or len(clean_objects) >= 6:
            continue
        clean_objects.append({
            "id": _sanitize_tab_id(obj.get("id") or f"obj_{idx}", f"obj_{idx}"),
            "label_fr": str(obj.get("label_fr") or obj.get("label_en") or f"Objet {idx+1}").strip()[:50],
            "label_en": str(obj.get("label_en") or obj.get("label_fr") or f"Object {idx+1}").strip()[:50],
            "icon": str(obj.get("icon") or "layers").strip()[:32],
            "module_route": _sanitize_route(obj.get("module_route") or "/documents-storage"),
            "required_permission": "data:read",
        })

    # Daily processes
    clean_processes: list[dict[str, Any]] = []
    for idx, pr in enumerate(candidate.get("daily_processes") or []):
        if not isinstance(pr, dict) or len(clean_processes) >= 6:
            continue
        clean_processes.append({
            "id": _sanitize_tab_id(pr.get("id") or f"proc_{idx}", f"proc_{idx}"),
            "label_fr": str(pr.get("label_fr") or pr.get("label_en") or f"Processus {idx+1}").strip()[:90],
            "label_en": str(pr.get("label_en") or pr.get("label_fr") or f"Process {idx+1}").strip()[:90],
            "target_route": _sanitize_route(pr.get("target_route") or "/my-day"),
            "required_permission": "data:read",
        })

    profile = {
        "sector_code": "custom",
        "custom_sector_label": label_fr,
        "sector_label_fr": label_fr,
        "sector_label_en": label_en,
        "subtitle_fr": subtitle_fr,
        "subtitle_en": subtitle_en,
        "main_activities_fr": [str(x).strip()[:90] for x in (candidate.get("main_activities_fr") or [label_fr]) if str(x).strip()][:6],
        "main_activities_en": [str(x).strip()[:90] for x in (candidate.get("main_activities_en") or [label_en]) if str(x).strip()][:6],
        "tabs": clean_tabs,
        "kpis": clean_kpis,
        "business_objects": clean_objects,
        "daily_processes": clean_processes,
        "connectors": clean_connectors,
        "recommended_modules": clean_modules,
        "recommended_permissions": clean_permissions,
        "automations_fr": [str(x).strip()[:120] for x in (candidate.get("automations_fr") or []) if str(x).strip()][:4],
        "automations_en": [str(x).strip()[:120] for x in (candidate.get("automations_en") or []) if str(x).strip()][:4],
        "capabilities_fr": [str(x).strip()[:120] for x in (candidate.get("capabilities_fr") or ["Configuration sectorielle persistée (0 crédit IA à l'ouverture)"]) if str(x).strip()][:5],
        "capabilities_en": [str(x).strip()[:120] for x in (candidate.get("capabilities_en") or ["Persisted sector configuration (0 AI credits on load)"]) if str(x).strip()][:5],
        "limitations_fr": [str(x).strip()[:140] for x in (candidate.get("limitations_fr") or ["Les KPI spécifiques non reliés à un connecteur affichent « Aucune donnée » jusqu'à l'import de vos sources."]) if str(x).strip()][:4],
        "limitations_en": [str(x).strip()[:140] for x in (candidate.get("limitations_en") or ["Specific KPIs without a connected source display \"No data\" until you import your sources."]) if str(x).strip()][:4],
    }

    report = {
        "sanitized": True,
        "rejected_connectors": rejected_connectors,
        "rejected_modules": rejected_modules,
        "rejected_permissions": rejected_permissions,
        "coerced_tabs": coerced_tabs,
    }
    return profile, report


class MyBusinessSectorService:
    """Builds and persists adaptive « Mon activité » workspaces per company & role."""

    def __init__(self, db: Session, analytics: TenantAnalyticsService | None = None) -> None:
        self._db = db
        self._analytics = analytics

    def list_sector_catalog(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for tpl in SECTOR_TEMPLATES.values():
            out.append({
                "sector_code": tpl.sector_code,
                "label_fr": tpl.label_fr,
                "label_en": tpl.label_en,
                "subtitle_fr": tpl.subtitle_fr,
                "subtitle_en": tpl.subtitle_en,
                "tabs": [{"id": t.id, "label_fr": t.label_fr, "label_en": t.label_en} for t in tpl.tabs],
                "connectors": [
                    {
                        "id": cid,
                        "label": EXTENDED_CONNECTOR_CATALOG[cid]["label"],
                        "status": EXTENDED_CONNECTOR_CATALOG[cid]["status"],
                    }
                    for cid in tpl.connectors
                    if cid in EXTENDED_CONNECTOR_CATALOG
                ],
                "recommended_modules": list(tpl.recommended_modules),
            })
        return out

    def _load_persisted_profile(self, company_id: UUID) -> tuple[dict[str, Any] | None, CompanyWorkspaceConfig | None]:
        row = self._db.execute(
            select(CompanyWorkspaceConfig)
            .where(
                CompanyWorkspaceConfig.company_id == company_id,
                CompanyWorkspaceConfig.status == "approved",
                CompanyWorkspaceConfig.classification_system == CLASSIFICATION_MARKER,
            )
            .order_by(desc(CompanyWorkspaceConfig.version))
            .limit(1)
        ).scalar_one_or_none()
        if row is None:
            return None, None
        for entry in row.ai_justifications_json or []:
            if isinstance(entry, dict) and entry.get("type") == "my_business_profile" and isinstance(entry.get("profile"), dict):
                return entry["profile"], row
        return None, row

    def _load_active_modules(self, company_id: UUID) -> set[str]:
        rows = self._db.execute(
            select(Module.code)
            .join(CompanyModule, CompanyModule.module_id == Module.id)
            .where(CompanyModule.company_id == company_id, company_module_is_active())
        ).scalars().all()
        return {str(code).lower() for code in rows if code}

    def _load_connected_providers(self, company_id: UUID) -> dict[str, dict[str, Any]]:
        rows = self._db.execute(
            select(CommerceConnection).where(
                CommerceConnection.company_id == company_id,
                CommerceConnection.disconnected_at.is_(None),
            )
        ).scalars().all()
        connected: dict[str, dict[str, Any]] = {}
        active_statuses = {
            CommerceConnectionStatus.CONNECTED.value,
            CommerceConnectionStatus.READY.value,
            CommerceConnectionStatus.COMPLETED.value,
            CommerceConnectionStatus.SYNCING.value,
        }
        for r in rows:
            pid = str(r.provider or "").lower()
            if r.status in active_statuses:
                connected[pid] = {
                    "display_name": r.display_name or pid,
                    "status": "connected",
                    "last_successful_sync": r.last_successful_sync.isoformat() if r.last_successful_sync else None,
                    "records_processed": int(r.records_processed or 0),
                }
        return connected

    def _load_user_position(self, company_id: UUID, user_id: UUID) -> CompanyOrgPosition | None:
        return self._db.execute(
            select(CompanyOrgPosition)
            .where(
                CompanyOrgPosition.company_id == company_id,
                CompanyOrgPosition.assigned_user_id == user_id,
                CompanyOrgPosition.is_active.is_(True),
            )
            .limit(1)
        ).scalar_one_or_none()

    def _collect_real_metrics(
        self,
        tenant: TenantContext,
        user: User,
    ) -> dict[str, Any]:
        cid = tenant.company_id
        metrics: dict[str, Any] = {
            "currency": "CAD",
            "source_name": None,
            "source_type": "none",
            "sales_total": None,
            "orders_count": None,
            "aov": None,
            "datasets_count": 0,
            "crm_clients_count": 0,
            "crm_appointments_count": 0,
            "transport_active_dispatches": 0,
            "transport_completed_deliveries": 0,
            "transport_eld_count": 0,
            "transport_docs_count": 0,
            "pharmacy_items_count": 0,
            "pharmacy_pending_counts": 0,
            "pharmacy_prep_tasks_count": 0,
            "proactive_items": [],
            "proactive_summary": None,
            "transport_snapshot": {"dispatches": [], "eld": [], "documents": []},
            "pharmacy_snapshot": {"inventory": [], "prep_tasks": []},
        }
        company = self._db.get(Company, cid)
        if company:
            metrics["currency"] = getattr(company, "display_currency", None) or getattr(company, "currency_code", None) or "CAD"

        try:
            metrics["datasets_count"] = int(
                self._db.execute(select(func.count(Dataset.id)).where(Dataset.company_id == cid)).scalar() or 0
            )
        except Exception:
            pass
        try:
            metrics["crm_clients_count"] = int(
                self._db.execute(select(func.count(CRMClient.id)).where(CRMClient.company_id == cid)).scalar() or 0
            )
            metrics["crm_appointments_count"] = int(
                self._db.execute(select(func.count(CRMAppointment.id)).where(CRMAppointment.company_id == cid)).scalar() or 0
            )
        except Exception:
            pass
        try:
            dispatches = self._db.execute(
                select(TransportDispatch)
                .where(TransportDispatch.company_id == cid)
                .order_by(desc(TransportDispatch.created_at))
                .limit(20)
            ).scalars().all()
            metrics["transport_active_dispatches"] = sum(1 for d in dispatches if d.status in {"planned", "dispatched", "in_transit", "delayed"})
            metrics["transport_completed_deliveries"] = sum(1 for d in dispatches if d.status in {"delivered", "completed"})
            metrics["transport_snapshot"]["dispatches"] = [
                {
                    "id": str(d.id),
                    "reference": d.reference,
                    "driver_name": d.driver_name,
                    "vehicle_code": d.vehicle_code,
                    "origin_city": d.origin_city,
                    "destination_city": d.destination_city,
                    "status": d.status,
                    "eta_at": d.eta_at.isoformat() if d.eta_at else None,
                }
                for d in dispatches
            ]
            elds = self._db.execute(
                select(TransportEldSnapshot)
                .where(TransportEldSnapshot.company_id == cid)
                .order_by(desc(TransportEldSnapshot.synced_at))
                .limit(20)
            ).scalars().all()
            metrics["transport_eld_count"] = len(elds)
            metrics["transport_snapshot"]["eld"] = [
                {
                    "id": str(e.id),
                    "driver_name": e.driver_name,
                    "vehicle_code": e.vehicle_code,
                    "duty_status": e.duty_status,
                    "driving_remaining_minutes": e.driving_remaining_minutes,
                    "source_provider": e.source_provider,
                }
                for e in elds
            ]
            docs = self._db.execute(
                select(TransportDocument)
                .where(TransportDocument.company_id == cid)
                .order_by(desc(TransportDocument.created_at))
                .limit(20)
            ).scalars().all()
            metrics["transport_docs_count"] = len(docs)
            metrics["transport_snapshot"]["documents"] = [
                {
                    "id": str(td.id),
                    "doc_type": td.doc_type,
                    "file_name": td.file_name,
                    "ocr_status": td.ocr_status,
                    "accounting_reconciled": bool(td.accounting_reconciled),
                }
                for td in docs
            ]
        except Exception:
            pass
        try:
            ph_items = self._db.execute(
                select(PharmacyInventoryItem)
                .where(PharmacyInventoryItem.company_id == cid)
                .limit(20)
            ).scalars().all()
            metrics["pharmacy_items_count"] = len(ph_items)
            metrics["pharmacy_pending_counts"] = sum(1 for i in ph_items if i.vision_count_status == "pending_human_review")
            metrics["pharmacy_snapshot"]["inventory"] = [
                {
                    "id": str(i.id),
                    "sku": i.sku,
                    "label": i.label,
                    "on_hand_units": i.on_hand_units,
                    "proposed_vision_count": i.proposed_vision_count,
                    "vision_count_status": i.vision_count_status,
                    "is_synthetic_prototype": bool(i.is_synthetic_prototype),
                }
                for i in ph_items
            ]
            ph_tasks = self._db.execute(
                select(PharmacyPrepTask)
                .where(PharmacyPrepTask.company_id == cid)
                .limit(20)
            ).scalars().all()
            metrics["pharmacy_prep_tasks_count"] = len(ph_tasks)
            metrics["pharmacy_snapshot"]["prep_tasks"] = [
                {
                    "id": str(t.id),
                    "reference": t.reference,
                    "workflow_stage": t.workflow_stage,
                    "is_synthetic_prototype": bool(t.is_synthetic_prototype),
                }
                for t in ph_tasks
            ]
        except Exception:
            pass

        # Reuse ProactiveIntelligenceService (0 AI credits)
        try:
            briefing = ProactiveIntelligenceService(self._db, analytics=self._analytics).build_briefing(tenant, user)
            metrics["proactive_items"] = briefing.get("proactive_items") or []
            metrics["proactive_summary"] = briefing.get("situation_summary")
            src_ctx = briefing.get("source_context") or {}
            metrics["source_name"] = src_ctx.get("source_name")
            metrics["source_type"] = src_ctx.get("source_type") or "none"
            if briefing.get("currency"):
                metrics["currency"] = briefing["currency"]
            for hk in briefing.get("headline_kpis") or []:
                key = hk.get("key")
                if not hk.get("available"):
                    continue
                if key in {"revenue", "sales_total"}:
                    metrics["sales_total"] = hk.get("value")
                elif key in {"orders", "orders_count"}:
                    metrics["orders_count"] = hk.get("value")
                elif key in {"aov", "average_order_value"}:
                    metrics["aov"] = hk.get("value")
        except Exception as exc:
            logger.debug("Proactive briefing fallback inside my_business: %s", exc)

        return metrics

    def _evaluate_kpi(
        self,
        kpi_def: dict[str, Any],
        metrics: dict[str, Any],
        role_lens: dict[str, Any],
    ) -> dict[str, Any]:
        binding = kpi_def.get("source_binding") or "no_data_binding"
        unit = kpi_def.get("unit") or "count"
        requires_fin = bool(kpi_def.get("requires_financial_access"))
        if requires_fin and not role_lens.get("can_view_financials"):
            return {
                **kpi_def,
                "value": None,
                "formatted_value": None,
                "currency": metrics.get("currency") if unit == "currency" else None,
                "status": "restricted",
            }
        value_map = {
            "analytics_sales_total": metrics.get("sales_total"),
            "analytics_orders_count": metrics.get("orders_count"),
            "analytics_aov": metrics.get("aov"),
            "datasets_count": metrics.get("datasets_count") if metrics.get("datasets_count", 0) > 0 else None,
            "crm_clients_count": metrics.get("crm_clients_count") if metrics.get("crm_clients_count", 0) > 0 else None,
            "crm_appointments_count": metrics.get("crm_appointments_count") if metrics.get("crm_appointments_count", 0) > 0 else None,
            "transport_active_dispatches": metrics.get("transport_active_dispatches") if (metrics.get("transport_active_dispatches", 0) > 0 or metrics.get("transport_completed_deliveries", 0) > 0) else None,
            "transport_completed_deliveries": metrics.get("transport_completed_deliveries") if (metrics.get("transport_active_dispatches", 0) > 0 or metrics.get("transport_completed_deliveries", 0) > 0) else None,
            "transport_eld_count": metrics.get("transport_eld_count") if metrics.get("transport_eld_count", 0) > 0 else None,
            "transport_docs_count": metrics.get("transport_docs_count") if metrics.get("transport_docs_count", 0) > 0 else None,
            "pharmacy_items_count": metrics.get("pharmacy_items_count") if metrics.get("pharmacy_items_count", 0) > 0 else None,
            "pharmacy_pending_counts": metrics.get("pharmacy_pending_counts") if metrics.get("pharmacy_items_count", 0) > 0 else None,
            "pharmacy_prep_tasks_count": metrics.get("pharmacy_prep_tasks_count") if metrics.get("pharmacy_prep_tasks_count", 0) > 0 else None,
            "no_data_binding": None,
        }
        val = value_map.get(binding)
        if val is None:
            return {
                **kpi_def,
                "value": None,
                "formatted_value": None,
                "currency": metrics.get("currency") if unit == "currency" else None,
                "status": "no_data",
            }
        currency = metrics.get("currency") if unit == "currency" else None
        formatted = f"{float(val):,.2f} {currency}" if unit == "currency" else f"{int(round(float(val))):,}"
        return {
            **kpi_def,
            "value": val,
            "formatted_value": formatted,
            "currency": currency,
            "status": "measured",
        }

    def _template_to_profile_dict(self, tpl: SectorProfileTemplate) -> dict[str, Any]:
        return {
            "sector_code": tpl.sector_code,
            "custom_sector_label": None,
            "sector_label_fr": tpl.label_fr,
            "sector_label_en": tpl.label_en,
            "subtitle_fr": tpl.subtitle_fr,
            "subtitle_en": tpl.subtitle_en,
            "main_activities_fr": list(tpl.main_activities_fr),
            "main_activities_en": list(tpl.main_activities_en),
            "tabs": [asdict(t) for t in tpl.tabs],
            "kpis": [asdict(k) for k in tpl.kpis],
            "business_objects": [asdict(o) for o in tpl.business_objects],
            "daily_processes": [asdict(p) for p in tpl.daily_processes],
            "connectors": list(tpl.connectors),
            "recommended_modules": list(tpl.recommended_modules),
            "automations_fr": list(tpl.automations_fr),
            "automations_en": list(tpl.automations_en),
            "capabilities_fr": list(tpl.capabilities_fr),
            "capabilities_en": list(tpl.capabilities_en),
            "limitations_fr": list(tpl.limitations_fr),
            "limitations_en": list(tpl.limitations_en),
        }

    def build_workspace(
        self,
        tenant: TenantContext,
        user: User,
        effective_permissions: set[str] | frozenset[str],
        *,
        data_mode: str = "auto",
    ) -> dict[str, Any]:
        """Single-flight wrapper around the « Mon activité » workspace builder."""
        import hashlib
        from backend.app.core.cache import tenant_cache

        if data_mode == "live":
            return self._build_workspace_impl(tenant, user, effective_permissions, data_mode=data_mode)
        perm_hash = hashlib.sha256(",".join(sorted(effective_permissions)).encode("utf-8")).hexdigest()[:12]
        with tenant_cache.coalesce("my_business_ws_sf", tenant.company_id, f"{user.id}:{data_mode}:{perm_hash}"):
            return self._build_workspace_impl(tenant, user, effective_permissions, data_mode=data_mode)

    def _build_workspace_impl(
        self,
        tenant: TenantContext,
        user: User,
        effective_permissions: set[str] | frozenset[str],
        *,
        data_mode: str = "auto",
    ) -> dict[str, Any]:
        """Build the adapted « Mon activité » workspace (ALWAYS 0 AI credits!)."""
        import copy
        import hashlib
        from backend.app.core.cache import tenant_cache

        perm_hash = hashlib.sha256(",".join(sorted(effective_permissions)).encode("utf-8")).hexdigest()[:12]
        ws_cache_key = f"{user.id}:{data_mode}:{perm_hash}"
        if data_mode != "live":
            cached_ws = tenant_cache.get("my_business_ws", tenant.company_id, ws_cache_key)
            if cached_ws is not None:
                return copy.deepcopy(cached_ws)

        company = self._db.get(Company, tenant.company_id)
        persisted_profile, persisted_row = self._load_persisted_profile(tenant.company_id)
        position = self._load_user_position(tenant.company_id, user.id)
        role_lens = resolve_user_role_lens(user, effective_permissions, position)
        active_modules = self._load_active_modules(tenant.company_id)
        connected_map = self._load_connected_providers(tenant.company_id)

        if persisted_profile is not None:
            profile = persisted_profile
            profile_source = "ai_generated_persisted" if (persisted_row and persisted_row.source_mode == "ai_assisted") else "catalog_persisted"
            ai_provider = persisted_row.ai_provider if persisted_row else None
            ai_model = persisted_row.ai_model if persisted_row else None
            config_version = persisted_row.version if persisted_row else 1
        else:
            sector_code = _resolve_template_code(company)
            if sector_code in SECTOR_TEMPLATES:
                profile = self._template_to_profile_dict(SECTOR_TEMPLATES[sector_code])
                profile_source = "catalog"
            else:
                custom_lbl = (getattr(company, "business_description", None) or getattr(company, "industry", None) or "Activité personnalisée")
                profile = self._template_to_profile_dict(_default_custom_template(str(custom_lbl)))
                profile_source = "custom_deterministic"
            ai_provider = None
            ai_model = None
            config_version = 1

        # Filter tabs strictly by role lens & RBAC permissions
        all_tabs: list[dict[str, Any]] = list(profile.get("tabs") or [])
        visible_tabs: list[dict[str, Any]] = []
        restricted_tabs_count = 0
        for t in all_tabs:
            allowed_lenses = t.get("allowed_role_lenses") or list(ALL_ROLE_LENSES)
            req_perms = set(t.get("required_permissions") or ["data:read"])
            is_fin = t.get("kind") == "financial_profitability"
            if role_lens["lens_id"] not in allowed_lenses:
                restricted_tabs_count += 1
                continue
            if is_fin and not role_lens["can_view_financials"]:
                restricted_tabs_count += 1
                continue
            if not req_perms.issubset(set(effective_permissions)) and not role_lens["is_owner_or_admin"]:
                restricted_tabs_count += 1
                continue
            visible_tabs.append(t)

        if not visible_tabs:
            visible_tabs = [asdict(_overview_tab(profile.get("subtitle_fr", ""), profile.get("subtitle_en", "")))]

        metrics = self._collect_real_metrics(tenant, user)
        evaluated_kpis = [self._evaluate_kpi(k, metrics, role_lens) for k in (profile.get("kpis") or [])]

        # Honest connector availability cross-referenced with real Tenant connections
        connectors_out: list[dict[str, Any]] = []
        for cid in profile.get("connectors") or []:
            meta = EXTENDED_CONNECTOR_CATALOG.get(str(cid).lower())
            if not meta:
                continue
            conn_info = connected_map.get(str(cid).lower())
            connectors_out.append({
                "id": cid,
                "label": meta["label"],
                "category": meta["category"],
                "status": "connected" if conn_info else meta["status"],
                "last_successful_sync": conn_info["last_successful_sync"] if conn_info else None,
                "records_processed": conn_info["records_processed"] if conn_info else 0,
            })

        # Filter proactive alerts if user cannot view financials
        proactive_items = list(metrics.get("proactive_items") or [])
        if not role_lens["can_view_financials"]:
            proactive_items = [
                p for p in proactive_items
                if p.get("category") not in {"margin", "profitability", "cashflow", "expense"}
            ]

        # Filter daily processes & business objects by permission
        visible_processes = [
            p for p in (profile.get("daily_processes") or [])
            if role_lens["is_owner_or_admin"] or (p.get("required_permission", "data:read") in effective_permissions)
        ]
        visible_objects = [
            o for o in (profile.get("business_objects") or [])
            if role_lens["is_owner_or_admin"] or (o.get("required_permission", "data:read") in effective_permissions)
        ]

        result = {
            "title_fr": "Mon activité",
            "title_en": "My Business",
            "sector_code": profile.get("sector_code", "custom"),
            "subsector_code": getattr(company, "subsector_code", None) if company else None,
            "sector_label_fr": profile.get("sector_label_fr"),
            "sector_label_en": profile.get("sector_label_en"),
            "subtitle_fr": profile.get("subtitle_fr"),
            "subtitle_en": profile.get("subtitle_en"),
            "custom_sector_label": profile.get("custom_sector_label"),
            "source": profile_source,
            "config_version": config_version,
            "ai_credits_consumed": 0,
            "ai_provider": ai_provider,
            "ai_model": ai_model,
            "data_mode": data_mode,
            "source_context": {
                "source_name": metrics.get("source_name"),
                "source_type": metrics.get("source_type"),
                "currency": metrics.get("currency"),
                "datasets_count": metrics.get("datasets_count"),
            },
            "role_lens": {
                **role_lens,
                "restricted_tabs_count": restricted_tabs_count,
            },
            "active_modules": sorted(active_modules),
            "main_activities_fr": profile.get("main_activities_fr") or [],
            "main_activities_en": profile.get("main_activities_en") or [],
            "tabs": visible_tabs,
            "kpis": evaluated_kpis,
            "business_objects": visible_objects,
            "daily_processes": visible_processes,
            "compatible_connectors": connectors_out,
            "recommended_modules": profile.get("recommended_modules") or [],
            "automations_fr": profile.get("automations_fr") or [],
            "automations_en": profile.get("automations_en") or [],
            "capabilities_fr": profile.get("capabilities_fr") or [],
            "capabilities_en": profile.get("capabilities_en") or [],
            "limitations_fr": profile.get("limitations_fr") or [],
            "limitations_en": profile.get("limitations_en") or [],
            "proactive_items": proactive_items,
            "proactive_summary": metrics.get("proactive_summary"),
            "sector_data": {
                "transport": metrics.get("transport_snapshot"),
                "pharmacy": metrics.get("pharmacy_snapshot"),
                "crm_clients_count": metrics.get("crm_clients_count"),
                "crm_appointments_count": metrics.get("crm_appointments_count"),
            },
        }
        if data_mode != "live":
            tenant_cache.set("my_business_ws", tenant.company_id, ws_cache_key, copy.deepcopy(result), ttl_seconds=45)
        return result

    def _persist_profile(
        self,
        company_id: UUID,
        actor_user_id: UUID,
        profile: dict[str, Any],
        *,
        source_mode: str,
        ai_provider: str | None = None,
        ai_model: str | None = None,
        request_id: str | None = None,
    ) -> CompanyWorkspaceConfig:
        company = self._db.get(Company, company_id)
        sector_code = str(profile.get("sector_code") or "custom")[:64]
        if company:
            company.sector_code = sector_code
            if sector_code == "custom" and profile.get("custom_sector_label"):
                company.business_description = str(profile["custom_sector_label"])[:500]
                company.industry = str(profile["custom_sector_label"])[:120]
            elif sector_code in SECTOR_TEMPLATES:
                company.industry = SECTOR_TEMPLATES[sector_code].label_fr[:120]

        max_ver = int(
            self._db.execute(
                select(func.coalesce(func.max(CompanyWorkspaceConfig.version), 0)).where(
                    CompanyWorkspaceConfig.company_id == company_id
                )
            ).scalar()
            or 0
        )
        # Archive previous my_business approved snapshots (keep history!)
        prev_rows = self._db.execute(
            select(CompanyWorkspaceConfig).where(
                CompanyWorkspaceConfig.company_id == company_id,
                CompanyWorkspaceConfig.classification_system == CLASSIFICATION_MARKER,
                CompanyWorkspaceConfig.status == "approved",
            )
        ).scalars().all()
        for pr in prev_rows:
            pr.status = "superseded"

        now = datetime.now(timezone.utc)
        cfg = CompanyWorkspaceConfig(
            company_id=company_id,
            version=max_ver + 1,
            source_mode=source_mode,
            status="approved",
            economic_activity_code=sector_code[:32],
            classification_system=CLASSIFICATION_MARKER,
            recommended_modules_json=list(profile.get("recommended_modules") or []),
            recommended_kpis_json=list(profile.get("kpis") or []),
            recommended_tasks_json=list(profile.get("daily_processes") or []),
            recommended_connectors_json=list(profile.get("connectors") or []),
            ai_justifications_json=[{"type": "my_business_profile", "profile": profile}],
            missing_capabilities_json=list(profile.get("limitations_fr") or []),
            ai_provider=ai_provider,
            ai_model=ai_model,
            request_id=request_id,
            approved_by_user_id=actor_user_id,
            approved_at=now,
        )
        self._db.add(cfg)

        # Keep CompanySectorConfiguration synchronized
        sec_cfg = self._db.execute(
            select(CompanySectorConfiguration).where(
                CompanySectorConfiguration.company_id == company_id,
                CompanySectorConfiguration.sector_code == sector_code,
            )
        ).scalar_one_or_none()
        if sec_cfg is None:
            sec_cfg = CompanySectorConfiguration(
                company_id=company_id,
                sector_code=sector_code,
                enabled_features_json=[t["id"] for t in (profile.get("tabs") or [])],
                kpi_keys_json=[k["key"] for k in (profile.get("kpis") or [])],
                procedures_json=[p["label_fr"] for p in (profile.get("daily_processes") or [])],
                ai_context_notes=str(profile.get("subtitle_fr") or "")[:500],
                updated_by_user_id=actor_user_id,
            )
            self._db.add(sec_cfg)
        else:
            sec_cfg.enabled_features_json = [t["id"] for t in (profile.get("tabs") or [])]
            sec_cfg.kpi_keys_json = [k["key"] for k in (profile.get("kpis") or [])]
            sec_cfg.procedures_json = [p["label_fr"] for p in (profile.get("daily_processes") or [])]
            sec_cfg.ai_context_notes = str(profile.get("subtitle_fr") or "")[:500]
            sec_cfg.updated_by_user_id = actor_user_id

        self._db.commit()
        try:
            from backend.app.core.cache import tenant_cache
            tenant_cache.invalidate_tenant(company_id)
        except Exception:
            pass
        self._db.refresh(cfg)
        return cfg

    def switch_sector(
        self,
        tenant: TenantContext,
        user: User,
        effective_permissions: set[str] | frozenset[str],
        *,
        sector_code: str,
        subsector_code: str | None = None,
        custom_label: str | None = None,
    ) -> dict[str, Any]:
        """Deterministic sector switch (0 AI credits, preserves all datasets/records)."""
        code = str(sector_code or "").strip().lower()
        if code in SECTOR_TEMPLATES:
            profile = self._template_to_profile_dict(SECTOR_TEMPLATES[code])
        else:
            label = (custom_label or sector_code or "Activité personnalisée").strip()
            profile = self._template_to_profile_dict(_default_custom_template(label))
            code = "custom"
        company = self._db.get(Company, tenant.company_id)
        if company and subsector_code is not None:
            company.subsector_code = str(subsector_code).strip()[:80] or None
        self._persist_profile(
            tenant.company_id,
            user.id,
            profile,
            source_mode="manual",
        )
        return self.build_workspace(tenant, user, effective_permissions)

    async def generate_custom_sector_profile(
        self,
        tenant: TenantContext,
        user: User,
        effective_permissions: set[str] | frozenset[str],
        *,
        sector_description: str,
        locale: str = "fr",
        persist: bool = True,
        usage_service: Any = None,
        gateway: Any = None,
    ) -> dict[str, Any]:
        """Generate a validated adaptive sector profile for any free-text sector via AvenqoAIGateway."""
        cleaned_desc = redact_sensitive_text(str(sector_description or "").strip())[:500]
        if len(cleaned_desc) < 4:
            raise ValueError("sector_description must be at least 4 characters.")

        company = self._db.get(Company, tenant.company_id)
        plan_code = getattr(company, "subscription_plan", "base") if company else "base"

        if gateway is None:
            try:
                from backend.app.ai.llm.factory import LLMProviderFactory
                from backend.app.config.settings import get_settings

                gateway = LLMProviderFactory.create_gateway(get_settings())
            except Exception as exc:
                logger.warning("AvenqoAIGateway unavailable for sector profile generation: %s", exc)
                gateway = None

        request_id = f"my-business-sector:{uuid4()}"
        estimated_credits = 10
        reserved = False
        ai_used = False
        ai_provider: str | None = None
        ai_model: str | None = None
        credits_charged = 0
        raw_candidate: dict[str, Any] | None = None

        if gateway is not None:
            if usage_service is not None:
                usage_service.reserve_credits(
                    tenant.company_id,
                    plan_code,
                    request_id,
                    estimated_credits,
                )
                reserved = True

            sys_instruction = (
                "You are AVENQO Sector Architect. Return COMPACT STRICT JSON ONLY (no markdown, max 450 tokens). "
                "Allowed tab kinds: overview, crm_appointments, financial_profitability, forecasts, alerts_proactive, sector_workspace. "
                "Allowed connectors ONLY: " + ", ".join(sorted(ALLOWED_CONNECTOR_IDS)) + ". "
                "Allowed modules ONLY: " + ", ".join(sorted(VALID_MODULE_KEYS)) + ". "
                "Allowed KPI source_binding: analytics_sales_total, analytics_orders_count, analytics_aov, datasets_count, crm_clients_count, crm_appointments_count, no_data_binding. "
                "NEVER invent numeric values or sensitive permissions. "
                "Keys: sector_label_fr, sector_label_en, subtitle_fr, subtitle_en, "
                "tabs (3 objects max: id,label_fr,label_en,icon,kind,description_fr,description_en), "
                "kpis (3 objects max: key,label_fr,label_en,formula,source_binding,unit), "
                "business_objects (2-3 objects: id,label_fr,label_en,icon,module_route), "
                "daily_processes (2 objects: id,label_fr,label_en,target_route), "
                "compatible_connectors (list of ids), recommended_modules (list of keys)."
            )
            prompt = wrap_untrusted_document(cleaned_desc, source_label="custom_sector_description")
            try:
                gen = await gateway.generate(
                    system_instruction=sys_instruction,
                    prompt=prompt,
                )
                attempts = tuple(getattr(gen, "attempts", ()) or ())
                raw_text = str(getattr(gen, "content", "") or getattr(gen, "text", "") or "").strip()
                if raw_text.startswith("```"):
                    raw_text = raw_text.strip("`")
                    if raw_text.lower().startswith("json"):
                        raw_text = raw_text[4:].strip()
                parsed: Any = None
                try:
                    parsed = json.loads(raw_text)
                except ValueError:
                    s = raw_text.find("{")
                    if s != -1:
                        try:
                            parsed, _ = json.JSONDecoder().raw_decode(raw_text[s:])
                        except ValueError:
                            e = raw_text.rfind("}")
                            if e > s:
                                parsed = json.loads(raw_text[s : e + 1])
                if isinstance(parsed, dict):
                    raw_candidate = parsed
                    ai_used = True
                    ai_provider = getattr(gen, "provider", None)
                    ai_model = getattr(gen, "model", None)
                else:
                    logger.warning(
                        "Custom sector AI returned non-JSON payload (provider=%s, model=%s, len=%d)",
                        getattr(gen, "provider", None),
                        getattr(gen, "model", None),
                        len(raw_text),
                    )
                if reserved and usage_service is not None:
                    if ai_used:
                        res = usage_service.settle_reservation(
                            tenant.company_id,
                            plan_code,
                            request_id,
                            tokens=int((getattr(gen, "token_usage", {}) or {}).get("total_tokens", 0) or 0),
                            attempts=attempts,
                            count_request=True,
                        )
                        credits_charged = int(getattr(res, "actual_credits", 0) or 0)
                    else:
                        usage_service.release_reservation(
                            tenant.company_id,
                            request_id,
                            reason="sector_profile_unparseable_output",
                        )
            except Exception as exc:
                logger.warning("Custom sector AI generation failed (%s); falling back deterministically", exc)
                if reserved and usage_service is not None:
                    try:
                        usage_service.release_reservation(
                            tenant.company_id,
                            request_id,
                            reason="sector_profile_generation_failed",
                        )
                    except Exception:
                        pass

        if raw_candidate is None:
            fallback_tpl = _default_custom_template(cleaned_desc)
            raw_candidate = {
                "sector_label_fr": fallback_tpl.label_fr,
                "sector_label_en": fallback_tpl.label_en,
                "subtitle_fr": fallback_tpl.subtitle_fr,
                "subtitle_en": fallback_tpl.subtitle_en,
                "main_activities_fr": list(fallback_tpl.main_activities_fr),
                "main_activities_en": list(fallback_tpl.main_activities_en),
                "tabs": [asdict(t) for t in fallback_tpl.tabs],
                "kpis": [asdict(k) for k in fallback_tpl.kpis],
                "business_objects": [asdict(o) for o in fallback_tpl.business_objects],
                "daily_processes": [asdict(p) for p in fallback_tpl.daily_processes],
                "compatible_connectors": list(fallback_tpl.connectors),
                "recommended_modules": list(fallback_tpl.recommended_modules),
                "automations_fr": list(fallback_tpl.automations_fr),
                "automations_en": list(fallback_tpl.automations_en),
                "capabilities_fr": list(fallback_tpl.capabilities_fr),
                "capabilities_en": list(fallback_tpl.capabilities_en),
                "limitations_fr": list(fallback_tpl.limitations_fr),
                "limitations_en": list(fallback_tpl.limitations_en),
            }

        profile, validation_report = validate_and_sanitize_sector_profile(
            raw_candidate,
            fallback_label=cleaned_desc,
        )

        config_version = None
        if persist:
            saved = self._persist_profile(
                tenant.company_id,
                user.id,
                profile,
                source_mode="ai_assisted" if ai_used else "manual",
                ai_provider=ai_provider,
                ai_model=ai_model,
                request_id=request_id if ai_used else None,
            )
            config_version = saved.version

        workspace = self.build_workspace(tenant, user, effective_permissions) if persist else None
        return {
            "profile": profile,
            "validation_report": validation_report,
            "ai_used": ai_used,
            "ai_provider": ai_provider,
            "ai_model": ai_model,
            "ai_credits_consumed": credits_charged,
            "persisted": persist,
            "config_version": config_version,
            "workspace": workspace,
        }
