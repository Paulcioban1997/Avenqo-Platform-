"""AVENQO Adaptive Workforce Intelligence Engine (Phase 9).

Native transversal capability (NOT a billable module).

Understands ANY profession — from international occupation catalogs OR free-text custom titles —
and proposes a genuinely tailored workspace grounded STRICTLY in real AVENQO modules/routes.

SECURITY INVARIANTS:
- Job title (catalog or free-text custom) NEVER elevates technical RBAC permissions.
- AI suggestions ALWAYS carry `requires_owner_approval: True` and are NEVER auto-granted.
- Judicial roles (`Juge`, `Judge`, `Magistrat`) explicitly enforce `no_ai_judicial_decisions: True`.
- Zero invented connectors or nonexistent modules.
- Strict multi-tenant isolation.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.permission_grants import effective_permissions
from backend.app.models.base import UserRole
from backend.app.models.company import Company
from backend.app.models.user import User
from backend.app.models.workspace import EmployeeWorkspaceProfile
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from backend.app.services.company_sector_profile import primary_company_sector_code
from shared.company_sectors import company_sector
from shared.company_subsectors import is_company_subsector_code
from shared.ai_engine.contracts import TenantContext

_REPO_ROOT = Path(__file__).resolve().parents[3]
_INTL_OCC_PATH = _REPO_ROOT / "shared" / "occupations" / "international_occupations.json"
_WW_OCC_PATH = _REPO_ROOT / "shared" / "worldwide_catalogs" / "data" / "worldwide_occupations_catalog.json"

_OCCUPATIONS_CACHE: list[dict[str, str]] | None = None

# Canonical real AVENQO routes & module requirements (never invent nonexistent tools)
_AVAILABLE_SECTIONS: dict[str, dict[str, Any]] = {
    "home": {"href": "/home", "label_fr": "Accueil", "label_en": "Home", "module": None},
    "my_day": {"href": "/my-day", "label_fr": "Ma journée", "label_en": "My Day", "module": None},
    "dashboard": {"href": "/dashboard", "label_fr": "Tableau de bord", "label_en": "Dashboard", "module": None},
    "enterprise_intelligence": {
        "href": "/enterprise-intelligence",
        "label_fr": "Mon activité",
        "label_en": "My Business",
        "module": "retail",
    },
    "accounting": {"href": "/accounting", "label_fr": "Comptabilité", "label_en": "Accounting", "module": "accounting"},
    "sales_receipts": {
        "href": "/accounting?tab=sales",
        "label_fr": "Ventes & Reçus",
        "label_en": "Sales & Receipts",
        "module": "accounting",
    },
    "crm": {"href": "/crm", "label_fr": "CRM & Rendez-vous", "label_en": "CRM & Appointments", "module": "crm"},
    "crm_calendar": {
        "href": "/crm?tab=appointments",
        "label_fr": "Calendrier",
        "label_en": "Calendar",
        "module": "crm",
    },
    "hr": {"href": "/hr", "label_fr": "Ressources humaines", "label_en": "Human Resources", "module": "hr"},
    "marketing": {"href": "/marketing", "label_fr": "Marketing", "label_en": "Marketing", "module": "marketing"},
    "documents": {
        "href": "/documents-storage",
        "label_fr": "Documents & Données",
        "label_en": "Documents & Data",
        "module": None,
    },
    "ocr": {"href": "/ocr", "label_fr": "OCR & Extraction", "label_en": "OCR & Extraction", "module": "ocr"},
    "legal": {"href": "/legal", "label_fr": "Juridique", "label_en": "Legal", "module": "legal"},
    "voice": {"href": "/voice", "label_fr": "Voice AI", "label_en": "Voice AI", "module": "voice"},
    "dispatch": {
        "href": "/sector/transport/dispatch",
        "label_fr": "Dispatch & Flotte",
        "label_en": "Dispatch & Fleet",
        "module": None,
    },
    "driver": {
        "href": "/sector/transport/driver",
        "label_fr": "Mes livraisons",
        "label_en": "My deliveries",
        "module": None,
    },
    "team": {"href": "/employees", "label_fr": "Équipe & Accès", "label_en": "Team & Access", "module": None},
    "settings": {"href": "/settings", "label_fr": "Paramètres", "label_en": "Settings", "module": None},
}


def load_occupations_catalog() -> list[dict[str, str]]:
    global _OCCUPATIONS_CACHE
    if _OCCUPATIONS_CACHE is not None:
        return _OCCUPATIONS_CACHE

    seen: set[str] = set()
    items: list[dict[str, str]] = []

    if _INTL_OCC_PATH.exists():
        try:
            raw = json.loads(_INTL_OCC_PATH.read_text(encoding="utf-8"))
            for row in raw.get("occupations") or []:
                oid = str(row.get("id") or "").strip()
                if not oid or oid in seen:
                    continue
                seen.add(oid)
                items.append({
                    "code": oid,
                    "fr": str(row.get("fr") or oid),
                    "en": str(row.get("en") or row.get("fr") or oid),
                    "family": str(row.get("family") or "general"),
                    "source": "international",
                })
        except Exception:
            pass

    if _WW_OCC_PATH.exists():
        try:
            raw_ww = json.loads(_WW_OCC_PATH.read_text(encoding="utf-8"))
            rows = raw_ww if isinstance(raw_ww, list) else (raw_ww.get("occupations") or raw_ww.get("items") or [])
            for row in rows:
                if not isinstance(row, dict):
                    continue
                oid = str(row.get("code") or row.get("id") or "").strip()
                if not oid or oid in seen:
                    continue
                seen.add(oid)
                fr = str(row.get("fr") or row.get("title_fr") or row.get("label_fr") or row.get("title") or oid)
                en = str(row.get("en") or row.get("title_en") or row.get("label_en") or row.get("title") or fr)
                items.append({
                    "code": oid,
                    "fr": fr,
                    "en": en,
                    "family": str(row.get("family") or row.get("department") or row.get("category") or "general"),
                    "source": "worldwide",
                })
        except Exception:
            pass

    # Ensure core reference roles are always discoverable even if catalog evolves
    core_extras = [
        ("chauffeur-livreur", "Chauffeur / Livreur", "Driver / Courier", "transport"),
        ("dispatcher-flotte", "Dispatcher / Répartiteur", "Dispatcher", "transport"),
        ("comptable-cpa", "Comptable / CPA", "Accountant / CPA", "finance"),
        ("avocat-juriste", "Avocat / Juriste", "Lawyer / Legal Counsel", "legal"),
        ("journaliste", "Journaliste", "Journalist", "media"),
        ("juge-magistrat", "Juge / Magistrat", "Judge / Magistrate", "legal"),
        ("responsable-rh", "Responsable RH", "HR Manager", "hr"),
        ("technicien-maintenance", "Technicien de maintenance", "Maintenance Technician", "operations"),
        ("gestionnaire-magasin", "Gestionnaire de magasin", "Store Manager", "retail"),
        ("caissier", "Caissier", "Cashier", "retail"),
        ("receptionniste", "Réceptionniste", "Receptionist", "frontdesk"),
        ("directeur-general", "Directeur général", "General Manager", "executive"),
    ]
    for code, fr, en, fam in core_extras:
        if code not in seen:
            seen.add(code)
            items.append({"code": code, "fr": fr, "en": en, "family": fam, "source": "core"})

    _OCCUPATIONS_CACHE = items
    return items


def search_occupations(query: str = "", locale: str = "fr", limit: int = 30) -> dict[str, Any]:
    catalog = load_occupations_catalog()
    q = (query or "").strip().lower()
    if not q:
        matches = catalog[:limit]
    else:
        matches = [
            o for o in catalog
            if q in o["fr"].lower() or q in o["en"].lower() or q in o["code"].lower() or q in o["family"].lower()
        ][:limit]
    lang = "en" if str(locale or "").lower().startswith("en") else "fr"
    return {
        "query": query,
        "total_catalog": len(catalog),
        "allow_custom_title": True,
        "items": [
            {
                "code": o["code"],
                "title": o[lang],
                "title_fr": o["fr"],
                "title_en": o["en"],
                "family": o["family"],
                "source": o["source"],
            }
            for o in matches
        ],
    }


def _classify_archetype(job_title: str, department: str | None = None) -> str:
    txt = f"{job_title or ''} {department or ''}".lower()
    if re.search(r"\b(juge|judge|magistrat|arbitre)\b", txt):
        return "judge"
    if re.search(r"\b(avocat|lawyer|juriste|notaire|paralegal|legal)\b", txt):
        return "lawyer"
    if re.search(r"\b(journalist|journaliste|reporter|rédact|redact|editor|éditeur)\b", txt):
        return "journalist"
    if re.search(r"\b(comptable|cpa|accountant|bookkeeper|auditeur|auditor|fiscal|trésor|treasur)\b", txt):
        return "accountant"
    if re.search(r"\b(chauffeur|driver|livreur|courier|camionneur|trucker)\b", txt):
        return "driver"
    if re.search(r"\b(dispatch|répartiteur|repartiteur|flotte|fleet|planificateur)\b", txt):
        return "dispatcher"
    if re.search(r"\b(rh|hr|ressources humaines|human resources|recrut|paie|payroll)\b", txt):
        return "hr"
    if re.search(r"\b(technicien|technician|mécanicien|mecanicien|maintenance|électricien|plombier|installat)\b", txt):
        return "technician"
    if re.search(r"\b(caissier|cashier|vendeur|commis|retail|boutique)\b", txt):
        return "cashier"
    if re.search(r"réception|reception|accueil|front desk|secrétaire|secretaire|adjoint", txt):
        return "receptionist"
    if re.search(r"\b(marketing|communication|social|seo|publicit|growth)\b", txt):
        return "marketing"
    if re.search(r"\b(commercial|sales|vendeur b2b|représentant|account exec|crm)\b", txt):
        return "sales"
    if re.search(r"\b(propriétaire|owner|pdg|ceo|président|president|fondateur|founder)\b", txt):
        return "owner"
    if re.search(r"\b(directeur|gérant|manager|superviseur|chef|responsable)\b", txt):
        return "manager"
    return "custom"


def _archetype_blueprint(archetype: str, job_title: str, sector_code: str) -> dict[str, Any]:
    blueprints: dict[str, dict[str, Any]] = {
        "owner": {
            "home_label": "Pilotage dirigeant",
            "sections": ["home", "dashboard", "enterprise_intelligence", "accounting", "crm", "hr", "documents", "team", "settings"],
            "kpis": ["Revenus du mois", "Dépenses", "Résultat net", "Alertes prioritaires"],
            "quick_actions": ["Consulter mes ventes", "Comprendre mes dépenses", "Ajouter un collaborateur", "Préparer un rapport comptable"],
            "missions": ["Vérifier la santé financière", "Suivre les alertes opérationnelles", "Valider les demandes de l'équipe"],
            "documents": ["États financiers synthétiques", "Contrats actifs", "Rapports exécutifs"],
            "recommended_permissions": ["data:read", "accounting:read", "crm:clients:read", "team:manage", "company:manage"],
            "mobile_first": False,
            "ai_context": "Synthèse dirigeante claire sans jargon comptable ni technique. Propose des décisions concrètes.",
        },
        "accountant": {
            "home_label": "Espace comptable",
            "sections": ["my_day", "accounting", "sales_receipts", "documents", "ocr", "settings"],
            "kpis": ["Trésorerie", "Revenus", "Dépenses", "Taxes collectées"],
            "quick_actions": ["Rapprochement bancaire", "Factures clients", "Factures fournisseurs", "Préparation fiscale & Export"],
            "missions": ["Vérifier les factures à valider", "Contrôler les taxes et justificatifs", "Préparer la clôture mensuelle"],
            "documents": ["Relevés bancaires", "Factures clients & fournisseurs", "Documents fiscaux"],
            "recommended_permissions": ["accounting:read", "accounting:write", "data:read"],
            "mobile_first": False,
            "ai_context": "Vocabulaire comptable familier (trésorerie, revenus, dépenses, taxes, paie, états financiers). Aucune transmission fiscale automatique.",
        },
        "driver": {
            "home_label": "Ma tournée",
            "sections": ["my_day", "driver", "documents", "settings"],
            "kpis": ["Livraisons du jour", "Arrêts terminés", "Retards", "Documents manquants"],
            "quick_actions": ["Démarrer ma tournée", "Ajouter une preuve de livraison", "Signaler un incident"],
            "missions": ["Inspection pré-départ du véhicule", "Effectuer les livraisons assignées", "Capturer la preuve de livraison (POD)"],
            "documents": ["Bons de livraison (BOL)", "Preuves de livraison (POD)", "Checklist véhicule"],
            "recommended_permissions": ["data:read"],
            "mobile_first": True,
            "ai_context": "Assistant terrain concis et priorisé mobile pour les livraisons, horaires et incidents.",
        },
        "dispatcher": {
            "home_label": "Centre de répartition",
            "sections": ["my_day", "dispatch", "crm_calendar", "documents", "settings"],
            "kpis": ["Trajets en cours", "Chauffeurs disponibles", "Retards actifs", "Taux à l'heure"],
            "quick_actions": ["Assigner un chauffeur", "Suivre les retards", "Vérifier les documents BOL/POD"],
            "missions": ["Planifier les départs du jour", "Suivre les retards et réaffecter si nécessaire", "Valider les preuves de livraison"],
            "documents": ["Feuilles de route", "Manifestes de transport", "BOL / POD"],
            "recommended_permissions": ["data:read", "crm:appointments:read"],
            "mobile_first": False,
            "ai_context": "Coordination logistique, affectation des ressources et gestion des exceptions de livraison.",
        },
        "lawyer": {
            "home_label": "Dossiers juridiques",
            "sections": ["my_day", "legal", "documents", "crm_calendar", "settings"],
            "kpis": ["Dossiers ouverts", "Contrats en attente", "Échéances cette semaine"],
            "quick_actions": ["Analyser un document juridique", "Ouvrir mes dossiers", "Consulter les échéances"],
            "missions": ["Réviser les contrats en attente", "Vérifier les échéances réglementaires", "Classer les pièces confidentielles"],
            "documents": ["Contrats", "Pièces justificatives", "Mémos juridiques"],
            "recommended_permissions": ["data:read", "ai:use"],
            "mobile_first": False,
            "ai_context": "Analyse documentaire confidentielle avec rappel explicite que l'IA ne remplace pas un avis juridique professionnel.",
        },
        "journalist": {
            "home_label": "Salle de rédaction",
            "sections": ["my_day", "documents", "crm_calendar", "marketing", "settings"],
            "kpis": ["Sujets en cours", "Entrevues planifiées", "Échéances de publication"],
            "quick_actions": ["Créer un dossier sujet", "Planifier une entrevue", "Consulter mes sources"],
            "missions": ["Vérifier les faits et sources autorisées", "Conduire les entrevues prévues", "Respecter les échéances éditoriales"],
            "documents": ["Brouillons d'articles", "Notes d'entrevue", "Sources autorisées"],
            "recommended_permissions": ["data:read", "ai:use"],
            "mobile_first": False,
            "ai_context": "Aide à la recherche, structuration et vérification de cohérence éditoriale sans inventer de sources.",
        },
        "judge": {
            "home_label": "Cabinet & audiences",
            "sections": ["my_day", "documents", "crm_calendar", "settings"],
            "kpis": ["Audiences du jour", "Dossiers autorisés", "Échéances"],
            "quick_actions": ["Consulter le rôle d'audience", "Ouvrir les pièces autorisées"],
            "missions": ["Préparer les audiences du jour", "Consulter la documentation autorisée", "Suivre les échéances procédurales"],
            "documents": ["Dossiers autorisés", "Calendrier d'audiences", "Documentation"],
            "recommended_permissions": ["data:read"],
            "mobile_first": False,
            "ai_context": "Assistance purement documentaire et organisationnelle. AUCUNE recommandation ni décision judiciaire automatisée.",
            "guardrails": {"no_ai_judicial_decisions": True, "enhanced_confidentiality": True},
        },
        "hr": {
            "home_label": "Ressources humaines",
            "sections": ["my_day", "hr", "documents", "crm_calendar", "settings"],
            "kpis": ["Employés actifs", "Congés en attente", "Horaires à valider"],
            "quick_actions": ["Gérer les employés", "Traiter les demandes de congé", "Préparer un contrat RH"],
            "missions": ["Valider les demandes de congés", "Mettre à jour les horaires", "Suivre l'intégration des nouveaux membres"],
            "documents": ["Contrats d'emploi", "Politiques internes", "Dossiers RH"],
            "recommended_permissions": ["data:read"],
            "mobile_first": False,
            "ai_context": "Support opérationnel RH, suivi des équipes, horaires et confidentialité des dossiers personnels.",
        },
        "technician": {
            "home_label": "Interventions & terrain",
            "sections": ["my_day", "documents", "crm_calendar", "settings"],
            "kpis": ["Interventions du jour", "Interventions terminées", "Pièces requises"],
            "quick_actions": ["Voir mes interventions", "Téléverser un rapport photo", "Signaler un équipement"],
            "missions": ["Exécuter les interventions planifiées", "Documenter les travaux et équipements", "Clôturer les rapports d'intervention"],
            "documents": ["Fiches techniques", "Rapports de maintenance", "Ordres de travail"],
            "recommended_permissions": ["data:read"],
            "mobile_first": True,
            "ai_context": "Assistant terrain mobile pour checklists de maintenance et rapports d'intervention.",
        },
        "cashier": {
            "home_label": "Caisse & reçus",
            "sections": ["my_day", "sales_receipts", "settings"],
            "kpis": ["Transactions du jour", "Retours traités", "Reçus émis"],
            "quick_actions": ["Voir les transactions", "Imprimer un reçu client", "Consulter un retour"],
            "missions": ["Vérifier l'ouverture de caisse", "Traiter les ventes et reçus", "Effectuer le suivi des retours autorisés"],
            "documents": ["Reçus clients & détaillant", "Procédures de retour"],
            "recommended_permissions": ["accounting:read"],
            "mobile_first": True,
            "ai_context": "Interface rapide caisse, reçus 58/80mm et retours autorisés uniquement.",
        },
        "receptionist": {
            "home_label": "Accueil & rendez-vous",
            "sections": ["my_day", "crm_calendar", "crm", "settings"],
            "kpis": ["Rendez-vous aujourd'hui", "À confirmer", "Arrivées attendues"],
            "quick_actions": ["Nouveau rendez-vous", "Confirmer une présence", "Rechercher un client"],
            "missions": ["Accueillir les clients", "Gérer l'agenda et les confirmations", "Assurer les suivis de rappel"],
            "documents": ["Agenda du jour", "Procédures d'accueil"],
            "recommended_permissions": ["crm:appointments:read", "crm:clients:read"],
            "mobile_first": False,
            "ai_context": "Gestion fluide de l'agenda, des disponibilités et des communications d'accueil.",
        },
        "marketing": {
            "home_label": "Marketing & croissance",
            "sections": ["my_day", "marketing", "enterprise_intelligence", "crm", "documents", "settings"],
            "kpis": ["Campagnes actives", "Conversions", "Engagement"],
            "quick_actions": ["Préparer une campagne", "Analyser les performances", "Consulter les segments clients"],
            "missions": ["Planifier le contenu de la semaine", "Analyser les conversions", "Ajuster les messages ciblés"],
            "documents": ["Calendrier éditorial", "Visuels & charte", "Bilans de campagnes"],
            "recommended_permissions": ["marketing:read", "data:read"],
            "mobile_first": False,
            "ai_context": "Création marketing et analyse de performance fondées uniquement sur les données autorisées.",
        },
        "sales": {
            "home_label": "Ventes & opportunités",
            "sections": ["my_day", "crm", "crm_calendar", "documents", "settings"],
            "kpis": ["Opportunités ouvertes", "Relances du jour", "Rendez-vous clients"],
            "quick_actions": ["Ajouter un client", "Planifier un suivi", "Ouvrir le pipeline"],
            "missions": ["Relancer les opportunités prioritaires", "Préparer les rendez-vous clients", "Mettre à jour les statuts CRM"],
            "documents": ["Propositions commerciales", "Fiches clients"],
            "recommended_permissions": ["crm:clients:read", "crm:appointments:read"],
            "mobile_first": False,
            "ai_context": "Support commercial quotidien, relances structurées et préparation de rendez-vous.",
        },
        "manager": {
            "home_label": "Pilotage d'équipe",
            "sections": ["my_day", "dashboard", "enterprise_intelligence", "crm", "hr", "documents", "settings"],
            "kpis": ["Objectifs d'équipe", "Tâches ouvertes", "Indicateurs clés"],
            "quick_actions": ["Suivre l'équipe", "Vérifier les tâches bloquées", "Ouvrir les indicateurs"],
            "missions": ["Suivre l'avancement quotidien", "Débloquer les priorités de l'équipe", "Préparer le point hebdomadaire"],
            "documents": ["Rapports d'équipe", "Procédures opérationnelles"],
            "recommended_permissions": ["data:read", "crm:clients:read"],
            "mobile_first": False,
            "ai_context": "Suivi opérationnel d'équipe et priorisation des tâches.",
        },
    }
    return blueprints.get(archetype) or {
        "home_label": f"Espace {job_title}".strip() or "Mon espace",
        "sections": ["my_day", "documents", "crm_calendar", "settings"],
        "kpis": ["Tâches du jour", "Échéances", "Documents récents"],
        "quick_actions": ["Voir mes tâches", "Ouvrir mes documents", "Poser une question à Avenqo IA"],
        "missions": [
            f"Accomplir les responsabilités quotidiennes de « {job_title} »",
            "Mettre à jour l'avancement des tâches assignées",
            "Classer les documents de travail",
        ],
        "documents": ["Documents assignés", "Guides & procédures internes"],
        "recommended_permissions": ["data:read"],
        "mobile_first": False,
        "ai_context": (
            f"Assistant contextualisé pour le poste personnalisé « {job_title} » "
            f"(secteur : {sector_code}). Utilise uniquement les capacités réellement disponibles dans AVENQO."
        ),
    }


def sector_workspace_sections(sections: list[str], sector_code: str, archetype: str) -> list[str]:
    """Rank real role navigation using the canonical industry catalog.

    Executives can be recommended missing, relevant real modules. Other roles
    retain their own role-specific sections. Neither path grants permission.
    """
    preferred = company_sector(sector_code).recommended_modules
    main_for_module = {
        "crm": "crm", "retail": "enterprise_intelligence", "accounting": "accounting",
        "hr": "hr", "marketing": "marketing", "ocr": "ocr",
        "legal": "legal", "voice": "voice",
    }
    existing = list(dict.fromkeys(sections))
    if archetype == "owner":
        existing.extend(main_for_module[mod] for mod in preferred if mod in main_for_module and main_for_module[mod] not in existing)
    rank = {module: index for index, module in enumerate(preferred)}
    # Keep home/day as entry points and settings/documents after operational links.
    def order(section: str) -> int:
        if section in {"home", "my_day", "dashboard"}:
            return -1
        module = _AVAILABLE_SECTIONS.get(section, {}).get("module")
        return rank.get(module, len(rank)) if isinstance(module, str) else len(rank)
    return sorted(existing, key=order)


def analyze_role(
    *,
    job_title: str,
    sector_code: str = "custom",
    subsector_code: str | None = None,
    country: str = "CA",
    language: str = "fr",
    department: str | None = None,
    workplace: str | None = None,
    responsibilities: list[str] | None = None,
    active_modules: list[str] | None = None,
) -> dict[str, Any]:
    """Produce a grounded workspace recommendation for ANY job title (catalog or custom).

    NEVER auto-grants permissions: all recommended permissions carry `requires_owner_approval: True`.
    """
    clean_title = (job_title or "").strip()[:160] or "Collaborateur"
    archetype = _classify_archetype(clean_title, department)
    bp = _archetype_blueprint(archetype, clean_title, sector_code)
    lang = "en" if str(language or "").lower().startswith("en") else "fr"
    active_set = set(active_modules or [])

    nav_items: list[dict[str, Any]] = []
    missing_modules: list[str] = []
    for sec_key in sector_workspace_sections(list(bp["sections"]), sector_code, archetype):
        meta = _AVAILABLE_SECTIONS.get(sec_key)
        if not meta:
            continue
        req_mod = meta["module"]
        if req_mod and active_modules is not None and req_mod not in active_set:
            if req_mod not in missing_modules:
                missing_modules.append(req_mod)
            continue
        nav_items.append({
            "key": sec_key,
            "href": meta["href"],
            "label": meta["label_en"] if lang == "en" else meta["label_fr"],
            "module": req_mod,
        })

    clean_resp = [str(r).strip() for r in (responsibilities or []) if str(r).strip()][:12]
    missions = clean_resp or list(bp["missions"])

    return {
        "job_title": clean_title,
        "archetype": archetype,
        "is_custom_role": archetype == "custom",
        "ai_generated": False,
        "ai_provider": None,
        "ai_model": None,
        "sector_code": sector_code,
        "subsector_code": subsector_code if subsector_code and is_company_subsector_code(subsector_code, sector_code) else None,
        "country": country,
        "language": lang,
        "department": department,
        "workplace": workplace,
        "home_label": bp["home_label"],
        "mobile_first": bool(bp.get("mobile_first", False)),
        "navigation": nav_items,
        "kpis": list(bp["kpis"]),
        "quick_actions": list(bp["quick_actions"]),
        "recurring_missions": missions,
        "required_documents": list(bp["documents"]),
        "recommended_permissions": list(bp["recommended_permissions"]),
        "requires_owner_approval": True,
        "ai_context": bp["ai_context"],
        "guardrails": dict(bp.get("guardrails") or {}),
        "missing_optional_modules": missing_modules,
    }


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    text = (raw_text or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def analyze_role_with_ai(
    *,
    job_title: str,
    sector_code: str = "custom",
    country: str = "CA",
    language: str = "fr",
    department: str | None = None,
    workplace: str | None = None,
    responsibilities: list[str] | None = None,
    active_modules: list[str] | None = None,
    force_ai: bool = False,
    gateway: Any = None,
) -> dict[str, Any]:
    """Enrich ANY custom or requested job title through the real Avenqo AI Gateway.

    STRICT SAFETY INVARIANTS:
    - Always keeps ``requires_owner_approval = True``.
    - NEVER grants/elevates RBAC, admin, billing, or sensitive permissions.
    - Only adapts descriptive workspace metadata (home_label, KPIs, quick actions,
      missions, documents, AI context, navigation subset of valid section keys,
      mobile_first, guardrails).
    - Falls back cleanly to the deterministic blueprint when AI is unavailable.
    """
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    base = analyze_role(
        job_title=job_title,
        sector_code=sector_code,
        country=country,
        language=language,
        department=department,
        workplace=workplace,
        responsibilities=responsibilities,
        active_modules=active_modules,
    )
    if not force_ai and not base.get("is_custom_role"):
        return base

    if gateway is None:
        try:
            from backend.app.ai.llm.factory import LLMProviderFactory
            from backend.app.config.settings import get_settings

            cfg = get_settings()
            if not any((cfg.openai_api_key, cfg.anthropic_api_key, cfg.google_ai_api_key)):
                return base
            gateway = LLMProviderFactory.create_gateway(cfg)
        except Exception:
            return base

    try:
        valid_sections = sorted(_AVAILABLE_SECTIONS.keys())
        lang_label = "English" if str(language or "").lower().startswith("en") else "French"
        sys_prompt = (
            "You are AVENQO Workforce Intelligence. Design a realistic, non-generic workspace "
            f"profile in {lang_label} as STRICT JSON ONLY (no markdown prose) with keys:\n"
            '{"home_label": str (2-5 words), "mobile_first": bool, '
            '"sections": list[str] (subset of ' + json.dumps(valid_sections) + '), '
            '"kpis": list[str] (3-5 role-specific KPIs), '
            '"quick_actions": list[str] (3-4 practical actions), '
            '"recurring_missions": list[str] (3-5 daily/weekly duties), '
            '"required_documents": list[str] (2-4 typical documents), '
            '"ai_context": str (1-2 sentences describing how the contextual assistant helps), '
            '"guardrails": dict[str, bool] (optional safety flags)}.\n'
            "NEVER grant admin, billing, owner, or permission keys."
        )
        user_prompt = json.dumps(
            {
                "job_title": base["job_title"],
                "sector_code": sector_code,
                "country": country,
                "department": department,
                "workplace": workplace,
                "responsibilities": list(responsibilities or []),
            },
            ensure_ascii=False,
        )
        async def _call() -> Any:
            return await gateway.generate(
                system_instruction=sys_prompt,
                prompt=user_prompt,
            )

        try:
            asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=1) as pool:
                gen = pool.submit(asyncio.run, _call()).result(timeout=20)
        except RuntimeError:
            gen = asyncio.run(_call())

        raw_text = str(getattr(gen, "content", "") or getattr(gen, "text", "") or "")
        parsed = _extract_json_object(raw_text)
        if not parsed:
            return base

        # Merge strictly validated descriptive fields only — NEVER permissions!
        lang = base["language"]
        active_set = set(active_modules or [])
        if isinstance(parsed.get("home_label"), str) and parsed["home_label"].strip():
            base["home_label"] = parsed["home_label"].strip()[:80]
        if isinstance(parsed.get("mobile_first"), bool):
            base["mobile_first"] = parsed["mobile_first"]

        raw_sections = parsed.get("sections")
        if isinstance(raw_sections, list):
            ai_nav: list[dict[str, Any]] = []
            seen_sec: set[str] = set()
            for sec in raw_sections:
                key = str(sec or "").strip()
                if key in seen_sec or key not in _AVAILABLE_SECTIONS or key == "team":
                    continue
                meta = _AVAILABLE_SECTIONS[key]
                req_mod = meta["module"]
                if req_mod and active_modules is not None and req_mod not in active_set:
                    continue
                seen_sec.add(key)
                ai_nav.append({
                    "key": key,
                    "href": meta["href"],
                    "label": meta["label_en"] if lang == "en" else meta["label_fr"],
                    "module": req_mod,
                })
            if ai_nav:
                # Always ensure home/my_day & settings stay reachable
                for core_k in ("my_day", "settings"):
                    if core_k not in seen_sec:
                        meta = _AVAILABLE_SECTIONS[core_k]
                        ai_nav.append({
                            "key": core_k,
                            "href": meta["href"],
                            "label": meta["label_en"] if lang == "en" else meta["label_fr"],
                            "module": None,
                        })
                base["navigation"] = ai_nav

        for list_key, max_items in (
            ("kpis", 6),
            ("quick_actions", 5),
            ("recurring_missions", 6),
            ("required_documents", 5),
        ):
            val = parsed.get(list_key)
            if isinstance(val, list):
                cleaned = [str(x).strip()[:140] for x in val if str(x).strip()][:max_items]
                if cleaned:
                    base[list_key] = cleaned

        if isinstance(parsed.get("ai_context"), str) and parsed["ai_context"].strip():
            base["ai_context"] = parsed["ai_context"].strip()[:500]
        if isinstance(parsed.get("guardrails"), dict):
            merged_g = dict(base.get("guardrails") or {})
            for gk, gv in parsed["guardrails"].items():
                if isinstance(gv, bool) and str(gk).strip():
                    merged_g[str(gk).strip()[:64]] = gv
            base["guardrails"] = merged_g

        # Preserve strict security invariant
        base["requires_owner_approval"] = True
        base["ai_generated"] = True
        base["ai_provider"] = str(getattr(gen, "provider", "") or getattr(gen, "provider_name", "") or "") or None
        base["ai_model"] = str(getattr(gen, "model", "") or getattr(gen, "model_id", "") or "") or None
        return base
    except Exception:
        return base


# The role analysis is a recommendation, never an authorization source. Keep the
# actual navigation bounded by current grants AND current commercial entitlements,
# even if an older approved profile contains stale routes or a modified href.
_WORKSPACE_SECTION_GRANTS: dict[str, frozenset[str]] = {
    "home": frozenset(),
    "my_day": frozenset({"tasks:own"}),
    "dashboard": frozenset({"data:read"}),
    "enterprise_intelligence": frozenset({"data:read", "retail:read"}),
    "accounting": frozenset({"accounting:read", "accounting:write"}),
    "sales_receipts": frozenset({"accounting:read", "accounting:write"}),
    "crm": frozenset({"crm:appointments:read", "crm:clients:read"}),
    "crm_calendar": frozenset({"crm:appointments:read"}),
    "hr": frozenset({"users:manage"}),
    "marketing": frozenset({"marketing:read"}),
    "documents": frozenset({"data:read"}),
    "ocr": frozenset({"ai:use"}),
    "legal": frozenset({"ai:use"}),
    "voice": frozenset({"modules:manage"}),
    "dispatch": frozenset({"live:manage"}),
    "driver": frozenset({"live:write_ops"}),
    "team": frozenset({"users:manage"}),
    "settings": frozenset(),
}


def project_workspace_navigation(
    navigation: object,
    *,
    permissions: frozenset[str],
    active_modules: frozenset[str],
    language: str,
) -> list[dict[str, Any]]:
    """Rebuild the trusted navigation, not the authorization of individual APIs."""
    if not isinstance(navigation, list):
        return []
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in navigation:
        if not isinstance(row, dict):
            continue
        key = row.get("key")
        if not isinstance(key, str) or key in seen or key not in _WORKSPACE_SECTION_GRANTS:
            continue
        meta = _AVAILABLE_SECTIONS.get(key)
        if meta is None:
            continue
        required = _WORKSPACE_SECTION_GRANTS[key]
        if required and not required.intersection(permissions):
            continue
        module = meta["module"]
        if module is not None and module not in active_modules:
            continue
        seen.add(key)
        result.append({
            "key": key,
            "href": meta["href"],
            "label": meta["label_en"] if language.lower().startswith("en") else meta["label_fr"],
            "module": module,
        })
    return result


def resolve_user_workspace(db: Session, user: User) -> dict[str, Any]:
    """Return the authenticated user's personalized workspace layout strictly bounded by RBAC."""
    company = db.get(Company, user.company_id)
    sector_code = primary_company_sector_code(db, company)
    country = (company.country or "CA") if company else "CA"
    language = (company.preferred_language or "fr") if company else "fr"
    is_owner_or_admin = user.role in {UserRole.OWNER, UserRole.ADMIN} or bool(user.is_platform_admin)

    profile = db.scalar(
        select(EmployeeWorkspaceProfile).where(
            EmployeeWorkspaceProfile.company_id == user.company_id,
            EmployeeWorkspaceProfile.user_id == user.id,
        )
    )
    effective_title = (profile.job_title if profile and profile.job_title else user.job_title) or user.role.value
    effective_dept = (profile.department if profile and profile.department else user.department) or None

    active_modules = ModuleEntitlementService(db).get_active_modules(TenantContext(user.company_id, user.id)) if company else ()
    proposal = analyze_role(
        job_title=effective_title,
        sector_code=sector_code,
        subsector_code=company.subsector_code if company else None,
        country=country,
        language=language,
        department=effective_dept,
        workplace=profile.workplace if profile else None,
        responsibilities=list(profile.responsibilities_json or []) if profile else None,
        active_modules=list(active_modules),
    )
    workspace = dict(profile.workspace_layout_json) if (profile and profile.workspace_layout_json) else proposal
    workspace["navigation"] = project_workspace_navigation(
        workspace.get("navigation"),
        permissions=frozenset(effective_permissions(user)),
        active_modules=frozenset(active_modules),
        language=language,
    )

    # STRICT SECURITY INVARIANT: Job title NEVER elevates settings/billing/admin scope!
    settings_scope = "owner" if is_owner_or_admin else "employee"
    return {
        "user_id": str(user.id),
        "company_id": str(user.company_id),
        "role": user.role.value,
        "job_title": effective_title,
        "department": effective_dept,
        "settings_scope": settings_scope,
        "can_manage_company": is_owner_or_admin,
        "can_manage_billing": user.role == UserRole.OWNER,
        "must_change_password": bool(getattr(user, "must_change_password", False)),
        "workspace": workspace,
        "work_schedule": dict(profile.work_schedule_json or {}) if profile else {},
        "data_scope": dict(profile.data_scope_json or {}) if profile else {"scope": "own_assigned"},
    }
