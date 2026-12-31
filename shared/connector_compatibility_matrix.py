"""AVENQO Universal Connector Compatibility Matrix (all 54 sectors + full Transport & Logistics ecosystem).

IMPORTANT: Never claim a vendor is live-certified without verified runtime proof.
Commercial vendor capabilities are distinguished from AVENQO integration status.
All transport/telematics integrations start strictly READ-ONLY with driver-privacy guardrails.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

# Canonical honest statuses
STATUS_CERTIFIED = "Certifié et opérationnel"
STATUS_IMPLEMENTED_PENDING = "Implémenté, certification requise"
STATUS_CONFIG_REQUIRED = "Configuration requise"
STATUS_PARTNER_REQUIRED = "Accès partenaire requis"
STATUS_PLANNED = "Planifié"
STATUS_NOT_COMPATIBLE = "Non compatible"
STATUS_NOT_VERIFIED = "Non vérifié"

COMPAT_STATUS_LABELS = (
    STATUS_CERTIFIED,
    STATUS_IMPLEMENTED_PENDING,
    STATUS_CONFIG_REQUIRED,
    STATUS_PARTNER_REQUIRED,
    STATUS_PLANNED,
    STATUS_NOT_COMPATIBLE,
    STATUS_NOT_VERIFIED,
)


@dataclass(frozen=True, slots=True)
class ConnectorMatrixEntry:
    id: str
    name: str
    category: str  # telematics_eld | tms | maintenance | fuel_payments | tolls | pos | commerce | accounting | calendar | hr | universal
    priority: str  # P1 | P2 | P3 | core
    status: str
    countries: str
    official_docs_url: str
    auth_method: str
    sandbox_available: str  # yes | partner_only | no | unknown
    partner_access_required: bool
    api_costs_note: str
    gps: str
    vehicles_drivers: str
    mileage: str
    eld_hos: str
    fuel: str
    maintenance: str
    shipments_deliveries: str
    transactions_invoices: str
    sync_mode: str  # webhook | polling | webhook+polling | import
    avenqo_modules: tuple[str, ...]
    sectors: tuple[str, ...]
    privacy_restrictions: str
    read_only_default: bool = True
    last_sync_proof: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["avenqo_modules"] = list(self.avenqo_modules)
        d["sectors"] = list(self.sectors)
        return d


def _t(
    cid: str,
    name: str,
    category: str,
    priority: str,
    status: str,
    countries: str,
    docs: str,
    auth: str,
    sandbox: str,
    partner: bool,
    cost: str,
    gps: str,
    veh: str,
    km: str,
    eld: str,
    fuel: str,
    maint: str,
    ship: str,
    tx: str,
    sync: str,
    mods: tuple[str, ...] = ("crm", "accounting", "hr", "procurement", "projects", "ocr"),
) -> ConnectorMatrixEntry:
    return ConnectorMatrixEntry(
        id=cid,
        name=name,
        category=category,
        priority=priority,
        status=status,
        countries=countries,
        official_docs_url=docs,
        auth_method=auth,
        sandbox_available=sandbox,
        partner_access_required=partner,
        api_costs_note=cost,
        gps=gps,
        vehicles_drivers=veh,
        mileage=km,
        eld_hos=eld,
        fuel=fuel,
        maintenance=maint,
        shipments_deliveries=ship,
        transactions_invoices=tx,
        sync_mode=sync,
        avenqo_modules=mods,
        sectors=("transport", "logistics", "delivery", "freight", "construction"),
        privacy_restrictions="Lecture seule; aucune modification des journaux ELD/HOS réglementaires ni commande à distance; accès chauffeur limité par RBAC.",
    )


CONNECTOR_MATRIX: tuple[ConnectorMatrixEntry, ...] = (
    # --- 18 TELEMATICS & ELD ---
    _t("isaac", "ISAAC Instruments", "telematics_eld", "P1", STATUS_IMPLEMENTED_PENDING, "CA, US", "https://www.isaacinstruments.com/", "OAuth 2.0 / API partenaire", "partner_only", True, "Contrat partenaire", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "available_to_verify", "no", "webhook+polling"),
    _t("geotab", "Geotab", "telematics_eld", "P1", STATUS_IMPLEMENTED_PENDING, "Global (130+)", "https://geotab.github.io/sdk/", "Session/API Key (MyGeotab)", "yes", False, "Inclus licence MyGeotab", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "no", "polling"),
    _t("samsara", "Samsara", "telematics_eld", "P1", STATUS_CONFIG_REQUIRED, "CA, US, EU, MX", "https://developers.samsara.com/", "OAuth 2.0 / Bearer Token", "yes", False, "Inclus plan Samsara API", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "no", "webhook+polling"),
    _t("motive", "Motive (ex-KeepTruckin)", "telematics_eld", "P1", STATUS_PARTNER_REQUIRED, "CA, US, MX", "https://developer.gomotive.com/", "OAuth 2.0 / API Key", "partner_only", True, "Plan API Motive", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "no", "webhook+polling"),
    _t("powerfleet", "Powerfleet (Fleet Complete)", "telematics_eld", "P1", STATUS_PARTNER_REQUIRED, "CA, US, EU, Global", "https://developer.fleetcomplete.com/", "OAuth 2.0 / API Key", "partner_only", True, "À confirmer partenaire", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "no", "webhook+polling"),
    _t("verizon_connect", "Verizon Connect", "telematics_eld", "P2", STATUS_PARTNER_REQUIRED, "US, CA, EU, AU", "https://developer.verizonconnect.com/", "OAuth 2.0", "partner_only", True, "Plan Reveal/Enterprise", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "no", "polling"),
    _t("platform_science", "Platform Science", "telematics_eld", "P2", STATUS_PARTNER_REQUIRED, "US, CA", "https://www.platformscience.com/", "OAuth 2.0", "partner_only", True, "Contrat partenaire", "available_to_verify", "available_to_verify", "partial_to_verify", "available_to_verify", "partial_to_verify", "partial_to_verify", "partial_to_verify", "no", "webhook+polling"),
    _t("omnitracs", "Omnitracs / Solera", "telematics_eld", "P2", STATUS_PARTNER_REQUIRED, "US, CA, MX", "https://www.omnitracs.com/", "API Key / SOAP-REST", "partner_only", True, "À confirmer partenaire", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "available_to_verify", "no", "polling"),
    _t("titan_gps", "Titan GPS", "telematics_eld", "P2", STATUS_PARTNER_REQUIRED, "CA, US", "https://titangps.com/", "API Key", "partner_only", True, "À confirmer partenaire", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "partial_to_verify", "available_to_verify", "no", "no", "polling"),
    _t("webfleet", "Webfleet", "telematics_eld", "P2", STATUS_PARTNER_REQUIRED, "EU, UK, US, Global", "https://www.webfleet.com/en_gb/webfleet/developers/", "OAuth / API Key", "partner_only", True, "Plan WEBFLEET.connect", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "no", "polling"),
    _t("eroad", "EROAD", "telematics_eld", "P3", STATUS_PLANNED, "NZ, AU, US, CA", "https://www.eroad.com/", "OAuth 2.0 / API Key", "partner_only", True, "À vérifier", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "no", "no", "polling"),
    _t("wialon", "Wialon", "telematics_eld", "P3", STATUS_PLANNED, "Global", "https://sdk.wialon.com/", "Token API", "yes", False, "Selon hébergeur Wialon", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "available_to_verify", "available_to_verify", "no", "no", "polling"),
    _t("gps_trackit", "GPS Trackit", "telematics_eld", "P3", STATUS_PLANNED, "US, CA", "https://gpstrackit.com/", "API Key", "partner_only", True, "À vérifier", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "partial_to_verify", "available_to_verify", "no", "no", "polling"),
    _t("teletrac_navman", "Teletrac Navman", "telematics_eld", "P3", STATUS_PLANNED, "US, CA, UK, AU, NZ", "https://www.teletracnavman.com/", "OAuth 2.0 / API Key", "partner_only", True, "À vérifier", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "no", "polling"),
    _t("azuga", "Azuga", "telematics_eld", "P3", STATUS_PLANNED, "US, CA, Global", "https://www.azuga.com/", "OAuth 2.0 / API Key", "partner_only", True, "À vérifier", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "available_to_verify", "available_to_verify", "no", "no", "polling"),
    _t("zonar", "Zonar", "telematics_eld", "P3", STATUS_PLANNED, "US, CA", "https://www.zonarsystems.com/", "API Key / OAuth", "partner_only", True, "À vérifier", "available_to_verify", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "available_to_verify", "no", "no", "polling"),
    _t("linxup", "Linxup", "telematics_eld", "P3", STATUS_PLANNED, "US, CA", "https://www.linxup.com/", "API Key", "partner_only", True, "À vérifier", "available_to_verify", "available_to_verify", "available_to_verify", "partial_to_verify", "partial_to_verify", "available_to_verify", "no", "no", "polling"),
    _t("trimble", "Trimble Transportation", "telematics_eld", "P3", STATUS_PLANNED, "US, CA, EU", "https://developer.trimble.com/", "OAuth 2.0", "partner_only", True, "À vérifier", "available_to_verify", "partial_to_verify", "partial_to_verify", "partial_to_verify", "partial_to_verify", "partial_to_verify", "partial_to_verify", "no", "webhook+polling"),
    # --- 9 TMS ---
    _t("truckmate", "TruckMate (Trimble)", "tms", "P1", STATUS_PARTNER_REQUIRED, "CA, US", "https://developer.trimble.com/", "REST API / API Key", "partner_only", True, "Licence TruckMate API", "no", "available_to_verify", "partial_to_verify", "no", "no", "no", "available_to_verify", "available_to_verify", "polling"),
    _t("mcleod", "McLeod LoadMaster", "tms", "P1", STATUS_PARTNER_REQUIRED, "US, CA", "https://www.mcleodsoftware.com/", "REST API / OAuth", "partner_only", True, "Licence McLeod API", "no", "available_to_verify", "partial_to_verify", "no", "no", "no", "available_to_verify", "available_to_verify", "webhook+polling"),
    _t("rose_rocket", "Rose Rocket", "tms", "P1", STATUS_PARTNER_REQUIRED, "CA, US", "https://docs.roserocket.com/", "OAuth 2.0", "partner_only", True, "Plan Rose Rocket", "no", "available_to_verify", "no", "no", "no", "no", "available_to_verify", "available_to_verify", "webhook+polling"),
    _t("tailwind_tms", "Tailwind TMS", "tms", "P2", STATUS_PLANNED, "CA, US", "https://www.tailwindtransportationsoftware.com/", "REST API Key", "partner_only", True, "À vérifier", "no", "available_to_verify", "no", "no", "no", "no", "available_to_verify", "available_to_verify", "polling"),
    _t("descartes", "Descartes", "tms", "P2", STATUS_PLANNED, "Global", "https://www.descartes.com/", "OAuth / EDI / REST", "partner_only", True, "Contrat entreprise", "partial_to_verify", "partial_to_verify", "no", "no", "no", "no", "available_to_verify", "partial_to_verify", "webhook+polling"),
    _t("cargowise", "CargoWise", "tms", "P2", STATUS_PLANNED, "Global", "https://www.cargowise.com/", "eAdapter / XML-REST", "partner_only", True, "Contrat partenaire", "no", "no", "no", "no", "no", "no", "available_to_verify", "available_to_verify", "webhook+polling"),
    _t("alpega", "Alpega TMS", "tms", "P3", STATUS_PLANNED, "EU, Global", "https://www.alpegagroup.com/", "REST / EDI", "partner_only", True, "À vérifier", "no", "no", "no", "no", "no", "no", "available_to_verify", "partial_to_verify", "polling"),
    _t("transporeon", "Transporeon", "tms", "P3", STATUS_PLANNED, "EU, Global", "https://www.transporeon.com/", "OAuth 2.0 / REST", "partner_only", True, "À vérifier", "partial_to_verify", "no", "no", "no", "no", "no", "available_to_verify", "partial_to_verify", "webhook+polling"),
    _t("sap_tm", "SAP Transportation Management", "tms", "P3", STATUS_PLANNED, "Global", "https://api.sap.com/", "OAuth 2.0 / OData", "partner_only", True, "Licence SAP", "no", "partial_to_verify", "no", "no", "no", "no", "available_to_verify", "available_to_verify", "polling"),
    # --- 2 MAINTENANCE ---
    _t("fleetio", "Fleetio", "maintenance", "P1", STATUS_PARTNER_REQUIRED, "CA, US, Global", "https://developer.fleetio.com/", "API Key + Account Token", "yes", False, "Inclus plan Fleetio", "no", "available_to_verify", "available_to_verify", "no", "available_to_verify", "available_to_verify", "no", "available_to_verify", "webhook+polling", ("accounting", "procurement", "ocr")),
    _t("fullbay", "Fullbay", "maintenance", "P2", STATUS_PLANNED, "US, CA", "https://www.fullbay.com/", "REST API Key", "partner_only", True, "À vérifier", "no", "available_to_verify", "partial_to_verify", "no", "no", "available_to_verify", "no", "available_to_verify", "polling", ("accounting", "procurement", "ocr")),
    # --- 6 FUEL & PAYMENTS ---
    _t("wex", "WEX", "fuel_payments", "P1", STATUS_PARTNER_REQUIRED, "US, CA, Global", "https://www.wexinc.com/", "OAuth / SFTP", "partner_only", True, "Contrat WEX", "no", "partial_to_verify", "partial_to_verify", "no", "available_to_verify", "no", "no", "available_to_verify", "polling", ("accounting", "ocr")),
    _t("comdata", "Comdata", "fuel_payments", "P2", STATUS_PLANNED, "US, CA", "https://www.comdata.com/", "API Key / SFTP", "partner_only", True, "Contrat Comdata", "no", "partial_to_verify", "no", "no", "available_to_verify", "no", "no", "available_to_verify", "polling", ("accounting", "ocr")),
    _t("efs", "EFS (WEX)", "fuel_payments", "P2", STATUS_PLANNED, "US, CA", "https://www.wexinc.com/", "SFTP / API", "partner_only", True, "Contrat EFS", "no", "no", "no", "no", "available_to_verify", "no", "no", "available_to_verify", "polling", ("accounting",)),
    _t("dkv_mobility", "DKV Mobility", "fuel_payments", "P3", STATUS_PLANNED, "EU", "https://www.dkv-mobility.com/", "REST API / OAuth", "partner_only", True, "Contrat DKV", "no", "no", "no", "no", "available_to_verify", "no", "no", "available_to_verify", "polling", ("accounting",)),
    _t("uta_edenred", "UTA Edenred", "fuel_payments", "P3", STATUS_PLANNED, "EU", "https://www.uta.com/", "SFTP / API", "partner_only", True, "Contrat UTA", "no", "no", "no", "no", "available_to_verify", "no", "no", "available_to_verify", "polling", ("accounting",)),
    _t("fuelcloud", "FuelCloud", "fuel_payments", "P3", STATUS_PLANNED, "US, CA", "https://fuelcloud.com/", "REST API", "partner_only", True, "À vérifier", "no", "no", "no", "no", "available_to_verify", "no", "no", "available_to_verify", "polling", ("accounting", "procurement")),
    # --- 2 TOLLS ---
    _t("prepass", "PrePass", "tolls", "P2", STATUS_PLANNED, "US, CA", "https://prepass.com/", "Partenaire / Export", "no", True, "À vérifier", "no", "no", "no", "no", "no", "no", "partial_to_verify", "available_to_verify", "import", ("accounting",)),
    _t("bestpass", "Bestpass", "tolls", "P2", STATUS_PLANNED, "US, CA", "https://www.bestpass.com/", "API / Export CSV", "partner_only", True, "À vérifier", "no", "no", "no", "no", "no", "no", "partial_to_verify", "available_to_verify", "import", ("accounting",)),
    # --- POS, COMMERCE, ACCOUNTING, CALENDAR & UNIVERSAL ---
    ConnectorMatrixEntry("square_pos", "Square POS", "pos", "P1", STATUS_CONFIG_REQUIRED, "CA, US, UK, AU, JP, FR, ES", "https://developer.squareup.com/", "OAuth 2.0 (lecture seule)", "yes", False, "Gratuit API Square", "no", "partial", "no", "no", "no", "no", "available", "available", "webhook+polling", ("retail", "accounting", "crm", "ocr"), ("restaurant", "hospitality", "retail", "ecommerce", "salon", "beauty", "bakery", "cafe", "bar", "automotive"), "Lecture seule; aucun PAN/CVC stocké."),
    ConnectorMatrixEntry("lightspeed_restaurant", "Lightspeed Restaurant", "pos", "P2", STATUS_PARTNER_REQUIRED, "CA, US, EU, AU", "https://developers.lightspeedhq.com/", "OAuth 2.0", "partner_only", True, "Accès partenaire Lightspeed", "no", "partial", "no", "no", "no", "no", "available_to_verify", "available_to_verify", "webhook+polling", ("retail", "accounting", "crm"), ("restaurant", "hospitality", "cafe", "bar", "retail"), "Lecture seule; aucune prise de commande à distance."),
    ConnectorMatrixEntry("shopify", "Shopify", "commerce", "P1", STATUS_IMPLEMENTED_PENDING, "Global", "https://shopify.dev/docs/api", "OAuth 2.0", "yes", False, "Inclus plan Shopify", "no", "no", "no", "no", "no", "no", "available", "available", "webhook+polling", ("retail", "accounting", "crm", "marketing"), ("retail", "ecommerce", "wholesale", "fashion", "electronics", "manufacturing"), "Isolation multi-tenant stricte."),
    ConnectorMatrixEntry("woocommerce", "WooCommerce", "commerce", "P1", STATUS_CERTIFIED, "Global", "https://woocommerce.github.io/woocommerce-rest-api-docs/", "OAuth / REST Consumer Keys", "yes", False, "Gratuit plugin WooCommerce", "no", "no", "no", "no", "no", "no", "available", "available", "webhook+polling", ("retail", "accounting", "crm", "marketing"), ("retail", "ecommerce", "wholesale", "fashion", "electronics"), "Certifié en Sandbox TEST (commandes, paiements, remboursements).", last_sync_proof="phase91_woocommerce_e2e_video.webm"),
    ConnectorMatrixEntry("quickbooks", "QuickBooks Online", "accounting", "P1", STATUS_CONFIG_REQUIRED, "CA, US, UK, Global", "https://developer.intuit.com/", "OAuth 2.0", "yes", False, "Gratuit API Intuit", "no", "no", "no", "no", "no", "no", "no", "available_to_verify", "webhook+polling", ("accounting", "ocr"), ("all",), "Accès en lecture/export comptable autorisé."),
    ConnectorMatrixEntry("xero", "Xero", "accounting", "P1", STATUS_PARTNER_REQUIRED, "Global", "https://developer.xero.com/", "OAuth 2.0", "yes", False, "Selon palier Xero", "no", "no", "no", "no", "no", "no", "no", "available_to_verify", "webhook+polling", ("accounting",), ("all",), "Autorisation explicite par entreprise."),
    ConnectorMatrixEntry("sage", "Sage Accounting", "accounting", "P1", STATUS_PLANNED, "CA, US, EU, UK", "https://developer.sage.com/", "OAuth 2.0", "partner_only", True, "À vérifier", "no", "no", "no", "no", "no", "no", "no", "available_to_verify", "polling", ("accounting",), ("all",), "Lecture seule par défaut."),
    ConnectorMatrixEntry("odoo", "Odoo", "accounting", "P2", STATUS_PLANNED, "Global", "https://www.odoo.com/documentation/", "API Key / XML-RPC / REST", "yes", False, "Selon édition Odoo", "no", "partial", "no", "no", "no", "partial", "available_to_verify", "available_to_verify", "polling", ("accounting", "procurement", "manufacturing", "crm"), ("manufacturing", "wholesale", "retail", "transport", "construction"), "Isolation par instance et tenant."),
    ConnectorMatrixEntry("google_calendar", "Google Calendar", "calendar", "P1", STATUS_CONFIG_REQUIRED, "Global", "https://developers.google.com/calendar", "OAuth 2.0", "yes", False, "Gratuit quotas Google", "no", "no", "no", "no", "no", "no", "no", "no", "webhook+polling", ("crm", "hr"), ("all",), "Scopes calendrier minimaux."),
    ConnectorMatrixEntry("outlook_calendar", "Microsoft Outlook Calendar", "calendar", "P2", STATUS_PLANNED, "Global", "https://learn.microsoft.com/graph/", "OAuth 2.0 (MS Graph)", "yes", False, "Inclus Microsoft 365", "no", "no", "no", "no", "no", "no", "no", "no", "webhook+polling", ("crm", "hr"), ("all",), "Autorisation MS Graph minimale."),
    ConnectorMatrixEntry("universal_webhook", "Webhook AVENQO universel", "universal", "core", STATUS_CERTIFIED, "Global", "/docs", "HMAC-SHA256 signé", "yes", False, "Inclus AVENQO", "available", "available", "available", "no", "available", "available", "available", "available", "webhook", ("retail", "crm", "accounting", "ocr", "hr", "procurement", "projects", "manufacturing"), ("all",), "Signature HMAC vérifiée, idempotence stricte.", last_sync_proof="phase3d_worldwide_sse"),
    ConnectorMatrixEntry("universal_csv_excel_pdf", "Importation CSV / Excel / PDF / JSON", "universal", "core", STATUS_CERTIFIED, "Global", "/docs", "Upload authentifié multi-tenant", "yes", False, "Inclus AVENQO", "available", "available", "available", "no", "available", "available", "available", "available", "import", ("retail", "crm", "accounting", "ocr", "hr", "procurement", "projects", "manufacturing"), ("all",), "Quarantaine, validation MIME, FORCE RLS.", last_sync_proof="stress_500mb_csv_report.json"),
)


def recommend_connectors_for_sector(sector_code: str, *, search: str = "", include_all: bool = False) -> list[dict[str, Any]]:
    sec = (sector_code or "").strip().lower()
    is_transport = any(k in sec for k in ("transport", "logistic", "freight", "truck", "delivery", "courier", "fleet"))
    is_hospitality = any(k in sec for k in ("restaurant", "hospital", "hotel", "cafe", "bar", "bakery", "cater", "food"))
    is_retail = any(k in sec for k in ("retail", "commerce", "ecom", "shop", "fashion", "wholesale", "store", "boutique"))
    is_manufacturing = any(k in sec for k in ("manufactur", "industr", "factory", "plant", "construct"))
    q = (search or "").strip().lower()

    results: list[dict[str, Any]] = []
    for entry in CONNECTOR_MATRIX:
        if q and q not in entry.name.lower() and q not in entry.category.lower() and q not in entry.id.lower():
            continue
        if not include_all:
            if "all" in entry.sectors:
                pass
            elif is_transport and entry.category in {"telematics_eld", "tms", "maintenance", "fuel_payments", "tolls", "accounting", "calendar", "universal"}:
                pass
            elif is_hospitality and entry.category in {"pos", "accounting", "calendar", "universal"}:
                pass
            elif is_retail and entry.category in {"pos", "commerce", "accounting", "calendar", "universal"}:
                pass
            elif is_manufacturing and entry.id in {"odoo", "quickbooks", "xero", "sage", "google_calendar", "universal_webhook", "universal_csv_excel_pdf"}:
                pass
            elif sec and any(s in sec or sec in s for s in entry.sectors):
                pass
            elif not sec:
                pass
            else:
                continue
        results.append(entry.to_dict())
    return results


def matrix_summary() -> dict[str, Any]:
    counts: dict[str, int] = {}
    cats: dict[str, int] = {}
    for e in CONNECTOR_MATRIX:
        counts[e.status] = counts.get(e.status, 0) + 1
        cats[e.category] = cats.get(e.category, 0) + 1
    return {
        "total_connectors": len(CONNECTOR_MATRIX),
        "by_status": counts,
        "by_category": cats,
        "status_legend": list(COMPAT_STATUS_LABELS),
        "read_only_policy": "All transport/telematics and POS integrations start strictly read-only.",
    }
