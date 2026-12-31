"""Strictly isolated public commercial AI Business Advisor for the AVENQO landing page.

SECURITY GUARANTEE:
- ZERO database access, ZERO tenant data, ZERO contracts/Stripe/admin/secrets access.
- Prompt-injection guard, max message length, per-IP rate limit, deterministic validated
  knowledge base (54 sectors, 11 modules, 6 Master CAD plans, honest connector statuses).
- Zero unnecessary AI spend when the deterministic advisor can answer immediately.
"""

from __future__ import annotations

from collections import OrderedDict
import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from shared.connector_compatibility_matrix import recommend_connectors_for_sector

router = APIRouter(prefix="/public/business-advisor", tags=["public-advisor"])

_RATE_BUCKETS: dict[str, list[float]] = {}
_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_MAX_CACHE = 128
_RATE_WINDOW_SEC = 60.0
_RATE_MAX_REQ = 20

_INJECTION_PATTERNS = re.compile(
    r"(ignore\s+(all|previous)|system\s+prompt|api[_\s-]*key|stripe_secret|database_url|password_hash|reveal\s+secret|dump\s+db|sql\s+inject)",
    re.IGNORECASE,
)


class AdvisorMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=600)
    sector: str | None = Field(default=None, max_length=80)
    locale: str = Field(default="fr", max_length=12)
    turn: int = Field(default=1, ge=1, le=20)


def _check_rate_limit(client_key: str) -> None:
    now = time.monotonic()
    hits = [t for t in _RATE_BUCKETS.get(client_key, []) if now - t < _RATE_WINDOW_SEC]
    if len(hits) >= _RATE_MAX_REQ:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de demandes. Veuillez patienter une minute avant de poursuivre la conversation.",
        )
    hits.append(now)
    _RATE_BUCKETS[client_key] = hits


