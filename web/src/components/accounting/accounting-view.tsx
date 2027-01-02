"use client";

import React, { useState, useEffect, useCallback, useMemo, useRef } from "react";
import Link from "next/link";
import { OcrAccountingInbox } from "@/components/accounting/ocr-accounting-inbox";
import { SelectedDocumentInvoices } from "@/components/accounting/selected-document-invoices";
import { TaxIntelligencePanel } from "@/components/accounting/tax-intelligence-panel";
import { TransactionsReceiptsWorkspace } from "@/components/transactions/transactions-receipts-workspace";
import {
  ReceiptText,
  AlertTriangle,
  ArrowUpRight,
  ArrowDownRight,
  RefreshCw,
  Plus,
  Plug,
  CheckCircle2,
  Clock,
  Sparkles,
  ShieldAlert,
  Filter,
  Scale,
  Wallet,
  Percent,
  FileCheck2,
  Eye,
  SlidersHorizontal,
  BookOpenCheck,
  TrendingUp,
  Download,
  Printer,
  FileSpreadsheet,
  FileText,
  Upload,
  Check,
  X,
  ChevronDown,
  BarChart3,
  ShieldCheck,
} from "lucide-react";
import { getAuthHeaders } from "@/lib/api-headers";
import { HorizontalScroller } from "@/components/shell/horizontal-scroller";
import { DisplayAmount } from "@/components/common/display-amount";
import {
  DynamicKpiTile,
  KpiLibraryDrawer,
  type DynamicKpiItem,
  type KpiPresetOption,
} from "@/components/common/kpi-library-drawer";
import { useLocale } from "@/lib/i18n/locale-context";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { getAccountingUiCopy } from "@/lib/i18n/accounting-ui-copy";
import { simpleFinancesCopy } from "@/lib/i18n/simple-finances-copy";
import { FINANCE_CASH_COPY } from "@/lib/i18n/finance-cash-copy";
import { useOptionalSession } from "@/lib/session-context";
import {
  InvoiceDetailDrawer,
  type EnrichedInvoiceItem,
  type LinkedLedgerEntry,
} from "@/components/accounting/invoice-detail-drawer";

interface SourceDossierLineItem {
  description: string;
  quantity?: number | null;
  unit_price?: number | null;
  amount?: number | null;
}

interface SourceDossierPreparedEntry {
  debit_account_code: string;
  debit_account_fr: string;
  debit_account_en: string;
  credit_account_code: string;
  credit_account_fr: string;
  credit_account_en: string;
  amount: number;
  description_fr: string;
  description_en: string;
}

interface SourceDossierPayload {
  source_name: string;
  context_kind: string;
  document_role_fr: string;
  document_role_en: string;
  summary_fr: string;
  summary_en: string;
  issuer_name?: string | null;
  recipient_name?: string | null;
  invoice_number?: string | null;
  po_number?: string | null;
  issue_date?: string | null;
  due_date?: string | null;
  period_label?: string | null;
  currency?: string;
  subtotal_amount?: number | null;
  tax_amount?: number | null;
  total_amount?: number | null;
  taxes_included_in_document?: boolean;
  tax_status_note_fr?: string | null;
  tax_status_note_en?: string | null;
  line_items?: SourceDossierLineItem[];
  prepared_entries?: SourceDossierPreparedEntry[];
  accountant_notes_fr?: string | null;
  accountant_notes_en?: string | null;
  is_posted_to_ledger?: boolean;
  can_export_client_pdf?: boolean;
}

interface FinancialStatementsPayload {
  available: boolean;
  scope?: "selected" | "company";
  currency?: string;
  period_start?: string | null;
  period_end?: string | null;
  confirmed_tx_count?: number;
  confirmed_inv_count?: number;
  company_confirmed_tx_count?: number;
  source_dossier?: SourceDossierPayload | null;
  taxes_summary?: {
    collected_payable?: number;
    input_credits?: number;
    net_payable?: number;
  };
  general_ledger?: Array<{
    id: string;
    date: string;
    description: string;
    debit_account: string;
    credit_account: string;
    amount: number;
    currency: string;
    reconciled: boolean;
  }>;
  trial_balance?: {
    available?: boolean;
    accounts?: Array<{
      account_code: string;
      account_name_fr: string;
      account_name_en: string;
      account_type: string;
      account_class_fr?: string;
      account_class_en?: string;
      debit: number;
      credit: number;
    }>;
    total_debit?: number;
    total_credit?: number;
    is_balanced?: boolean;
  };
  income_statement?: {
    available?: boolean;
    revenue?: number;
    cogs?: number;
    gross_profit?: number;
    operating_expenses?: number;
    net_income?: number;
    expense_breakdown?: Array<{
      account_code: string;
      account_name_fr: string;
      account_name_en: string;
      amount: number;
    }>;
  };
  balance_sheet?: {
    available?: boolean;
    assets?: number;
    liabilities?: number;
    retained_earnings?: number;
    liabilities_and_equity?: number;
    is_balanced?: boolean;
    asset_breakdown?: Array<{
      account_code: string;
      account_name_fr: string;
      account_name_en: string;
      amount: number;
    }>;
    liability_breakdown?: Array<{
      account_code: string;
      account_name_fr: string;
      account_name_en: string;
      amount: number;
    }>;
    scope_note_fr?: string;
    scope_note_en?: string;
  };
  bank_reconciliation?: {
    available?: boolean;
    reconciled_count?: number;
    unreconciled_count?: number;
  };
}

interface PendingProposalItem {
  kind: "transaction" | "invoice";
  id: string;
  title: string;
  subtitle?: string | null;
  amount: number;
  currency: string;
  date?: string | null;
  category?: string | null;
  source_module?: string | null;
  direction?: "revenue" | "expense";
  status?: string | null;
  rationale?: string | null;
}

interface DepartmentProfitRow {
  department: string;
  sales?: number | null;
  profit?: number | null;
  expenses?: number | null;
  net_amount?: number | null;
  margin_pct?: number | null;
}

interface ProductProfitRow {
  product: string;
  profit: number;
  sales: number;
  margin_pct?: number | null;
  rows?: number | null;
}

interface CashDueSummary {
  currency?: string | null;
  forecast_status?: string;
  expected_incoming_receivables?: number | null;
  expected_outgoing_payables?: number | null;
}

interface FinancialOverview {
  data_type?: string;
  is_projection?: boolean;
  total_revenue?: number;
  total_expenses?: number;
  cogs?: number;
  net_income?: number;
  net_profit?: number;
  gross_profit?: number;
  gross_margin_pct?: number;
  operating_margin_pct?: number;
  profit_margin?: number;
  unpaid_invoices_count?: number;
  unpaid_invoices_amount?: number;
  receivables?: {
    unpaid_count?: number;
    total_due?: number;
    overdue_count?: number;
    overdue_amount?: number;
  };
  payables?: {
    unpaid_count?: number;
    total_due?: number;
    overdue_count?: number;
    overdue_amount?: number;
  };
  taxes_total?: number;
  pending_entries_count?: number;
  incomplete_cogs_warning?: boolean;
  growth_comparison_note_fr?: string | null;
  growth_comparison_note_en?: string | null;
  imported_summary_audit_warnings?: Array<{
    transaction_id: string;
    description: string;
    amount: number;
    currency: string;
    transaction_date?: string | null;
    missing_cogs?: boolean;
    reason_fr: string;
    reason_en: string;
  }>;
  currency?: string;
  currency_confirmed?: boolean;
  currency_provenance?: string;
  transactions_count?: number;
  confirmed_transactions_count?: number;
  source_context?: {
    state: string | null;
    selection: string | null;
    name: string | null;
    provider?: string | null;
    diagnostic_code?: string | null;
    diagnostic_message_fr?: string | null;
    diagnostic_message_en?: string | null;
    entity_counts?: Record<string, number> | null;
    last_synchronized_at?: string | null;
    reauthorization_required?: boolean;
    authorize_path?: string | null;
  };
  ledger_status?: {
    has_confirmed_entries?: boolean;
    confirmed_tx_count?: number;
    confirmed_inv_count?: number;
    company_confirmed_tx_count?: number;
    posted_revenue?: number | null;
    posted_cogs?: number | null;
    operating_expenses?: number | null;
    net_profit?: number | null;
    total_debit?: number;
    total_credit?: number;
    is_balanced?: boolean;
    taxes_summary?: {
      collected_payable?: number;
      input_credits?: number;
      net_payable?: number;
    };
    currency?: string;
  };
  visible_kpis?: DynamicKpiItem[];
  headline_kpis?: DynamicKpiItem[];
  kpi_library?: DynamicKpiItem[];
  presets_available?: KpiPresetOption[];
  preferences?: { preset?: string };
  ar_aging?: Record<string, number>;
  ap_aging?: Record<string, number>;
  payment_maturities?: Array<{
    invoice_id: string;
    invoice_number: string;
    party_name: string;
    invoice_type: string;
    due_date: string;
    days_until_due: number;
    remaining_amount: number;
    currency: string;
  }>;
  chart?: {
    available?: boolean;
    origin?: string;
    context_kind?: string;
    title_fr?: string;
    title_en?: string;
    subtitle_fr?: string;
    subtitle_en?: string;
    primary_label_fr?: string;
    primary_label_en?: string;
    secondary_label_fr?: string | null;
    secondary_label_en?: string | null;
    tax_status_note_fr?: string | null;
    tax_status_note_en?: string | null;
    series?: Array<{
      period: string;
      revenue?: number | null;
      sales?: number | null;
      profit?: number | null;
      expenses?: number | null;
      inflows?: number | null;
      outflows?: number | null;
      primary_value?: number | null;
      secondary_value?: number | null;
      has_activity?: boolean;
    }>;
  };
  epistemological_tiers?: {
    imported_financials?: Record<string, unknown>;
    detected_analysis?: {
      sources?: Array<{
        dataset_id: string;
        name: string;
        format: string;
        natures: string[];
        row_count: number;
        distinct_orders?: number | null;
        currency: string;
        currency_confirmed: boolean;
        min_date?: string | null;
        max_date?: string | null;
      }>;
      profitability_by_product?: ProductProfitRow[];
      profitability_by_department?: DepartmentProfitRow[];
    };
    accounting_proposals?: {
      total_pending_count?: number;
      existing_proposals_count?: number;
      unproposed_periods_count?: number;
      proposal_sync_status?: "pending_review" | "ready_to_propose" | "synced_to_ledger" | "no_data";
      pending_items?: PendingProposalItem[];
      can_generate_from_selected_source?: boolean;
    };
    confirmed_accounting?: Record<string, unknown>;
  };
}

interface MarginsResponse {
  gross_profit?: number;
  gross_margin_pct?: number;
  operating_profit?: number;
  operating_margin_pct?: number;
  total_revenue?: number;
}

interface AnomalyItem {
  id: string;
  date: string;
  category: string;
  description: string;
  amount: number;
  category_average?: number;
  percentage_above_average?: number;
  reason: string;
}

interface TransactionItem extends LinkedLedgerEntry {
  tax_amount?: number;
  verification_status?: string;
  accounting_status?: string;
  source_module?: string;
  classification_rationale?: string | null;
  extra_data?: Record<string, unknown>;
}

type PeriodFilter = "all" | "this_month" | "last_30d" | "quarter" | "year";
type StatusFilter = "all" | "confirmed" | "to_verify" | "paid" | "unpaid";
type SourceFilter = "all" | "retail" | "crm" | "ocr" | "manual";
type WorkspaceTab = "comparative" | "receivables" | "payables";
type MainTab = "overview" | "sales" | "realtime" | "records" | "ledger" | "audit" | "tax" | "revenue" | "expenses" | "documents";
type RecordsSubView = "transactions" | "pending" | "invoices" | "ocr";

const EXTERNAL_SOURCE_KEYS = [
  "source",
  "connector",
  "provider",
  "import_source",
  "bank",
  "origin",
  "source_module",
];
const INITIAL_ACCOUNTING_LIMIT = 150;
const MAX_ACCOUNTING_LIMIT = 200;

