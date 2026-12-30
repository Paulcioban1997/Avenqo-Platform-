"""Universal Adaptive Business Engine v1 covering all 54 canonical AVENQO sectors.

Strictly deterministic configuration templates: job titles NEVER automatically escalate
platform RBAC permissions, and every connector/feature reports its honest maturity status.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from shared.company_sectors import COMPANY_SECTORS

ENGINE_VERSION = "v1"


@dataclass(frozen=True, slots=True)
class SectorBlueprint:
    sector_code: str
    features: tuple[str, ...]
    kpis: tuple[str, ...]
    positions: tuple[str, ...]
    connectors: tuple[str, ...]
    permissions: tuple[str, ...]
    human_validations: tuple[str, ...]
    ai_context: str
    maturity: str  # operational | prototype_sandbox | planned | partner_required


_SPECIFIC_BLUEPRINTS: dict[str, SectorBlueprint] = {
    "transport": SectorBlueprint(
        sector_code="transport",
        features=("Dispatch Center (AVENQO Fleet Control)", "Documents de transport (BOL / POD / OCR)", "Espace Chauffeur HOS / ELD (AVENQO Driver)"),
        kpis=("Chauffeurs actifs", "En mission", "En repos", "Livraisons à l'heure", "BOL/POD rapprochés"),
        positions=("Président / propriétaire", "Directeur des opérations", "Dispatcher", "Chauffeur", "Comptable", "Mécanicien"),
        connectors=("samsara", "isaac_instruments", "geotab", "poc_connect"),
        permissions=("data:read", "transport:dispatch", "transport:driver_self", "ocr:read", "accounting:read"),
        human_validations=("Décision finale d'assignation par le dispatcher", "Heures ELD officielles en lecture seule uniquement", "Validation comptable des POD"),
        ai_context="Assistant logistique limité au périmètre autorisé. Ne modifie jamais les journaux ELD certifiés.",
        maturity="operational",
    ),
    "delivery_courier": SectorBlueprint(
        sector_code="delivery_courier",
        features=("Dispatch de tournées", "Suivi livraisons & POD"),
        kpis=("Colis livrés", "Retards", "POD signés"),
        positions=("Directeur logistique", "Dispatcher", "Livreur / coursier", "Agent service client"),
        connectors=("samsara", "poc_connect", "shipstation"),
        permissions=("data:read", "transport:dispatch", "transport:driver_self"),
        human_validations=("Confirmation de livraison signée", "Validation des exceptions d'itinéraire"),
        ai_context="Suivi des livraisons et alertes de retard sans modification des preuves signées.",
        maturity="operational",
    ),
    "pharmacy": SectorBlueprint(
        sector_code="pharmacy",
        features=("Inventaire & comptage assisté (prototype synthétique)", "Flux administratif de préparation des ordonnances"),
        kpis=("Articles en stock", "Comptages à valider", "Ordonnances en file administrative"),
        positions=("Pharmacien propriétaire", "Pharmacien", "Technicien en pharmacie", "Assistant technique", "Caissier", "Comptable"),
        connectors=("pos", "quickbooks", "xero"),
        permissions=("data:read", "pharmacy:inventory", "pharmacy:prep_queue", "pharmacy:pharmacist_review"),
        human_validations=("Validation obligatoire du pharmacien avant remise", "Confirmation humaine de tout comptage assisté", "Aucun diagnostic ni calcul de posologie"),
        ai_context="Prototype strictement administratif et synthétique. Interdiction absolue de diagnostic, choix thérapeutique ou délivrance automatique.",
        maturity="operational",
    ),
    "retail": SectorBlueprint(
        sector_code="retail",
        features=("Transactions & Reçus", "Gestion des stocks & ventes"),
        kpis=("Ventes nettes", "Panier moyen", "Remboursements", "Ruptures de stock"),
        positions=("Propriétaire", "Gérant de magasin", "Caissier", "Responsable inventaire", "Comptable"),
        connectors=("shopify", "woocommerce", "square", "clover", "lightspeed_retail"),
        permissions=("data:read", "retail:read", "accounting:read"),
        human_validations=("Validation des remboursements exceptionnels", "Approbation des écritures comptables"),
        ai_context="Analyse descriptive et suivi des ventes sans consommation IA sur les opérations ordinaires.",
        maturity="operational",
    ),
    "restaurant": SectorBlueprint(
        sector_code="restaurant",
        features=("Tableau de bord Restaurant & POS", "Gestion des commandes & tables", "Inventaire des ingrédients & marges", "Rapprochement comptable & reçus A4/58mm/80mm"),
        kpis=("Chiffre d'affaires", "Ventes brutes et nettes", "Facture moyenne", "Pourboires", "Taxes", "Remboursements", "Ventes par heure", "Marges par produit"),
        positions=(
            "Propriétaire", "Directeur général", "Directeur de restaurant", "Gestionnaire régional",
            "Comptable", "Serveur", "Caissier", "Chef de cuisine",
            "Responsable des stocks", "Responsable des achats", "Responsable RH",
            "Responsable marketing", "Responsable informatique",
        ),
        connectors=("square", "shopify_pos", "generic_pos_import", "lightspeed_restaurant", "toast"),
        permissions=("data:read", "retail:read", "accounting:read", "hr:read", "marketing:read", "procurement:read", "manufacturing:read"),
        human_validations=("Clôture de caisse journalière", "Validation des remboursements et rapprochements bancaires", "Approbation des commandes fournisseurs"),
        ai_context="Pilotage intelligent des ventes, tables, ingrédients et marges restauration à partir des seules données POS autorisées.",
        maturity="operational",
    ),
    "construction": SectorBlueprint(
        sector_code="construction",
        features=("Planification des chantiers", "Suivi des matériaux & coûts"),
        kpis=("Chantiers actifs", "Budget vs réel", "Retards jalons"),
        positions=("Entrepreneur général", "Chargé de projet", "Contremaître", "Estimateur", "Comptable"),
        connectors=("quickbooks", "sage", "xero"),
        permissions=("data:read", "ocr:read", "accounting:read"),
        human_validations=("Approbation des bons de commande et décomptes",),
        ai_context="Suivi documentaire et budgétaire de chantiers.",
        maturity="operational",
    ),
    "medical": SectorBlueprint(
        sector_code="medical",
        features=("Gestion administrative des rendez-vous", "Organisation administrative & facturation"),
        kpis=("Rendez-vous confirmés", "Taux de présence", "Factures émises"),
        positions=("Directeur de clinique", "Secrétaire médicale", "Professionnel autorisé", "Comptable"),
        connectors=("google_calendar", "outlook_calendar"),
        permissions=("data:read", "crm:read", "ocr:read"),
        human_validations=("Validation administrative des dossiers sensibles", "Zéro décision clinique automatisée"),
        ai_context="Espace purement administratif avec protection renforcée des données.",
        maturity="operational",
    ),
    "auto": SectorBlueprint(
        sector_code="auto",
        features=("Ordres de réparation", "Gestion des pièces"),
        kpis=("Ordres ouverts", "Délai moyen atelier", "Ventes pièces"),
        positions=("Propriétaire", "Chef d'atelier", "Mécanicien", "Conseiller service"),
        connectors=("square", "quickbooks"),
        permissions=("data:read", "crm:read", "ocr:read", "accounting:read"),
        human_validations=("Approbation du devis par le client",),
        ai_context="Suivi des réparations et des pièces détachées.",
        maturity="operational",
    ),
    "manufacturing": SectorBlueprint(
        sector_code="manufacturing",
        features=("Suivi de production", "Contrôle qualité"),
        kpis=("Unités produites", "Taux de rebut", "Disponibilité machines"),
        positions=("Directeur d'usine", "Superviseur production", "Inspecteur qualité", "Logisticien"),
        connectors=("odoo", "sap", "quickbooks"),
        permissions=("data:read", "retail:read", "ocr:read", "accounting:read"),
        human_validations=("Libération des lots après inspection qualité",),
        ai_context="Pilotage de production industrielle et traçabilité.",
        maturity="operational",
    ),
    "hospitality": SectorBlueprint(
        sector_code="hospitality",
        features=("Réservations", "Gestion des chambres & occupation"),
        kpis=("Taux d'occupation", "Arrivées / départs", "Revenu par chambre"),
        positions=("Directeur hôtel", "Réceptionniste", "Responsable entretien", "Comptable"),
        connectors=("stripe", "google_calendar", "quickbooks"),
        permissions=("data:read", "crm:read", "accounting:read"),
        human_validations=("Validation des surclassements et remboursements",),
        ai_context="Pilotage hôtelier et suivi de l'occupation.",
        maturity="operational",
    ),
    "agriculture": SectorBlueprint(
        sector_code="agriculture",
        features=("Suivi des activités agricoles", "Inventaire des équipements"),
        kpis=("Rendements saisis", "Entretiens à venir", "Coûts intrants"),
        positions=("Exploitant", "Chef de culture", "Technicien", "Comptable"),
        connectors=("quickbooks", "xero"),
        permissions=("data:read", "accounting:read", "ocr:read"),
        human_validations=("Validation des lots et déclarations",),
        ai_context="Suivi d'exploitation et maintenance des équipements.",
        maturity="operational",
    ),
    "real_estate": SectorBlueprint(
        sector_code="real_estate",
        features=("Gestion des propriétés", "Suivi des demandes & baux"),
        kpis=("Biens actifs", "Demandes ouvertes", "Taux d'occupation"),
        positions=("Courtier / Directeur", "Gestionnaire immobilier", "Adjoint administratif", "Comptable"),
        connectors=("google_calendar", "quickbooks", "stripe"),
        permissions=("data:read", "crm:read", "ocr:read", "accounting:read"),
        human_validations=("Validation des baux et renouvellements",),
        ai_context="Gestion immobilière et relation locataires/clients.",
        maturity="operational",
    ),
    "it_services": SectorBlueprint(
        sector_code="it_services",
        features=("Tickets de support", "Gestion des interventions & projets"),
        kpis=("Tickets ouverts", "Temps de résolution", "Heures facturables"),
        positions=("Directeur TI", "Ingénieur / Technicien", "Chef de projet", "Comptable"),
        connectors=("google_calendar", "stripe", "quickbooks"),
        permissions=("data:read", "crm:read", "accounting:read"),
        human_validations=("Validation des livrables et mises en production",),
        ai_context="Support technique et suivi des mandats TI.",
        maturity="operational",
    ),
    "beauty": SectorBlueprint(
        sector_code="beauty",
        features=("Rendez-vous", "Gestion des produits & ventes"),
        kpis=("Rendez-vous réalisés", "Ventes produits", "Taux de rétention"),
        positions=("Propriétaire", "Styliste / Esthéticienne", "Réceptionniste"),
        connectors=("square", "google_calendar", "meta_ads"),
        permissions=("data:read", "crm:read", "marketing:read"),
        human_validations=("Validation des annulations facturées",),
        ai_context="Planification rendez-vous et fidélisation client.",
        maturity="operational",
    ),
    "consulting": SectorBlueprint(
        sector_code="consulting",
        features=("Gestion des mandats", "Suivi des heures facturables"),
        kpis=("Mandats actifs", "Heures facturables", "Encaissements"),
        positions=("Associé / Directeur", "Consultant", "Analyste", "Comptable"),
        connectors=("google_calendar", "quickbooks", "xero"),
        permissions=("data:read", "crm:read", "accounting:read"),
        human_validations=("Validation des feuilles de temps et factures",),
        ai_context="Suivi des mandats, projets et facturation.",
        maturity="operational",
    ),
}



# Explicit suggestions for the new activities with no dedicated engine. These
# configure actual workspace defaults and role suggestions, not new connectors
# or data sources. The maturity remains planned until industry-specific data,
# computations and integrations are implemented and verified.
_EXTENDED_CUSTOM_CONTEXT: dict[str, tuple[str, tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    "mining_resources": ("Suivi administratif des sites et des ressources", ("Dépenses par site", "Documents à vérifier"), ("Responsable de site", "Responsable sécurité", "Comptable"), ("Revue humaine des documents et dépenses",)),
    "energy_utilities": ("Suivi administratif des interventions et contrats", ("Demandes ouvertes", "Coûts des interventions"), ("Responsable exploitation", "Technicien", "Comptable"), ("Validation des interventions par le responsable",)),
    "environment_waste": ("Suivi des clients, collectes et justificatifs", ("Demandes de collecte", "Justificatifs en attente"), ("Coordinateur", "Agent terrain", "Comptable"), ("Validation des déclarations et justificatifs",)),
    "scientific_research": ("Suivi documentaire et budgétaire des projets de recherche", ("Dépenses par projet", "Documents à examiner"), ("Responsable recherche", "Chercheur", "Gestionnaire de projet"), ("Revue scientifique humaine obligatoire",)),
    "media_journalism": ("Gestion des contacts, documents et campagnes", ("Contacts suivis", "Campagnes en préparation"), ("Rédacteur", "Responsable éditorial", "Responsable commercial"), ("Validation éditoriale avant publication",)),
    "aviation_aerospace": ("Suivi administratif des dossiers et coûts", ("Dossiers ouverts", "Dépenses par projet"), ("Responsable opérations", "Technicien documentation", "Comptable"), ("Aucune décision de sécurité aérienne automatisée",)),
    "arts_entertainment": ("Gestion des contacts, projets artistiques et campagnes", ("Contacts actifs", "Campagnes en cours"), ("Responsable artistique", "Coordinateur", "Chargé de communication"), ("Validation des engagements et campagnes",)),
    "community_nonprofit": ("Gestion des contacts, documents et budgets associatifs", ("Contacts suivis", "Dépenses enregistrées"), ("Coordinateur", "Responsable programmes", "Trésorier"), ("Validation humaine des dépenses et données sensibles",)),
    "crafts": ("Gestion des clients, devis et pièces justificatives", ("Demandes clients", "Transactions enregistrées"), ("Artisan", "Responsable atelier", "Comptable"), ("Validation des devis et factures",)),
}


def _extension_custom_blueprint(sector_code: str, recommended_modules: tuple[str, ...]) -> SectorBlueprint:
    process, kpis, positions, validations = _EXTENDED_CUSTOM_CONTEXT[sector_code]
    return SectorBlueprint(
        sector_code=sector_code,
        features=(process, "Gestion des documents et tâches selon les modules autorisés"),
        kpis=kpis,
        positions=("Propriétaire / Directeur", *positions),
        connectors=("avenqo_api",),
        permissions=("data:read", *tuple(f"{m}:read" for m in recommended_modules[:3])),
        human_validations=validations,
        ai_context=f"{process}. Utiliser uniquement les données autorisées et ne jamais inventer de mesures.",
        maturity="operational",
    )


def _default_blueprint(sector_code: str, engine_sector: str, recommended_modules: tuple[str, ...]) -> SectorBlueprint:
    return SectorBlueprint(
        sector_code=sector_code,
        features=("Tableau de bord sectoriel & KPI", "Transactions, documents & suivi opérationnel"),
        kpis=("Activités enregistrées", "Revenus / transactions", "Tâches ouvertes"),
        positions=("Propriétaire / Directeur", "Responsable opérations", "Spécialiste métier", "Comptable"),
        connectors=("avenqo_api", "quickbooks", "stripe"),
        permissions=("data:read", *tuple(f"{m}:read" for m in recommended_modules[:3])),
        human_validations=("Validation humaine des décisions métier et financières",),
        ai_context=f"Configuration générale adaptative ({engine_sector}) sans élévation automatique des permissions.",
        maturity="operational",
    )


def get_sector_blueprint(sector_code: str) -> SectorBlueprint:
    code = (sector_code or "").strip().lower()
    if code in _SPECIFIC_BLUEPRINTS:
        return _SPECIFIC_BLUEPRINTS[code]
    match = next((s for s in COMPANY_SECTORS if s.code == code), None)
    if match:
        if code in _EXTENDED_CUSTOM_CONTEXT:
            return _extension_custom_blueprint(code, match.recommended_modules)
        return _default_blueprint(match.code, match.engine_sector, match.recommended_modules)
    return _default_blueprint("custom", "custom", ("crm", "accounting"))


def list_all_sector_blueprints() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for sector in COMPANY_SECTORS:
        bp = get_sector_blueprint(sector.code)
        data = asdict(bp)
        data["engine_sector"] = sector.engine_sector
        data["recommended_modules"] = list(sector.recommended_modules)
        data["engine_version"] = ENGINE_VERSION
        items.append(data)
    return items
