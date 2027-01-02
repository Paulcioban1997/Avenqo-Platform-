"""AVENQO Dynamic & Intelligent Accounting Engine (Sections 4, 5, 6 + Dynamic KPI Visibility).

Connects Accounting strictly to the currently selected & authorized Data Hub sources,
analyzing tabular files (CSV/TSV/XLS/XLSX/JSON/Parquet), multi-sheet Excel workbooks,
OCR/PDF documents, commerce connectors, and confirmed/proposed ledger entries.

Enforces the 5-tier epistemological separation:
1. `imported_financials` (never auto-posted as confirmed accounting revenue!)
2. `detected_analysis` (semantic columns, source nature, currency provenance, product/dept margins)
3. `accounting_proposals` (`to_verify` / `proposed` entries awaiting human approval)
4. `confirmed_accounting` (`posted` ledger entries & approved AR/AP invoices)
5. `unavailable_indicators` (hidden from main KPI grid, explained in `kpi_library`)
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import logging
import re
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from backend.app.models import AuditLogEntry, Company, CompanyMembership, Dataset
from backend.app.models.accounting import (
    AccountingInvoice,
    AccountingTenantPolicy,
    AccountingTransaction,
)
from backend.app.services.accounting_intelligence_service import (
    AccountingIntelligenceService,
    _is_expense_reversal,
    _is_revenue_reversal,
)
from backend.app.services.tenant_rls import release_tenant_connection, supports_rls
from backend.app.services.statement_money import (
    StatementAmountError,
    linked_invoice_posting_matches,
    reporting_components,
)

REVENUE_POSTING_TYPES: frozenset[str] = frozenset({"revenue", "sale", "income"})
EXPENSE_POSTING_TYPES: frozenset[str] = frozenset({"expense", "purchase", "bill_payment"})
CASH_SOURCE_MODULES: frozenset[str] = frozenset({
    "bank", "banking", "plaid", "stripe", "payment", "settlement", "treasury",
})
CASH_ENTRY_KINDS: frozenset[str] = frozenset({
    "payment", "settlement", "bank_transfer", "cash_receipt", "cash_disbursement",
})
_IMPORTED_PROFIT_SOURCES: frozenset[str] = frozenset({
    "dataset_import", "ocr", "retail", "commerce", "connector", "shopify", "woocommerce", "csv", "excel",
})
_PROFIT_CATEGORIES: frozenset[str] = frozenset({"profit", "imported_profit", "commercial_profit"})
_COGS_CATEGORIES: frozenset[str] = frozenset({
    "cogs", "cost_of_goods_sold", "achats", "inventory_cost", "marchandises",
})
HEADLINE_KPI_KEYS: tuple[str, ...] = (
    "posted_revenue",
    "imported_profit",
    "net_profit",
    "cash_balance",
)


def _row_extra(row: Any) -> dict[str, Any]:
    extra = getattr(row, "extra_data", None)
    return extra if isinstance(extra, dict) else {}


def _tx_net_amount(tx: AccountingTransaction) -> Decimal:
    amt = abs(_dec(tx.amount))
    tax = max(Decimal("0"), _dec(tx.tax_amount))
    return max(Decimal("0"), amt - tax) if (tax > Decimal("0") and amt >= tax) else amt


def _amount_in_kpi_currency(
    amount: Decimal,
    row_currency: str | None,
    target_currency: str,
    extra: Mapping[str, Any],
) -> Decimal | None:
    """Keep a ledger amount only in the KPI currency, or via a conversion stored on the row."""
    target = (target_currency or "").strip().upper()
    source = (row_currency or "").strip().upper()
    if not target:
        return None
    if not source or source == target:
        return amount
    converted_currency = str(extra.get("converted_currency") or extra.get("reporting_currency") or "").strip().upper()
    if extra.get("converted_amount") is not None and converted_currency == target:
        return _dec(extra.get("converted_amount"))
    rate_currency = str(extra.get("exchange_rate_currency") or extra.get("target_currency") or "").strip().upper()
    if extra.get("exchange_rate") is not None and rate_currency == target:
        return (_dec(amount) * _dec(extra.get("exchange_rate"))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return None


def _is_imported_ledger_row(tx: AccountingTransaction) -> bool:
    source = (tx.source_module or "").strip().lower()
    extra = _row_extra(tx)
    return source in _IMPORTED_PROFIT_SOURCES or extra.get("origin") == "selected_dataset_proposal"


def _is_aggregated_dataset_summary(tx: AccountingTransaction) -> bool:
    """Detect aggregated summary rows generated from dataset imports (never single orders)."""
    source = (tx.source_module or "").strip().lower()
    extra = _row_extra(tx)
    desc_l = str(getattr(tx, "description", "") or "").strip().lower()
    if extra.get("origin") == "selected_dataset_proposal":
        return True
    if source == "dataset_import" and (
        "proposition globale" in desc_l
        or "proposition mensuelle" in desc_l
        or desc_l.startswith("proposition —")
    ):
        return True
    return False



def ledger_headline_kpis(
    *,
    confirmed_txs: list[AccountingTransaction],
    confirmed_invs: list[AccountingInvoice],
    currency: str,
    ledger_totals: Mapping[str, Any],
    has_cash_evidence: bool,
) -> dict[str, float | None]:
    """Revenue, imported profit, net accounting profit, and cash from ledger rows only.

    A metric with no qualifying rows is None. Amounts in another currency are included
    only when that row stores a conversion into the KPI currency.
    """

    def take(amount: Decimal, row: Any) -> Decimal | None:
        return _amount_in_kpi_currency(amount, getattr(row, "currency", None), currency, _row_extra(row))

    revenue_parts: list[Decimal] = []
    revenue_excluded = False
    expense_parts: list[Decimal] = []
    expense_excluded = False
    import_revenue: list[Decimal] = []
    import_cogs: list[Decimal] = []
    explicit_profit: list[Decimal] = []
    explicit_profit_seen = False
    cash_in: list[Decimal] = []
    cash_out: list[Decimal] = []
    cash_excluded = False

    # Deduplicate non-accounting order rows when a journal_entry exists for the same external reference
    journal_refs = {
        str(t.external_id or t.reference_id).strip()
        for t in confirmed_txs
        if getattr(t, "entry_kind", None) == "journal_entry" and (t.external_id or t.reference_id)
    }

    for tx in confirmed_txs:
        tx_ref = str(tx.external_id or tx.reference_id or "").strip()
        if getattr(tx, "entry_kind", None) == "order" and tx_ref and tx_ref in journal_refs:
            continue
        net = _tx_net_amount(tx)
        included = take(net, tx)
        imported = _is_imported_ledger_row(tx)
        extra = _row_extra(tx)
        category = (tx.category or "").strip().lower()
        explicit = (
            imported
            and (
                category in _PROFIT_CATEGORIES
                or extra.get("stream") == "profit"
                or extra.get("imported_profit") is not None
                or extra.get("profit") is not None
            )
        )
        if explicit:
            explicit_profit_seen = True
            raw = extra.get("imported_profit", extra.get("profit"))
            profit_amount = _dec(raw) if raw is not None else net
            converted = take(profit_amount, tx)
            if converted is None:
                continue
            explicit_profit.append(converted)
        if tx.transaction_type in REVENUE_POSTING_TYPES or _is_revenue_reversal(tx):
            if included is None:
                revenue_excluded = True
            else:
                signed = -included if _is_revenue_reversal(tx) else included
                revenue_parts.append(signed)
                if imported and tx.transaction_type in REVENUE_POSTING_TYPES and not _is_revenue_reversal(tx):
                    import_revenue.append(included)
                elif imported and _is_revenue_reversal(tx):
                    import_revenue.append(-included)
        elif tx.transaction_type in EXPENSE_POSTING_TYPES or _is_expense_reversal(tx):
            if included is None:
                expense_excluded = True
            else:
                signed = -included if _is_expense_reversal(tx) else included
                expense_parts.append(signed)
                if imported and category in _COGS_CATEGORIES and tx.transaction_type in EXPENSE_POSTING_TYPES:
                    import_cogs.append(included)
        if _is_cash_settlement_tx(tx):
            cash_amount = take(abs(_dec(tx.amount)), tx)
            if cash_amount is None:
                cash_excluded = True
            elif tx.transaction_type in REVENUE_POSTING_TYPES or _is_revenue_reversal(tx):
                cash_in.append(-cash_amount if _is_revenue_reversal(tx) else cash_amount)
            elif tx.transaction_type in EXPENSE_POSTING_TYPES or _is_expense_reversal(tx):
                cash_out.append(-cash_amount if _is_expense_reversal(tx) else cash_amount)

    ar_parts: list[Decimal] = []
    ar_excluded = False
    ap_parts: list[Decimal] = []
    ap_excluded = False
    for inv in confirmed_invs:
        remaining = take(_dec(inv.remaining_amount), inv)
        if inv.invoice_type == "receivable":
            if remaining is None:
                ar_excluded = True
            else:
                ar_parts.append(remaining)
        elif inv.invoice_type == "payable":
            if remaining is None:
                ap_excluded = True
            else:
                ap_parts.append(remaining)

    has_revenue_rows = bool(revenue_parts or ar_parts)
    if not has_revenue_rows:
        revenue: float | None = None
    elif not revenue_excluded and not ar_excluded and ledger_totals.get("posted_revenue") is not None:
        revenue = float(ledger_totals["posted_revenue"])
    else:
        revenue = quantize_money(sum(revenue_parts, Decimal("0")) + sum(ar_parts, Decimal("0")))

    has_pnl_rows = has_revenue_rows or bool(expense_parts or ap_parts)
    has_documented_expenses = bool(expense_parts or ap_parts or import_cogs)
    only_imported_revenue_without_costs = bool(import_revenue and not has_documented_expenses)
    if not has_pnl_rows or only_imported_revenue_without_costs:
        net_profit: float | None = None
    elif (
        not revenue_excluded
        and not expense_excluded
        and not ar_excluded
        and not ap_excluded
        and ledger_totals.get("net_profit") is not None
    ):
        net_profit = float(ledger_totals["net_profit"])
    else:
        net_profit = quantize_money(
            sum(revenue_parts, Decimal("0"))
            + sum(ar_parts, Decimal("0"))
            - sum(expense_parts, Decimal("0"))
            - sum(ap_parts, Decimal("0"))
        )

    if explicit_profit_seen and explicit_profit:
        imported_profit: float | None = quantize_money(sum(explicit_profit, Decimal("0")))
    elif explicit_profit_seen:
        imported_profit = None
    elif import_revenue and import_cogs:
        imported_profit = quantize_money(sum(import_revenue, Decimal("0")) - sum(import_cogs, Decimal("0")))
    else:
        imported_profit = None

    has_cash_rows = bool(cash_in or cash_out)
    if not has_cash_rows:
        cash: float | None = None
    elif not cash_excluded and has_cash_evidence and ledger_totals.get("net_cash_flow") is not None:
        cash = float(ledger_totals["net_cash_flow"])
    else:
        cash = quantize_money(sum(cash_in, Decimal("0")) - sum(cash_out, Decimal("0")))

    return {
        "revenue": revenue,
        "imported_profit": imported_profit,
        "net_profit": net_profit,
        "cash": cash,
    }


def _headline_kpi_payload(library_cards: list[Any]) -> list[dict[str, Any]]:
    """The four main Accounting KPIs, including an empty card when the ledger has no rows."""
    by_key = {card.key: card for card in library_cards}
    payload: list[dict[str, Any]] = []
    for key in HEADLINE_KPI_KEYS:
        card = by_key.get(key)
        if card is None:
            continue
        item = card.to_dict()
        if card.calculable and card.value is not None:
            item["visible"] = True
        item["empty"] = card.value is None
        payload.append(item)
    return payload


def is_payment_verified(t: AccountingTransaction) -> bool:
    """Return True ONLY when verified payment/settlement/bank proof exists.

    Imported commercial sales (`source_module == "dataset_import"`) without explicit
    payment proof MUST NOT be treated as confirmed Cash & Bank (account 1000);
    they post to Accounts Receivable (1100) or Accounts Payable (2000) until settled.
    """
    src = (t.source_module or "").strip().lower()
    kind = (t.entry_kind or "").strip().lower()
    extra = t.extra_data if isinstance(t.extra_data, dict) else {}
    if bool(extra.get("uncollected_receivable") or extra.get("unpaid_payable")):
        return False
    if bool(extra.get("payment_verified") or extra.get("settlement_verified")):
        return True
    if (
        t.accounting_status == "reconciled"
        or t.status == "reconciled"
        or src in (CASH_SOURCE_MODULES | {"bank_statement", "payment_gateway"})
        or kind in (CASH_ENTRY_KINDS | {"payment_collected", "payment_disbursed"})
    ):
        return True
    if src == "manual":
        return True
    return False


def is_receivable_verified(t: AccountingTransaction) -> bool:
    """Return True only when an enforceable AR/AP invoice or explicit verification exists.

    Imported commercial sales (`source_module == "dataset_import"`) without an attached
    invoice, bank settlement proof, or explicit CPA verification must not automatically
    be presented as legally confirmed customer Accounts Receivable.
    """
    if is_payment_verified(t):
        return True
    if getattr(t, "invoice_id", None) is not None:
        return True
    extra = t.extra_data if isinstance(t.extra_data, dict) else {}
    if extra.get("receivable_verified") is not None:
        return bool(extra.get("receivable_verified"))
    src = (t.source_module or "").strip().lower()
    if src == "dataset_import":
        return False
    return True


def _is_cash_settlement_tx(t: AccountingTransaction) -> bool:
    """Return True only when an entry represents an actual bank/payment/reconciled cash movement."""
    src = (t.source_module or "").strip().lower()
    kind = (t.entry_kind or "").strip().lower()
    extra = t.extra_data if isinstance(t.extra_data, dict) else {}
    if bool(extra.get("uncollected_receivable") or extra.get("unpaid_payable")):
        return False
    if bool(extra.get("payment_verified") or extra.get("settlement_verified")):
        return True
    return bool(
        t.accounting_status == "reconciled"
        or t.status == "reconciled"
        or src in (CASH_SOURCE_MODULES | {"bank_statement", "payment_gateway"})
        or kind in (CASH_ENTRY_KINDS | {"payment_collected", "payment_disbursed"})
    )


_EXPENSE_ACCOUNT_RULES: tuple[tuple[frozenset[str], tuple[str, str, str]], ...] = (
    (
        frozenset({"cogs", "cost_of_goods_sold", "achats", "inventory_cost", "marchandises", "inventory", "merchandise"}),
        ("5000", "Coût des marchandises vendues", "Cost of Goods Sold"),
    ),
    (
        frozenset({"payroll", "salaries", "salaires", "salaire", "wages", "paie", "hr", "benefits", "remuneration"}),
        ("6100", "Salaires et charges sociales", "Payroll & Benefits"),
    ),
    (
        frozenset({"marketing", "advertising", "ads", "publicite", "promotion", "growth", "influence"}),
        ("6200", "Marketing et publicité", "Marketing & Advertising"),
    ),
    (
        frozenset({"software", "saas", "cloud", "it", "ti", "tech", "technology", "hosting", "subscriptions", "abonnements"}),
        ("6300", "Logiciels, cloud et TI", "Software, Cloud & IT"),
    ),
    (
        frozenset({"utilities", "rent", "loyer", "office", "bureau", "telecom", "internet", "electricity", "facilities"}),
        ("6400", "Loyer, bureaux et services publics", "Rent, Office & Utilities"),
    ),
    (
        frozenset({"transport", "shipping", "freight", "livraison", "logistics", "travel", "deplacement", "fuel", "carburant"}),
        ("6500", "Transport, livraison et logistique", "Transport, Freight & Logistics"),
    ),
    (
        frozenset({"professional", "legal", "accounting", "consulting", "honoraires", "comptabilite", "juridique", "insurance", "assurance"}),
        ("6600", "Honoraires et services professionnels", "Professional & Legal Fees"),
    ),
    (
        frozenset({"bank_fees", "fees", "interest", "interets", "stripe_fees", "processing_fees", "frais_bancaires", "tax", "taxes"}),
        ("6700", "Frais bancaires et financiers", "Bank & Financial Fees"),
    ),
)


def resolve_expense_account(category: str | None) -> tuple[str, str, str]:
    """Map an expense transaction category onto a deterministic CPA account code and bilingual title."""
    cat = (category or "other").strip().lower().replace("-", "_").replace(" ", "_")
    for keys, account in _EXPENSE_ACCOUNT_RULES:
        if cat in keys:
            return account
    return ("6900", "Autres charges d'exploitation", "Other Operating Expenses")
from backend.app.services.accounting_source_scope import (
    AccountingConnectorScope,
    apply_dataset_scope,
    resolve_accounting_dataset_scope,
)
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
from backend.app.services.financial_integration_service import (
    PAYROLL_CATEGORIES,
    can_access_hr_payroll_summary,
)
from shared.ai_engine.contracts import TenantContext

logger = logging.getLogger(__name__)


def _dec(val: float | int | Decimal | None) -> Decimal:
    if val is None:
        return Decimal("0")
    if isinstance(val, Decimal):
        return val
    return Decimal(str(val))


def _period_cutoff(period: str | None, now: datetime) -> datetime | None:
    key = (period or "all").strip().lower()
    if key in {"all", ""}:
        return None
    if key == "this_month":
        return datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    if key in {"last_30d", "last_30_days", "30d"}:
        return now - timedelta(days=30)
    if key in {"last_7d", "last_7_days", "7d"}:
        return now - timedelta(days=7)
    if key in {"quarter", "current_quarter"}:
        q_month = ((now.month - 1) // 3) * 3 + 1
        return datetime(now.year, q_month, 1, tzinfo=timezone.utc)
    if key in {"year", "year_to_date"}:
        return datetime(now.year, 1, 1, tzinfo=timezone.utc)
    return None


class AccountingDynamicEngine:
    """Computes dynamic accounting intelligence, professional KPIs, and real-ledger statements."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._analyses_cache: dict[tuple[Any, ...], list[DetectedFinancialDatasetAnalysis]] = {}

    def build_intelligence(
        self,
        tenant: TenantContext,
        *,
        actor_user: Any | None = None,
        period: str = "all",
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        period_start = date_from or _period_cutoff(period, now)
        period_end = date_to

        company = self._db.get(Company, tenant.company_id)
        company_currency = (getattr(company, "currency_code", None) or "CAD").upper()
        can_payroll = False
        if actor_user is not None:
            can_payroll, _ = can_access_hr_payroll_summary(self._db, tenant.company_id, actor_user)

        dataset_ids, source_context = resolve_accounting_dataset_scope(self._db, tenant)
        prefs = KPIPreferencesService(self._db).get_preferences(
            tenant.company_id, tenant.user_id, "accounting"
        )

        # Fail-closed when no source is selected or source is unavailable
        scope_empty = (
            source_context.get("state") in {"NO_SELECTION", "NO_SOURCES", "SOURCE_UNAVAILABLE", "SOURCE_DISCONNECTED", "SOURCE_ERROR"}
            and isinstance(dataset_ids, frozenset)
            and len(dataset_ids) == 0
        )

        # 0. Auto-project newly synced connector orders/refunds into idempotent `to_verify` accounting entries
        if not scope_empty and isinstance(dataset_ids, AccountingConnectorScope) and dataset_ids.connection_ids:
            self._ensure_connector_accounting_projected(tenant.company_id, dataset_ids.connection_ids)

        # 1. Inspect selected datasets / connectors / workbooks / documents via UniversalDataIntelligenceEngine
        analyses = [] if scope_empty else self._analyze_selected_datasets(
            tenant,
            dataset_ids=dataset_ids,
            company_currency=company_currency,
            period_start=period_start,
            period_end=period_end,
        )

        # 2. Load scoped AccountingTransaction & AccountingInvoice rows
        # Strict single-source isolation: include company-wide manual ledger entries (`dataset_id IS NULL`)
        # ONLY when `dataset_ids is None` ("Toutes les sources actives"), so selecting a single file
        # or connector shows its own true figures without being masked by unrelated manual entries.
        all_txs: list[AccountingTransaction] = []
        all_invs: list[AccountingInvoice] = []
        if not scope_empty:
            tx_scope = apply_dataset_scope(AccountingTransaction, dataset_ids)
            inv_scope = apply_dataset_scope(AccountingInvoice, dataset_ids)
            if dataset_ids is None:
                tx_scope = or_(
                    tx_scope,
                    and_(
                        AccountingTransaction.dataset_id.is_(None),
                        AccountingTransaction.is_confirmed.is_(True),
                        AccountingTransaction.source_module == "manual",
                    ),
                )
                inv_scope = or_(
                    inv_scope,
                    and_(
                        AccountingInvoice.dataset_id.is_(None),
                        AccountingInvoice.is_confirmed.is_(True),
                        AccountingInvoice.source_module == "manual",
                    ),
                )
            tx_stmt = select(AccountingTransaction).where(
                AccountingTransaction.company_id == tenant.company_id,
                tx_scope,
            )
            inv_stmt = select(AccountingInvoice).where(
                AccountingInvoice.company_id == tenant.company_id,
                inv_scope,
            )
            all_txs = list(self._db.scalars(tx_stmt).all())
            if not can_payroll:
                all_txs = [
                    t for t in all_txs
                    if (t.category or "").strip().lower() not in PAYROLL_CATEGORIES
                ]
            all_invs = list(self._db.scalars(inv_stmt).all())

        # Filter transactions & invoices by period if requested
        txs = [
            t for t in all_txs
            if self._in_period(t.transaction_date, period_start, period_end)
        ]
        invs = [
            i for i in all_invs
            if self._in_period(i.issue_date or i.due_date, period_start, period_end)
        ]

        confirmed_txs = [
            t for t in txs
            if t.is_confirmed
            and t.status not in {"rejected", "voided", "draft", "proposed"}
            and t.verification_status not in {"to_verify", "rejected"}
            and t.accounting_status not in {"draft", "proposed", "rejected", "voided"}
            and t.entry_kind not in {"order", "non_posting", "transfer"}
            and t.transaction_type not in {"order", "non_posting", "transfer"}
        ]
        proposed_txs = [
            t for t in txs
            if (not t.is_confirmed or t.verification_status == "to_verify" or t.accounting_status == "proposed")
            and t.status not in {"rejected", "voided"}
        ]
        confirmed_invs = [
            i for i in invs
            if i.is_confirmed
            and i.status not in {"rejected", "void", "to_verify"}
            and i.verification_status not in {"to_verify", "rejected"}
            and i.accounting_status not in {"draft", "proposed", "rejected", "voided"}
        ]
        proposed_invs = [
            i for i in invs
            if (not i.is_confirmed or i.verification_status == "to_verify" or i.status == "to_verify")
            and i.status not in {"rejected", "void"}
        ]

        # Determine authoritative display currency & confirmation state
        currency, currency_confirmed, currency_prov = self._resolve_display_currency(
            confirmed_txs, confirmed_invs, analyses, company_currency
        )

        # Aggregate imported dataset financials (Tier 1)
        imported_summary = self._aggregate_imported(analyses, currency, currency_confirmed, currency_prov)

        # Aggregate confirmed accounting metrics (Tier 4)
        ledger_summary = self._compute_confirmed_metrics(
            tenant=tenant,
            confirmed_txs=confirmed_txs,
            all_confirmed_txs=[
                t for t in all_txs
                if t.is_confirmed
                and t.status not in {"rejected", "voided", "draft", "proposed"}
                and t.verification_status not in {"to_verify", "rejected"}
            ],
            confirmed_invs=confirmed_invs,
            proposed_txs=proposed_txs,
            proposed_invs=proposed_invs,
            analyses=analyses,
            now=now,
            currency=currency,
        )

        # Build context profile before KPI cards & chart serialization so KPIs, chart titles & legends agree 1:1
        source_natures = {n for a in analyses for n in (a.source_natures or [])}
        # Normalize imported monthly series across all financial document types
        imported_series: list[dict[str, Any]] = []
        prelim_has_profit = imported_summary["totals"].get("imported_profit") is not None
        prelim_has_inflows = imported_summary["totals"].get("imported_bank_inflows") is not None
        prelim_has_outflows = imported_summary["totals"].get("imported_bank_outflows") is not None
        for pt in (imported_summary["monthly_series"] or []):
            rev_v = pt.get("sales") if pt.get("sales") is not None else pt.get("revenue")
            imported_series.append({
                "period": pt.get("period"),
                "revenue": rev_v,
                "sales": rev_v,
                "profit": pt.get("profit"),
                "expenses": pt.get("expenses"),
                "inflows": pt.get("inflows"),
                "outflows": pt.get("outflows"),
            })

        # Preserve multi-month historical chart from actual data dates instead of letting a single
        # global proposal/import-date entry collapse the entire historical chart to 1 bar.
        if len(ledger_summary["monthly_series"]) >= 2:
            chart_series = ledger_summary["monthly_series"]
            chart_origin = "confirmed_ledger"
        elif imported_series:
            chart_series = imported_series
            chart_origin = "imported_source"
        elif ledger_summary["monthly_series"]:
            chart_series = ledger_summary["monthly_series"]
            chart_origin = "confirmed_ledger"
        else:
            chart_series = []
            chart_origin = "none"

        context_profile = self._resolve_source_context_profile(
            analyses=analyses,
            source_context=source_context,
            chart_origin=chart_origin,
            imported_totals=imported_summary["totals"],
            source_natures=source_natures,
            has_profit=prelim_has_profit,
            has_bank_flows=(prelim_has_inflows or prelim_has_outflows),
        )

        # Populate normalized `primary_value` / `secondary_value` per point according to resolved context
        kind = context_profile["context_kind"]
        enriched_series: list[dict[str, Any]] = []
        for pt in chart_series:
            row = dict(pt)
            if kind == "bank_cashflow":
                row["primary_value"] = row.get("inflows") if row.get("inflows") is not None else row.get("revenue")
                row["secondary_value"] = row.get("outflows") if row.get("outflows") is not None else row.get("expenses")
            elif kind in {"supplier_expenses", "payroll"}:
                row["primary_value"] = row.get("expenses")
                row["secondary_value"] = None
            elif kind == "confirmed_ledger":
                row["primary_value"] = row.get("revenue")
                row["secondary_value"] = row.get("profit")
            else:
                row["primary_value"] = row.get("revenue") if row.get("revenue") is not None else row.get("sales")
                row["secondary_value"] = row.get("profit")
            enriched_series.append(row)
        chart_series = enriched_series

        if chart_series and period in {"all", "year", "quarter"}:
            chart_series = self._pad_monthly_series_to_present(chart_series, now)

        headline = ledger_headline_kpis(
            confirmed_txs=confirmed_txs,
            confirmed_invs=confirmed_invs,
            currency=currency,
            ledger_totals=ledger_summary["totals"],
            has_cash_evidence=bool(ledger_summary.get("has_cash_evidence")),
        )
        # Build the full Dynamic KPI cards list and apply visibility rules
        raw_cards = self._build_kpi_cards(
            scope_empty=scope_empty,
            source_context=source_context,
            imported=imported_summary,
            ledger=ledger_summary,
            analyses=analyses,
            currency=currency,
            currency_confirmed=currency_confirmed,
            currency_prov=currency_prov,
            context_profile=context_profile,
            headline=headline,
        )
        visible_cards, library_cards = apply_kpi_preferences(
            raw_cards,
            prefs,
            max_default_visible=4,
        )
        # Deduplicate imported_sales vs posted_revenue AFTER apply_kpi_preferences so custom
        # user layouts that explicitly enable imported_sales (and disable posted_revenue) stay intact.
        is_custom_layout = (
            bool(prefs.get("has_explicit_enabled_keys", False))
            and str(prefs.get("preset") or "").strip().lower() in {"custom", ""}
        )
        if not is_custom_layout:
            posted_vis = next((c for c in visible_cards if c.key == "posted_revenue"), None)
            imp_vis = next((c for c in visible_cards if c.key == "imported_sales"), None)
            if (
                posted_vis is not None
                and imp_vis is not None
                and posted_vis.calculable
                and imp_vis.calculable
                and posted_vis.value is not None
                and imp_vis.value is not None
                and abs(Decimal(str(posted_vis.value)) - Decimal(str(imp_vis.value))) <= Decimal("0.01")
            ):
                visible_cards = [c for c in visible_cards if c.key != "imported_sales"]
                for lib_card in library_cards:
                    if lib_card.key == "imported_sales":
                        lib_card.visible = False
                        lib_card.enabled_by_user = False
                preset_key = str(prefs.get("preset") or "small").strip().lower()
                visible_keys = {c.key for c in visible_cards}
                for lib_card in library_cards:
                    if len(visible_cards) >= 4:
                        break
                    if (
                        lib_card.key not in visible_keys
                        and lib_card.key != "imported_sales"
                        and lib_card.calculable
                        and lib_card.enabled_by_user
                        and (
                            not lib_card.enterprise_tiers
                            or preset_key in lib_card.enterprise_tiers
                            or preset_key not in {"small", "medium", "large"}
                        )
                    ):
                        lib_card.visible = True
                        visible_cards.append(lib_card)
                        visible_keys.add(lib_card.key)

        # Category profitability: keep rich multi-category source breakdown when ledger only has 1 bucket
        dept_prof = ledger_summary["profitability_by_department"]
        if len(dept_prof) <= 1 and len(imported_summary["profitability_by_department"]) >= 2:
            dept_prof = imported_summary["profitability_by_department"]

        pending_items = self._build_pending_items(proposed_txs, proposed_invs, currency)

        # Release idle Postgres transaction before 2nd disk-parse statements pass
        if supports_rls(self._db):
            release_tenant_connection(self._db)

        # Compute scoped General Ledger status matching `build_financial_statements(scope="selected")` 1:1
        # NEVER leak unrelated company-wide manual entries (`$94k`) into single-source view!
        statements_snapshot = self.build_financial_statements(tenant, actor_user=actor_user, scope="selected")
        if supports_rls(self._db):
            release_tenant_connection(self._db)
        stmt_inc = statements_snapshot.get("income_statement") or {}
        stmt_tb = statements_snapshot.get("trial_balance") or {}
        persistent_confirmed_tx = int(statements_snapshot.get("confirmed_tx_count") or 0)
        persistent_confirmed_inv = int(statements_snapshot.get("confirmed_inv_count") or 0)
        company_confirmed_tx_count = int(statements_snapshot.get("company_confirmed_tx_count") or persistent_confirmed_tx)
        scoped_confirmed_count = len(confirmed_txs) + len(confirmed_invs)
        existing_proposals_count, unproposed_periods_count = self._compute_proposal_sync_state(
            tenant.company_id,
            analyses,
        )
        total_pending_count = len(proposed_txs) + len(proposed_invs)
        if total_pending_count > 0:
            proposal_sync_status = "pending_review"
        elif unproposed_periods_count > 0 and not scope_empty:
            proposal_sync_status = "ready_to_propose"
        elif (
            not scope_empty
            and source_context.get("state") == "READY"
            and (existing_proposals_count > 0 or scoped_confirmed_count > 0)
        ):
            proposal_sync_status = "synced_to_ledger"
        else:
            proposal_sync_status = "no_data"

        return {
            "source_context": source_context,
            "period": period,
            "currency": currency,
            "currency_confirmed": currency_confirmed,
            "currency_provenance": currency_prov,
            "preferences": prefs,
            "ledger_status": {
                "has_confirmed_entries": bool(statements_snapshot.get("available") or ledger_summary["has_ledger"]),
                "confirmed_tx_count": persistent_confirmed_tx,
                "confirmed_inv_count": persistent_confirmed_inv,
                "company_confirmed_tx_count": company_confirmed_tx_count,
                "posted_revenue": stmt_inc.get("revenue") if statements_snapshot.get("available") else ledger_summary["totals"].get("posted_revenue"),
                "posted_cogs": stmt_inc.get("cogs") if statements_snapshot.get("available") else ledger_summary["totals"].get("posted_cogs"),
                "operating_expenses": stmt_inc.get("operating_expenses") if statements_snapshot.get("available") else ledger_summary["totals"].get("operating_expenses"),
                "net_profit": stmt_inc.get("net_income") if statements_snapshot.get("available") else ledger_summary["totals"].get("net_profit"),
                "total_debit": stmt_tb.get("total_debit") if statements_snapshot.get("available") else 0.0,
                "total_credit": stmt_tb.get("total_credit") if statements_snapshot.get("available") else 0.0,
                "is_balanced": bool(stmt_tb.get("is_balanced", True)),
                "taxes_summary": statements_snapshot.get("taxes_summary") or {},
                "currency": currency,
                "imported_summary_audit_warnings": ledger_summary.get("imported_summary_audit_warnings") or [],
                "incomplete_cogs_warning": bool(ledger_summary.get("incomplete_cogs_warning")),
                "growth_comparison_note_fr": ledger_summary.get("growth_comparison_note_fr"),
                "growth_comparison_note_en": ledger_summary.get("growth_comparison_note_en"),
            },
            "financial_accuracy": statements_snapshot.get("financial_accuracy") or {
                "imported_commercial_sales": imported_summary["totals"].get("imported_sales"),
                "imported_commercial_profit": imported_summary["totals"].get("imported_profit"),
                "imported_commercial_margin_pct": imported_summary["totals"].get("imported_margin_pct"),
                "posted_revenue": ledger_summary["totals"].get("posted_revenue"),
                "receivable_uncollected_revenue": 0.0,
                "collected_cash_revenue": 0.0,
                "taxes_documented": bool(ledger_summary["has_tax_evidence"] or imported_summary["totals"].get("imported_taxes") is not None),
                "completeness_level": "unposted_source" if scope_empty or not statements_snapshot.get("available") else "partial_ledger",
                "balance_sheet_sufficient": False,
                "legal_profile_verified": False,
                "segment_breakdown": imported_summary.get("segment_breakdown") or [],
                "yearly_breakdown": imported_summary.get("yearly_breakdown") or [],
            },
            "presets_available": [
                {
                    "key": "small",
                    "label_fr": "Petite entreprise",
                    "label_en": "Small Business",
                    "description_fr": "Essentiel : Revenus, dépenses, bénéfice et factures.",
                    "description_en": "Essential: Revenue, expenses, profit, and invoices.",
                },
                {
                    "key": "medium",
                    "label_fr": "Moyenne entreprise",
                    "label_en": "Mid-Market",
                    "description_fr": "Gestion complète : Marges, DSO/DPO, budgets et prévisions.",
                    "description_en": "Complete management: Margins, DSO/DPO, budgets, and forecasts.",
                },
                {
                    "key": "large",
                    "label_fr": "Grande entreprise",
                    "label_en": "Enterprise",
                    "description_fr": "Consolidation multi-entités, ratios avancés et audit.",
                    "description_en": "Multi-entity consolidation, advanced ratios, and audit.",
                },
            ],
            # 5 Epistemological Tiers
            "epistemological_tiers": {
                "imported_financials": imported_summary["totals"],
                "detected_analysis": {
                    "sources": imported_summary["sources"],
                    "profitability_by_product": ledger_summary["profitability_by_product"] or imported_summary["profitability_by_product"],
                    "profitability_by_department": dept_prof,
                    "profitability_by_segment": imported_summary.get("segment_breakdown") or [],
                    "yearly_breakdown": imported_summary.get("yearly_breakdown") or [],
                },
                "accounting_proposals": {
                    "pending_transactions_count": len(proposed_txs),
                    "pending_invoices_count": len(proposed_invs),
                    "total_pending_count": total_pending_count,
                    "existing_proposals_count": existing_proposals_count,
                    "unproposed_periods_count": unproposed_periods_count,
                    "proposal_sync_status": proposal_sync_status,
                    "proposed_revenue": ledger_summary["proposed_revenue"],
                    "proposed_expenses": ledger_summary["proposed_expenses"],
                    "pending_items": pending_items,
                    "can_generate_from_selected_source": bool(
                        not scope_empty
                        and unproposed_periods_count > 0
                    ),
                },
                "confirmed_accounting": ledger_summary["totals"],
                "unavailable_indicators_count": sum(1 for c in library_cards if not c.calculable),
            },
            "visible_kpis": [c.to_dict() for c in visible_cards],
            "kpi_library": [c.to_dict() for c in library_cards],
            "headline_kpis": _headline_kpi_payload(library_cards),
            "ar_aging": ledger_summary["ar_aging"],
            "ap_aging": ledger_summary["ap_aging"],
            "payment_maturities": ledger_summary["payment_maturities"],
            "chart": {
                "available": len(chart_series) > 0,
                "origin": chart_origin,
                "context_kind": context_profile["context_kind"],
                "title_fr": context_profile["chart_title_fr"],
                "title_en": context_profile["chart_title_en"],
                "subtitle_fr": context_profile["chart_subtitle_fr"],
                "subtitle_en": context_profile["chart_subtitle_en"],
                "primary_label_fr": context_profile["primary_label_fr"],
                "primary_label_en": context_profile["primary_label_en"],
                "secondary_label_fr": context_profile["secondary_label_fr"],
                "secondary_label_en": context_profile["secondary_label_en"],
                "tax_status_note_fr": context_profile["tax_status_note_fr"],
                "tax_status_note_en": context_profile["tax_status_note_en"],
                "series": chart_series,
            },
        }

    @staticmethod
    def _resolve_source_context_profile(
        *,
        analyses: list[DetectedFinancialDatasetAnalysis],
        source_context: dict[str, Any],
        chart_origin: str,
        imported_totals: Mapping[str, Any],
        source_natures: set[str],
        has_profit: bool,
        has_bank_flows: bool,
    ) -> dict[str, Any]:
        """Derive semantic titles, tax context, and legend labels from the active document/ledger."""
        src_name = source_context.get("name") or (analyses[0].dataset_name if analyses else "Source active")
        orders_count = imported_totals.get("imported_orders_count")
        has_explicit_tax = any(
            (a.tax_total is not None and a.tax_total > 0)
            or bool((a.provenance_details or {}).get("taxes_included_in_document"))
            for a in analyses
        )
        is_invoice_doc = bool(source_natures & {"customer_invoices", "transport_operations"})

        # Common KPI primary defaults (commercial sales)
        cnt_txt_fr = f"{orders_count} commandes détectées" if orders_count is not None else None
        cnt_txt_en = f"{orders_count} orders detected" if orders_count is not None else None
        kpi_defaults = {
            "kpi_primary_label_fr": "Ventes commerciales importées",
            "kpi_primary_label_en": "Imported Commercial Sales",
            "kpi_primary_sub_fr": cnt_txt_fr,
            "kpi_primary_sub_en": cnt_txt_en,
            "kpi_primary_badge_fr": "Importé · Non comptabilisé",
            "kpi_primary_badge_en": "Imported · Unposted",
            "kpi_primary_formula_fr": "Somme exacte de la colonne de ventes détectée dans la source sélectionnée (non comptabilisée d'office).",
            "kpi_primary_formula_en": "Exact sum of the detected sales column in the selected source (not auto-posted to ledger).",
        }

        if chart_origin == "confirmed_ledger":
            return {
                **kpi_defaults,
                "context_kind": "confirmed_ledger",
                "chart_title_fr": "Évolution mensuelle — Revenus & Résultat net",
                "chart_title_en": "Monthly Evolution — Revenue & Net Income",
                "chart_subtitle_fr": "Calculé à partir des dates réelles des écritures validées au Grand Livre.",
                "chart_subtitle_en": "Computed from actual dates of confirmed General Ledger entries.",
                "primary_label_fr": "Revenus",
                "primary_label_en": "Revenue",
                "secondary_label_fr": "Résultat net",
                "secondary_label_en": "Net Income",
                "tax_status_note_fr": None,
                "tax_status_note_en": None,
            }

        if "bank_statement" in source_natures and has_bank_flows and imported_totals.get("imported_sales") is None:
            return {
                **kpi_defaults,
                "context_kind": "bank_cashflow",
                "chart_title_fr": "Évolution mensuelle — Flux bancaires",
                "chart_title_en": "Monthly Evolution — Bank Cash Flow",
                "chart_subtitle_fr": f"Relevé bancaire « {src_name} » · Encaissements et décaissements selon les dates réelles.",
                "chart_subtitle_en": f"Bank statement '{src_name}' · Cash inflows and outflows by actual transaction dates.",
                "primary_label_fr": "Encaissements",
                "primary_label_en": "Cash Inflows",
                "secondary_label_fr": "Décaissements",
                "secondary_label_en": "Cash Outflows",
                "tax_status_note_fr": "Flux bancaires réels (non comptabilisés d'office)",
                "tax_status_note_en": "Actual bank cash movements (unposted)",
            }

        if "payroll" in source_natures and imported_totals.get("imported_sales") is None:
            return {
                **kpi_defaults,
                "context_kind": "payroll",
                "chart_title_fr": "Évolution mensuelle — Masse salariale",
                "chart_title_en": "Monthly Evolution — Payroll",
                "chart_subtitle_fr": f"Registre de paie « {src_name} » · Salaires et charges sociales par période réelle.",
                "chart_subtitle_en": f"Payroll source '{src_name}' · Wages and employer costs by actual period.",
                "primary_label_fr": "Salaires & charges",
                "primary_label_en": "Payroll & Benefits",
                "secondary_label_fr": None,
                "secondary_label_en": None,
                "tax_status_note_fr": "Masse salariale brute détectée",
                "tax_status_note_en": "Detected gross payroll cost",
            }

        if bool(source_natures & {"supplier_invoices", "expenses"}) and imported_totals.get("imported_sales") is None:
            return {
                **kpi_defaults,
                "context_kind": "supplier_expenses",
                "chart_title_fr": "Évolution mensuelle — Charges & Achats",
                "chart_title_en": "Monthly Evolution — Expenses & Purchases",
                "chart_subtitle_fr": f"Source de dépenses « {src_name} » · Dates réelles des pièces fournisseurs.",
                "chart_subtitle_en": f"Expense source '{src_name}' · Actual document dates.",
                "primary_label_fr": "Charges & Achats",
                "primary_label_en": "Expenses & Purchases",
                "secondary_label_fr": None,
                "secondary_label_en": None,
                "tax_status_note_fr": "Charges à valider avant intégration au Grand Livre",
                "tax_status_note_en": "Expenses awaiting approval before posting",
            }

        if is_invoice_doc:
            inv_cnt = int(orders_count or 1)
            inv_plural_fr = "facture détectée" if inv_cnt <= 1 else "factures détectées"
            inv_plural_en = "invoice detected" if inv_cnt <= 1 else "invoices detected"
            if not has_explicit_tax:
                return {
                    "context_kind": "pretax_billing",
                    "chart_title_fr": "Évolution mensuelle — Montant facturé (à taxer / HT)",
                    "chart_title_en": "Monthly Evolution — Taxable Billed Amount (Pre-tax)",
                    "chart_subtitle_fr": f"Source « {src_name} » · Pièce sans taxes appliquées (montant hors taxes à taxer).",
                    "chart_subtitle_en": f"Source '{src_name}' · Pre-tax document with no taxes applied yet.",
                    "primary_label_fr": "Montant facturé (à taxer)",
                    "primary_label_en": "Billed amount (pre-tax)",
                    "secondary_label_fr": None,
                    "secondary_label_en": None,
                    "tax_status_note_fr": "Hors taxes (HT) — taxes non appliquées sur la pièce",
                    "tax_status_note_en": "Pre-tax (HT) — no taxes applied on source document",
                    "kpi_primary_label_fr": "Montant facturé (à taxer / HT)",
                    "kpi_primary_label_en": "Billed Amount (Pre-tax / Taxable)",
                    "kpi_primary_sub_fr": f"{inv_cnt} {inv_plural_fr} · Hors taxes",
                    "kpi_primary_sub_en": f"{inv_cnt} {inv_plural_en} · Pre-tax",
                    "kpi_primary_badge_fr": "Facture · À taxer (HT)",
                    "kpi_primary_badge_en": "Invoice · Pre-tax",
                    "kpi_primary_formula_fr": "Sous-total hors taxes extrait de la facture ou feuille de prestation (avant application des taxes et avant validation au Grand Livre).",
                    "kpi_primary_formula_en": "Pre-tax subtotal extracted from the invoice or billing sheet (before tax calculation and ledger posting).",
                }
            return {
                "context_kind": "customer_invoices",
                "chart_title_fr": "Évolution mensuelle — Facturation clients (HT)",
                "chart_title_en": "Monthly Evolution — Customer Billing (Pre-tax)",
                "chart_subtitle_fr": f"Source « {src_name} » · Dates réelles des factures · Cliquez sur une barre pour inspecter.",
                "chart_subtitle_en": f"Source '{src_name}' · Actual invoice dates · Click any bar to inspect.",
                "primary_label_fr": "Montant facturé (HT)",
                "primary_label_en": "Billed amount (Pre-tax)",
                "secondary_label_fr": None,
                "secondary_label_en": None,
                "tax_status_note_fr": "Taxes documentées sur la pièce",
                "tax_status_note_en": "Taxes documented on source",
                "kpi_primary_label_fr": "Facturation clients (HT)",
                "kpi_primary_label_en": "Customer Billing (Pre-tax)",
                "kpi_primary_sub_fr": f"{inv_cnt} {inv_plural_fr} · Taxes documentées",
                "kpi_primary_sub_en": f"{inv_cnt} {inv_plural_en} · Taxes documented",
                "kpi_primary_badge_fr": "Facture · Importé",
                "kpi_primary_badge_en": "Invoice · Imported",
                "kpi_primary_formula_fr": "Sous-total hors taxes extrait des factures clients sélectionnées (non comptabilisé d'office).",
                "kpi_primary_formula_en": "Pre-tax subtotal extracted from selected customer invoices (not auto-posted).",
            }

        return {
            **kpi_defaults,
            "context_kind": "commercial_sales",
            "chart_title_fr": "Évolution mensuelle — Ventes & Profit" if has_profit else "Évolution mensuelle — Ventes commerciales",
            "chart_title_en": "Monthly Evolution — Sales & Profit" if has_profit else "Monthly Evolution — Commercial Sales",
            "chart_subtitle_fr": f"Source « {src_name} » · Dates réelles des données · Cliquez sur une barre pour inspecter.",
            "chart_subtitle_en": f"Source '{src_name}' · Actual data dates · Click any bar to inspect.",
            "primary_label_fr": "Ventes",
            "primary_label_en": "Sales",
            "secondary_label_fr": "Profit" if has_profit else None,
            "secondary_label_en": "Profit" if has_profit else None,
            "tax_status_note_fr": None,
            "tax_status_note_en": None,
        }

    @staticmethod
    def _pad_monthly_series_to_present(
        series: list[dict[str, Any]],
        now: datetime,
    ) -> list[dict[str, Any]]:
        """Fill internal monthly gaps and pad recent timelines through the current month (`YYYY-MM`) with honest $0 entries."""
        if not series:
            return []
        by_period: dict[tuple[int, int], dict[str, Any]] = {}
        for pt in series:
            raw_p = str(pt.get("period") or "").strip()
            parts = raw_p.split("-")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                y, m = int(parts[0]), int(parts[1])
                if 1 <= m <= 12:
                    by_period[(y, m)] = dict(pt)
        if not by_period:
            return series

        ordered_keys = sorted(by_period.keys())
        start_ym = ordered_keys[0]
        last_data_ym = ordered_keys[-1]
        now_ym = (now.year, now.month)
        months_since_last = (now_ym[0] - last_data_ym[0]) * 12 + (now_ym[1] - last_data_ym[1])
        end_ym = now_ym if 0 <= months_since_last <= 18 else last_data_ym

        start_total = start_ym[0] * 12 + (start_ym[1] - 1)
        end_total = end_ym[0] * 12 + (end_ym[1] - 1)
        if end_total - start_total > 47:
            start_total = end_total - 47

        has_sales = any(pt.get("sales") is not None for pt in by_period.values())
        has_profit = any(pt.get("profit") is not None for pt in by_period.values())
        has_expenses = any(pt.get("expenses") is not None for pt in by_period.values())
        has_inflows = any(pt.get("inflows") is not None for pt in by_period.values())
        has_outflows = any(pt.get("outflows") is not None for pt in by_period.values())
        has_secondary = any(pt.get("secondary_value") is not None for pt in by_period.values())

        padded: list[dict[str, Any]] = []
        for idx_m in range(start_total, end_total + 1):
            y, m = divmod(idx_m, 12)
            m += 1
            ym_str = f"{y:04d}-{m:02d}"
            existing = by_period.get((y, m))
            if existing is not None:
                existing["period"] = ym_str
                existing["has_activity"] = True
                padded.append(existing)
            else:
                padded.append({
                    "period": ym_str,
                    "revenue": 0.0,
                    "sales": 0.0 if has_sales else None,
                    "profit": 0.0 if has_profit else None,
                    "expenses": 0.0 if has_expenses else None,
                    "inflows": 0.0 if has_inflows else None,
                    "outflows": 0.0 if has_outflows else None,
                    "primary_value": 0.0,
                    "secondary_value": 0.0 if has_secondary else None,
                    "has_activity": False,
                })
        return padded

    @staticmethod
    def _build_pending_items(
        proposed_txs: list[AccountingTransaction],
        proposed_invs: list[AccountingInvoice],
        default_currency: str,
    ) -> list[dict[str, Any]]:
        """Serialize up to 25 pending transactions and invoices for 1-click executive approval."""
        items: list[dict[str, Any]] = []
        for t in proposed_txs:
            dt = t.transaction_date
            items.append({
                "kind": "transaction",
                "id": str(t.id),
                "title": t.description or f"Écriture {t.category}",
                "subtitle": f"{t.category or 'general'} · {t.source_module or 'source'}",
                "amount": quantize_money(abs(_dec(t.amount))),
                "currency": (t.currency or default_currency).upper(),
                "date": dt.date().isoformat() if dt else None,
                "category": t.category or "other",
                "source_module": t.source_module or "dataset_import",
                "direction": "revenue" if t.transaction_type in REVENUE_POSTING_TYPES else "expense",
                "status": t.verification_status or t.status or "to_verify",
                "rationale": getattr(t, "classification_rationale", None),
                "_sort_ts": dt.isoformat() if dt else "",
            })
        for inv in proposed_invs:
            dt = inv.issue_date or inv.due_date
            inv_type = (inv.invoice_type or "receivable").lower()
            items.append({
                "kind": "invoice",
                "id": str(inv.id),
                "title": f"#{inv.invoice_number} — {inv.party_name}",
                "subtitle": (
                    f"{'Client (AR)' if inv_type == 'receivable' else 'Fournisseur (AP)'}"
                    f" · {inv.source_module or 'document'}"
                ),
                "amount": quantize_money(abs(_dec(inv.total_amount))),
                "currency": (inv.currency or default_currency).upper(),
                "date": dt.date().isoformat() if dt else None,
                "category": inv.document_nature or "invoice",
                "source_module": inv.source_module or "ocr",
                "direction": "revenue" if inv_type == "receivable" else "expense",
                "status": inv.verification_status or inv.status or "to_verify",
                "rationale": getattr(inv, "classification_rationale", None),
                "_sort_ts": dt.isoformat() if dt else "",
            })
        items.sort(key=lambda it: str(it.get("_sort_ts") or ""), reverse=True)
        for it in items:
            it.pop("_sort_ts", None)
        return items[:25]

    @staticmethod
    def _in_period(dt: datetime | None, start: datetime | None, end: datetime | None) -> bool:
        if start is None and end is None:
            return True
        if dt is None:
            return False
        dt_utc = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
        if start is not None and dt_utc < start:
            return False
        if end is not None and dt_utc > end:
            return False
        return True

    def _ensure_connector_accounting_projected(
        self,
        company_id: UUID,
        connection_ids: tuple[str, ...],
    ) -> None:
        """Ensure normalized connector orders/refunds are idempotently projected into Accounting proposals."""
        from backend.app.models import NormalizedCommerceRecord
        from backend.app.services.financial_integration_service import FinancialIntegrationService

        for raw_cid in connection_ids:
            try:
                cid = UUID(str(raw_cid))
            except (TypeError, ValueError):
                continue
            has_orders_or_refunds = self._db.scalar(
                select(NormalizedCommerceRecord.id)
                .where(
                    NormalizedCommerceRecord.company_id == company_id,
                    NormalizedCommerceRecord.connection_id == cid,
                    NormalizedCommerceRecord.entity_type.in_(("orders", "refunds")),
                    NormalizedCommerceRecord.deleted.is_(False),
                    NormalizedCommerceRecord.is_demo.is_(False),
                )
                .limit(1)
            )
            if has_orders_or_refunds is None:
                continue
            has_projected = self._db.scalar(
                select(AccountingTransaction.id)
                .where(
                    AccountingTransaction.company_id == company_id,
                    AccountingTransaction.source_module == "retail",
                    AccountingTransaction.extra_data["connection_id"].as_string() == str(cid),
                )
                .limit(1)
            )
            if has_projected is not None:
                continue
            try:
                with self._db.begin_nested():
                    FinancialIntegrationService(self._db).sync_retail_commerce_to_accounting(
                        company_id,
                        connection_id=cid,
                        commit=False,
                    )
                self._db.commit()
            except Exception:
                logger.debug("Non-fatal connector accounting auto-projection skipped for %s", cid, exc_info=True)

    def _analyze_selected_datasets(
        self,
        tenant: TenantContext,
        *,
        dataset_ids: frozenset[UUID] | AccountingConnectorScope | None,
        company_currency: str,
        period_start: datetime | None,
        period_end: datetime | None,
    ) -> list[DetectedFinancialDatasetAnalysis]:
        from backend.app.services.universal_data_intelligence import UniversalDataIntelligenceEngine

        scope_key: Any
        if isinstance(dataset_ids, AccountingConnectorScope):
            scope_key = (
                "conn_scope",
                tuple(sorted(str(x) for x in dataset_ids.dataset_ids)),
                tuple(sorted(str(x) for x in dataset_ids.connection_ids)),
            )
        elif isinstance(dataset_ids, frozenset):
            scope_key = ("ds_set", tuple(sorted(str(x) for x in dataset_ids)))
        else:
            scope_key = ("all", None)

        cache_key = (
            str(tenant.company_id),
            scope_key,
            str(company_currency or "").upper(),
            period_start.isoformat() if period_start else "",
            period_end.isoformat() if period_end else "",
        )
        cached = self._analyses_cache.get(cache_key)
        if cached is not None:
            return cached

        from backend.app.core.cache import tenant_cache
        shared_key = repr(cache_key)
        def _compute_analyses():
            from dataclasses import replace
            from backend.app.services.dataset_currency import get_dataset_declared_currency

            raw_analyses = UniversalDataIntelligenceEngine(self._db).analyze_scope(
                tenant,
                scope=dataset_ids,
                company_currency=company_currency,
                period_start=period_start,
                period_end=period_end,
            )
            applied: list[DetectedFinancialDatasetAnalysis] = []
            for item in raw_analyses:
                declared = None
                try:
                    declared = get_dataset_declared_currency(self._db, UUID(str(item.dataset_id)))
                except Exception:
                    declared = None
                if declared and not item.currency_confirmed:
                    applied.append(
                        replace(
                            item,
                            currency=declared,
                            currency_confirmed=True,
                            currency_provenance="user_confirmed_import",
                        )
                    )
                else:
                    applied.append(item)
            return applied

        result = tenant_cache.get_or_compute(
            "acct_analyses",
            tenant.company_id,
            shared_key,
            _compute_analyses,
            ttl_seconds=45,
        )
        self._analyses_cache[cache_key] = result
        return result

    @staticmethod
    def _resolve_display_currency(
        confirmed_txs: list[AccountingTransaction],
        confirmed_invs: list[AccountingInvoice],
        analyses: list[DetectedFinancialDatasetAnalysis],
        company_currency: str,
    ) -> tuple[str, bool, str]:
        for a in analyses:
            if a.currency_confirmed:
                return a.currency, True, a.currency_provenance
        if confirmed_txs:
            currs = {t.currency.upper() for t in confirmed_txs if t.currency}
            if len(currs) == 1:
                return next(iter(currs)), True, "confirmed_ledger"
        if confirmed_invs:
            currs = {i.currency.upper() for i in confirmed_invs if i.currency}
            if len(currs) == 1:
                return next(iter(currs)), True, "confirmed_invoices"
        # Preserve unambiguous source-dataset currency (e.g. USD inferred from
        # Country == "United States" across all rows) instead of silently
        # relabeling imported USD figures as the company's CAD default.
        if analyses:
            inferred_currs = {
                (a.currency or "").strip().upper()
                for a in analyses
                if (a.currency or "").strip()
                and a.currency_provenance != "company_default_unconfirmed"
            }
            if len(inferred_currs) == 1:
                primary = next(
                    a for a in analyses
                    if (a.currency or "").strip().upper() in inferred_currs
                )
                return primary.currency, primary.currency_confirmed, primary.currency_provenance
            return analyses[0].currency, analyses[0].currency_confirmed, analyses[0].currency_provenance
        return company_currency, True, "company_default"

    @staticmethod
    def _aggregate_imported(
        analyses: list[DetectedFinancialDatasetAnalysis],
        currency: str,
        currency_confirmed: bool,
        currency_prov: str,
    ) -> dict[str, Any]:
        if not analyses:
            return {
                "sources": [],
                "totals": {},
                "profitability_by_product": [],
                "profitability_by_department": [],
                "monthly_series": [],
            }

        def sum_optional(attr: str) -> float | None:
            vals = [getattr(a, attr) for a in analyses if getattr(a, attr) is not None]
            if not vals:
                return None
            return quantize_money(sum(vals, Decimal("0")))

        sales = sum_optional("sales_total")
        profit = sum_optional("profit_total")
        cogs = sum_optional("cost_total")
        expenses = sum_optional("expense_total")
        taxes = sum_optional("tax_total")
        discounts = sum_optional("discount_total")
        shipping = sum_optional("shipping_total")
        refunds = sum_optional("refund_total")
        bank_in = sum_optional("bank_inflows")
        bank_out = sum_optional("bank_outflows")
        bank_bal = sum_optional("bank_latest_balance")
        budget = sum_optional("budget_total")
        ar_imp = sum_optional("ar_imported_total")
        ap_imp = sum_optional("ap_imported_total")
        inv_val = sum_optional("inventory_value_total")

        orders_vals = [a.distinct_orders for a in analyses if a.distinct_orders is not None]
        orders_total = sum(orders_vals) if orders_vals else None
        rows_total = sum(a.row_count for a in analyses)
        dup_rows = sum(a.duplicate_rows_count for a in analyses)

        margin_pct: float | None = None
        if sales is not None and profit is not None and sales > 0:
            margin_pct = quantize_pct((Decimal(str(profit)) / Decimal(str(sales))) * Decimal("100"))

        sources_meta = [
            {
                "dataset_id": a.dataset_id,
                "name": a.dataset_name,
                "format": a.source_format,
                "natures": a.source_natures,
                "row_count": a.row_count,
                "distinct_orders": a.distinct_orders,
                "distinct_customers": a.distinct_customers,
                "detected_columns": a.detected_columns,
                "currency": a.currency,
                "currency_confirmed": a.currency_confirmed,
                "currency_provenance": a.currency_provenance,
                "min_date": a.min_date.isoformat() if a.min_date else None,
                "max_date": a.max_date.isoformat() if a.max_date else None,
                "duplicate_rows_count": a.duplicate_rows_count,
            }
            for a in analyses
        ]

        # Merge monthly series across analyzed datasets
        merged_months: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: Decimal("0")))
        has_sales_m = any(a.sales_total is not None for a in analyses)
        has_prof_m = any(a.profit_total is not None for a in analyses)
        has_exp_m = any(a.expense_total is not None for a in analyses)
        has_inf_m = any(a.bank_inflows is not None for a in analyses)
        has_out_m = any(a.bank_outflows is not None for a in analyses)
        for a in analyses:
            for pt in a.monthly_series:
                ym = pt["period"]
                if pt.get("sales") is not None:
                    merged_months[ym]["sales"] += Decimal(str(pt["sales"]))
                if pt.get("profit") is not None:
                    merged_months[ym]["profit"] += Decimal(str(pt["profit"]))
                if pt.get("expenses") is not None:
                    merged_months[ym]["expenses"] += Decimal(str(pt["expenses"]))
                if pt.get("inflows") is not None:
                    merged_months[ym]["inflows"] += Decimal(str(pt["inflows"]))
                if pt.get("outflows") is not None:
                    merged_months[ym]["outflows"] += Decimal(str(pt["outflows"]))

        monthly_series = [
            {
                "period": ym,
                "revenue": quantize_money(vals["sales"]) if has_sales_m else None,
                "profit": quantize_money(vals["profit"]) if has_prof_m else None,
                "expenses": quantize_money(vals["expenses"]) if has_exp_m else None,
                "inflows": quantize_money(vals["inflows"]) if has_inf_m else None,
                "outflows": quantize_money(vals["outflows"]) if has_out_m else None,
            }
            for ym, vals in sorted(merged_months.items())
        ]

        merged_years: dict[str, dict[str, Any]] = {}
        for a in analyses:
            for ypt in getattr(a, "yearly_breakdown", None) or []:
                yr_k = str(ypt.get("year") or "")
                if not yr_k:
                    continue
                bucket = merged_years.setdefault(
                    yr_k,
                    {"year": yr_k, "sales": Decimal("0"), "profit": Decimal("0"), "expenses": Decimal("0"), "orders": 0, "_has_sales": False, "_has_profit": False, "_has_exp": False, "_has_ord": False},
                )
                if ypt.get("sales") is not None:
                    bucket["sales"] += Decimal(str(ypt["sales"]))
                    bucket["_has_sales"] = True
                if ypt.get("profit") is not None:
                    bucket["profit"] += Decimal(str(ypt["profit"]))
                    bucket["_has_profit"] = True
                if ypt.get("expenses") is not None:
                    bucket["expenses"] += Decimal(str(ypt["expenses"]))
                    bucket["_has_exp"] = True
                if ypt.get("orders") is not None:
                    bucket["orders"] += int(ypt["orders"])
                    bucket["_has_ord"] = True
        yearly_breakdown = [
            {
                "year": b["year"],
                "sales": quantize_money(b["sales"]) if b["_has_sales"] else None,
                "profit": quantize_money(b["profit"]) if b["_has_profit"] else None,
                "expenses": quantize_money(b["expenses"]) if b["_has_exp"] else None,
                "orders": b["orders"] if b["_has_ord"] else None,
            }
            for _k, b in sorted(merged_years.items())
        ]

        # Keep imported dataset totals stamped in the dataset's own verified/inferred
        # currency (never silently relabeled to a CAD company default or mixed ledger).
        imp_currency = currency
        imp_currency_confirmed = currency_confirmed
        imp_currency_prov = currency_prov
        src_currs = {
            (a.currency or "").strip().upper()
            for a in analyses
            if (a.currency or "").strip()
        }
        if len(src_currs) == 1:
            only_src = next(iter(src_currs))
            src_sample = next(a for a in analyses if (a.currency or "").strip().upper() == only_src)
            if src_sample.currency_provenance != "company_default_unconfirmed":
                imp_currency = only_src
                imp_currency_confirmed = bool(src_sample.currency_confirmed)
                imp_currency_prov = src_sample.currency_provenance

        return {
            "sources": sources_meta,
            "totals": {
                "imported_sales": sales,
                "imported_profit": profit,
                "imported_margin_pct": margin_pct,
                "imported_cogs": cogs,
                "imported_expenses": expenses,
                "imported_taxes": taxes,
                "imported_discounts": discounts,
                "imported_shipping": shipping,
                "imported_refunds": refunds,
                "imported_bank_inflows": bank_in,
                "imported_bank_outflows": bank_out,
                "imported_bank_balance": bank_bal,
                "imported_budget": budget,
                "imported_ar": ar_imp,
                "imported_ap": ap_imp,
                "imported_inventory_value": inv_val,
                "imported_orders_count": orders_total,
                "imported_rows_count": rows_total,
                "imported_duplicate_rows": dup_rows,
                "currency": imp_currency,
                "currency_confirmed": imp_currency_confirmed,
                "currency_provenance": imp_currency_prov,
            },
            "profitability_by_product": analyses[0].profitable_products + analyses[0].loss_making_products if analyses else [],
            "profitability_by_department": analyses[0].department_profitability if analyses else [],
            "segment_breakdown": getattr(analyses[0], "segment_profitability", None) or [] if analyses else [],
            "yearly_breakdown": yearly_breakdown,
            "monthly_series": monthly_series,
        }

    def _compute_confirmed_metrics(
        self,
        *,
        tenant: TenantContext,
        confirmed_txs: list[AccountingTransaction],
        all_confirmed_txs: list[AccountingTransaction],
        confirmed_invs: list[AccountingInvoice],
        proposed_txs: list[AccountingTransaction],
        proposed_invs: list[AccountingInvoice],
        analyses: list[DetectedFinancialDatasetAnalysis],
        now: datetime,
        currency: str,
    ) -> dict[str, Any]:
        has_ledger = len(confirmed_txs) > 0
        has_invoices = len(confirmed_invs) > 0

        def _net_tx_amt(tx: AccountingTransaction) -> Decimal:
            amt = abs(_dec(tx.amount))
            tax = max(Decimal("0"), _dec(tx.tax_amount))
            return max(Decimal("0"), amt - tax) if (tax > Decimal("0") and amt >= tax) else amt

        gross_rev = sum(
            (_net_tx_amt(t) for t in confirmed_txs if t.transaction_type in REVENUE_POSTING_TYPES),
            Decimal("0"),
        )
        rev_reversals = sum(
            (_net_tx_amt(t) for t in confirmed_txs if _is_revenue_reversal(t)),
            Decimal("0"),
        )

        ar_invs = [i for i in confirmed_invs if i.invoice_type == "receivable"]
        ap_invs = [i for i in confirmed_invs if i.invoice_type == "payable"]
        open_ar_rev = sum((_dec(i.remaining_amount) for i in ar_invs), Decimal("0"))
        open_ap_exp = sum((_dec(i.remaining_amount) for i in ap_invs), Decimal("0"))

        posted_revenue_dec = gross_rev - rev_reversals + open_ar_rev

        cogs_txs = [
            t for t in confirmed_txs
            if t.transaction_type in EXPENSE_POSTING_TYPES
            and (t.category or "").lower() in {"cogs", "cost_of_goods_sold", "achats", "inventory_cost", "marchandises"}
        ]
        opex_txs = [
            t for t in confirmed_txs
            if t.transaction_type in EXPENSE_POSTING_TYPES
            and (t.category or "").lower() not in {"cogs", "cost_of_goods_sold", "achats", "inventory_cost", "marchandises"}
        ]
        exp_reversals = sum(
            (_net_tx_amt(t) for t in confirmed_txs if _is_expense_reversal(t)),
            Decimal("0"),
        )

        posted_cogs_dec = sum((_net_tx_amt(t) for t in cogs_txs), Decimal("0"))
        opex_dec = max(Decimal("0"), sum((_net_tx_amt(t) for t in opex_txs), Decimal("0")) - exp_reversals) + open_ap_exp
        total_exp_dec = posted_cogs_dec + opex_dec
        has_ledger = has_ledger or open_ar_rev > Decimal("0") or open_ap_exp > Decimal("0")
        gross_profit_dec = posted_revenue_dec - posted_cogs_dec
        net_profit_dec = posted_revenue_dec - total_exp_dec

        da_tax_int_dec = sum(
            (
                _net_tx_amt(t)
                for t in opex_txs
                if (t.category or "").lower() in {"tax", "taxes", "interest", "interets", "depreciation", "amortization", "amortissement"}
            ),
            Decimal("0"),
        )
        ebitda_dec = net_profit_dec + da_tax_int_dec

        taxes_collected_tx = sum(
            (max(Decimal("0"), _dec(t.tax_amount)) for t in confirmed_txs if t.transaction_type in REVENUE_POSTING_TYPES),
            Decimal("0"),
        )
        taxes_input_tx = sum(
            (max(Decimal("0"), _dec(t.tax_amount)) for t in confirmed_txs if t.transaction_type in EXPENSE_POSTING_TYPES),
            Decimal("0"),
        )
        taxes_tx_dec = taxes_collected_tx - taxes_input_tx
        any_tx_tax = any(abs(t.tax_amount or 0) > 0 for t in confirmed_txs)
        any_inv_tax = any(abs(i.tax_amount or 0) > 0 for i in confirmed_invs)
        taxes_inv_dec = sum((_dec(i.tax_amount) for i in ar_invs), Decimal("0")) - sum(
            (_dec(i.tax_amount) for i in ap_invs), Decimal("0")
        )
        has_tax_evidence = any_tx_tax or any_inv_tax

        def compute_aging(inv_list: list[AccountingInvoice]) -> dict[str, float]:
            buckets = {"0_30": Decimal("0"), "31_60": Decimal("0"), "61_90": Decimal("0"), "90_plus": Decimal("0")}
            for inv in inv_list:
                rem = _dec(inv.remaining_amount)
                if rem <= Decimal("0.005"):
                    continue
                due = inv.due_date if inv.due_date.tzinfo else inv.due_date.replace(tzinfo=timezone.utc)
                days_past = max(0, (now - due).days)
                if days_past <= 30:
                    buckets["0_30"] += rem
                elif days_past <= 60:
                    buckets["31_60"] += rem
                elif days_past <= 90:
                    buckets["61_90"] += rem
                else:
                    buckets["90_plus"] += rem
            return {k: quantize_money(v) for k, v in buckets.items()}

        ar_aging = compute_aging(ar_invs)
        ap_aging = compute_aging(ap_invs)
        ar_total_dec = sum((_dec(i.remaining_amount) for i in ar_invs), Decimal("0"))
        ap_total_dec = sum((_dec(i.remaining_amount) for i in ap_invs), Decimal("0"))

        paid_invs_count = sum(1 for i in confirmed_invs if i.status == "paid" or i.remaining_amount <= 0.005)
        unpaid_invs_count = sum(1 for i in confirmed_invs if i.status != "paid" and i.remaining_amount > 0.005)
        overdue_invs_count = sum(
            1
            for i in confirmed_invs
            if i.status != "paid"
            and i.remaining_amount > 0.005
            and (i.due_date if i.due_date.tzinfo else i.due_date.replace(tzinfo=timezone.utc)) < now
        )

        # Upcoming / overdue maturities
        maturities = []
        for i in sorted(
            [inv for inv in confirmed_invs if inv.remaining_amount > 0.005],
            key=lambda item: item.due_date,
        )[:15]:
            due_utc = i.due_date if i.due_date.tzinfo else i.due_date.replace(tzinfo=timezone.utc)
            maturities.append({
                "invoice_id": str(i.id),
                "invoice_number": i.invoice_number,
                "party_name": i.party_name,
                "invoice_type": i.invoice_type,
                "due_date": due_utc.date().isoformat(),
                "days_until_due": (due_utc - now).days,
                "remaining_amount": quantize_money(i.remaining_amount),
                "currency": i.currency or currency,
            })

        # DSO & DPO (only when confirmed AR/AP AND positive denominator exist)
        dso_days: float | None = None
        if ar_invs and posted_revenue_dec > Decimal("0"):
            dates = [t.transaction_date for t in confirmed_txs if t.transaction_type in REVENUE_POSTING_TYPES]
            span_days = max(30, (max(dates) - min(dates)).days + 1) if len(dates) >= 2 else 365
            dso_days = quantize_pct((ar_total_dec / posted_revenue_dec) * Decimal(span_days))

        dpo_days: float | None = None
        denom_ap = posted_cogs_dec if posted_cogs_dec > Decimal("0") else total_exp_dec
        if ap_invs and denom_ap > Decimal("0"):
            dates = [t.transaction_date for t in confirmed_txs if t.transaction_type in EXPENSE_POSTING_TYPES]
            span_days = max(30, (max(dates) - min(dates)).days + 1) if len(dates) >= 2 else 365
            dpo_days = quantize_pct((ap_total_dec / denom_ap) * Decimal(span_days))

        # Monthly ledger series & Revenue growth (net of taxes to match Financial Statements).
        # Exclude aggregated multi-period dataset summary rows and incomplete current UTC months
        # so an import dump (e.g. a whole historical dataset dated on the 1st of a month) never
        # produces a distorted MoM percentage like -94.7%.
        monthly_rev: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_exp: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        monthly_rev_comparable: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        for t in all_confirmed_txs:
            ym = f"{t.transaction_date.year:04d}-{t.transaction_date.month:02d}"
            is_agg = _is_aggregated_dataset_summary(t)
            if t.transaction_type in REVENUE_POSTING_TYPES:
                monthly_rev[ym] += _net_tx_amt(t)
                if not is_agg:
                    monthly_rev_comparable[ym] += _net_tx_amt(t)
            elif t.transaction_type in EXPENSE_POSTING_TYPES:
                monthly_exp[ym] += _net_tx_amt(t)
        sorted_months = sorted(set(monthly_rev) | set(monthly_exp))
        monthly_series = [
            {
                "period": ym,
                "revenue": quantize_money(monthly_rev[ym]),
                "expenses": quantize_money(monthly_exp[ym]),
                "profit": quantize_money(monthly_rev[ym] - monthly_exp[ym]),
            }
            for ym in sorted_months
        ]

        now_utc = datetime.now(timezone.utc)
        current_ym = f"{now_utc.year:04d}-{now_utc.month:02d}"
        rev_growth_pct: float | None = None
        growth_note_fr: str | None = None
        growth_note_en: str | None = None
        comparable_months = sorted(m for m in monthly_rev_comparable if m < current_ym)
        if len(comparable_months) >= 2:
            last_k = comparable_months[-1]
            prev_k = comparable_months[-2]
            last_m = monthly_rev_comparable[last_k]
            prev_m = monthly_rev_comparable[prev_k]
            if prev_m > Decimal("0"):
                rev_growth_pct = quantize_pct(((last_m - prev_m) / prev_m) * Decimal("100"))
                growth_note_fr = f"Comparaison {prev_k} → {last_k} (mois complets hors synthèses d'import)."
                growth_note_en = f"Comparison {prev_k} → {last_k} (full months excluding import summaries)."
        elif any(_is_aggregated_dataset_summary(t) for t in all_confirmed_txs):
            growth_note_fr = "Croissance indisponible : la source contient une écriture de synthèse agrégée ou un mois incomplet."
            growth_note_en = "Growth unavailable: source contains an aggregated summary entry or an incomplete month."
        elif analyses and len(analyses[0].monthly_series) >= 2:
            m_ser = [row for row in analyses[0].monthly_series if str(row.get("period") or "") < current_ym]
            if len(m_ser) >= 2 and m_ser[-1].get("sales") is not None and m_ser[-2].get("sales") and m_ser[-2]["sales"] > 0:
                c_s = Decimal(str(m_ser[-1]["sales"]))
                p_s = Decimal(str(m_ser[-2]["sales"]))
                rev_growth_pct = quantize_pct(((c_s - p_s) / p_s) * Decimal("100"))
                growth_note_fr = f"Comparaison analytique {m_ser[-2].get('period')} → {m_ser[-1].get('period')} (mois complets)."
                growth_note_en = f"Analytical comparison {m_ser[-2].get('period')} → {m_ser[-1].get('period')} (full months)."
        elif current_ym in monthly_rev:
            growth_note_fr = "Période en cours incomplète — comparaison mois sur mois suspendue."
            growth_note_en = "Current month incomplete — MoM comparison withheld."

        # Non-destructive audit detection of confirmed aggregated dataset summary rows
        # (never auto-deletes confirmed ledger rows; guides CPA/owner to traceable reclassification).
        imported_summary_audit_warnings: list[dict[str, Any]] = []
        has_confirmed_cogs_or_exp = len(cogs_txs) > 0 or total_exp_dec > Decimal("0")
        for t in confirmed_txs:
            if _is_aggregated_dataset_summary(t) and t.transaction_type in REVENUE_POSTING_TYPES:
                missing_cogs = not has_confirmed_cogs_or_exp
                imported_summary_audit_warnings.append({
                    "transaction_id": str(t.id),
                    "description": t.description,
                    "amount": quantize_money(_dec(t.amount)),
                    "currency": t.currency,
                    "transaction_date": t.transaction_date.date().isoformat() if t.transaction_date else None,
                    "source_module": t.source_module,
                    "missing_cogs": missing_cogs,
                    "reason_fr": (
                        "Écriture de synthèse issue d'un import confirmée sans coût des ventes ni dépenses associées. "
                        "Le résultat net ne reflète donc pas le bénéfice commercial réel. Utilisez le reclassement audité "
                        "pour corriger sans supprimer l'historique."
                        if missing_cogs
                        else "Écriture de synthèse agrégée issue d'un import de jeu de données (non détaillée par commande)."
                    ),
                    "reason_en": (
                        "Aggregated dataset-import revenue entry confirmed without matching COGS or expenses. "
                        "Net income therefore does not reflect true commercial profit. Use audited reclassification "
                        "to adjust without deleting history."
                        if missing_cogs
                        else "Aggregated dataset-import summary entry (not broken down per individual order)."
                    ),
                })

        # Cash flow & forecasts: strictly compute from real cash/bank/payment settlements,
        # NEVER treating un-reconciled accrued revenue as available cash balance!
        cash_txs = [t for t in confirmed_txs if _is_cash_settlement_tx(t)]
        has_cash_evidence = len(cash_txs) > 0
        cash_rev_gross = sum(
            (_dec(t.amount) for t in cash_txs if t.transaction_type in REVENUE_POSTING_TYPES),
            Decimal("0"),
        )
        cash_rev_rev = sum(
            (_dec(t.amount) for t in cash_txs if _is_revenue_reversal(t)),
            Decimal("0"),
        )
        cash_exp_dec = sum(
            (_dec(t.amount) for t in cash_txs if t.transaction_type in EXPENSE_POSTING_TYPES),
            Decimal("0"),
        ) - sum(
            (_dec(t.amount) for t in cash_txs if _is_expense_reversal(t)),
            Decimal("0"),
        )
        cash_in_dec = max(Decimal("0"), cash_rev_gross - cash_rev_rev)
        cash_out_dec = max(Decimal("0"), cash_exp_dec)
        net_cash_dec = cash_in_dec - cash_out_dec

        forecast_30: float | None = None
        forecast_60: float | None = None
        forecast_90: float | None = None
        if len(all_confirmed_txs) >= 6 and len(sorted_months) >= 2:
            intel = AccountingIntelligenceService(self._db)
            f30 = intel.get_cash_flow_forecast(tenant.company_id, horizon_days=30)
            f60 = intel.get_cash_flow_forecast(tenant.company_id, horizon_days=60)
            f90 = intel.get_cash_flow_forecast(tenant.company_id, horizon_days=90)
            forecast_30 = f30.get("projected_final_balance")
            forecast_60 = f60.get("projected_final_balance")
            forecast_90 = f90.get("projected_final_balance")

        # Liquidity ratios & Working capital (only when current liabilities > 0 or both AR & AP exist)
        inv_asset = sum(
            (a.inventory_value_total for a in analyses if a.inventory_value_total is not None),
            Decimal("0"),
        )
        has_cash_or_ar = has_cash_evidence or bool(ar_invs)
        has_ap = bool(ap_invs)
        current_assets = (max(Decimal("0"), net_cash_dec) if has_cash_evidence else Decimal("0")) + ar_total_dec + inv_asset
        current_liabilities = ap_total_dec + max(Decimal("0"), taxes_tx_dec)

        working_capital: float | None = None
        if has_cash_or_ar and has_ap:
            working_capital = quantize_money(current_assets - current_liabilities)

        current_ratio: float | None = None
        quick_ratio: float | None = None
        if has_cash_or_ar and current_liabilities > Decimal("0"):
            current_ratio = quantize_pct(current_assets / current_liabilities)
            quick_ratio = quantize_pct((max(Decimal("0"), net_cash_dec) + ar_total_dec) / current_liabilities)

        # Budget variance (only when configured in policy or imported budget column exists)
        policy = self._db.scalar(
            select(AccountingTenantPolicy).where(AccountingTenantPolicy.company_id == tenant.company_id)
        )
        configured_budget = None
        if policy and isinstance(policy.extra_config, dict):
            configured_budget = parse_decimal_amount((policy.extra_config.get("budgets") or {}).get("revenue_target"))
        imported_budget = next((a.budget_total for a in analyses if a.budget_total is not None), None)
        budget_target = configured_budget if configured_budget is not None else imported_budget
        actual_for_budget = posted_revenue_dec if has_ledger else (analyses[0].sales_total if analyses and analyses[0].sales_total is not None else None)
        budget_variance: float | None = None
        if budget_target is not None and actual_for_budget is not None:
            budget_variance = quantize_money(actual_for_budget - budget_target)

        # Control metrics
        dup_invoices = sum(1 for i in confirmed_invs + proposed_invs if i.duplicate_warning)
        dup_rows = sum(a.duplicate_rows_count for a in analyses)
        total_dups = dup_invoices + dup_rows

        anomalies_count: int | None = None
        if len(opex_txs) >= 5:
            intel = AccountingIntelligenceService(self._db)
            anom_res = intel.get_expense_anomalies(tenant.company_id, include_payroll=False)
            anomalies_count = int(anom_res.get("anomalies_count") or 0)

        uncategorized_count = sum(
            1 for t in confirmed_txs + proposed_txs
            if not t.category or t.category.strip().lower() in {"other", "uncategorized", "non_categorise", "unknown"}
        )
        unreconciled_count = sum(
            1 for t in confirmed_txs
            if t.accounting_status != "reconciled" and t.status != "reconciled"
        )

        # Department & Product profitability from confirmed ledger if present
        dept_ledger: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        for t in confirmed_txs:
            raw_dept = (t.extra_data or {}).get("department")
            if raw_dept:
                dept = str(raw_dept).strip()
            else:
                raw_cat = str(t.category or "").strip()
                dept = raw_cat.replace("_", " ").title() if raw_cat else ""
            if dept:
                sign = Decimal("1") if t.transaction_type in REVENUE_POSTING_TYPES else Decimal("-1")
                dept_ledger[dept] += sign * _net_tx_amt(t)
        dept_prof = [
            {"department": k, "net_amount": quantize_money(v)}
            for k, v in sorted(dept_ledger.items(), key=lambda kv: abs(kv[1]), reverse=True)[:12]
        ] if dept_ledger else []

        # Multi-entity check (authorized memberships or dataset entities)
        authorized_entities_count = 0
        if tenant.user_id is not None:
            authorized_entities_count = len(
                self._db.scalars(
                    select(CompanyMembership.company_id).where(
                        CompanyMembership.user_id == tenant.user_id,
                        CompanyMembership.is_active.is_(True),
                    )
                ).all()
            )
        dataset_entities = sorted({ent for a in analyses for ent in a.distinct_entities})
        multi_entity_count = max(authorized_entities_count, len(dataset_entities))

        proposed_rev = quantize_money(
            sum((_dec(t.amount) for t in proposed_txs if t.transaction_type in REVENUE_POSTING_TYPES), Decimal("0"))
            + sum((_dec(i.total_amount) for i in proposed_invs if i.invoice_type == "receivable"), Decimal("0"))
        )
        proposed_exp = quantize_money(
            sum((_dec(t.amount) for t in proposed_txs if t.transaction_type in EXPENSE_POSTING_TYPES), Decimal("0"))
            + sum((_dec(i.total_amount) for i in proposed_invs if i.invoice_type == "payable"), Decimal("0"))
        )

        return {
            "has_ledger": has_ledger,
            "has_cash_evidence": has_cash_evidence,
            "has_cogs": len(cogs_txs) > 0,
            "has_invoices": has_invoices,
            "has_ar": len(ar_invs) > 0,
            "has_ap": len(ap_invs) > 0,
            "has_tax_evidence": has_tax_evidence,
            "confirmed_tx_count": len(confirmed_txs),
            "confirmed_inv_count": len(confirmed_invs),
            "proposed_revenue": proposed_rev,
            "proposed_expenses": proposed_exp,
            "ar_aging": ar_aging,
            "ap_aging": ap_aging,
            "payment_maturities": maturities,
            "monthly_series": monthly_series,
            "growth_comparison_note_fr": growth_note_fr,
            "growth_comparison_note_en": growth_note_en,
            "imported_summary_audit_warnings": imported_summary_audit_warnings,
            "incomplete_cogs_warning": bool(imported_summary_audit_warnings and not has_confirmed_cogs_or_exp),
            "profitability_by_product": [],
            "profitability_by_department": dept_prof,
            "totals": {
                "posted_revenue": quantize_money(posted_revenue_dec) if has_ledger else None,
                "posted_cogs": quantize_money(posted_cogs_dec) if len(cogs_txs) > 0 else None,
                "operating_expenses": quantize_money(opex_dec) if (has_ledger and opex_dec > Decimal("0")) else None,
                "total_expenses": quantize_money(total_exp_dec) if (has_ledger and total_exp_dec > Decimal("0")) else None,
                "gross_profit": quantize_money(gross_profit_dec) if (has_ledger and len(cogs_txs) > 0) else None,
                "net_profit": quantize_money(net_profit_dec) if has_ledger else None,
                "gross_margin_pct": (
                    quantize_pct((gross_profit_dec / posted_revenue_dec) * Decimal("100"))
                    if (has_ledger and len(cogs_txs) > 0 and posted_revenue_dec > Decimal("0"))
                    else None
                ),
                "net_margin_pct": (
                    quantize_pct((net_profit_dec / posted_revenue_dec) * Decimal("100"))
                    if (has_ledger and posted_revenue_dec > Decimal("0") and total_exp_dec > Decimal("0"))
                    else None
                ),
                "ebitda": quantize_money(ebitda_dec) if (has_ledger and (total_exp_dec > Decimal("0") or da_tax_int_dec > Decimal("0"))) else None,
                "revenue_growth_pct": rev_growth_pct,
                "cash_inflows": quantize_money(cash_in_dec) if has_cash_evidence else None,
                "cash_outflows": quantize_money(cash_out_dec) if has_cash_evidence else None,
                "net_cash_flow": quantize_money(net_cash_dec) if has_cash_evidence else None,
                "working_capital": working_capital,
                "current_ratio": current_ratio,
                "quick_ratio": quick_ratio,
                "cash_forecast_30d": forecast_30,
                "cash_forecast_60d": forecast_60,
                "cash_forecast_90d": forecast_90,
                "ar_total": quantize_money(ar_total_dec) if ar_invs else None,
                "ap_total": quantize_money(ap_total_dec) if ap_invs else None,
                "paid_invoices": paid_invs_count if has_invoices else None,
                "unpaid_invoices": unpaid_invs_count if has_invoices else None,
                "overdue_invoices": overdue_invs_count if has_invoices else None,
                "dso_days": dso_days,
                "dpo_days": dpo_days,
                "budget_variance": budget_variance,
                "taxes_known": quantize_money(taxes_tx_dec if any_tx_tax else taxes_inv_dec) if has_tax_evidence else None,
                "duplicates_detected": total_dups if (has_invoices or analyses) else None,
                "anomalies_detected": anomalies_count,
                "uncategorized_transactions": uncategorized_count if (has_ledger or proposed_txs) else None,
                "pending_validation": (len(proposed_txs) + len(proposed_invs)) if (proposed_txs or proposed_invs or has_ledger or has_invoices) else None,
                "pending_reconciliation": unreconciled_count if has_ledger else None,
                "multi_entity_consolidation": multi_entity_count if multi_entity_count >= 2 else None,
            },
        }

    def _build_kpi_cards(
        self,
        *,
        scope_empty: bool,
        source_context: dict[str, Any],
        imported: dict[str, Any],
        ledger: dict[str, Any],
        analyses: list[DetectedFinancialDatasetAnalysis],
        currency: str,
        currency_confirmed: bool,
        currency_prov: str,
        context_profile: Mapping[str, Any] | None = None,
        headline: Mapping[str, Any] | None = None,
    ) -> list[DynamicKPICard]:
        imp = imported["totals"]
        led = ledger["totals"]
        headline_values = headline or {}
        src_name = source_context.get("name") or (analyses[0].dataset_name if analyses else "Source active")
        curr_note_fr = (
            f"Devise confirmée ({currency})"
            if currency_confirmed
            else f"Devise non spécifiée dans le fichier (affichage selon profil {currency})"
        )
        curr_note_en = (
            f"Confirmed currency ({currency})"
            if currency_confirmed
            else f"Currency unspecified in file (displayed in profile {currency})"
        )

        has_confirmed_rev = led.get("posted_revenue") is not None
        no_confirmed_expenses = (
            has_confirmed_rev
            and (led.get("total_expenses") or 0) == 0
            and (led.get("operating_expenses") or 0) == 0
            and (led.get("posted_cogs") or 0) == 0
        )
        ctx = context_profile or {}
        ctx_kind = str(ctx.get("context_kind") or "commercial_sales")
        pending_count_val = int(led.get("pending_validation") or 0)
        if has_confirmed_rev:
            _priority_map: dict[str, int] = {
                "posted_revenue": 1,
                "total_expenses": 2,
                "net_profit": 22 if no_confirmed_expenses else 3,
                "taxes_known": 4,
                "cash_balance": 5,
                "ar_total": 6,
                "ap_total": 7,
                "overdue_invoices": 8,
                "pending_validation": 9 if pending_count_val > 0 else 25,
                "operating_expenses": 14,
                "imported_sales": 16,
                "imported_profit": 17,
                "imported_margin_pct": 18,
                "imported_cogs": 19,
                "unpaid_invoices": 20,
                "gross_profit": 23,
                "gross_margin_pct": 24,
                "net_margin_pct": 26 if no_confirmed_expenses else 21,
                "revenue_growth_pct": 27,
                "net_cash_flow": 28,
                "working_capital": 29,
                "cash_forecast_30d": 30,
                "ebitda": 31,
            }
        else:
            _priority_map = {
                "cash_balance": 1,
                "cash_inflows": 2 if ctx_kind == "bank_cashflow" else 12,
                "cash_outflows": 3 if ctx_kind == "bank_cashflow" else 13,
                "net_cash_flow": 4 if ctx_kind == "bank_cashflow" else 14,
                "imported_sales": 2,
                "operating_expenses": 2 if ctx_kind in {"supplier_expenses", "payroll"} else 3,
                "imported_profit": 4,
                "imported_margin_pct": 5,
                "overdue_invoices": 6,
                "imported_cogs": 7,
                "ar_total": 8,
                "ap_total": 9,
                "taxes_known": 10,
                "pending_validation": 11 if pending_count_val > 0 else 25,
                "unpaid_invoices": 15,
                "posted_revenue": 16,
                "total_expenses": 17,
                "net_profit": 18,
            }
        _action_map: dict[str, dict[str, Any]] = {
            "imported_sales": {"tab": "overview", "section": "chart", "label_fr": "Voir l'évolution", "label_en": "View trend"},
            "imported_cogs": {"tab": "overview", "section": "chart", "label_fr": "Voir l'évolution", "label_en": "View trend"},
            "imported_profit": {"tab": "overview", "section": "profitability", "label_fr": "Voir la rentabilité", "label_en": "View profitability"},
            "imported_margin_pct": {"tab": "overview", "section": "profitability", "label_fr": "Voir la rentabilité", "label_en": "View profitability"},
            "revenue_growth_pct": {"tab": "overview", "section": "chart", "label_fr": "Voir l'évolution", "label_en": "View trend"},
            "posted_revenue": {"tab": "ledger", "section": "income_statement", "label_fr": "Voir au Grand Livre", "label_en": "Open General Ledger"},
            "posted_cogs": {"tab": "ledger", "section": "income_statement", "label_fr": "Voir au Grand Livre", "label_en": "Open General Ledger"},
            "total_expenses": {"tab": "ledger", "section": "income_statement", "label_fr": "Voir les charges", "label_en": "View expenses"},
            "operating_expenses": {"tab": "ledger", "section": "income_statement", "label_fr": "Voir les charges", "label_en": "View expenses"},
            "gross_profit": {"tab": "ledger", "section": "income_statement", "label_fr": "État des résultats", "label_en": "Income Statement"},
            "net_profit": {"tab": "ledger", "section": "income_statement", "label_fr": "État des résultats", "label_en": "Income Statement"},
            "gross_margin_pct": {"tab": "ledger", "section": "income_statement", "label_fr": "État des résultats", "label_en": "Income Statement"},
            "net_margin_pct": {"tab": "ledger", "section": "income_statement", "label_fr": "État des résultats", "label_en": "Income Statement"},
            "ebitda": {"tab": "ledger", "section": "income_statement", "label_fr": "État des résultats", "label_en": "Income Statement"},
            "cash_balance": {"tab": "audit", "section": "cashflow", "label_fr": "Voir la trésorerie", "label_en": "View cash flow"},
            "cash_inflows": {"tab": "audit", "section": "cashflow", "label_fr": "Voir la trésorerie", "label_en": "View cash flow"},
            "cash_outflows": {"tab": "audit", "section": "cashflow", "label_fr": "Voir la trésorerie", "label_en": "View cash flow"},
            "net_cash_flow": {"tab": "audit", "section": "cashflow", "label_fr": "Voir la trésorerie", "label_en": "View cash flow"},
            "working_capital": {"tab": "audit", "section": "cashflow", "label_fr": "Voir la trésorerie", "label_en": "View cash flow"},
            "current_ratio": {"tab": "audit", "section": "cashflow", "label_fr": "Voir la liquidité", "label_en": "View liquidity"},
            "quick_ratio": {"tab": "audit", "section": "cashflow", "label_fr": "Voir la liquidité", "label_en": "View liquidity"},
            "cash_forecast_30d": {"tab": "audit", "section": "cashflow", "label_fr": "Voir prévisions", "label_en": "View forecasts"},
            "cash_forecast_60d": {"tab": "audit", "section": "cashflow", "label_fr": "Voir prévisions", "label_en": "View forecasts"},
            "cash_forecast_90d": {"tab": "audit", "section": "cashflow", "label_fr": "Voir prévisions", "label_en": "View forecasts"},
            "ar_total": {"tab": "invoices", "filter": "receivable", "label_fr": "Voir clients (AR)", "label_en": "View AR invoices"},
            "ap_total": {"tab": "invoices", "filter": "payable", "label_fr": "Voir fournisseurs (AP)", "label_en": "View AP bills"},
            "paid_invoices": {"tab": "invoices", "filter": "all", "label_fr": "Voir les factures", "label_en": "View invoices"},
            "unpaid_invoices": {"tab": "invoices", "filter": "all", "label_fr": "Voir impayées", "label_en": "View unpaid"},
            "overdue_invoices": {"tab": "invoices", "filter": "overdue", "label_fr": "Voir en retard", "label_en": "View overdue"},
            "dso_days": {"tab": "invoices", "filter": "receivable", "label_fr": "Voir créances AR", "label_en": "View receivables"},
            "dpo_days": {"tab": "invoices", "filter": "payable", "label_fr": "Voir dettes AP", "label_en": "View payables"},
            "pending_validation": {"tab": "pending", "label_fr": "Valider maintenant", "label_en": "Review queue"},
            "taxes_known": {"tab": "ledger", "section": "trial_balance", "label_fr": "Voir taxes & balance", "label_en": "View taxes & TB"},
            "budget_variance": {"tab": "audit", "label_fr": "Ouvrir l'audit", "label_en": "Open audit"},
            "duplicates_detected": {"tab": "audit", "label_fr": "Inspecter doublons", "label_en": "Inspect duplicates"},
            "anomalies_detected": {"tab": "audit", "label_fr": "Voir anomalies", "label_en": "View anomalies"},
            "uncategorized_transactions": {"tab": "transactions", "label_fr": "Catégoriser", "label_en": "Categorize"},
            "pending_reconciliation": {"tab": "ledger", "section": "reconciliation", "label_fr": "Rapprocher", "label_en": "Reconcile"},
            "multi_entity_consolidation": {"tab": "audit", "label_fr": "Voir entités", "label_en": "View entities"},
        }
        primary_prov = dict(analyses[0].provenance_details) if (analyses and analyses[0].provenance_details) else None

        def card(
            key: str,
            category: str,
            tier: str,
            label_fr: str,
            label_en: str,
            unit: str,
            val: float | int | None,
            *,
            formula_fr: str,
            formula_en: str,
            prov_fr: str,
            prov_en: str,
            unavail_fr: str,
            unavail_en: str,
            tiers: list[str],
            badge_fr: str | None = None,
            badge_en: str | None = None,
            sub_fr: str | None = None,
            sub_en: str | None = None,
            is_estimate: bool = False,
        ) -> DynamicKPICard:
            calc = (not scope_empty) and (val is not None)
            return DynamicKPICard(
                key=key,
                category=category,
                epistemological_tier=tier,
                label_fr=label_fr,
                label_en=label_en,
                unit=unit,
                calculable=calc,
                visible=calc,
                value=val if calc else None,
                currency=currency if unit == "currency" else None,
                currency_confirmed=currency_confirmed,
                currency_provenance=currency_prov,
                formula_fr=formula_fr,
                formula_en=formula_en,
                provenance_fr=f"{prov_fr} · {curr_note_fr}" if unit == "currency" else prov_fr,
                provenance_en=f"{prov_en} · {curr_note_en}" if unit == "currency" else prov_en,
                unavailable_reason_fr=(
                    "Aucune source de données n'est actuellement sélectionnée."
                    if scope_empty
                    else unavail_fr
                ),
                unavailable_reason_en=(
                    "No data source is currently selected."
                    if scope_empty
                    else unavail_en
                ),
                enterprise_tiers=tiers,
                is_estimate=is_estimate,
                badge_fr=badge_fr,
                badge_en=badge_en,
                sub_value_fr=sub_fr,
                sub_value_en=sub_en,
                priority_rank=_priority_map.get(key, 40),
                action_target=_action_map.get(key),
                provenance_details=(
                    primary_prov
                    if tier in {"imported_financials", "detected_analysis"} and primary_prov
                    else {
                        "adapter": "confirmed_ledger" if tier == "confirmed_accounting" else "governance_queue",
                        "source_name": src_name,
                        "confirmed_tx_count": ledger["confirmed_tx_count"],
                        "confirmed_inv_count": ledger["confirmed_inv_count"],
                    }
                ),
            )

        imp_sales = imp.get("imported_sales")
        imp_profit = imp.get("imported_profit")
        imp_margin = imp.get("imported_margin_pct")
        imp_cogs = imp.get("imported_cogs")
        imp_orders = imp.get("imported_orders_count")
        imp_bank_bal = imp.get("imported_bank_balance")
        imp_bank_in = imp.get("imported_bank_inflows")
        imp_bank_out = imp.get("imported_bank_outflows")
        imp_taxes = imp.get("imported_taxes")

        has_cash_evidence = bool(ledger.get("has_cash_evidence"))
        cash_bal_val = headline_values.get("cash") if "cash" in headline_values else (
            led.get("net_cash_flow") if has_cash_evidence else None
        )
        cash_in_val = led.get("cash_inflows") if has_cash_evidence else imp_bank_in
        cash_out_val = led.get("cash_outflows") if has_cash_evidence else imp_bank_out
        net_cf_val = (
            led.get("net_cash_flow")
            if has_cash_evidence
            else (
                quantize_money(Decimal(str(imp_bank_in)) - Decimal(str(imp_bank_out)))
                if imp_bank_in is not None and imp_bank_out is not None
                else None
            )
        )
        taxes_val = led.get("taxes_known") if led.get("taxes_known") is not None else imp_taxes

        imp_sales_label_fr = str(ctx.get("kpi_primary_label_fr") or "Ventes commerciales importées")
        imp_sales_label_en = str(ctx.get("kpi_primary_label_en") or "Imported Commercial Sales")
        imp_sales_formula_fr = str(
            ctx.get("kpi_primary_formula_fr")
            or "Somme exacte de la colonne de ventes détectée dans la source sélectionnée (non comptabilisée d'office)."
        )
        imp_sales_formula_en = str(
            ctx.get("kpi_primary_formula_en")
            or "Exact sum of the detected sales column in the selected source (not auto-posted to ledger)."
        )
        imp_sales_badge_fr = str(ctx.get("kpi_primary_badge_fr") or "Importé · Non comptabilisé")
        imp_sales_badge_en = str(ctx.get("kpi_primary_badge_en") or "Imported · Unposted")
        imp_sales_sub_fr = ctx.get("kpi_primary_sub_fr") or (f"{imp_orders} commandes détectées" if imp_orders is not None else None)
        imp_sales_sub_en = ctx.get("kpi_primary_sub_en") or (f"{imp_orders} orders detected" if imp_orders is not None else None)

        imp_ar_raw = imp.get("imported_ar")
        ar_duplicates_primary_billing = (
            not ledger["has_ar"]
            and imp_ar_raw is not None
            and imp_sales is not None
            and abs(Decimal(str(imp_ar_raw)) - Decimal(str(imp_sales))) <= Decimal("0.01")
        )
        ar_card_val = led.get("ar_total") if ledger["has_ar"] else (None if ar_duplicates_primary_billing else imp_ar_raw)

        opex_is_imported = led.get("operating_expenses") is None and imp.get("imported_expenses") is not None
        opex_label_fr = (
            "Masse salariale importée"
            if opex_is_imported and ctx_kind == "payroll"
            else ("Charges / Achats importés" if opex_is_imported else "Dépenses opérationnelles")
        )
        opex_label_en = (
            "Imported Payroll"
            if opex_is_imported and ctx_kind == "payroll"
            else ("Imported Expenses & Purchases" if opex_is_imported else "Operating Expenses")
        )

        return [
            # --- TIER 1: IMPORTED FINANCIAL DATA (Separated from Posted Accounting!) ---
            card(
                "imported_sales",
                "financial_performance",
                "imported_financials",
                imp_sales_label_fr,
                imp_sales_label_en,
                "currency",
                imp_sales,
                formula_fr=imp_sales_formula_fr,
                formula_en=imp_sales_formula_en,
                prov_fr=f"Source importée « {src_name} »" + (f" ({imp_orders} pièce{'s' if imp_orders > 1 else ''})" if imp_orders and ctx_kind in {"pretax_billing", "customer_invoices"} else (f" ({imp_orders} commandes)" if imp_orders else "")),
                prov_en=f"Imported source '{src_name}'" + (f" ({imp_orders} doc{'s' if imp_orders > 1 else ''})" if imp_orders and ctx_kind in {"pretax_billing", "customer_invoices"} else (f" ({imp_orders} orders)" if imp_orders else "")),
                unavail_fr="Aucune colonne de ventes ou de facturation client détectée dans le fichier sélectionné.",
                unavail_en="No sales or customer billing column detected in the selected file.",
                tiers=["small", "medium", "large"],
                badge_fr=imp_sales_badge_fr,
                badge_en=imp_sales_badge_en,
                sub_fr=imp_sales_sub_fr,
                sub_en=imp_sales_sub_en,
            ),
            card(
                "imported_cogs",
                "financial_performance",
                "imported_financials",
                "Coût des ventes importé",
                "Imported Cost of Sales",
                "currency",
                imp_cogs,
                formula_fr="Somme de la colonne coût / CMV (ou coût unitaire × quantité) de la source importée.",
                formula_en="Sum of the cost / COGS column (or unit cost × quantity) from the imported source.",
                prov_fr=f"Source importée « {src_name} »",
                prov_en=f"Imported source '{src_name}'",
                unavail_fr="Aucune colonne de coût d'achat ou CMV explicite dans la source sélectionnée.",
                unavail_en="No explicit purchase cost or COGS column in the selected source.",
                tiers=["medium", "large"],
                badge_fr="Importé",
                badge_en="Imported",
            ),
            card(
                "imported_profit",
                "financial_performance",
                "confirmed_accounting",
                "Profit commercial importé",
                "Imported Commercial Profit",
                "currency",
                headline_values.get("imported_profit") if "imported_profit" in headline_values else None,
                formula_fr="Profit des écritures d'import confirmées au grand livre (colonne Profit postée, ou revenus d'import − CMV d'import) pour la période sélectionnée.",
                formula_en="Profit of confirmed import ledger entries (posted Profit amount, or imported revenue − imported COGS) for the selected period.",
                prov_fr=f"Grand livre confirmé ({ledger['confirmed_tx_count']} écritures)",
                prov_en=f"Confirmed general ledger ({ledger['confirmed_tx_count']} entries)",
                unavail_fr="Aucune écriture de profit importé confirmée au grand livre pour cette entreprise, cette source et cette période.",
                unavail_en="No confirmed imported-profit ledger entry for this company, source, and period.",
                tiers=["small", "medium", "large"],
                badge_fr="Comptabilisé",
                badge_en="Posted",
            ),
            card(
                "imported_margin_pct",
                "financial_performance",
                "imported_financials",
                "Marge commerciale importée",
                "Imported Commercial Margin",
                "percent",
                imp_margin,
                formula_fr="(Profit commercial détecté ÷ Ventes commerciales importées) × 100",
                formula_en="(Detected commercial profit ÷ Imported commercial sales) × 100",
                prov_fr=f"Calculé sur « {src_name} »",
                prov_en=f"Computed from '{src_name}'",
                unavail_fr="Nécessite à la fois une colonne Ventes (> 0) et une colonne Profit dans la source.",
                unavail_en="Requires both a positive Sales column and a Profit column in the source.",
                tiers=["small", "medium", "large"],
                badge_fr="Analysé · Source",
                badge_en="Analyzed · Source",
            ),
            # --- TIER 4: CONFIRMED LEDGER PERFORMANCE ---
            card(
                "posted_revenue",
                "financial_performance",
                "confirmed_accounting",
                "Revenus comptabilisés",
                "Posted Accounting Revenue",
                "currency",
                headline_values.get("revenue") if "revenue" in headline_values else led.get("posted_revenue"),
                formula_fr="Somme des écritures de produits approuvées et postées au grand livre − avoirs/remboursements.",
                formula_en="Sum of approved revenue entries posted to the general ledger − credit notes/refunds.",
                prov_fr=f"Grand livre confirmé ({ledger['confirmed_tx_count']} écritures)",
                prov_en=f"Confirmed general ledger ({ledger['confirmed_tx_count']} entries)",
                unavail_fr="Aucune écriture comptable de revenu approuvée pour cette source (les ventes CSV brutes ne sont jamais comptabilisées automatiquement).",
                unavail_en="No approved revenue ledger entry for this source (raw CSV sales are never auto-posted).",
                tiers=["small", "medium", "large"],
                badge_fr="Comptabilisé",
                badge_en="Posted",
            ),
            card(
                "posted_cogs",
                "financial_performance",
                "confirmed_accounting",
                "CMV comptabilisé",
                "Posted COGS",
                "currency",
                led.get("posted_cogs"),
                formula_fr="Somme des écritures confirmées de catégorie Coût des marchandises vendues (CMV).",
                formula_en="Sum of confirmed Cost of Goods Sold (COGS) ledger entries.",
                prov_fr="Grand livre confirmé",
                prov_en="Confirmed general ledger",
                unavail_fr="Aucune écriture CMV confirmée au grand livre pour la source sélectionnée.",
                unavail_en="No confirmed COGS ledger entry for the selected source.",
                tiers=["medium", "large"],
                badge_fr="Comptabilisé",
                badge_en="Posted",
            ),
            card(
                "total_expenses",
                "financial_performance",
                "confirmed_accounting",
                "Charges & CMV comptabilisées",
                "Posted Expenses & COGS",
                "currency",
                led.get("total_expenses"),
                formula_fr="Coût des marchandises vendues (CMV) + Charges d'exploitation + Factures fournisseurs confirmées.",
                formula_en="Cost of Goods Sold (COGS) + Operating Expenses + Confirmed Supplier Bills.",
                prov_fr="Grand livre confirmé",
                prov_en="Confirmed general ledger",
                unavail_fr="Aucune charge ni CMV confirmé au grand livre pour la source sélectionnée.",
                unavail_en="No confirmed expenses or COGS posted in the general ledger for the selected source.",
                tiers=["small", "medium", "large"],
                badge_fr="Comptabilisé",
                badge_en="Posted",
            ),
            card(
                "operating_expenses",
                "financial_performance",
                "confirmed_accounting" if not opex_is_imported else "imported_financials",
                opex_label_fr,
                opex_label_en,
                "currency",
                led.get("operating_expenses") if led.get("operating_expenses") is not None else imp.get("imported_expenses"),
                formula_fr="Somme des charges d'exploitation hors CMV.",
                formula_en="Sum of operating expenses excluding COGS.",
                prov_fr="Grand livre confirmé" if led.get("operating_expenses") is not None else f"Source « {src_name} »",
                prov_en="Confirmed general ledger" if led.get("operating_expenses") is not None else f"Source '{src_name}'",
                unavail_fr="Aucune charge opérationnelle comptabilisée ni colonne de dépenses détectée dans la source.",
                unavail_en="No posted operating expense or detected expense column in the selected source.",
                tiers=["small", "medium", "large"],
                badge_fr="Comptabilisé" if led.get("operating_expenses") is not None else "Importé · Non comptabilisé",
                badge_en="Posted" if led.get("operating_expenses") is not None else "Imported · Unposted",
            ),
            card(
                "gross_profit",
                "financial_performance",
                "confirmed_accounting",
                "Profit brut comptabilisé",
                "Posted Gross Profit",
                "currency",
                led.get("gross_profit"),
                formula_fr="Revenus comptabilisés − Coût des marchandises vendues comptabilisé",
                formula_en="Posted Revenue − Posted COGS",
                prov_fr="Grand livre confirmé",
                prov_en="Confirmed general ledger",
                unavail_fr="Nécessite des revenus comptabilisés et un CMV confirmé au grand livre.",
                unavail_en="Requires both posted revenue and confirmed COGS in the general ledger.",
                tiers=["medium", "large"],
                badge_fr="Comptabilisé",
                badge_en="Posted",
            ),
            card(
                "net_profit",
                "financial_performance",
                "confirmed_accounting",
                "Bénéfice net comptable",
                "Confirmed Net Profit",
                "currency",
                headline_values.get("net_profit") if "net_profit" in headline_values else led.get("net_profit"),
                formula_fr="Revenus comptabilisés − (CMV + Dépenses opérationnelles)",
                formula_en="Posted Revenue − (COGS + Operating Expenses)",
                prov_fr="Grand livre confirmé",
                prov_en="Confirmed general ledger",
                unavail_fr="Aucune écriture comptable confirmée au grand livre pour calculer le résultat net.",
                unavail_en="No confirmed ledger entries available to compute net profit.",
                tiers=["small", "medium", "large"],
                badge_fr="Comptabilisé",
                badge_en="Posted",
            ),
            card(
                "gross_margin_pct",
                "financial_performance",
                "confirmed_accounting",
                "Marge brute comptabilisée",
                "Posted Gross Margin",
                "percent",
                led.get("gross_margin_pct"),
                formula_fr="(Profit brut comptabilisé ÷ Revenus comptabilisés) × 100",
                formula_en="(Posted Gross Profit ÷ Posted Revenue) × 100",
                prov_fr="Grand livre confirmé",
                prov_en="Confirmed general ledger",
                unavail_fr="Nécessite des revenus comptabilisés (> 0) et un CMV confirmé.",
                unavail_en="Requires positive posted revenue and confirmed COGS.",
                tiers=["medium", "large"],
            ),
            card(
                "net_margin_pct",
                "financial_performance",
                "confirmed_accounting",
                "Marge nette comptabilisée",
                "Posted Net Margin",
                "percent",
                led.get("net_margin_pct"),
                formula_fr="(Profit net comptabilisé ÷ Revenus comptabilisés) × 100",
                formula_en="(Posted Net Profit ÷ Posted Revenue) × 100",
                prov_fr="Grand livre confirmé",
                prov_en="Confirmed general ledger",
                unavail_fr="Nécessite des revenus comptabilisés strictement positifs au grand livre.",
                unavail_en="Requires strictly positive posted revenue in the general ledger.",
                tiers=["medium", "large"],
            ),
            card(
                "ebitda",
                "financial_performance",
                "confirmed_accounting",
                "EBITDA",
                "EBITDA",
                "currency",
                led.get("ebitda"),
                formula_fr="Résultat net comptabilisé + Intérêts + Impôts/Taxes + Dotations aux amortissements",
                formula_en="Posted Net Profit + Interest + Taxes + Depreciation & Amortization",
                prov_fr="Grand livre confirmé",
                prov_en="Confirmed general ledger",
                unavail_fr="Nécessite des écritures comptables confirmées au grand livre.",
                unavail_en="Requires confirmed accounting entries in the general ledger.",
                tiers=["large"],
                badge_fr="Comptabilisé",
                badge_en="Posted",
            ),
            card(
                "revenue_growth_pct",
                "financial_performance",
                "detected_analysis",
                "Croissance des revenus",
                "Revenue Growth",
                "percent",
                led.get("revenue_growth_pct"),
                formula_fr="((Dernier mois observé − Mois précédent) ÷ Mois précédent) × 100",
                formula_en="((Latest observed month − Previous month) ÷ Previous month) × 100",
                prov_fr="Série mensuelle de la source active",
                prov_en="Monthly series from the active source",
                unavail_fr="Nécessite au moins 2 périodes mensuelles comparables avec base positive.",
                unavail_en="Requires at least 2 comparable monthly periods with a positive base.",
                tiers=["medium", "large"],
            ),
            # --- TRÉSORERIE / CASH FLOW ---
            card(
                "cash_balance",
                "cash_flow",
                "confirmed_accounting",
                "Solde de trésorerie",
                "Available Cash Balance",
                "currency",
                cash_bal_val,
                formula_fr="Encaissements confirmés au grand livre − décaissements confirmés au grand livre, pour la période sélectionnée.",
                formula_en="Confirmed ledger cash receipts − confirmed ledger cash disbursements for the selected period.",
                prov_fr="Trésorerie du grand livre",
                prov_en="General ledger cash",
                unavail_fr="Aucune écriture de trésorerie confirmée au grand livre pour cette entreprise, cette source et cette période.",
                unavail_en="No confirmed cash ledger entry for this company, source, and period.",
                tiers=["small", "medium", "large"],
            ),
            card(
                "cash_inflows",
                "cash_flow",
                "confirmed_accounting" if has_cash_evidence else "imported_financials",
                "Encaissements réels",
                "Cash Receipts",
                "currency",
                cash_in_val,
                formula_fr="Somme des encaissements rapprochés ou crédits bancaires (hors chiffre d'affaires non encaissé).",
                formula_en="Sum of reconciled cash receipts or bank credits (excluding uncollected revenue).",
                prov_fr="Banque / Paiements rapprochés",
                prov_en="Bank / Reconciled payments",
                unavail_fr="Aucun encaissement bancaire ni colonne Crédit bancaire détectée.",
                unavail_en="No bank cash receipts or bank credit column detected.",
                tiers=["large"],
            ),
            card(
                "cash_outflows",
                "cash_flow",
                "confirmed_accounting" if has_cash_evidence else "imported_financials",
                "Décaissements réels",
                "Cash Disbursements",
                "currency",
                cash_out_val,
                formula_fr="Somme des décaissements rapprochés ou débits bancaires du relevé sélectionné.",
                formula_en="Sum of reconciled disbursements or bank debits in the selected statement.",
                prov_fr="Banque / Paiements rapprochés",
                prov_en="Bank / Reconciled payments",
                unavail_fr="Aucun décaissement bancaire ni colonne Débit bancaire détectée.",
                unavail_en="No bank disbursements or bank debit column detected.",
                tiers=["large"],
            ),
            card(
                "net_cash_flow",
                "cash_flow",
                "confirmed_accounting" if has_cash_evidence else "imported_financials",
                "Flux de trésorerie net",
                "Net Cash Flow",
                "currency",
                net_cf_val,
                formula_fr="Encaissements réels − Décaissements réels",
                formula_en="Cash Receipts − Cash Disbursements",
                prov_fr="Banque / Paiements rapprochés",
                prov_en="Bank / Reconciled payments",
                unavail_fr="Nécessite des mouvements bancaires/paiements rapprochés ou un relevé bancaire.",
                unavail_en="Requires reconciled bank/payment movements or an imported bank statement.",
                tiers=["medium", "large"],
            ),
            card(
                "working_capital",
                "cash_flow",
                "confirmed_accounting",
                "Fonds de roulement",
                "Working Capital",
                "currency",
                led.get("working_capital"),
                formula_fr="Actifs courants confirmés (Trésorerie + Comptes clients + Stocks) − Passifs courants (Fournisseurs + Taxes)",
                formula_en="Confirmed Current Assets (Cash + AR + Inventory) − Current Liabilities (AP + Taxes)",
                prov_fr="Comptes de bilan confirmés",
                prov_en="Confirmed balance-sheet accounts",
                unavail_fr="Nécessite à la fois des créances/liquidités confirmées et des dettes fournisseurs à court terme.",
                unavail_en="Requires both confirmed receivables/cash and short-term payables.",
                tiers=["medium", "large"],
            ),
            card(
                "current_ratio",
                "cash_flow",
                "confirmed_accounting",
                "Ratio de liquidité générale",
                "Current Ratio",
                "ratio",
                led.get("current_ratio"),
                formula_fr="Actifs à court terme ÷ Passifs à court terme",
                formula_en="Current Assets ÷ Current Liabilities",
                prov_fr="Bilan confirmé",
                prov_en="Confirmed balance sheet",
                unavail_fr="Nécessite des actifs courants et des passifs à court terme strictement positifs.",
                unavail_en="Requires current assets and strictly positive current liabilities.",
                tiers=["large"],
            ),
            card(
                "quick_ratio",
                "cash_flow",
                "confirmed_accounting",
                "Ratio de liquidité immédiate",
                "Quick Ratio",
                "ratio",
                led.get("quick_ratio"),
                formula_fr="(Trésorerie disponible + Comptes clients confirmés) ÷ Passifs à court terme",
                formula_en="(Available Cash + Confirmed AR) ÷ Current Liabilities",
                prov_fr="Bilan confirmé",
                prov_en="Confirmed balance sheet",
                unavail_fr="Nécessite des liquidités/créances confirmées et des passifs à court terme > 0.",
                unavail_en="Requires confirmed cash/AR and current liabilities > 0.",
                tiers=["large"],
            ),
            card(
                "cash_forecast_30d",
                "cash_flow",
                "ai_estimate",
                "Prévision trésorerie (30 j)",
                "Cash Forecast (30d)",
                "currency",
                led.get("cash_forecast_30d"),
                formula_fr="Solde confirmé + Créances attendues 30j − Dettes 30j − Rythme historique des charges",
                formula_en="Confirmed Balance + 30d Expected AR − 30d Expected AP − Historical Expense Run-Rate",
                prov_fr="Projection IA basée sur l'historique comptable confirmé",
                prov_en="AI projection grounded in confirmed ledger history",
                unavail_fr="Historique comptable confirmé insuffisant (minimum 6 écritures sur ≥ 2 mois requis ; aucune prévision artificielle).",
                unavail_en="Insufficient confirmed ledger history (at least 6 entries across ≥ 2 months required; zero synthetic forecasts).",
                tiers=["medium", "large"],
                is_estimate=True,
                badge_fr="Estimation IA",
                badge_en="AI Estimate",
            ),
            card(
                "cash_forecast_60d",
                "cash_flow",
                "ai_estimate",
                "Prévision trésorerie (60 j)",
                "Cash Forecast (60d)",
                "currency",
                led.get("cash_forecast_60d"),
                formula_fr="Projection de trésorerie à 60 jours sur écritures et échéances confirmées.",
                formula_en="60-day cash projection over confirmed entries and maturities.",
                prov_fr="Projection IA basée sur l'historique comptable confirmé",
                prov_en="AI projection grounded in confirmed ledger history",
                unavail_fr="Historique comptable confirmé insuffisant pour projeter à 60 jours.",
                unavail_en="Insufficient confirmed ledger history for a 60-day projection.",
                tiers=["large"],
                is_estimate=True,
                badge_fr="Estimation IA",
                badge_en="AI Estimate",
            ),
            card(
                "cash_forecast_90d",
                "cash_flow",
                "ai_estimate",
                "Prévision trésorerie (90 j)",
                "Cash Forecast (90d)",
                "currency",
                led.get("cash_forecast_90d"),
                formula_fr="Projection de trésorerie à 90 jours sur écritures et échéances confirmées.",
                formula_en="90-day cash projection over confirmed entries and maturities.",
                prov_fr="Projection IA basée sur l'historique comptable confirmé",
                prov_en="AI projection grounded in confirmed ledger history",
                unavail_fr="Historique comptable confirmé insuffisant pour projeter à 90 jours.",
                unavail_en="Insufficient confirmed ledger history for a 90-day projection.",
                tiers=["large"],
                is_estimate=True,
                badge_fr="Estimation IA",
                badge_en="AI Estimate",
            ),
            # --- AR / AP ---
            card(
                "ar_total",
                "ar_ap",
                "confirmed_accounting" if ledger["has_ar"] else "imported_financials",
                "Total comptes clients (AR)",
                "Total Accounts Receivable (AR)",
                "currency",
                ar_card_val,
                formula_fr="Somme des soldes restants dus sur les factures clients confirmées (ou total TTC distinct).",
                formula_en="Sum of remaining balances due on confirmed customer invoices (or distinct gross AR).",
                prov_fr="Factures clients (AR)",
                prov_en="Customer invoices (AR)",
                unavail_fr=(
                    "Identique au montant facturé HT affiché ; validez la facture pour ouvrir un compte client (AR) au Grand Livre."
                    if ar_duplicates_primary_billing
                    else "Aucune facture client (AR) confirmée ni colonne de créances dans la source sélectionnée."
                ),
                unavail_en=(
                    "Matches the pre-tax billed amount already shown; approve the invoice to open a confirmed AR balance."
                    if ar_duplicates_primary_billing
                    else "No confirmed customer receivable invoices or AR column in the selected source."
                ),
                tiers=["medium", "large"],
            ),
            card(
                "ap_total",
                "ar_ap",
                "confirmed_accounting" if ledger["has_ap"] else "imported_financials",
                "Total comptes fournisseurs (AP)",
                "Total Accounts Payable (AP)",
                "currency",
                led.get("ap_total") if ledger["has_ap"] else imp.get("imported_ap"),
                formula_fr="Somme des soldes à régler sur les factures fournisseurs confirmées.",
                formula_en="Sum of remaining balances payable on confirmed supplier bills.",
                prov_fr="Factures fournisseurs (AP)",
                prov_en="Supplier bills (AP)",
                unavail_fr="Aucune facture fournisseur (AP) confirmée ni colonne de dettes dans la source sélectionnée.",
                unavail_en="No confirmed supplier payable bills or AP column in the selected source.",
                tiers=["medium", "large"],
            ),
            card(
                "paid_invoices",
                "ar_ap",
                "confirmed_accounting",
                "Factures réglées",
                "Paid Invoices",
                "count",
                led.get("paid_invoices"),
                formula_fr="Nombre de factures confirmées intégralement payées.",
                formula_en="Count of confirmed invoices paid in full.",
                prov_fr="Registre des factures confirmées",
                prov_en="Confirmed invoice register",
                unavail_fr="Aucune facture officielle enregistrée pour la source sélectionnée.",
                unavail_en="No official invoices recorded for the selected source.",
                tiers=["large"],
            ),
            card(
                "unpaid_invoices",
                "ar_ap",
                "confirmed_accounting",
                "Factures impayées",
                "Unpaid Invoices",
                "count",
                led.get("unpaid_invoices"),
                formula_fr="Nombre de factures confirmées présentant un solde ouvert > 0.",
                formula_en="Count of confirmed invoices with an open remaining balance > 0.",
                prov_fr="Registre des factures confirmées",
                prov_en="Confirmed invoice register",
                unavail_fr="Aucune facture officielle enregistrée pour la source sélectionnée.",
                unavail_en="No official invoices recorded for the selected source.",
                tiers=["small", "medium", "large"],
            ),
            card(
                "overdue_invoices",
                "ar_ap",
                "confirmed_accounting",
                "Factures en retard",
                "Overdue Invoices",
                "count",
                led.get("overdue_invoices"),
                formula_fr="Nombre de factures confirmées impayées dont l'échéance est dépassée.",
                formula_en="Count of unpaid confirmed invoices past their due date.",
                prov_fr="Registre des factures confirmées",
                prov_en="Confirmed invoice register",
                unavail_fr="Aucune facture avec date d'échéance enregistrée pour la source sélectionnée.",
                unavail_en="No invoices with due dates recorded for the selected source.",
                tiers=["small", "medium", "large"],
            ),
            card(
                "dso_days",
                "ar_ap",
                "confirmed_accounting",
                "DSO (Délai recouvrement)",
                "DSO (Days Sales Outstanding)",
                "days",
                led.get("dso_days"),
                formula_fr="(Comptes clients AR ÷ Revenus comptabilisés) × Nombre de jours de la période",
                formula_en="(Accounts Receivable ÷ Posted Revenue) × Period Days",
                prov_fr="Factures clients & Grand livre confirmé",
                prov_en="Customer invoices & Confirmed ledger",
                unavail_fr="Nécessite des créances clients confirmées et des revenus comptabilisés > 0.",
                unavail_en="Requires confirmed accounts receivable and positive posted revenue.",
                tiers=["medium", "large"],
            ),
            card(
                "dpo_days",
                "ar_ap",
                "confirmed_accounting",
                "DPO (Délai paiement fournisseurs)",
                "DPO (Days Payable Outstanding)",
                "days",
                led.get("dpo_days"),
                formula_fr="(Comptes fournisseurs AP ÷ Achats ou charges de la période) × Nombre de jours",
                formula_en="(Accounts Payable ÷ Period COGS or Purchases) × Period Days",
                prov_fr="Factures fournisseurs & Grand livre confirmé",
                prov_en="Supplier invoices & Confirmed ledger",
                unavail_fr="Nécessite des dettes fournisseurs confirmées et des achats/CMV comptabilisés > 0.",
                unavail_en="Requires confirmed accounts payable and positive COGS/purchases.",
                tiers=["medium", "large"],
            ),
            # --- CONTRÔLE FINANCIER ---
            card(
                "budget_variance",
                "financial_control",
                "detected_analysis",
                "Écart budgétaire",
                "Budget Variance",
                "currency",
                led.get("budget_variance"),
                formula_fr="Résultats réalisés − Objectif budgétaire configuré ou importé",
                formula_en="Actual Results − Configured or Imported Budget Target",
                prov_fr="Budget d'entreprise vs Réalisé",
                prov_en="Company Budget vs Actuals",
                unavail_fr="Aucun budget configuré ni colonne Budget présente dans la source sélectionnée.",
                unavail_en="No configured budget or Budget column found in the selected source.",
                tiers=["medium", "large"],
            ),
            card(
                "taxes_known",
                "financial_control",
                "confirmed_accounting" if led.get("taxes_known") is not None else "imported_financials",
                "Taxes nettes à remettre" if led.get("taxes_known") is not None else "Taxes documentées",
                "Net Taxes Payable" if led.get("taxes_known") is not None else "Documented Taxes",
                "currency",
                taxes_val,
                formula_fr="Taxes collectées (ventes/AR) moins taxes sur intrants récupérables (CTI/RTI) sur écritures et factures confirmées.",
                formula_en="Collected taxes (sales/AR) minus recoverable input tax credits on confirmed entries and invoices.",
                prov_fr="Grand livre fiscal" if led.get("taxes_known") is not None else "Pièces fiscales / Colonne Taxes",
                prov_en="Tax ledger" if led.get("taxes_known") is not None else "Tax records / Imported Tax column",
                unavail_fr=(
                    "Aucune taxe appliquée sur la pièce importée — montant hors taxes (HT) à taxer."
                    if ctx_kind == "pretax_billing"
                    else "Aucune taxe documentée ni colonne TVA/TPS/TVQ dans la source sélectionnée."
                ),
                unavail_en=(
                    "No taxes applied on the imported document — pre-tax (taxable) amount."
                    if ctx_kind == "pretax_billing"
                    else "No documented tax entries or VAT/GST/QST column in the selected source."
                ),
                tiers=["small", "medium", "large"],
                badge_fr="Fiscalité" if led.get("taxes_known") is not None else "Analysé · Source",
                badge_en="Taxes" if led.get("taxes_known") is not None else "Analyzed · Source",
            ),
            card(
                "duplicates_detected",
                "financial_control",
                "detected_analysis",
                "Doublons détectés",
                "Duplicates Detected",
                "count",
                led.get("duplicates_detected"),
                formula_fr="Lignes strictement identiques dans le fichier ou factures ayant même numéro, tiers, date et montant.",
                formula_en="Exact duplicate rows in file or invoices sharing number, party, date, and amount.",
                prov_fr=f"Audit de déduplication sur « {src_name} »",
                prov_en=f"Deduplication audit on '{src_name}'",
                unavail_fr="Aucune donnée transactionnelle ou documentaire à auditer.",
                unavail_en="No transactional or document data available to audit.",
                tiers=["large"],
            ),
            card(
                "anomalies_detected",
                "financial_control",
                "detected_analysis",
                "Anomalies financières",
                "Financial Anomalies",
                "count",
                led.get("anomalies_detected"),
                formula_fr="Dépenses dépassant significativement la moyenne historique de leur catégorie.",
                formula_en="Expenses significantly exceeding their historical category average.",
                prov_fr="Moteur de contrôle statistique des charges",
                prov_en="Statistical expense control engine",
                unavail_fr="Minimum 5 écritures de dépenses confirmées requis pour la détection fiable d'anomalies.",
                unavail_en="At least 5 confirmed expense entries required for reliable anomaly detection.",
                tiers=["large"],
            ),
            card(
                "uncategorized_transactions",
                "financial_control",
                "confirmed_accounting",
                "Transactions à catégoriser",
                "Uncategorized Transactions",
                "count",
                led.get("uncategorized_transactions"),
                formula_fr="Écritures dont la catégorie comptable est « Autre / Non catégorisé ».",
                formula_en="Transactions whose accounting category is 'Other / Uncategorized'.",
                prov_fr="Journal comptable",
                prov_en="Accounting journal",
                unavail_fr="Aucune transaction enregistrée au journal comptable.",
                unavail_en="No transactions recorded in the accounting journal.",
                tiers=["large"],
            ),
            card(
                "pending_validation",
                "financial_control",
                "accounting_proposals",
                "Écritures & factures à valider",
                "Entries & Invoices to Validate",
                "count",
                led.get("pending_validation"),
                formula_fr="Nombre de propositions d'écritures et de factures en statut « À vérifier ».",
                formula_en="Count of proposed journal entries and invoices in 'To verify' status.",
                prov_fr="File de gouvernance comptable",
                prov_en="Accounting governance queue",
                unavail_fr="Aucune proposition comptable ni écriture enregistrée pour cette source.",
                unavail_en="No accounting proposals or entries recorded for this source.",
                tiers=["small", "medium", "large"],
                badge_fr="À vérifier",
                badge_en="To verify",
            ),
            card(
                "pending_reconciliation",
                "financial_control",
                "confirmed_accounting",
                "Rapprochements en attente",
                "Pending Reconciliations",
                "count",
                led.get("pending_reconciliation"),
                formula_fr="Écritures postées non encore rapprochées d'un relevé bancaire ou connecteur.",
                formula_en="Posted ledger entries not yet reconciled against a bank statement or connector.",
                prov_fr="Rapprochement bancaire",
                prov_en="Bank reconciliation",
                unavail_fr="Aucune écriture postée nécessitant un rapprochement bancaire.",
                unavail_en="No posted ledger entries requiring bank reconciliation.",
                tiers=["large"],
            ),
            card(
                "multi_entity_consolidation",
                "financial_control",
                "detected_analysis",
                "Entités consolidables",
                "Consolidatable Entities",
                "count",
                led.get("multi_entity_consolidation"),
                formula_fr="Nombre d'entités juridiques ou organisations distinctes autorisées pour la consolidation.",
                formula_en="Count of distinct authorized legal entities or organizations available for consolidation.",
                prov_fr="Périmètre multi-entités autorisé",
                prov_en="Authorized multi-entity scope",
                unavail_fr="Une seule entité détectée ou autorisée pour cet utilisateur.",
                unavail_en="Only one entity detected or authorized for this user.",
                tiers=["large"],
            ),
        ]

    @staticmethod
    def _iter_proposal_streams(
        a: DetectedFinancialDatasetAnalysis,
    ) -> list[tuple[str, str, str, Decimal, str | None, str, str | None, Decimal]]:
        """Return normalized `(stream_key, tx_type, category, total_abs, monthly_key, label_fr, detected_col, tax_total)` tuples."""
        streams: list[tuple[str, str, str, Decimal, str | None, str, str | None, Decimal]] = []
        tax_pos = a.tax_total if (a.tax_total is not None and a.tax_total > Decimal("0")) else Decimal("0")
        has_sales = a.sales_total is not None and a.sales_total != Decimal("0")
        has_exp = a.expense_total is not None and a.expense_total != Decimal("0")

        if has_sales and a.sales_total is not None:
            streams.append((
                "sales",
                "revenue",
                "sales",
                abs(a.sales_total),
                "sales",
                "ventes importées",
                a.detected_columns.get("sales_amount"),
                tax_pos,
            ))
        if a.cost_total is not None and a.cost_total != Decimal("0"):
            streams.append((
                "cogs",
                "expense",
                "cogs",
                abs(a.cost_total),
                None,
                "coût des ventes (CMV)",
                a.detected_columns.get("cost_amount"),
                Decimal("0"),
            ))
        if has_exp and a.expense_total is not None:
            exp_cat = "payroll" if "payroll" in (a.source_natures or ()) else "other"
            exp_label = "masse salariale & paie" if exp_cat == "payroll" else "charges d'exploitation"
            streams.append((
                "expenses",
                "expense",
                exp_cat,
                abs(a.expense_total),
                "expenses",
                exp_label,
                a.detected_columns.get("expense_amount"),
                tax_pos if not has_sales else Decimal("0"),
            ))
        if not has_sales and not has_exp:
            if a.bank_inflows is not None and a.bank_inflows > Decimal("0"):
                streams.append((
                    "bank_in",
                    "revenue",
                    "sales",
                    abs(a.bank_inflows),
                    "inflows",
                    "encaissements bancaires",
                    a.detected_columns.get("bank_credit"),
                    Decimal("0"),
                ))
            if a.bank_outflows is not None and a.bank_outflows > Decimal("0"):
                streams.append((
                    "bank_out",
                    "expense",
                    "other",
                    abs(a.bank_outflows),
                    "outflows",
                    "décaissements bancaires",
                    a.detected_columns.get("bank_debit"),
                    Decimal("0"),
                ))
        return streams

    def _compute_proposal_sync_state(
        self,
        company_id: UUID,
        analyses: list[DetectedFinancialDatasetAnalysis],
    ) -> tuple[int, int]:
        """Return `(existing_proposals_count, unproposed_periods_count)` for active datasets."""
        if not analyses:
            return 0, 0
        ds_ids = [a.dataset_id for a in analyses]
        prefixes = [f"dataset-proposal:{ds_id}:" for ds_id in ds_ids]
        existing_keys = set(
            k
            for k in self._db.scalars(
                select(AccountingTransaction.idempotency_key).where(
                    AccountingTransaction.company_id == company_id,
                    AccountingTransaction.idempotency_key.is_not(None),
                )
            ).all()
            if k and any(k.startswith(p) for p in prefixes)
        )
        unproposed = 0
        for a in analyses:
            for stream_key, _, _, stream_total, monthly_key, _, _, _ in self._iter_proposal_streams(a):
                total_key = f"dataset-proposal:{a.dataset_id}:{stream_key}:total"
                if total_key in existing_keys:
                    continue
                if monthly_key and a.monthly_series:
                    added_month = False
                    for pt in a.monthly_series:
                        m_val = pt.get(monthly_key)
                        if m_val is None or m_val == 0:
                            continue
                        added_month = True
                        ym = pt["period"]
                        if f"dataset-proposal:{a.dataset_id}:{stream_key}:{ym}" not in existing_keys:
                            unproposed += 1
                    if not added_month and stream_total > Decimal("0"):
                        unproposed += 1
                elif stream_total > Decimal("0"):
                    unproposed += 1
        return len(existing_keys), unproposed

    def _create_proposals_for_analyses(
        self,
        tenant: TenantContext,
        analyses: list[DetectedFinancialDatasetAnalysis],
        *,
        actor_user_id: UUID | None = None,
    ) -> tuple[int, int]:
        created = 0
        skipped = 0
        now = datetime.now(timezone.utc)
        for a in analyses:
            ds_uuid = UUID(a.dataset_id)
            for stream_key, tx_type, cat, stream_total, monthly_key, label_fr, detected_col, tax_total in self._iter_proposal_streams(a):
                total_key = f"dataset-proposal:{a.dataset_id}:{stream_key}:total"
                total_exists = self._db.scalar(
                    select(AccountingTransaction.id).where(
                        AccountingTransaction.company_id == tenant.company_id,
                        AccountingTransaction.idempotency_key == total_key,
                    )
                )
                if total_exists is not None:
                    skipped += 1
                    continue

                month_points = [
                    (pt["period"], pt.get(monthly_key))
                    for pt in (a.monthly_series or [])
                    if monthly_key and pt.get(monthly_key) not in (None, 0)
                ]
                normalized_points: list[tuple[str, Decimal]] = [
                    (ym, Decimal(str(abs(float(raw_val)))))
                    for ym, raw_val in month_points
                    if raw_val is not None
                ]
                if normalized_points:
                    # Precompute every month's tax slice across ALL months BEFORE skipping existing ones
                    # so a previously created month never dumps its tax onto a later month.
                    denom = sum((d for _, d in normalized_points), Decimal("0"))
                    if denom <= Decimal("0"):
                        denom = stream_total
                    remaining_tax = tax_total
                    precomputed: list[tuple[str, Decimal, Decimal]] = []
                    for idx, (ym, amt_dec) in enumerate(normalized_points):
                        if tax_total > Decimal("0") and denom > Decimal("0"):
                            if idx == len(normalized_points) - 1:
                                tax_slice = remaining_tax
                            else:
                                tax_slice = min(
                                    remaining_tax,
                                    (tax_total * (amt_dec / denom)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                                )
                                remaining_tax = max(Decimal("0"), remaining_tax - tax_slice)
                        else:
                            tax_slice = Decimal("0")
                        precomputed.append((ym, amt_dec, tax_slice))

                    for ym, amt_dec, tax_slice in precomputed:
                        idem_key = f"dataset-proposal:{a.dataset_id}:{stream_key}:{ym}"
                        exists = self._db.scalar(
                            select(AccountingTransaction.id).where(
                                AccountingTransaction.company_id == tenant.company_id,
                                AccountingTransaction.idempotency_key == idem_key,
                            )
                        )
                        if exists is not None:
                            skipped += 1
                            continue
                        year_i, month_i = (int(x) for x in ym.split("-"))
                        last_day = calendar.monthrange(year_i, month_i)[1]
                        tx_date = datetime(year_i, month_i, last_day, tzinfo=timezone.utc)
                        gross_amt = amt_dec + tax_slice
                        tx = AccountingTransaction(
                            company_id=tenant.company_id,
                            dataset_id=ds_uuid,
                            transaction_date=tx_date,
                            transaction_type=tx_type,
                            entry_kind="journal_entry",
                            category=cat,
                            description=f"Proposition mensuelle — {label_fr} ({a.dataset_name} · {ym})",
                            amount=float(gross_amt),
                            subtotal_amount=float(amt_dec),
                            tax_amount=float(tax_slice),
                            currency=a.currency,
                            status="proposed",
                            is_confirmed=False,
                            verification_status="to_verify",
                            accounting_status="proposed",
                            source_module="dataset_import",
                            idempotency_key=idem_key,
                            classification_rationale=(
                                f"Synthèse mensuelle ({label_fr}) générée depuis « {a.dataset_name} » "
                                f"(colonne {detected_col}). Validation humaine requise avant publication au grand livre."
                            ),
                            extra_data={
                                "origin": "selected_dataset_proposal",
                                "stream": stream_key,
                                "dataset_id": a.dataset_id,
                                "dataset_name": a.dataset_name,
                                "period": ym,
                                "economic_period_start": f"{year_i:04d}-{month_i:02d}-01",
                                "economic_period_end": tx_date.date().isoformat(),
                                "imported_at": now.isoformat(),
                                "payment_verified": stream_key in {"bank_inflows", "bank_outflows"},
                                "pretax_amount": float(amt_dec),
                                "currency_confirmed": a.currency_confirmed,
                                "proposed_by_user_id": str(actor_user_id) if actor_user_id else None,
                                "proposed_at": now.isoformat(),
                            },
                        )
                        self._db.add(tx)
                        created += 1
                elif stream_total > Decimal("0"):
                    gross_total = stream_total + tax_total
                    econ_end = a.max_date or now
                    tx = AccountingTransaction(
                        company_id=tenant.company_id,
                        dataset_id=ds_uuid,
                        transaction_date=econ_end,
                        transaction_type=tx_type,
                        entry_kind="journal_entry",
                        category=cat,
                        description=f"Proposition — {label_fr} ({a.dataset_name})",
                        amount=float(gross_total),
                        subtotal_amount=float(stream_total),
                        tax_amount=float(tax_total),
                        currency=a.currency,
                        status="proposed",
                        is_confirmed=False,
                        verification_status="to_verify",
                        accounting_status="proposed",
                        source_module="dataset_import",
                        idempotency_key=total_key,
                        extra_data={
                            "origin": "selected_dataset_proposal",
                            "stream": stream_key,
                            "dataset_id": a.dataset_id,
                            "dataset_name": a.dataset_name,
                            "economic_period_start": a.min_date.date().isoformat() if a.min_date else None,
                            "economic_period_end": econ_end.date().isoformat(),
                            "imported_at": now.isoformat(),
                            "payment_verified": stream_key in {"bank_inflows", "bank_outflows"},
                            "pretax_amount": float(stream_total),
                            "currency_confirmed": a.currency_confirmed,
                            "proposed_at": now.isoformat(),
                        },
                    )
                    self._db.add(tx)
                    created += 1
        return created, skipped

    def generate_journal_proposals_for_dataset(
        self,
        tenant: TenantContext,
        dataset_id: UUID,
        *,
        actor_user_id: UUID | None = None,
    ) -> dict[str, Any]:
        """Auto-prepare idempotent `to_verify` journal proposals when a new dataset arrives."""
        company = self._db.get(Company, tenant.company_id)
        company_currency = (getattr(company, "currency_code", None) or "CAD").upper()
        analyses = self._analyze_selected_datasets(
            tenant,
            dataset_ids=frozenset({dataset_id}),
            company_currency=company_currency,
            period_start=None,
            period_end=None,
        )
        if not analyses:
            return {"created_count": 0, "skipped_existing": 0}
        created, skipped = self._create_proposals_for_analyses(
            tenant,
            analyses,
            actor_user_id=actor_user_id,
        )
        if created > 0:
            self._db.commit()
        return {"created_count": created, "skipped_existing": skipped}

    def generate_journal_proposals_from_selected_source(
        self,
        tenant: TenantContext,
        *,
        actor_user_id: UUID | None = None,
    ) -> dict[str, Any]:
        """Generate summarized `to_verify` journal proposals from the selected dataset.

        Strictly obeys Section 4:
        - NEVER marks imported commercial rows as `is_confirmed=True`.
        - NEVER creates fake individual customer invoices for commercial CSV orders.
        - Creates idempotent monthly/dataset summary journal proposals (`is_confirmed=False`,
          `verification_status='to_verify'`, `accounting_status='proposed'`).
        """
        company = self._db.get(Company, tenant.company_id)
        company_currency = (getattr(company, "currency_code", None) or "CAD").upper()
        dataset_ids, source_context = resolve_accounting_dataset_scope(self._db, tenant)
        analyses = self._analyze_selected_datasets(
            tenant,
            dataset_ids=dataset_ids,
            company_currency=company_currency,
            period_start=None,
            period_end=None,
        )
        if not analyses:
            return {
                "created_count": 0,
                "skipped_existing": 0,
                "message": "Aucune source tabulaire exploitable sélectionnée pour générer une proposition comptable.",
            }

        created, skipped = self._create_proposals_for_analyses(
            tenant,
            analyses,
            actor_user_id=actor_user_id,
        )
        self._db.commit()
        return {
            "created_count": created,
            "skipped_existing": skipped,
            "verification_status": "to_verify",
            "is_confirmed": False,
            "source_context": source_context,
            "message": (
                f"{created} proposition(s) d'écriture comptable créée(s) en statut « À vérifier » "
                f"({skipped} déjà existante(s)). Aucune vente n'a été comptabilisée automatiquement."
            ),
        }

    def _build_source_dossier(
        self,
        *,
        tenant: TenantContext,
        company: Company | None,
        dataset_ids: AccountingConnectorScope | frozenset[UUID] | None,
        source_context: Mapping[str, Any],
        currency: str,
        is_posted: bool,
    ) -> dict[str, Any] | None:
        """Build a context-aware document recognition & accountant/client preparation dossier
        for the currently selected source without mixing unrelated company entries.
        """
        analyses = self._analyze_selected_datasets(
            tenant,
            dataset_ids=dataset_ids,
            company_currency=currency,
            period_start=None,
            period_end=None,
        )
        if not analyses:
            return None

        imported = self._aggregate_imported(analyses, currency, True, "source")
        imp = imported["totals"]
        natures = {n for a in analyses for n in (a.source_natures or [])}
        profile = self._resolve_source_context_profile(
            analyses=analyses,
            source_context=dict(source_context),
            chart_origin="imported_source",
            imported_totals=imp,
            source_natures=natures,
            has_profit=imp.get("imported_profit") is not None,
            has_bank_flows=(imp.get("imported_bank_inflows") is not None or imp.get("imported_bank_outflows") is not None),
        )
        ctx_kind = profile["context_kind"]
        primary_a = analyses[0]
        prov = primary_a.provenance_details or {}
        raw_doc_intel = prov.get("document_intelligence")
        doc_intel: Mapping[str, Any] = raw_doc_intel if isinstance(raw_doc_intel, Mapping) else {}

        issuer_name = (
            str(doc_intel.get("issuer_name") or "").strip()
            or getattr(company, "name", None)
            or "Émetteur à confirmer"
        )
        recipient_name = (
            str(doc_intel.get("recipient_name") or "").strip()
            or (primary_a.distinct_entities[0] if primary_a.distinct_entities else None)
            or (
                f"{primary_a.distinct_customers} clients"
                if primary_a.distinct_customers and primary_a.distinct_customers > 1
                else None
            )
        )
        d_min = primary_a.min_date.date().isoformat() if primary_a.min_date else None
        d_max = primary_a.max_date.date().isoformat() if primary_a.max_date else None
        period_label = (
            f"{d_min} -> {d_max}"
            if (d_min and d_max and d_min != d_max)
            else (d_min or d_max or "Période courante")
        )

        # Extracted line items or structured category breakdown
        raw_lines = doc_intel.get("line_items") if isinstance(doc_intel.get("line_items"), list) else []
        line_items: list[dict[str, Any]] = []
        if raw_lines:
            for li in raw_lines[:25]:
                if isinstance(li, Mapping):
                    line_items.append({
                        "description": str(li.get("description") or "Prestation").strip(),
                        "quantity": li.get("quantity"),
                        "unit_price": li.get("unit_price"),
                        "amount": li.get("line_total"),
                    })
        elif primary_a.department_profitability:
            for d in primary_a.department_profitability[:15]:
                amt = d.get("sales") if d.get("sales") is not None else d.get("expenses")
                if amt is not None:
                    line_items.append({
                        "description": str(d.get("department") or "Poste"),
                        "quantity": None,
                        "unit_price": None,
                        "amount": amt,
                    })

        role_map = {
            "pretax_billing": ("Facture client hors taxes (montant à taxer)", "Pre-tax Customer Invoice (Taxable Amount)"),
            "customer_invoices": ("Facture client avec taxes documentées", "Customer Invoice with Documented Taxes"),
            "supplier_expenses": ("Factures & charges fournisseurs", "Supplier Bills & Expenses"),
            "payroll": ("Registre de paie & charges sociales", "Payroll & Employer Cost Register"),
            "bank_cashflow": ("Relevé bancaire & flux de trésorerie", "Bank Statement & Cash Flow"),
            "commercial_sales": ("Données de ventes commerciales", "Commercial Sales Dataset"),
            "generic_financial": ("Document financier importé", "Imported Financial Source"),
        }
        doc_role_fr, doc_role_en = role_map.get(ctx_kind, role_map["generic_financial"])

        has_taxes = bool(
            (imp.get("imported_taxes") is not None and float(imp["imported_taxes"]) > 0)
            or prov.get("taxes_included_in_document")
        )
        tax_amount = imp.get("imported_taxes") if has_taxes else None
        subtotal_amount: float | None = None
        total_amount: float | None = None

        if ctx_kind in {"supplier_expenses", "payroll"}:
            subtotal_amount = imp.get("imported_expenses") or imp.get("imported_cogs")
            total_amount = (
                quantize_money(_dec(subtotal_amount) + _dec(tax_amount))
                if subtotal_amount is not None and tax_amount is not None
                else subtotal_amount
            )
        elif ctx_kind == "bank_cashflow":
            subtotal_amount = imp.get("imported_bank_inflows")
            total_amount = imp.get("imported_bank_balance") or (
                quantize_money(_dec(imp.get("imported_bank_inflows")) - _dec(imp.get("imported_bank_outflows")))
                if (imp.get("imported_bank_inflows") is not None or imp.get("imported_bank_outflows") is not None)
                else None
            )
        else:
            subtotal_amount = imp.get("imported_sales")
            total_amount = (
                quantize_money(_dec(subtotal_amount) + _dec(tax_amount))
                if subtotal_amount is not None and tax_amount is not None
                else (imp.get("imported_ar") or subtotal_amount)
            )

        prepared_entries: list[dict[str, Any]] = []
        if ctx_kind in {"pretax_billing", "customer_invoices"} and subtotal_amount is not None:
            sub_f = float(subtotal_amount)
            tax_f = float(tax_amount or 0.0)
            tot_f = quantize_money(_dec(sub_f) + _dec(tax_f))
            party_txt = f"{issuer_name} → {recipient_name}" if recipient_name else issuer_name
            prepared_entries.append({
                "debit_account_code": "1100",
                "debit_account_fr": "Comptes clients (AR)",
                "debit_account_en": "Accounts Receivable (AR)",
                "credit_account_code": "4100",
                "credit_account_fr": "Produits facturés à encaisser (HT)",
                "credit_account_en": "Billed Accrued Revenue (Pre-tax)",
                "amount": round(sub_f, 2),
                "description_fr": f"Facturation client {party_txt} ({primary_a.dataset_name})",
                "description_en": f"Customer billing {party_txt} ({primary_a.dataset_name})",
            })
            if tax_f > 0.005:
                prepared_entries.append({
                    "debit_account_code": "1100",
                    "debit_account_fr": "Comptes clients (AR)",
                    "debit_account_en": "Accounts Receivable (AR)",
                    "credit_account_code": "2100",
                    "credit_account_fr": "Taxes à remettre (TPS/TVQ/TVA)",
                    "credit_account_en": "Sales Tax Payable",
                    "amount": round(tax_f, 2),
                    "description_fr": f"Taxes collectées facturées ({party_txt}) · Total TTC {tot_f:.2f} {currency}",
                    "description_en": f"Billed sales taxes ({party_txt}) · Gross {tot_f:.2f} {currency}",
                })
        elif ctx_kind == "supplier_expenses" and subtotal_amount is not None:
            prepared_entries.append({
                "debit_account_code": "6800",
                "debit_account_fr": "Charges facturées fournisseurs (AP)",
                "debit_account_en": "Billed Supplier Expenses (AP)",
                "credit_account_code": "2000",
                "credit_account_fr": "Comptes fournisseurs (AP)",
                "credit_account_en": "Accounts Payable (AP)",
                "amount": round(float(subtotal_amount), 2),
                "description_fr": f"Charges fournisseurs détectées ({primary_a.dataset_name})",
                "description_en": f"Detected supplier expenses ({primary_a.dataset_name})",
            })
        elif ctx_kind == "payroll" and subtotal_amount is not None:
            prepared_entries.append({
                "debit_account_code": "6100",
                "debit_account_fr": "Salaires et charges sociales",
                "debit_account_en": "Payroll & Benefits",
                "credit_account_code": "1000",
                "credit_account_fr": "Encaisse et banque",
                "credit_account_en": "Cash & Bank",
                "amount": round(float(subtotal_amount), 2),
                "description_fr": f"Masse salariale détectée ({primary_a.dataset_name})",
                "description_en": f"Detected payroll ({primary_a.dataset_name})",
            })
        elif ctx_kind == "bank_cashflow":
            if imp.get("imported_bank_inflows"):
                prepared_entries.append({
                    "debit_account_code": "1000",
                    "debit_account_fr": "Encaisse et banque",
                    "debit_account_en": "Cash & Bank",
                    "credit_account_code": "4000",
                    "credit_account_fr": "Encaissements / Produits à ventiler",
                    "credit_account_en": "Cash Receipts / Revenue to Classify",
                    "amount": round(float(imp["imported_bank_inflows"]), 2),
                    "description_fr": f"Encaissements bancaires ({primary_a.dataset_name})",
                    "description_en": f"Bank inflows ({primary_a.dataset_name})",
                })
            if imp.get("imported_bank_outflows"):
                prepared_entries.append({
                    "debit_account_code": "6900",
                    "debit_account_fr": "Décaissements / Charges à ventiler",
                    "debit_account_en": "Disbursements / Expenses to Classify",
                    "credit_account_code": "1000",
                    "credit_account_fr": "Encaisse et banque",
                    "credit_account_en": "Cash & Bank",
                    "amount": round(float(imp["imported_bank_outflows"]), 2),
                    "description_fr": f"Décaissements bancaires ({primary_a.dataset_name})",
                    "description_en": f"Bank outflows ({primary_a.dataset_name})",
                })
        elif subtotal_amount is not None:
            is_pretax_ar = ctx_kind == "pretax_billing"
            prepared_entries.append({
                "debit_account_code": "1100",
                "debit_account_fr": (
                    "Comptes clients (AR) — Facturation HT à percevoir"
                    if is_pretax_ar
                    else "Ventes commerciales à rapprocher (paiement / créance non prouvés)"
                ),
                "debit_account_en": (
                    "Accounts Receivable (AR) — Pre-tax Billing"
                    if is_pretax_ar
                    else "Commercial Sales Pending Payment / Receivable Proof"
                ),
                "credit_account_code": "4000",
                "credit_account_fr": "Ventes et produits d'exploitation",
                "credit_account_en": "Sales & Operating Revenue",
                "amount": round(float(subtotal_amount), 2),
                "description_fr": f"Ventes commerciales détectées ({primary_a.dataset_name})",
                "description_en": f"Detected commercial sales ({primary_a.dataset_name})",
            })

        if ctx_kind == "pretax_billing":
            note_fr = (
                "Pièce reconnue comme facturation hors taxes (aucune TPS/TVQ/TVA sur la pièce) : "
                "prête pour révision fiscale par votre comptable et envoi client après validation des taxes."
            )
            note_en = (
                "Recognized as pre-tax billing (no sales tax applied on the source document): "
                "ready for tax verification by your accountant and client delivery."
            )
        elif ctx_kind == "supplier_expenses":
            note_fr = "Dépenses fournisseurs préparées pour imputation par poste de charge et récupération de taxes sur intrants (CTI/RTI)."
            note_en = "Supplier bills prepared for expense account coding and input tax credit recovery."
        elif ctx_kind == "bank_cashflow":
            note_fr = "Flux bancaires préparés pour rapprochement avec les factures clients (AR) et fournisseurs (AP)."
            note_en = "Bank cash flows prepared for reconciliation against AR/AP invoices."
        else:
            note_fr = "Synthèse préparée à partir de la source sélectionnée, isolée des autres dossiers de l'entreprise."
            note_en = "Prepared summary strictly from the selected source, isolated from unrelated company entries."

        amt_str = f"{quantize_money(subtotal_amount):,.2f} {currency}".replace(",", " ") if subtotal_amount is not None else "—"
        summary_fr = (
            f"{doc_role_fr} · {issuer_name}"
            + (f" → Client : {recipient_name}" if recipient_name else "")
            + f" · {amt_str}"
        )
        summary_en = (
            f"{doc_role_en} · {issuer_name}"
            + (f" -> Client: {recipient_name}" if recipient_name else "")
            + f" · {amt_str}"
        )

        raw_cells = prov.get("cells")
        raw_invs = prov.get("invoices")
        raw_inv_list: list[Any] = (
            raw_cells
            if isinstance(raw_cells, list) and raw_cells
            else (raw_invs if isinstance(raw_invs, list) else [])
        )
        distinct_inv_customers = {
            str(item.get("customer") or "").strip().lower()
            for item in raw_inv_list
            if isinstance(item, Mapping) and str(item.get("customer") or "").strip()
        }
        invoices_extracted_count = int(prov.get("invoices_extracted") or 0)
        is_multi_customer_aggregate = bool(
            len(analyses) != 1
            or (primary_a.distinct_customers is not None and primary_a.distinct_customers > 1)
            or len(primary_a.distinct_entities or ()) > 1
            or len(distinct_inv_customers) > 1
            or (invoices_extracted_count > 1 and len(distinct_inv_customers) != 1)
            or re.match(r"^\d+\s+clients?$", str(recipient_name or "").strip(), re.I)
        )
        can_export_client_pdf = bool(
            ctx_kind in {"pretax_billing", "customer_invoices"}
            and recipient_name
            and not is_multi_customer_aggregate
            and (subtotal_amount is not None or total_amount is not None)
        )

        return {
            "source_name": primary_a.dataset_name,
            "context_kind": ctx_kind,
            "document_role_fr": doc_role_fr,
            "document_role_en": doc_role_en,
            "summary_fr": summary_fr,
            "summary_en": summary_en,
            "issuer_name": issuer_name,
            "recipient_name": recipient_name,
            "invoice_number": doc_intel.get("invoice_number"),
            "po_number": doc_intel.get("po_number"),
            "issue_date": doc_intel.get("issue_date") or d_min,
            "due_date": doc_intel.get("due_date"),
            "period_label": period_label,
            "currency": currency,
            "currency_confirmed": primary_a.currency_confirmed,
            "subtotal_amount": subtotal_amount,
            "tax_amount": tax_amount,
            "total_amount": total_amount,
            "taxes_included_in_document": has_taxes,
            "taxes_breakdown": list(doc_intel.get("taxes") or []),
            "tax_status_note_fr": profile.get("tax_status_note_fr"),
            "tax_status_note_en": profile.get("tax_status_note_en"),
            "line_items": line_items,
            "prepared_entries": prepared_entries,
            "accountant_notes_fr": note_fr,
            "accountant_notes_en": note_en,
            "is_posted_to_ledger": is_posted,
            "can_export_client_pdf": can_export_client_pdf,
        }

    def build_financial_statements(
        self,
        tenant: TenantContext,
        *,
        actor_user: Any | None = None,
        scope: str = "selected",
    ) -> dict[str, Any]:
        """Build General Ledger, Trial Balance, Income Statement (P&L), Balance Sheet, and Bank Reconciliation
        strictly from real confirmed (`is_confirmed=True`, `posted`) accounting entries and invoices.

        When ``scope="selected"`` and a specific dataset/connector is selected (`dataset_ids is not None`),
        entries belonging to unrelated manual sources (`dataset_id IS NULL`) are strictly excluded
        so an unposted workbook (e.g. a $12,299.28 invoice) never displays another source's $94k ledger.
        Pass ``scope="company"`` to view the global permanent company ledger across all sources.
        """
        scope_mode = "company" if str(scope or "selected").strip().lower() == "company" else "selected"
        company = self._db.get(Company, tenant.company_id)
        currency = (getattr(company, "currency_code", None) or "CAD").upper()
        can_payroll = False
        if actor_user is not None:
            can_payroll, _ = can_access_hr_payroll_summary(self._db, tenant.company_id, actor_user)

        dataset_ids, source_context = resolve_accounting_dataset_scope(self._db, tenant)
        scope_empty = (
            source_context.get("state") in {"NO_SELECTION", "NO_SOURCES", "SOURCE_UNAVAILABLE", "SOURCE_DISCONNECTED", "SOURCE_ERROR"}
            and isinstance(dataset_ids, frozenset)
            and len(dataset_ids) == 0
        )

        company_confirmed_tx_count = int(
            self._db.scalar(
                select(func.count(AccountingTransaction.id)).where(
                    AccountingTransaction.company_id == tenant.company_id,
                    AccountingTransaction.is_confirmed.is_(True),
                    AccountingTransaction.status.notin_(("rejected", "voided", "draft", "proposed")),
                    AccountingTransaction.verification_status.notin_(("to_verify", "rejected")),
                    AccountingTransaction.accounting_status.notin_(("draft", "proposed", "rejected", "voided")),
                    AccountingTransaction.entry_kind.notin_(("order", "non_posting")),
                )
            )
            or 0
        )

        if scope_empty and scope_mode == "selected":
            return {
                "available": False,
                "scope": scope_mode,
                "reason": "Aucune source comptable active.",
                "currency": currency,
                "source_context": source_context,
                "confirmed_tx_count": 0,
                "confirmed_inv_count": 0,
                "company_confirmed_tx_count": company_confirmed_tx_count,
                "source_dossier": None,
                "general_ledger": [],
                "trial_balance": {"accounts": [], "total_debit": 0.0, "total_credit": 0.0, "is_balanced": True},
                "income_statement": {"available": False},
                "balance_sheet": {"available": False},
                "bank_reconciliation": {"available": False},
            }

        if scope_mode == "company" or dataset_ids is None:
            tx_scope_filter: Any = (AccountingTransaction.company_id == tenant.company_id)
            inv_scope_filter: Any = (AccountingInvoice.company_id == tenant.company_id)
        else:
            tx_scope_filter = and_(
                AccountingTransaction.company_id == tenant.company_id,
                apply_dataset_scope(AccountingTransaction, dataset_ids),
            )
            inv_scope_filter = and_(
                AccountingInvoice.company_id == tenant.company_id,
                apply_dataset_scope(AccountingInvoice, dataset_ids),
            )

        txs = list(
            self._db.scalars(
                select(AccountingTransaction)
                .where(tx_scope_filter)
                .order_by(AccountingTransaction.transaction_date.desc())
            ).all()
        )
        if not can_payroll:
            txs = [t for t in txs if (t.category or "").strip().lower() not in PAYROLL_CATEGORIES]

        confirmed_txs = [
            t for t in txs
            if t.is_confirmed
            and t.status not in {"rejected", "voided", "draft", "proposed"}
            and t.verification_status not in {"to_verify", "rejected"}
            and t.accounting_status not in {"draft", "proposed", "rejected", "voided"}
            and t.entry_kind not in {"order", "non_posting"}
        ]
        confirmed_invs = [
            i for i in self._db.scalars(
                select(AccountingInvoice).where(inv_scope_filter)
            ).all()
            if i.is_confirmed and i.status not in {"rejected", "void", "to_verify"}
        ]

        # Double-entry account mapping from real confirmed entries
        accounts: dict[str, dict[str, Any]] = {}

        def post(code: str, name_fr: str, name_en: str, acct_type: str, debit: Decimal, credit: Decimal) -> None:
            entry = accounts.setdefault(
                code,
                {
                    "account_code": code,
                    "account_name_fr": name_fr,
                    "account_name_en": name_en,
                    "account_type": acct_type,
                    "debit": Decimal("0"),
                    "credit": Decimal("0"),
                },
            )
            entry["debit"] += debit
            entry["credit"] += credit

        gl_lines: list[dict[str, Any]] = []
        receivable_uncollected_rev = Decimal("0")
        unproven_receivable_rev = Decimal("0")
        collected_cash_rev = Decimal("0")
        any_verified_cash_tx = False
        any_tx_tax = False
        statement_exclusions: dict[str, int] = defaultdict(int)
        posted_invoice_transactions: dict[UUID, list[AccountingTransaction]] = defaultdict(list)
        for t in confirmed_txs:
            if t.transaction_type not in REVENUE_POSTING_TYPES | EXPENSE_POSTING_TYPES:
                continue
            try:
                amt, net, tax = reporting_components(
                    t.amount, t.tax_amount or 0, t.currency, currency, _row_extra(t)
                )
            except StatementAmountError as exc:
                statement_exclusions[str(exc)] += 1
                continue
            if t.invoice_id is not None:
                posted_invoice_transactions[t.invoice_id].append(t)
            if tax > Decimal("0"):
                any_tx_tax = True
            cat = (t.category or "other").strip().lower()
            paid_verified = is_payment_verified(t)
            recv_verified = is_receivable_verified(t)
            extra = t.extra_data if isinstance(t.extra_data, dict) else {}
            econ_date = (
                str(extra.get("economic_period_end") or extra.get("economic_date") or "")[:10]
                or (t.transaction_date.date().isoformat() if t.transaction_date else "")
            )
            imp_at = extra.get("imported_at") or extra.get("proposed_at") or (
                t.created_at.isoformat() if getattr(t, "created_at", None) else None
            )
            app_at = extra.get("reviewed_at")
            if t.transaction_type in REVENUE_POSTING_TYPES:
                if paid_verified:
                    debit_code = "1000"
                    debit_fr = "Encaisse et banque"
                    debit_en = "Cash & Bank"
                    debit_short = "1000 · Encaisse"
                    collected_cash_rev += amt
                    any_verified_cash_tx = True
                elif recv_verified:
                    debit_code = "1100"
                    debit_fr = "Comptes clients / Ventes à encaisser"
                    debit_en = "Accounts Receivable / Uncollected Sales"
                    debit_short = "1100 · Comptes clients (AR)"
                    receivable_uncollected_rev += amt
                else:
                    debit_code = "1100"
                    debit_fr = "Comptes clients / Ventes à rapprocher (statut non prouvé)"
                    debit_en = "Accounts Receivable / Sales Pending Payment Proof"
                    debit_short = "1100 · Ventes à rapprocher"
                    receivable_uncollected_rev += amt
                    unproven_receivable_rev += amt
                post(debit_code, debit_fr, debit_en, "asset", amt, Decimal("0"))
                post("4000", "Ventes et produits d'exploitation", "Sales & Operating Revenue", "revenue", Decimal("0"), net)
                if tax > Decimal("0"):
                    post("2100", "Taxes à remettre", "Sales Tax Payable", "liability", Decimal("0"), tax)
                gl_lines.append({
                    "id": str(t.id),
                    "date": t.transaction_date.date().isoformat(),
                    "economic_date": econ_date,
                    "imported_at": imp_at,
                    "approved_at": app_at,
                    "payment_verified": paid_verified,
                    "description": t.description,
                    "debit_account": debit_short,
                    "credit_account": "4000 · Revenus",
                    "amount": quantize_money(amt),
                    "currency": currency,
                    "original_currency": t.currency,
                    "original_amount": quantize_money(abs(_dec(t.amount))),
                    "reconciled": t.accounting_status == "reconciled" or t.status == "reconciled",
                })
            elif t.transaction_type in EXPENSE_POSTING_TYPES:
                exp_code, exp_fr, exp_en = resolve_expense_account(cat)
                post(exp_code, exp_fr, exp_en, "expense", net, Decimal("0"))
                if tax > Decimal("0"):
                    post("1300", "Taxes sur intrants à recevoir (CTI/RTI)", "Input Tax Credits Receivable", "asset", tax, Decimal("0"))
                if paid_verified:
                    credit_code = "1000"
                    credit_fr = "Encaisse et banque"
                    credit_en = "Cash & Bank"
                    credit_short = "1000 · Encaisse"
                    credit_cls = "asset"
                    any_verified_cash_tx = True
                else:
                    credit_code = "2000"
                    credit_fr = "Comptes fournisseurs (AP)"
                    credit_en = "Accounts Payable (AP)"
                    credit_short = "2000 · Comptes fournisseurs (AP)"
                    credit_cls = "liability"
                post(credit_code, credit_fr, credit_en, credit_cls, Decimal("0"), amt)
                gl_lines.append({
                    "id": str(t.id),
                    "date": t.transaction_date.date().isoformat(),
                    "economic_date": econ_date,
                    "imported_at": imp_at,
                    "approved_at": app_at,
                    "payment_verified": paid_verified,
                    "description": t.description,
                    "debit_account": f"{exp_code} · {exp_fr}",
                    "credit_account": credit_short,
                    "amount": quantize_money(amt),
                    "currency": currency,
                    "original_currency": t.currency,
                    "original_amount": quantize_money(abs(_dec(t.amount))),
                    "reconciled": t.accounting_status == "reconciled" or t.status == "reconciled",
                })

        # Open AR/AP invoices not yet reflected in cash
        open_ar = Decimal("0")
        open_ap = Decimal("0")
        linked_invoice_count = 0
        for invoice in confirmed_invs:
            if invoice.invoice_type not in {"receivable", "payable"}:
                continue
            linked = posted_invoice_transactions.get(invoice.id, [])
            if linked:
                if len(linked) == 1 and linked_invoice_posting_matches(invoice, linked[0]):
                    linked_invoice_count += 1
                else:
                    # Do not guess whether a partially matched invoice is additional
                    # revenue/expense. Surface the ambiguity for reconciliation.
                    statement_exclusions["ambiguous_linked_invoice"] += 1
                continue
            try:
                outstanding, _, _ = reporting_components(
                    invoice.remaining_amount, 0, invoice.currency, currency, _row_extra(invoice)
                )
            except StatementAmountError as exc:
                statement_exclusions[str(exc)] += 1
                continue
            if invoice.invoice_type == "receivable":
                open_ar += outstanding
            else:
                open_ap += outstanding
        if open_ar > Decimal("0"):
            post("1100", "Comptes clients (AR)", "Accounts Receivable (AR)", "asset", open_ar, Decimal("0"))
            post("4100", "Produits facturés à encaisser", "Billed Accrued Revenue", "revenue", Decimal("0"), open_ar)
        if open_ap > Decimal("0"):
            post("6800", "Charges facturées fournisseurs (AP)", "Billed Supplier Expenses (AP)", "expense", open_ap, Decimal("0"))
            post("2000", "Comptes fournisseurs (AP)", "Accounts Payable (AP)", "liability", Decimal("0"), open_ap)

        class_labels = {
            "asset": ("Actif", "Asset"),
            "liability": ("Passif", "Liability"),
            "revenue": ("Produit", "Revenue"),
            "expense": ("Charge", "Expense"),
        }
        tb_accounts = []
        tot_debit = Decimal("0")
        tot_credit = Decimal("0")
        for code in sorted(accounts.keys()):
            acc = accounts[code]
            net_dr = max(Decimal("0"), acc["debit"] - acc["credit"])
            net_cr = max(Decimal("0"), acc["credit"] - acc["debit"])
            tot_debit += net_dr
            tot_credit += net_cr
            if code == "5000":
                cls_fr, cls_en = "CMV", "COGS"
            else:
                cls_fr, cls_en = class_labels.get(acc["account_type"], ("Autre", "Other"))
            tb_accounts.append({
                "account_code": code,
                "account_name_fr": acc["account_name_fr"],
                "account_name_en": acc["account_name_en"],
                "account_type": acc["account_type"],
                "account_class_fr": cls_fr,
                "account_class_en": cls_en,
                "debit": quantize_money(net_dr),
                "credit": quantize_money(net_cr),
            })

        expense_breakdown = [
            {
                "account_code": code,
                "account_name_fr": accounts[code]["account_name_fr"],
                "account_name_en": accounts[code]["account_name_en"],
                "amount": quantize_money(accounts[code]["debit"] - accounts[code]["credit"]),
            }
            for code in sorted(accounts.keys())
            if accounts[code]["account_type"] == "expense" and code != "5000"
        ]
        asset_breakdown = [
            {
                "account_code": code,
                "account_name_fr": accounts[code]["account_name_fr"],
                "account_name_en": accounts[code]["account_name_en"],
                "amount": quantize_money(accounts[code]["debit"] - accounts[code]["credit"]),
            }
            for code in sorted(accounts.keys())
            if accounts[code]["account_type"] == "asset"
        ]
        liability_breakdown = [
            {
                "account_code": code,
                "account_name_fr": accounts[code]["account_name_fr"],
                "account_name_en": accounts[code]["account_name_en"],
                "amount": quantize_money(accounts[code]["credit"] - accounts[code]["debit"]),
            }
            for code in sorted(accounts.keys())
            if accounts[code]["account_type"] == "liability"
        ]

        stmt_dates: list[str] = [
            t.transaction_date.date().isoformat()
            for t in confirmed_txs
            if t.transaction_date is not None
        ] + [
            (i.issue_date or i.due_date).date().isoformat()
            for i in confirmed_invs
            if (i.issue_date or i.due_date) is not None
        ]
        stmt_period_start = min(stmt_dates) if stmt_dates else None
        stmt_period_end = max(stmt_dates) if stmt_dates else None

        rev_total = sum((a["credit"] - a["debit"] for a in accounts.values() if a["account_type"] == "revenue"), Decimal("0"))
        cogs_total = accounts["5000"]["debit"] - accounts["5000"]["credit"] if "5000" in accounts else Decimal("0")
        opex_total = sum(
            (a["debit"] - a["credit"] for k, a in accounts.items() if a["account_type"] == "expense" and k != "5000"),
            Decimal("0"),
        )
        net_inc = rev_total - cogs_total - opex_total

        assets_total = sum((a["debit"] - a["credit"] for a in accounts.values() if a["account_type"] == "asset"), Decimal("0"))
        liab_total = sum((a["credit"] - a["debit"] for a in accounts.values() if a["account_type"] == "liability"), Decimal("0"))
        equity_retained = net_inc

        reconciled_txs = [g for g in gl_lines if g["reconciled"]]
        unreconciled_txs = [g for g in gl_lines if not g["reconciled"]]

        taxes_collected = (accounts["2100"]["credit"] - accounts["2100"]["debit"]) if "2100" in accounts else Decimal("0")
        taxes_input = (accounts["1300"]["debit"] - accounts["1300"]["credit"]) if "1300" in accounts else Decimal("0")
        taxes_net = taxes_collected - taxes_input

        has_any = bool(confirmed_txs or confirmed_invs) and (bool(accounts) or not statement_exclusions)
        analyses_scoped: list[DetectedFinancialDatasetAnalysis] = []
        if not scope_empty:
            analyses_scoped = self._analyze_selected_datasets(
                tenant,
                dataset_ids=dataset_ids,
                company_currency=currency,
                period_start=None,
                period_end=None,
            )
        imported_agg = self._aggregate_imported(analyses_scoped, currency, True, "statements_scope")
        imp_totals_stmt = imported_agg.get("totals") or {}
        imp_sales_stmt = imp_totals_stmt.get("imported_sales")
        imp_profit_stmt = imp_totals_stmt.get("imported_profit")
        imp_margin_stmt = imp_totals_stmt.get("imported_margin_pct")
        imp_taxes_stmt = imp_totals_stmt.get("imported_taxes")

        taxes_documented = bool(
            abs(taxes_collected) > Decimal("0.005")
            or abs(taxes_input) > Decimal("0.005")
            or any_tx_tax
            or any((float(i.tax_amount or 0.0) > 0.005) for i in confirmed_invs)
            or imp_taxes_stmt is not None
        )
        has_equity_or_opening = bool("3000" in accounts or "3100" in accounts)
        balance_sheet_sufficient = bool(
            has_any
            and not statement_exclusions
            and assets_total > Decimal("0")
            and (liab_total > Decimal("0") or has_equity_or_opening)
            and (any_verified_cash_tx or has_equity_or_opening)
            and (rev_total > Decimal("0") or cogs_total > Decimal("0") or opex_total > Decimal("0"))
        )
        if statement_exclusions:
            completeness_level = "requires_reconciliation"
        elif not has_any:
            completeness_level = "unposted_source"
        elif balance_sheet_sufficient and taxes_documented and any_verified_cash_tx:
            completeness_level = "complete_ledger"
        elif rev_total > Decimal("0") and cogs_total == Decimal("0") and opex_total == Decimal("0"):
            completeness_level = "partial_sales_only"
        elif rev_total == Decimal("0") and (cogs_total > Decimal("0") or opex_total > Decimal("0")):
            completeness_level = "partial_expenses_only"
        else:
            completeness_level = "partial_ledger"

        economic_date_audit_note_fr: str | None = None
        economic_date_audit_note_en: str | None = None
        if analyses_scoped and confirmed_txs:
            max_econ = max((a.max_date for a in analyses_scoped if a.max_date is not None), default=None)
            min_econ = min((a.min_date for a in analyses_scoped if a.min_date is not None), default=None)
            if max_econ is not None and min_econ is not None:
                mismatched = [
                    t for t in confirmed_txs
                    if (t.source_module or "").strip().lower() == "dataset_import"
                    and t.transaction_date is not None
                    and abs((t.transaction_date.date() - max_econ.date()).days) > 7
                    and (t.transaction_date.date() > max_econ.date())
                ]
                if mismatched:
                    span_txt = f"{min_econ.date().isoformat()} -> {max_econ.date().isoformat()}"
                    post_dt = mismatched[0].transaction_date.date().isoformat()
                    economic_date_audit_note_fr = (
                        f"Audit dates : l'écriture confirmée ({post_dt}) reflète la date d'importation/validation "
                        f"d'origine tandis que la période économique réelle des données source couvre {span_txt}."
                    )
                    economic_date_audit_note_en = (
                        f"Date audit: confirmed entry ({post_dt}) reflects original import/approval posting date "
                        f"while underlying source economic activity spans {span_txt}."
                    )

        source_dossier = (
            self._build_source_dossier(
                tenant=tenant,
                company=company,
                dataset_ids=dataset_ids,
                source_context=source_context,
                currency=currency,
                is_posted=has_any,
            )
            if (scope_mode == "selected" and dataset_ids is not None and not scope_empty)
            else None
        )
        return {
            "available": has_any,
            "scope": scope_mode,
            "currency": currency,
            "period_start": stmt_period_start,
            "period_end": stmt_period_end,
            "source_context": source_context,
            "confirmed_tx_count": len(confirmed_txs),
            "confirmed_inv_count": len(confirmed_invs),
            "company_confirmed_tx_count": company_confirmed_tx_count,
            "source_dossier": source_dossier,
            "financial_accuracy": {
                "imported_commercial_sales": imp_sales_stmt,
                "imported_commercial_profit": imp_profit_stmt,
                "imported_commercial_margin_pct": imp_margin_stmt,
                "posted_revenue": quantize_money(rev_total) if has_any else None,
                "statement_exclusions": dict(statement_exclusions),
                "linked_invoices_not_reposted": linked_invoice_count,
                "requires_reconciliation": bool(statement_exclusions),
                "receivable_uncollected_revenue": quantize_money(receivable_uncollected_rev),
                "unproven_receivable_revenue": quantize_money(unproven_receivable_rev),
                "receivable_verified": unproven_receivable_rev <= Decimal("0"),
                "collected_cash_revenue": quantize_money(collected_cash_rev),
                "taxes_documented": taxes_documented,
                "completeness_level": completeness_level,
                "balance_sheet_sufficient": balance_sheet_sufficient,
                "legal_profile_verified": False,
                "segment_breakdown": imported_agg.get("segment_breakdown") or [],
                "yearly_breakdown": imported_agg.get("yearly_breakdown") or [],
                "economic_date_audit_note_fr": economic_date_audit_note_fr,
                "economic_date_audit_note_en": economic_date_audit_note_en,
            },
            "taxes_summary": {
                "collected_payable": quantize_money(taxes_collected),
                "input_credits": quantize_money(taxes_input),
                "net_payable": quantize_money(taxes_net),
                "taxes_documented": taxes_documented,
            },
            "general_ledger": gl_lines[:200],
            "trial_balance": {
                "available": has_any,
                "accounts": tb_accounts,
                "total_debit": quantize_money(tot_debit),
                "total_credit": quantize_money(tot_credit),
                "is_balanced": tot_debit == tot_credit,
                "complete": not statement_exclusions,
            },
            "income_statement": {
                "available": has_any,
                "revenue": quantize_money(rev_total),
                "cogs": quantize_money(cogs_total),
                "gross_profit": quantize_money(rev_total - cogs_total),
                "operating_expenses": quantize_money(opex_total),
                "net_income": quantize_money(net_inc),
                "expense_breakdown": expense_breakdown,
            },
            "balance_sheet": {
                "available": has_any,
                "sufficient_data": balance_sheet_sufficient,
                "assets": quantize_money(assets_total),
                "liabilities": quantize_money(liab_total),
                "retained_earnings": quantize_money(equity_retained),
                "liabilities_and_equity": quantize_money(liab_total + equity_retained),
                "is_balanced": abs(assets_total - (liab_total + equity_retained)) <= Decimal("0.01"),
                "asset_breakdown": asset_breakdown,
                "liability_breakdown": liability_breakdown,
                "scope_note_fr": (
                    "Bilan détaillé généré exclusivement à partir des écritures et factures confirmées."
                    if balance_sheet_sufficient
                    else "Informations insuffisantes pour établir un bilan complet (encaisse vérifiée, passifs ou soldes d'ouverture absents)."
                ),
                "scope_note_en": (
                    "Detailed balance sheet generated strictly from confirmed company ledger entries and invoices."
                    if balance_sheet_sufficient
                    else "Insufficient data for a complete balance sheet (verified cash settlements, liabilities, or opening balances are missing)."
                ),
            },
            "bank_reconciliation": {
                "available": has_any,
                "reconciled_count": len(reconciled_txs),
                "unreconciled_count": len(unreconciled_txs),
                "unreconciled_entries": unreconciled_txs[:50],
            },
        }

    def reclassify_confirmed_transaction(
        self,
        tenant: TenantContext,
        transaction_id: UUID,
        *,
        actor_user_id: UUID,
        target_payment_verified: bool | None = None,
        target_receivable_verified: bool | None = None,
        new_category: str | None = None,
        economic_date: datetime | None = None,
        reason: str = "",
    ) -> dict[str, Any]:
        """Traceably reclassify or update payment proof / economic date on a confirmed entry.

        Preserves the full revision history in `revision_history` and writes an immutable
        `AuditLogEntry` without ever deleting or silently altering financial records.
        """
        tx = self._db.scalar(
            select(AccountingTransaction).where(
                AccountingTransaction.id == transaction_id,
                AccountingTransaction.company_id == tenant.company_id,
            )
        )
        if tx is None:
            raise ValueError("Transaction not found")
        if not reason or not reason.strip():
            raise ValueError("Justification / reason is required for audited reclassification")

        now_iso = datetime.now(timezone.utc).isoformat()
        extra = dict(tx.extra_data or {})
        prev_state = {
            "category": tx.category,
            "transaction_date": tx.transaction_date.isoformat() if tx.transaction_date else None,
            "payment_verified": is_payment_verified(tx),
            "receivable_verified": is_receivable_verified(tx),
            "accounting_status": tx.accounting_status,
        }
        changes: dict[str, Any] = {}

        if new_category and new_category.strip() and new_category.strip() != tx.category:
            tx.category = new_category.strip()
            changes["category"] = tx.category
        if economic_date is not None:
            dt_utc = economic_date if economic_date.tzinfo else economic_date.replace(tzinfo=timezone.utc)
            if extra.get("economic_period_end") and not extra.get("original_economic_period_end"):
                extra["original_economic_period_end"] = extra["economic_period_end"]
            extra["economic_date"] = dt_utc.date().isoformat()
            extra["economic_period_end"] = extra["economic_date"]
            if not extra.get("original_posted_date"):
                extra["original_posted_date"] = tx.transaction_date.isoformat() if tx.transaction_date else None
            tx.transaction_date = dt_utc
            changes["transaction_date"] = dt_utc.isoformat()
        if target_payment_verified is not None:
            extra["payment_verified"] = bool(target_payment_verified)
            extra["uncollected_receivable"] = not bool(target_payment_verified)
            if target_payment_verified:
                extra["settlement_verified_at"] = now_iso
            changes["payment_verified"] = bool(target_payment_verified)
        if target_receivable_verified is not None:
            extra["receivable_verified"] = bool(target_receivable_verified)
            changes["receivable_verified"] = bool(target_receivable_verified)

        history = list(tx.revision_history or [])
        history.append({
            "timestamp": now_iso,
            "actor_user_id": str(actor_user_id),
            "reason": reason.strip(),
            "previous_state": prev_state,
            "changes": changes,
        })
        tx.revision_history = history
        tx.extra_data = extra
        flag_modified(tx, "revision_history")
        flag_modified(tx, "extra_data")

        self._db.add(
            AuditLogEntry(
                actor_user_id=actor_user_id,
                action="accounting.reclassify_confirmed_entry",
                target_type="accounting_transaction",
                target_id=str(tx.id),
                company_id=tenant.company_id,
                safe_metadata={
                    "reason": reason.strip()[:200],
                    "changed_fields": sorted(changes.keys()),
                },
            )
        )
        self._db.commit()
        self._db.refresh(tx)
        return {
            "id": str(tx.id),
            "category": tx.category,
            "transaction_date": tx.transaction_date.isoformat(),
            "payment_verified": is_payment_verified(tx),
            "receivable_verified": is_receivable_verified(tx),
            "revision_history": list(tx.revision_history or []),
        }