function externalSource(extra: Record<string, unknown> | undefined): string | null {
  if (!extra) return null;
  for (const key of EXTERNAL_SOURCE_KEYS) {
    const value = extra[key];
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  return null;
}

function classifySourceBucket(rawSource: string | null | undefined): Exclude<SourceFilter, "all"> {
  if (!rawSource) return "manual";
  const s = rawSource.toLowerCase();
  if (
    s.includes("retail") ||
    s.includes("shopify") ||
    s.includes("woo") ||
    s.includes("commerce") ||
    s.includes("pos")
  ) {
    return "retail";
  }
  if (s.includes("crm") || s.includes("client") || s.includes("deal")) {
    return "crm";
  }
  if (
    s.includes("ocr") ||
    s.includes("pdf") ||
    s.includes("scan") ||
    s.includes("xlsx") ||
    s.includes("import") ||
    s.includes("doc") ||
    s.includes("dataset")
  ) {
    return "ocr";
  }
  return "manual";
}

function matchesPeriod(isoDate: string | undefined, period: PeriodFilter): boolean {
  if (period === "all" || !isoDate) return true;
  const dt = new Date(isoDate);
  if (isNaN(dt.getTime())) return true;
  const now = new Date();
  if (period === "this_month") {
    return dt.getUTCFullYear() === now.getUTCFullYear() && dt.getUTCMonth() === now.getUTCMonth();
  }
  if (period === "last_30d") {
    return now.getTime() - dt.getTime() <= 30 * 86_400_000;
  }
  if (period === "quarter") {
    const qNow = Math.floor(now.getUTCMonth() / 3);
    const qDt = Math.floor(dt.getUTCMonth() / 3);
    return dt.getUTCFullYear() === now.getUTCFullYear() && qNow === qDt;
  }
  if (period === "year") {
    return dt.getUTCFullYear() === now.getUTCFullYear();
  }
  return true;
}

function enrichDuplicateFlags(
  invoices: EnrichedInvoiceItem[],
  isFr: boolean
): EnrichedInvoiceItem[] {
  const groups = new Map<string, EnrichedInvoiceItem[]>();
  for (const inv of invoices) {
    const key = [
      (inv.invoice_number || "").trim().toLowerCase(),
      (inv.party_name || "").trim().toLowerCase(),
      Number(inv.total_amount || 0).toFixed(2),
      (inv.issue_date || "").slice(0, 10),
    ].join("|");
    const bucket = groups.get(key) ?? [];
    bucket.push(inv);
    groups.set(key, bucket);
  }

  return invoices.map((inv) => {
    const key = [
      (inv.invoice_number || "").trim().toLowerCase(),
      (inv.party_name || "").trim().toLowerCase(),
      Number(inv.total_amount || 0).toFixed(2),
      (inv.issue_date || "").slice(0, 10),
    ].join("|");
    const peers = groups.get(key) ?? [];
    const hasPeerDuplicate = peers.length > 1;
    const explicitDup =
      Boolean(inv.duplicate_warning) ||
      Boolean(inv.extra_data && inv.extra_data["duplicate_warning"]);

    if (!hasPeerDuplicate && !explicitDup) return inv;
    return {
      ...inv,
      duplicate_warning: true,
      duplicate_reason:
        inv.duplicate_reason ||
        (isFr
          ? `Doublon potentiel détecté : numéro ${inv.invoice_number}, tiers « ${inv.party_name} », montant ${Number(inv.total_amount).toFixed(2)} ${inv.currency} et date ${inv.issue_date.slice(0, 10)} identiques.`
          : `Potential duplicate detected: matching number ${inv.invoice_number}, counterparty "${inv.party_name}", amount ${Number(inv.total_amount).toFixed(2)} ${inv.currency}, and date ${inv.issue_date.slice(0, 10)}.`),
    };
  });
}

function kpiIconForKey(key: string): React.ReactNode {
  if (key.includes("cash") || key.includes("working_capital")) return <Wallet size={14} />;
  if (key.includes("margin") || key.includes("growth") || key.includes("ratio")) return <Percent size={14} />;
  if (key.includes("invoice") || key.includes("ar_") || key.includes("ap_")) return <FileCheck2 size={14} />;
  if (key.includes("pending")) return <Clock size={14} />;
  if (key.includes("tax")) return <Scale size={14} />;
  if (key.includes("profit") || key.includes("sales") || key.includes("revenue")) return <TrendingUp size={14} />;
  return <BarChart3 size={14} />;
}

export function AccountingView({ initialTab }: { initialTab?: MainTab } = {}) {
  const { locale } = useLocale();
  const t = getAppTranslations(locale);
  const ac = getAccountingUiCopy(locale);
  const simple = simpleFinancesCopy(locale);
  const isFr = locale.toLowerCase().startsWith("fr");
  const session = useOptionalSession();

  const userPerms = Array.isArray(session?.identity?.user?.permissions)
    ? session.identity.user.permissions
    : [];
  const isPlatformAdmin = Boolean(session?.identity?.user?.is_platform_admin);

  const canReadAccounting =
    isPlatformAdmin ||
    userPerms.includes("accounting:read") ||
    userPerms.includes("accounting:write");

  const canWriteAccounting = isPlatformAdmin || userPerms.includes("accounting:write");

  const [loading, setLoading] = useState(true);
  const [loadErrorState, setLoadErrorState] = useState<{
    kind: "module_inactive" | "forbidden" | "error";
    detail?: string;
  } | null>(null);
  const [partialWarnings, setPartialWarnings] = useState<string[]>([]);
  const loadError = loadErrorState !== null;
  const [loadedSourceKey, setLoadedSourceKey] = useState<string | null>(null);
  const loadSequence = useRef(0);
  const activeLoadController = useRef<AbortController | null>(null);
  const sourceKey = `${session?.identity?.company?.id ?? ""}:${session?.identity?.user?.id ?? ""}:${session?.sourceRevision ?? 0}`;
  const sourceSelectionState = session?.sourceSelectionState;
  const [refreshing, setRefreshing] = useState(false);
  const [invoiceLimit, setInvoiceLimit] = useState(INITIAL_ACCOUNTING_LIMIT);
  const [overview, setOverview] = useState<FinancialOverview | null>(null);
  const [cashDue, setCashDue] = useState<CashDueSummary | null>(null);
  const [margins, setMargins] = useState<MarginsResponse | null>(null);
  const [invoices, setInvoices] = useState<EnrichedInvoiceItem[]>([]);
  const [transactions, setTransactions] = useState<TransactionItem[]>([]);
  const [anomalies, setAnomalies] = useState<AnomalyItem[]>([]);

  const userRole = String(session?.identity?.user?.role ?? "").toLowerCase();
  const userJobTitle = String((session?.identity?.user as { job_title?: string } | undefined)?.job_title ?? "").toLowerCase();
  const isAccountantTitle = /\b(cpa|comptable|accountant|bookkeeper|auditeur|auditor|fiscaliste)\b/.test(userJobTitle);
  const isAccountantRole =
    isPlatformAdmin ||
    userRole === "accountant" ||
    userPerms.includes("accounting:cpa_workspace") ||
    (userRole !== "owner" && isAccountantTitle && userPerms.includes("accounting:write"));

  // 4 Simple Tabs + Sub-views (role-adapted automatically from permissions — zero manual toggle)
  const [mainTab, setMainTab] = useState<MainTab>(initialTab ?? "overview");
  const accountingExperience: "entrepreneur" | "accountant" = isAccountantRole ? "accountant" : "entrepreneur";
  const canOpenAdvanced = canReadAccounting && (isAccountantRole || canWriteAccounting);
  const [recordsView, setRecordsView] = useState<RecordsSubView>("transactions");
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("comparative");
  const [ledgerFilter, setLedgerFilter] = useState<"all" | "revenue" | "expense">("all");
  const [periodFilter, setPeriodFilter] = useState<PeriodFilter>("all");
  const [ledgerScope, setLedgerScope] = useState<"selected" | "company">("selected");
  const ledgerSourceKey = useRef(sourceKey);

  useEffect(() => {
    if (ledgerSourceKey.current !== sourceKey) {
      ledgerSourceKey.current = sourceKey;
      setLedgerScope("selected");
    }
  }, [sourceKey]);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [sourceFilter, setSourceFilter] = useState<SourceFilter>("all");
  const [currencyFilter, setCurrencyFilter] = useState<string>("all");

  // Interactive Drill-downs & Modals
  const [selectedInvoice, setSelectedInvoice] = useState<EnrichedInvoiceItem | null>(null);
  const [selectedTransaction, setSelectedTransaction] = useState<TransactionItem | null>(null);
  const [highlightedTxId, setHighlightedTxId] = useState<string | null>(null);
  const [statements, setStatements] = useState<FinancialStatementsPayload | null>(null);
  const [statementTab, setStatementTab] = useState<
    "trial_balance" | "income_statement" | "balance_sheet" | "reconciliation"
  >("trial_balance");
  const [kpiDrawerOpen, setKpiDrawerOpen] = useState(false);
  const [proposingEntries, setProposingEntries] = useState(false);

  // Interactive Chart & Category Drill-down
  const [selectedChartPeriod, setSelectedChartPeriod] = useState<string | null>(null);
  const [selectedDeptRow, setSelectedDeptRow] = useState<DepartmentProfitRow | null>(null);

  // Quick Approval Actions
  const [reviewingKey, setReviewingKey] = useState<string | null>(null);
  const [actionFeedback, setActionFeedback] = useState<{ tone: "ok" | "err"; text: string } | null>(null);

  // Export Menu
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [exportingFmt, setExportingFmt] = useState<string | null>(null);

  // New Manual Entry Modal
  const [newEntryOpen, setNewEntryOpen] = useState(false);
  const [submittingEntry, setSubmittingEntry] = useState(false);
  const [entryForm, setEntryForm] = useState({
    transaction_date: new Date().toISOString().slice(0, 10),
    transaction_type: "revenue" as "revenue" | "expense",
    category: "sales",
    description: "",
    amount: "",
    tax_amount: "0",
    currency: "CAD",
    reference_id: "",
    is_confirmed: true,
  });

  const loadData = useCallback(async () => {
    if (sourceSelectionState) return;
    activeLoadController.current?.abort();
    const controller = new AbortController();
    activeLoadController.current = controller;
    const timeoutId = window.setTimeout(() => controller.abort(), 45_000);
    const sequence = ++loadSequence.current;
    setLoading(true);
    setLoadErrorState(null);
    setPartialWarnings([]);
    setCashDue(null);
    setSelectedInvoice(null);
    setHighlightedTxId(null);
    try {
      const headers = getAuthHeaders();
      const scopeSuffix = ledgerScope === "company" ? "&scope=company" : "";
      const signal = controller.signal;
      const ovResp = await fetch(`/api/v1/accounting/overview?period=${encodeURIComponent(periodFilter)}`, {
        headers,
        signal,
      });
      if (!ovResp.ok) {
        if (sequence !== loadSequence.current) return;
        let errCode = "";
        let errDetail = "";
        try {
          const body = (await ovResp.json()) as {
            detail?: string | { code?: string; message?: string; module?: string };
            error?: { code?: string; message?: string; details?: { module?: string } };
          };
          if (body?.error && typeof body.error === "object") {
            errCode = String(body.error.code || "");
            errDetail = String(body.error.message || "");
          } else if (typeof body?.detail === "object" && body.detail !== null) {
            errCode = String(body.detail.code || "");
            errDetail = String(body.detail.message || "");
          } else if (typeof body?.detail === "string") {
            errDetail = body.detail;
          }
        } catch {
          /* ignore non-JSON body */
        }
        setOverview(null);
        setMargins(null);
        setStatements(null);
        setInvoices([]);
        setTransactions([]);
        setAnomalies([]);
        if (ovResp.status === 403 && (errCode === "module_inactive" || errCode === "MODULE_NOT_ENTITLED")) {
          setLoadErrorState({ kind: "module_inactive", detail: errDetail || undefined });
        } else if (ovResp.status === 403) {
          setLoadErrorState({ kind: "forbidden", detail: errDetail || undefined });
        } else {
          setLoadErrorState({ kind: "error", detail: errDetail || undefined });
        }
        setLoadedSourceKey(sourceKey);
        return;
      }

      const ovData = await ovResp.json();
      const secondarySpecs: Array<{ label: string; promise: Promise<Response> }> = [
        { label: isFr ? "Marges" : "Margins", promise: fetch("/api/v1/accounting/margins", { headers, signal }) },
        { label: isFr ? "Factures" : "Invoices", promise: fetch(`/api/v1/accounting/invoices?limit=${invoiceLimit}${scopeSuffix}`, { headers, signal }) },
        { label: isFr ? "Transactions" : "Transactions", promise: fetch(`/api/v1/accounting/transactions?limit=${invoiceLimit}${scopeSuffix}`, { headers, signal }) },
        { label: isFr ? "Anomalies" : "Anomalies", promise: fetch("/api/v1/accounting/anomalies", { headers, signal }) },
        { label: isFr ? "États financiers" : "Financial statements", promise: fetch(`/api/v1/accounting/statements?scope=${ledgerScope}`, { headers, signal }) },
        { label: FINANCE_CASH_COPY[locale][0], promise: fetch("/api/v1/accounting/forecast/cashflow?horizon_days=30", { headers, signal }) },
      ];
      const settled = await Promise.allSettled(secondarySpecs.map((s) => s.promise));
      const warnings: string[] = [];
      const parseOptional = async (idx: number) => {
        const res = settled[idx];
        if (res.status === "fulfilled" && res.value.ok) {
          try {
            return await res.value.json();
          } catch {
            warnings.push(secondarySpecs[idx].label);
            return null;
          }
        }
        warnings.push(secondarySpecs[idx].label);
        return null;
      };
      const [mgData, invData, txData, anomData, stmtData, cashDueData] = await Promise.all([
        parseOptional(0),
        parseOptional(1),
        parseOptional(2),
        parseOptional(3),
        parseOptional(4),
        parseOptional(5),
      ]);
      if (sequence !== loadSequence.current) return;
      const rawList: EnrichedInvoiceItem[] = Array.isArray(invData)
        ? invData
        : Array.isArray(invData?.invoices)
          ? invData.invoices
          : [];
      setOverview(ovData);
      setMargins(mgData);
      setStatements(stmtData);
      setCashDue(cashDueData);
      setInvoices(
        rawList.map((inv) => ({
          ...inv,
          remaining_amount:
            inv.remaining_amount ??
            Math.max(0, Number(inv.total_amount || 0) - Number(inv.paid_amount || 0)),
        }))
      );
      setTransactions(
        Array.isArray(txData)
          ? txData.map((row: TransactionItem & { date?: string }) => ({
              ...row,
              transaction_date: row.transaction_date || row.date || "",
              extra_data: row.extra_data && typeof row.extra_data === "object" ? row.extra_data : {},
            }))
          : []
      );
      setAnomalies(Array.isArray(anomData?.anomalies) ? anomData.anomalies : []);
      setPartialWarnings(warnings);
      setLoadedSourceKey(sourceKey);
    } catch {
      if (sequence !== loadSequence.current) return;
      setOverview(null);
      setMargins(null);
      setStatements(null);
      setInvoices([]);
      setTransactions([]);
      setAnomalies([]);
      setLoadErrorState({ kind: "error" });
      setLoadedSourceKey(sourceKey);
    } finally {
      window.clearTimeout(timeoutId);
      if (activeLoadController.current === controller) {
        activeLoadController.current = null;
      }
      if (sequence === loadSequence.current) setLoading(false);
    }
  }, [invoiceLimit, isFr, locale, ledgerScope, periodFilter, sourceKey, sourceSelectionState]);

  useEffect(() => {
    void loadData();
    return () => {
      loadSequence.current += 1;
      activeLoadController.current?.abort();
    };
  }, [loadData]);

  const handleRefresh = async () => {
    setRefreshing(true);
    await loadData();
    setRefreshing(false);
  };

  const overviewCurrency = overview?.currency || "CAD";
  const currency = overviewCurrency;

  useEffect(() => {
    setEntryForm((prev) => ({ ...prev, currency }));
  }, [currency]);

  const [deepLinkOrder, setDeepLinkOrder] = useState<string | null>(null);
  const [deepLinkMode, setDeepLinkMode] = useState<"realtime" | "historical" | null>(null);
  const [realtimeSummary, setRealtimeSummary] = useState<{
    as_of?: string;
    currency?: string;
    has_live_activity?: boolean;
    invoices_today_count?: number;
    payments_received_today?: number;
    bank_settled_today?: number;
    refunds_today?: number;
    pending_approvals_count?: number;
    recent_sales?: Array<{
      id: string;
      invoice_number: string;
      source_provider: string;
      channel: string;
      total: number;
      currency: string;
      status: string;
      occurred_at?: string | null;
    }>;
  } | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const tabParam = (params.get("tab") || "").toLowerCase();
    const orderParam = params.get("order") || params.get("invoice");
    const modeParam = params.get("mode");
    if (orderParam) setDeepLinkOrder(orderParam);
    if (modeParam === "historical" || modeParam === "history") setDeepLinkMode("historical");
    else if (modeParam === "realtime" || modeParam === "live") setDeepLinkMode("realtime");
    if (tabParam === "tax") {
      setMainTab("tax");
    } else if (tabParam === "ledger") {
      setMainTab("ledger");
    } else if (tabParam === "audit") {
      setMainTab("audit");
    } else if (tabParam === "sales" || tabParam === "transactions" || window.location.hash === "#transactions-receipts") {
      setMainTab("sales");
    } else if (tabParam === "realtime") {
      setMainTab("realtime");
    } else if (window.location.hash === "#ocr-documents") {
      setMainTab("records");
      setRecordsView("ocr");
    }
  }, []);

  useEffect(() => {
    if (mainTab !== "realtime") return;
    let cancelled = false;
    void (async () => {
      try {
        const res = await fetch("/api/v1/accounting/realtime-summary", { headers: getAuthHeaders() });
        if (!res.ok) return;
        const body = await res.json();
        if (!cancelled) setRealtimeSummary(body);
      } catch {
        if (!cancelled) setRealtimeSummary(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [mainTab]);

  const invoicesWithDuplicates = useMemo(
    () => enrichDuplicateFlags(invoices, isFr),
    [invoices, isFr]
  );

  const duplicateInvoices = useMemo(
    () => invoicesWithDuplicates.filter((inv) => inv.duplicate_warning),
    [invoicesWithDuplicates]
  );

  const availableCurrencies = useMemo(() => {
    const set = new Set<string>();
    if (overview?.currency) set.add(overview.currency);
    invoices.forEach((i) => i.currency && set.add(i.currency));
    transactions.forEach((tx) => tx.currency && set.add(tx.currency));
    if (set.size === 0) set.add("CAD");
    return Array.from(set);
  }, [overview, invoices, transactions]);

  const filteredInvoices = useMemo(() => {
    return invoicesWithDuplicates.filter((inv) => {
      if (!matchesPeriod(inv.issue_date || inv.due_date, periodFilter)) return false;
      if (currencyFilter !== "all" && inv.currency !== currencyFilter) return false;
      const srcBucket = classifySourceBucket(inv.source_module || externalSource(inv.extra_data));
      if (sourceFilter !== "all" && srcBucket !== sourceFilter) return false;

      if (statusFilter === "confirmed" && inv.is_confirmed === false) return false;
      if (statusFilter === "to_verify" && inv.is_confirmed !== false && inv.status !== "to_verify")
        return false;
      if (statusFilter === "paid" && inv.status !== "paid" && inv.remaining_amount > 0.005)
        return false;
      if (statusFilter === "unpaid" && (inv.status === "paid" || inv.remaining_amount <= 0.005))
        return false;
      return true;
    });
  }, [invoicesWithDuplicates, periodFilter, currencyFilter, sourceFilter, statusFilter]);

  const receivableInvoices = useMemo(
    () => filteredInvoices.filter((inv) => inv.invoice_type === "receivable"),
    [filteredInvoices]
  );
  const payableInvoices = useMemo(
    () => filteredInvoices.filter((inv) => inv.invoice_type === "payable"),
    [filteredInvoices]
  );

  const filteredTransactions = useMemo(() => {
    return transactions.filter((tx) => {
      if (ledgerFilter !== "all" && tx.transaction_type !== ledgerFilter) return false;
      if (!matchesPeriod(tx.transaction_date, periodFilter)) return false;
      if (currencyFilter !== "all" && tx.currency !== currencyFilter) return false;
      const srcBucket = classifySourceBucket(tx.source_module || externalSource(tx.extra_data));
      if (sourceFilter !== "all" && srcBucket !== sourceFilter) return false;
      if (statusFilter === "confirmed" && tx.is_confirmed === false) return false;
      if (
        statusFilter === "to_verify" &&
        tx.is_confirmed !== false &&
        tx.status !== "pending" &&
        tx.verification_status !== "to_verify"
      )
        return false;
      return true;
    });
  }, [transactions, ledgerFilter, periodFilter, currencyFilter, sourceFilter, statusFilter]);

  const pendingItems: PendingProposalItem[] = useMemo(() => {
    const map = new Map<string, PendingProposalItem>();
    const serverItems = overview?.epistemological_tiers?.accounting_proposals?.pending_items ?? [];
    for (const item of serverItems) {
      map.set(`${item.kind}:${item.id}`, item);
    }
    for (const tx of transactions) {
      const pending =
        (tx.is_confirmed === false ||
          tx.verification_status === "to_verify" ||
          tx.status === "pending" ||
          tx.status === "proposed") &&
        tx.status !== "rejected";
      if (!pending) continue;
      const key = `transaction:${tx.id}`;
      if (!map.has(key)) {
        map.set(key, {
          kind: "transaction",
          id: tx.id,
          title: tx.description || tx.category,
          subtitle: `${tx.category} · ${tx.source_module || externalSource(tx.extra_data) || "journal"}`,
          amount: Math.abs(Number(tx.amount || 0)),
          currency: tx.currency || currency,
          date: tx.transaction_date ? tx.transaction_date.slice(0, 10) : null,
          category: tx.category,
          source_module: tx.source_module || "dataset_import",
          direction: tx.transaction_type === "revenue" ? "revenue" : "expense",
          status: tx.verification_status || tx.status || "to_verify",
        });
      }
    }
    for (const inv of invoices) {
      const typedInv = inv as EnrichedInvoiceItem & {
        verification_status?: string;
        document_nature?: string;
      };
      const pending =
        (typedInv.is_confirmed === false ||
          typedInv.verification_status === "to_verify" ||
          typedInv.status === "to_verify") &&
        typedInv.status !== "rejected";
      if (!pending) continue;
      const key = `invoice:${typedInv.id}`;
      if (!map.has(key)) {
        map.set(key, {
          kind: "invoice",
          id: typedInv.id,
          title: `#${typedInv.invoice_number} — ${typedInv.party_name}`,
          subtitle: `${typedInv.invoice_type === "receivable" ? "Client (AR)" : "Fournisseur (AP)"} · ${typedInv.source_module || "document"}`,
          amount: Math.abs(Number(typedInv.total_amount || 0)),
          currency: typedInv.currency || currency,
          date: typedInv.issue_date ? typedInv.issue_date.slice(0, 10) : null,
          category: typedInv.document_nature || "invoice",
          source_module: typedInv.source_module || "ocr",
          direction: typedInv.invoice_type === "receivable" ? "revenue" : "expense",
          status: typedInv.verification_status || typedInv.status || "to_verify",
        });
      }
    }
    return Array.from(map.values());
  }, [overview, transactions, invoices, currency]);

  const totalPendingCount = Math.max(
    pendingItems.length,
    Number(overview?.epistemological_tiers?.accounting_proposals?.total_pending_count ?? 0)
  );

  // Confirmed ledger totals (legacy fallback)
  const revenue = overview?.total_revenue ?? 0;
  const expenses = overview?.total_expenses ?? 0;
  const netProfit = overview?.net_income ?? overview?.net_profit ?? revenue - expenses;

  const confirmedReceivableInvoices = useMemo(
    () =>
      receivableInvoices.filter(
        (i) => i.is_confirmed !== false && i.status !== "to_verify" && i.status !== "rejected"
      ),
    [receivableInvoices]
  );
  const confirmedPayableInvoices = useMemo(
    () =>
      payableInvoices.filter(
        (i) => i.is_confirmed !== false && i.status !== "to_verify" && i.status !== "rejected"
      ),
    [payableInvoices]
  );

  const arDue =
    overview?.receivables?.total_due ??
    confirmedReceivableInvoices
      .filter((i) => i.status !== "paid")
      .reduce((acc, i) => acc + Number(i.remaining_amount || 0), 0);
  const arCount =
    overview?.receivables?.unpaid_count ??
    confirmedReceivableInvoices.filter((i) => i.status !== "paid" && i.remaining_amount > 0).length;

  const apDue =
    overview?.payables?.total_due ??
    confirmedPayableInvoices
      .filter((i) => i.status !== "paid")
      .reduce((acc, i) => acc + Number(i.remaining_amount || 0), 0);
  const apCount =
    overview?.payables?.unpaid_count ??
    confirmedPayableInvoices.filter((i) => i.status !== "paid" && i.remaining_amount > 0).length;

  const unpaidInvoicesCount = overview?.unpaid_invoices_count ?? arCount + apCount;

  const unreconciled =
    transactions.length > 0 && transactions.every((tx) => !externalSource(tx.extra_data));

  const linkedTransactionsForSelectedInvoice = useMemo(() => {
    if (!selectedInvoice) return [];
    const invNum = (selectedInvoice.invoice_number || "").trim().toLowerCase();
    return transactions.filter((tx) => {
      const ref = (tx.reference_id || "").trim().toLowerCase();
      return (
        (invNum && ref === invNum) ||
        ref === selectedInvoice.id.toLowerCase() ||
        (tx.description && invNum && tx.description.toLowerCase().includes(invNum))
      );
    });
  }, [selectedInvoice, transactions]);

  const handleInvoiceUpdate = (updated: EnrichedInvoiceItem) => {
    setInvoices((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
    setSelectedInvoice(updated);
  };

  const handleProposeEntries = async () => {
    setProposingEntries(true);
    setActionFeedback(null);
    try {
      const resp = await fetch("/api/v1/accounting/proposals/from-selected-source", {
        method: "POST",
        headers: getAuthHeaders(),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
      if ((data.created_count ?? 0) > 0) {
        setActionFeedback({
          tone: "ok",
          text:
            data.message ||
            (isFr
              ? `${data.created_count} écriture(s) préparée(s) dans « À valider ».`
              : `${data.created_count} entry proposal(s) prepared for validation.`),
        });
      }
      await loadData();
    } catch (err) {
      setActionFeedback({
        tone: "err",
        text:
          err instanceof Error
            ? err.message
            : isFr
              ? "Erreur lors de la préparation des écritures."
              : "Error preparing journal proposals.",
      });
    } finally {
      setProposingEntries(false);
    }
  };

  const handleReviewItem = async (
    item: { kind: "transaction" | "invoice"; id: string; title: string },
    action: "approve" | "reject"
  ) => {
    const key = `${item.kind}:${item.id}`;
    setReviewingKey(key);
    setActionFeedback(null);
    try {
      const endpoint =
        item.kind === "transaction"
          ? `/api/v1/accounting/transactions/${encodeURIComponent(item.id)}/review`
          : `/api/v1/accounting/invoices/${encodeURIComponent(item.id)}/review`;
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...getAuthHeaders(),
        },
        body: JSON.stringify({ action }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
      setActionFeedback({
        tone: "ok",
        text:
          action === "approve"
            ? isFr
              ? `Approuvé et comptabilisé au Grand Livre : ${item.title}`
              : `Approved and posted to General Ledger: ${item.title}`
            : isFr
              ? `Proposition rejetée : ${item.title}`
              : `Proposal rejected: ${item.title}`,
      });
      await loadData();
    } catch (err) {
      setActionFeedback({
        tone: "err",
        text:
          err instanceof Error
            ? err.message
            : isFr
              ? "Impossible d'appliquer la décision."
              : "Unable to process review action.",
      });
    } finally {
      setReviewingKey(null);
    }
  };

  const handleExport = async (
    fmt: "pdf" | "xlsx" | "csv" | "fec" | "iif" | "json",
    audience: "accountant" | "client" = "accountant"
  ) => {
    setExportMenuOpen(false);
    setExportingFmt(audience === "client" ? "client-pdf" : fmt);
    setActionFeedback(null);
    try {
      const extraParams =
        (audience === "client" ? "&audience=client" : "") +
        (ledgerScope === "company" && audience !== "client" ? "&scope=company" : "");
      const url = `/api/v1/accounting/export?format=${fmt}&period=${encodeURIComponent(
        periodFilter
      )}&locale=${encodeURIComponent(locale || (isFr ? "fr" : "en"))}${extraParams}`;
      const resp = await fetch(url, { headers: getAuthHeaders() });
      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        throw new Error(errData.detail || `HTTP ${resp.status}`);
      }
      const blob = await resp.blob();
      const disp = resp.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="?([^"]+)"?/i);
      const fallbackExt = fmt === "fec" ? "txt" : fmt;
      const filename =
        match?.[1] || `avenqo-dossier-comptable-${new Date().toISOString().slice(0, 10)}.${fallbackExt}`;
      const objUrl = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(objUrl);
      setActionFeedback({
        tone: "ok",
        text: isFr
          ? `Export ${fmt.toUpperCase()} téléchargé (${filename}).`
          : `${fmt.toUpperCase()} export downloaded (${filename}).`,
      });
    } catch (err) {
      setActionFeedback({
        tone: "err",
        text:
          err instanceof Error
            ? err.message
            : isFr
              ? `Échec du téléchargement ${fmt.toUpperCase()}.`
              : `Failed to download ${fmt.toUpperCase()} export.`,
      });
    } finally {
      setExportingFmt(null);
    }
  };

  const handleCreateTransaction = async (e: React.FormEvent) => {
    e.preventDefault();
    const numericAmount = Number(entryForm.amount);
    const numericTax = Number(entryForm.tax_amount || 0);
    if (!Number.isFinite(numericAmount) || numericAmount <= 0 || !entryForm.description.trim()) {
      setActionFeedback({
        tone: "err",
        text: isFr
          ? "Veuillez saisir une description et un montant strictement positif."
          : "Please enter a description and a positive amount.",
      });
      return;
    }
    setSubmittingEntry(true);
    setActionFeedback(null);
    try {
      const resp = await fetch("/api/v1/accounting/transactions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...getAuthHeaders(),
        },
        body: JSON.stringify({
          transaction_date: `${entryForm.transaction_date}T12:00:00Z`,
          transaction_type: entryForm.transaction_type,
          entry_kind: "journal_entry",
          category: entryForm.category,
          description: entryForm.description.trim(),
          amount: numericAmount,
          tax_amount: Number.isFinite(numericTax) && numericTax >= 0 ? numericTax : 0,
          currency: entryForm.currency || currency,
          status: entryForm.is_confirmed ? "confirmed" : "proposed",
          is_confirmed: entryForm.is_confirmed,
          reference_id: entryForm.reference_id.trim() || null,
          source_module: "manual",
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
      setNewEntryOpen(false);
      setEntryForm({
        transaction_date: new Date().toISOString().slice(0, 10),
        transaction_type: "revenue",
        category: "sales",
        description: "",
        amount: "",
        tax_amount: "0",
        currency,
        reference_id: "",
        is_confirmed: true,
      });
      setActionFeedback({
        tone: "ok",
        text: isFr
          ? "Écriture comptable enregistrée et synchronisée au Grand Livre."
          : "Accounting entry saved and synchronized with the General Ledger.",
      });
      await loadData();
    } catch (err) {
      setActionFeedback({
        tone: "err",
        text:
          err instanceof Error
            ? err.message
            : isFr
              ? "Impossible d'enregistrer l'écriture."
              : "Unable to save accounting entry.",
      });
    } finally {
      setSubmittingEntry(false);
    }
  };

  const handleKpiClick = (item: DynamicKpiItem) => {
    const targetTab = item.action_target?.tab;
    const targetFilter = item.action_target?.filter;
    const targetSection = item.action_target?.section;

    if (targetTab === "pending") {
      setMainTab("records");
      setRecordsView("pending");
      return;
    }
    if (targetTab === "invoices") {
      setMainTab("records");
      setRecordsView("invoices");
      if (targetFilter === "receivable") setActiveTab("receivables");
      else if (targetFilter === "payable") setActiveTab("payables");
      else setActiveTab("comparative");
      return;
    }
    if (targetTab === "transactions") {
      setMainTab("records");
      setRecordsView("transactions");
      return;
    }
    if (targetTab === "ledger") {
      setMainTab("ledger");
      if (
        targetSection === "trial_balance" ||
        targetSection === "income_statement" ||
        targetSection === "balance_sheet" ||
        targetSection === "reconciliation"
      ) {
        setStatementTab(targetSection);
      }
      return;
    }
    if (targetTab === "audit") {
      setMainTab("audit");
      return;
    }
    if (targetTab === "overview") {
      if (targetSection === "profitability") {
        document.getElementById("accounting-categories")?.scrollIntoView?.({ behavior: "smooth" });
      } else {
        document.getElementById("accounting-chart")?.scrollIntoView?.({ behavior: "smooth" });
      }
      return;
    }

    if (item.key.includes("pending_validation")) {
      setMainTab("records");
      setRecordsView("pending");
    } else if (item.key.includes("invoice") || item.key.includes("ar_") || item.key.includes("ap_")) {
      setMainTab("records");
      setRecordsView("invoices");
    } else if (item.key.includes("posted_") || item.key === "net_profit" || item.key === "taxes_known") {
      setMainTab("ledger");
    } else if (item.key.includes("cash") || item.key.includes("duplicate") || item.key.includes("anomal")) {
      setMainTab("audit");
    } else {
      setMainTab("records");
      setRecordsView("transactions");
    }
  };

  const renderInvoiceTable = (list: EnrichedInvoiceItem[], emptyLabel: string) => {
    if (list.length === 0) {
      return (
        <div className="p-8 text-center rounded-xl bg-slate-50/50 dark:bg-[#060B13]/30 border border-dashed border-slate-200 dark:border-white/[0.06] text-xs text-slate-500 dark:text-[#94A3B8]">
          {emptyLabel}
        </div>
      );
    }

    return (
      <HorizontalScroller>
        <table className="w-max min-w-full text-left text-xs border-collapse">
          <thead>
            <tr className="border-b border-slate-200/80 dark:border-white/[0.08] bg-slate-50/70 dark:bg-[#060B13]/40 text-slate-500 dark:text-slate-400 font-semibold">
              <th className="py-3 px-4">{isFr ? "Facture" : "Invoice"}</th>
              <th className="py-3 px-4">{isFr ? "Tiers" : "Counterparty"}</th>
              <th className="py-3 px-4">{isFr ? "Émission / Échéance" : "Issue / Due"}</th>
              <th className="py-3 px-4">{isFr ? "Source" : "Source"}</th>
              <th className="py-3 px-4 text-right">{isFr ? "Total" : "Total"}</th>
              <th className="py-3 px-4 text-right">{isFr ? "Solde dû" : "Balance Due"}</th>
              <th className="py-3 px-4 text-right">{isFr ? "Statut & Audit" : "Status & Audit"}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-white/[0.05]">
            {list.map((inv) => {
              const isRec = inv.invoice_type === "receivable";
              const isPaid = inv.status === "paid" || inv.remaining_amount <= 0.005;
              const isUnconfirmed = inv.is_confirmed === false || inv.status === "to_verify";
              const srcName =
                inv.source_module || externalSource(inv.extra_data) || (isFr ? "Manuel" : "Manual");
              const linkedCount = transactions.filter(
                (tx) =>
                  tx.reference_id &&
                  tx.reference_id.toLowerCase() === (inv.invoice_number || "").toLowerCase()
              ).length;

              return (
                <tr
                  key={inv.id}
                  onClick={() => setSelectedInvoice(inv)}
                  className="hover:bg-blue-50/50 dark:hover:bg-[#111D3D]/50 transition-colors cursor-pointer group"
                >
                  <td className="py-3 px-4">
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setSelectedInvoice(inv);
                        }}
                        className="font-mono font-bold text-slate-900 dark:text-[#F4F7FB] group-hover:text-[#0076FF] dark:group-hover:text-[#00D4FF] underline-offset-2 group-hover:underline focus:outline-none focus:ring-2 focus:ring-[#0076FF] rounded px-1 -mx-1 cursor-pointer"
                      >
                        #{inv.invoice_number}
                      </button>
                      {inv.duplicate_warning && (
                        <span
                          title={inv.duplicate_reason || ""}
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-700 dark:text-amber-400 text-[10px] font-bold"
                        >
                          <ShieldAlert size={11} />
                          {isFr ? "Doublon ?" : "Duplicate?"}
                        </span>
                      )}
                    </div>
                    <div className="text-[10px] text-slate-400">
                      {isRec
                        ? isFr
                          ? "Compte client (AR)"
                          : "Receivable (AR)"
                        : isFr
                          ? "Compte fournisseur (AP)"
                          : "Payable (AP)"}
                      {linkedCount > 0 ? ` · ${linkedCount} ${isFr ? "écriture(s)" : "entry"}` : ""}
                    </div>
                  </td>

                  <td className="py-3 px-4 font-semibold text-slate-800 dark:text-[#F4F7FB]">
                    {inv.party_name}
                  </td>

                  <td className="py-3 px-4 text-slate-600 dark:text-[#94A3B8]">
                    <div>{inv.issue_date ? inv.issue_date.slice(0, 10) : "—"}</div>
                    <div className="text-[10px] text-slate-400">
                      {isFr ? "Éch." : "Due"} {inv.due_date ? inv.due_date.slice(0, 10) : "—"}
                    </div>
                  </td>

                  <td className="py-3 px-4">
                    <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold bg-slate-100 dark:bg-[#111D3D] text-slate-600 dark:text-slate-300">
                      {srcName}
                    </span>
                  </td>

                  <td className="py-3 px-4 font-mono font-bold text-right text-slate-900 dark:text-white">
                    <DisplayAmount
                      amount={inv.total_amount}
                      currency={inv.currency || currency}
                      locale={locale}
                      onDate={inv.issue_date ? inv.issue_date.slice(0, 10) : null}
                      align="end"
                    />
                  </td>

                  <td className="py-3 px-4 font-mono font-bold text-right text-amber-600 dark:text-amber-400">
                    <DisplayAmount
                      amount={inv.remaining_amount}
                      currency={inv.currency || currency}
                      locale={locale}
                      align="end"
                    />
                  </td>

                  <td className="py-3 px-4 text-right">
                    <div className="inline-flex items-center gap-2">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-bold ${
                          inv.status === "rejected"
                            ? "bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-400"
                            : isUnconfirmed
                              ? "bg-amber-50 text-amber-700 dark:bg-amber-950/40 dark:text-amber-400"
                              : isPaid
                                ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400"
                                : inv.status === "overdue"
                                  ? "bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-400"
                                  : "bg-blue-50 text-[#0076FF] dark:bg-blue-950/40 dark:text-[#00D4FF]"
                        }`}
                      >
                        {inv.status === "rejected"
                          ? isFr
                            ? "Rejetée"
                            : "Rejected"
                          : isUnconfirmed
                            ? isPaid
                              ? isFr
                                ? "Payé · À vérifier"
                                : "Paid · To verify"
                              : isFr
                                ? "À vérifier"
                                : "To verify"
                            : isPaid
                              ? isFr
                                ? "Payé · Confirmé"
                                : "Paid · Confirmed"
                              : inv.status === "overdue"
                                ? isFr
                                  ? "Confirmé · En retard"
                                  : "Confirmed · Overdue"
                                : isFr
                                  ? "Confirmé · Impayé"
                                  : "Confirmed · Unpaid"}
                      </span>
                      <Eye size={13} className="text-slate-400 group-hover:text-[#0076FF]" />
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </HorizontalScroller>
    );
  };

  if (sourceSelectionState) {
    const failed = sourceSelectionState === "unconfirmed";
    return (
      <div className="p-6 space-y-3" role={failed ? "alert" : "status"}>
        <p>
          {failed
            ? isFr
              ? "Impossible de confirmer la source comptable."
              : "Unable to confirm the accounting source."
            : isFr
              ? "Confirmation de la source comptable…"
              : "Confirming accounting source…"}
        </p>
        {failed && (
          <button type="button" onClick={() => void session?.reload()} className="underline">
            {isFr ? "Réessayer" : "Retry"}
          </button>
        )}
      </div>
    );
  }

  // A same-source refresh must not unmount the tax workspace and its filters.
  // Source changes and failures still hide stale or unauthorized data.
  if (loadedSourceKey !== sourceKey || loadError) {
    if (!loading && loadErrorState?.kind === "module_inactive") {
      return (
        <div
          role="status"
          data-testid="accounting-module-inactive"
          className="mx-auto my-6 max-w-2xl rounded-2xl border border-cyan-500/30 bg-white p-6 shadow-sm dark:bg-[#0B132B]"
        >
          <div className="flex items-start gap-4">
            <div className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-600 dark:text-cyan-300">
              <Scale size={20} />
            </div>
            <div className="min-w-0 flex-1 space-y-2">
              <h2 className="text-lg font-extrabold text-slate-900 dark:text-white">
                {isFr
                  ? "Le module Comptabilité n’est pas activé"
                  : "The Accounting module is not active"}
              </h2>
              <p className="text-sm text-slate-600 dark:text-slate-300">
                {isFr
                  ? "Vos données sources sont intactes et prêtes à être analysées, mais la Comptabilité n’est pas sélectionnée dans la capacité de modules active de votre forfait."
                  : "Your source data is intact and ready for analysis, but Accounting is not selected in your plan's active module capacity."}
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-2">
                <a
                  href="/workspace/modules"
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white shadow hover:opacity-95"
                >
                  {isFr ? "Activer ou remplacer un module →" : "Activate or swap a module →"}
                </a>
                <a
                  href="/dashboard"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-white/15 dark:text-slate-200 dark:hover:bg-white/5"
                >
                  {isFr ? "Retour au Tableau de bord" : "Back to Dashboard"}
                </a>
              </div>
            </div>
          </div>
        </div>
      );
    }
    if (!loading && loadErrorState?.kind === "forbidden") {
      return (
        <div
          role="alert"
          data-testid="accounting-permission-denied"
          className="mx-auto my-6 max-w-2xl rounded-2xl border border-amber-400/40 bg-amber-50/70 p-6 dark:bg-amber-950/25"
        >
          <h2 className="text-base font-bold text-amber-900 dark:text-amber-200">
            {isFr ? "Accès comptable non autorisé" : "Accounting access not permitted"}
          </h2>
          <p className="mt-1 text-sm text-amber-800 dark:text-amber-100/90">
            {loadErrorState.detail ||
              (isFr
                ? "Votre rôle actuel ne dispose pas des permissions nécessaires pour consulter la comptabilité."
                : "Your current role does not have permission to view accounting data.")}
          </p>
        </div>
      );
    }
    return (
      <div className="p-6 space-y-3" role={loadError && !loading ? "alert" : "status"}>
        <p>
          {loadError && !loading
            ? isFr
              ? "Impossible de charger les données comptables de la source active."
              : "Unable to load accounting data for the active source."
            : isFr
              ? "Chargement de la comptabilité…"
              : "Loading accounting…"}
        </p>
        {loadError && !loading && (
          <button type="button" onClick={() => void loadData()} className="underline">
            {isFr ? "Réessayer" : "Retry"}
          </button>
        )}
      </div>
    );
  }

  const isCustomLayout = overview?.preferences?.preset === "custom";
  const rawDynamicVisible = Array.isArray(overview?.visible_kpis)
    ? overview.visible_kpis.filter(
        (k) => k.calculable && k.visible && k.value !== null && k.value !== undefined
      )
    : null;
  const dynamicVisible =
    rawDynamicVisible !== null
      ? isCustomLayout
        ? rawDynamicVisible
        : rawDynamicVisible.slice(0, 4)
      : null;
  const headlineKpis =
    !isCustomLayout && Array.isArray(overview?.headline_kpis) && overview.headline_kpis.length > 0
      ? overview.headline_kpis
      : null;

  const detectedSources = overview?.epistemological_tiers?.detected_analysis?.sources ?? [];
  const proposalTier = overview?.epistemological_tiers?.accounting_proposals;
  const proposalSyncStatus = proposalTier?.proposal_sync_status;
  const canProposeFromSource = Boolean(
    canWriteAccounting && proposalTier?.can_generate_from_selected_source
  );
  const confirmedTxCount =
    statements?.confirmed_tx_count ??
    overview?.ledger_status?.confirmed_tx_count ??
    overview?.confirmed_transactions_count ??
    0;
  const hasConfirmedLedger =
    Boolean(statements?.available) ||
    Boolean(overview?.ledger_status?.has_confirmed_entries) ||
    confirmedTxCount > 0;
  const isLedgerBalanced =
    statements?.trial_balance?.is_balanced ?? overview?.ledger_status?.is_balanced ?? true;
  const balanceTotal =
    statements?.trial_balance?.total_debit ?? overview?.ledger_status?.total_debit ?? null;

  const deptRows = overview?.epistemological_tiers?.detected_analysis?.profitability_by_department ?? [];
  const productRows = overview?.epistemological_tiers?.detected_analysis?.profitability_by_product ?? [];
  const chartSeries = overview?.chart?.series ?? [];
  const auditIssuesCount = duplicateInvoices.length + anomalies.length;
  const recordsCount = filteredTransactions.length + filteredInvoices.length;
  const sourceReady = overview?.source_context?.state === "READY";
  const isStrictlyUpToDate =
    Boolean(sourceReady) &&
    totalPendingCount === 0 &&
    !canProposeFromSource &&
    (proposalSyncStatus === "synced_to_ledger" || hasConfirmedLedger);

  const taxesSummary = statements?.taxes_summary ?? overview?.ledger_status?.taxes_summary;

  const renderFilterStrip = () => (
    <div className="p-3 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs flex flex-wrap items-center gap-2.5 text-xs print:hidden">
      <div className="flex items-center gap-1.5 font-bold text-slate-600 dark:text-[#94A3B8] pr-1">
        <Filter size={13} className="text-[#0076FF] dark:text-[#00D4FF]" />
        <span>{isFr ? "Filtres :" : "Filters:"}</span>
      </div>

      <select
        aria-label={isFr ? "Période" : "Period"}
        value={periodFilter}
        onChange={(e) => setPeriodFilter(e.target.value as PeriodFilter)}
        className="px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-white/[0.08] bg-slate-50 dark:bg-[#111D3D] text-slate-800 dark:text-[#F4F7FB] font-medium"
      >
        <option value="all">{isFr ? "Toutes les périodes" : "All periods"}</option>
        <option value="this_month">{isFr ? "Ce mois-ci" : "This month"}</option>
        <option value="last_30d">{isFr ? "30 derniers jours" : "Last 30 days"}</option>
        <option value="quarter">{isFr ? "Trimestre en cours" : "Current quarter"}</option>
        <option value="year">{isFr ? "Année en cours" : "Current year"}</option>
      </select>

      <select
        aria-label={isFr ? "Statut" : "Status"}
        value={statusFilter}
        onChange={(e) => setStatusFilter(e.target.value as StatusFilter)}
        className="px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-white/[0.08] bg-slate-50 dark:bg-[#111D3D] text-slate-800 dark:text-[#F4F7FB] font-medium"
      >
        <option value="all">{isFr ? "Tous les statuts" : "All statuses"}</option>
        <option value="confirmed">{isFr ? "Confirmé uniquement" : "Confirmed only"}</option>
        <option value="to_verify">{isFr ? "À vérifier / En attente" : "To verify / Pending"}</option>
        <option value="unpaid">{isFr ? "Factures impayées" : "Unpaid invoices"}</option>
        <option value="paid">{isFr ? "Factures réglées" : "Paid invoices"}</option>
      </select>

      <select
        aria-label={isFr ? "Source" : "Source"}
        value={sourceFilter}
        onChange={(e) => setSourceFilter(e.target.value as SourceFilter)}
        className="px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-white/[0.08] bg-slate-50 dark:bg-[#111D3D] text-slate-800 dark:text-[#F4F7FB] font-medium"
      >
        <option value="all">{isFr ? "Toutes les sources" : "All sources"}</option>
        <option value="retail">Retail / E-commerce</option>
        <option value="crm">CRM</option>
        <option value="ocr">{isFr ? "OCR / Document importé" : "OCR / Imported Document"}</option>
        <option value="manual">{isFr ? "Saisie manuelle" : "Manual entry"}</option>
      </select>

      <select
        aria-label={isFr ? "Devise" : "Currency"}
        value={currencyFilter}
        onChange={(e) => setCurrencyFilter(e.target.value)}
        className="px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-white/[0.08] bg-slate-50 dark:bg-[#111D3D] text-slate-800 dark:text-[#F4F7FB] font-medium"
      >
        <option value="all">{isFr ? `Toutes devises (${currency})` : `All currencies (${currency})`}</option>
        {availableCurrencies.map((curr) => (
          <option key={curr} value={curr}>
            {curr}
          </option>
        ))}
      </select>

      {(periodFilter !== "all" ||
        statusFilter !== "all" ||
        sourceFilter !== "all" ||
        currencyFilter !== "all") && (
        <button
          type="button"
          onClick={() => {
            setPeriodFilter("all");
            setStatusFilter("all");
            setSourceFilter("all");
            setCurrencyFilter("all");
          }}
          className="text-xs font-semibold text-[#0076FF] dark:text-[#00D4FF] hover:underline ml-auto cursor-pointer"
        >
          {isFr ? "Réinitialiser" : "Reset"}
        </button>
      )}
    </div>
  );

  const renderLedgerTransactionsSection = () => (
    <div className="p-5 sm:p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-100 dark:border-white/[0.06]">
        <div>
          <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
            {isFr ? "Journal des transactions" : "Transaction Journal"}
          </h2>
          <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
            {isFr
              ? "Écritures manuelles, propositions importées et mouvements synchronisés. Les écritures approuvées alimentent le Grand Livre."
              : "Manual entries, imported proposals, and synced movements. Approved entries feed the General Ledger."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <HorizontalScroller>
            <div className="flex w-max items-center gap-1.5 rounded-xl bg-slate-100 p-1 text-xs font-medium dark:bg-[#111D3D]">
              <button
                type="button"
                onClick={() => setLedgerFilter("all")}
                className={`px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                  ledgerFilter === "all"
                    ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                {isFr ? `Toutes (${filteredTransactions.length})` : `All (${filteredTransactions.length})`}
              </button>
              <button
                type="button"
                onClick={() => setLedgerFilter("revenue")}
                className={`px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                  ledgerFilter === "revenue"
                    ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                {isFr ? "Revenus" : "Revenue"}
              </button>
              <button
                type="button"
                onClick={() => setLedgerFilter("expense")}
                className={`px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                  ledgerFilter === "expense"
                    ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                {isFr ? "Dépenses" : "Expenses"}
              </button>
            </div>
          </HorizontalScroller>
        </div>
      </div>

      {unreconciled && (
        <p
          role="status"
          className="text-xs text-amber-800 dark:text-amber-200 bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-900 rounded-xl px-3 py-2"
        >
          {isFr
            ? "Certaines écritures proviennent d'une saisie ou d'un import fichier sans rapprochement bancaire automatique."
            : "Some entries originate from manual entry or file import without automatic bank feed reconciliation."}
        </p>
      )}

      {filteredTransactions.length === 0 ? (
        <div className="p-10 text-center rounded-2xl bg-slate-50/50 dark:bg-[#060B13]/30 border border-dashed border-slate-200 dark:border-white/[0.06] space-y-3">
          <div className="w-11 h-11 rounded-2xl bg-blue-50 dark:bg-[#111D3D] text-[#0076FF] dark:text-[#00D4FF] flex items-center justify-center mx-auto">
            <ReceiptText size={22} />
          </div>
          <div>
            <div className="text-sm font-bold text-slate-800 dark:text-[#F4F7FB]">
              {isFr ? "Aucune écriture dans ce filtre" : "No accounting transactions in this filter"}
            </div>
            <p className="text-xs text-slate-400 dark:text-slate-500 max-w-md mx-auto mt-1">
              {isFr
                ? "Ajoutez une écriture manuelle, importez une facture OCR ou sélectionnez une source active."
                : "Add a manual entry, import an OCR invoice, or select an active source."}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2">
            {canWriteAccounting && (
              <button
                type="button"
                onClick={() => setNewEntryOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] text-white text-xs font-semibold cursor-pointer"
              >
                <Plus size={14} />
                <span>{isFr ? "+ Nouvelle écriture" : "+ New entry"}</span>
              </button>
            )}
            <Link
              href="/connections"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl border border-slate-200 dark:border-white/10 text-xs font-semibold text-slate-700 dark:text-white"
            >
              <Plug size={14} />
              <span>{t.navigation.connections || (isFr ? "Connexions" : "Connections")}</span>
            </Link>
          </div>
        </div>
      ) : (
        <HorizontalScroller>
          <table className="w-max min-w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-slate-200/80 dark:border-white/[0.08] bg-slate-50/70 dark:bg-[#060B13]/40 text-slate-500 dark:text-slate-400 font-semibold">
                <th className="py-3 px-4">{isFr ? "Date" : "Date"}</th>
                <th className="py-3 px-4">{isFr ? "Type" : "Type"}</th>
                <th className="py-3 px-4">{isFr ? "Catégorie" : "Category"}</th>
                <th className="py-3 px-4">{isFr ? "Description" : "Description"}</th>
                <th className="py-3 px-4">{isFr ? "Facture / Réf." : "Invoice / Ref."}</th>
                <th className="py-3 px-4 text-right">{isFr ? "Montant" : "Amount"}</th>
                <th className="py-3 px-4 text-right">{isFr ? "Statut / Action" : "Status / Action"}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-white/[0.04]">
              {filteredTransactions.map((tx) => {
                const isRevenue = tx.transaction_type === "revenue";
                const dateStr = tx.transaction_date ? tx.transaction_date.slice(0, 10) : "—";
                const source = tx.source_module || externalSource(tx.extra_data);
                const isRejected = tx.status === "rejected" || tx.verification_status === "rejected";
                const isPending =
                  !isRejected &&
                  (tx.is_confirmed === false ||
                    tx.verification_status === "to_verify" ||
                    tx.status === "pending" ||
                    tx.status === "proposed");
                const statusLabel = isRejected
                  ? isFr
                    ? "Rejeté"
                    : "Rejected"
                  : isPending
                    ? isFr
                      ? "À vérifier"
                      : "To verify"
                    : source
                      ? isFr
                        ? `Confirmé · ${source}`
                        : `Confirmed · ${source}`
                      : isFr
                        ? "Confirmé"
                        : "Confirmed";

                const matchedInvoice = tx.reference_id
                  ? invoicesWithDuplicates.find(
                      (inv) =>
                        inv.invoice_number.toLowerCase() === tx.reference_id!.toLowerCase() ||
                        inv.id.toLowerCase() === tx.reference_id!.toLowerCase()
                    )
                  : undefined;
                const isReviewing = reviewingKey === `transaction:${tx.id}`;

                return (
                  <tr
                    key={tx.id}
                    onClick={() => setSelectedTransaction(tx)}
                    title={isFr ? "Cliquer pour inspecter le détail comptable de cette écriture" : "Click to inspect full accounting details"}
                    className={`cursor-pointer transition-colors ${
                      highlightedTxId === tx.id
                        ? "bg-blue-50 dark:bg-[#0076FF]/20"
                        : "hover:bg-slate-50/80 dark:hover:bg-white/[0.04]"
                    }`}
                  >
                    <td className="py-3 px-4 text-slate-600 dark:text-[#94A3B8]">{dateStr}</td>
                    <td className="py-3 px-4">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-bold ${
                          isRevenue
                            ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400"
                            : "bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-400"
                        }`}
                      >
                        {isRevenue ? (isFr ? "Revenu" : "Revenue") : isFr ? "Dépense" : "Expense"}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-semibold text-slate-800 dark:text-[#F4F7FB] capitalize">
                      {tx.category}
                    </td>
                    <td className="py-3 px-4 text-slate-600 dark:text-slate-300 max-w-xs truncate">
                      {tx.description}
                    </td>
                    <td className="py-3 px-4 font-mono text-[11px]">
                      {matchedInvoice ? (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelectedInvoice(matchedInvoice);
                          }}
                          className="text-[#0076FF] dark:text-[#00D4FF] font-bold hover:underline cursor-pointer"
                        >
                          #{matchedInvoice.invoice_number}
                        </button>
                      ) : (
                        <span className="text-slate-400">{tx.reference_id || "—"}</span>
                      )}
                    </td>
                    <td
                      className={`py-3 px-4 font-mono font-bold text-right ${
                        isRevenue ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600"
                      }`}
                    >
                      <DisplayAmount
                        amount={(isRevenue ? 1 : -1) * Number(tx.amount || 0)}
                        currency={tx.currency || currency}
                        locale={locale}
                        onDate={tx.transaction_date ? tx.transaction_date.slice(0, 10) : null}
                        align="end"
                      />
                    </td>
                    <td className="py-3 px-4 text-right">
                      {isPending && canWriteAccounting ? (
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={isReviewing}
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleReviewItem(
                                { kind: "transaction", id: tx.id, title: tx.description || tx.category },
                                "approve"
                              );
                            }}
                            className="px-2 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-[10px] font-bold cursor-pointer"
                          >
                            {isFr ? "Approuver" : "Approve"}
                          </button>
                          <button
                            type="button"
                            disabled={isReviewing}
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleReviewItem(
                                { kind: "transaction", id: tx.id, title: tx.description || tx.category },
                                "reject"
                              );
                            }}
                            className="px-2 py-1 rounded-lg border border-rose-300 dark:border-rose-700/60 text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30 text-[10px] font-bold cursor-pointer"
                          >
                            {isFr ? "Rejeter" : "Reject"}
                          </button>
                        </div>
                      ) : (
                        <span
                          className={`inline-flex items-center gap-1 text-[10px] font-medium ${
                            isRejected
                              ? "text-rose-600 dark:text-rose-400"
                              : isPending
                                ? "text-amber-600 dark:text-amber-400"
                                : "text-emerald-600 dark:text-emerald-400"
                          }`}
                        >
                          {isPending ? <AlertTriangle size={12} /> : <CheckCircle2 size={12} />}
                          <span>{statusLabel}</span>
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </HorizontalScroller>
      )}
    </div>
  );

  const renderInvoicesSection = () => (
    <div className="p-5 sm:p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-5">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 pb-3 border-b border-slate-100 dark:border-white/[0.06]">
        <div>
          <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
            {isFr ? "Factures, Créances Clients & Dettes Fournisseurs" : "Invoices, Receivables & Payables"}
          </h2>
          <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
            {isFr
              ? "Cliquez sur n'importe quelle facture pour ouvrir sa fiche détaillée, sa pièce originale, sa provenance et ses écritures liées."
              : "Click any invoice to open its full detail drawer, original document, provenance, and linked entries."}
          </p>
        </div>

        <HorizontalScroller>
          <div className="flex w-max items-center gap-1.5 rounded-xl bg-slate-100 p-1 text-xs font-medium dark:bg-[#111D3D]">
            <button
              type="button"
              onClick={() => setActiveTab("comparative")}
              className={`px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                activeTab === "comparative"
                  ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                  : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
              }`}
            >
              {isFr
                ? `Vue comparative (${filteredInvoices.length})`
                : `Comparative (${filteredInvoices.length})`}
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("receivables")}
              className={`px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                activeTab === "receivables"
                  ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                  : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
              }`}
            >
              {isFr
                ? `Clients AR (${receivableInvoices.length})`
                : `Receivables AR (${receivableInvoices.length})`}
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("payables")}
              className={`px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                activeTab === "payables"
                  ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                  : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
              }`}
            >
              {isFr
                ? `Fournisseurs AP (${payableInvoices.length})`
                : `Payables AP (${payableInvoices.length})`}
            </button>
          </div>
        </HorizontalScroller>
      </div>

      {activeTab === "comparative" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
            <div className="p-4 rounded-xl bg-emerald-50/40 dark:bg-emerald-950/15 border border-emerald-200/70 dark:border-emerald-800/30 flex items-center justify-between">
              <div>
                <div className="text-xs font-bold text-emerald-800 dark:text-emerald-300">
                  {isFr ? "Total à recevoir — Clients (AR)" : "Total Receivable — Customers (AR)"}
                </div>
                <div className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                  {receivableInvoices.length} {isFr ? "facture(s) filtrée(s)" : "filtered invoice(s)"}
                </div>
              </div>
              <div className="text-lg font-extrabold text-emerald-700 dark:text-emerald-400">
                <DisplayAmount amount={arDue} currency={currency} locale={locale} align="end" />
              </div>
            </div>

            <div className="p-4 rounded-xl bg-rose-50/40 dark:bg-rose-950/15 border border-rose-200/70 dark:border-rose-800/30 flex items-center justify-between">
              <div>
                <div className="text-xs font-bold text-rose-800 dark:text-rose-300">
                  {isFr ? "Total à payer — Fournisseurs (AP)" : "Total Payable — Suppliers (AP)"}
                </div>
                <div className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                  {payableInvoices.length} {isFr ? "facture(s) filtrée(s)" : "filtered invoice(s)"}
                </div>
              </div>
              <div className="text-lg font-extrabold text-rose-700 dark:text-rose-400">
                <DisplayAmount amount={apDue} currency={currency} locale={locale} align="end" />
              </div>
            </div>
          </div>

          {renderInvoiceTable(
            filteredInvoices,
            isFr
              ? "Aucune facture client ou fournisseur pour les filtres sélectionnés."
              : "No customer or supplier invoices match the selected filters."
          )}
        </div>
      )}

      {activeTab === "receivables" &&
        renderInvoiceTable(
          receivableInvoices,
          isFr
            ? "Aucune facture client (AR) trouvée pour cette sélection."
            : "No customer receivable invoices (AR) found for this selection."
        )}

      {activeTab === "payables" &&
        renderInvoiceTable(
          payableInvoices,
          isFr
            ? "Aucune facture fournisseur (AP) trouvée pour cette sélection."
            : "No supplier payable invoices (AP) found for this selection."
        )}
    </div>
  );

  const renderPendingApprovalCard = (compact = false) => {
    if (compact && pendingItems.length === 0 && !(canProposeFromSource && proposalSyncStatus === "ready_to_propose")) {
      return null;
    }

    return (
      <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-3.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="p-1.5 rounded-lg bg-amber-500/15 text-amber-600 dark:text-amber-400">
              <Clock size={15} />
            </span>
            <div>
              <h3 className="text-sm font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                {compact
                  ? isFr
                    ? "File d'approbation rapide"
                    : "Quick Approval Queue"
                  : isFr
                    ? "Écritures & factures à valider"
                    : "Entries & Invoices to Validate"}
              </h3>
              <p className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                {isFr
                  ? "Rien n'est comptabilisé au Grand Livre sans votre validation."
                  : "Nothing posts to the General Ledger without your approval."}
              </p>
            </div>
          </div>
          {totalPendingCount > 0 && (
            <span className="px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-700 dark:text-amber-300 text-[11px] font-extrabold">
              {totalPendingCount}
            </span>
          )}
        </div>

        {pendingItems.length === 0 ? (
          <div className="p-4 rounded-xl bg-slate-50/70 dark:bg-[#111D3D]/60 border border-dashed border-slate-200 dark:border-white/10 space-y-3 text-xs">
            <div className="font-semibold text-slate-700 dark:text-slate-200">
              {isStrictlyUpToDate
                ? isFr
                  ? "Tout est à jour — aucune proposition en attente."
                  : "All caught up — no pending proposals."
                : isFr
                  ? "Aucune proposition en attente de validation."
                  : "No pending proposals awaiting validation."}
            </div>
            {canProposeFromSource && proposalSyncStatus === "ready_to_propose" && (
              <button
                type="button"
                disabled={proposingEntries}
                onClick={() => void handleProposeEntries()}
                className="w-full py-2 px-3 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
              >
                {proposingEntries
                  ? isFr
                    ? "Préparation…"
                    : "Preparing…"
                  : isFr
                    ? "Préparer les écritures à valider (IA)"
                    : "Prepare entries for validation (AI)"}
              </button>
            )}
          </div>
        ) : (
          <div className="space-y-2.5">
            {(compact ? pendingItems.slice(0, 5) : pendingItems).map((item) => {
              const key = `${item.kind}:${item.id}`;
              const isBusy = reviewingKey === key;
              const matchedInv =
                item.kind === "invoice" ? invoicesWithDuplicates.find((i) => i.id === item.id) : undefined;
              return (
                <div
                  key={key}
                  className="p-3 rounded-xl border border-slate-200/80 dark:border-white/[0.07] bg-slate-50/60 dark:bg-[#111D3D]/50 space-y-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      {matchedInv ? (
                        <button
                          type="button"
                          onClick={() => setSelectedInvoice(matchedInv)}
                          className="text-xs font-bold text-slate-900 dark:text-white hover:text-[#0076FF] text-left truncate block w-full cursor-pointer"
                        >
                          {item.title}
                        </button>
                      ) : (
                        <div className="text-xs font-bold text-slate-900 dark:text-white truncate">
                          {item.title}
                        </div>
                      )}
                      <div className="text-[11px] text-slate-500 dark:text-[#94A3B8] truncate">
                        {item.subtitle || ""}
                        {item.date ? ` · ${item.date}` : ""}
                      </div>
                    </div>
                    <div
                      className={`text-xs font-mono font-extrabold shrink-0 ${
                        item.direction === "expense"
                          ? "text-rose-600 dark:text-rose-400"
                          : "text-slate-900 dark:text-[#00D4FF]"
                      }`}
                    >
                      <DisplayAmount amount={item.amount} currency={item.currency || currency} locale={locale} align="end" />
                    </div>
                  </div>

                  {canWriteAccounting && (
                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleReviewItem(item, "reject")}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-rose-200 dark:border-rose-800/50 text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30 text-[11px] font-bold disabled:opacity-50 cursor-pointer"
                      >
                        <X size={12} />
                        <span>{isFr ? "Rejeter" : "Reject"}</span>
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleReviewItem(item, "approve")}
                        className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold disabled:opacity-50 cursor-pointer"
                      >
                        <Check size={12} />
                        <span>{isBusy ? "…" : isFr ? "Approuver" : "Approve"}</span>
                      </button>
                    </div>
                  )}
                </div>
              );
            })}

            {compact && pendingItems.length > 5 && (
              <button
                type="button"
                onClick={() => {
                  setMainTab("records");
                  setRecordsView("pending");
                }}
                className="w-full py-1.5 text-xs font-bold text-[#0076FF] dark:text-[#00D4FF] hover:underline cursor-pointer"
              >
                {isFr ? `Voir les ${pendingItems.length} éléments →` : `View all ${pendingItems.length} items →`}
              </button>
            )}
          </div>
        )}
      </div>
    );
  };

  const selectedPoint =
    chartSeries.find((pt) => pt.period === selectedChartPeriod) ??
    ([...chartSeries].reverse().find((pt) => pt.has_activity !== false) ??
      (chartSeries.length > 0 ? chartSeries[chartSeries.length - 1] : null));

  return (
    <div className="space-y-5 w-full pb-12" aria-busy={loading}>
      {loading && <p role="status" className="text-sm text-slate-600 dark:text-slate-300">{isFr ? "Actualisation des données comptables…" : "Refreshing accounting data…"}</p>}
      {/* 1. Ultra-Clean Executive Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pb-4 border-b border-slate-200/80 dark:border-white/[0.08]">
        <div className="flex items-start sm:items-center gap-3">
          <div className="p-2.5 rounded-xl bg-blue-50 dark:bg-[#111D3D] text-[#0076FF] dark:text-[#00D4FF] shrink-0">
            <ReceiptText size={22} />
          </div>
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900 dark:text-[#F4F7FB]">
                {t.navigation.accountingAi || ac.title}
              </h1>

              {overview?.source_context?.selection && (
                <span
                  role={sourceReady ? "status" : "alert"}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-bold border ${
                    sourceReady
                      ? "border-emerald-300/70 bg-emerald-50/70 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-950/30 dark:text-emerald-300"
                      : "border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/40 dark:bg-amber-950/30 dark:text-amber-300"
                  }`}
                >
                  <span className={`w-1.5 h-1.5 rounded-full ${sourceReady ? "bg-emerald-500" : "bg-amber-500"}`} />
                  <span>{overview.source_context.name || (isFr ? "Source active" : "Active source")}</span>
                  <span className="opacity-60">·</span>
                  <span>{currency}</span>
                  {sourceReady && (
                    <>
                      <span className="opacity-60">·</span>
                      <span>
                        {isStrictlyUpToDate
                          ? ac.syncedBadge
                          : totalPendingCount > 0
                            ? `${totalPendingCount} ${ac.toValidateBadge.toLowerCase()}`
                            : isFr
                              ? "✓ Prêt"
                              : "✓ Ready"}
                      </span>
                    </>
                  )}
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
              {ac.subtitle}
            </p>
          </div>
        </div>

        {/* Clean Primary Toolbar (matching mockup) */}
        <div className="flex flex-wrap items-center gap-2 print:hidden">
          {canWriteAccounting && (
            <button
              type="button"
              onClick={() => setNewEntryOpen(true)}
              title={
                isFr
                  ? "Ajouter manuellement un revenu ou une dépense hors fichier (ex. loyer, essence, facture papier)"
                  : "Manually record a revenue or expense outside an uploaded file (e.g., rent, receipt, cash payment)"
              }
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] text-white text-xs font-bold shadow-xs transition-colors cursor-pointer"
            >
              <Plus size={14} />
              <span>{ac.newEntry}</span>
            </button>
          )}

          <div className="relative">
            <button
              type="button"
              aria-expanded={exportMenuOpen}
              onClick={() => setExportMenuOpen((v) => !v)}
              disabled={Boolean(exportingFmt)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200 dark:border-white/[0.08] hover:bg-slate-100 dark:hover:bg-white/[0.05] text-xs font-semibold text-slate-700 dark:text-[#F4F7FB] transition-colors cursor-pointer"
            >
              <Download size={14} className="text-emerald-600 dark:text-emerald-400" />
              <span>
                {exportingFmt
                  ? isFr
                    ? `Export ${exportingFmt.toUpperCase()}…`
                    : `Exporting ${exportingFmt.toUpperCase()}…`
                  : ac.exportMenu}
              </span>
              <ChevronDown size={13} />
            </button>

            {exportMenuOpen && (
              <div
                role="menu"
                className="absolute right-0 mt-1.5 w-64 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200 dark:border-white/10 shadow-xl p-1.5 z-40 space-y-0.5 text-xs"
              >
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => void handleExport("pdf", "accountant")}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl hover:bg-slate-100 dark:hover:bg-white/[0.06] text-left font-semibold text-slate-800 dark:text-white cursor-pointer"
                >
                  <FileText size={14} className="text-rose-500" />
                  <div>
                    <div>{ac.downloadPdf}</div>
                    <div className="text-[10px] font-normal text-slate-400">
                      {ac.readyForAccountant}
                    </div>
                  </div>
                </button>
                {statements?.source_dossier?.can_export_client_pdf && (
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => void handleExport("pdf", "client")}
                    className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl hover:bg-slate-100 dark:hover:bg-white/[0.06] text-left font-semibold text-slate-800 dark:text-white cursor-pointer"
                  >
                    <FileText size={14} className="text-sky-500" />
                    <div>
                      <div>{isFr ? "Document Client (PDF)" : "Client Statement (PDF)"}</div>
                      <div className="text-[10px] font-normal text-slate-400">
                        {isFr ? "Facture / relevé prêt à envoyer au client" : "Invoice / statement ready for client"}
                      </div>
                    </div>
                  </button>
                )}
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => void handleExport("xlsx")}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl hover:bg-slate-100 dark:hover:bg-white/[0.06] text-left font-semibold text-slate-800 dark:text-white cursor-pointer"
                >
                  <FileSpreadsheet size={14} className="text-emerald-500" />
                  <span>{ac.exportExcel}</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => void handleExport("csv")}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl hover:bg-slate-100 dark:hover:bg-white/[0.06] text-left font-semibold text-slate-800 dark:text-white cursor-pointer"
                >
                  <FileText size={14} className="text-[#0076FF]" />
                  <span>{ac.exportCsv}</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => void handleExport("fec")}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl hover:bg-slate-100 dark:hover:bg-white/[0.06] text-left font-semibold text-slate-800 dark:text-white cursor-pointer"
                >
                  <BookOpenCheck size={14} className="text-indigo-500" />
                  <span>{ac.exportFec}</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => void handleExport("iif")}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl hover:bg-slate-100 dark:hover:bg-white/[0.06] text-left font-semibold text-slate-800 dark:text-white cursor-pointer"
                >
                  <FileSpreadsheet size={14} className="text-amber-500" />
                  <span>{ac.exportIif}</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => void handleExport("json")}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl hover:bg-slate-100 dark:hover:bg-white/[0.06] text-left font-semibold text-slate-800 dark:text-white cursor-pointer"
                >
                  <FileText size={14} className="text-cyan-500" />
                  <span>{ac.exportJson}</span>
                </button>
                <div className="border-t border-slate-100 dark:border-white/10 my-1" />
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setExportMenuOpen(false);
                    if (typeof window !== "undefined" && typeof window.print === "function") {
                      window.print();
                    }
                  }}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl hover:bg-slate-100 dark:hover:bg-white/[0.06] text-left font-semibold text-slate-700 dark:text-slate-200 cursor-pointer"
                >
                  <Printer size={14} />
                  <span>{isFr ? "Imprimer cette page" : "Print this page"}</span>
                </button>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing || loading}
            aria-label={isFr ? "Actualiser" : "Refresh"}
            title={isFr ? "Actualiser" : "Refresh"}
            className="p-2 rounded-xl border border-slate-200 dark:border-white/[0.08] hover:bg-slate-100 dark:hover:bg-white/[0.05] text-slate-700 dark:text-[#F4F7FB] transition-colors cursor-pointer"
          >
            <RefreshCw size={14} className={refreshing ? "animate-spin text-[#0076FF]" : ""} />
          </button>
        </div>
      </div>

      {partialWarnings.length > 0 && (
        <div
          role="status"
          data-testid="accounting-partial-warning"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-400/40 bg-amber-50/70 px-3.5 py-2 text-xs text-amber-900 print:hidden dark:bg-amber-950/25 dark:text-amber-100"
        >
          <span>
            {isFr
              ? `Certaines sections secondaires sont temporairement indisponibles : ${partialWarnings.join(", ")}.`
              : `Some secondary sections are temporarily unavailable: ${partialWarnings.join(", ")}.`}
          </span>
          <button type="button" onClick={() => void loadData()} className="font-semibold underline">
            {isFr ? "Actualiser" : "Refresh"}
          </button>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <span className="text-xs text-slate-500 dark:text-slate-400">
          {accountingExperience === "accountant"
            ? isFr
              ? "Vue comptable professionnelle · Adaptée automatiquement à vos permissions."
              : "Professional accountant workspace · Automatically adapted to your permissions."
            : isFr
              ? "Vue financière simplifiée · Adaptée automatiquement à votre rôle."
              : "Simplified financial view · Automatically adapted to your role."}
        </span>
        {accountingExperience === "entrepreneur" && (
          <span className="rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-0.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300">
            {isFr ? "Vue simplifiée dirigeant" : "Simplified executive view"}
          </span>
        )}
        {accountingExperience === "accountant" && (
          <span className="rounded-full border border-cyan-500/25 bg-cyan-500/10 px-2.5 py-0.5 text-[10px] font-semibold text-cyan-700 dark:text-cyan-200">
            {isFr ? "Outils CPA · Déclarations préparatoires" : "CPA tools · Preparatory filings"}
          </span>
        )}
      </div>

      {/* Adaptive Role Strip: Owner (Plain Language) vs Accountant (Professional Toolkit) */}
      {mainTab === "overview" && (() => {
        const cashKpi = [
          ...(overview?.headline_kpis ?? []),
          ...(overview?.visible_kpis ?? []),
          ...(overview?.kpi_library ?? []),
        ].find((k) => k.key === "cash_balance");
        const cashValue =
          cashKpi && cashKpi.calculable && typeof cashKpi.value === "number"
            ? cashKpi.value
            : null;
        const importedTotals = (
          (overview?.epistemological_tiers?.imported_financials as
            | { totals?: Record<string, unknown> }
            | undefined)?.totals ?? {}
        ) as Record<string, unknown>;
        const importedSales =
          typeof importedTotals.sales === "number"
            ? importedTotals.sales
            : typeof importedTotals.sales_total === "number"
              ? importedTotals.sales_total
              : null;
        const importedProfit =
          typeof importedTotals.profit === "number"
            ? importedTotals.profit
            : typeof importedTotals.profit_total === "number"
              ? importedTotals.profit_total
              : null;
        const apDue = Number(overview?.payables?.total_due ?? 0);
        const arDue = Number(overview?.receivables?.total_due ?? 0);
        const totalRevVal = Number(overview?.total_revenue ?? 0);
        const totalExpVal = Number(overview?.total_expenses ?? 0);
        return (
        <section
          data-testid={`accounting-role-strip-${accountingExperience}`}
          className="rounded-2xl border border-slate-200/80 bg-white/95 p-4 shadow-xs print:hidden dark:border-white/[0.08] dark:bg-[#0B132B]"
        >
          {accountingExperience === "entrepreneur" ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-xs font-extrabold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  {isFr ? "Vos finances en langage clair" : "Your finances in plain language"}
                </h2>
                <span className="text-[11px] text-slate-500 dark:text-slate-400">
                  {isFr ? "Aucun montant manquant n'est affiché comme zéro." : "Missing amounts are never displayed as zero."}
                </span>
              </div>
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
                {[
                  {
                    label: isFr ? "Argent disponible" : "Cash available",
                    value: cashValue,
                    hint: cashValue !== null
                      ? (isFr ? "Solde rapproché" : "Reconciled balance")
                      : (isFr ? "Banque non connectée" : "No bank connected"),
                  },
                  {
                    label: isFr ? "Chiffre d'affaires" : "Revenue",
                    value: totalRevVal > 0 ? totalRevVal : importedSales,
                    hint: totalRevVal > 0
                      ? (isFr ? "Comptabilisé" : "Posted")
                      : (isFr ? "Importé (à vérifier)" : "Imported (to review)"),
                  },
                  {
                    label: isFr ? "Dépenses" : "Expenses",
                    value: totalExpVal > 0 ? totalExpVal : null,
                    hint: totalExpVal > 0
                      ? (isFr ? "Confirmées" : "Confirmed")
                      : (isFr ? "Aucune dépense saisie" : "No expenses recorded"),
                  },
                  {
                    label: isFr ? "Bénéfices" : "Profit",
                    value: typeof overview?.net_income === "number" && totalExpVal > 0
                      ? overview.net_income
                      : importedProfit,
                    hint: totalExpVal > 0
                      ? (isFr ? "Résultat net comptable" : "Net accounting income")
                      : (isFr ? "Profit source importée" : "Imported source profit"),
                  },
                  {
                    label: isFr ? "Factures à payer" : "Bills to pay",
                    value: apDue > 0 ? apDue : null,
                    hint: apDue > 0
                      ? (isFr ? "Fournisseurs ouverts" : "Open supplier bills")
                      : (isFr ? "Aucune facture ouverte" : "No open bills"),
                  },
                  {
                    label: isFr ? "Paiements à recevoir" : "Payments to receive",
                    value: arDue > 0 ? arDue : null,
                    hint: arDue > 0
                      ? (isFr ? "Clients à encaisser" : "Open customer invoices")
                      : (isFr ? "Aucun impayé client" : "No overdue receivables"),
                  },
                ].map((card) => (
                  <div
                    key={card.label}
                    className="rounded-xl border border-slate-200/70 bg-slate-50/70 p-3 dark:border-white/[0.06] dark:bg-white/[0.03]"
                  >
                    <p className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">{card.label}</p>
                    <p className="mt-1 text-base font-extrabold tabular-nums text-slate-900 dark:text-white">
                      {card.value !== null && Number.isFinite(card.value) ? (
                        <DisplayAmount amount={card.value} currency={currency} locale={locale} />
                      ) : (
                        <span className="text-xs font-semibold text-slate-400 dark:text-slate-500">
                          {isFr ? "Non disponible" : "Unavailable"}
                        </span>
                      )}
                    </p>
                    <p className="mt-0.5 text-[10px] text-slate-500 dark:text-slate-400">{card.hint}</p>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-xs font-extrabold uppercase tracking-wider text-cyan-600 dark:text-cyan-300">
                  {isFr ? "Poste de travail comptable (Grand Livre unique)" : "Accountant toolkit (Unified General Ledger)"}
                </h2>
                <span className="text-[11px] text-amber-700 dark:text-amber-300">
                  {isFr
                    ? "Déclarations fiscales préparatoires uniquement — validation professionnelle requise avant dépôt officiel."
                    : "Preparatory tax filings only — professional review required before official submission."}
                </span>
              </div>
              <div className="flex flex-wrap gap-2 text-xs">
                {[
                  { label: isFr ? "Journaux & Grand Livre" : "Journals & GL", action: () => setMainTab("ledger") },
                  { label: isFr ? "Rapprochements & Audit" : "Reconciliation & Audit", action: () => setMainTab("audit") },
                  { label: isFr ? "Factures & Reçus (AR/AP)" : "Invoices & Receipts (AR/AP)", action: () => setMainTab("sales") },
                  { label: isFr ? "Bilan & Résultats" : "Balance Sheet & P&L", action: () => { setStatementTab("balance_sheet"); setMainTab("ledger"); } },
                  { label: isFr ? "Flux de trésorerie" : "Cash flow", action: () => setMainTab("audit") },
                  { label: isFr ? "Fiscalité & exports" : "Taxes & exports", action: () => setMainTab("tax") },
                ].map((tool) => (
                  <button
                    key={tool.label}
                    type="button"
                    onClick={tool.action}
                    className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3 py-1.5 font-semibold text-cyan-800 transition hover:bg-cyan-500/20 dark:text-cyan-200 cursor-pointer"
                  >
                    {tool.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </section>
        );
      })()}

      {/* 2. Exact 4-Tab Bar + Right-Aligned "Personnaliser KPI" */}
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <HorizontalScroller>
          <div
            role="tablist"
            aria-label={isFr ? "Espaces comptables" : "Accounting workspaces"}
            className="flex w-max items-center gap-1.5 rounded-2xl bg-slate-100/90 dark:bg-[#0B132B] border border-slate-200/70 dark:border-white/[0.08] p-1 text-xs font-semibold"
          >
            {(
              (isAccountantRole ? [
                { id: "overview", label: simple[0] },
                { id: "sales", label: isFr ? "Ventes & Factures" : "Sales & Invoices" },
                { id: "ledger", label: isFr ? "Écritures & Exports" : "Entries & Exports" },
                { id: "tax", label: isFr ? "Trésorerie & Impôts" : "Cash & Taxes" },
              ] : [
                { id: "overview", label: simple[0] },
                { id: "revenue", label: simple[1] },
                { id: "expenses", label: simple[2] },
                { id: "documents", label: simple[3] },
              ]) as Array<{
                id: MainTab;
                label: string;
                badge?: number;
                badgeTone?: "amber";
              }>
            ).map((tab) => {
              const active = mainTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => {
                    if (tab.id === "revenue" || tab.id === "expenses") setLedgerFilter("all");
                    setMainTab(tab.id);
                  }}
                  className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl transition-all cursor-pointer ${
                    active
                      ? "bg-[#0076FF] text-white font-bold shadow-xs"
                      : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                  }`}
                >
                  <span>{tab.label}</span>
                  {tab.badge !== undefined && (
                    <span
                      className={`px-1.5 py-0.2 rounded-full text-[10px] font-extrabold ${
                        active
                          ? "bg-white/20 text-white"
                          : tab.badgeTone === "amber"
                            ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                            : "bg-slate-200 dark:bg-white/10 text-slate-700 dark:text-slate-300"
                      }`}
                    >
                      {tab.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </HorizontalScroller>

        {!isAccountantRole && canOpenAdvanced && (
          <details className="rounded-xl border border-slate-200 dark:border-white/10 p-2 text-xs">
            <summary className="cursor-pointer font-semibold">{simple[4]}</summary>
            <div className="flex flex-wrap gap-2 pt-2">
              <button type="button" onClick={() => setMainTab("ledger")}>{ac.tabLedger}</button>
              <button type="button" onClick={() => { setMainTab("records"); setRecordsView("pending"); }}>{ac.toValidateBadge}</button>
              {Array.isArray(overview?.kpi_library) && overview.kpi_library.length > 0 && <button type="button" onClick={() => setKpiDrawerOpen(true)}>{ac.customizeKpis}</button>}
              <button type="button" onClick={() => setMainTab("audit")}>{ac.tabAudit}</button>
              {userPerms.includes("tax:read") && <button type="button" onClick={() => setMainTab("tax")}>{ac.tabTax}</button>}
            </div>
          </details>
        )}
        {isAccountantRole && <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setMainTab("records")}
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border text-xs font-semibold transition-colors cursor-pointer ${
              mainTab === "records"
                ? "border-amber-400 bg-amber-500/15 text-amber-700 dark:text-amber-200"
                : "border-slate-200 dark:border-white/[0.08] bg-white dark:bg-[#0B132B] text-slate-700 dark:text-[#F4F7FB] hover:bg-slate-100 dark:hover:bg-white/[0.05]"
            }`}
          >
            <span>{isFr ? "Écritures à valider" : "Entries to review"}</span>
            {totalPendingCount > 0 && (
              <span className="px-1.5 rounded-full bg-amber-500/20 text-amber-700 dark:text-amber-300 text-[10px] font-bold">
                {totalPendingCount}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setMainTab("audit")}
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border text-xs font-semibold transition-colors cursor-pointer ${
              mainTab === "audit"
                ? "border-cyan-400 bg-cyan-500/15 text-cyan-700 dark:text-cyan-200"
                : "border-slate-200 dark:border-white/[0.08] bg-white dark:bg-[#0B132B] text-slate-700 dark:text-[#F4F7FB] hover:bg-slate-100 dark:hover:bg-white/[0.05]"
            }`}
          >
            <span>{isFr ? "Trésorerie & Audit" : "Cash Flow & Audit"}</span>
            {auditIssuesCount > 0 && (
              <span className="px-1.5 rounded-full bg-amber-500/20 text-amber-700 dark:text-amber-300 text-[10px] font-bold">
                {auditIssuesCount}
              </span>
            )}
          </button>
          {Array.isArray(overview?.kpi_library) && overview.kpi_library.length > 0 && (
            <button
              type="button"
              onClick={() => setKpiDrawerOpen(true)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200 dark:border-white/[0.08] bg-white dark:bg-[#0B132B] hover:bg-slate-100 dark:hover:bg-white/[0.05] text-xs font-semibold text-slate-700 dark:text-[#F4F7FB] transition-colors cursor-pointer"
            >
              <SlidersHorizontal size={14} className="text-[#0076FF] dark:text-[#00D4FF]" />
              <span>{ac.customizeKpis}</span>
            </button>
          )}
        </div>}
      </div>

      {/* Slim Feedback / Alert Strip */}
      {actionFeedback && (
        <div
          role={actionFeedback.tone === "err" ? "alert" : "status"}
          className={`rounded-xl px-3.5 py-2.5 text-xs flex items-center justify-between gap-2 border ${
            actionFeedback.tone === "err"
              ? "bg-rose-50 dark:bg-rose-950/30 border-rose-200 dark:border-rose-800/50 text-rose-700 dark:text-rose-300"
              : "bg-emerald-50 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-800/50 text-emerald-700 dark:text-emerald-300"
          }`}
        >
          <span>{actionFeedback.text}</span>
          <button
            type="button"
            onClick={() => setActionFeedback(null)}
            className="opacity-70 hover:opacity-100 cursor-pointer"
          >
            <X size={13} />
          </button>
        </div>
      )}

      {overview?.source_context?.selection && overview.source_context.state !== "READY" && (
        <div
          role="alert"
          className="rounded-2xl border border-amber-300 bg-amber-50/70 dark:border-amber-500/30 dark:bg-amber-950/25 p-3.5 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-amber-900 dark:text-amber-200"
        >
          <div>
            <strong>{overview.source_context.name || (isFr ? "Source" : "Source")} : </strong>
            {isFr
              ? overview.source_context.diagnostic_message_fr ||
                "Source indisponible ou sans données exploitables."
              : overview.source_context.diagnostic_message_en ||
                "Source unavailable or without usable data."}
          </div>
          <Link
            href={overview.source_context.authorize_path || "/connections"}
            className="px-3 py-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white font-bold shrink-0"
          >
            {isFr ? "Configurer les sources" : "Configure sources"}
          </Link>
        </div>
      )}

      {duplicateInvoices.length > 0 && (
        <div
          role="alert"
          className="rounded-2xl px-4 py-3 bg-amber-50 dark:bg-amber-950/35 border border-amber-300 dark:border-amber-700/60 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs text-amber-900 dark:text-amber-200"
        >
          <div className="flex items-center gap-2">
            <ShieldAlert size={16} className="text-amber-600 dark:text-amber-400 shrink-0" />
            <span className="font-bold">
              {isFr
                ? `${duplicateInvoices.length} facture(s) présentent un risque de doublon`
                : `${duplicateInvoices.length} invoice(s) flagged for duplicate risk`}
            </span>
          </div>
          <button
            type="button"
            onClick={() => setSelectedInvoice(duplicateInvoices[0])}
            className="px-3 py-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold shrink-0 cursor-pointer"
          >
            {isFr ? "Vérifier le doublon" : "Inspect Duplicate"}
          </button>
        </div>
      )}

      {/* Non-destructive audit alert for aggregated dataset summary rows (e.g. missing COGS) */}
      {(overview?.imported_summary_audit_warnings?.length ?? 0) > 0 && (
        <div
          role="alert"
          className="rounded-2xl border border-amber-400/35 bg-amber-50/80 dark:bg-amber-950/25 px-4 py-3 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-amber-900 dark:text-amber-100"
        >
          <div className="space-y-0.5">
            <div className="font-bold flex items-center gap-1.5">
              <AlertTriangle size={14} className="text-amber-500 shrink-0" />
              <span>
                {isFr
                  ? "Audit d'intégrité — Écriture de synthèse importée détectée"
                  : "Integrity audit — Aggregated dataset-import entry detected"}
              </span>
            </div>
            <p className="text-[11px] opacity-90">
              {isFr
                ? overview?.imported_summary_audit_warnings?.[0]?.reason_fr
                : overview?.imported_summary_audit_warnings?.[0]?.reason_en}
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              setMainTab("records");
              setRecordsView("transactions");
            }}
            className="px-3 py-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold shrink-0 cursor-pointer"
          >
            {isFr ? "Inspecter & reclasser" : "Inspect & reclassify"}
          </button>
        </div>
      )}

      {/* ==================== TAB 1: RÉSUMÉ (4 KPIs + 2-COLUMN COCKPIT) ==================== */}
      {mainTab === "overview" && (
        <div className="space-y-5">
          {/* 4 KPI Row Maximum (never repeated numbers, never >4 in default mode) */}
          {headlineKpis ? (
            <div className="grid grid-cols-1 min-[340px]:grid-cols-2 lg:grid-cols-4 gap-2.5 sm:gap-4 auto-rows-fr">
              {headlineKpis.map((item) =>
                item.calculable && item.value !== null && item.value !== undefined ? (
                  <DynamicKpiTile
                    key={item.key}
                    item={{ ...item, visible: true }}
                    locale={locale}
                    icon={kpiIconForKey(item.key)}
                    onClick={() => handleKpiClick(item)}
                  />
                ) : (
                  <div
                    key={item.key}
                    className="h-full min-h-[138px] p-4 sm:p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-dashed border-slate-200 dark:border-white/[0.08] flex flex-col justify-between gap-2"
                  >
                    <div className="text-xs sm:text-[13px] font-semibold text-slate-700 dark:text-[#CBD5E1]">
                      {isFr ? item.label_fr : item.label_en}
                    </div>
                    <div className="text-2xl font-extrabold tracking-tight text-slate-300 dark:text-slate-600">—</div>
                    <p className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                      {isFr
                        ? item.unavailable_reason_fr || "Aucune écriture au grand livre pour cette période."
                        : item.unavailable_reason_en || "No ledger entries for this period."}
                    </p>
                  </div>
                )
              )}
            </div>
          ) : dynamicVisible !== null ? (
            dynamicVisible.length > 0 || isStrictlyUpToDate || totalPendingCount > 0 ? (
              <div className="grid grid-cols-1 min-[340px]:grid-cols-2 lg:grid-cols-4 gap-2.5 sm:gap-4 auto-rows-fr">
                {dynamicVisible.map((item) => (
                  <DynamicKpiTile
                    key={item.key}
                    item={item}
                    locale={locale}
                    icon={kpiIconForKey(item.key)}
                    onClick={() => handleKpiClick(item)}
                  />
                ))}

                {/* 4th Interactive Validation Status Card when < 4 KPIs are returned */}
                {dynamicVisible.length < 4 && (isStrictlyUpToDate || totalPendingCount > 0 || canProposeFromSource) && (
                  <button
                    type="button"
                    onClick={() => {
                      setMainTab("records");
                      setRecordsView(totalPendingCount > 0 ? "pending" : "transactions");
                    }}
                    className="h-full min-h-[138px] p-4 sm:p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] hover:border-[#0076FF]/60 hover:shadow-md shadow-xs flex flex-col justify-between gap-2.5 text-left transition-all group cursor-pointer"
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="p-1.5 rounded-lg bg-blue-50 dark:bg-[#111D3D] text-[#0076FF] dark:text-[#00D4FF]">
                          {isStrictlyUpToDate ? <CheckCircle2 size={14} /> : <Clock size={14} />}
                        </span>
                        <span
                          className={`px-2 py-0.5 rounded-md text-[10px] font-bold ${
                            isStrictlyUpToDate
                              ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400"
                              : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                          }`}
                        >
                          {isStrictlyUpToDate
                            ? isFr
                              ? "✓ 0 en attente"
                              : "✓ 0 pending"
                            : totalPendingCount > 0
                              ? isFr
                                ? `${totalPendingCount} à valider`
                                : `${totalPendingCount} to validate`
                              : isFr
                                ? "Nouvelles données"
                                : "New data ready"}
                        </span>
                      </div>
                      <div className="text-xs sm:text-[13px] font-semibold text-slate-700 dark:text-[#CBD5E1]">
                        {isFr ? "Statut validation" : "Validation Status"}
                      </div>
                    </div>

                    <div className="text-xl sm:text-2xl font-extrabold tracking-tight text-slate-900 dark:text-[#F4F7FB]">
                      {isStrictlyUpToDate
                        ? ac.allUpToDate
                        : totalPendingCount > 0
                          ? `${totalPendingCount} ${ac.toValidateBadge.toLowerCase()}`
                          : isFr
                            ? "À préparer"
                            : "Ready to review"}
                    </div>

                    <div className="flex items-center justify-between gap-2 pt-1 text-[11px] text-slate-500 dark:text-[#94A3B8]">
                      <span className="truncate">
                        {hasConfirmedLedger && isLedgerBalanced
                          ? isFr
                            ? "Grand Livre équilibré"
                            : "Balanced ledger"
                          : isFr
                            ? "Gouvernance active"
                            : "Governance active"}
                      </span>
                      <span className="text-[10px] font-bold text-[#0076FF] dark:text-[#00D4FF] whitespace-nowrap">
                        {isFr ? "Voir détail" : "View detail"} →
                      </span>
                    </div>
                  </button>
                )}
              </div>
            ) : (
              <div className="p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-dashed border-slate-200 dark:border-white/[0.08] text-center space-y-2">
                <div className="text-sm font-bold text-slate-900 dark:text-[#F4F7FB]">
                  {isFr
                    ? "Aucun indicateur financier calculable sur la sélection actuelle"
                    : "No calculable financial KPIs for the current selection"}
                </div>
                <p className="text-xs text-slate-500 dark:text-[#94A3B8] max-w-xl mx-auto">
                  {isFr
                    ? "Sélectionnez un fichier financier, un connecteur commercial ou ajoutez une écriture au Grand Livre."
                    : "Select a financial file, commerce connector, or add a General Ledger entry."}
                </p>
              </div>
            )
          ) : hasConfirmedLedger || invoices.length > 0 ? (
            <div className="grid grid-cols-1 min-[340px]:grid-cols-2 lg:grid-cols-4 gap-2.5 sm:gap-4 auto-rows-fr">
              {hasConfirmedLedger && (
                <>
                  <button
                    type="button"
                    onClick={() => setMainTab("ledger")}
                    className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] hover:border-[#0076FF]/60 shadow-xs flex flex-col justify-between text-left cursor-pointer"
                  >
                    <div className="flex items-center justify-between w-full text-xs font-semibold text-slate-500 dark:text-[#94A3B8]">
                      <span>{isFr ? "Revenus comptabilisés" : "Posted Revenue"}</span>
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-emerald-50 dark:bg-emerald-950/30 text-emerald-600 dark:text-emerald-400 text-[10px] font-bold">
                        <ArrowUpRight size={12} /> {isFr ? "Confirmé" : "Confirmed"}
                      </span>
                    </div>
                    <div className="text-2xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-2">
                      <DisplayAmount amount={revenue} currency={currency} locale={locale} />
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMainTab("records");
                      setRecordsView("transactions");
                    }}
                    className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] hover:border-[#0076FF]/60 shadow-xs flex flex-col justify-between text-left cursor-pointer"
                  >
                    <div className="flex items-center justify-between w-full text-xs font-semibold text-slate-500 dark:text-[#94A3B8]">
                      <span>{isFr ? "Dépenses confirmées" : "Confirmed Expenses"}</span>
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-rose-50 dark:bg-rose-950/30 text-rose-600 dark:text-rose-400 text-[10px] font-bold">
                        <ArrowDownRight size={12} /> {isFr ? "Confirmé" : "Confirmed"}
                      </span>
                    </div>
                    <div className="text-2xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-2">
                      <DisplayAmount amount={expenses} currency={currency} locale={locale} />
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => setMainTab("ledger")}
                    className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] hover:border-[#0076FF]/60 shadow-xs flex flex-col justify-between text-left cursor-pointer"
                  >
                    <div className="text-xs font-semibold text-slate-500 dark:text-[#94A3B8]">
                      {isFr ? "Bénéfice net comptable" : "Confirmed Net Profit"}
                    </div>
                    <div className="text-2xl font-extrabold text-emerald-600 dark:text-emerald-400 mt-2">
                      <DisplayAmount amount={netProfit} currency={currency} locale={locale} />
                    </div>
                  </button>
                </>
              )}
              {invoices.length > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setMainTab("records");
                    setRecordsView("invoices");
                  }}
                  className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] hover:border-[#0076FF]/60 shadow-xs flex flex-col justify-between text-left cursor-pointer"
                >
                  <div className="text-xs font-semibold text-slate-500 dark:text-[#94A3B8]">
                    {isFr ? "Factures impayées" : "Unpaid Invoices"}
                  </div>
                  <div className="text-2xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-2">
                    {unpaidInvoicesCount}
                  </div>
                </button>
              )}
            </div>
          ) : null}

          {/* 2-Column Asymmetric Layout */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
            {/* Left Main Analytical Column */}
            <div className="xl:col-span-8 space-y-5">
              {/* Interactive Historical Chart */}
              {overview?.chart?.available && chartSeries.length > 0 && (() => {
                const chartMeta = overview.chart;
                const ctxKind = chartMeta.context_kind || "commercial_sales";
                const chartTitle =
                  (isFr ? chartMeta.title_fr : chartMeta.title_en) || ac.monthlyEvolution;
                const chartSubtitle =
                  (isFr ? chartMeta.subtitle_fr : chartMeta.subtitle_en) ||
                  (chartMeta.origin === "confirmed_ledger"
                    ? isFr
                      ? "Calculé à partir des dates réelles des écritures validées au Grand Livre."
                      : "Computed from actual dates of confirmed General Ledger entries."
                    : isFr
                      ? `Source « ${detectedSources.map((s) => s.name).join(", ") || overview.source_context?.name || "Active"} » · Dates réelles des données · Cliquez sur une barre pour inspecter.`
                      : "Actual data dates · Click any bar to inspect exact period figures.");
                const primaryLabel =
                  (isFr ? chartMeta.primary_label_fr : chartMeta.primary_label_en) ||
                  (chartMeta.origin === "confirmed_ledger"
                    ? isFr
                      ? "Revenus"
                      : "Revenue"
                    : isFr
                      ? "Ventes"
                      : "Sales");
                const secondaryLabel =
                  (isFr ? chartMeta.secondary_label_fr : chartMeta.secondary_label_en) ||
                  (ctxKind === "bank_cashflow"
                    ? isFr
                      ? "Décaissements"
                      : "Cash Outflows"
                    : isFr
                      ? "Profit"
                      : "Profit");
                const taxNote = isFr ? chartMeta.tax_status_note_fr : chartMeta.tax_status_note_en;
                const isExpensePrimary = ctxKind === "supplier_expenses" || ctxKind === "payroll";
                const isBankFlow = ctxKind === "bank_cashflow";

                return (
                <div
                  id="accounting-chart"
                  className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-3"
                >
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-sm font-extrabold text-slate-900 dark:text-[#F4F7FB] flex items-center gap-2">
                          <TrendingUp size={16} className={isExpensePrimary ? "text-amber-500" : isBankFlow ? "text-emerald-500" : "text-[#0076FF]"} />
                          <span>{chartTitle}</span>
                        </h2>
                        {taxNote && (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/25">
                            {taxNote}
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-500 dark:text-[#94A3B8] mt-0.5">
                        {chartSubtitle}
                      </p>
                    </div>

                    <div className="flex items-center gap-1 rounded-xl bg-slate-100 dark:bg-[#111D3D] p-1 text-[11px] font-semibold">
                      {(
                        [
                          ["all", ac.allPeriods],
                          ["last_30d", ac.last30d],
                          ["quarter", ac.quarter],
                          ["year", ac.year],
                        ] as Array<[PeriodFilter, string]>
                      ).map(([pid, plabel]) => (
                        <button
                          key={pid}
                          type="button"
                          onClick={() => setPeriodFilter(pid)}
                          className={`px-2.5 py-1 rounded-lg transition-colors cursor-pointer ${
                            periodFilter === pid
                              ? "bg-[#0076FF] text-white font-bold shadow-xs"
                              : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                          }`}
                        >
                          {plabel}
                        </button>
                      ))}
                    </div>
                  </div>

                  <HorizontalScroller>
                    <div
                      className="h-44 flex items-end gap-2 pt-3"
                      style={{ minWidth: `${Math.max(chartSeries.slice(-24).length * 46, 320)}px` }}
                    >
                      {(() => {
                        const visiblePts = chartSeries.slice(-24);
                        const getPrimary = (s: NonNullable<NonNullable<FinancialOverview["chart"]>["series"]>[number]) =>
                          s.primary_value !== undefined
                            ? s.primary_value
                            : isExpensePrimary
                              ? s.expenses
                              : (s.revenue ?? s.sales);
                        const getSecondary = (s: NonNullable<NonNullable<FinancialOverview["chart"]>["series"]>[number]) =>
                          s.secondary_value !== undefined
                            ? s.secondary_value
                            : isBankFlow
                              ? s.outflows
                              : s.profit;

                        const maxVal = Math.max(
                          ...visiblePts.map((s) =>
                            Math.max(
                              Math.abs(Number(getPrimary(s) ?? 0)),
                              Math.abs(Number(getSecondary(s) ?? 0))
                            )
                          ),
                          1
                        );
                        return visiblePts.map((pt) => {
                          const pRaw = getPrimary(pt);
                          const sRaw = getSecondary(pt);
                          const pVal = pRaw != null ? Number(pRaw) : null;
                          const sVal = sRaw != null ? Number(sRaw) : null;
                          const hasAct =
                            pt.has_activity !== false &&
                            ((pVal != null && Math.abs(pVal) > 0) ||
                              (sVal != null && Math.abs(sVal) > 0));
                          const pH =
                            pVal != null && Math.abs(pVal) > 0
                              ? Math.max(4, (Math.abs(pVal) / maxVal) * 100)
                              : 0;
                          const sH =
                            sVal != null && Math.abs(sVal) > 0
                              ? Math.max(4, (Math.abs(sVal) / maxVal) * 100)
                              : 0;
                          const isSelected = selectedPoint?.period === pt.period;

                          return (
                            <button
                              key={pt.period}
                              type="button"
                              onClick={() => setSelectedChartPeriod(pt.period)}
                              onMouseEnter={() => setSelectedChartPeriod(pt.period)}
                              title={`${pt.period}: ${primaryLabel} ${pVal ?? 0} ${currency}${sVal != null ? ` | ${secondaryLabel}: ${sVal} ${currency}` : ""}`}
                              className={`flex-1 flex flex-col items-center h-full justify-end rounded-lg px-1 py-0.5 transition-colors cursor-pointer ${
                                isSelected
                                  ? "bg-blue-50/80 dark:bg-[#0076FF]/15 ring-1 ring-[#0076FF]/40"
                                  : "hover:bg-slate-50 dark:hover:bg-white/[0.03]"
                              }`}
                            >
                              <div className="w-full max-w-[26px] flex items-end gap-1 h-full justify-center">
                                {!hasAct ? (
                                  <div className="w-full h-1 rounded-full bg-slate-300/80 dark:bg-white/20" />
                                ) : (
                                  <>
                                    {pVal != null && (
                                      <div
                                        className={`w-1/2 rounded-t ${
                                          isExpensePrimary
                                            ? "bg-gradient-to-t from-amber-500 to-amber-300"
                                            : isBankFlow
                                              ? "bg-gradient-to-t from-emerald-600 to-emerald-400"
                                              : "bg-gradient-to-t from-[#0076FF] to-[#00D4FF]"
                                        }`}
                                        style={{ height: `${pH}%` }}
                                      />
                                    )}
                                    {sVal != null && (
                                      <div
                                        className={`w-1/2 rounded-t ${
                                          isBankFlow
                                            ? "bg-rose-500"
                                            : sVal >= 0
                                              ? "bg-emerald-500"
                                              : "bg-rose-500"
                                        }`}
                                        style={{ height: `${sH}%` }}
                                      />
                                    )}
                                  </>
                                )}
                              </div>
                              <span className="mt-1 text-[10px] font-mono text-slate-500 dark:text-[#94A3B8]">
                                {pt.period}
                              </span>
                            </button>
                          );
                        });
                      })()}
                    </div>
                  </HorizontalScroller>

                  {selectedPoint && (() => {
                    const selPrimary =
                      selectedPoint.primary_value !== undefined
                        ? selectedPoint.primary_value
                        : isExpensePrimary
                          ? selectedPoint.expenses
                          : (selectedPoint.revenue ?? selectedPoint.sales);
                    const selSecondary =
                      selectedPoint.secondary_value !== undefined
                        ? selectedPoint.secondary_value
                        : isBankFlow
                          ? selectedPoint.outflows
                          : selectedPoint.profit;
                    return (
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100 dark:border-white/[0.06] text-xs">
                      <span className="font-mono font-bold text-slate-700 dark:text-slate-200">
                        {isFr ? "Période" : "Period"} {selectedPoint.period}
                        {selectedPoint.has_activity === false && (
                          <span className="ml-2 font-sans font-normal text-[11px] text-slate-400">
                            · {isFr ? "Aucune activité ce mois" : "No activity this month"}
                          </span>
                        )}
                      </span>
                      <div className="flex flex-wrap items-center gap-4">
                        {selPrimary != null && (
                          <span
                            className={`inline-flex items-center gap-1.5 font-bold ${
                              isExpensePrimary
                                ? "text-amber-600 dark:text-amber-400"
                                : isBankFlow
                                  ? "text-emerald-600 dark:text-emerald-400"
                                  : "text-[#0076FF] dark:text-[#00D4FF]"
                            }`}
                          >
                            <span
                              className={`w-2 h-2 rounded-xs ${
                                isExpensePrimary ? "bg-amber-500" : isBankFlow ? "bg-emerald-500" : "bg-[#0076FF]"
                              }`}
                            />
                            {`${primaryLabel} : `}
                            <DisplayAmount
                              amount={Number(selPrimary ?? 0)}
                              currency={currency}
                              locale={locale}
                            />
                          </span>
                        )}
                        {selSecondary != null && (
                          <span
                            className={`inline-flex items-center gap-1.5 font-bold ${
                              isBankFlow
                                ? "text-rose-600 dark:text-rose-400"
                                : "text-emerald-600 dark:text-emerald-400"
                            }`}
                          >
                            <span
                              className={`w-2 h-2 rounded-xs ${
                                isBankFlow ? "bg-rose-500" : "bg-emerald-500"
                              }`}
                            />
                            {`${secondaryLabel} : `}
                            <DisplayAmount
                              amount={Number(selSecondary)}
                              currency={currency}
                              locale={locale}
                            />
                          </span>
                        )}
                      </div>
                    </div>
                    );
                  })()}
                </div>
                );
              })()}

              {/* Clickable Top Categories / Departments */}
              {(deptRows.length > 0 || productRows.length > 0) && (
                <div
                  id="accounting-categories"
                  className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                      {deptRows.length > 0
                        ? hasConfirmedLedger && deptRows.every((d) => d.net_amount != null && d.sales == null)
                          ? ac.topAccountsTitle
                          : ac.topCategoriesTitle
                        : isFr
                          ? "Top Produits / Services"
                          : "Top Products / Services"}
                    </h3>
                    <span className="text-[11px] text-slate-400">
                      {ac.clickToInspect}
                    </span>
                  </div>

                  <div className="divide-y divide-slate-100 dark:divide-white/[0.05]">
                    {(deptRows.length > 0
                      ? deptRows.slice(0, 6)
                      : productRows.slice(0, 6).map(
                          (p): DepartmentProfitRow => ({
                            department: p.product,
                            sales: p.sales,
                            profit: p.profit,
                            margin_pct: p.margin_pct,
                          })
                        )
                    ).map((d) => {
                      const valProfit = Number(d.profit ?? d.net_amount ?? 0);
                      return (
                        <button
                          key={d.department}
                          type="button"
                          onClick={() => setSelectedDeptRow(d)}
                          className="w-full flex items-center justify-between gap-3 py-2.5 px-2 rounded-xl hover:bg-blue-50/50 dark:hover:bg-[#111D3D]/60 transition-colors text-left text-xs cursor-pointer group"
                        >
                          <span className="font-semibold text-slate-800 dark:text-white group-hover:text-[#0076FF] dark:group-hover:text-[#00D4FF] truncate">
                            {d.department}
                          </span>
                          <div className="flex items-center gap-3 shrink-0 font-mono">
                            {d.sales != null && (
                              <span className="text-slate-600 dark:text-slate-300">
                                <DisplayAmount amount={d.sales} currency={currency} locale={locale} />
                              </span>
                            )}
                            {(d.profit != null || d.net_amount != null) && (
                              <span
                                className={
                                  valProfit >= 0
                                    ? "text-emerald-600 dark:text-emerald-400 font-bold"
                                    : "text-rose-600 font-bold"
                                }
                              >
                                <DisplayAmount amount={valProfit} currency={currency} locale={locale} />
                              </span>
                            )}
                            {d.margin_pct != null && (
                              <span className="px-1.5 py-0.5 rounded bg-slate-100 dark:bg-white/10 text-[10px] font-bold text-slate-600 dark:text-slate-300">
                                {d.margin_pct} %
                              </span>
                            )}
                            <ArrowUpRight size={13} className="text-slate-400 group-hover:text-[#0076FF]" />
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>

            {/* Right Control Column: Approval Queue (only when pending) + Accountant Export Card */}
            <div className="xl:col-span-4 space-y-5">
              {renderPendingApprovalCard(true)}

              <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-4">
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                      {ac.readyForAccountant}
                    </h3>
                  </div>

                  {hasConfirmedLedger ? (
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 text-[11px] font-extrabold">
                      <ShieldCheck size={12} />
                      {isLedgerBalanced ? ac.ledgerBalanced : ac.ledgerCheckBalance}
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-100 dark:bg-white/10 text-slate-600 dark:text-slate-300 text-[11px] font-bold">
                      {ac.noConfirmedEntries}
                    </span>
                  )}
                </div>

                <div className="space-y-2 text-xs">
                  <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]/70 flex items-center justify-between">
                    <span className="text-slate-500 dark:text-[#94A3B8] font-medium">
                      {ac.confirmedEntriesLabel}
                    </span>
                    <span className="font-extrabold text-slate-900 dark:text-white font-mono">
                      {confirmedTxCount}
                    </span>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]/70 flex items-center justify-between">
                    <span className="text-slate-500 dark:text-[#94A3B8] font-medium">
                      {ac.trialBalanceLabel}
                    </span>
                    <span className="font-extrabold text-slate-900 dark:text-white font-mono">
                      {balanceTotal != null && balanceTotal > 0 ? (
                        <DisplayAmount amount={Number(balanceTotal)} currency={currency} locale={locale} />
                      ) : (
                        "—"
                      )}
                    </span>
                  </div>
                </div>

                <div className="space-y-2 pt-1">
                  <button
                    type="button"
                    onClick={() => void handleExport("pdf", "accountant")}
                    disabled={Boolean(exportingFmt)}
                    className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] disabled:opacity-50 text-white text-xs font-bold shadow-xs cursor-pointer"
                  >
                    <Download size={14} />
                    <span>{ac.downloadPdf}</span>
                  </button>
                  {statements?.source_dossier?.can_export_client_pdf && (
                    <button
                      type="button"
                      onClick={() => void handleExport("pdf", "client")}
                      disabled={Boolean(exportingFmt)}
                      className="w-full inline-flex items-center justify-center gap-2 py-2 px-4 rounded-xl border border-sky-500/30 bg-sky-500/10 hover:bg-sky-500/20 disabled:opacity-50 text-sky-700 dark:text-sky-300 text-xs font-bold cursor-pointer"
                    >
                      <FileText size={13} />
                      <span>{isFr ? "Document Client (PDF)" : "Client Statement (PDF)"}</span>
                    </button>
                  )}

                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => void handleExport("xlsx")}
                      disabled={Boolean(exportingFmt)}
                      className="py-2 px-3 rounded-xl border border-slate-200 dark:border-white/10 hover:bg-slate-50 dark:hover:bg-white/[0.04] text-xs font-bold text-slate-700 dark:text-white cursor-pointer"
                    >
                      {ac.exportExcel}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleExport("csv")}
                      disabled={Boolean(exportingFmt)}
                      className="py-2 px-3 rounded-xl border border-slate-200 dark:border-white/10 hover:bg-slate-50 dark:hover:bg-white/[0.04] text-xs font-bold text-slate-700 dark:text-white cursor-pointer"
                    >
                      {ac.exportCsv}
                    </button>
                  </div>

                  <div className="grid grid-cols-3 gap-1.5">
                    <button
                      type="button"
                      onClick={() => void handleExport("fec")}
                      disabled={Boolean(exportingFmt)}
                      className="py-1.5 px-2 rounded-xl border border-slate-200/80 dark:border-white/10 hover:bg-slate-50 dark:hover:bg-white/[0.04] text-[11px] font-semibold text-slate-700 dark:text-slate-200 cursor-pointer"
                    >
                      {ac.exportFec}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleExport("iif")}
                      disabled={Boolean(exportingFmt)}
                      className="py-1.5 px-2 rounded-xl border border-slate-200/80 dark:border-white/10 hover:bg-slate-50 dark:hover:bg-white/[0.04] text-[11px] font-semibold text-slate-700 dark:text-slate-200 cursor-pointer"
                    >
                      {ac.exportIif}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleExport("json")}
                      disabled={Boolean(exportingFmt)}
                      className="py-1.5 px-2 rounded-xl border border-slate-200/80 dark:border-white/10 hover:bg-slate-50 dark:hover:bg-white/[0.04] text-[11px] font-semibold text-slate-700 dark:text-slate-200 cursor-pointer"
                    >
                      {ac.exportJson}
                    </button>
                  </div>

                  <button
                    type="button"
                    onClick={() => {
                      setMainTab("records");
                      setRecordsView("ocr");
                      setTimeout(() => {
                        document.getElementById("ocr-documents")?.scrollIntoView?.({ behavior: "smooth" });
                      }, 80);
                    }}
                    className="w-full inline-flex items-center justify-center gap-2 py-2 px-3 rounded-xl border border-slate-200/70 dark:border-white/[0.07] hover:bg-slate-50 dark:hover:bg-white/[0.04] text-[11px] font-semibold text-slate-600 dark:text-slate-300 cursor-pointer"
                  >
                    <Upload size={13} />
                    <span>{ac.importInvoiceOcr}</span>
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Slim Invoice Window Pagination Bar */}
          {invoices.length > 0 && (
            <div className="px-4 py-2.5 rounded-xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500 dark:text-[#94A3B8]">
              <span>
                {isFr
                  ? `${filteredInvoices.length} facture(s) affichée(s) sur ${invoices.length} chargée(s) (fenêtre max ${invoiceLimit}) · Devise : ${overviewCurrency}.`
                  : `Showing ${filteredInvoices.length} of ${invoices.length} loaded invoice(s) (window max ${invoiceLimit}) · Reporting currency: ${overviewCurrency}.`}
              </span>
              {invoices.length >= invoiceLimit && invoiceLimit < MAX_ACCOUNTING_LIMIT && (
                <button
                  type="button"
                  onClick={() => setInvoiceLimit(MAX_ACCOUNTING_LIMIT)}
                  className="font-semibold text-[#0076FF] dark:text-[#00D4FF] hover:underline cursor-pointer"
                >
                  {isFr
                    ? `Charger plus de factures (+${MAX_ACCOUNTING_LIMIT - invoiceLimit})`
                    : `Load more invoices (+${MAX_ACCOUNTING_LIMIT - invoiceLimit})`}
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {(mainTab === "revenue" || mainTab === "expenses") && (
        <section className="space-y-4 rounded-2xl border border-cyan-500/15 bg-white p-4 dark:bg-[#0B132B]">
          <h2 className="text-lg font-bold">{mainTab === "revenue" ? simple[1] : simple[2]}</h2>
          {renderFilterStrip()}
          <div className="space-y-2" data-testid="simple-finance-movements">
            {filteredTransactions.filter((tx) => tx.transaction_type === (mainTab === "revenue" ? "revenue" : "expense")).map((tx) => (
              <button type="button" key={tx.id} onClick={() => setSelectedTransaction(tx)}
                className="flex w-full items-center justify-between gap-3 rounded-xl border border-slate-200 p-3 text-left dark:border-white/10">
                <span><span className="block font-semibold">{tx.description}</span><span className="block text-xs text-slate-500">{tx.transaction_date} · {tx.status}</span></span>
                <DisplayAmount amount={tx.amount} currency={tx.currency} locale={locale} />
              </button>
            ))}
            {!filteredTransactions.some((tx) => tx.transaction_type === (mainTab === "revenue" ? "revenue" : "expense")) && (
              <p className="text-sm text-slate-500">{ac.noConfirmedEntries}</p>
            )}
          </div>
          {renderInvoiceTable(mainTab === "revenue" ? receivableInvoices : payableInvoices, ac.noConfirmedEntries)}
        </section>
      )}
      {mainTab === "documents" && (
        <section className="space-y-4">
          {canReadAccounting && (
            <button type="button" disabled={Boolean(exportingFmt)} onClick={() => void handleExport("pdf")}
              className="inline-flex items-center gap-2 rounded-xl bg-[#6654EF] px-4 py-2 text-sm font-semibold text-white">
              <Download size={16} />{simple[5]}
            </button>
          )}
          <TransactionsReceiptsWorkspace compact initialOrderRef={deepLinkOrder} initialMode={deepLinkMode} />
        </section>
      )}

      {/* ==================== TAB: VENTES & REÇUS (UNIVERSAL WHITE-LABEL) ==================== */}
      {mainTab === "sales" && (
        <TransactionsReceiptsWorkspace
          compact
          initialOrderRef={deepLinkOrder}
          initialMode={deepLinkMode}
        />
      )}

      {/* ==================== TAB: COMPTABILITÉ TEMPS RÉEL (DEDICATED) ==================== */}
      {mainTab === "realtime" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-2xl border border-cyan-400/20 bg-white dark:bg-[#0B132B] p-4">
              <div className="text-[11px] font-semibold text-slate-500">
                {isFr ? "Factures émises aujourd'hui" : "Invoices issued today"}
              </div>
              <div className="mt-1 text-2xl font-extrabold tabular-nums">
                {realtimeSummary?.invoices_today_count ?? 0}
              </div>
            </div>
            <div className="rounded-2xl border border-cyan-400/20 bg-white dark:bg-[#0B132B] p-4">
              <div className="text-[11px] font-semibold text-slate-500">
                {isFr ? "Paiements reçus (PSP / Terminal)" : "Payments received (PSP / Terminal)"}
              </div>
              <div className="mt-1 text-2xl font-extrabold tabular-nums text-cyan-500">
                <DisplayAmount
                  amount={realtimeSummary?.payments_received_today ?? 0}
                  currency={realtimeSummary?.currency || currency}
                  locale={locale}
                />
              </div>
            </div>
            <div className="rounded-2xl border border-emerald-400/20 bg-white dark:bg-[#0B132B] p-4">
              <div className="text-[11px] font-semibold text-slate-500">
                {isFr ? "Encaissements bancaires confirmés" : "Bank-confirmed settlements"}
              </div>
              <div className="mt-1 text-2xl font-extrabold tabular-nums text-emerald-500">
                <DisplayAmount
                  amount={realtimeSummary?.bank_settled_today ?? 0}
                  currency={realtimeSummary?.currency || currency}
                  locale={locale}
                />
              </div>
            </div>
            <div className="rounded-2xl border border-amber-400/20 bg-white dark:bg-[#0B132B] p-4">
              <div className="text-[11px] font-semibold text-slate-500">
                {isFr ? "Approbations en attente" : "Pending approvals"}
              </div>
              <div className="mt-1 text-2xl font-extrabold tabular-nums text-amber-500">
                {realtimeSummary?.pending_approvals_count ?? totalPendingCount}
              </div>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 dark:border-white/10 bg-white dark:bg-[#0B132B] p-5">
            <div className="flex items-center justify-between gap-2 pb-3 border-b border-slate-200 dark:border-white/10">
              <h3 className="text-sm font-extrabold">
                {isFr ? "Flux comptable en direct" : "Live accounting stream"}
              </h3>
              <span className="text-[11px] text-slate-500">
                {isFr ? "0 donnée fictive · 0 crédit IA" : "0 mock data · 0 AI credits"}
              </span>
            </div>
            {(realtimeSummary?.recent_sales?.length ?? 0) === 0 ? (
              <p className="py-8 text-center text-xs text-slate-500">
                {isFr
                  ? "Aucune vente ou encaissement temps réel reçu aujourd'hui. Connectez une caisse ou une boutique pour suivre vos flux comptables en direct."
                  : "No real-time sale or settlement received today. Connect a POS or store to monitor live accounting flows."}
              </p>
            ) : (
              <div className="divide-y divide-slate-100 dark:divide-white/5 text-xs">
                {realtimeSummary?.recent_sales?.map((s) => (
                  <div key={s.id} className="flex items-center justify-between gap-3 py-2.5">
                    <div>
                      <span className="font-mono font-bold">{s.invoice_number}</span>
                      <span className="ml-2 text-slate-500">{s.source_provider} · {s.channel}</span>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-mono font-bold tabular-nums">
                        <DisplayAmount amount={s.total} currency={s.currency} locale={locale} />
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setDeepLinkOrder(s.invoice_number);
                          setDeepLinkMode("realtime");
                          setMainTab("sales");
                        }}
                        className="rounded-lg border border-cyan-400/35 px-2.5 py-1 text-[10px] font-bold text-cyan-700 dark:text-cyan-200"
                      >
                        {isFr ? "Reçu" : "Receipt"}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ==================== TAB 2: TRANSACTIONS & FACTURES ==================== */}
      {mainTab === "records" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <HorizontalScroller>
              <div className="flex w-max items-center gap-1.5 rounded-xl bg-slate-100 dark:bg-[#111D3D] p-1 text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => setRecordsView("transactions")}
                  className={`px-3 py-1.5 rounded-lg cursor-pointer ${
                    recordsView === "transactions"
                      ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                      : "text-slate-600 dark:text-slate-400"
                  }`}
                >
                  {isFr ? `Écritures (${filteredTransactions.length})` : `Entries (${filteredTransactions.length})`}
                </button>
                <button
                  type="button"
                  onClick={() => setRecordsView("pending")}
                  className={`px-3 py-1.5 rounded-lg cursor-pointer ${
                    recordsView === "pending"
                      ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                      : "text-slate-600 dark:text-slate-400"
                  }`}
                >
                  {isFr ? `À valider (${totalPendingCount})` : `To Validate (${totalPendingCount})`}
                </button>
                <button
                  type="button"
                  onClick={() => setRecordsView("invoices")}
                  className={`px-3 py-1.5 rounded-lg cursor-pointer ${
                    recordsView === "invoices"
                      ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                      : "text-slate-600 dark:text-slate-400"
                  }`}
                >
                  {isFr ? `Factures AR / AP (${filteredInvoices.length})` : `Invoices AR / AP (${filteredInvoices.length})`}
                </button>
                <button
                  type="button"
                  onClick={() => setRecordsView("ocr")}
                  className={`px-3 py-1.5 rounded-lg cursor-pointer ${
                    recordsView === "ocr"
                      ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                      : "text-slate-600 dark:text-slate-400"
                  }`}
                >
                  {isFr ? "OCR & Pièces" : "OCR & Documents"}
                </button>
              </div>
            </HorizontalScroller>
          </div>

          {recordsView !== "ocr" && renderFilterStrip()}

          {recordsView === "transactions" && renderLedgerTransactionsSection()}
          {recordsView === "pending" && renderPendingApprovalCard(false)}
          {recordsView === "invoices" && (
            <div className="space-y-4">
              {invoices.length > 0 && (
                <div className="px-4 py-2 rounded-xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] flex items-center justify-between text-[11px] text-slate-500 dark:text-[#94A3B8]">
                  <span>
                    {isFr
                      ? `${filteredInvoices.length} facture(s) affichée(s) sur ${invoices.length} chargée(s) (fenêtre max ${invoiceLimit}).`
                      : `Showing ${filteredInvoices.length} of ${invoices.length} loaded invoice(s) (window max ${invoiceLimit}).`}
                  </span>
                  {invoices.length >= invoiceLimit && invoiceLimit < MAX_ACCOUNTING_LIMIT && (
                    <button
                      type="button"
                      onClick={() => setInvoiceLimit(MAX_ACCOUNTING_LIMIT)}
                      className="font-semibold text-[#0076FF] dark:text-[#00D4FF] hover:underline cursor-pointer"
                    >
                      {isFr
                        ? `Charger plus de factures (+${MAX_ACCOUNTING_LIMIT - invoiceLimit})`
                        : `Load more invoices (+${MAX_ACCOUNTING_LIMIT - invoiceLimit})`}
                    </button>
                  )}
                </div>
              )}
              {renderInvoicesSection()}
            </div>
          )}
        </div>
      )}

      {/* ==================== TAB 3: GRAND LIVRE & EXPORT ==================== */}
      {mainTab === "ledger" && (
        <div className="space-y-5">
          <div className="p-5 sm:p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-4">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 pb-3 border-b border-slate-100 dark:border-white/[0.06]">
              <div className="flex items-start gap-2.5">
                <BookOpenCheck size={20} className="text-[#0076FF] dark:text-[#00D4FF] mt-0.5 shrink-0" />
                <div>
                  <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                    {isFr
                      ? "Grand Livre & États financiers (Écritures confirmées)"
                      : "General Ledger & Financial Statements (Confirmed Entries)"}
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
                    {ac.ledgerDescription}
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap xl:flex-nowrap items-center gap-1.5 print:hidden">
                <button
                  type="button"
                  onClick={() => void handleExport("pdf", "accountant")}
                  disabled={Boolean(exportingFmt)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] text-white text-[11px] font-bold whitespace-nowrap cursor-pointer"
                >
                  <FileText size={13} />
                  <span>{ac.downloadPdf}</span>
                </button>
                {statements?.source_dossier?.can_export_client_pdf && (
                  <button
                    type="button"
                    onClick={() => void handleExport("pdf", "client")}
                    disabled={Boolean(exportingFmt)}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-sky-500/30 bg-sky-500/10 text-[11px] font-bold text-sky-700 dark:text-sky-300 whitespace-nowrap cursor-pointer"
                  >
                    <FileText size={13} />
                    <span>{isFr ? "Document Client (PDF)" : "Client Statement (PDF)"}</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => void handleExport("xlsx")}
                  disabled={Boolean(exportingFmt)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-white/10 text-[11px] font-bold text-slate-700 dark:text-white whitespace-nowrap cursor-pointer"
                >
                  <FileSpreadsheet size={13} className="text-emerald-500" />
                  <span>{ac.exportExcel}</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleExport("csv")}
                  disabled={Boolean(exportingFmt)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-white/10 text-[11px] font-bold text-slate-700 dark:text-white whitespace-nowrap cursor-pointer"
                >
                  <span>{ac.exportCsv}</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleExport("fec")}
                  disabled={Boolean(exportingFmt)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-white/10 text-[11px] font-bold text-slate-700 dark:text-white whitespace-nowrap cursor-pointer"
                >
                  <span>{ac.exportFec}</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleExport("iif")}
                  disabled={Boolean(exportingFmt)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-white/10 text-[11px] font-bold text-slate-700 dark:text-white whitespace-nowrap cursor-pointer"
                >
                  <span>{ac.exportIif}</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleExport("json")}
                  disabled={Boolean(exportingFmt)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-white/10 text-[11px] font-bold text-slate-700 dark:text-white whitespace-nowrap cursor-pointer"
                >
                  <span>{ac.exportJson}</span>
                </button>
              </div>
            </div>

            {(detectedSources.length > 0 || Boolean(statements?.source_dossier)) && (
              <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 rounded-xl bg-slate-100/80 dark:bg-[#111D3D]/80 text-[11px]">
                <div className="flex items-center gap-1.5 font-semibold text-slate-600 dark:text-slate-300">
                  <span>{isFr ? "Périmètre du Grand Livre :" : "Ledger Scope:"}</span>
                  <button
                    type="button"
                    onClick={() => setLedgerScope("selected")}
                    className={`px-2.5 py-1 rounded-lg font-bold transition-colors cursor-pointer ${
                      ledgerScope === "selected"
                        ? "bg-[#0076FF] text-white shadow-xs"
                        : "text-slate-600 dark:text-slate-300 hover:bg-white/60 dark:hover:bg-white/5"
                    }`}
                  >
                    {isFr
                      ? `Source active (${statements?.source_dossier?.source_name || detectedSources[0]?.name || overview?.source_context?.name || "Active"})`
                      : `Active source (${statements?.source_dossier?.source_name || detectedSources[0]?.name || overview?.source_context?.name || "Active"})`}
                  </button>
                  <button
                    type="button"
                    onClick={() => setLedgerScope("company")}
                    className={`px-2.5 py-1 rounded-lg font-bold transition-colors cursor-pointer ${
                      ledgerScope === "company"
                        ? "bg-[#0076FF] text-white shadow-xs"
                        : "text-slate-600 dark:text-slate-300 hover:bg-white/60 dark:hover:bg-white/5"
                    }`}
                  >
                    {isFr
                      ? `Grand Livre global${
                          (statements?.company_confirmed_tx_count ?? overview?.ledger_status?.company_confirmed_tx_count) != null
                            ? ` (${statements?.company_confirmed_tx_count ?? overview?.ledger_status?.company_confirmed_tx_count})`
                            : ""
                        }`
                      : `Company Ledger${
                          (statements?.company_confirmed_tx_count ?? overview?.ledger_status?.company_confirmed_tx_count) != null
                            ? ` (${statements?.company_confirmed_tx_count ?? overview?.ledger_status?.company_confirmed_tx_count})`
                            : ""
                        }`}
                  </button>
                </div>
                {statements?.source_dossier && (
                  <span className="text-emerald-700 dark:text-emerald-300 font-semibold">
                    {isFr ? statements.source_dossier.document_role_fr : statements.source_dossier.document_role_en}
                  </span>
                )}
              </div>
            )}

            {ledgerScope === "selected" && statements?.source_dossier && !statements.source_dossier.is_posted_to_ledger && (
              <div className="p-4 rounded-2xl bg-sky-50/70 dark:bg-[#111D3D] border border-sky-200/80 dark:border-sky-500/25 space-y-3 text-xs">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="text-[11px] font-extrabold uppercase tracking-wider text-sky-700 dark:text-sky-300">
                      {isFr ? "Reconnaissance documentaire & dossier préparatoire" : "Contextual Document Recognition & Preparation"}
                    </div>
                    <div className="text-sm font-extrabold text-slate-900 dark:text-white mt-0.5">
                      {isFr ? statements.source_dossier.summary_fr : statements.source_dossier.summary_en}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {canProposeFromSource && proposalSyncStatus === "ready_to_propose" && (
                      <button
                        type="button"
                        onClick={() => void handleProposeEntries()}
                        disabled={proposingEntries}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] text-white text-[11px] font-bold cursor-pointer"
                      >
                        <Sparkles size={12} />
                        <span>{isFr ? "Préparer les écritures (IA)" : "Prepare entries (AI)"}</span>
                      </button>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
                  <div className="p-2.5 rounded-xl bg-white/80 dark:bg-[#0B132B]">
                    <div className="text-[10px] font-semibold text-slate-500">{isFr ? "Émetteur" : "Issuer"}</div>
                    <div className="font-bold text-slate-900 dark:text-white">
                      {statements.source_dossier.issuer_name || "—"}
                    </div>
                  </div>
                  <div className="p-2.5 rounded-xl bg-white/80 dark:bg-[#0B132B]">
                    <div className="text-[10px] font-semibold text-slate-500">{isFr ? "Client / Destinataire" : "Client / Recipient"}</div>
                    <div className="font-bold text-slate-900 dark:text-white">
                      {statements.source_dossier.recipient_name || "—"}
                    </div>
                  </div>
                  <div className="p-2.5 rounded-xl bg-white/80 dark:bg-[#0B132B]">
                    <div className="text-[10px] font-semibold text-slate-500">{isFr ? "Période / Date réelle" : "Actual Date / Period"}</div>
                    <div className="font-bold font-mono text-slate-900 dark:text-white">
                      {statements.source_dossier.period_label || statements.source_dossier.issue_date || "—"}
                    </div>
                  </div>
                  <div className="p-2.5 rounded-xl bg-white/80 dark:bg-[#0B132B]">
                    <div className="text-[10px] font-semibold text-slate-500">{isFr ? "Montant détecté (HT / Source)" : "Detected Amount"}</div>
                    <div className="font-extrabold font-mono text-slate-900 dark:text-white">
                      {statements.source_dossier.subtotal_amount != null ? (
                        <DisplayAmount
                          amount={statements.source_dossier.subtotal_amount}
                          currency={statements.source_dossier.currency || currency}
                          locale={locale}
                        />
                      ) : (
                        "—"
                      )}
                    </div>
                  </div>
                </div>

                {statements.source_dossier.prepared_entries &&
                  statements.source_dossier.prepared_entries.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                        {isFr ? "Écriture comptable préparée (Débit = Crédit)" : "Prepared Double-Entry Posting"}
                      </div>
                      {statements.source_dossier.prepared_entries.map((pe, peIdx) => (
                        <div
                          key={`${pe.debit_account_code}-${pe.credit_account_code}-${peIdx}`}
                          className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-white/85 dark:bg-[#0B132B] border border-slate-200/70 dark:border-white/[0.06]"
                        >
                          <div className="text-slate-700 dark:text-slate-200">
                            <span className="font-mono font-bold text-emerald-700 dark:text-emerald-400">
                              Débit {pe.debit_account_code} {isFr ? pe.debit_account_fr : pe.debit_account_en}
                            </span>
                            <span className="mx-2 text-slate-400">/</span>
                            <span className="font-mono font-bold text-[#0076FF] dark:text-[#00D4FF]">
                              Crédit {pe.credit_account_code} {isFr ? pe.credit_account_fr : pe.credit_account_en}
                            </span>
                          </div>
                          <div className="font-mono font-extrabold text-slate-900 dark:text-white">
                            <DisplayAmount amount={pe.amount} currency={currency} locale={locale} align="end" />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                {(isFr ? statements.source_dossier.accountant_notes_fr : statements.source_dossier.accountant_notes_en) && (
                  <p className="text-[11px] text-slate-600 dark:text-slate-300">
                    {isFr ? statements.source_dossier.accountant_notes_fr : statements.source_dossier.accountant_notes_en}
                  </p>
                )}
              </div>
            )}

            {statements?.available && (
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]/80 border border-slate-200/70 dark:border-white/[0.06] text-[11px]">
                <div className="flex flex-wrap items-center gap-2 text-slate-600 dark:text-slate-300">
                  <span className="font-bold text-slate-800 dark:text-white">
                    {ledgerScope === "company"
                      ? isFr
                        ? "Grand Livre global permanent"
                        : "Company-Wide Permanent Ledger"
                      : isFr
                        ? "Écritures validées pour cette source"
                        : "Confirmed Entries for Active Source"}
                  </span>
                  {statements.period_start && statements.period_end && (
                    <span className="font-mono text-slate-500 dark:text-slate-400">
                      ({statements.period_start} → {statements.period_end})
                    </span>
                  )}
                  <span className="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 font-bold">
                    {statements.confirmed_tx_count ?? 0} {isFr ? "écritures confirmées" : "confirmed entries"}
                  </span>
                </div>
                {overview?.epistemological_tiers?.accounting_proposals?.proposal_sync_status &&
                  ["ready_to_propose", "pending_review"].includes(
                    overview.epistemological_tiers.accounting_proposals.proposal_sync_status
                  ) &&
                  detectedSources.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setMainTab("records");
                        setRecordsView("pending");
                      }}
                      className="text-left sm:text-right font-semibold text-amber-700 dark:text-amber-300 hover:underline cursor-pointer"
                    >
                      {isFr
                        ? `Source « ${detectedSources[0]?.name} » non encore intégrée → Valider`
                        : `Source '${detectedSources[0]?.name}' not yet posted → Review`}
                    </button>
                  )}
              </div>
            )}

            {statements?.available ? (
              <>
                <HorizontalScroller>
                  <div className="flex w-max items-center gap-1.5 rounded-xl bg-slate-100 p-1 text-xs font-medium dark:bg-[#111D3D]">
                    {[
                      ["trial_balance", isFr ? "Balance de vérification" : "Trial Balance"],
                      ["income_statement", isFr ? "État des résultats" : "Income Statement"],
                      ["balance_sheet", isFr ? "Bilan" : "Balance Sheet"],
                      ["reconciliation", isFr ? "Rapprochement bancaire" : "Bank Reconciliation"],
                    ].map(([key, lbl]) => (
                      <button
                        key={key}
                        type="button"
                        onClick={() => setStatementTab(key as typeof statementTab)}
                        className={`px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                          statementTab === key
                            ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                            : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                        }`}
                      >
                        {lbl}
                      </button>
                    ))}
                  </div>
                </HorizontalScroller>

                {statementTab === "trial_balance" && statements.trial_balance?.accounts && (
                  <HorizontalScroller>
                    <table className="w-max min-w-full text-left text-xs border-collapse">
                      <thead>
                        <tr className="border-b border-slate-200 dark:border-white/10 text-slate-500">
                          <th className="py-2 px-3">{isFr ? "Compte" : "Account"}</th>
                          <th className="py-2 px-3">{isFr ? "Classe" : "Class"}</th>
                          <th className="py-2 px-3">{isFr ? "Intitulé" : "Name"}</th>
                          <th className="py-2 px-3 text-right">{isFr ? "Débit" : "Debit"}</th>
                          <th className="py-2 px-3 text-right">{isFr ? "Crédit" : "Credit"}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 dark:divide-white/[0.05]">
                        {statements.trial_balance.accounts.map((acc) => {
                          const clsLbl =
                            (isFr ? acc.account_class_fr : acc.account_class_en) ||
                            acc.account_type;
                          return (
                          <tr key={acc.account_code}>
                            <td className="py-2 px-3 font-mono font-bold">{acc.account_code}</td>
                            <td className="py-2 px-3">
                              <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-white/[0.06] text-[10px] font-semibold text-slate-600 dark:text-slate-300">
                                {clsLbl}
                              </span>
                            </td>
                            <td className="py-2 px-3">{isFr ? acc.account_name_fr : acc.account_name_en}</td>
                            <td className="py-2 px-3 text-right font-mono">
                              <DisplayAmount amount={acc.debit} currency={currency} locale={locale} align="end" />
                            </td>
                            <td className="py-2 px-3 text-right font-mono">
                              <DisplayAmount amount={acc.credit} currency={currency} locale={locale} align="end" />
                            </td>
                          </tr>
                          );
                        })}
                        <tr className="font-extrabold border-t-2 border-slate-300 dark:border-white/20">
                          <td className="py-2.5 px-3" colSpan={3}>
                            {isFr ? "Total Balance de vérification" : "Total Trial Balance"}{" "}
                            {statements.trial_balance.is_balanced && (
                              <span className="ml-2 px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 text-[10px]">
                                {isFr ? "Équilibrée ✓" : "Balanced ✓"}
                              </span>
                            )}
                          </td>
                          <td className="py-2.5 px-3 text-right font-mono">
                            <DisplayAmount
                              amount={statements.trial_balance.total_debit ?? 0}
                              currency={currency}
                              locale={locale}
                              align="end"
                            />
                          </td>
                          <td className="py-2.5 px-3 text-right font-mono">
                            <DisplayAmount
                              amount={statements.trial_balance.total_credit ?? 0}
                              currency={currency}
                              locale={locale}
                              align="end"
                            />
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </HorizontalScroller>
                )}

                {statementTab === "income_statement" && statements.income_statement && (() => {
                  const rev = Number(statements.income_statement.revenue ?? 0);
                  const cogs = Number(statements.income_statement.cogs ?? 0);
                  const gp = Number(statements.income_statement.gross_profit ?? 0);
                  const opex = Number(statements.income_statement.operating_expenses ?? 0);
                  const net = Number(statements.income_statement.net_income ?? 0);
                  const hasCogs = Math.abs(cogs) > 0.005;
                  const hasOpex = Math.abs(opex) > 0.005;
                  const pnlCards: Array<[string, number]> = [
                    [isFr ? "Produits comptabilisés" : "Posted Revenue", rev],
                  ];
                  if (hasCogs) {
                    pnlCards.push([isFr ? "Coût des ventes (CMV)" : "Cost of Goods Sold", cogs]);
                    pnlCards.push([isFr ? "Marge brute" : "Gross Profit", gp]);
                  }
                  if (hasOpex) {
                    pnlCards.push([isFr ? "Charges d'exploitation" : "Operating Expenses", opex]);
                  }
                  if (hasCogs || hasOpex) {
                    pnlCards.push([isFr ? "Résultat net" : "Net Income", net]);
                  }
                  const salesOnlyPnl = !hasCogs && !hasOpex && Math.abs(rev) > 0.005;
                  return (
                    <div className="space-y-3 text-xs">
                      <div
                        className={`grid gap-3 ${
                          pnlCards.length <= 2
                            ? "grid-cols-1 sm:grid-cols-2"
                            : "grid-cols-1 sm:grid-cols-2 lg:grid-cols-5"
                        }`}
                      >
                        {pnlCards.map(([lbl, val]) => (
                          <div key={String(lbl)} className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] space-y-1">
                            <div className="text-[11px] font-semibold text-slate-500">{lbl}</div>
                            <div className="text-base font-extrabold text-slate-900 dark:text-white font-mono">
                              <DisplayAmount amount={Number(val)} currency={currency} locale={locale} />
                            </div>
                          </div>
                        ))}
                        {salesOnlyPnl && (
                          <div className="p-3.5 rounded-xl bg-amber-50/70 dark:bg-amber-950/20 border border-amber-200/70 dark:border-amber-500/20 flex items-center text-[11px] text-amber-900 dark:text-amber-200">
                            {isFr
                              ? "Aucune charge ni CMV comptabilisé dans cette source. La marge brute et le résultat net apparaîtront automatiquement dès que vous importerez vos dépenses ou factures fournisseurs."
                              : "No expenses or COGS posted in this source. Gross profit and net income will appear automatically once you import expenses or supplier bills."}
                          </div>
                        )}
                      </div>
                      {statements.income_statement.expense_breakdown &&
                        statements.income_statement.expense_breakdown.length > 0 && (
                          <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]/60 border border-slate-200/70 dark:border-white/[0.06] space-y-2">
                            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                              {isFr ? "Détail des charges d'exploitation par poste" : "Operating Expense Breakdown"}
                            </div>
                            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                              {statements.income_statement.expense_breakdown.map((eb) => (
                                <div
                                  key={eb.account_code}
                                  className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-white dark:bg-[#0B132B] border border-slate-200/60 dark:border-white/[0.06]"
                                >
                                  <span className="truncate text-slate-700 dark:text-slate-300">
                                    <span className="font-mono font-bold mr-1.5">{eb.account_code}</span>
                                    {isFr ? eb.account_name_fr : eb.account_name_en}
                                  </span>
                                  <span className="font-mono font-bold text-slate-900 dark:text-white shrink-0">
                                    <DisplayAmount amount={eb.amount} currency={currency} locale={locale} align="end" />
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                    </div>
                  );
                })()}

                {statementTab === "balance_sheet" && statements.balance_sheet && (
                  <div className="space-y-3 text-xs">
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      <div className="p-4 rounded-xl bg-slate-50 dark:bg-[#111D3D] space-y-1">
                        <div className="text-[11px] font-semibold text-slate-500">
                          {isFr ? "Total Actifs confirmés" : "Total Confirmed Assets"}
                        </div>
                        <div className="text-lg font-extrabold font-mono text-slate-900 dark:text-white">
                          <DisplayAmount amount={statements.balance_sheet.assets ?? 0} currency={currency} locale={locale} />
                        </div>
                      </div>
                      <div className="p-4 rounded-xl bg-slate-50 dark:bg-[#111D3D] space-y-1">
                        <div className="text-[11px] font-semibold text-slate-500">
                          {isFr ? "Total Passifs confirmés" : "Total Confirmed Liabilities"}
                        </div>
                        <div className="text-lg font-extrabold font-mono text-slate-900 dark:text-white">
                          <DisplayAmount
                            amount={statements.balance_sheet.liabilities ?? 0}
                            currency={currency}
                            locale={locale}
                          />
                        </div>
                      </div>
                      <div className="p-4 rounded-xl bg-slate-50 dark:bg-[#111D3D] space-y-1">
                        <div className="text-[11px] font-semibold text-slate-500">
                          {isFr ? "Résultats non distribués" : "Retained Earnings"}
                        </div>
                        <div className="text-lg font-extrabold font-mono text-emerald-600 dark:text-emerald-400">
                          <DisplayAmount
                            amount={statements.balance_sheet.retained_earnings ?? 0}
                            currency={currency}
                            locale={locale}
                          />
                        </div>
                      </div>
                    </div>
                    {(statements.balance_sheet.asset_breakdown?.length ||
                      statements.balance_sheet.liability_breakdown?.length) && (
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]/60 space-y-1.5">
                          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                            {isFr ? "Actifs (Détail)" : "Assets Breakdown"}
                          </div>
                          {(statements.balance_sheet.asset_breakdown || []).map((a) => (
                            <div key={a.account_code} className="flex items-center justify-between gap-2">
                              <span className="text-slate-700 dark:text-slate-300">
                                <span className="font-mono font-bold mr-1.5">{a.account_code}</span>
                                {isFr ? a.account_name_fr : a.account_name_en}
                              </span>
                              <span className="font-mono font-bold text-slate-900 dark:text-white">
                                <DisplayAmount amount={a.amount} currency={currency} locale={locale} align="end" />
                              </span>
                            </div>
                          ))}
                        </div>
                        <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]/60 space-y-1.5">
                          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                            {isFr ? "Passifs & Capitaux propres" : "Liabilities & Equity"}
                          </div>
                          {(statements.balance_sheet.liability_breakdown || []).map((l) => (
                            <div key={l.account_code} className="flex items-center justify-between gap-2">
                              <span className="text-slate-700 dark:text-slate-300">
                                <span className="font-mono font-bold mr-1.5">{l.account_code}</span>
                                {isFr ? l.account_name_fr : l.account_name_en}
                              </span>
                              <span className="font-mono font-bold text-slate-900 dark:text-white">
                                <DisplayAmount amount={l.amount} currency={currency} locale={locale} align="end" />
                              </span>
                            </div>
                          ))}
                          <div className="flex items-center justify-between gap-2 pt-1 border-t border-slate-200/70 dark:border-white/10">
                            <span className="text-slate-700 dark:text-slate-300 font-semibold">
                              3000 {isFr ? "Résultats non distribués" : "Retained Earnings"}
                            </span>
                            <span className="font-mono font-bold text-emerald-600 dark:text-emerald-400">
                              <DisplayAmount
                                amount={statements.balance_sheet.retained_earnings ?? 0}
                                currency={currency}
                                locale={locale}
                                align="end"
                              />
                            </span>
                          </div>
                        </div>
                      </div>
                    )}
                    <p className="text-[11px] text-slate-500">
                      {isFr ? statements.balance_sheet.scope_note_fr : statements.balance_sheet.scope_note_en}
                    </p>
                  </div>
                )}

                {statementTab === "reconciliation" && statements.bank_reconciliation && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                    <div className="p-4 rounded-xl bg-emerald-50/50 dark:bg-emerald-950/20 border border-emerald-200/60 dark:border-emerald-800/30">
                      <div className="font-bold text-emerald-800 dark:text-emerald-300">
                        {isFr ? "Écritures rapprochées" : "Reconciled Entries"}
                      </div>
                      <div className="text-xl font-extrabold mt-1">
                        {statements.bank_reconciliation.reconciled_count ?? 0}
                      </div>
                    </div>
                    <div className="p-4 rounded-xl bg-amber-50/50 dark:bg-amber-950/20 border border-amber-200/60 dark:border-amber-800/30">
                      <div className="font-bold text-amber-800 dark:text-amber-300">
                        {isFr ? "Écritures en attente de rapprochement" : "Pending Reconciliation"}
                      </div>
                      <div className="text-xl font-extrabold mt-1">
                        {statements.bank_reconciliation.unreconciled_count ?? 0}
                      </div>
                    </div>
                  </div>
                )}

                {taxesSummary && (
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-slate-100 dark:border-white/[0.06] text-xs">
                    <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                      <div className="text-[11px] font-semibold text-slate-500">
                        {isFr ? "Taxes collectées (2100)" : "Collected Tax Payable (2100)"}
                      </div>
                      <div className="text-base font-extrabold font-mono mt-1">
                        <DisplayAmount
                          amount={Number(taxesSummary.collected_payable ?? 0)}
                          currency={currency}
                          locale={locale}
                        />
                      </div>
                    </div>
                    <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                      <div className="text-[11px] font-semibold text-slate-500">
                        {isFr ? "Crédits sur intrants CTI/RTI (1300)" : "Input Tax Credits (1300)"}
                      </div>
                      <div className="text-base font-extrabold font-mono mt-1">
                        <DisplayAmount
                          amount={Number(taxesSummary.input_credits ?? 0)}
                          currency={currency}
                          locale={locale}
                        />
                      </div>
                    </div>
                    <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                      <div className="text-[11px] font-semibold text-slate-500">
                        {isFr ? "Solde net de taxes documentées" : "Net Documented Tax Balance"}
                      </div>
                      <div className="text-base font-extrabold font-mono text-[#0076FF] dark:text-[#00D4FF] mt-1">
                        {(taxesSummary as { taxes_documented?: boolean })?.taxes_documented === false &&
                        Number(taxesSummary.collected_payable ?? 0) === 0 &&
                        Number(taxesSummary.input_credits ?? 0) === 0 ? (
                          <span className="text-xs font-semibold text-amber-600 dark:text-amber-300">
                            {isFr ? "Taxes non documentées" : "Taxes not documented"}
                          </span>
                        ) : (
                          <DisplayAmount
                            amount={Number(taxesSummary.net_payable ?? 0)}
                            currency={currency}
                            locale={locale}
                          />
                        )}
                      </div>
                    </div>
                  </div>
                )}
              </>
            ) : (
              <div className="p-8 rounded-2xl bg-slate-50/70 dark:bg-[#111D3D]/50 border border-dashed border-slate-200 dark:border-white/10 text-center space-y-3">
                <div className="text-sm font-bold text-slate-900 dark:text-white">
                  {isFr
                    ? "Votre Grand Livre est prêt — aucune écriture validée pour l'instant"
                    : "Your General Ledger is ready — no confirmed entries posted yet"}
                </div>
                <p className="text-xs text-slate-500 dark:text-[#94A3B8] max-w-xl mx-auto">
                  {isFr
                    ? "Approuvez les propositions dans « Ventes et reçus » ou ajoutez une écriture manuelle pour alimenter vos états financiers."
                    : "Approve proposals in 'Sales & Receipts' or add a manual entry to populate your official statements."}
                </p>
                <div className="flex flex-wrap items-center justify-center gap-2">
                  {totalPendingCount > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setMainTab("records");
                        setRecordsView("pending");
                      }}
                      className="px-4 py-2 rounded-xl bg-amber-500 hover:bg-amber-600 text-white text-xs font-bold cursor-pointer"
                    >
                      {isFr ? `Valider (${totalPendingCount})` : `Review (${totalPendingCount})`}
                    </button>
                  )}
                  {canWriteAccounting && (
                    <button
                      type="button"
                      onClick={() => setNewEntryOpen(true)}
                      className="px-4 py-2 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] text-white text-xs font-bold cursor-pointer"
                    >
                      {isFr ? "+ Nouvelle écriture" : "+ New entry"}
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ==================== TAB 4: AUDIT & TRÉSORERIE ==================== */}
      {mainTab === "audit" && (
        <div className="space-y-5">
          {(() => {
            const statementsLoaded = statements !== null;
            const statementsReady = Boolean(statements?.available);
            const tbBalanced = Boolean(statements?.trial_balance?.is_balanced);
            const revVal = Number(statements?.income_statement?.revenue ?? 0);
            const cogsVal = Number(statements?.income_statement?.cogs ?? 0);
            const expVal = Number(statements?.income_statement?.operating_expenses ?? 0);
            const salesOnlySource = Boolean(statementsReady && revVal > 0 && cogsVal === 0 && expVal === 0);
            const expensesOnlySource = Boolean(statementsReady && revVal === 0 && (cogsVal > 0 || expVal > 0));
            const hasBothSides = Boolean(statementsReady && revVal > 0 && (cogsVal > 0 || expVal > 0));
            const recCount = statements?.bank_reconciliation?.reconciled_count ?? 0;
            const unrecCount = statements?.bank_reconciliation?.unreconciled_count ?? 0;
            const taxCol = Number(statements?.taxes_summary?.collected_payable ?? 0);
            const taxIn = Number(statements?.taxes_summary?.input_credits ?? 0);
            const taxNet = Number(statements?.taxes_summary?.net_payable ?? 0);
            return (
              <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                    {isFr ? "Contrôles d'audit comptable (CPA)" : "CPA Accounting Audit Controls"}
                  </h3>
                  <span className="text-[11px] font-semibold text-slate-500 dark:text-[#94A3B8]">
                    {isFr
                      ? `${statements?.confirmed_tx_count ?? 0} écritures confirmées dans le périmètre`
                      : `${statements?.confirmed_tx_count ?? 0} confirmed entries in scope`}
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200/70 dark:border-white/[0.06] space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-900 dark:text-white">
                        {isFr ? "1. Équilibre Débit / Crédit" : "1. Trial Balance Equilibrium"}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                          !statementsLoaded
                            ? "bg-slate-500/15 text-slate-600 dark:text-slate-300"
                            : !statementsReady
                              ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                              : tbBalanced
                                ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                                : "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                        }`}
                      >
                        {!statementsLoaded
                          ? (isFr ? "Indisponible" : "Unavailable")
                          : !statementsReady
                            ? (isFr ? "En attente" : "Pending")
                            : tbBalanced
                              ? (isFr ? "Équilibrée ✓" : "Balanced ✓")
                              : (isFr ? "Écart" : "Out of balance")}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-600 dark:text-[#94A3B8]">
                      {isFr ? "Débit" : "Debit"} : <DisplayAmount amount={statements?.trial_balance?.total_debit ?? 0} currency={currency} locale={locale} /> · {isFr ? "Crédit" : "Credit"} : <DisplayAmount amount={statements?.trial_balance?.total_credit ?? 0} currency={currency} locale={locale} />
                    </div>
                  </div>

                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200/70 dark:border-white/[0.06] space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-900 dark:text-white">
                        {isFr ? "2. Complétude des données" : "2. Accounting Data Completeness"}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                          salesOnlySource || expensesOnlySource
                            ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                            : hasBothSides
                              ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                              : "bg-slate-500/15 text-slate-600 dark:text-slate-300"
                        }`}
                      >
                        {salesOnlySource
                          ? (isFr ? "Ventes seules" : "Sales only")
                          : expensesOnlySource
                            ? (isFr ? "Charges seules" : "Expenses only")
                            : hasBothSides
                              ? (isFr ? "Revenus & charges présents" : "Revenue & expenses posted")
                              : (isFr ? "À valider" : "Pending")}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-600 dark:text-[#94A3B8]">
                      {salesOnlySource
                        ? (isFr
                            ? "Aucune charge, CMV ni facture fournisseur dans cette source. Importez vos dépenses ou un relevé bancaire pour calculer un résultat net comptable réel."
                            : "No expenses, COGS or supplier bills in this source. Import expenses or a bank statement to compute true accounting net income.")
                        : expensesOnlySource
                          ? (isFr
                              ? "Aucune vente ni facture client dans cette source. Importez vos ventes ou factures clients pour calculer un résultat net comptable réel."
                              : "No sales or customer invoices in this source. Import sales or customer invoices to compute true accounting net income.")
                          : hasBothSides
                            ? (isFr
                                ? "Des produits et des postes de charges/CMV figurent dans les écritures confirmées."
                                : "Both revenue and expense/COGS accounts are present in confirmed entries.")
                            : (isFr
                                ? "Aucune écriture confirmée au Grand Livre pour la source sélectionnée."
                                : "No confirmed entries in the selected source scope.")}
                    </p>
                  </div>

                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200/70 dark:border-white/[0.06] space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-900 dark:text-white">
                        {isFr ? "3. Rapprochement & validation" : "3. Reconciliation & Queue"}
                      </span>
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${unrecCount === 0 && totalPendingCount === 0 && statements?.available ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : "bg-amber-500/15 text-amber-700 dark:text-amber-300"}`}>
                        {isFr ? `${recCount} rapprochée(s) · ${unrecCount} à rapprocher` : `${recCount} reconciled · ${unrecCount} pending`}
                      </span>
                    </div>
                    <div className="flex items-center justify-between gap-2 text-[11px] text-slate-600 dark:text-[#94A3B8]">
                      <span>
                        {isFr
                          ? `${totalPendingCount} proposition(s) en attente de validation humaine.`
                          : `${totalPendingCount} proposal(s) awaiting human review.`}
                      </span>
                      {totalPendingCount > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            setMainTab("records");
                            setRecordsView("pending");
                          }}
                          className="text-sky-600 dark:text-sky-400 font-bold hover:underline cursor-pointer shrink-0"
                        >
                          {isFr ? "Valider →" : "Review →"}
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200/70 dark:border-white/[0.06] space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-900 dark:text-white">
                        {isFr ? "4. Contrôle fiscal (TPS/TVQ)" : "4. Tax Ledger Control"}
                      </span>
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${duplicateInvoices.length > 0 ? "bg-amber-500/15 text-amber-700 dark:text-amber-300" : "bg-slate-500/15 text-slate-700 dark:text-slate-300"}`}>
                        {duplicateInvoices.length > 0
                          ? (isFr ? `${duplicateInvoices.length} doublon(s) facture` : `${duplicateInvoices.length} invoice dup(s)`)
                          : (isFr ? "0 doublon facture" : "0 invoice dups")}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-600 dark:text-[#94A3B8]">
                      {isFr ? "Collectées (2100)" : "Collected (2100)"} : <DisplayAmount amount={taxCol} currency={currency} locale={locale} /> · {isFr ? "Intrants (1300)" : "ITC (1300)"} : <DisplayAmount amount={taxIn} currency={currency} locale={locale} /> · {isFr ? "Solde net" : "Net"} : <DisplayAmount amount={taxNet} currency={currency} locale={locale} />
                    </div>
                  </div>
                </div>
              </div>
            );
          })()}

          {(confirmedReceivableInvoices.length > 0 || confirmedPayableInvoices.length > 0) &&
            overview?.ar_aging &&
            overview?.ap_aging && (
              <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-3">
                <h3 className="text-sm font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                  {isFr ? "Balance âgée (Créances AR & Dettes AP)" : "AR & AP Aging Schedule"}
                </h3>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-center text-xs">
                  {[
                    ["0_30", "0–30 j"],
                    ["31_60", "31–60 j"],
                    ["61_90", "61–90 j"],
                    ["90_plus", "90+ j"],
                  ].map(([bucket, lbl]) => (
                    <div key={bucket} className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D] space-y-1">
                      <div className="text-[10px] font-bold text-slate-500">{lbl}</div>
                      <div className="font-mono font-bold text-emerald-600 dark:text-emerald-400">
                        <DisplayAmount amount={overview.ar_aging?.[bucket] ?? 0} currency={currency} locale={locale} />
                      </div>
                      <div className="font-mono text-[11px] text-rose-600 dark:text-rose-400">
                        <DisplayAmount amount={overview.ap_aging?.[bucket] ?? 0} currency={currency} locale={locale} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

          {canReadAccounting && !isPlatformAdmin && (
            <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-3">
              <h3 className="text-sm font-extrabold">{isFr ? "Échéances documentées (30 j)" : "Documented due amounts (30 days)"}</h3>
              {cashDue?.currency && cashDue.expected_incoming_receivables != null && cashDue.expected_outgoing_payables != null ? (
                <div className="grid grid-cols-2 gap-3">
                  <div>{isFr ? "Encaissements attendus" : "Expected receipts"}: <DisplayAmount amount={cashDue.expected_incoming_receivables} currency={cashDue.currency} locale={locale} /></div>
                  <div>{isFr ? "Décaissements attendus" : "Expected payments"}: <DisplayAmount amount={cashDue.expected_outgoing_payables} currency={cashDue.currency} locale={locale} /></div>
                </div>
              ) : <p>{isFr ? "Indisponible" : "Unavailable"}</p>}
              {cashDue?.forecast_status?.startsWith("partial_") && <p className="text-amber-600">{isFr ? "Données partielles à vérifier" : "Partial data: review required"}</p>}
              {["owner", "admin"].includes(userRole) && <Link href="/accounting/journal" className="text-blue-600 dark:text-blue-300 font-semibold inline-flex items-center gap-2">
                {FINANCE_CASH_COPY[locale][0]} <ArrowUpRight size={15} aria-hidden="true" />
              </Link>}
              <p className="text-sm text-slate-600 dark:text-slate-300">{FINANCE_CASH_COPY[locale][1]}</p>
            </div>
          )}

          {anomalies.length > 0 ? (
            <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-amber-300/70 dark:border-amber-600/30 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-xs font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                  <Sparkles size={15} className="text-amber-500" />
                  <span>
                    {isFr
                      ? `Anomalies de dépenses détectées (${anomalies.length})`
                      : `Detected Expense Anomalies (${anomalies.length})`}
                  </span>
                </div>
                <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-500/15 text-amber-700 dark:text-amber-400">
                  {isFr ? "Analyse IA — À vérifier" : "AI Insight — To verify"}
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {anomalies.map((anom) => (
                  <div
                    key={anom.id}
                    className="p-3 rounded-xl bg-amber-50/50 dark:bg-amber-950/20 border border-amber-200/70 dark:border-amber-800/40 text-xs"
                  >
                    <div className="font-bold text-slate-800 dark:text-white flex items-center justify-between">
                      <span>{anom.description}</span>
                      <span className="font-mono text-rose-600 dark:text-rose-400">
                        {anom.amount.toFixed(2)} {currency}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-600 dark:text-[#94A3B8] mt-0.5">{anom.reason}</div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] text-center space-y-1.5 text-xs">
              <CheckCircle2 size={22} className="mx-auto text-emerald-500" />
              <div className="font-bold text-slate-800 dark:text-white">
                {isFr
                  ? "Aucune anomalie ni doublon critique détecté"
                  : "No critical anomalies or duplicates detected"}
              </div>
              <p className="text-slate-500 dark:text-[#94A3B8]">
                {isFr
                  ? "Les indicateurs d'hygiène comptable (doublons, anomalies, écritures non catégorisées) sont surveillés automatiquement."
                  : "Accounting hygiene controls (duplicates, anomalies, uncategorized entries) are monitored automatically."}
              </p>
            </div>
          )}
        </div>
      )}

      {mainTab === "tax" && <TaxIntelligencePanel locale={locale} />}

      {/* Keep SelectedDocumentInvoices & OcrAccountingInbox mounted cleanly in DOM so document_scope=true stays populated, while showing ONLY under Transactions & Factures -> OCR & Pièces (never cluttering Résumé) */}
      <div
        className={
          mainTab === "records" && recordsView === "ocr"
            ? "space-y-4 print:hidden"
            : "hidden"
        }
      >
        <SelectedDocumentInvoices key={`selected:${sourceKey}`} isFr={isFr} />
        <OcrAccountingInbox key={sourceKey} isFr={isFr} onSelect={setSelectedInvoice} />
      </div>

      {/* Category / Department Profitability Detail Drawer */}
      {selectedDeptRow && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={selectedDeptRow.department}
          onClick={() => setSelectedDeptRow(null)}
          className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs flex justify-end"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md h-full bg-white dark:bg-[#0B132B] border-l border-slate-200 dark:border-white/10 p-6 flex flex-col justify-between shadow-2xl"
          >
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-2 pb-3 border-b border-slate-200 dark:border-white/10">
                <div>
                  <span className="text-[10px] font-bold uppercase tracking-wider text-[#0076FF] dark:text-[#00D4FF]">
                    {isFr ? "Analyse détaillée" : "Detailed Breakdown"}
                  </span>
                  <h3 className="text-lg font-extrabold text-slate-900 dark:text-white">
                    {selectedDeptRow.department}
                  </h3>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedDeptRow(null)}
                  className="p-2 rounded-xl hover:bg-slate-100 dark:hover:bg-white/10 cursor-pointer"
                >
                  <X size={16} />
                </button>
              </div>

              <div className="grid grid-cols-2 gap-3 text-xs">
                {selectedDeptRow.sales != null && (
                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                    <div className="text-slate-500">{isFr ? "Ventes / Revenus" : "Sales / Revenue"}</div>
                    <div className="text-base font-extrabold mt-1">
                      <DisplayAmount amount={selectedDeptRow.sales} currency={currency} locale={locale} />
                    </div>
                  </div>
                )}
                {(selectedDeptRow.profit != null || selectedDeptRow.net_amount != null) && (
                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                    <div className="text-slate-500">{isFr ? "Profit / Net" : "Profit / Net"}</div>
                    <div className="text-base font-extrabold text-emerald-600 dark:text-emerald-400 mt-1">
                      <DisplayAmount
                        amount={Number(selectedDeptRow.profit ?? selectedDeptRow.net_amount ?? 0)}
                        currency={currency}
                        locale={locale}
                      />
                    </div>
                  </div>
                )}
                {selectedDeptRow.margin_pct != null && (
                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                    <div className="text-slate-500">{isFr ? "Marge" : "Margin"}</div>
                    <div className="text-base font-extrabold mt-1">{selectedDeptRow.margin_pct} %</div>
                  </div>
                )}
                {selectedDeptRow.expenses != null && (
                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                    <div className="text-slate-500">{isFr ? "Dépenses" : "Expenses"}</div>
                    <div className="text-base font-extrabold text-rose-600 mt-1">
                      <DisplayAmount amount={selectedDeptRow.expenses} currency={currency} locale={locale} />
                    </div>
                  </div>
                )}
              </div>
            </div>

            <div className="flex items-center gap-2 pt-4 border-t border-slate-200 dark:border-white/10">
              <button
                type="button"
                onClick={() => {
                  setSelectedDeptRow(null);
                  setMainTab("records");
                  setRecordsView("transactions");
                }}
                className="flex-1 py-2.5 px-4 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] text-white text-xs font-bold cursor-pointer"
              >
                {isFr ? "Voir les écritures" : "View transactions"}
              </button>
              <button
                type="button"
                onClick={() => void handleExport("pdf")}
                className="py-2.5 px-4 rounded-xl border border-slate-200 dark:border-white/10 text-xs font-bold text-slate-700 dark:text-white cursor-pointer"
              >
                PDF
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Selected Transaction Detail Modal */}
      {selectedTransaction && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={isFr ? "Détail de l'écriture comptable" : "Accounting Entry Details"}
          onClick={() => setSelectedTransaction(null)}
          className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-lg rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200 dark:border-white/10 shadow-2xl p-6 space-y-4 text-xs"
          >
            <div className="flex items-center justify-between pb-2 border-b border-slate-100 dark:border-white/10">
              <div>
                <h2 className="text-base font-extrabold text-slate-900 dark:text-white">
                  {isFr ? "Détail de l'écriture comptable" : "Accounting Entry Details"}
                </h2>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                  {selectedTransaction.transaction_date ? selectedTransaction.transaction_date.slice(0, 10) : "—"} · {selectedTransaction.category}
                </p>
              </div>
              <button
                type="button"
                aria-label={isFr ? "Fermer" : "Close"}
                onClick={() => setSelectedTransaction(null)}
                className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-white/10 cursor-pointer"
              >
                <X size={16} />
              </button>
            </div>

            <div className="space-y-3">
              <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] space-y-1">
                <div className="text-[11px] font-semibold text-slate-500">
                  {isFr ? "Description complète" : "Full description"}
                </div>
                <div className="text-sm font-bold text-slate-900 dark:text-white break-words">
                  {selectedTransaction.description}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                  <div className="text-[11px] text-slate-500">{isFr ? "Montant" : "Amount"}</div>
                  <div className={`text-base font-extrabold font-mono mt-1 ${selectedTransaction.transaction_type === "revenue" ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600"}`}>
                    <DisplayAmount
                      amount={(selectedTransaction.transaction_type === "revenue" ? 1 : -1) * Number(selectedTransaction.amount || 0)}
                      currency={selectedTransaction.currency || currency}
                      locale={locale}
                    />
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                  <div className="text-[11px] text-slate-500">{isFr ? "Taxes documentées" : "Documented tax"}</div>
                  <div className="text-base font-extrabold font-mono text-slate-900 dark:text-white mt-1">
                    <DisplayAmount
                      amount={Number(selectedTransaction.tax_amount || 0)}
                      currency={selectedTransaction.currency || currency}
                      locale={locale}
                    />
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                  <div className="text-[11px] text-slate-500">{isFr ? "Type / Catégorie" : "Type / Category"}</div>
                  <div className="font-bold text-slate-800 dark:text-slate-100 mt-0.5 capitalize">
                    {selectedTransaction.transaction_type === "revenue" ? (isFr ? "Revenu" : "Revenue") : (isFr ? "Dépense" : "Expense")} · {selectedTransaction.category}
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D]">
                  <div className="text-[11px] text-slate-500">{isFr ? "Origine & Statut" : "Source & Status"}</div>
                  <div className="font-bold text-slate-800 dark:text-slate-100 mt-0.5">
                    {selectedTransaction.source_module || "manual"} · {selectedTransaction.accounting_status || selectedTransaction.status}
                  </div>
                </div>
              </div>

              {selectedTransaction.reference_id && (
                <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D] flex items-center justify-between">
                  <span className="text-slate-500">{isFr ? "Facture / Référence" : "Invoice / Ref."}</span>
                  <span className="font-mono font-bold text-slate-900 dark:text-white">{selectedTransaction.reference_id}</span>
                </div>
              )}

              {selectedTransaction.classification_rationale && (
                <div className="p-3 rounded-xl bg-blue-50/70 dark:bg-blue-950/20 border border-blue-200/60 dark:border-blue-500/20 text-slate-700 dark:text-slate-200">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-blue-700 dark:text-blue-300 mb-1">
                    {isFr ? "Justification comptable (IA / Audit)" : "Accounting rationale"}
                  </div>
                  <p>{selectedTransaction.classification_rationale}</p>
                </div>
              )}
            </div>

            <div className="flex justify-end pt-2 border-t border-slate-100 dark:border-white/10">
              <button
                type="button"
                onClick={() => setSelectedTransaction(null)}
                className="px-4 py-2 rounded-xl bg-slate-100 dark:bg-[#111D3D] hover:bg-slate-200 dark:hover:bg-white/10 text-xs font-bold text-slate-800 dark:text-white cursor-pointer"
              >
                {isFr ? "Fermer" : "Close"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* + Nouvelle écriture Modal */}
      {newEntryOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={isFr ? "Nouvelle écriture comptable" : "New Accounting Entry"}
          onClick={() => setNewEntryOpen(false)}
          className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <form
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleCreateTransaction}
            className="w-full max-w-lg rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200 dark:border-white/10 shadow-2xl p-6 space-y-4"
          >
            <div className="flex items-start justify-between gap-3 pb-2 border-b border-slate-100 dark:border-white/10">
              <div>
                <h2 className="text-base font-extrabold text-slate-900 dark:text-white">
                  {isFr ? "Nouvelle écriture comptable" : "New Accounting Entry"}
                </h2>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                  {isFr
                    ? "Saisie manuelle d'un revenu ou d'une dépense hors fichier importé (ex. loyer, reçu papier, paiement direct au Grand Livre)."
                    : "Manually record a revenue or expense outside an imported file (e.g., rent, paper receipt, direct ledger entry)."}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setNewEntryOpen(false)}
                className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-white/10 cursor-pointer shrink-0"
              >
                <X size={16} />
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <label className="space-y-1">
                <span className="font-semibold text-slate-600 dark:text-slate-300">
                  {isFr ? "Date" : "Date"}
                </span>
                <input
                  type="date"
                  required
                  value={entryForm.transaction_date}
                  onChange={(e) => setEntryForm((f) => ({ ...f, transaction_date: e.target.value }))}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] text-slate-900 dark:text-white"
                />
              </label>

              <label className="space-y-1">
                <span className="font-semibold text-slate-600 dark:text-slate-300">
                  {isFr ? "Type" : "Type"}
                </span>
                <select
                  value={entryForm.transaction_type}
                  onChange={(e) =>
                    setEntryForm((f) => ({
                      ...f,
                      transaction_type: e.target.value as "revenue" | "expense",
                      category: e.target.value === "revenue" ? "sales" : "cogs",
                    }))
                  }
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] text-slate-900 dark:text-white"
                >
                  <option value="revenue">{isFr ? "Revenu / Produit" : "Revenue / Income"}</option>
                  <option value="expense">{isFr ? "Dépense / Charge" : "Expense / Cost"}</option>
                </select>
              </label>

              <label className="space-y-1">
                <span className="font-semibold text-slate-600 dark:text-slate-300">
                  {isFr ? "Catégorie" : "Category"}
                </span>
                <select
                  value={entryForm.category}
                  onChange={(e) => setEntryForm((f) => ({ ...f, category: e.target.value }))}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] text-slate-900 dark:text-white"
                >
                  <option value="sales">{isFr ? "Ventes" : "Sales"}</option>
                  <option value="cogs">{isFr ? "Coût des ventes (CMV)" : "COGS"}</option>
                  <option value="marketing">Marketing</option>
                  <option value="software">{isFr ? "Logiciels / SaaS" : "Software"}</option>
                  <option value="utilities">{isFr ? "Services & Énergie" : "Utilities"}</option>
                  <option value="tax">{isFr ? "Taxes" : "Taxes"}</option>
                  <option value="other">{isFr ? "Autre" : "Other"}</option>
                </select>
              </label>

              <label className="space-y-1">
                <span className="font-semibold text-slate-600 dark:text-slate-300">
                  {isFr ? "Montant TTC" : "Total Amount"} ({entryForm.currency})
                </span>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  placeholder="0.00"
                  value={entryForm.amount}
                  onChange={(e) => setEntryForm((f) => ({ ...f, amount: e.target.value }))}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] text-slate-900 dark:text-white"
                />
              </label>

              <label className="space-y-1">
                <span className="font-semibold text-slate-600 dark:text-slate-300">
                  {isFr ? "Taxes incluses (TPS/TVQ/TVA)" : "Included Tax"}
                </span>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={entryForm.tax_amount}
                  onChange={(e) => setEntryForm((f) => ({ ...f, tax_amount: e.target.value }))}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] text-slate-900 dark:text-white"
                />
              </label>

              <label className="space-y-1">
                <span className="font-semibold text-slate-600 dark:text-slate-300">
                  {isFr ? "Référence / N° pièce" : "Reference / Doc #"}
                </span>
                <input
                  type="text"
                  placeholder="FAC-2026-001"
                  value={entryForm.reference_id}
                  onChange={(e) => setEntryForm((f) => ({ ...f, reference_id: e.target.value }))}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] text-slate-900 dark:text-white"
                />
              </label>
            </div>

            <label className="block space-y-1 text-xs">
              <span className="font-semibold text-slate-600 dark:text-slate-300">
                {isFr ? "Description" : "Description"}
              </span>
              <input
                type="text"
                required
                placeholder={isFr ? "Ex. : Facture transport client ABC" : "e.g., Client freight invoice"}
                value={entryForm.description}
                onChange={(e) => setEntryForm((f) => ({ ...f, description: e.target.value }))}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] text-slate-900 dark:text-white"
              />
            </label>

            <label className="inline-flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={entryForm.is_confirmed}
                onChange={(e) => setEntryForm((f) => ({ ...f, is_confirmed: e.target.checked }))}
                className="rounded border-slate-300"
              />
              <span>
                {isFr
                  ? "Comptabiliser immédiatement au Grand Livre (sinon placer dans « À valider »)"
                  : "Post immediately to General Ledger (otherwise queue in 'To Validate')"}
              </span>
            </label>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100 dark:border-white/10">
              <button
                type="button"
                onClick={() => setNewEntryOpen(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 dark:border-white/10 text-xs font-semibold text-slate-600 dark:text-slate-300 cursor-pointer"
              >
                {isFr ? "Annuler" : "Cancel"}
              </button>
              <button
                type="submit"
                disabled={submittingEntry}
                className="px-4 py-2 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
              >
                {submittingEntry
                  ? isFr
                    ? "Enregistrement…"
                    : "Saving…"
                  : isFr
                    ? "Enregistrer l'écriture"
                    : "Save Entry"}
              </button>
            </div>
          </form>
        </div>
      )}

      <KpiLibraryDrawer
        open={kpiDrawerOpen}
        onClose={() => setKpiDrawerOpen(false)}
        moduleName="accounting"
        locale={locale}
        library={overview?.kpi_library ?? []}
        currentPreset={overview?.preferences?.preset}
        presets={overview?.presets_available ?? []}
        canSaveOrgDefault={canWriteAccounting}
        onSaved={loadData}
      />

      {/* Clickable Invoice Detail Drawer */}
      <InvoiceDetailDrawer
        invoice={selectedInvoice}
        onClose={() => setSelectedInvoice(null)}
        linkedTransactions={linkedTransactionsForSelectedInvoice}
        locale={locale}
        isFr={isFr}
        canReadAccounting={canReadAccounting}
        canWriteAccounting={canWriteAccounting}
        onSelectTransaction={(txId) => {
          setHighlightedTxId(txId);
          setSelectedInvoice(null);
          setMainTab("records");
          setRecordsView("transactions");
        }}
        onInvoiceUpdated={handleInvoiceUpdate}
      />
    </div>
  );
}

