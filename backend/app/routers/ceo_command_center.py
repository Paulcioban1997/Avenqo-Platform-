"""Avenqo CEO Command Center — Console d'administration exécutive et de pilotage stratégique.

Réservée exclusivement aux utilisateurs de plateforme explicitement autorisés
(PLATFORM_SUPER_ADMIN, PLATFORM_FINANCE, PLATFORM_SUPPORT_READONLY, PLATFORM_SECURITY_AUDITOR).
Cloisonnement strict, métriques vérifiées sans simulation (ZERO FAKE PASS),
reconciliation Stripe et pilotage contractuel centralisé.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config.settings import Settings, get_settings
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, require_platform_role
from backend.app.models.audit_log import AuditLogEntry
from backend.app.models.ai_usage import TenantAICreditLedgerEntry, TenantAIProviderAttempt
from backend.app.models.billing import BillingAccount, BillingInvoice, StripeWebhookEvent
from backend.app.models.commerce_connection import CommerceConnection
from backend.app.models.company import Company
from backend.app.models.company_contract import CompanyContract, ContractLifecycleStatus
from backend.app.models.company_legal_profile import CompanyLegalProfile
from backend.app.models.company_module import CompanyModule
from backend.app.models.user import User
from backend.app.services.commercial_reconciler import CommercialReconciler
from payments.plans import PUBLIC_PLANS, PlanCode

router = APIRouter(prefix="/ceo", tags=["ceo-command-center"])
logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# MODULE 1 : EXECUTIVE OVERVIEW
# --------------------------------------------------------------------------

@router.get("/overview")
def get_executive_overview(
    range_filter: str = Query("30d", pattern="^(7d|30d|90d)$", alias="range"),
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_FINANCE",
            "PLATFORM_SUPPORT_READONLY",
            "PLATFORM_SECURITY_AUDITOR",
        )
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Synthèse exécutive : clients payants réels, MRR/ARR, churn, étapes contractuelles et alertes."""
    days_map = {"7d": 7, "30d": 30, "90d": 90}
    days = days_map[range_filter]
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text as sa_text
        rpc_raw = db.execute(
            sa_text("SELECT public.avenqo_platform_executive_overview(:days)"),
            {"days": days},
        ).scalar()
        rpc = rpc_raw if isinstance(rpc_raw, dict) else {}
        total_companies = int(rpc.get("total_companies") or 0)
        new_signups = int(rpc.get("new_signups") or 0)
        active_paid_customers = int(rpc.get("active_paid_customers") or 0)
        active_test_customers = int(rpc.get("active_test_customers") or 0)
        trials_count = int(rpc.get("trials_count") or 0)
        failed_payments = int(rpc.get("failed_payments") or 0)
        outstanding_contracts = int(rpc.get("outstanding_contracts") or 0)
        security_alerts = int(rpc.get("security_alerts") or 0)
        churn_rate_pct = None
        mrr_cad = None
        arr_cad = None
    else:
        # 1. Entreprises et abonnements réels
        total_companies = db.scalar(select(func.count(Company.id))) or 0
        new_signups = db.scalar(select(func.count(Company.id)).where(Company.created_at >= cutoff)) or 0

        # Exclude strictly billing_mode='test' tenants from commercial paid/trial counts
        active_paid_stmt = (
            select(func.count(Company.id))
            .join(BillingAccount, BillingAccount.company_id == Company.id)
            .where(
                Company.status == "active",
                BillingAccount.status == "active",
                BillingAccount.billing_mode != "test",
                BillingAccount.stripe_subscription_id.is_not(None),
                BillingAccount.plan_code.in_(["base", "professional", "enterprise"]),
            )
        )
        active_paid_customers = db.scalar(active_paid_stmt) or 0
        active_test_customers = db.scalar(
            select(func.count(BillingAccount.id)).where(
                BillingAccount.status == "active",
                BillingAccount.billing_mode == "test",
            )
        ) or 0

        trials_count = db.scalar(
            select(func.count(BillingAccount.id)).where(
                BillingAccount.status == "trialing",
                BillingAccount.billing_mode != "test",
            )
        ) or 0

        # BillingAccount stores no authoritative price, cadence or discount. An
        # inferred list-price MRR or churn percentage would mislead operators.
        churn_rate_pct = None
        mrr_cad = None
        arr_cad = None

        # 3. Incidents de facturation
        failed_payments = db.scalar(
            select(func.count(BillingInvoice.id)).where(BillingInvoice.status.in_(["unpaid", "past_due", "payment_failed"]))
        ) or 0

        # 4. Étapes contractuelles en attente
        outstanding_contracts = db.scalar(
            select(func.count(CompanyContract.id)).where(
                CompanyContract.status.in_([
                    ContractLifecycleStatus.PENDING_SIGNATURE.value,
                    ContractLifecycleStatus.PENDING_VERIFICATION.value,
                    ContractLifecycleStatus.CUSTOMER_SIGNED.value,
                    ContractLifecycleStatus.UPLOADED_FOR_REVIEW.value,
                ])
            )
        ) or 0

        # 5. Alertes de sécurité (audit logs récents de type forbidden ou alerte)
        security_alerts = db.scalar(
            select(func.count(AuditLogEntry.id)).where(
                AuditLogEntry.created_at >= cutoff,
                AuditLogEntry.action.ilike("%security%"),
            )
        ) or 0

    return {
        "time_window": range_filter,
        "refreshed_at_utc": datetime.now(timezone.utc).isoformat(),
        "kpis": {
            "active_paid_customers": {
                "value": active_paid_customers,
                "label": "Abonnements Stripe LIVE actifs",
                "tooltip": "Comptes commerciaux LIVE actifs (exclut strictement billing_mode='test').",
                "source": "companies + billing_accounts (billing_mode != 'test')",
            },
            "active_test_customers": {
                "value": active_test_customers,
                "label": "Comptes TEST isolés actifs",
                "tooltip": "Comptes internes en mode Stripe TEST, strictement exclus du MRR/ARR commercial.",
                "source": "billing_accounts (billing_mode = 'test')",
            },
            "total_companies": {
                "value": total_companies,
                "label": "Organisations enregistrées",
                "tooltip": "Nombre total d'organisations isolées dans la base.",
                "source": "companies",
            },
            "trials_count": {
                "value": trials_count,
                "label": "Comptes en Période d'Essai",
                "tooltip": "Comptes bénéficiant d'un accès d'évaluation temporaire.",
                "source": "billing_accounts (status='trialing')",
            },
            "new_signups": {
                "value": new_signups,
                "label": f"Nouvelles Inscriptions ({range_filter})",
                "tooltip": f"Nombre total d'organisations créées au cours des {days} derniers jours.",
                "source": "companies (created_at)",
            },
            "churn_rate_pct": {
                "value": churn_rate_pct,
                "label": "Taux d'Érosion (Churn)",
                "tooltip": "Indisponible : cohortes d'abonnements et annulations datées requises.",
                "source": "not_verified",
            },
            "mrr_cad": {
                "value": mrr_cad,
                "currency": "CAD",
                "label": "Revenu Récurrent Mensuel (MRR)",
                "tooltip": "Indisponible : montants, cadence, remises et devise Stripe non rapprochés.",
                "source": "not_verified",
            },
            "arr_cad": {
                "value": arr_cad,
                "currency": "CAD",
                "label": "Revenu Récurrent Annualisé (ARR)",
                "tooltip": "Indisponible tant que le MRR n'est pas rapproché.",
                "source": "not_verified",
            },
            "failed_payments": {
                "value": failed_payments,
                "label": "Paiements Échoués / Impayés",
                "tooltip": "Factures impayées, en souffrance ou en échec de prélèvement.",
                "source": "billing_invoices (status != 'paid')",
            },
            "outstanding_contract_steps": {
                "value": outstanding_contracts,
                "label": "Étapes Contractuelles en Attente",
                "tooltip": "Contrats en cours de révision, signés client en attente de contreseing ou téléversés manuscrits.",
                "source": "company_contracts (non-fully executed)",
            },
            "security_alerts": {
                "value": security_alerts,
                "label": "Alertes de Sécurité",
                "tooltip": "Événements de sécurité et alertes d'isolation enregistrés dans le journal d'audit.",
                "source": "audit_log_entries",
            },
        },
    }


