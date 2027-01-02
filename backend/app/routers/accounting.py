"""Routes API pour le module Accounting AI (Phase 14 & Phases D/E Unification).

Fournit les écritures comptables confirmées, la synthèse unifiée multi-modules,
la classification automatique sensible au rôle de l'entreprise, la gouvernance des propositions
(`to_verify`), la révision manuelle auditée, la détection de doublons, la réconciliation
inter-modules et l'isolation stricte RBAC / multi-tenant.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from backend.app.core.cache import tenant_cache
from backend.app.database import get_db
from backend.app.dependencies.auth import CurrentIdentity, get_current_identity, get_tenant_context
from backend.app.models.accounting import AccountingInvoice, AccountingTransaction
from backend.app.routers.finance_journal import router as finance_journal_router
from backend.app.services.accounting_classification_service import (
    AccountingClassificationError,
    AccountingClassificationService,
    DuplicateConfirmationRequiredError,
)
from backend.app.services.accounting_intelligence_service import AccountingIntelligenceService
from backend.app.services.accounting_source_scope import (
    apply_dataset_scope,
    resolve_accounting_dataset_scope,
)
from backend.app.services.financial_integration_service import (
    FinancialIntegrationService,
    HRPayrollAccessDeniedError,
    PAYROLL_CATEGORIES,
    can_access_hr_payroll_summary,
)
from backend.app.services.module_entitlement_service import ModuleEntitlementService
from shared.ai_engine.contracts import TenantContext


def require_accounting_module(
    request: Request,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> None:
    from backend.app.core.permission_grants import effective_permissions

    held = set(effective_permissions(identity.user))
    writing = request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
    needed = "accounting:write" if writing else "accounting:read"
    if needed not in held:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission insuffisante")
    tenant = TenantContext(company_id=identity.user.company_id, user_id=identity.user.id)
    if not ModuleEntitlementService(db).can_use_module(tenant, "accounting"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "module_inactive", "module": "accounting"},
        )


router = APIRouter(
    prefix="/accounting",
    tags=["accounting"],
    dependencies=[Depends(require_accounting_module)],
)
router.include_router(finance_journal_router)


@router.get("/selected-documents")
def selected_document_invoices(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read invoice evidence in selected files; no implicit ledger posting."""
    from backend.app.services.selected_document_evidence import inspect_selected_documents
    return inspect_selected_documents(db, tenant)


# --- Pydantic Schemas ---


class CreateTransactionRequest(BaseModel):
    transaction_date: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    transaction_type: str = Field(description="revenue, expense, refund, credit_note, payment, transfer")
    entry_kind: str = Field(default="journal_entry")
    category: str = Field(description="sales, cogs, marketing, payroll, software, utilities, tax, other")
    description: str
    amount: float
    subtotal_amount: float | None = None
    currency: str = "CAD"
    status: str = "confirmed"
    is_confirmed: bool = True
    tax_amount: float = 0.0
    reference_id: str | None = None
    source_module: str = "manual"
    external_id: str | None = None
    idempotency_key: str | None = None
    extra_data: dict[str, Any] = Field(default_factory=dict)


class CreateInvoiceRequest(BaseModel):
    invoice_number: str
    invoice_type: str = Field(description="receivable (client) ou payable (fournisseur)")
    document_nature: str = "invoice"
    party_name: str
    issuer_name: str | None = None
    recipient_name: str | None = None
    issue_date: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    due_date: datetime
    subtotal_amount: float | None = None
    tax_amount: float = 0.0
    tax_breakdown: dict[str, Any] = Field(default_factory=dict)
    total_amount: float
    paid_amount: float = 0.0
    currency: str = "CAD"
    status: str = "unpaid"
    is_confirmed: bool = True
    notes: str | None = None
    line_items: list[dict[str, Any]] = Field(default_factory=list)


class ClassifyDocumentRequest(BaseModel):
    document_id: UUID | None = None
    dataset_id: UUID | None = None
    invoice_number: str | None = None
    document_type: str | None = Field(
        default=None,
        description="Indice optionnel: invoice, supplier_invoice, customer_invoice, receipt, credit_note, avoir, refund, transfer, quote",
    )
    issuer: str | None = None
    issuer_tax_id: str | None = None
    issuer_email: str | None = None
    recipient: str | None = None
    recipient_tax_id: str | None = None
    recipient_email: str | None = None
    party_name: str | None = None
    issue_date: str | datetime | None = None
    due_date: str | datetime | None = None
    subtotal_amount: float | str | None = None
    tax_amount: float | str | None = None
    gst_amount: float | str | None = None
    qst_amount: float | str | None = None
    hst_amount: float | str | None = None
    tax_breakdown: dict[str, Any] = Field(default_factory=dict)
    total_amount: float | str | None = None
    paid_amount: float | str | None = None
    currency: str | None = None
    category: str | None = None
    line_items: list[dict[str, Any]] = Field(default_factory=list)
    extracted_text: str | None = None
    filename: str | None = None
    file_sha256: str | None = None
    external_id: str | None = None
    idempotency_key: str | None = None
    source_module: str | None = None
    page_refs: list[Any] = Field(default_factory=list)
    cell_refs: list[Any] = Field(default_factory=list)
    apply_configured_tax_rules: bool = False
    notes: str | None = None


