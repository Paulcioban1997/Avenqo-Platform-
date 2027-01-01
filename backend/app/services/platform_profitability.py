"""Super Admin profitability aggregates. No tenant business content.

Measured money comes only from stored Live collections and finance-typed
infrastructure entries. Configured credit conversion is labeled as an estimate.
Candidate prices stay a proposal and are never treated as live revenue.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from backend.app.config.settings import get_settings
from backend.app.services.platform_overview_stats import build_platform_overview
from payments.candidate_commercial_policy import candidate_policy_view
from payments.commercial_margin import simulate_2027_offer_matrix
from payments.master_catalog import CATALOG_VERSION
from payments.plans import get_plan, plan_for_account

_TRACKED_VENDORS = (
    ("Railway", "Backend, PostgreSQL, RAM, CPU"),
    ("Render", "Frontend Sandbox"),
    ("Vercel", "Frontend Production (plafond 25 USD/mois)"),
    ("Backblaze B2 / Tigris", "Stockage objet documentaire & sauvegardes"),
    ("OpenAI", "Tokens et outils IA (GPT)"),
    ("Anthropic", "Tokens IA (Claude)"),
    ("Google Gemini", "Tokens IA (Gemini)"),
    ("xAI", "Tokens IA (Grok)"),
    ("Stripe", "Frais de paiement et conversion"),
    ("Resend", "Courriels transactionnels"),
    ("Telnyx", "Téléphonie et SMS"),
    ("Retell AI", "Agents vocaux"),
    ("GitHub", "CI/CD et Actions"),
)

_PRODUCT_COST_CENTERS = (
    "AVENQO",
    "FISQORA",
    "JAVENO",
    "PMC AI ENGINEERING",
)


def _money_minor(entries: list[dict[str, Any]]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for entry in entries:
        currency = str(entry.get("currency") or "").upper()
        amount = int(entry.get("amount_minor") or 0)
        if not currency:
            continue
        totals[currency] = totals.get(currency, 0) + amount
    return totals


def _included_credits_for_company(company: dict[str, Any]) -> int | None:
    plan_code = str(company.get("plan") or "").strip().lower()
    if not plan_code:
        return None
    schedule = company.get("price_schedule") or CATALOG_VERSION
    try:
        return plan_for_account(plan_code, schedule).monthly_ai_credits
    except ValueError:
        return None


def build_platform_profitability(db: Session) -> dict[str, Any]:
    overview = build_platform_overview(db, company_scope="all")
    settings = get_settings()
    credit_rate = Decimal(str(settings.avenqo_provider_cost_per_credit_usd))
    companies = []
    usage_alerts = []
    estimated_ai_usd = Decimal("0")
    observed_credit_companies = 0
    total_storage_bytes = 0

    for company in overview.get("companies") or []:
        plan_code = str(company.get("plan") or "")
        credits_used = company.get("ai_credits_used")
        included = _included_credits_for_company(company)
        storage_bytes = company.get("storage_bytes_used")
        if isinstance(storage_bytes, int) and storage_bytes >= 0:
            total_storage_bytes += storage_bytes
        estimated = None
        usage_ratio = None
        if isinstance(credits_used, int):
            observed_credit_companies += 1
            estimated = (Decimal(credits_used) * credit_rate).quantize(Decimal("0.000001"))
            estimated_ai_usd += estimated
            if included:
                usage_ratio = credits_used / included
                if usage_ratio >= 0.70:
                    usage_alerts.append({
                        "company_id": company.get("id"),
                        "company_name": company.get("name"),
                        "plan": plan_code,
                        "ai_credits_used": credits_used,
                        "included_monthly_credits": included,
                        "usage_ratio": round(usage_ratio, 4),
                        "alert_tier": (
                            100 if usage_ratio >= 1.0
                            else 95 if usage_ratio >= 0.95
                            else 85 if usage_ratio >= 0.85
                            else 70
                        ),
                        "classification": company.get("classification"),
                    })
        companies.append({
            "company_id": company.get("id"),
            "company_name": company.get("name"),
            "plan": plan_code,
            "classification": company.get("classification"),
            "billing_status": company.get("billing_status"),
            "ai_credits_used": credits_used,
            "included_monthly_credits": included,
            "estimated_ai_provider_cost_usd": None if estimated is None else str(estimated),
            "storage_bytes": storage_bytes if isinstance(storage_bytes, int) else None,
            "telephony_cost": None,
            "gross_margin": None,
            "deficit": None,
            "cost_basis": "estimate_or_unavailable",
        })

    infra_entries = overview.get("infrastructure_costs") or []
    infra_status = (overview.get("metric_availability") or {}).get("infrastructure_costs", "unavailable")
    recorded_providers = {
        str(entry.get("provider") or "").strip().lower()
        for entry in infra_entries
        if isinstance(entry, dict)
    }
    vendor_checklist = [
        {
            "vendor": name,
            "scope": scope,
            "status": (
                "recorded"
                if any(part.strip().lower() in recorded_providers for part in name.split("/"))
                else "unavailable_invoice_required"
            ),
            "label": "Enregistré" if any(part.strip().lower() in recorded_providers for part in name.split("/")) else "unavailable / facture requise",
        }
        for name, scope in _TRACKED_VENDORS
    ]
    mrr = overview.get("mrr") or []
    arr = overview.get("arr") or []
    collected = overview.get("avenqo_collected_revenue") or []

    live_revenue_available = bool(collected) or (overview.get("commercial_data_status") == "connected")
    margin_status = "unavailable"
    if live_revenue_available and infra_status == "stored":
        margin_status = "partial_measured_inputs"
    break_even_status = "unavailable"
    if infra_status == "stored" and mrr:
        break_even_status = "computable_from_stored_inputs"

    catalog_reference = []
    for code in ("base", "professional", "enterprise"):
        plan = get_plan(code)
        catalog_reference.append({
            "code": plan.code.value,
            "monthly_price_cad": plan.monthly_price_cad,
            "annual_price_cad": plan.annual_price_cad,
            "included_monthly_credits": plan.monthly_ai_credits,
            "source": "master_2027_01",
        })

    return {
        "scope": "platform_metadata_only",
        "business_access": False,
        "impersonation": False,
        "publication": "SANDBOX-PENDING",
        "addon_mrr": {"status": "unavailable", "value": None, "note": "Add-on MRR stays unavailable until paid add-on invoices are stored."},
        "ai_pack_revenue": {"status": "unavailable", "value": None},
        "voice_revenue": {"status": "unavailable", "value": None},
        "stripe_fees": {"status": "unavailable", "value": None},
        "revenue": {
            "mrr": mrr,
            "arr": arr,
            "collected_live": collected,
            "mrr_status": (overview.get("metric_availability") or {}).get("mrr", "unavailable"),
            "note": "MRR and ARR come only from stored Live invoices. Catalog prices are not multiplied into revenue.",
        },
        "pnl": {
            "revenue": {"status": (overview.get("metric_availability") or {}).get("mrr", "unavailable"), "value": collected or None},
            "direct_cogs": {"status": "partial" if infra_status == "stored" else "unavailable", "value": None, "note": "facture requise pour les fournisseurs manquants"},
            "gross_margin": {"status": margin_status, "value": None},
            "opex": {"status": "unavailable", "value": None, "note": "facture requise"},
            "operating_income_ebit": {"status": "unavailable", "value": None, "note": "Requiert marge brute et OPEX vérifiés"},
            "net_income": {"status": "unavailable", "value": None, "note": "Requiert EBIT, intérêts et impôts vérifiés"},
        },
        "cost_centers": [
            {
                "product": product,
                "status": "partial" if (product == "AVENQO" and infra_status == "stored") else "unavailable",
                "note": "facture requise" if product != "AVENQO" or infra_status != "stored" else "Saisies Finance AVENQO uniquement",
            }
            for product in _PRODUCT_COST_CENTERS
        ],
        "vendor_invoice_checklist": vendor_checklist,
        "catalog_reference": catalog_reference,
        "candidate_policy": candidate_policy_view(),
        "infrastructure_costs": {
            "status": infra_status,
            "entries": infra_entries,
            "totals_minor": _money_minor(infra_entries) if infra_status == "stored" else {},
            "note": "Only finance-typed stored entries are shown. Missing invoices stay unavailable.",
        },
        "ai": {
            "period": overview.get("ai_credits_period"),
            "credits_used": overview.get("ai_credits_used"),
            "credits_used_30d_attempts": overview.get("ai_model_costs_credits_30d"),
            "credits_status": overview.get("ai_credits_status"),
            "companies_with_balance": observed_credit_companies,
            "configured_provider_cost_per_credit_usd": str(credit_rate),
            "estimated_provider_cost_usd": (
                f"{float(overview['ai_model_costs_usd_30d']):.6f}"
                if overview.get("ai_model_costs_usd_30d") is not None
                else str(estimated_ai_usd.quantize(Decimal("0.000001")))
            ),
            "recorded_provider_cost_usd_30d": (
                None if overview.get("ai_model_costs_usd_30d") is None
                else f"{float(overview['ai_model_costs_usd_30d']):.6f}"
            ),
            "estimate_basis": (
                "recorded_provider_attempts_30d"
                if overview.get("ai_model_costs_usd_30d") is not None
                else "configured_conversion_not_invoice"
            ),
            "invoice_status": (
                "stored"
                if (overview.get("metric_availability") or {}).get("ai_model_costs") in ("stored", "zero")
                else "unavailable"
            ),
        },
        "storage": {
            "status": "metadata_observed" if total_storage_bytes > 0 else "unavailable",
            "total_bytes_observed": total_storage_bytes,
            "invoice_status": "unavailable",
            "note": "Per-company storage byte metadata only (no tenant document content). Vendor S3 invoices remain required.",
        },
        "telephony": {
            "status": "unavailable",
            "note": "No telephony invoice is stored in platform finance entries.",
        },
        "gross_margin": {
            "status": margin_status,
            "value": None,
            "note": "A real gross margin is shown only when Live revenue and stored infrastructure costs are both present.",
        },
        "break_even": {
            "status": break_even_status,
            "clients": None,
            "note": "Break-even stays unavailable until measured fixed costs and Live MRR are both stored.",
        },
        "usage_alerts": usage_alerts,
        "companies": companies,
        "deficit_companies": {
            "status": "unavailable",
            "items": [],
            "note": "A company is not marked deficit from catalog prices or hypothetical costs.",
        },
        "forecast": {
            "status": "simulation_only",
            "note": "Projections are mathematical scenarios (not verified vendor invoices).",
            "scenarios_2027_count": len(simulate_2027_offer_matrix()),
        },
    }