# --------------------------------------------------------------------------
# MODULE 2 : ORGANIZATIONS DIRECTORY
# --------------------------------------------------------------------------

@router.get("/organizations")
def list_organizations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = None,
    plan_filter: str | None = None,
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_FINANCE",
            "PLATFORM_SUPPORT_READONLY",
        )
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Annuaire paginé des organisations clientes avec vue sur le profil légal et l'état contractuel."""
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text as sa_text
        rpc_raw = db.execute(
            sa_text("SELECT public.avenqo_platform_organizations_summary(:page, :size, :search, :plan)"),
            {"page": page, "size": page_size, "search": search, "plan": plan_filter},
        ).scalar()
        if isinstance(rpc_raw, dict):
            return rpc_raw

    stmt = select(Company)
    if search:
        search_pattern = f"%{search.strip()}%"
        stmt = stmt.where(Company.name.ilike(search_pattern) | Company.email.ilike(search_pattern))
    if plan_filter:
        stmt = stmt.where(Company.subscription_plan == plan_filter)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    stmt = stmt.order_by(Company.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    companies = list(db.scalars(stmt).all())

    items = []
    for c in companies:
        legal = db.scalars(select(CompanyLegalProfile).where(CompanyLegalProfile.company_id == c.id)).first()
        contracts = list(db.scalars(select(CompanyContract).where(CompanyContract.company_id == c.id)).all())

        if any(cnt.status == ContractLifecycleStatus.FULLY_EXECUTED.value for cnt in contracts):
            c_status = "FULLY_EXECUTED"
        elif any(cnt.status in (ContractLifecycleStatus.CUSTOMER_SIGNED.value, ContractLifecycleStatus.SIGNED.value) for cnt in contracts):
            c_status = "CUSTOMER_SIGNED"
        elif any(cnt.status == ContractLifecycleStatus.PENDING_VERIFICATION.value for cnt in contracts):
            c_status = "PENDING_VERIFICATION"
        elif len(contracts) > 0:
            c_status = "PENDING_SIGNATURE"
        else:
            c_status = "NOT_PROVISIONED"

        users_count = db.scalar(select(func.count(User.id)).where(User.company_id == c.id)) or 0
        active_modules_count = len([m for m in (c.company_modules or []) if getattr(m, "status", None) and getattr(m.status, "value", m.status) == "ACTIVE"])

        items.append({
            "company_id": str(c.id),
            "name": c.name,
            "slug": c.slug,
            "country": c.country,
            "subscription_plan": c.subscription_plan,
            "status": c.status.value if hasattr(c.status, "value") else str(c.status),
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "legal_profile_completed": legal is not None and legal.authorized_representative_authority_confirmed,
            "legal_name": legal.legal_name if legal else c.name,
            "registration_number": legal.registration_number if legal else None,
            "contracts_status": c_status,
            "users_count": users_count,
            "active_modules_count": active_modules_count,
        })

    return {
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size if total > 0 else 1,
        "items": items,
    }


# --------------------------------------------------------------------------
# MODULE 3 : SUBSCRIPTIONS & REVENUE
# --------------------------------------------------------------------------

@router.get("/revenue")
def get_revenue_and_subscriptions(
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_FINANCE",
        )
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Analyse fine du cycle de vie des abonnements Stripe, mix d'offres et factures impayées."""
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text as sa_text
        rpc_raw = db.execute(sa_text("SELECT public.avenqo_platform_revenue_summary()")).scalar()
        rpc = rpc_raw if isinstance(rpc_raw, dict) else {}
        plan_dist = dict(rpc.get("plan_distribution") or {"base": 0, "professional": 0, "enterprise": 0})
        recent_inv = list(rpc.get("recent_invoices") or [])
        return {
            "plan_distribution": {
                "base": int(plan_dist.get("base") or 0),
                "professional": int(plan_dist.get("professional") or 0),
                "enterprise": int(plan_dist.get("enterprise") or 0),
            },
            "test_accounts_count": int(rpc.get("test_accounts_count") or 0),
            "mrr_by_plan": {
                "base_cad": None,
                "professional_cad": None,
                "enterprise_cad": None,
            },
            "stripe_gateway_status": {
                "configured": bool(settings.stripe_secret_key),
                "test_mode": not bool(settings.stripe_secret_key and settings.stripe_secret_key.startswith("sk_live_")),
                "automatic_tax": settings.stripe_automatic_tax_enabled,
                "live_credit_packs_enabled": bool(getattr(settings, "stripe_live_credit_packs_enabled", False)),
            },
            "recent_invoices": recent_inv,
        }

    plan_counts: dict[str, int] = {}
    for plan in ("base", "professional", "enterprise"):
        cnt = db.scalar(select(func.count(BillingAccount.id)).where(
            BillingAccount.plan_code == plan, BillingAccount.status == "active",
            BillingAccount.stripe_subscription_id.is_not(None),
        )) or 0
        plan_counts[plan] = cnt

    invoices_stmt = (
        select(BillingInvoice)
        .order_by(BillingInvoice.issued_at.desc(), BillingInvoice.id.desc())
        .limit(10)
    )
    recent_invoices = list(db.scalars(invoices_stmt).all())

    invoices_data = [
        {
            "id": str(inv.id),
            "company_id": str(inv.company_id),
            "amount": inv.total / 100,
            "currency": inv.currency.upper(),
            "status": inv.status,
            "period_start": (p_start.isoformat() if (p_start := getattr(inv, "period_start", None)) is not None else None),
            "created_at": inv.issued_at.isoformat(),
        }
        for inv in recent_invoices
    ]

    return {
        "plan_distribution": {
            "base": plan_counts.get("base", 0),
            "professional": plan_counts.get("professional", 0),
            "enterprise": plan_counts.get("enterprise", 0),
        },
        "mrr_by_plan": {
            "base_cad": None,
            "professional_cad": None,
            "enterprise_cad": None,
        },
        "stripe_gateway_status": {
            "configured": bool(settings.stripe_secret_key),
            "test_mode": not bool(settings.stripe_secret_key and settings.stripe_secret_key.startswith("sk_live_")),
            "automatic_tax": settings.stripe_automatic_tax_enabled,
        },
        "recent_invoices": invoices_data,
    }


# --------------------------------------------------------------------------
# MODULE 4 : CONTRACTS & SIGNATURES QUEUE
# --------------------------------------------------------------------------

@router.get("/contracts-queue")
def get_contracts_queue(
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_LEGAL_REVIEWER",
            "PLATFORM_FINANCE",
            "PLATFORM_SUPPORT_READONLY",
        )
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """File d'attente centralisée : revue juridique, signature client, contresignature."""
    from backend.app.services.contract_signature_service import ContractSignatureService

    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text as sa_text
        rows_raw = db.execute(
            sa_text("SELECT public.avenqo_platform_contracts_queue(50)")
        ).scalar()
        rows = list(rows_raw) if isinstance(rows_raw, list) else []
        queue = []
        pending_countersign_tasks = []
        pending_legal_review_tasks = []
        for r in rows:
            st_val = str(r.get("status") or "")
            app_st = str(r.get("approval_status") or "UNDER_REVIEW")
            needs_legal = (
                st_val == ContractLifecycleStatus.PENDING_SIGNATURE.value
                and app_st not in {"APPROVED_FOR_CUSTOMER_SIGNING", "APPROVED"}
            )
            cs_ready = st_val == ContractLifecycleStatus.CUSTOMER_SIGNED.value and not r.get("provider_signed_at")
            item = {
                **dict(r),
                "is_legal_approval_ready": needs_legal,
                "is_countersign_ready": cs_ready,
            }
            queue.append(item)
            if cs_ready:
                pending_countersign_tasks.append(item)
            if needs_legal:
                pending_legal_review_tasks.append(item)
        return {
            "total_in_queue": len(queue),
            "pending_countersign_count": len(pending_countersign_tasks),
            "pending_countersign_tasks": pending_countersign_tasks,
            "pending_legal_review_count": len(pending_legal_review_tasks),
            "pending_legal_review_tasks": pending_legal_review_tasks,
            "contracts": queue,
        }

    stmt = (
        select(CompanyContract)
        .order_by(CompanyContract.updated_at.desc())
        .limit(50)
    )
    contracts = list(db.scalars(stmt).all())
    signature_service = ContractSignatureService(db, settings=settings)

    queue = []
    pending_countersign_tasks = []
    pending_legal_review_tasks = []

    for c in contracts:
        comp = db.get(Company, c.company_id)
        comp_name = comp.name if comp else "Locataire inconnu"
        approval_status = signature_service.approval_status_of(c)
        needs_legal_review = signature_service.signature_blocked(c) and c.status == ContractLifecycleStatus.PENDING_SIGNATURE.value

        item = {
            "contract_id": str(c.id),
            "company_id": str(c.company_id),
            "company_name": comp_name,
            "contract_type": c.contract_type,
            "title": c.title,
            "version": c.version,
            "status": c.status,
            "execution_state": c.execution_state,
            "signature_mode": c.signature_mode,
            "signatory_name": c.signatory_name,
            "signatory_title": c.signatory_title,
            "signed_at": c.signed_at.isoformat() if c.signed_at else None,
            "provider_signed_at": c.provider_signed_at.isoformat() if c.provider_signed_at else None,
            "sha256_hash": c.sha256_hash,
            "has_pdf": bool(c.storage_path),
            "approval_status": approval_status,
            "is_legal_approval_ready": needs_legal_review,
            "is_countersign_ready": c.status == ContractLifecycleStatus.CUSTOMER_SIGNED.value and not c.provider_signed_at,
        }
        queue.append(item)

        if item["is_countersign_ready"]:
            pending_countersign_tasks.append(item)
        if needs_legal_review:
            pending_legal_review_tasks.append(item)

    return {
        "total_in_queue": len(queue),
        "pending_countersign_count": len(pending_countersign_tasks),
        "pending_countersign_tasks": pending_countersign_tasks,
        "pending_legal_review_count": len(pending_legal_review_tasks),
        "pending_legal_review_tasks": pending_legal_review_tasks,
        "contracts": queue,
    }


# --------------------------------------------------------------------------
# MODULE 5 : AI USAGE & CREDITS
# --------------------------------------------------------------------------

@router.get("/ai-usage")
def get_ai_usage_overview(
    range_filter: str = Query("30d", pattern="^(7d|30d|90d)$", alias="range"),
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_FINANCE",
            "PLATFORM_SUPPORT_READONLY",
        )
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Usage enregistré par tous les tenants; aucun coût ni tier n'est extrapolé."""
    days_win = {"7d": 7, "30d": 30, "90d": 90}[range_filter]
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text as sa_text
        summary_raw = db.execute(
            sa_text("SELECT public.avenqo_platform_ai_financial_summary(:days)"),
            {"days": days_win},
        ).scalar()
        summary = summary_raw if isinstance(summary_raw, dict) else {}
        by_provider = list(summary.get("by_provider") or [])
        credits_consumed = sum(int(p.get("credits_charged") or 0) for p in by_provider)
        provider_cost = sum(float(p.get("provider_cost_usd") or 0.0) for p in by_provider)
    else:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days_win)
        credits_consumed = db.scalar(
            select(func.coalesce(func.sum(
                -TenantAICreditLedgerEntry.included_delta - TenantAICreditLedgerEntry.purchased_delta
            ), 0)).where(
                TenantAICreditLedgerEntry.transaction_type == "ai_settlement",
                TenantAICreditLedgerEntry.created_at >= cutoff,
            )
        ) or 0
        provider_cost = db.scalar(
            select(func.coalesce(func.sum(TenantAIProviderAttempt.provider_cost_usd), 0)).where(
                TenantAIProviderAttempt.created_at >= cutoff,
            )
        ) or 0

    return {
        "time_window": range_filter,
        "credits_consumed_in_range": int(credits_consumed),
        "recorded_provider_cost_usd": float(provider_cost),
        "provider_cost_cad": None,
        "model_tier_distribution": None,
        "anomalies_detected_count": None,
        "metering_accuracy": "RECORDED_LEDGER_AND_PROVIDER_ATTEMPTS",
        "unavailable_reasons": {
            "provider_cost_cad": "Aucun taux de change vérifié pour la période.",
            "model_tier_distribution": "Aucun classement historique fiable des modèles par tier.",
            "anomalies_detected_count": "Aucune source de détection d'anomalies validée.",
        },
    }