class ReviewInvoiceProposalRequest(BaseModel):
    action: str = Field(description="approve, correct_and_approve, correct, ou reject")
    reason: str | None = None
    confirm_duplicate: bool = False
    classification: str | None = None
    document_nature: str | None = None
    invoice_type: str | None = None
    direction: str | None = None
    category: str | None = None
    party_name: str | None = None
    subtotal_amount: float | str | None = None
    tax_amount: float | str | None = None
    total_amount: float | str | None = None
    currency: str | None = None
    notes: str | None = None


class ReviewTransactionProposalRequest(BaseModel):
    action: Literal["approve", "reject"]
    reason: str | None = None
    category: str | None = None
    description: str | None = None
    amount: float | None = Field(default=None, gt=0)


class ReclassifyTransactionRequest(BaseModel):
    payment_verified: bool | None = None
    receivable_verified: bool | None = None
    category: str | None = None
    economic_date: datetime | None = None
    reason: str = Field(min_length=3, max_length=500)


class RetailSyncRequest(BaseModel):
    confirm_verified_settlements: bool | None = None
    include_demo: bool = False


class UpdateAccountingPolicyRequest(BaseModel):
    auto_confirm_verified_connector_settlements: bool | None = None
    confidence_threshold: float | None = Field(default=None, ge=0.5, le=0.99)
    configured_tax_rules: dict[str, Any] | None = None
    company_aliases: list[str] | None = None


class CreateClassificationRuleRequest(BaseModel):
    counterparty_pattern: str
    forced_classification: str
    default_category: str = "other"
    match_field: str = "counterparty"
    notes: str | None = None


# --- Endpoints ---


