"""Hybrid Sector Intelligence Engine powered by official worldwide catalogs + OpenAI Responses API.

ARCHITECTURAL INVARIANTS:
1. Official registries ONLY (`shared/worldwide_catalogs`) — zero invented statistical codes.
2. AI proposes structured configurations via OpenAI Responses API; strict backend validator
   strips/rejects ANY hallucinated module key, connector ID, activity code, or sensitive permission.
3. Sensitive permissions are NEVER granted automatically by AI or job titles.
4. Explicit owner approval persists versioned snapshots with rollback support.
5. Deterministic catalog/rule fallback runs cleanly whenever AI is disabled or unavailable,
   honestly reporting `ai_used=False`.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.ai.central.safety import redact_sensitive_text, wrap_untrusted_document
from backend.app.ai.llm.openai_provider import OpenAIProvider
from backend.app.config.settings import get_settings
from backend.app.models.company import Company
from backend.app.models.sector_engine import (
    CompanyEnterpriseConfiguration,
    CompanyOrgPosition,
    CompanyWorkspaceConfig,
)
from modules.registry import BUSINESS_MODULE_REGISTRY
from shared.adaptive_business_engine import get_sector_blueprint
from shared.worldwide_catalogs import (
    get_country,
    get_economic_activity,
    search_economic_activities,
    search_occupations,
)

logger = logging.getLogger("avenqo.sector_intelligence_ai")

# Canonical headcount brackets (1..>500,000) — ALWAYS asked BEFORE sector selection
HEADCOUNT_BRACKETS: tuple[dict[str, str], ...] = (
    {"id": "1", "label_fr": "1 — Travailleur autonome", "label_en": "1 — Solo worker"},
    {"id": "2-5", "label_fr": "2 à 5", "label_en": "2 to 5"},
    {"id": "6-10", "label_fr": "6 à 10", "label_en": "6 to 10"},
    {"id": "11-20", "label_fr": "11 à 20", "label_en": "11 to 20"},
    {"id": "21-50", "label_fr": "21 à 50", "label_en": "21 to 50"},
    {"id": "51-100", "label_fr": "51 à 100", "label_en": "51 to 100"},
    {"id": "101-250", "label_fr": "101 à 250", "label_en": "101 to 250"},
    {"id": "251-500", "label_fr": "251 à 500", "label_en": "251 to 500"},
    {"id": "501-1000", "label_fr": "501 à 1 000", "label_en": "501 to 1,000"},
    {"id": "1001-5000", "label_fr": "1 001 à 5 000", "label_en": "1,001 to 5,000"},
    {"id": "5001-10000", "label_fr": "5 001 à 10 000", "label_en": "5,001 to 10,000"},
    {"id": "10001-50000", "label_fr": "10 001 à 50 000", "label_en": "10,001 to 50,000"},
    {"id": "50001-100000", "label_fr": "50 001 à 100 000", "label_en": "50,001 to 100,000"},
    {"id": "100001-500000", "label_fr": "100 001 à 500 000", "label_en": "100,001 to 500,000"},
    {"id": "500000+", "label_fr": "Plus de 500 000", "label_en": "Over 500,000"},
)

VALID_MODULE_KEYS = frozenset(m.key for m in BUSINESS_MODULE_REGISTRY)

# Permissions that AI may NEVER directly grant (owner must configure explicitly)
SENSITIVE_PERMISSIONS = frozenset({
    "billing:manage",
    "company:manage",
    "users:manage",
    "users:delete",
    "accounting:approve",
    "accounting:close_period",
    "security:manage",
    "contracts:sign",
    "admin:all",
    "platform:admin",
})

# Known connectors with honest availability status
CONNECTOR_CATALOG_STATUS: dict[str, dict[str, str]] = {
    "shopify": {"label": "Shopify", "status": "available", "category": "commerce"},
    "woocommerce": {"label": "WooCommerce", "status": "available", "category": "commerce"},
    "square": {"label": "Square POS", "status": "available", "category": "commerce"},
    "samsara": {"label": "Samsara", "status": "configuration_required", "category": "transport"},
    "isaac_instruments": {"label": "ISAAC Instruments", "status": "partner_approval_required", "category": "transport"},
    "geotab": {"label": "Geotab", "status": "partner_approval_required", "category": "transport"},
    "poc_connect": {"label": "POC Connect", "status": "partner_approval_required", "category": "transport"},
    "quickbooks": {"label": "QuickBooks", "status": "configuration_required", "category": "accounting"},
    "xero": {"label": "Xero", "status": "configuration_required", "category": "accounting"},
    "google_calendar": {"label": "Google Calendar", "status": "available", "category": "calendar"},
    "outlook_calendar": {"label": "Outlook Calendar", "status": "configuration_required", "category": "calendar"},
    "bamboohr": {"label": "BambooHR", "status": "configuration_required", "category": "hr"},
    "adp": {"label": "ADP", "status": "partner_approval_required", "category": "hr"},
    "workday": {"label": "Workday", "status": "partner_approval_required", "category": "hr"},
    "dayforce": {"label": "Dayforce", "status": "partner_approval_required", "category": "hr"},
    "shipstation": {"label": "ShipStation", "status": "configuration_required", "category": "commerce"},
    "pos": {"label": "POS / Caisse", "status": "configuration_required", "category": "commerce"},
}

SECTOR_TO_MODULES: dict[str, list[str]] = {
    "transport": ["accounting", "ocr", "hr", "crm", "workflow"],
    "delivery_courier": ["accounting", "ocr", "crm", "workflow", "retail"],
    "retail": ["retail", "accounting", "crm", "marketing", "ocr"],
    "ecommerce": ["retail", "accounting", "crm", "marketing", "ocr"],
    "beauty_salon": ["appointments", "crm", "accounting", "marketing", "voice"],
    "restaurant": ["retail", "accounting", "hr", "appointments", "marketing"],
    "hospitality": ["appointments", "crm", "accounting", "hr", "marketing"],
    "automotive_garage": ["appointments", "crm", "accounting", "ocr", "retail"],
    "construction": ["accounting", "ocr", "hr", "crm", "workflow"],
    "agriculture": ["accounting", "ocr", "hr", "retail", "workflow"],
    "manufacturing": ["accounting", "ocr", "hr", "workflow", "retail"],
    "pharmacy": ["retail", "accounting", "ocr", "hr", "workflow"],
    "healthcare": ["appointments", "crm", "accounting", "hr", "ocr"],
    "professional_services": ["crm", "accounting", "appointments", "ocr", "legal"],
    "accounting": ["accounting", "ocr", "crm", "legal", "workflow"],
    "legal": ["legal", "crm", "accounting", "ocr", "appointments"],
    "it_services": ["crm", "accounting", "hr"],
    "ai_robotics": ["crm", "accounting", "hr"],
    "education": ["appointments", "crm", "accounting", "hr", "media"],
    "real_estate": ["crm", "appointments", "accounting", "legal", "ocr"],
    "finance": ["accounting", "trading", "ocr", "crm", "legal"],
}


def sanitize_proposed_permissions(perms: list[str] | None) -> tuple[list[str], list[str]]:
    """Strip any sensitive permissions so AI NEVER directly escalates access."""
    safe: list[str] = []
    blocked: list[str] = []
    for p in perms or []:
        clean = str(p).strip().lower()
        if not clean:
            continue
        if clean in SENSITIVE_PERMISSIONS or clean.startswith(("platform:", "admin:", "security:")):
            if clean not in blocked:
                blocked.append(clean)
        elif clean not in safe:
            safe.append(clean)
    return safe, blocked


def validate_workspace_recommendation(
    proposal: dict[str, Any],
    *,
    fallback_sector: str,
    headcount_bracket: str | None,
) -> dict[str, Any]:
    """Validate every module, connector, activity code, and permission returned by AI."""
    rejected: list[str] = []

    # 1. Validate modules against canonical BUSINESS_MODULE_REGISTRY
    raw_modules = proposal.get("recommended_modules") or []
    valid_modules: list[str] = []
    for m in raw_modules:
        key = str(m).strip().lower()
        if key in VALID_MODULE_KEYS:
            if key not in valid_modules:
                valid_modules.append(key)
        elif key:
            rejected.append(f"module:{key}")
    if not valid_modules:
        valid_modules = [m for m in SECTOR_TO_MODULES.get(fallback_sector, ["accounting", "crm", "ocr"]) if m in VALID_MODULE_KEYS]

    # 2. Validate connectors against honest CONNECTOR_CATALOG_STATUS
    raw_connectors = proposal.get("recommended_connectors") or []
    valid_connectors: list[dict[str, str]] = []
    seen_conn: set[str] = set()
    for c in raw_connectors:
        cid = str(c.get("id") if isinstance(c, dict) else c).strip().lower()
        if cid in CONNECTOR_CATALOG_STATUS and cid not in seen_conn:
            seen_conn.add(cid)
            meta = CONNECTOR_CATALOG_STATUS[cid]
            valid_connectors.append({"id": cid, **meta})
        elif cid:
            rejected.append(f"connector:{cid}")

    # 3. Validate roles & strip sensitive permissions
    roles_out: list[dict[str, Any]] = []
    for r in proposal.get("roles") or []:
        if not isinstance(r, dict):
            continue
        title = str(r.get("title") or "").strip()[:120]
        if not title:
            continue
        safe_perms, blocked_perms = sanitize_proposed_permissions(r.get("proposed_permissions"))
        for bp in blocked_perms:
            rejected.append(f"sensitive_permission:{bp}")
        roles_out.append({
            "title": title,
            "department": str(r.get("department") or "").strip()[:80] or "operations",
            "missions": [str(x).strip()[:160] for x in (r.get("missions") or []) if str(x).strip()][:6],
            "proposed_permissions": safe_perms,
            "requires_owner_approval": True,
            "blocked_sensitive_permissions": blocked_perms,
        })

    # Solo worker guardrail: never force departments
    is_solo = headcount_bracket == "1"
    departments = [] if is_solo else [str(d).strip()[:80] for d in (proposal.get("departments") or []) if str(d).strip()][:12]

    # 4. Validate activity code if supplied
    act_code = proposal.get("economic_activity_code")
    act_sys = proposal.get("classification_system")
    verified_activity = None
    if act_code and act_sys:
        verified_activity = get_economic_activity(str(act_sys), str(act_code))
        if verified_activity is None:
            rejected.append(f"activity:{act_sys}:{act_code}")
            act_code = None
            act_sys = None

    confidence = proposal.get("confidence_score")
    try:
        conf_val = max(0.0, min(1.0, float(confidence))) if confidence is not None else 0.72
    except (TypeError, ValueError):
        conf_val = 0.72

    return {
        "sector_code": fallback_sector,
        "economic_activity_code": act_code,
        "classification_system": act_sys,
        "departments": departments,
        "roles": roles_out,
        "recommended_modules": valid_modules[:5],
        "recommended_kpis": [str(k).strip()[:120] for k in (proposal.get("recommended_kpis") or []) if str(k).strip()][:10],
        "recommended_tasks": [str(t).strip()[:160] for t in (proposal.get("recommended_tasks") or []) if str(t).strip()][:10],
        "recommended_connectors": valid_connectors,
        "ai_justifications": [str(j).strip()[:300] for j in (proposal.get("justifications") or []) if str(j).strip()][:8],
        "missing_capabilities": [str(mc).strip()[:240] for mc in (proposal.get("missing_capabilities") or []) if str(mc).strip()][:6],
        "rejected_hallucinated_items": rejected,
        "confidence_score": round(conf_val, 3),
        "requires_owner_approval": True,
    }


def _build_openai_provider() -> OpenAIProvider | None:
    settings = get_settings()
    if not settings.ai_workspace_config_enabled or not settings.openai_api_key:
        return None
    model = settings.openai_config_model or settings.openai_model or "gpt-4o-mini"
    return OpenAIProvider(
        api_key=settings.openai_api_key,
        model=model,
        temperature=0.15,
        max_tokens=1600,
        request_timeout_seconds=35.0,
        use_responses_api=settings.openai_use_responses_api,
    )


class SectorIntelligenceAIService:
    def __init__(self, db: Session) -> None:
        self._db = db

    async def classify_activity(
        self,
        *,
        description: str,
        country_code: str | None = None,
        locale: str = "fr",
        allow_ai: bool = True,
    ) -> dict[str, Any]:
        clean_desc = redact_sensitive_text(description or "").strip()[:1500]
        if not clean_desc:
            return {"candidates": [], "ai_used": False, "provider": None, "model": None, "requires_owner_confirmation": True}

        # Pull real catalog candidates first so AI can ONLY choose from verified official codes
        tokens = [w for w in clean_desc.lower().replace(",", " ").replace(".", " ").split() if len(w) >= 4]
        pool: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for tok in tokens[:8]:
            for hit in search_economic_activities(tok, country_code=country_code, locale=locale, limit=8):
                key = (hit["system"], hit["code"])
                if key not in seen:
                    seen.add(key)
                    pool.append(hit)
                if len(pool) >= 35:
                    break
            if len(pool) >= 35:
                break
        if not pool:
            pool = search_economic_activities("", country_code=country_code, locale=locale, limit=20)

        country = get_country(country_code) if country_code else None
        provider = _build_openai_provider() if allow_ai else None
        if provider is not None:
            catalog_text = "\n".join(
                f"- {p['system']}:{p['code']} | {p['title']} | sector={p['avenqo_sector']}" for p in pool
            )
            schema = {
                "type": "object",
                "properties": {
                    "matches": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "system": {"type": "string"},
                                "code": {"type": "string"},
                                "confidence": {"type": "number"},
                                "reason": {"type": "string"},
                            },
                            "required": ["system", "code", "confidence", "reason"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["matches"],
                "additionalProperties": False,
            }
            try:
                parsed, usage = await provider.generate_structured(
                    system_instruction=(
                        "You are AVENQO Sector Intelligence. Pick up to 5 BEST matching economic activity codes "
                        "STRICTLY from the provided official catalog list. NEVER invent a code. "
                        f"Respond with reasons in {'French' if locale.startswith('fr') else 'English'}."
                    ),
                    prompt=(
                        f"Country: {country['names']['en'] if country else (country_code or 'Global')}\n"
                        f"Business description:\n{wrap_untrusted_document(clean_desc, source_label='owner_description')}\n\n"
                        f"Official catalog candidates:\n{catalog_text}"
                    ),
                    schema_name="economic_activity_classification",
                    json_schema=schema,
                    strict=True,
                )
                valid_matches = []
                for m in parsed.get("matches") or []:
                    hit = get_economic_activity(str(m.get("system") or ""), str(m.get("code") or ""))
                    if hit is None:
                        continue
                    valid_matches.append({
                        "system": hit["s"],
                        "code": hit["c"],
                        "title": hit["fr"] if locale.startswith("fr") else hit["en"],
                        "avenqo_sector": hit["av"],
                        "confidence": round(max(0.0, min(1.0, float(m.get("confidence") or 0.7))), 3),
                        "reason": str(m.get("reason") or "")[:240],
                    })
                if valid_matches:
                    return {
                        "candidates": valid_matches[:5],
                        "ai_used": True,
                        "provider": "openai",
                        "model": usage.model,
                        "tokens": {"input": usage.input_tokens, "output": usage.output_tokens},
                        "requires_owner_confirmation": True,
                    }
            except Exception as exc:
                logger.warning("sector_ai_classify_fallback err=%s", type(exc).__name__)

        # Deterministic catalog fallback (honestly marked ai_used=False)
        fallback = [
            {
                "system": p["system"],
                "code": p["code"],
                "title": p["title"],
                "avenqo_sector": p["avenqo_sector"],
                "confidence": 0.55,
                "reason": "Correspondance par mots-clés du catalogue officiel" if locale.startswith("fr") else "Official catalog keyword match",
            }
            for p in pool[:5]
        ]
        return {
            "candidates": fallback,
            "ai_used": False,
            "provider": None,
            "model": None,
            "requires_owner_confirmation": True,
        }

    async def recommend_workspace(
        self,
        *,
        company_id: UUID | None,
        description: str = "",
        country_code: str | None = None,
        headcount_bracket: str | None = None,
        exact_headcount: int | None = None,
        site_count: int | None = None,
        org_geography: str | None = None,
        sector_code: str = "custom",
        economic_activity_code: str | None = None,
        classification_system: str | None = None,
        locale: str = "fr",
        allow_ai: bool = True,
        persist_draft: bool = True,
    ) -> dict[str, Any]:
        bp = get_sector_blueprint(sector_code)
        is_solo = headcount_bracket == "1"
        clean_desc = redact_sensitive_text(description or "").strip()[:2000]
        req_id = f"ws_cfg_{uuid4().hex[:12]}"
        # Only custom onboarding recommendations are reused by input; existing
        # explicit configuration workflows keep their historical behavior.
        if persist_draft and company_id is not None and sector_code == "custom":
            fingerprint = hashlib.sha256(json.dumps(
                [str(company_id), clean_desc, country_code, headcount_bracket,
                 exact_headcount, site_count, org_geography, sector_code,
                 economic_activity_code, classification_system, locale, allow_ai],
                ensure_ascii=False, separators=(",", ":"),
            ).encode("utf-8")).hexdigest()
            req_id = f"ws_cfg_v2_{fingerprint}"
            # Serialize requests for one tenant on PostgreSQL, avoiding concurrent
            # provider calls and duplicate version numbers.
            self._db.scalar(select(Company).where(Company.id == company_id).with_for_update())
            cached = self._db.scalar(
                select(CompanyWorkspaceConfig).where(
                    CompanyWorkspaceConfig.company_id == company_id,
                    CompanyWorkspaceConfig.request_id == req_id,
                    CompanyWorkspaceConfig.status.in_(("draft", "active")),
                ).order_by(desc(CompanyWorkspaceConfig.version))
            )
            if cached is not None:
                result = validate_workspace_recommendation({
                    "economic_activity_code": cached.economic_activity_code,
                    "classification_system": cached.classification_system,
                    "departments": cached.departments_json,
                    "roles": cached.roles_json,
                    "recommended_modules": cached.recommended_modules_json,
                    "recommended_kpis": cached.recommended_kpis_json,
                    "recommended_tasks": cached.recommended_tasks_json,
                    "recommended_connectors": cached.recommended_connectors_json,
                    "justifications": cached.ai_justifications_json,
                    "missing_capabilities": cached.missing_capabilities_json,
                    "confidence_score": cached.confidence_score,
                }, fallback_sector=sector_code, headcount_bracket=headcount_bracket)
                result.update(config_id=str(cached.id), version=cached.version,
                              status=cached.status, request_id=req_id,
                              ai_used=bool(cached.ai_provider), ai_provider=cached.ai_provider,
                              ai_model=cached.ai_model, reused=True)
                self._db.commit()
                return result
        base_modules = [m for m in SECTOR_TO_MODULES.get(sector_code, ["accounting", "crm", "ocr"]) if m in VALID_MODULE_KEYS]
        base_proposal = {
            "economic_activity_code": economic_activity_code,
            "classification_system": classification_system,
            "departments": [] if is_solo else ["Direction", "Opérations", "Finance & Comptabilité"] if locale.startswith("fr") else ["Executive", "Operations", "Finance & Accounting"],
            "roles": [
                {
                    "title": pos,
                    "department": "operations",
                    "missions": [f"Opérations quotidiennes — {pos}" if locale.startswith("fr") else f"Daily operations — {pos}"],
                    "proposed_permissions": ["data:read"],
                }
                for pos in bp.positions[: (1 if is_solo else 6)]
            ],
            "recommended_modules": base_modules,
            "recommended_kpis": list(bp.kpis),
            "recommended_tasks": list(bp.features),
            "recommended_connectors": list(bp.connectors),
            "justifications": [
                f"Configuration basée sur le profil sectoriel '{sector_code}' et l'effectif '{headcount_bracket or 'non précisé'}'."
                if locale.startswith("fr")
                else f"Configuration grounded in sector profile '{sector_code}' and size bracket '{headcount_bracket or 'unspecified'}'."
            ],
            "missing_capabilities": [],
            "confidence_score": 0.65,
        }

        ai_used = False
        ai_provider: str | None = None
        ai_model: str | None = None
        raw_proposal = base_proposal

        provider = _build_openai_provider() if allow_ai else None
        if provider is not None:
            lang_name = "French" if locale.startswith("fr") else "English"
            occ_sample = [o["title"] for o in search_occupations(sector_code, limit=8)]
            schema = {
                "type": "object",
                "properties": {
                    "departments": {"type": "array", "items": {"type": "string"}},
                    "roles": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "department": {"type": "string"},
                                "missions": {"type": "array", "items": {"type": "string"}},
                                "proposed_permissions": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["title", "department", "missions", "proposed_permissions"],
                            "additionalProperties": False,
                        },
                    },
                    "recommended_modules": {"type": "array", "items": {"type": "string"}},
                    "recommended_kpis": {"type": "array", "items": {"type": "string"}},
                    "recommended_tasks": {"type": "array", "items": {"type": "string"}},
                    "recommended_connectors": {"type": "array", "items": {"type": "string"}},
                    "justifications": {"type": "array", "items": {"type": "string"}},
                    "missing_capabilities": {"type": "array", "items": {"type": "string"}},
                    "confidence_score": {"type": "number"},
                },
                "required": [
                    "departments", "roles", "recommended_modules", "recommended_kpis",
                    "recommended_tasks", "recommended_connectors", "justifications",
                    "missing_capabilities", "confidence_score",
                ],
                "additionalProperties": False,
            }
            try:
                parsed, usage = await provider.generate_structured(
                    system_instruction=(
                        f"You are AVENQO CENTRAL AI Workspace Architect. Respond in {lang_name}. "
                        f"Recommend modules ONLY from: {sorted(VALID_MODULE_KEYS)}. "
                        f"Recommend connectors ONLY from: {sorted(CONNECTOR_CATALOG_STATUS.keys())}. "
                        "NEVER propose sensitive permissions (billing:manage, company:manage, users:manage, accounting:approve, admin:all). "
                        "If headcount_bracket is '1' (solo worker), return an EMPTY departments array. "
                        "Be honest in missing_capabilities about any requested feature not in the module list."
                    ),
                    prompt=(
                        f"Country: {country_code or 'Global'}\n"
                        f"Headcount bracket: {headcount_bracket or 'unspecified'} (exact: {exact_headcount})\n"
                        f"Sites: {site_count or 1} ({org_geography or 'single_site'})\n"
                        f"Sector: {sector_code} | Activity: {classification_system}:{economic_activity_code}\n"
                        f"Sample official occupations: {', '.join(occ_sample)}\n"
                        f"Business description:\n{wrap_untrusted_document(clean_desc or sector_code, source_label='workspace_setup')}"
                    ),
                    schema_name="workspace_configuration_proposal",
                    json_schema=schema,
                    strict=True,
                )
                raw_proposal = {
                    **parsed,
                    "economic_activity_code": economic_activity_code,
                    "classification_system": classification_system,
                }
                ai_used = True
                ai_provider = "openai"
                ai_model = usage.model
            except Exception as exc:
                logger.warning("workspace_ai_recommend_fallback err=%s", type(exc).__name__)

        validated = validate_workspace_recommendation(
            raw_proposal,
            fallback_sector=sector_code,
            headcount_bracket=headcount_bracket,
        )
        validated["ai_used"] = ai_used
        validated["ai_provider"] = ai_provider
        validated["ai_model"] = ai_model
        validated["request_id"] = req_id

        if persist_draft and company_id is not None:
            latest = self._db.scalar(
                select(CompanyWorkspaceConfig)
                .where(CompanyWorkspaceConfig.company_id == company_id)
                .order_by(desc(CompanyWorkspaceConfig.version))
            )
            next_version = (latest.version + 1) if latest else 1
            cfg = CompanyWorkspaceConfig(
                company_id=company_id,
                version=next_version,
                source_mode="ai_recommended" if ai_used else "manual",
                status="draft",
                economic_activity_code=validated["economic_activity_code"],
                classification_system=validated["classification_system"],
                headcount_bracket=headcount_bracket,
                exact_headcount=exact_headcount,
                site_count=site_count,
                org_geography=org_geography,
                departments_json=validated["departments"],
                roles_json=validated["roles"],
                recommended_modules_json=validated["recommended_modules"],
                recommended_kpis_json=validated["recommended_kpis"],
                recommended_tasks_json=validated["recommended_tasks"],
                recommended_connectors_json=[c["id"] for c in validated["recommended_connectors"]],
                ai_justifications_json=validated["ai_justifications"],
                missing_capabilities_json=validated["missing_capabilities"],
                confidence_score=validated["confidence_score"],
                ai_provider=ai_provider,
                ai_model=ai_model,
                request_id=req_id,
            )
            self._db.add(cfg)
            self._db.commit()
            validated["config_id"] = str(cfg.id)
            validated["version"] = cfg.version
            validated["status"] = cfg.status

        return validated

    def apply_workspace_config(
        self,
        company_id: UUID,
        *,
        actor_user_id: UUID,
        config_id: UUID | None = None,
        departments: list[str] | None = None,
        roles: list[dict[str, Any]] | None = None,
        headcount_bracket: str | None = None,
        exact_headcount: int | None = None,
        site_count: int | None = None,
        org_geography: str | None = None,
        primary_activity_code: str | None = None,
        primary_classification_system: str | None = None,
        secondary_activity_codes: list[str] | None = None,
        business_description: str | None = None,
        config_mode: str = "manual",
    ) -> dict[str, Any]:
        company = self._db.get(Company, company_id)
        if company is None:
            raise ValueError("Entreprise introuvable")

        if config_id is not None:
            supplied = self._db.get(CompanyWorkspaceConfig, config_id)
            if supplied is None or supplied.company_id != company_id:
                raise ValueError("Workspace configuration not found for this company")

        # Update company metadata (non-escalating)
        if headcount_bracket is not None:
            company.headcount_bracket = headcount_bracket[:32]
        if exact_headcount is not None:
            company.exact_headcount = max(1, int(exact_headcount))
        if site_count is not None:
            company.site_count = max(1, int(site_count))
        if org_geography is not None:
            company.org_geography = org_geography[:32]
        if primary_activity_code is not None:
            company.primary_activity_code = primary_activity_code[:32]
        if primary_classification_system is not None:
            company.primary_classification_system = primary_classification_system[:32]
        if secondary_activity_codes is not None:
            company.secondary_activity_codes_json = list(secondary_activity_codes)[:10]
        if business_description is not None:
            company.business_description = business_description[:2000]
        company.config_mode = "ai_recommended" if config_mode == "ai_recommended" else "manual"

        # Mark previous active configs as superseded (kept for rollback)
        prev_actives = self._db.scalars(
            select(CompanyWorkspaceConfig).where(
                CompanyWorkspaceConfig.company_id == company_id,
                CompanyWorkspaceConfig.status == "active",
            )
        ).all()
        for prev in prev_actives:
            prev.status = "superseded"

        target = self._db.get(CompanyWorkspaceConfig, config_id) if config_id else None
        if target is None or target.company_id != company_id:
            latest = self._db.scalar(
                select(CompanyWorkspaceConfig)
                .where(CompanyWorkspaceConfig.company_id == company_id)
                .order_by(desc(CompanyWorkspaceConfig.version))
            )
            target = CompanyWorkspaceConfig(
                company_id=company_id,
                version=(latest.version + 1) if latest else 1,
                source_mode=company.config_mode,
                status="active",
                economic_activity_code=company.primary_activity_code,
                classification_system=company.primary_classification_system,
                secondary_activity_codes_json=list(company.secondary_activity_codes_json or []),
                headcount_bracket=company.headcount_bracket,
                exact_headcount=company.exact_headcount,
                site_count=company.site_count,
                org_geography=company.org_geography,
                departments_json=list(departments or []),
                roles_json=list(roles or []),
                recommended_modules_json=[],
                recommended_kpis_json=[],
                recommended_tasks_json=[],
                recommended_connectors_json=[],
                ai_justifications_json=[],
                missing_capabilities_json=[],
            )
            self._db.add(target)
        else:
            if departments is not None:
                target.departments_json = list(departments)
            if roles is not None:
                target.roles_json = list(roles)
            target.status = "active"

        target.approved_by_user_id = actor_user_id
        target.approved_at = datetime.now(timezone.utc)

        # Sync departments into CompanyEnterpriseConfiguration without touching RBAC roles
        ent_cfg = self._db.scalar(
            select(CompanyEnterpriseConfiguration).where(CompanyEnterpriseConfiguration.company_id == company_id)
        )
        if ent_cfg is not None and target.departments_json:
            ent_cfg.departments_json = list(target.departments_json)
            ent_cfg.config_version = (ent_cfg.config_version or 0) + 1
            ent_cfg.updated_by_user_id = actor_user_id

        # Create safe non-escalating org positions (existing titles preserved)
        existing_titles = {
            r.title.lower()
            for r in self._db.scalars(
                select(CompanyOrgPosition).where(CompanyOrgPosition.company_id == company_id)
            ).all()
        }
        created_positions = 0
        for r in target.roles_json or []:
            if not isinstance(r, dict):
                continue
            title = str(r.get("title") or "").strip()[:120]
            if not title or title.lower() in existing_titles:
                continue
            safe_perms, _ = sanitize_proposed_permissions(r.get("proposed_permissions"))
            self._db.add(
                CompanyOrgPosition(
                    company_id=company_id,
                    title=title,
                    department=str(r.get("department") or "").strip()[:120] or None,
                    missions_json=[str(x) for x in (r.get("missions") or [])][:6],
                    scoped_permissions_json=safe_perms,
                    is_active=True,
                )
            )
            existing_titles.add(title.lower())
            created_positions += 1

        self._db.commit()
        return {
            "config_id": str(target.id),
            "version": target.version,
            "status": target.status,
            "source_mode": target.source_mode,
            "departments": list(target.departments_json or []),
            "created_positions": created_positions,
            "approved_at": target.approved_at.isoformat() if target.approved_at else None,
        }

    def rollback_workspace_config(self, company_id: UUID, version: int, *, actor_user_id: UUID) -> dict[str, Any]:
        target = self._db.scalar(
            select(CompanyWorkspaceConfig).where(
                CompanyWorkspaceConfig.company_id == company_id,
                CompanyWorkspaceConfig.version == version,
            )
        )
        if target is None:
            raise ValueError(f"Version {version} introuvable")
        for row in self._db.scalars(
            select(CompanyWorkspaceConfig).where(
                CompanyWorkspaceConfig.company_id == company_id,
                CompanyWorkspaceConfig.status == "active",
            )
        ).all():
            row.status = "rolled_back"
        target.status = "active"
        target.approved_by_user_id = actor_user_id
        target.approved_at = datetime.now(timezone.utc)
        self._db.commit()
        return {
            "config_id": str(target.id),
            "version": target.version,
            "status": target.status,
            "departments": list(target.departments_json or []),
            "roles": list(target.roles_json or []),
        }