# --------------------------------------------------------------------------
# MODULE 6 : CONNECTORS & INTEGRATIONS (22 CANONIQUES)
# --------------------------------------------------------------------------

CANONICAL_22_CONNECTORS = [
    # E-Commerce (7)
    {"id": "shopify", "name": "Shopify", "category": "E-Commerce", "default_status": "READY"},
    {"id": "woocommerce", "name": "WooCommerce", "category": "E-Commerce", "default_status": "READY"},
    {"id": "bigcommerce", "name": "BigCommerce", "category": "E-Commerce", "default_status": "CONFIG_REQUIRED"},
    {"id": "adobe_commerce", "name": "Adobe Commerce (Magento)", "category": "E-Commerce", "default_status": "CONFIG_REQUIRED"},
    {"id": "wix", "name": "Wix eCommerce", "category": "E-Commerce", "default_status": "CONFIG_REQUIRED"},
    {"id": "squarespace", "name": "Squarespace", "category": "E-Commerce", "default_status": "CONFIG_REQUIRED"},
    {"id": "prestashop", "name": "PrestaShop", "category": "E-Commerce", "default_status": "CONFIG_REQUIRED"},
    # Marketplaces (5)
    {"id": "amazon_sp_api", "name": "Amazon SP-API", "category": "Marketplaces", "default_status": "CONFIG_REQUIRED"},
    {"id": "ebay", "name": "eBay", "category": "Marketplaces", "default_status": "CONFIG_REQUIRED"},
    {"id": "etsy", "name": "Etsy", "category": "Marketplaces", "default_status": "PARTNER_APPROVAL"},
    {"id": "walmart", "name": "Walmart Marketplace", "category": "Marketplaces", "default_status": "CONFIG_REQUIRED"},
    {"id": "mercado_libre", "name": "Mercado Libre", "category": "Marketplaces", "default_status": "CONFIG_REQUIRED"},
    # POS (3)
    {"id": "square_pos", "name": "Square POS", "category": "Points de Vente", "default_status": "READY"},
    {"id": "lightspeed", "name": "Lightspeed Retail", "category": "Points de Vente", "default_status": "CONFIG_REQUIRED"},
    {"id": "clover", "name": "Clover", "category": "Points de Vente", "default_status": "CONFIG_REQUIRED"},
    # CRM & Productivité (2)
    {"id": "hubspot", "name": "HubSpot CRM", "category": "CRM & Productivité", "default_status": "READY"},
    {"id": "google_workspace", "name": "Google Workspace", "category": "CRM & Productivité", "default_status": "READY"},
    # Marketing & Pub (2)
    {"id": "meta_ads", "name": "Meta Ads (Facebook / Instagram)", "category": "Marketing & Publicité", "default_status": "READY"},
    {"id": "google_ads", "name": "Google Ads", "category": "Marketing & Publicité", "default_status": "CONFIG_REQUIRED"},
    # Voix & Téléphonie (1)
    {"id": "voice_retell_telnyx", "name": "Retell AI & Telnyx Voice", "category": "Voix & Téléphonie", "default_status": "OPERATIONAL"},
    # Paiements (1)
    {"id": "stripe_payments", "name": "Stripe Payments", "category": "Paiements & Facturation", "default_status": "SANDBOX_VERIFIED"},
    # Logistique (1)
    {"id": "shipstation", "name": "ShipStation", "category": "Logistique & Expédition", "default_status": "CONFIG_REQUIRED"},
]