@router.get("/overview")
def get_financial_overview(
    period: str = Query(default="all"),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Vue d'ensemble financière consolidée du tenant (données confirmées vs données importées vs propositions `to_verify`)."""
    from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine

    dataset_ids, _ = resolve_accounting_dataset_scope(db, tenant)
    dynamic = AccountingDynamicEngine(db).build_intelligence(
        tenant,
        actor_user=identity.user,
        period=period,
    )
    service = AccountingIntelligenceService(db)
    payload = service.get_financial_overview(tenant.company_id, dataset_ids=dataset_ids)
    payload["source_context"] = dynamic["source_context"]
    payload["currency"] = dynamic["currency"]
    payload["currency_confirmed"] = dynamic["currency_confirmed"]
    payload["currency_provenance"] = dynamic["currency_provenance"]
    payload["epistemological_tiers"] = dynamic["epistemological_tiers"]
    payload["visible_kpis"] = dynamic["visible_kpis"]
    payload["headline_kpis"] = dynamic.get("headline_kpis") or []
    payload["kpi_library"] = dynamic["kpi_library"]
    payload["ar_aging"] = dynamic["ar_aging"]
    payload["ap_aging"] = dynamic["ap_aging"]
    payload["payment_maturities"] = dynamic["payment_maturities"]
    payload["chart"] = dynamic["chart"]
    payload["preferences"] = dynamic["preferences"]
    payload["presets_available"] = dynamic["presets_available"]
    payload["ledger_status"] = dynamic["ledger_status"]
    payload["imported_summary_audit_warnings"] = (dynamic.get("ledger_status") or {}).get("imported_summary_audit_warnings") or []
    payload["incomplete_cogs_warning"] = bool((dynamic.get("ledger_status") or {}).get("incomplete_cogs_warning"))
    payload["growth_comparison_note_fr"] = (dynamic.get("ledger_status") or {}).get("growth_comparison_note_fr")
    payload["growth_comparison_note_en"] = (dynamic.get("ledger_status") or {}).get("growth_comparison_note_en")
    payload["pending_entries_count"] = int(
        ((dynamic.get("epistemological_tiers") or {}).get("accounting_proposals") or {}).get("total_pending_count")
        or 0
    )
    return payload


@router.get("/realtime-summary")
def get_accounting_realtime_summary(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Vue Comptabilité temps réel dédiée (0 donnée fictive, 0 crédit IA).

    Distingue explicitement les paiements reçus (approuvés par le terminal/PSP)
    des encaissements bancaires confirmés (settlement/réconciliation).
    """
    from sqlalchemy import func

    from backend.app.models.commercial_documents import CommercialSale, CommercialSalePayment
    from backend.app.services.tenant_rls import apply_tenant_rls

    apply_tenant_rls(db, tenant.company_id)
    now_utc = datetime.now(timezone.utc)
    start_of_day = datetime(now_utc.year, now_utc.month, now_utc.day, tzinfo=timezone.utc)

    sales_today = db.scalars(
        select(CommercialSale)
        .where(
            CommercialSale.company_id == tenant.company_id,
            CommercialSale.source_mode == "realtime",
            CommercialSale.occurred_at >= start_of_day,
        )
        .order_by(desc(CommercialSale.occurred_at))
        .limit(50)
    ).all()
    payments_today = db.scalars(
        select(CommercialSalePayment).where(
            CommercialSalePayment.company_id == tenant.company_id,
            CommercialSalePayment.paid_at >= start_of_day,
        )
    ).all()

    received_minor = sum(
        int(p.amount_minor)
        for p in payments_today
        if p.payment_status in {"approved", "received"} and int(p.amount_minor) > 0
    )
    bank_settled_minor = sum(
        int(p.amount_minor)
        for p in payments_today
        if p.payment_status == "bank_settled" and int(p.amount_minor) > 0
    )
    refunds_minor = sum(
        abs(int(p.amount_minor))
        for p in payments_today
        if p.payment_status == "refunded" or int(p.amount_minor) < 0
    )

    pending_tx_count = int(
        db.scalar(
            select(func.count(AccountingTransaction.id)).where(
                AccountingTransaction.company_id == tenant.company_id,
                AccountingTransaction.status.in_(["pending", "proposed"]),
            )
        )
        or 0
    )
    pending_inv_count = int(
        db.scalar(
            select(func.count(AccountingInvoice.id)).where(
                AccountingInvoice.company_id == tenant.company_id,
                or_(
                    AccountingInvoice.is_confirmed.is_(False),
                    AccountingInvoice.verification_status == "to_verify",
                ),
            )
        )
        or 0
    )
    recent_reconciled = db.scalars(
        select(AccountingTransaction)
        .where(
            AccountingTransaction.company_id == tenant.company_id,
            AccountingTransaction.accounting_status == "reconciled",
        )
        .order_by(desc(AccountingTransaction.transaction_date))
        .limit(10)
    ).all()

    currency = sales_today[0].currency if sales_today else (payments_today[0].currency if payments_today else "CAD")
    divisor = 1 if currency.upper() in {"JPY", "KRW", "VND", "CLP", "ISK"} else 100
    return {
        "as_of": now_utc.isoformat(),
        "currency": currency,
        "has_live_activity": bool(sales_today or payments_today),
        "invoices_today_count": len(sales_today),
        "payments_received_today": round(received_minor / divisor, 2),
        "bank_settled_today": round(bank_settled_minor / divisor, 2),
        "refunds_today": round(refunds_minor / divisor, 2),
        "pending_approvals_count": pending_tx_count + pending_inv_count,
        "recent_sales": [
            {
                "id": str(s.id),
                "invoice_number": s.invoice_number,
                "source_provider": s.source_provider,
                "channel": s.channel,
                "total": round(int(s.total_minor) / (1 if s.currency.upper() in {"JPY", "KRW", "VND", "CLP", "ISK"} else 100), 2),
                "currency": s.currency,
                "status": s.status,
                "occurred_at": s.occurred_at.isoformat() if s.occurred_at else None,
            }
            for s in sales_today[:20]
        ],
        "recent_reconciled": [
            {
                "id": str(tx.id),
                "description": tx.description,
                "amount": float(tx.amount),
                "currency": tx.currency,
                "date": tx.transaction_date.isoformat() if tx.transaction_date else None,
            }
            for tx in recent_reconciled
        ],
        "ai_credits_consumed": 0,
    }


@router.get("/intelligence")
def get_dynamic_accounting_intelligence(
    period: str = Query(default="all"),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Moteur d'intelligence comptable dynamique (5 niveaux épistémologiques & Dynamic KPI Visibility Engine)."""
    from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine

    return AccountingDynamicEngine(db).build_intelligence(
        tenant,
        actor_user=identity.user,
        period=period,
    )


@router.post("/proposals/from-selected-source", status_code=status.HTTP_201_CREATED)
def propose_journal_entries_from_selected_source(
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Génère des propositions d'écritures comptables synthétiques (`to_verify`) depuis la source sélectionnée sans comptabilisation automatique."""
    from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine

    result = AccountingDynamicEngine(db).generate_journal_proposals_from_selected_source(
        tenant,
        actor_user_id=identity.user.id,
    )
    tenant_cache.invalidate_tenant(tenant.company_id)
    return result


@router.get("/statements")
def get_financial_statements(
    scope: Literal["selected", "company"] = Query(default="selected"),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Grand livre, balance de vérification, état des résultats, bilan et dossier préparatoire de source."""
    from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine

    return AccountingDynamicEngine(db).build_financial_statements(
        tenant,
        actor_user=identity.user,
        scope=scope,
    )


@router.get("/export")
def export_accounting_package(
    export_format: Literal["pdf", "xlsx", "csv", "fec", "iif", "json"] = Query(default="pdf", alias="format"),
    period: str = Query(default="all"),
    locale: str = Query(default="fr"),
    scope: Literal["selected", "company"] = Query(default="selected"),
    audience: Literal["accountant", "client"] = Query(default="accountant"),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> Response:
    """Exporte le Dossier Comptable ou Document Client (PDF, Excel .xlsx, CSV, FEC, QuickBooks .iif ou JSON)."""
    from backend.app.services.accounting_export_service import AccountingExportService

    try:
        content, media_type, filename = AccountingExportService(db).generate_export(
            tenant,
            actor_user=identity.user,
            fmt=export_format,
            period=period,
            locale=locale,
            scope=scope,
            audience=audience,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/overview/unified")
def get_unified_financial_overview(
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Vue financière unifiée (Accounting + Retail + CRM + OCR + HR agrégé sous contrôle RBAC)."""
    dataset_ids, source_context = resolve_accounting_dataset_scope(db, tenant)
    intel = AccountingIntelligenceService(db)
    integration = FinancialIntegrationService(db)
    overview = intel.get_financial_overview(identity.company_id, dataset_ids=dataset_ids)
    unified = integration.get_unified_financial_context(identity.company_id, actor_user=identity.user)
    return {
        **overview,
        "unified_sources": unified,
        "source_context": source_context,
    }


@router.get("/expenses/monthly")
def get_monthly_expenses(
    year: int | None = Query(default=None),
    month: int | None = Query(default=None),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Dépenses mensuelles ventilées par catégorie et comparaison mois précédent."""
    dataset_ids, source_context = resolve_accounting_dataset_scope(db, tenant)
    can_payroll, _ = can_access_hr_payroll_summary(db, tenant.company_id, identity.user)
    service = AccountingIntelligenceService(db)
    payload = service.get_monthly_expenses(
        tenant.company_id,
        dataset_ids=dataset_ids,
        year=year,
        month=month,
        include_payroll=can_payroll,
    )
    payload["source_context"] = source_context
    return payload


@router.get("/margins")
def get_margins(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Marges brutes et opérationnelles calculées sur les données confirmées."""
    dataset_ids, source_context = resolve_accounting_dataset_scope(db, tenant)
    service = AccountingIntelligenceService(db)
    payload = service.get_profit_margin(tenant.company_id, dataset_ids=dataset_ids)
    payload["source_context"] = source_context
    return payload


@router.get("/invoices/unpaid")
def get_unpaid_invoices(
    invoice_type: str = Query(default="receivable", pattern="^(receivable|payable)$"),
    include_to_verify: bool = Query(default=False),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Factures impayées ou en retard avec montants et ancienneté."""
    dataset_ids, source_context = resolve_accounting_dataset_scope(db, tenant)
    service = AccountingIntelligenceService(db)
    payload = service.get_unpaid_invoices(
        tenant.company_id,
        dataset_ids=dataset_ids,
        invoice_type=invoice_type,
        include_to_verify=include_to_verify,
    )
    payload["source_context"] = source_context
    return payload


@router.get("/anomalies")
def get_expense_anomalies(
    threshold: float = Query(default=2.0, ge=1.0),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Détection IA d'anomalies de dépenses et alertes de doublons."""
    dataset_ids, source_context = resolve_accounting_dataset_scope(db, tenant)
    can_payroll, _ = can_access_hr_payroll_summary(db, tenant.company_id, identity.user)
    service = AccountingIntelligenceService(db)
    payload = service.get_expense_anomalies(
        tenant.company_id,
        dataset_ids=dataset_ids,
        threshold_multiplier=threshold,
        include_payroll=can_payroll,
    )
    payload["source_context"] = source_context
    return payload


@router.get("/forecast/cashflow")
def get_cash_flow_forecast(
    horizon_days: int = Query(default=30, ge=7, le=180),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Documented cash movements; no asserted bank balance or predictive guarantee."""
    dataset_ids, source_context = resolve_accounting_dataset_scope(db, tenant)
    can_payroll, _ = can_access_hr_payroll_summary(db, tenant.company_id, identity.user)
    service = AccountingIntelligenceService(db)
    payload = service.get_cash_flow_forecast(
        tenant.company_id, dataset_ids=dataset_ids, horizon_days=horizon_days, include_payroll=can_payroll
    )
    payload["source_context"] = source_context
    return payload


@router.get("/reconciliation")
def get_reconciliation(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Réconciliation inter-modules entre commandes e-commerce, paiements, factures et remboursements."""
    return FinancialIntegrationService(db).reconcile_ecommerce_and_accounting(tenant.company_id)


@router.get("/payroll-summary")
def get_payroll_summary(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Masse salariale agrégée RH (strictement réservée aux rôles exécutifs/direction avec module HR actif)."""
    try:
        return FinancialIntegrationService(db).get_hr_payroll_summary(
            identity.company_id,
            actor_user=identity.user,
            strict_raise=True,
        )
    except HRPayrollAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get("/transactions")
def list_transactions(
    transaction_type: str | None = Query(default=None),
    entry_kind: str | None = Query(default=None),
    category: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    scope: Literal["selected", "company"] = Query(default="selected"),
    limit: int = Query(default=50, le=200),
    tenant: TenantContext = Depends(get_tenant_context),
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Liste des écritures et transactions financières du tenant (strictement isolée à la source active par défaut)."""
    can_payroll, payroll_reason = can_access_hr_payroll_summary(db, tenant.company_id, identity.user)
    if category and category.strip().lower() in PAYROLL_CATEGORIES and not can_payroll:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Accès refusé aux coûts salariaux RH ({payroll_reason}). "
                "Nécessite le module HR AI actif et un rôle exécutif/direction autorisé."
            ),
        )
    dataset_ids, _source_context = resolve_accounting_dataset_scope(db, tenant)
    if scope == "company" or dataset_ids is None:
        stmt = select(AccountingTransaction).where(AccountingTransaction.company_id == tenant.company_id)
    else:
        stmt = select(AccountingTransaction).where(
            AccountingTransaction.company_id == tenant.company_id,
            apply_dataset_scope(AccountingTransaction, dataset_ids),
        )
    if transaction_type:
        stmt = stmt.where(AccountingTransaction.transaction_type == transaction_type)
    if entry_kind:
        stmt = stmt.where(AccountingTransaction.entry_kind == entry_kind)
    if category:
        stmt = stmt.where(AccountingTransaction.category == category)
    if verification_status:
        stmt = stmt.where(AccountingTransaction.verification_status == verification_status)
    stmt = stmt.order_by(desc(AccountingTransaction.transaction_date)).limit(limit)

    txs = list(db.scalars(stmt).all())
    if not can_payroll:
        txs = [t for t in txs if (t.category or "").strip().lower() not in PAYROLL_CATEGORIES]
    return [
        {
            "id": str(t.id),
            "date": t.transaction_date.isoformat(),
            "transaction_date": t.transaction_date.isoformat(),
            "transaction_type": t.transaction_type,
            "entry_kind": t.entry_kind,
            "category": t.category,
            "description": t.description,
            "amount": t.amount,
            "subtotal_amount": t.subtotal_amount,
            "currency": t.currency,
            "status": t.status,
            "is_confirmed": t.is_confirmed,
            "verification_status": t.verification_status,
            "accounting_status": t.accounting_status,
            "tax_amount": t.tax_amount,
            "reference_id": t.reference_id,
            "source_module": t.source_module,
            "external_id": t.external_id,
            "dataset_id": str(t.dataset_id) if t.dataset_id else None,
            "invoice_id": str(t.invoice_id) if t.invoice_id else None,
            "extra_data": t.extra_data,
        }
        for t in txs
    ]


@router.post("/transactions", status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: CreateTransactionRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Crée une nouvelle écriture comptable pour le tenant."""
    tx = AccountingTransaction(
        company_id=tenant.company_id,
        transaction_date=payload.transaction_date,
        transaction_type=payload.transaction_type,
        entry_kind=payload.entry_kind,
        category=payload.category,
        description=payload.description,
        amount=payload.amount,
        subtotal_amount=payload.subtotal_amount,
        currency=payload.currency,
        status=payload.status,
        is_confirmed=payload.is_confirmed,
        verification_status="confirmed" if payload.is_confirmed else "to_verify",
        accounting_status="posted" if payload.is_confirmed else "proposed",
        tax_amount=payload.tax_amount,
        reference_id=payload.reference_id,
        source_module=payload.source_module,
        external_id=payload.external_id,
        idempotency_key=payload.idempotency_key,
        extra_data=payload.extra_data,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    tenant_cache.invalidate_tenant(tenant.company_id)
    return {
        "id": str(tx.id),
        "description": tx.description,
        "amount": tx.amount,
        "type": tx.transaction_type,
        "entry_kind": tx.entry_kind,
        "is_confirmed": tx.is_confirmed,
    }


@router.post("/transactions/{transaction_id}/review")
def review_transaction_proposal(
    transaction_id: UUID,
    payload: ReviewTransactionProposalRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Approuve (poste au Grand Livre) ou rejette une écriture comptable proposée avec piste d'audit."""
    tx = db.scalar(
        select(AccountingTransaction).where(
            AccountingTransaction.id == transaction_id,
            AccountingTransaction.company_id == identity.company_id,
        )
    )
    if tx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Écriture comptable introuvable pour cette entreprise.",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    if payload.action == "approve":
        if payload.category and payload.category.strip():
            tx.category = payload.category.strip()
        if payload.description and payload.description.strip():
            tx.description = payload.description.strip()
        if payload.amount is not None:
            tx.amount = float(payload.amount)
        tx.is_confirmed = True
        tx.status = "confirmed"
        tx.verification_status = "confirmed"
        tx.accounting_status = "posted"
    else:
        tx.is_confirmed = False
        tx.status = "rejected"
        tx.verification_status = "rejected"
        tx.accounting_status = "rejected"

    extra = dict(tx.extra_data or {})
    extra.update({
        "reviewed_by_user_id": str(identity.user_id),
        "reviewed_at": now_iso,
        "review_action": payload.action,
        "review_reason": payload.reason,
    })
    tx.extra_data = extra
    flag_modified(tx, "extra_data")
    db.commit()
    db.refresh(tx)
    tenant_cache.invalidate_tenant(identity.company_id)

    return {
        "id": str(tx.id),
        "status": tx.status,
        "is_confirmed": tx.is_confirmed,
        "verification_status": tx.verification_status,
        "accounting_status": tx.accounting_status,
        "amount": tx.amount,
        "category": tx.category,
        "description": tx.description,
        "currency": tx.currency,
    }


class AdjustTransactionRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)
    reverse_original: bool = Field(default=True, description="Crée une écriture de contre-passation réversible.")
    replacement_currency: str | None = Field(default=None, max_length=8)
    replacement_amount: float | None = Field(default=None, ge=0)


@router.post("/transactions/{transaction_id}/adjust")
def adjust_confirmed_transaction_endpoint(
    transaction_id: UUID,
    payload: AdjustTransactionRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create an audited, reversible adjustment/reversal entry (NEVER deletes or silently mutates confirmed entries)."""
    from datetime import datetime, timezone
    from backend.app.models.accounting import AccountingTransaction

    original = db.get(AccountingTransaction, transaction_id)
    if original is None or original.company_id != tenant.company_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Écriture introuvable pour cette entreprise.")

    now_iso = datetime.now(timezone.utc).isoformat()
    created_ids: list[str] = []
    if payload.reverse_original:
        rev_type = "expense" if original.transaction_type == "revenue" else "revenue"
        reversal = AccountingTransaction(
            company_id=tenant.company_id,
            transaction_date=datetime.now(timezone.utc),
            transaction_type=rev_type,
            entry_kind="journal_entry",
            category=original.category,
            description=f"Contre-passation auditée ({original.id}) — {payload.reason[:180]}",
            amount=float(original.amount or 0),
            currency=original.currency,
            status="confirmed",
            is_confirmed=True,
            source_module="manual_adjustment",
            reference_id=str(original.id),
            dataset_id=original.dataset_id,
            revision_history=[{
                "action": "reversal",
                "original_transaction_id": str(original.id),
                "actor_user_id": str(identity.user_id),
                "reason": payload.reason,
                "at": now_iso,
            }],
        )
        db.add(reversal)
        db.flush()
        created_ids.append(str(reversal.id))

    if payload.replacement_amount is not None:
        replacement = AccountingTransaction(
            company_id=tenant.company_id,
            transaction_date=original.transaction_date,
            transaction_type=original.transaction_type,
            entry_kind="journal_entry",
            category=original.category,
            description=f"Régularisation auditée ({original.id}) — {payload.reason[:180]}",
            amount=float(payload.replacement_amount),
            currency=(payload.replacement_currency or original.currency or "CAD").upper(),
            status="confirmed",
            is_confirmed=True,
            source_module="manual_adjustment",
            reference_id=str(original.id),
            dataset_id=original.dataset_id,
            revision_history=[{
                "action": "replacement",
                "original_transaction_id": str(original.id),
                "actor_user_id": str(identity.user_id),
                "reason": payload.reason,
                "at": now_iso,
            }],
        )
        db.add(replacement)
        db.flush()
        created_ids.append(str(replacement.id))

    history = list(original.revision_history or [])
    history.append({
        "action": "adjusted_with_reversing_entry",
        "adjustment_ids": created_ids,
        "actor_user_id": str(identity.user_id),
        "reason": payload.reason,
        "at": now_iso,
    })
    original.revision_history = history
    db.commit()
    tenant_cache.invalidate_tenant(tenant.company_id)
    return {
        "original_transaction_id": str(original.id),
        "created_adjustment_ids": created_ids,
        "reason": payload.reason,
        "original_preserved": True,
    }


@router.post("/transactions/{transaction_id}/reclassify")
def reclassify_confirmed_transaction_endpoint(
    transaction_id: UUID,
    payload: ReclassifyTransactionRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Audit-logged reclassification (payment proof, category, or real economic date) preserving history."""
    from backend.app.services.accounting_dynamic_engine import AccountingDynamicEngine

    try:
        res = AccountingDynamicEngine(db).reclassify_confirmed_transaction(
            tenant,
            transaction_id,
            actor_user_id=identity.user_id,
            target_payment_verified=payload.payment_verified,
            target_receivable_verified=payload.receivable_verified,
            new_category=payload.category,
            economic_date=payload.economic_date,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    tenant_cache.invalidate_tenant(tenant.company_id)
    return res


@router.get("/invoices")
def list_invoices(
    document_scope: bool = False,
    invoice_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    verification_status: str | None = Query(default=None),
    document_nature: str | None = Query(default=None),
    source_module: str | None = Query(default=None),
    duplicate_warning: bool | None = Query(default=None),
    scope: Literal["selected", "company"] = Query(default="selected"),
    limit: int = Query(default=50, le=200),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Liste des factures et propositions documentaires du tenant."""
    dataset_ids, _source_context = resolve_accounting_dataset_scope(db, tenant)
    if document_scope:
        inv_filter: Any = (AccountingInvoice.source_module == "ocr") & AccountingInvoice.document_id.is_not(None)
    elif scope == "company" or dataset_ids is None:
        inv_filter = AccountingInvoice.company_id == tenant.company_id
    else:
        inv_filter = apply_dataset_scope(AccountingInvoice, dataset_ids)
    stmt = select(AccountingInvoice).where(
        AccountingInvoice.company_id == tenant.company_id,
        inv_filter,
    )
    if invoice_type:
        stmt = stmt.where(AccountingInvoice.invoice_type == invoice_type)
    if status_filter:
        stmt = stmt.where(AccountingInvoice.status == status_filter)
    if verification_status:
        stmt = stmt.where(AccountingInvoice.verification_status == verification_status)
    if document_nature:
        stmt = stmt.where(AccountingInvoice.document_nature == document_nature)
    if source_module:
        stmt = stmt.where(AccountingInvoice.source_module == source_module)
    if duplicate_warning is not None:
        stmt = stmt.where(AccountingInvoice.duplicate_warning.is_(duplicate_warning))
    stmt = stmt.order_by(desc(AccountingInvoice.due_date)).limit(limit)

    invs = list(db.scalars(stmt).all())
    return [
        {
            "id": str(i.id),
            "invoice_number": i.invoice_number,
            "invoice_type": i.invoice_type,
            "document_nature": i.document_nature,
            "direction": i.direction,
            "company_role": i.company_role,
            "party_name": i.party_name,
            "issue_date": i.issue_date.isoformat(),
            "due_date": i.due_date.isoformat(),
            "subtotal_amount": i.subtotal_amount,
            "tax_amount": i.tax_amount,
            "total_amount": i.total_amount,
            "paid_amount": i.paid_amount,
            "remaining_amount": i.remaining_amount,
            "currency": i.currency,
            "status": i.status,
            "is_confirmed": i.is_confirmed,
            "verification_status": i.verification_status,
            "accounting_status": i.accounting_status,
            "confidence_score": i.confidence_score,
            "classification_rationale": i.classification_rationale,
            "source_module": i.source_module,
            "document_id": str(i.document_id) if i.document_id else None,
            "duplicate_warning": i.duplicate_warning,
            "notes": i.notes,
        }
        for i in invs
    ]


@router.get("/invoices/{invoice_id}")
def get_invoice_detail(
    invoice_id: UUID,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Détail complet d'une facture (provenance documentaire, lignes, taxes, écritures liées, historique d'audit)."""
    detail = AccountingIntelligenceService(db).get_invoice_detail_enriched(
        tenant.company_id,
        invoice_id=invoice_id,
    )
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Facture introuvable pour cette entreprise.",
        )
    return detail


@router.post("/invoices", status_code=status.HTTP_201_CREATED)
def create_invoice(
    payload: CreateInvoiceRequest,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Crée une nouvelle facture pour le tenant."""
    inv = AccountingInvoice(
        company_id=tenant.company_id,
        invoice_number=payload.invoice_number,
        invoice_type=payload.invoice_type,
        document_nature=payload.document_nature,
        party_name=payload.party_name,
        issuer_name=payload.issuer_name,
        recipient_name=payload.recipient_name,
        issue_date=payload.issue_date,
        due_date=payload.due_date,
        subtotal_amount=payload.subtotal_amount,
        tax_amount=payload.tax_amount,
        tax_breakdown=payload.tax_breakdown,
        total_amount=payload.total_amount,
        paid_amount=payload.paid_amount,
        currency=payload.currency,
        status=payload.status,
        is_confirmed=payload.is_confirmed,
        verification_status="confirmed" if payload.is_confirmed else "to_verify",
        accounting_status="posted" if payload.is_confirmed else "proposed",
        line_items=payload.line_items,
        notes=payload.notes,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    tenant_cache.invalidate_tenant(tenant.company_id)
    return {
        "id": str(inv.id),
        "invoice_number": inv.invoice_number,
        "total_amount": inv.total_amount,
        "remaining_amount": inv.remaining_amount,
        "status": inv.status,
    }


@router.post("/documents/classify", status_code=status.HTTP_201_CREATED)
def classify_and_propose_document(
    payload: ClassifyDocumentRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Classe automatiquement un document financier selon le rôle vérifié de l'entreprise et crée une proposition `to_verify`."""
    service = AccountingClassificationService(db)
    try:
        _, summary = service.import_document_proposal(
            identity.company_id,
            payload.model_dump(exclude_none=True),
            actor_user_id=identity.user_id,
            document_id=payload.document_id,
            dataset_id=payload.dataset_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AccountingClassificationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    tenant_cache.invalidate_tenant(identity.company_id)
    return summary


@router.post("/invoices/{invoice_id}/review")
def review_invoice_proposal(
    invoice_id: UUID,
    payload: ReviewInvoiceProposalRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Corrige manuellement la classification, approuve ou rejette une proposition avec audit complet."""
    service = AccountingClassificationService(db)
    overrides = payload.model_dump(
        exclude={"action", "reason", "confirm_duplicate"},
        exclude_none=True,
    )
    try:
        result = service.review_invoice_proposal(
            identity.company_id,
            invoice_id,
            actor_user_id=identity.user_id,
            action=payload.action,
            reason=payload.reason,
            overrides=overrides,
            confirm_duplicate=payload.confirm_duplicate,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateConfirmationRequiredError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except AccountingClassificationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    tenant_cache.invalidate_tenant(identity.company_id)
    return result


@router.post("/integrations/retail/sync")
def sync_retail_commerce(
    payload: RetailSyncRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Synchronisation idempotente Retail AI -> Accounting AI (commandes, paiements, taxes, COGS, frais, remboursements)."""
    result = FinancialIntegrationService(db).sync_retail_commerce_to_accounting(
        identity.company_id,
        actor_user_id=identity.user_id,
        confirm_verified_settlements=payload.confirm_verified_settlements,
        include_demo=payload.include_demo,
    )
    tenant_cache.invalidate_tenant(identity.company_id)
    return result


@router.post("/integrations/crm/sync")
def sync_crm_billables(
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Synchronisation idempotente des rendez-vous facturables complétés CRM -> propositions `to_verify`."""
    result = FinancialIntegrationService(db).sync_crm_billables_to_accounting(
        identity.company_id,
        actor_user=identity.user,
    )
    tenant_cache.invalidate_tenant(identity.company_id)
    return result


@router.get("/policy")
def get_accounting_policy(
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retourne la politique de gouvernance comptable du tenant."""
    policy = AccountingClassificationService(db).get_or_create_policy(tenant.company_id)
    db.commit()
    return {
        "company_id": str(policy.company_id),
        "auto_confirm_verified_connector_settlements": policy.auto_confirm_verified_connector_settlements,
        "confidence_threshold": policy.confidence_threshold,
        "configured_tax_rules": policy.configured_tax_rules or {},
        "company_aliases": policy.company_aliases or [],
    }


@router.put("/policy")
def update_accounting_policy(
    payload: UpdateAccountingPolicyRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Met à jour la politique de gouvernance comptable du tenant."""
    policy = AccountingClassificationService(db).update_policy(
        identity.company_id,
        actor_user_id=identity.user_id,
        auto_confirm_verified_connector_settlements=payload.auto_confirm_verified_connector_settlements,
        confidence_threshold=payload.confidence_threshold,
        configured_tax_rules=payload.configured_tax_rules,
        company_aliases=payload.company_aliases,
    )
    return {
        "company_id": str(policy.company_id),
        "auto_confirm_verified_connector_settlements": policy.auto_confirm_verified_connector_settlements,
        "confidence_threshold": policy.confidence_threshold,
        "configured_tax_rules": policy.configured_tax_rules or {},
        "company_aliases": policy.company_aliases or [],
    }


@router.post("/classification-rules", status_code=status.HTTP_201_CREATED)
def create_classification_rule(
    payload: CreateClassificationRuleRequest,
    identity: CurrentIdentity = Depends(get_current_identity),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Crée une règle déterministe de classification comptable propre au tenant."""
    try:
        rule = AccountingClassificationService(db).add_classification_rule(
            identity.company_id,
            counterparty_pattern=payload.counterparty_pattern,
            forced_classification=payload.forced_classification,
            default_category=payload.default_category,
            match_field=payload.match_field,
            notes=payload.notes,
            actor_user_id=identity.user_id,
        )
    except AccountingClassificationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {
        "id": str(rule.id),
        "counterparty_pattern": rule.counterparty_pattern,
        "forced_classification": rule.forced_classification,
        "default_category": rule.default_category,
        "match_field": rule.match_field,
    }