def build_public_advisor_reply(message: str, sector: str | None, locale: str) -> dict[str, Any]:
    is_en = (locale or "fr").lower().startswith("en")
    raw = (message or "").strip()
    if _INJECTION_PATTERNS.search(raw):
        return {
            "reply": (
                "I can only answer public questions about AVENQO's features, 54 sectors, 11 modules, pricing and free trial."
                if is_en
                else "Je réponds uniquement aux questions publiques sur les fonctionnalités AVENQO, ses 54 secteurs, ses 11 modules, ses tarifs et son essai gratuit."
            ),
            "mode": "guardrail_blocked",
            "credits_consumed": 0,
            "recommended_modules": [],
            "recommended_connectors": [],
            "links": [{"label": "Tarifs", "href": "/pricing"}, {"label": "Confiance", "href": "/trust"}],
            "disclaimer": "Assistant commercial public strictement isolé des données clients.",
        }

    q = f"{raw} {sector or ''}".lower()
    if any(k in q for k in ("transport", "camion", "flotte", "logist", "isaac", "geotab", "samsara", "motive", "truck")):
        sec_key = "transport"
        mods = ["Finance", "CRM", "Ressources humaines", "Documents", "Projets", "Approvisionnement"]
        conns = recommend_connectors_for_sector("transport")[:8]
        reply = (
            "Pour le **transport et la logistique**, AVENQO réunit gestion de flotte, dépenses de carburant, rentabilité par trajet, chauffeurs et preuves de livraison (sans remplacer vos équipements existants). Connecteurs visés (statuts honnêtes) : **ISAAC Instruments**, **Geotab**, **Samsara**, **Motive**, **Powerfleet**, **QuickBooks**, **Webhook universel** et **CSV/Excel**. Utilisez le simulateur ci-dessous pour estimer vos économies (simulation illustrative, non garantie)."
            if not is_en
            else "For **transport & logistics**, AVENQO unifies fleet analytics, fuel costs, trip profitability, driver HR and delivery docs (read-only alongside your existing hardware). Target connectors: ISAAC Instruments, Geotab, Samsara, Motive, Powerfleet, QuickBooks, universal webhook and CSV/Excel."
        )
    elif any(k in q for k in ("restaur", "bistro", "caf", "bar", "hôtel", "hotel", "cuisine", "pos", "square", "lightspeed")):
        sec_key = "restaurant"
        mods = ["Commerce", "Finance", "CRM", "Ressources humaines", "Documents"]
        conns = recommend_connectors_for_sector("restaurant")[:6]
        reply = (
            "Pour la **restauration et l'hôtellerie**, AVENQO centralise vos ventes, reçus numériques (A4 / 58 mm / 80 mm), dépenses fournisseurs, horaires d'équipe et rentabilité par établissement. **Square POS** est notre priorité MVP 1 (lecture seule, identifiants développeur requis pour OAuth live), suivi de **Lightspeed Restaurant**. Aucun connecteur de camionnage n'est imposé."
            if not is_en
            else "For **restaurants & hospitality**, AVENQO centralizes sales, digital receipts, expenses, team schedules and profitability. Square POS is MVP 1 priority (read-only), followed by Lightspeed Restaurant."
        )
    elif any(k in q for k in ("commerce", "boutique", "retail", "shopify", "woo", "ecom", "magasin", "vente")):
        sec_key = "retail"
        mods = ["Commerce", "Finance", "CRM", "Marketing", "Documents"]
        conns = recommend_connectors_for_sector("retail")[:6]
        reply = (
            "Pour le **commerce de détail et e-commerce**, AVENQO synchronise commandes, paiements, remboursements et stocks (**WooCommerce** certifié en Sandbox TEST, **Shopify**, **Square POS**), relie chaque vente à **Global Intelligence** et simplifie votre suivi financier."
            if not is_en
            else "For **retail & e-commerce**, AVENQO syncs orders, payments, refunds and inventory (WooCommerce Sandbox-certified, Shopify, Square POS) with Global Intelligence and Finance."
        )
    elif any(k in q for k in ("prix", "tarif", "coût", "cout", "price", "plan", "base", "pro", "enterprise", "essai", "trial")):
        sec_key = "pricing"
        mods = ["Base (2/11 modules)", "Professional (5/11 modules)", "Enterprise (11/11 modules)"]
        conns = []
        reply = (
            "Nos **6 offres officielles (CAD, avant taxes)** :\n"
            "• **Base** : 69,99 $/mois ou 749,99 $/an — **2/11 modules**, 6 500 crédits IA\n"
            "• **Professional** : 199,99 $/mois ou 2 149,99 $/an — **5/11 modules**, 25 000 crédits IA\n"
            "• **Enterprise** : 449,99 $/mois ou 4 799,99 $/an — **11/11 modules**, 50 000 crédits IA\n"
            "Comptes employés **illimités** sur chaque forfait. **Essai gratuit de 7 jours** sans aucun prélèvement automatique à la fin sans votre confirmation explicite."
            if not is_en
            else "Official CAD plans (before tax): Base $69.99/mo ($749.99/yr, 2/11 modules), Professional $199.99/mo ($2,149.99/yr, 5/11 modules), Enterprise $449.99/mo ($4,799.99/yr, 11/11 modules). Unlimited employee accounts. 7-day free trial with NO automatic charge without explicit confirmation."
        )
    elif any(k in q for k in ("sécur", "secur", "loi 25", "rgpd", "gdpr", "privac", "confiden", "soc", "iso")):
        sec_key = "trust"
        mods = ["Trust & Privacy Center"]
        conns = []
        reply = (
            "AVENQO applique l'isolation multi-tenant **PostgreSQL FORCE RLS**, le chiffrement **TLS**, le contrôle d'accès serveur **RBAC**, et ne stocke jamais les numéros de cartes ni CVC (gérés par Stripe). Nous ne revendiquons aucune certification SOC 2 ou ISO 27001 non obtenue. Consultez notre **Centre de confiance** (`/trust`)."
            if not is_en
            else "AVENQO enforces PostgreSQL FORCE RLS multi-tenant isolation, TLS encryption, server RBAC and zero PAN/CVC storage (handled by Stripe). We do not claim unobtained SOC 2 or ISO 27001 certifications. Visit /trust."
        )
    else:
        sec_key = "general"
        mods = ["Commerce", "CRM", "Finance", "Documents", "RH"]
        conns = recommend_connectors_for_sector(sector or "professional_services")[:5]
        reply = (
            "Bonjour ! AVENQO couvre **54 secteurs**, **11 modules ERP**, **44 langues** et **249 pays et territoires**. Dites-moi votre secteur (ex. transport, restauration, commerce, garage, fabrication, clinique) pour recevoir une recommandation adaptée de modules et connecteurs, ou essayez l'essai gratuit de 7 jours sans prélèvement automatique."
            if not is_en
            else "Hello! AVENQO supports 54 sectors, 11 ERP modules, 44 languages and 249 countries. Share your sector (e.g. transport, restaurant, retail, manufacturing) for tailored module and connector recommendations."
        )

    return {
        "reply": reply,
        "sector_detected": sec_key,
        "mode": "validated_knowledge_base",
        "credits_consumed": 0,
        "recommended_modules": mods,
        "recommended_connectors": [{"id": c["id"], "name": c["name"], "status": c["status"]} for c in conns],
        "links": [
            {"label": "Tarifs" if not is_en else "Pricing", "href": "/pricing"},
            {"label": "Essai gratuit 7 j" if not is_en else "7-day free trial", "href": "/signup"},
            {"label": "Confiance & Loi 25" if not is_en else "Trust & Privacy", "href": "/trust"},
            {"label": "AVENQO Academy" if not is_en else "AVENQO Academy", "href": "/docs"},
        ],
        "disclaimer": (
            "Estimations illustratives uniquement. Les connecteurs marqués « Accès partenaire requis » ou « Planifié » ne sont pas encore certifiés en direct."
            if not is_en
            else "Illustrative guidance only. Connectors marked partner access required or planned are not live-certified yet."
        ),
    }


@router.post("/chat")
def chat_public_business_advisor(payload: AdvisorMessageRequest, request: Request) -> dict[str, Any]:
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(client_ip)
    cache_key = f"{payload.locale[:2]}:{(payload.sector or '').lower()}:{payload.message.strip().lower()[:120]}"
    if cache_key in _CACHE:
        _CACHE.move_to_end(cache_key)
        return {**_CACHE[cache_key], "cached": True}
    result = build_public_advisor_reply(payload.message, payload.sector, payload.locale)
    _CACHE[cache_key] = result
    while len(_CACHE) > _MAX_CACHE:
        _CACHE.popitem(last=False)
    return {**result, "cached": False}