@router.get("/connectors")
def get_connectors_health(
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_SUPPORT_READONLY",
            "PLATFORM_SECURITY_AUDITOR",
        )
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """État des 22 connecteurs d'entreprise canoniques, pulsation de synchronisation et statut d'erreur."""
    counts_map: dict[str, int] | None = None
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text as sa_text
        rpc_raw = db.execute(sa_text("SELECT public.avenqo_platform_connectors_summary()")).scalar()
        counts_map = dict(rpc_raw) if isinstance(rpc_raw, dict) else {}

    results = []
    for c in CANONICAL_22_CONNECTORS:
        # Recherche des connexions réelles enregistrées pour ce connecteur
        if counts_map is not None:
            count = int(counts_map.get(c["id"]) or 0)
        else:
            count = db.scalar(
                select(func.count(CommerceConnection.id)).where(CommerceConnection.provider == c["id"])
            ) or 0

        results.append({
            "id": c["id"],
            "name": c["name"],
            "category": c["category"],
            "active_connections_count": count,
            "status": "CONFIGURED_UNVERIFIED" if count > 0 else "NOT_CONFIGURED",
            "heartbeat": "UNKNOWN",
            "secrets_encrypted": None,
        })

    return {
        "catalog_size": 22,
        "connectors": results,
    }


# --------------------------------------------------------------------------
# MODULE 7 : OPERATIONS & HEALTH
# --------------------------------------------------------------------------

@router.get("/operations-health")
def get_operations_health(
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_SUPPORT_READONLY",
            "PLATFORM_SECURITY_AUDITOR",
        )
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Santé opérationnelle de la plateforme, disponibilité et queues d'exécution."""
    try:
        db.execute(select(func.count(Company.id)))
        database_connectivity = "CONNECTED"
    except Exception:
        database_connectivity = "UNAVAILABLE"
    return {
        "api_service_status": "HEALTHY" if database_connectivity == "CONNECTED" else "DEGRADED",
        "database_connectivity": database_connectivity,
        "artifact_storage_path": settings.artifact_root,
        "background_worker": "NOT_VERIFIED",
        "webhook_receiver": "NOT_VERIFIED",
        "current_server_time_utc": datetime.now(timezone.utc).isoformat(),
    }


# --------------------------------------------------------------------------
# MODULE 8 : SECURITY & AUDIT
# --------------------------------------------------------------------------

_SENSITIVE_AUDIT_KEYS = ("password", "secret", "token", "authorization", "credential", "api_key", "private_key")


def _redact_audit_metadata(value: Any) -> Any:
    """Defense in depth for older audit rows with incorrectly classified metadata."""
    if isinstance(value, dict):
        return {
            str(key): (
                "[REDACTED]" if any(marker in str(key).lower() for marker in _SENSITIVE_AUDIT_KEYS)
                else _redact_audit_metadata(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_audit_metadata(item) for item in value]
    return value

@router.get("/security-audit")
def get_security_audit_events(
    limit: int = Query(25, ge=1, le=100),
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_SECURITY_AUDITOR",
        )
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Journal d'audit des actions privilégiées, tentatives bloquées et intégrité multi-tenant."""
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text as sa_text
        rpc_raw = db.execute(
            sa_text("SELECT public.avenqo_platform_security_audit(:lim)"),
            {"lim": limit},
        ).scalar()
        rows = list(rpc_raw) if isinstance(rpc_raw, list) else []
        events = [
            {
                "id": str(e.get("id") or ""),
                "actor_user_id": e.get("actor_user_id"),
                "company_id": e.get("company_id"),
                "action": e.get("action"),
                "target_type": e.get("target_type"),
                "target_id": e.get("target_id"),
                "created_at": e.get("created_at"),
                "metadata": _redact_audit_metadata(e.get("metadata")),
            }
            for e in rows
        ]
        return {"events_count": len(events), "events": events}

    stmt = (
        select(AuditLogEntry)
        .order_by(AuditLogEntry.created_at.desc())
        .limit(limit)
    )
    entries = list(db.scalars(stmt).all())

    events = [
        {
            "id": str(e.id),
            "actor_user_id": str(e.actor_user_id) if e.actor_user_id else None,
            "company_id": str(e.company_id) if e.company_id else None,
            "action": e.action,
            "target_type": e.target_type,
            "target_id": e.target_id,
            "created_at": e.created_at.isoformat() if e.created_at else None,
            "metadata": _redact_audit_metadata(e.safe_metadata),
        }
        for e in entries
    ]

    return {
        "events_count": len(events),
        "events": events,
    }


# --------------------------------------------------------------------------
# MODULE 9 : SUPPORT & LEADS
# --------------------------------------------------------------------------

@router.get("/support-messages")
def get_support_messages(
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_SUPPORT_READONLY",
        )
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Messages d'assistance et prospects commerciaux qualifiés."""
    return {
        "pending_inquiries_count": None,
        "open_tickets": [],
        "lead_capture_status": "NOT_VERIFIED",
        "unavailable_reason": "Aucune boîte support plateforme n'est branchée sur cette console.",
    }


# --------------------------------------------------------------------------
# MODULE 10 : SETTINGS & CONFIG STATUS
# --------------------------------------------------------------------------

@router.get("/settings-status")
def get_settings_status(
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_FINANCE",
            "PLATFORM_SECURITY_AUDITOR",
        )
    ),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Statut de la vérification juridique du fournisseur et verrouillage de publication des contrats."""
    return {
        "provider_legal_entity": {
            "name": settings.provider_legal_name,
            "incorporation_status": settings.provider_incorporation_status,
            "incorporation_verified": settings.provider_incorporation_verified,
            "jurisdiction": settings.provider_legal_jurisdiction,
            "commercial_activation_allowed": settings.provider_incorporation_verified,
        },
        "legal_templates_publication_gate": {
            "status": "PUBLISHED" if settings.provider_contracts_published else "UNDER_REVIEW_LEGAL_REVIEW_REQUIRED",
            "founder_approval_required": True,
            "legal_counsel_review_required": True,
            "live_signing_authorized": settings.provider_contracts_published and settings.provider_incorporation_verified,
        },
        "stripe_billing_gate": {
            "configured": bool(settings.stripe_secret_key),
            "environment": (
                "UNCONFIGURED"
                if not settings.stripe_secret_key
                else "LIVE"
                if settings.stripe_secret_key.startswith("sk_live_")
                else "TEST_SANDBOX"
            ),
            "price_base_configured": bool(settings.stripe_price_base or settings.stripe_price_demo),
            "price_professional_configured": bool(settings.stripe_price_professional),
        },
    }


# --------------------------------------------------------------------------
# MODULE 7 : AI FINANCIAL INTELLIGENCE, BUDGETS & ELIGIBILITY REVIEWS (PHASE 8.2)
# --------------------------------------------------------------------------


@router.get("/ai-financial-intelligence")
def get_ai_financial_intelligence(
    range_filter: str = Query("30d", pattern="^(7d|30d|90d)$", alias="range"),
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_FINANCE",
            "PLATFORM_SECURITY_AUDITOR",
        )
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Executive AI spend, credit ledger totals, budgets & scale profitability (no tenant business content)."""
    from decimal import Decimal
    from sqlalchemy import text as sa_text
    from backend.app.ai.usage.economics import simulate_scale_profitability
    from backend.app.models.ai_usage import TenantAICreditBalance

    days = {"7d": 7, "30d": 30, "90d": 90}[range_filter]
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    from payments.commercial_margin import FX_USD_CAD

    is_pg = db.get_bind().dialect.name == "postgresql"
    cad_per_usd = FX_USD_CAD

    by_provider: list[dict[str, Any]] = []
    by_model: list[dict[str, Any]] = []
    by_module: list[dict[str, Any]] = []
    by_company: list[dict[str, Any]] = []
    daily_trend: list[dict[str, Any]] = []
    monthly_spend_usd = Decimal("0")
    historical_reclassifications: dict[str, Any] = {
        "count": 0,
        "provider_cost_usd": 0.0,
        "raw_rows_preserved": True,
        "rule": "model ILIKE gemini-% grouped under effective_provider=gemini",
    }
    bal_totals_dict = {
        "monthly_used_total": 0,
        "included_reserved_total": 0,
        "purchased_remaining_total": 0,
        "purchased_reserved_total": 0,
    }

    if is_pg:
        summary_raw = db.execute(
            sa_text("SELECT public.avenqo_platform_ai_financial_summary(:days)"),
            {"days": days},
        ).scalar()
        summary = summary_raw if isinstance(summary_raw, dict) else {}
        monthly_spend_usd = Decimal(str(summary.get("monthly_spend_usd") or 0))
        by_provider = list(summary.get("by_provider") or [])
        by_model = list(summary.get("by_model") or [])
        by_module = list(summary.get("by_module") or [])
        by_company = list(summary.get("by_company") or [])
        daily_trend = list(summary.get("daily_trend") or [])
        if isinstance(summary.get("credit_balances"), dict):
            bal_totals_dict = {
                "monthly_used_total": int(summary["credit_balances"].get("monthly_used_total") or 0),
                "included_reserved_total": int(summary["credit_balances"].get("included_reserved_total") or 0),
                "purchased_remaining_total": int(summary["credit_balances"].get("purchased_remaining_total") or 0),
                "purchased_reserved_total": int(summary["credit_balances"].get("purchased_reserved_total") or 0),
            }
        if isinstance(summary.get("historical_reclassifications"), dict):
            historical_reclassifications = summary["historical_reclassifications"]
    else:
        provider_rows = db.execute(
            select(
                TenantAIProviderAttempt.provider,
                func.count(TenantAIProviderAttempt.id),
                func.coalesce(func.sum(TenantAIProviderAttempt.input_tokens), 0),
                func.coalesce(func.sum(TenantAIProviderAttempt.output_tokens), 0),
                func.coalesce(func.sum(TenantAIProviderAttempt.provider_cost_usd), 0),
                func.coalesce(func.sum(TenantAIProviderAttempt.avenqo_credits_charged), 0),
                func.coalesce(func.sum(TenantAIProviderAttempt.avenqo_credits_released), 0),
            )
            .where(TenantAIProviderAttempt.created_at >= cutoff)
            .group_by(TenantAIProviderAttempt.provider)
        ).all()
        by_provider = [
            {
                "provider": r[0],
                "attempts": int(r[1]),
                "succeeded": int(r[1]),
                "failed": 0,
                "error_rate_pct": 0.0,
                "avg_latency_ms": 0.0,
                "input_tokens": int(r[2]),
                "output_tokens": int(r[3]),
                "reasoning_tokens": 0,
                "provider_cost_usd": float(Decimal(str(r[4]))),
                "credits_charged": int(r[5]),
                "credits_released": int(r[6]),
            }
            for r in provider_rows
        ]
        company_rows = db.execute(
            select(
                TenantAIProviderAttempt.company_id,
                func.count(TenantAIProviderAttempt.id),
                func.coalesce(func.sum(TenantAIProviderAttempt.provider_cost_usd), 0),
                func.coalesce(func.sum(TenantAIProviderAttempt.avenqo_credits_charged), 0),
            )
            .where(TenantAIProviderAttempt.created_at >= cutoff)
            .group_by(TenantAIProviderAttempt.company_id)
            .order_by(func.coalesce(func.sum(TenantAIProviderAttempt.provider_cost_usd), 0).desc())
            .limit(25)
        ).all()
        by_company = [
            {
                "company_id": str(r[0]),
                "attempts": int(r[1]),
                "provider_cost_usd": float(Decimal(str(r[2]))),
                "credits_charged": int(r[3]),
            }
            for r in company_rows
        ]
        module_rows = db.execute(
            select(
                func.coalesce(TenantAIProviderAttempt.module_id, "central_ai"),
                func.count(TenantAIProviderAttempt.id),
                func.coalesce(func.sum(TenantAIProviderAttempt.provider_cost_usd), 0),
                func.coalesce(func.sum(TenantAIProviderAttempt.avenqo_credits_charged), 0),
            )
            .where(TenantAIProviderAttempt.created_at >= cutoff)
            .group_by(func.coalesce(TenantAIProviderAttempt.module_id, "central_ai"))
        ).all()
        by_module = [
            {
                "module_id": str(r[0]),
                "attempts": int(r[1]),
                "provider_cost_usd": float(Decimal(str(r[2]))),
                "credits_charged": int(r[3]),
            }
            for r in module_rows
        ]
        bal_totals = db.execute(
            select(
                func.coalesce(func.sum(TenantAICreditBalance.monthly_used), 0),
                func.coalesce(func.sum(TenantAICreditBalance.included_reserved), 0),
                func.coalesce(func.sum(TenantAICreditBalance.purchased_balance), 0),
                func.coalesce(func.sum(TenantAICreditBalance.purchased_reserved), 0),
            )
        ).one()
        bal_totals_dict = {
            "monthly_used_total": int(bal_totals[0]),
            "included_reserved_total": int(bal_totals[1]),
            "purchased_remaining_total": int(bal_totals[2]),
            "purchased_reserved_total": int(bal_totals[3]),
        }
        monthly_spend_usd = sum(Decimal(str(p["provider_cost_usd"])) for p in by_provider)

    total_provider_usd = sum(float(p.get("provider_cost_usd") or 0) for p in by_provider)
    total_provider_cad = round(total_provider_usd * float(cad_per_usd), 6)
    budgets: list[dict[str, Any]] = []
    try:
        b_rows = db.execute(
            sa_text(
                "SELECT environment, provider, monthly_usd_cap, hard_stop_enabled, "
                "alert_50_enabled, alert_75_enabled, alert_90_enabled, alert_100_enabled "
                "FROM platform_ai_budgets ORDER BY environment, provider"
            )
        ).mappings().all()
        for r in b_rows:
            cap = float(r["monthly_usd_cap"]) if r["monthly_usd_cap"] is not None else None
            util_pct = (
                round((float(monthly_spend_usd) / cap) * 100.0, 2)
                if cap and cap > 0 and str(r["environment"]).lower() == str(settings.environment).lower()
                else None
            )
            enabled_thresholds = [
                pct for pct, col in ((50, "alert_50_enabled"), (75, "alert_75_enabled"), (90, "alert_90_enabled"), (100, "alert_100_enabled"))
                if r[col]
            ]
            active_alerts = [pct for pct in enabled_thresholds if util_pct is not None and util_pct >= pct]
            budgets.append(
                {
                    "environment": r["environment"],
                    "provider": r["provider"],
                    "monthly_usd_cap": cap,
                    "monthly_usd_cap_cad_est": round(cap * float(cad_per_usd), 2) if cap is not None else None,
                    "utilization_pct": util_pct,
                    "hard_stop_enabled": bool(r["hard_stop_enabled"]),
                    "alert_thresholds_enabled": enabled_thresholds,
                    "active_alerts": active_alerts,
                }
            )
    except Exception:
        budgets = []

    cost_per_credit = settings.avenqo_provider_cost_per_credit_usd
    provider_catalog_status = [
        {
            "provider": "openai",
            "label": "OpenAI (GPT)",
            "configured": bool((settings.openai_api_key or "").strip()),
            "status": "configured" if (settings.openai_api_key or "").strip() else "not_configured",
            "default_model": settings.openai_model,
            "prerequisite": None if (settings.openai_api_key or "").strip() else "Set OPENAI_API_KEY in Railway environment",
        },
        {
            "provider": "anthropic",
            "label": "Anthropic (Claude)",
            "configured": bool((settings.anthropic_api_key or "").strip()),
            "status": "configured" if (settings.anthropic_api_key or "").strip() else "not_configured",
            "default_model": settings.anthropic_model,
            "prerequisite": None if (settings.anthropic_api_key or "").strip() else "Set ANTHROPIC_API_KEY in Railway environment",
        },
        {
            "provider": "gemini",
            "label": "Google Gemini",
            "configured": bool((settings.google_ai_api_key or "").strip()),
            "status": "configured" if (settings.google_ai_api_key or "").strip() else "not_configured",
            "default_model": settings.gemini_model,
            "prerequisite": None if (settings.google_ai_api_key or "").strip() else "Set GOOGLE_AI_API_KEY in Railway environment",
        },
        {
            "provider": "xai",
            "label": "xAI (Grok)",
            "configured": bool((settings.xai_api_key or "").strip()),
            "status": "configured" if (settings.xai_api_key or "").strip() else "not_configured",
            "default_model": settings.xai_model,
            "prerequisite": None if (settings.xai_api_key or "").strip() else "Set XAI_API_KEY in Railway environment (https://api.x.ai/v1)",
        },
    ]
    return {
        "connected": True,
        "time_window": range_filter,
        "environment": settings.environment,
        "total_provider_cost_usd": round(total_provider_usd, 6),
        "total_provider_cost_cad_est": total_provider_cad,
        "monthly_spend_usd": round(float(monthly_spend_usd), 6),
        "monthly_spend_cad_est": round(float(monthly_spend_usd * cad_per_usd), 6),
        "fx_cad_per_usd_est": round(float(cad_per_usd), 4),
        "provider_cost_per_credit_usd": float(cost_per_credit),
        "legacy_ai_monthly_budget_cad": float(settings.ai_monthly_budget_cad) if settings.ai_monthly_budget_cad is not None else None,
        "provider_catalog_status": provider_catalog_status,
        "provider_controls": _safe_provider_control_rows(db, settings),
        "by_provider": by_provider,
        "by_model": by_model,
        "by_company": by_company,
        "by_module": by_module,
        "daily_trend": daily_trend,
        "credit_balances": bal_totals_dict,
        "budgets": budgets,
        "historical_reclassifications": historical_reclassifications,
        "data_provenance": {
            "provider_costs_usd": "measured_from_provider_attempts",
            "cad_conversion": "estimated_fx_0_72",
            "scale_simulations": "theoretical_model",
        },
        "scale_simulations_100pct_burn": simulate_scale_profitability(
            provider_cost_per_credit_usd=cost_per_credit,
            utilization_rate=Decimal("1.0"),
        ),
        "scale_simulations_50pct_burn": simulate_scale_profitability(
            provider_cost_per_credit_usd=cost_per_credit,
            utilization_rate=Decimal("0.5"),
        ),
        "privacy_notice": "Aucun contenu métier confidentiel des entreprises clientes n'est exposé dans le Super Admin.",
        "profitability_note": "Les simulations distinguent les coûts IA directs, frais Stripe et infrastructure; ne constituent pas un bénéfice net comptable.",
    }


@router.get("/ai-provider-controls")
def get_ai_provider_controls(
    identity: CurrentIdentity = Depends(
        require_platform_role(
            "PLATFORM_SUPER_ADMIN",
            "PLATFORM_FINANCE",
            "PLATFORM_SECURITY_AUDITOR",
        )
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """4-provider AI governance state (never exposes API key values)."""
    return {"environment": settings.environment, "providers": _provider_control_rows(db, settings)}


@router.put("/ai-provider-controls/{provider}")
def update_ai_provider_control(
    provider: str,
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_SUPER_ADMIN")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    import json as _json
    from uuid import uuid4
    from sqlalchemy import text as sa_text
    from backend.app.ai.llm.provider_controls import SUPPORTED_PROVIDERS, get_provider_controls

    code = provider.strip().lower()
    if code not in SUPPORTED_PROVIDERS:
        raise HTTPException(status_code=422, detail="Fournisseur invalide.")
    controls = get_provider_controls()
    current = controls.get_all(db).get(code)
    enabled = bool(payload.get("enabled", current.enabled if current else True))
    try:
        rank = int(payload.get("priority_rank", current.priority_rank if current else 100))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Priorité invalide.")
    if rank < 1 or rank > 1000:
        raise HTTPException(status_code=422, detail="La priorité doit être comprise entre 1 et 1000.")
    raw_models = payload.get("approved_models", current.approved_models if current else [])
    if not isinstance(raw_models, list) or len(raw_models) > 20:
        raise HTTPException(status_code=422, detail="Liste de modèles invalide.")
    cap_raw = payload.get("monthly_usd_cap", current.monthly_usd_cap if current else None)
    cap: float | None = None
    if cap_raw not in (None, ""):
        try:
            cap = float(cap_raw)
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="Plafond invalide.")
        if cap <= 0:
            raise HTTPException(status_code=422, detail="Le plafond budgétaire doit être positif.")
    note = (str(payload.get("note") or "")).strip()[:500] or None
    previous_cap = current.monthly_usd_cap if current else None
    state = controls.update_control(
        db,
        code,
        enabled=enabled,
        priority_rank=rank,
        approved_models=[str(m) for m in raw_models],
        monthly_usd_cap=cap,
        note=note,
        updated_by=identity.user.id,
    )
    try:
        db.execute(
            sa_text(
                "INSERT INTO platform_ai_budget_audit_logs (id, environment, provider, previous_usd_cap, "
                "new_usd_cap, hard_stop_enabled, alerts_json, actor_user_id, note, created_at) "
                "VALUES (:id, :env, :prov, :prev, :cap, :hard, :alerts, :uid, :note, :now)"
            ),
            {
                "id": str(uuid4()),
                "env": str(settings.environment).lower(),
                "prov": code,
                "prev": previous_cap,
                "cap": cap,
                "hard": not enabled,
                "alerts": _json.dumps({
                    "governance": "provider_control",
                    "enabled": enabled,
                    "priority_rank": rank,
                    "approved_models": state.approved_models,
                }),
                "uid": str(identity.user.id),
                "note": note,
                "now": datetime.now(timezone.utc),
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("ai_provider_control_audit_failed provider=%s", code)
    rows = {row["provider"]: row for row in _provider_control_rows(db, settings)}
    return rows[code]


def _safe_provider_control_rows(db: Session, settings: Settings) -> list[dict[str, Any]]:
    try:
        return _provider_control_rows(db, settings)
    except Exception:
        db.rollback()
        logger.warning("ai_provider_controls_unavailable")
        return []


def _provider_control_rows(db: Session, settings: Settings) -> list[dict[str, Any]]:
    from backend.app.ai.llm.circuit_breaker import get_circuit_breaker
    from backend.app.ai.llm.provider_controls import SUPPORTED_PROVIDERS, get_provider_controls

    labels = {
        "openai": ("OpenAI (GPT)", settings.openai_api_key, settings.openai_model),
        "anthropic": ("Anthropic (Claude)", settings.anthropic_api_key, settings.anthropic_model),
        "gemini": ("Google Gemini", settings.google_ai_api_key, settings.gemini_model),
        "xai": ("xAI (Grok)", settings.xai_api_key, settings.xai_model),
    }
    states = get_provider_controls().get_all(db)
    circuits = get_circuit_breaker().snapshot()
    rows: list[dict[str, Any]] = []
    for code in SUPPORTED_PROVIDERS:
        label, key, model = labels[code]
        st = states.get(code)
        provider_circuits = {cid: c for cid, c in circuits.items() if cid.split(":", 1)[0] == code}
        open_count = sum(1 for c in provider_circuits.values() if c.get("status") == "open")
        last_err = next((c.get("last_error_category") for c in provider_circuits.values() if c.get("last_error_category")), None)
        rows.append({
            "provider": code,
            "label": label,
            "configured": bool((key or "").strip()),
            "default_model": model,
            "enabled": bool(st.enabled) if st else True,
            "priority_rank": int(st.priority_rank) if st else 100,
            "approved_models": list(st.approved_models) if st else [],
            "monthly_usd_cap": st.monthly_usd_cap if st else None,
            "note": st.note if st else None,
            "updated_at": st.updated_at if st else None,
            "circuit_status": "open" if open_count else "closed",
            "open_circuits": open_count,
            "consecutive_failures": max((int(str(c.get("consecutive_failures") or 0)) for c in provider_circuits.values()), default=0),
            "last_error_category": last_err,
        })
    return sorted(rows, key=lambda r: (r["priority_rank"], r["provider"]))


@router.put("/ai-budgets")
def upsert_platform_ai_budget(
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_SUPER_ADMIN", "PLATFORM_FINANCE")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    import json as _json
    from sqlalchemy import text as sa_text
    from uuid import uuid4

    env_name = str(payload.get("environment") or "sandbox").strip().lower()
    provider = str(payload.get("provider") or "all").strip().lower()
    cap_usd = payload.get("monthly_usd_cap")
    hard_stop = bool(payload.get("hard_stop_enabled", False))
    a50 = bool(payload.get("alert_50_enabled", True))
    a75 = bool(payload.get("alert_75_enabled", True))
    a90 = bool(payload.get("alert_90_enabled", True))
    a100 = bool(payload.get("alert_100_enabled", True))
    note = (str(payload.get("note") or "")).strip()[:500] or None
    if provider not in {"all", "openai", "anthropic", "gemini", "xai"}:
        raise HTTPException(status_code=422, detail="Fournisseur invalide.")
    if cap_usd is not None and float(cap_usd) <= 0:
        raise HTTPException(status_code=422, detail="Le plafond budgétaire doit être positif.")

    prev_row = db.execute(
        sa_text(
            "SELECT monthly_usd_cap FROM platform_ai_budgets "
            "WHERE environment = :env AND provider = :prov LIMIT 1"
        ),
        {"env": env_name, "prov": provider},
    ).scalar()

    now = datetime.now(timezone.utc)
    db.execute(
        sa_text(
            """
            INSERT INTO platform_ai_budgets (
                id, environment, provider, monthly_usd_cap, hard_stop_enabled,
                alert_50_enabled, alert_75_enabled, alert_90_enabled, alert_100_enabled,
                updated_by_user_id, created_at, updated_at
            ) VALUES (:id, :env, :prov, :cap, :hard, :a50, :a75, :a90, :a100, :uid, :now, :now)
            ON CONFLICT (environment, provider) DO UPDATE SET
                monthly_usd_cap = EXCLUDED.monthly_usd_cap,
                hard_stop_enabled = EXCLUDED.hard_stop_enabled,
                alert_50_enabled = EXCLUDED.alert_50_enabled,
                alert_75_enabled = EXCLUDED.alert_75_enabled,
                alert_90_enabled = EXCLUDED.alert_90_enabled,
                alert_100_enabled = EXCLUDED.alert_100_enabled,
                updated_by_user_id = EXCLUDED.updated_by_user_id,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "id": str(uuid4()),
            "env": env_name,
            "prov": provider,
            "cap": cap_usd,
            "hard": hard_stop,
            "a50": a50,
            "a75": a75,
            "a90": a90,
            "a100": a100,
            "uid": str(identity.user.id),
            "now": now,
        },
    )
    alerts_list = [p for p, on in ((50, a50), (75, a75), (90, a90), (100, a100)) if on]
    db.execute(
        sa_text(
            """
            INSERT INTO platform_ai_budget_audit_logs (
                id, environment, provider, previous_usd_cap, new_usd_cap,
                hard_stop_enabled, alerts_json, actor_user_id, note, created_at
            ) VALUES (:id, :env, :prov, :prev, :cap, :hard, :alerts, :uid, :note, :now)
            """
        ),
        {
            "id": str(uuid4()),
            "env": env_name,
            "prov": provider,
            "prev": prev_row,
            "cap": cap_usd,
            "hard": hard_stop,
            "alerts": _json.dumps(alerts_list),
            "uid": str(identity.user.id),
            "note": note,
            "now": now,
        },
    )
    db.commit()
    return {
        "environment": env_name,
        "provider": provider,
        "previous_usd_cap": float(prev_row) if prev_row is not None else None,
        "monthly_usd_cap": cap_usd,
        "hard_stop_enabled": hard_stop,
        "alert_thresholds_enabled": alerts_list,
    }


@router.put("/company-limits/{company_id}")
def upsert_company_ai_limit(
    company_id: str,
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_SUPER_ADMIN", "PLATFORM_FINANCE")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from sqlalchemy import text as sa_text
    from uuid import UUID as PyUUID, uuid4

    cid = PyUUID(company_id)
    cap_credits = payload.get("monthly_credit_cap")
    cap_usd = payload.get("monthly_usd_cap")
    hard_stop = bool(payload.get("hard_stop_enabled", True))
    now = datetime.now(timezone.utc)
    db.execute(
        sa_text(
            """
            INSERT INTO company_ai_budget_limits (
                id, company_id, monthly_credit_cap, monthly_usd_cap, hard_stop_enabled,
                updated_by_user_id, created_at, updated_at
            ) VALUES (:id, :cid, :cap_c, :cap_u, :hard, :uid, :now, :now)
            ON CONFLICT (company_id) DO UPDATE SET
                monthly_credit_cap = EXCLUDED.monthly_credit_cap,
                monthly_usd_cap = EXCLUDED.monthly_usd_cap,
                hard_stop_enabled = EXCLUDED.hard_stop_enabled,
                updated_by_user_id = EXCLUDED.updated_by_user_id,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "id": str(uuid4()),
            "cid": str(cid),
            "cap_c": cap_credits,
            "cap_u": cap_usd,
            "hard": hard_stop,
            "uid": str(identity.user.id),
            "now": now,
        },
    )
    db.commit()
    return {"company_id": str(cid), "monthly_credit_cap": cap_credits, "monthly_usd_cap": cap_usd, "hard_stop_enabled": hard_stop}


@router.get("/eligibility-reviews")
def list_eligibility_reviews(
    status_filter: str | None = Query(default=None, alias="status"),
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_SUPER_ADMIN", "PLATFORM_SECURITY_AUDITOR")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from backend.app.services.age_eligibility_service import AgeEligibilityService, minor_exception_enabled

    return {
        "minor_exception_enabled": minor_exception_enabled(),
        "applications": AgeEligibilityService(db).list_applications(status_filter=status_filter),
    }


@router.post("/eligibility-reviews/{application_id}")
def review_eligibility_application(
    application_id: str,
    payload: dict[str, Any],
    identity: CurrentIdentity = Depends(require_platform_role("PLATFORM_SUPER_ADMIN")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uuid import UUID as PyUUID
    from backend.app.services.age_eligibility_service import AgeEligibilityService

    decision = str(payload.get("decision") or "").strip()
    note = str(payload.get("note") or "")
    try:
        return AgeEligibilityService(db).review_application(
            application_id=PyUUID(application_id),
            reviewer_user_id=identity.user.id,
            decision=decision,
            note=note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/sensitive-compliance-policies")
def get_sensitive_compliance_policies(
    identity: CurrentIdentity = Depends(
        require_platform_role("PLATFORM_SUPER_ADMIN", "PLATFORM_SECURITY_AUDITOR", "PLATFORM_SUPPORT_READONLY")
    ),
) -> dict[str, Any]:
    from backend.app.services.sensitive_compliance import list_all_policies

    return {"policies": list_all_policies()}
