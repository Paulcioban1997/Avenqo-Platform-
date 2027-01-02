"use client";
import { COMMERCIAL_MODULE_KEYS } from "@/lib/i18n/commercial-module-names";

import React, { useState, useEffect, useCallback, useRef } from "react";
import {
  CreditCard,
  ExternalLink,
  Sparkles,
  RefreshCw,
  Download,
  FileText,
  FileSpreadsheet,
  CheckCircle2,
  AlertCircle,
  Zap,
  Building2,
  Calendar,
  Layers,
  ChevronLeft,
  ChevronRight,
  ShieldCheck,
  Lock,
  Check,
  X,
  Send,
  HelpCircle,
  ArrowRight,
  Shield,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useSession } from "@/lib/session-context";
import { getAuthHeaders } from "@/lib/api-headers";
import { creditBalanceViewModel } from "@/lib/credit-balance";
import { useLocale } from "@/lib/i18n/locale-context";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";
import { localizeModuleCategory, localizeModuleName } from "@/lib/i18n/status-labels";
import { formatTrialCountdown } from "@/lib/billing/trial-countdown";
import { formatStripeInvoiceAmount } from "@/lib/billing/stripe-invoice-money";
import { TrialLifecycleTimestampCard, type TrialLifecycleState } from "./trial-lifecycle-modals";
import { TrialDecisionBanner } from "./trial-decision-banner";

interface ModuleEntitlementItem {
  key: string;
  display_name: string;
  description: string;
  active: boolean;
  category: string;
}

interface EntitlementsInfo {
  plan_code: string;
  active_modules: string[];
  module_limit: number | null;
  remaining_module_slots: number | null;
  modules: ModuleEntitlementItem[];
}

interface PaymentMethodSummary {
  brand: string;
  last4: string;
  exp_month: number;
  exp_year: number;
}

interface SubscriptionInfo {
  plan_code: string;
  status: string;
  current_period_end?: string | null;
  cancel_at_period_end?: boolean;
  plan_name?: string;
  monthly_price_usd?: number;
  monthly_price?: number | null;
  billing_frequency?: string;
  billing_amount?: number | null;
  billing_amount_verified?: boolean;
  requires_sales_contact?: boolean;
  currency?: string;
  stripe_subscription_linked?: boolean;
  entitlement_status?: string | null;
  stripe_payment_status?: string | null;
  company_name?: string;
  payment_method?: PaymentMethodSummary | null;
}

interface AICreditBalance {
  billing_period?: string;
  monthly_allocation?: number;
  monthly_included?: number;
  monthly_remaining?: number;
  monthly_used?: number;
  purchased_total_available?: number;
  purchased_remaining?: number;
  total_available?: number;
  total_remaining?: number;
  reserved_credits?: number;
  available_credits?: number;
  consumed_percent?: number | null;
  remaining_percent?: number | null;
  billing_period_end?: string;
  alert_level?: number | null;
}

interface CreditPack {
  enabled?: boolean;
  code: string;
  name?: string;
  credits: number;
  price_cents?: number;
  price_usd?: number;
  price_cad?: number;
  currency?: string;
}

interface AICreditBreakdownItem {
  module: string;
  credits_used: number;
  percentage: number;
}

interface AICreditHistoryItem {
  id: string;
  date: string;
  module: string;
  operation: string;
  credits_used: number;
  user: string;
}

interface InvoiceItem {
  id: string;
  number?: string | null;
  plan_code?: string;
  status: string;
  currency: string;
  total: number;
  subtotal?: number;
  tax_total?: number;
  amount_paid?: number;
  issued_at?: string;
  period_start?: string;
  period_end?: string;
  invoice_pdf?: string | null;
  hosted_invoice_url?: string | null;
  stripe_confirmed?: boolean | null;
}

export function BillingView() {
  const { locale } = useLocale();
  const { identity, creditBalance } = useSession();
  const requestVersion = useRef(0);
  const t = getAppTranslations(locale);
  const companyTranslations = getApplicationCatalog(locale).company;
  const billingTranslations = getApplicationCatalog(locale).phase4e;
  const invoiceTranslations = billingTranslations.billing;

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  const [subscription, setSubscription] = useState<SubscriptionInfo>({
    plan_code: "",
    status: "unknown",
    plan_name: "",
    billing_frequency: "monthly",
    currency: "CAD",
    stripe_subscription_linked: false,
  });

  const [loadedCredits, setCredits] = useState<AICreditBalance>({});
  const credits: AICreditBalance = creditBalance ?? loadedCredits;

  const [breakdownPeriod, setBreakdownPeriod] = useState<string>("billing_period");
  const [breakdownItems, setBreakdownItems] = useState<AICreditBreakdownItem[]>([]);
  const [totalBreakdownUsed, setTotalBreakdownUsed] = useState<number>(0);

  const [historyItems, setHistoryItems] = useState<AICreditHistoryItem[]>([]);
  const [historyTotal, setHistoryTotal] = useState<number>(0);
  const [historyPage, setHistoryPage] = useState<number>(0);
  const historyPageSize = 5;

  const [creditPacks, setCreditPacks] = useState<CreditPack[]>([]);
  const [loadError, setLoadError] = useState(false);

  const [invoices, setInvoices] = useState<InvoiceItem[]>([]);
  const [testDocuments, setTestDocuments] = useState<Pick<InvoiceItem, "id" | "number" | "currency" | "total" | "issued_at">[]>([]);
  const [invoiceEnvironment, setInvoiceEnvironment] = useState<"test" | "live" | null>(null);
  const [entitlements, setEntitlements] = useState<EntitlementsInfo | null>(null);
  const [userRole, setUserRole] = useState<string>("");
  const [userEmail, setUserEmail] = useState<string>("");
  const [isUpgradeModalOpen, setIsUpgradeModalOpen] = useState<boolean>(false);
  const [isEnterpriseModalOpen, setIsEnterpriseModalOpen] = useState<boolean>(false);
  const [submittingQuote, setSubmittingQuote] = useState<boolean>(false);
  const [trialLifecycle, setTrialLifecycle] = useState<TrialLifecycleState | null>(null);
  const [quoteSuccessMsg, setQuoteSuccessMsg] = useState<string | null>(null);
  const [enterpriseForm, setEnterpriseForm] = useState({
    requested_modules: ["retail", "crm", "accounting", "marketing"],
    estimated_users: 15,
    monthly_volume: "50k à 100k transactions",
    required_integrations: ["Shopify Plus", "ERP / Custom API"],
    notes: "",
  });

  const canManageBilling = ["OWNER"].includes(userRole?.toUpperCase());

  const loadData = useCallback(async () => {
    const version = requestVersion.current;
    setLoading(true);
    setLoadError(false);
    setActionError(null);
    try {
      const headers = getAuthHeaders();
      const [subRes, credRes, packRes, invRes, entRes, userRes, tlRes] = await Promise.all([
        apiFetch("/api/v1/billing/subscription", { headers }).catch(() => null),
        apiFetch("/api/v1/billing/ai-credits", { headers }).catch(() => null),
        apiFetch("/api/v1/billing/credit-packs", { headers }).catch(() => null),
        apiFetch("/api/v1/billing/invoices/history?offset=0&limit=50", { headers }).catch(() => null),
        apiFetch("/api/v1/modules/entitlements", { headers }).catch(() => null),
        apiFetch("/api/v1/auth/me", { headers }).catch(() => null),
        apiFetch("/api/v1/billing/trial-lifecycle", { headers }).catch(() => null),
      ]);
      if (tlRes && tlRes.ok) {
        setTrialLifecycle((await tlRes.json()) as TrialLifecycleState);
      }
      if (version !== requestVersion.current) return;

      if (!credRes?.ok || !userRes?.ok) throw new Error("unavailable");
      if (!subRes?.ok || !packRes?.ok || !invRes?.ok || !entRes?.ok) setActionError(companyTranslations.billingUnavailable);
      if (subRes && subRes.ok) {
        const subData = await subRes.json();
        setSubscription(subData);
      }
      if (credRes && credRes.ok) {
        const credData = await credRes.json();
        setCredits(credData);
      }
      if (packRes && packRes.ok) {
        const packData = await packRes.json();
        if (Array.isArray(packData)) {
          setCreditPacks(packData);
        }
      }
      if (invRes && invRes.ok) {
        const invData = await invRes.json();
        if (invData.synchronization_status === "unavailable") setActionError(companyTranslations.billingUnavailable);
        if (invData && Array.isArray(invData.items)) {
          setInvoices(invData.items);
          setTestDocuments(Array.isArray(invData.test_documents) ? invData.test_documents : []);
          setInvoiceEnvironment(invData.environment === "test" ? "test" : "live");
        }
      }
      if (entRes && entRes.ok) {
        const entData = await entRes.json();
        setEntitlements(entData);
      }
      if (userRes && userRes.ok) {
        const userData = await userRes.json();
        if (userData.user?.role) {
          setUserRole(userData.user.role);
        }
        if (userData.user?.email) {
          setUserEmail(userData.user.email);
        }
      }
    } catch {
      if (version !== requestVersion.current) return;
      setLoadError(true);
      setCreditPacks([]);
      setUserRole("");
    } finally {
      if (version === requestVersion.current) setLoading(false);
    }
  }, [companyTranslations.billingUnavailable]);

  const loadBreakdown = useCallback(async (period: string) => {
    try {
      const headers = getAuthHeaders();
      const res = await apiFetch(`/api/v1/billing/ai-credits/breakdown?period=${encodeURIComponent(period)}`, { headers });
      if (res.ok) {
        const data = await res.json();
        setBreakdownItems(data.items || []);
        setTotalBreakdownUsed(data.total_used || 0);
      }
    } catch { setActionError(companyTranslations.billingUnavailable); }
  }, [companyTranslations.billingUnavailable]);

  const loadHistory = useCallback(async (page: number, period: string) => {
    try {
      const headers = getAuthHeaders();
      const offset = page * historyPageSize;
      const res = await apiFetch(
        `/api/v1/billing/ai-credits/history?offset=${offset}&limit=${historyPageSize}&period=${encodeURIComponent(period)}`,
        { headers }
      );
      if (res.ok) {
        const data = await res.json();
        setHistoryItems(data.items || []);
        setHistoryTotal(data.total || 0);
      }
    } catch { setActionError(companyTranslations.billingUnavailable); }
  }, [historyPageSize, companyTranslations.billingUnavailable]);

  useEffect(() => {
    requestVersion.current++;
    const version = requestVersion.current;
    queueMicrotask(() => {
      if (version !== requestVersion.current) return;
      setCredits({}); setInvoices([]); setTestDocuments([]); setInvoiceEnvironment(null); setEntitlements(null);
      void loadData();
    });
    return () => { requestVersion.current++; };
  }, [loadData, identity?.company.id]);

  useEffect(() => {
    if (
      !subscription.stripe_subscription_linked
      || subscription.stripe_payment_status !== "trialing"
      || !subscription.current_period_end
    ) return;

    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [
    subscription.current_period_end,
    subscription.stripe_payment_status,
    subscription.stripe_subscription_linked,
  ]);

  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    const refresh = async () => {
      if (pending || document.visibilityState === "hidden") return;
      pending = true;
      try {
        const [response, subscriptionResponse] = await Promise.all([
          apiFetch("/api/v1/billing/invoices/history?offset=0&limit=50", { signal: controller.signal }),
          apiFetch("/api/v1/billing/subscription", { signal: controller.signal }),
        ]);
        const [payload, subscriptionPayload] = await Promise.all([response.json(), subscriptionResponse.json()]);
        if (!controller.signal.aborted) {
          setInvoices(payload.items); setSubscription(subscriptionPayload);
          setTestDocuments(Array.isArray(payload.test_documents) ? payload.test_documents : []);
          setInvoiceEnvironment(payload.environment === "test" ? "test" : "live");
          if (payload.synchronization_status === "unavailable") setActionError(companyTranslations.billingUnavailable);
        }
      } catch {
        if (!controller.signal.aborted) setActionError(companyTranslations.billingUnavailable);
      } finally { pending = false; }
    };
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    const timer = window.setInterval(refresh, 30_000);
    return () => { controller.abort(); window.clearInterval(timer); window.removeEventListener("focus", refresh); document.removeEventListener("visibilitychange", refresh); };
  }, [identity?.company.id, companyTranslations.billingUnavailable]);

  useEffect(() => {
    queueMicrotask(() => { void loadBreakdown(breakdownPeriod); });
  }, [loadBreakdown, breakdownPeriod, creditBalance]);

  useEffect(() => {
    queueMicrotask(() => { void loadHistory(historyPage, breakdownPeriod); });
  }, [loadHistory, historyPage, breakdownPeriod, creditBalance]);

  const handleRefreshBalance = async () => {
    setRefreshing(true);
    try {
      const headers = getAuthHeaders();
      const [res, bdRes] = await Promise.all([
        apiFetch("/api/v1/billing/ai-credits", { headers }),
        fetch(`/api/v1/billing/ai-credits/breakdown?period=${breakdownPeriod}`, { headers }),
      ]);
      if (res.ok) {
        const data = await res.json();
        setCredits(data);
      }
      if (bdRes.ok) {
        const bdData = await bdRes.json();
        setBreakdownItems(bdData.items || []);
        setTotalBreakdownUsed(bdData.total_used || 0);
      }
      loadHistory(0, breakdownPeriod);
      setHistoryPage(0);
    } finally {
      setRefreshing(false);
    }
  };

  const handleOpenStripePortal = async () => {
    setActionError(null);
    try {
      const res = await apiFetch("/api/v1/billing/portal", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
      });
      if (res.ok) {
        const data = await res.json();
        if (data.url) {
          window.location.assign(data.url);
          return;
        }
      }
      let errorMsg = companyTranslations.billingUnavailable;
      try {
        const err = await res.json();
        if (typeof err.detail === "string") errorMsg = err.detail;
        else if (err.error?.message) errorMsg = err.error.message;
      } catch {}
      setActionError(errorMsg);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : companyTranslations.billingUnavailable);
    }
  };

  const handleManageSubscription = () => {
    if (!canManageBilling) {
      setActionError(companyTranslations.billingUnavailable);
      return;
    }
    // Real Stripe subscription → Customer Portal; otherwise sandbox Checkout via /portal.
    void handleOpenStripePortal();
  };

  const handleSubscribeToBase = async () => {
    setActionError(null);
    try {
      const res = await apiFetch("/api/v1/billing/checkout", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify({ plan_code: "base" }),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.url) {
          window.location.assign(data.url);
          return;
        }
      }
      let errorMsg = companyTranslations.billingUnavailable;
      try {
        const err = await res.json();
        if (typeof err.detail === "string") errorMsg = err.detail;
        else if (err.error?.message) errorMsg = err.error.message;
      } catch {}
      setActionError(errorMsg);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : companyTranslations.billingUnavailable);
    }
  };

  const handleConfirmUpgradeToProfessional = async () => {
    setActionError(null);
    try {
      const res = await apiFetch("/api/v1/billing/checkout", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify({ plan_code: "professional" }),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.url) {
          window.location.assign(data.url);
          return;
        }
      }
      let errorMsg = companyTranslations.billingUnavailable;
      try {
        const err = await res.json();
        if (typeof err.detail === "string") errorMsg = err.detail;
        else if (err.error?.message) errorMsg = err.error.message;
      } catch {}
      setActionError(errorMsg);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : companyTranslations.billingUnavailable);
    }
  };

  const handleSubmitEnterpriseQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmittingQuote(true);
    setActionError(null);
    try {
      const res = await apiFetch("/api/v1/billing/enterprise-quote", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify({
          requested_modules: enterpriseForm.requested_modules,
          estimated_users: enterpriseForm.estimated_users,
          monthly_volume: enterpriseForm.monthly_volume,
          required_integrations: enterpriseForm.required_integrations,
          contact_email: userEmail,
          notes: enterpriseForm.notes,
        }),
      });
      if (res.ok) {
        const data = await res.json();
        setQuoteSuccessMsg(`Demande ${data.reference_id} enregistrée. Notre équipe Enterprise vous contactera sous 24h.`);
        setTimeout(() => {
          setIsEnterpriseModalOpen(false);
          setQuoteSuccessMsg(null);
        }, 4000);
      } else {
        const err = await res.json().catch(() => ({ detail: companyTranslations.billingUnavailable }));
        setActionError(err.detail || companyTranslations.billingUnavailable);
      }
    } catch {
      setActionError(companyTranslations.billingUnavailable);
    } finally {
      setSubmittingQuote(false);
    }
  };

  const handleBuyCredits = async (packCode: string) => {
    setActionError(null);
    try {
      const res = await apiFetch("/api/v1/billing/credit-packs/checkout", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify({ pack_code: packCode }),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.url) {
          window.location.assign(data.url);
          return;
        }
      }
      let errorMsg = companyTranslations.billingUnavailable;
      try {
        const err = await res.json();
        if (typeof err.detail === "string") errorMsg = err.detail;
        else if (err.error?.message) errorMsg = err.error.message;
      } catch {}
      setActionError(errorMsg);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : companyTranslations.billingUnavailable);
    }
  };

  const handleDownloadInvoice = async (invoice: Pick<InvoiceItem, "id" | "number">, format: "pdf" | "csv" | "xlsx", testDocument = false) => {
    setDownloadingId(`${invoice.id}-${format}`);
    setActionError(null);
    try {
      const endpoint =
        testDocument
          ? `/api/v1/billing/test-invoice-documents/${invoice.id}/pdf`
          : format === "pdf"
          ? `/api/v1/billing/invoices/${invoice.id}/avenqo-pdf`
          : `/api/v1/billing/invoices/${invoice.id}/export/${format}`;

      const res = await apiFetch(endpoint, {
        headers: getAuthHeaders(),
      });

      if (!res.ok) {
        throw new Error(companyTranslations.billingUnavailable);
      }

      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const num = invoice.number || invoice.id.slice(0, 8);
      a.download = format === "pdf" && !testDocument
        ? `copie-avenqo-${num}.pdf`
        : `facture-avenqo-${testDocument ? "TEST-" : ""}${num}.${format}`;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);

      setActionSuccess(companyTranslations.billingInvoicesTitle);
      setTimeout(() => setActionSuccess(null), 4000);
    } catch {
      setActionError(companyTranslations.billingUnavailable);
    } finally {
      setDownloadingId(null);
    }
  };

  const creditView = creditBalanceViewModel(credits);
  const monthlyAlloc = credits.monthly_included ?? credits.monthly_allocation ?? creditView.monthlyAllocation ?? null;
  const monthlyUsed = credits.monthly_used ?? creditView.used ?? null;
  const monthlyRem = credits.monthly_remaining ?? (monthlyAlloc !== null && monthlyUsed !== null ? Math.max(0, monthlyAlloc - monthlyUsed) : null);
  const purchasedRem = credits.purchased_remaining ?? credits.purchased_total_available ?? creditView.purchasedRemaining ?? 0;
  const reservedCredits = credits.reserved_credits ?? 0;
  const totalAvail = credits.available_credits ?? credits.total_available ?? creditView.remaining;
  const rawConsumed = credits.consumed_percent ?? (monthlyAlloc && monthlyUsed !== null ? (monthlyUsed / monthlyAlloc) * 100 : null);
  const consumedPercent = rawConsumed === null
    ? null
    : monthlyUsed !== null && monthlyAlloc && monthlyUsed > 0 && monthlyUsed < monthlyAlloc
      ? Math.max(Math.round(rawConsumed * 100) / 100, 0.01)
      : Math.round(rawConsumed * 100) / 100;
  const rawRemaining = credits.remaining_percent ?? null;
  const remainingPercent = rawRemaining === null
    ? null
    : totalAvail !== null && monthlyAlloc && totalAvail > 0 && monthlyUsed !== null && monthlyUsed > 0 && totalAvail < monthlyAlloc + (credits.purchased_remaining ?? 0)
      ? Math.min(Math.round(rawRemaining * 100) / 100, 99.99)
      : Math.round(rawRemaining * 100) / 100;
  const formatPct = (val: number) => val.toLocaleString(locale, { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  const creditUnitLabel = (count: number) => {
    if (locale.startsWith("fr")) return Math.abs(count) === 1 ? "crédit" : "crédits";
    if (locale.startsWith("en")) return Math.abs(count) === 1 ? "credit" : "credits";
    return billingTranslations.creditsUnit;
  };
  const progressPercent = remainingPercent === null ? 0 : Math.min(100, Math.max(0, remainingPercent));

  const totalHistoryPages = Math.ceil(historyTotal / historyPageSize) || 1;

  const stripeLinked = Boolean(subscription.stripe_subscription_linked);
  const paymentStatus = subscription.stripe_payment_status || (stripeLinked ? subscription.status : "unlinked");
  const trialCountdown = paymentStatus === "trialing"
    ? formatTrialCountdown(subscription.current_period_end, now, locale)
    : null;
  const formatStripeDate = (value?: string | null) => {
    if (!value) return null;
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return null;
    // Stripe billing periods are UTC instants; render the UTC calendar day to match Stripe.
    return parsed.toLocaleDateString(locale, {
      timeZone: "UTC",
      year: "numeric",
      month: "long",
      day: "numeric",
    });
  };
  const statusLabel = !stripeLinked
    ? (locale.startsWith("fr") ? "Plan local — Stripe non lié" : "Local plan — Stripe unlinked")
    : paymentStatus === "active"
      ? (locale.startsWith("fr") ? "Actif (Stripe)" : "Active (Stripe)")
      : paymentStatus === "trialing"
      ? invoiceTranslations.statusTrialing
      : paymentStatus === "past_due"
      ? "Paiement en retard"
      : paymentStatus === "canceled"
      ? "Annulé"
      : paymentStatus === "canceling_at_period_end"
      ? "Annulation en fin de période"
      : paymentStatus === "inactive"
      ? "Inactif"
      : "—";

  const statusColor =
    stripeLinked && paymentStatus === "active"
      ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400"
      : stripeLinked && paymentStatus === "trialing"
      ? "bg-blue-50 text-blue-700 dark:bg-blue-950/40 dark:text-blue-400"
      : paymentStatus === "past_due"
      ? "bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-400"
      : "bg-amber-50 text-amber-800 dark:bg-amber-950/40 dark:text-amber-300";

  if (loadError) return <div role="alert" className="mx-auto max-w-6xl rounded-2xl border border-rose-400 p-6">
    <p>{companyTranslations.billingUnavailable}</p>
    <button onClick={() => void loadData()} className="mt-3 underline">{t.common.retry}</button>
  </div>;

  return (
    <div className="space-y-6 max-w-6xl mx-auto pb-12">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-200/80 dark:border-white/[0.08]">
        <div>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900 dark:text-[#F4F7FB]">
            {companyTranslations.billingTitle}
          </h1>
          <p className="mt-1 text-xs text-slate-500 dark:text-[#94A3B8]">
            {companyTranslations.settingsManageSubscription}
          </p>
        </div>

        <button
          onClick={handleOpenStripePortal}
          className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] text-white text-xs font-semibold shadow-xs transition-colors self-start sm:self-auto cursor-pointer"
        >
          <ExternalLink size={15} />
          <span>{companyTranslations.billingPortalButton}</span>
        </button>
      </div>

      {/* Notifications */}
      {!stripeLinked && (
        <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200 dark:border-white/[0.08] flex items-center gap-2.5 text-xs text-slate-700 dark:text-slate-300">
          <AlertCircle size={16} className="shrink-0 text-[#0076FF]" />
          <span>
            {locale.startsWith("fr")
              ? "Le plan et les modules locaux restent actifs. Aucun abonnement Stripe test n’est lié : utilisez Gérer l’abonnement pour ouvrir Checkout (après acceptation SaaS) ou le portail client s’il existe déjà."
              : "Local plan and modules stay active. No Stripe test subscription is linked: use Manage subscription to open Checkout (after SaaS acceptance) or the customer portal if one already exists."}
          </span>
        </div>
      )}
      {actionError && (
        <div className="p-3.5 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800/60 flex items-center gap-2.5 text-xs text-amber-800 dark:text-amber-300">
          <AlertCircle size={16} className="shrink-0 text-amber-600 dark:text-amber-400" />
          <span>{actionError}</span>
        </div>
      )}

      {actionSuccess && (
        <div className="p-3.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800/60 flex items-center gap-2.5 text-xs text-emerald-800 dark:text-emerald-300">
          <CheckCircle2 size={16} className="shrink-0 text-emerald-600 dark:text-emerald-400" />
          <span>{actionSuccess}</span>
        </div>
      )}

      {/* 0. Phase 8 Exact Second-Accurate Trial Lifecycle Timestamp Card */}
      {trialLifecycle && (
        <>
          <TrialLifecycleTimestampCard state={trialLifecycle} />
          <TrialDecisionBanner
            state={trialLifecycle}
            planCode={subscription?.plan_code || trialLifecycle.plan_code || "professional"}
            priceLabel={trialLifecycle.contractual_price_label || `${subscription?.monthly_price ?? ""} ${subscription?.currency || "CAD"}`}
            onChanged={() => void loadData()}
          />
        </>
      )}

      {/* 1. PLAN ACTUEL (Subscription Overview) */}
      <div className="p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-5">
        <div className="flex items-center justify-between border-b border-slate-100 dark:border-white/[0.06] pb-3">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400 dark:text-slate-500">
            {companyTranslations.settingsPlanLabel}
          </div>
          <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold ${statusColor}`}>
            <span className="w-1.5 h-1.5 rounded-full bg-current" />
            {statusLabel}
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div>
            <div className="text-xs text-slate-400 dark:text-slate-500">{locale.startsWith("fr") ? "Plan" : "Plan"}</div>
            <div className="text-lg font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-0.5">
              {subscription.plan_name || companyTranslations.settingsPlanLabel}
            </div>
            <div className="text-xs text-slate-500 dark:text-[#94A3B8] flex items-center gap-1 mt-1">
              <Building2 size={13} className="text-[#0076FF]" />
              <span className="truncate">{subscription.company_name || "Votre Organisation"}</span>
            </div>
          </div>

          <div>
            <div className="text-xs text-slate-400 dark:text-slate-500">{companyTranslations.billingTitle}</div>
            <div className="text-lg font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-0.5">
              {subscription.requires_sales_contact && !subscription.billing_amount_verified
                ? (locale.startsWith("fr") ? "Sur devis" : "Custom quote")
                : (subscription.billing_amount ?? (subscription.billing_frequency !== "annual" ? subscription.monthly_price : null)) != null
                  ? new Intl.NumberFormat(locale, { style: "currency", currency: subscription.currency || "CAD" }).format((subscription.billing_amount ?? subscription.monthly_price)!)
                  : "—"}
            </div>
            <div className="text-xs text-slate-500 dark:text-[#94A3B8] mt-1 capitalize">
              {subscription.requires_sales_contact && !subscription.billing_amount_verified ? "" : subscription.billing_frequency === "annual" ? (locale.startsWith("fr") ? "/ an" : "/ year") : (locale.startsWith("fr") ? "/ mois" : "/ month")}
            </div>
            <a href="/billing/customize" className="text-xs text-[#0076FF] underline">
              {locale.startsWith("fr") ? "Personnaliser mon abonnement" : "Customize my subscription"}
            </a>
          </div>

          <div>
            <div className="text-xs text-slate-400 dark:text-slate-500">{invoiceTranslations.nextRenewal.replace("{date}", "").replace(/[:：]\s*$/, "").trim()}</div>
            <div className="text-sm font-bold text-slate-800 dark:text-[#F4F7FB] mt-1 flex items-center gap-1.5">
              <Calendar size={14} className="text-slate-400" />
              <span>
                {subscription.stripe_subscription_linked && subscription.current_period_end
                  ? formatStripeDate(subscription.current_period_end)
                  : t.shell.stripeNotLinked}
              </span>
            </div>
            <div className="text-[11px] text-slate-400 mt-1">
              {billingTranslations.billingPeriod}: {credits.billing_period || "—"}
            </div>
            {trialCountdown !== null && subscription.current_period_end && (
              <div className="mt-1 text-[11px] font-semibold text-blue-600 dark:text-[#00D4FF]">
                <span>{invoiceTranslations.statusTrialing}: </span>
                <time
                  dateTime={subscription.current_period_end}
                  aria-label={`${invoiceTranslations.statusTrialing}: ${formatStripeDate(subscription.current_period_end)}`}
                  role="timer"
                >
                  {trialCountdown}
                </time>
              </div>
            )}
          </div>

          <div>
            <div className="text-xs text-slate-400 dark:text-slate-500">{companyTranslations.billingPortalButton}</div>
            <div className="text-sm font-semibold text-slate-800 dark:text-[#F4F7FB] mt-1 flex items-center gap-1.5">
              <CreditCard size={14} className="text-[#0076FF]" />
              {subscription.payment_method ? (
                <span>
                  {subscription.payment_method.brand} •••• {subscription.payment_method.last4}
                </span>
              ) : stripeLinked ? (
                <span className="text-slate-500 dark:text-slate-400 text-xs">
                  {locale.startsWith("fr") ? "Carte gérée via Stripe" : "Card managed in Stripe"}
                </span>
              ) : (
                <span className="text-slate-400 dark:text-slate-500 text-xs">{companyTranslations.billingPortalButton}</span>
              )}
            </div>
            <div className="text-[11px] text-slate-400 mt-1">
              {subscription.payment_method
                ? `Exp: ${String(subscription.payment_method.exp_month).padStart(2, "0")}/${subscription.payment_method.exp_year}`
                : stripeLinked
                  ? (locale.startsWith("fr") ? "Portail client disponible" : "Customer portal available")
                  : t.shell.stripeNotLinked}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-3 border-t border-slate-100 dark:border-white/[0.06]">
          <button
            onClick={handleManageSubscription}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] text-white text-xs font-semibold shadow-xs transition-colors cursor-pointer"
          >
            <CreditCard size={14} />
              <span>{locale.startsWith("fr") ? "Gérer l’abonnement" : "Manage subscription"}</span>
          </button>
          <button
            onClick={handleOpenStripePortal}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-[#111D3D] dark:hover:bg-[#172652] text-xs font-semibold text-slate-700 dark:text-[#F4F7FB] transition-colors cursor-pointer"
          >
            <ShieldCheck size={14} />
            <span>{companyTranslations.billingPortalButton}</span>
          </button>
        </div>
      </div>

      {/* 1.5. MODULES MÉTIERS ACTIFS & QUOTAS */}
      <div className="p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 dark:border-white/[0.06] pb-3">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/40 text-[#0076FF] dark:text-[#00D4FF]">
              <Layers size={18} />
            </div>
            <div>
              <h2 className="text-sm font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                {locale.startsWith("fr") ? "Mes modules" : "My modules"}
              </h2>
              <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
                {locale.startsWith("fr") ? "Vos droits et capacités dépendent de votre abonnement." : "Your permissions and capacity depend on your subscription."}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-xs font-bold px-3 py-1 rounded-full bg-blue-50 text-[#0076FF] dark:bg-[#111D3D] dark:text-[#00D4FF] border border-blue-200/60 dark:border-blue-900/40 font-mono">
              {entitlements ? `${entitlements.active_modules?.length || 0} / ${entitlements.module_limit !== null ? entitlements.module_limit : COMMERCIAL_MODULE_KEYS.length}` : "Chargement..."}
            </span>
            <span className="text-[11px] font-semibold text-slate-400 dark:text-slate-500">
              {subscription.plan_code?.toLowerCase() === "demo" || subscription.plan_code?.toLowerCase() === "base"
                ? "(2 modules pour Base)"
                : subscription.plan_code?.toLowerCase() === "professional"
                ? "(5 modules pour Professional)"
                : "(Sur-mesure Enterprise)"}
            </span>
          </div>
        </div>

        {/* Modules List Grid */}
        <div className="space-y-3">
          <div className="text-xs font-semibold text-slate-500 dark:text-slate-400">
                {locale.startsWith("fr") ? "Modules sélectionnés" : "Selected modules"}
          </div>
          <div className="flex flex-wrap gap-2.5">
            {entitlements?.active_modules && entitlements.active_modules.length > 0 ? (
              entitlements.active_modules.map((modKey) => {
                const modDef = entitlements.modules?.find((m) => m.key === modKey);
                return (
                  <div
                    key={modKey}
                    className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200/60 dark:border-white/[0.08] text-xs"
                  >
                    <span className="w-2 h-2 rounded-full bg-emerald-500 shrink-0" />
                    <span className="font-bold text-slate-800 dark:text-slate-200">
                      {localizeModuleName(modKey, locale)}
                    </span>
                    {modDef?.category && (
                      <span className="text-[10px] text-slate-400 dark:text-slate-500 bg-white/60 dark:bg-black/20 px-1.5 py-0.5 rounded">
                        {localizeModuleCategory(modDef.category, locale)}
                      </span>
                    )}
                  </div>
                );
              })
            ) : (
              <span className="text-xs text-slate-400 italic">
                {companyTranslations.connectionsNoDataTitle}
              </span>
            )}
          </div>
        </div>

        {/* Conditional Upgrade Callout */}
        {subscription.plan_code?.toLowerCase() === "base" && (entitlements?.active_modules?.length || 0) >= 2 && (
          <div className="p-4 rounded-xl bg-gradient-to-r from-blue-500/10 via-indigo-500/10 to-transparent border border-blue-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="text-xs font-bold text-[#0076FF] dark:text-[#00D4FF] flex items-center gap-1.5">
                <Lock size={14} />
                <span>{locale.startsWith("fr") ? "Vos droits et capacités dépendent de votre abonnement." : "Your permissions and capacity depend on your subscription."}</span>
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-300">
                {locale.startsWith("fr") ? "Vos droits et capacités dépendent de votre abonnement." : "Your permissions and capacity depend on your subscription."}
              </p>
            </div>
            <button
              onClick={() => setIsUpgradeModalOpen(true)}
              className="px-4 py-2 rounded-xl bg-[#0076FF] hover:bg-blue-600 text-white text-xs font-semibold shrink-0 transition-colors shadow-xs cursor-pointer flex items-center gap-1.5"
            >
              <span>{locale.startsWith("fr") ? "Gérer l’abonnement" : "Manage subscription"}</span>
              <ArrowRight size={14} />
            </button>
          </div>
        )}

        {subscription.plan_code?.toLowerCase() === "professional" && (entitlements?.active_modules?.length || 0) >= 5 && (
          <div className="p-4 rounded-xl bg-gradient-to-r from-purple-500/10 via-pink-500/10 to-transparent border border-purple-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="text-xs font-bold text-purple-600 dark:text-purple-400 flex items-center gap-1.5">
                <Shield size={14} />
                <span>{locale.startsWith("fr") ? "Vos droits et capacités dépendent de votre abonnement." : "Your permissions and capacity depend on your subscription."}</span>
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-300">
                {companyTranslations.billingInvoicesTitle}
              </p>
            </div>
            <button
              type="button"
              onClick={() => document.getElementById("tenant-invoices")?.scrollIntoView({ behavior: "smooth", block: "start" })}
              className="px-4 py-2 rounded-xl bg-purple-600 hover:bg-purple-700 text-white text-xs font-semibold shrink-0 transition-colors shadow-xs cursor-pointer flex items-center gap-1.5"
            >
              <span>{companyTranslations.billingInvoicesTitle}</span>
              <ArrowRight size={14} />
            </button>
          </div>
        )}
      </div>

      {/* 2. CRÉDITS IA DASHBOARD */}
      <div className="p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs">
        <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 pb-4">
          <div className="flex items-start gap-3">
            <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/40 text-[#0076FF] dark:text-[#00D4FF]">
              <Sparkles size={20} />
            </div>
            <div>
              <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                {t.shell.aiCredits}
              </h2>
              <p className="text-xs text-slate-500 dark:text-[#94A3B8] mt-0.5">
                {locale.startsWith("fr") ? "Vos droits et capacités dépendent de votre abonnement." : "Your permissions and capacity depend on your subscription."}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3 self-end sm:self-auto">
            <span className="text-xs text-slate-400 dark:text-slate-500">
              {billingTranslations.billingPeriod}: {credits.billing_period || "—"}
            </span>
            <button
              onClick={handleRefreshBalance}
              disabled={refreshing}
              title={companyTranslations.employeesRefreshTooltip}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-white/[0.06] transition-colors cursor-pointer"
            >
              <RefreshCw size={15} className={refreshing ? "animate-spin text-[#0076FF]" : ""} />
            </button>
          </div>
        </div>

        {/* 5 Distinct Credit Metric Boxes */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3 my-4">
          <div className="p-4 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-100 dark:border-white/[0.06]">
            <div className="text-[11px] font-semibold text-slate-500 dark:text-[#94A3B8]">
              {billingTranslations.monthlyAllowance}
            </div>
            <div className="text-xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-1.5">
              {monthlyAlloc?.toLocaleString() ?? "—"}
            </div>
          </div>

          <div className="p-4 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-100 dark:border-white/[0.06]">
            <div className="text-[11px] font-semibold text-slate-500 dark:text-[#94A3B8]">
              {locale.startsWith("fr") ? "Consommé ce mois" : "Used this month"}
            </div>
            <div className="text-xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-1.5">
              {monthlyUsed?.toLocaleString() ?? "—"}
            </div>
          </div>

          <div className="p-4 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-100 dark:border-white/[0.06]">
            <div className="text-[11px] font-semibold text-slate-500 dark:text-[#94A3B8]">
              {billingTranslations.monthlyRemaining}
            </div>
            <div className="text-xl font-extrabold text-emerald-600 dark:text-emerald-400 mt-1.5">
              {monthlyRem?.toLocaleString() ?? "—"}
            </div>
          </div>

          <div className="p-4 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-100 dark:border-white/[0.06]">
            <div className="text-[11px] font-semibold text-slate-500 dark:text-[#94A3B8]">
              {billingTranslations.purchasedRemaining}
            </div>
            <div className="text-xl font-extrabold text-emerald-600 dark:text-emerald-400 mt-1.5">
              {purchasedRem?.toLocaleString() ?? "0"}
            </div>
          </div>

          <div className="p-4 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-100 dark:border-white/[0.06]">
            <div className="text-[11px] font-semibold text-slate-500 dark:text-[#94A3B8]">
              {locale.startsWith("fr") ? "Réservés" : "Reserved"}
            </div>
            <div className="text-xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-1.5">
              {reservedCredits.toLocaleString()}
            </div>
          </div>

          <div className="p-4 rounded-xl bg-blue-50/60 dark:bg-[#172652] border border-blue-100 dark:border-[#0076FF]/30 col-span-2 sm:col-span-1">
            <div className="text-[11px] font-semibold text-blue-700 dark:text-[#00D4FF]">
              {billingTranslations.totalRemaining}
            </div>
            <div className="text-xl font-extrabold text-[#0076FF] dark:text-[#00D4FF] mt-1.5">
              {totalAvail?.toLocaleString() ?? "—"}
            </div>
          </div>
        </div>

        {/* Progress bar */}
        <div className="mt-4 pt-2">
          <div className="h-2 w-full rounded-full bg-slate-100 dark:bg-white/[0.08] overflow-hidden">
            <div
              className="h-full rounded-full bg-gradient-to-r from-[#0076FF] to-[#00D4FF] transition-all duration-300"
              style={{ width: `${progressPercent}%` }}
            />
          </div>
          <div className="flex items-center justify-between text-[11px] text-slate-400 dark:text-slate-500 mt-2">
            <span>
              {billingTranslations.monthlyProgress
                .replace("{used}", monthlyUsed?.toLocaleString(locale) ?? "—")
                .replace("{included}", monthlyAlloc?.toLocaleString(locale) ?? "—")}
            </span>
            <span className="font-bold text-slate-700 dark:text-slate-300">
              {remainingPercent === null ? "—" : `${formatPct(remainingPercent)} % ${locale.startsWith("fr") ? "restants" : "remaining"}`}
              {consumedPercent === null ? "" : ` · ${formatPct(consumedPercent)} % ${locale.startsWith("fr") ? "consommés" : "used"}`}
            </span>
          </div>
          <p className="text-[11px] text-slate-400 dark:text-slate-500 mt-1">
            {locale.startsWith("fr") ? "Renouvellement" : "Renewal"}: {credits.billing_period_end ? new Date(credits.billing_period_end).toLocaleDateString(locale) : "—"}
            {" · "}
            <a href="/credits" className="underline">{locale.startsWith("fr") ? "Utilisation des crédits IA" : "AI credit usage"}</a>
          </p>
        </div>
      </div>

      {/* 3. UTILISATION DES CRÉDITS (Breakdown by Module) */}
      <div className="p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB] flex items-center gap-2">
              <Layers size={18} className="text-[#0076FF]" />
              <span>{billingTranslations.aiUsage}</span>
            </h2>
            <p className="text-xs text-slate-500 dark:text-[#94A3B8] mt-0.5">
              {billingTranslations.creditsSubtitle}
            </p>
          </div>

          <div className="flex items-center gap-1.5 p-1 rounded-xl bg-slate-100 dark:bg-[#111D3D] text-[11px] font-medium">
            {[
              { id: "today", label: t.crm.calendar.today },
              { id: "7d", label: t.dashboard.dateRange7d },
              { id: "30d", label: t.dashboard.dateRange30d },
              { id: "billing_period", label: billingTranslations.billingPeriod },
            ].map((p) => (
              <button
                key={p.id}
                onClick={() => {
                  setBreakdownPeriod(p.id);
                  setHistoryPage(0);
                }}
                className={`px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                  breakdownPeriod === p.id
                    ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white font-bold shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        {breakdownItems.length === 0 || totalBreakdownUsed === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400 dark:text-slate-500 rounded-xl bg-slate-50/50 dark:bg-[#060B13]/30 border border-dashed border-slate-200 dark:border-white/[0.06]">
            {billingTranslations.noCompanies}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 pt-2">
            {breakdownItems.map((item) => (
              <div
                key={item.module}
                className="p-4 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-100 dark:border-white/[0.06] flex flex-col justify-between"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-800 dark:text-[#F4F7FB]">
                    {item.module}
                  </span>
                  <span className="text-xs font-bold text-[#0076FF] dark:text-[#00D4FF]">
                    {item.credits_used.toLocaleString()} {creditUnitLabel(item.credits_used)}
                  </span>
                </div>
                <div className="mt-3">
                  <div className="h-1.5 w-full rounded-full bg-slate-200 dark:bg-white/[0.08] overflow-hidden">
                    <div
                      className="h-full rounded-full bg-[#0076FF]"
                      style={{ width: `${Math.min(100, item.percentage)}%` }}
                    />
                  </div>
                  <div className="text-[10px] text-slate-400 dark:text-slate-500 mt-1 text-right">
                    {item.percentage}% {locale.startsWith("fr") ? "de la consommation" : "of usage"}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 4. HISTORIQUE D'UTILISATION (Usage History Table) */}
      <div className="p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
              {billingTranslations.billingPeriod}
            </h2>
            <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
              {billingTranslations.creditsSubtitle}
            </p>
          </div>
          <div className="text-xs text-slate-400">
            {historyTotal.toLocaleString(locale)} {companyTranslations.connectorHub.records}
          </div>
        </div>

        {historyItems.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400 dark:text-slate-500 rounded-xl bg-slate-50/50 dark:bg-[#060B13]/30 border border-dashed border-slate-200 dark:border-white/[0.06]">
            {billingTranslations.noCompanies}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-slate-200/80 dark:border-white/[0.08] bg-slate-50/70 dark:bg-[#060B13]/40 text-slate-500 dark:text-slate-400 font-semibold">
                  <th className="py-3 px-4">{invoiceTranslations.invoiceDate}</th>
                  <th className="py-3 px-4">{locale.startsWith("fr") ? "Module" : "Module"}</th>
                  <th className="py-3 px-4">{locale.startsWith("fr") ? "Opération" : "Operation"}</th>
                  <th className="py-3 px-4">{locale.startsWith("fr") ? "Crédits utilisés" : "Credits used"}</th>
                  <th className="py-3 px-4">{locale.startsWith("fr") ? "Utilisateur" : "User"}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-white/[0.04]">
                {historyItems.map((item) => (
                  <tr key={item.id} className="hover:bg-slate-50/80 dark:hover:bg-white/[0.02] transition-colors">
                    <td className="py-3 px-4 text-slate-600 dark:text-[#94A3B8]">{new Date(item.date).toLocaleString(locale)}</td>
                    <td className="py-3 px-4 font-semibold text-slate-800 dark:text-[#F4F7FB]">{item.module}</td>
                    <td className="py-3 px-4 text-slate-600 dark:text-slate-300">{item.operation}</td>
                    <td className="py-3 px-4 font-mono font-bold text-[#0076FF] dark:text-[#00D4FF]">
                      {item.credits_used}
                    </td>
                    <td className="py-3 px-4 text-slate-500 dark:text-slate-400">{item.user}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            {/* Pagination */}
            {totalHistoryPages > 1 && (
              <div className="flex items-center justify-between pt-3 border-t border-slate-100 dark:border-white/[0.06] text-xs text-slate-500">
                <span>
                  {t.common.paginationPage
                    .replace("{page}", (historyPage + 1).toString())
                    .replace("{total}", totalHistoryPages.toString())}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => setHistoryPage((p) => Math.max(0, p - 1))}
                    disabled={historyPage === 0}
                    className="p-1.5 rounded-lg border border-slate-200 dark:border-white/[0.08] disabled:opacity-40 hover:bg-slate-100 dark:hover:bg-white/[0.06] transition-colors cursor-pointer"
                  >
                    <ChevronLeft size={14} />
                  </button>
                  <button
                    onClick={() => setHistoryPage((p) => Math.min(totalHistoryPages - 1, p + 1))}
                    disabled={historyPage >= totalHistoryPages - 1}
                    className="p-1.5 rounded-lg border border-slate-200 dark:border-white/[0.08] disabled:opacity-40 hover:bg-slate-100 dark:hover:bg-white/[0.06] transition-colors cursor-pointer"
                  >
                    <ChevronRight size={14} />
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* 5. AJOUTER DES CRÉDITS IA */}
      <div className="space-y-3">
        <div>
          <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
            {billingTranslations.packsTitle}
          </h2>
          <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
            {billingTranslations.packsSubtitle}
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {creditPacks.map((pack) => (
            <div
              key={pack.code}
              className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-400 uppercase tracking-wider">
                    {pack.name || `${pack.credits.toLocaleString(locale)} ${billingTranslations.creditsUnit}`}
                  </span>
                  <Zap size={15} className="text-[#0076FF]" />
                </div>
                <div className="text-xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-2">
                  {pack.credits.toLocaleString(locale)} {billingTranslations.creditsUnit}
                </div>
                <div className="text-xs text-slate-500 dark:text-[#94A3B8] mt-1">
                  {new Intl.NumberFormat(locale, { style: "currency", currency: pack.currency || "CAD" }).format(pack.price_cad ?? ((pack.price_cents || 0) / 100))}
                  <span className="block mt-1">{locale === "fr" ? "Hors taxes · Achat volontaire, sans dépassement automatique" : "Excludes tax · Voluntary purchase, no automatic overage"}</span>
                </div>
              </div>

              <button
                disabled={!canManageBilling || pack.enabled === false}
                onClick={() => handleBuyCredits(pack.code)}
                className="mt-4 w-full py-2 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-[#111D3D] dark:hover:bg-[#172652] text-xs font-semibold text-slate-800 dark:text-[#F4F7FB] transition-colors cursor-pointer"
              >
                {pack.enabled === false ? (locale === "fr" ? "Validation commerciale en cours" : "Commercial validation pending") : billingTranslations.purchase}
              </button>
            </div>
          ))}
        </div>
        <div className="rounded-2xl border border-slate-200 dark:border-white/10 p-5 flex flex-wrap items-center justify-between gap-4">
          <div>
            <h3 className="font-bold">Enterprise</h3>
            <p className="text-xs text-slate-500 dark:text-[#94A3B8]">{locale === "fr" ? "Crédits et tarifs personnalisés sur devis" : "Custom credits and pricing by quote"}</p>
          </div>
          <button type="button" disabled={!canManageBilling} className="rounded-xl px-4 py-2 bg-[#0076FF] text-white text-xs font-semibold disabled:opacity-50"
            onClick={() => {
              setEnterpriseForm((previous) => ({ ...previous, notes: previous.notes || (locale === "fr" ? "Demande de pack de crédits IA Enterprise personnalisé." : "Request for a custom Enterprise AI credit pack.") }));
              setIsEnterpriseModalOpen(true);
            }}>
            {locale === "fr" ? "Demander un devis" : "Request a quote"}
          </button>
        </div>
      </div>

      {/* 6. FACTURES (Invoices Table & Real PDF Download) */}
      <div id="tenant-invoices" className="space-y-3 pt-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
              {companyTranslations.billingInvoicesTitle}
            </h2>
            <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
              {invoiceTranslations.viewInvoice}
            </p>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-400">
              {t.common.invoicesIssued.replace(
                "{count}",
                invoices.length.toLocaleString(locale),
              )}
            </span>
          </div>
        </div>

        <div className="rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] overflow-hidden shadow-xs">
          {invoices.length === 0 && testDocuments.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-400 dark:text-slate-500">
              {invoiceTranslations.noInvoices}
              {invoiceEnvironment && <p className="mt-2 text-xs">{locale === "fr"
                ? (invoiceEnvironment === "test" ? "Historique sandbox : seuls les paiements de test apparaissent ici." : "Historique de production : les paiements sandbox ne figurent pas ici.")
                : (invoiceEnvironment === "test" ? "Sandbox history: test payments only." : "Production history: sandbox payments are separate.")}</p>}
            </div>
          ) : invoices.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-slate-200/80 dark:border-white/[0.08] bg-slate-50/70 dark:bg-[#060B13]/40 text-slate-500 dark:text-slate-400 font-semibold">
                    <th className="py-3 px-4">{locale.startsWith("fr") ? "Numéro" : "Number"}</th>
                    <th className="py-3 px-4">{invoiceTranslations.invoiceDate}</th>
                    <th className="py-3 px-4">{invoiceTranslations.invoicePeriod}</th>
                    <th className="py-3 px-4">{billingTranslations.plan}</th>
                    <th className="py-3 px-4">{invoiceTranslations.total}</th>
                    <th className="py-3 px-4">{locale.startsWith("fr") ? "Statut" : "Status"}</th>
                    <th className="py-3 px-4 text-right">{invoiceTranslations.downloadPdf}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-white/[0.04]">
                  {invoices.map((inv) => {
                    const invNumber = inv.number || "—";
                    const dateStr = formatStripeDate(inv.issued_at) || (inv.issued_at ? inv.issued_at.slice(0, 10) : "—");
                    const periodStr =
                      inv.period_start && inv.period_end
                        ? `${formatStripeDate(inv.period_start) || inv.period_start.slice(0, 10)} → ${formatStripeDate(inv.period_end) || inv.period_end.slice(0, 10)}`
                        : "Courante";
                    const amountStr = formatStripeInvoiceAmount(inv.total, inv.currency || "CAD", locale);
                    const localPaid = (inv.status || "").toLowerCase() === "paid";
                    const isPaid = inv.stripe_confirmed === true;
                    const unconfirmed = localPaid && !isPaid;

                    return (
                      <tr
                        key={inv.id}
                        className="hover:bg-slate-50/80 dark:hover:bg-white/[0.02] transition-colors"
                      >
                        <td className="py-3.5 px-4 font-mono font-bold text-slate-900 dark:text-[#F4F7FB]">
                          {invNumber}
                        </td>
                        <td className="py-3.5 px-4 text-slate-600 dark:text-[#94A3B8]">
                          {dateStr}
                        </td>
                        <td className="py-3.5 px-4 text-slate-500 dark:text-slate-400">
                          {periodStr}
                        </td>
                        <td className="py-3.5 px-4">
                          <span className="capitalize font-medium text-slate-700 dark:text-slate-300">
                            {inv.plan_code || "—"}
                          </span>
                        </td>
                        <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-[#F4F7FB]">
                          {amountStr}
                        </td>
                        <td className="py-3.5 px-4">
                          <span
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold ${
                              isPaid
                                ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400"
                                : "bg-amber-50 text-amber-700 dark:bg-amber-950/40 dark:text-amber-400"
                            }`}
                          >
                            <span className="w-1.5 h-1.5 rounded-full bg-current" />
                            {isPaid ? invoiceTranslations.invoicePaid : unconfirmed ? (locale.startsWith("fr") ? "Non confirmée par Stripe" : "Not confirmed by Stripe") : inv.status === "open" ? invoiceTranslations.invoiceOpen : inv.status}
                          </span>
                        </td>
                        <td className="py-3.5 px-4 text-right">
                          <div className="flex items-center justify-end gap-1.5">
                            {inv.invoice_pdf && (
                              <a
                                href={inv.invoice_pdf}
                                target="_blank"
                                rel="noopener noreferrer"
                                title={locale.startsWith("fr") ? "Original Stripe" : "Stripe original"}
                                className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-blue-50 text-[#0076FF] hover:bg-blue-100 dark:bg-[#111D3D] dark:text-[#00D4FF] dark:hover:bg-[#172652] font-semibold text-[11px] transition-colors"
                              >
                                <Download size={13} />
                                <span>{locale.startsWith("fr") ? "Original Stripe" : "Stripe original"}</span>
                              </a>
                            )}
                            <button
                              onClick={() => handleDownloadInvoice(inv, "pdf")}
                              disabled={downloadingId === `${inv.id}-pdf`}
                              title={locale.startsWith("fr") ? "Copie générée par AVENQO, distincte de l’original Stripe" : "AVENQO-generated copy, distinct from the Stripe original"}
                              className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-[#111D3D] dark:text-[#94A3B8] dark:hover:bg-[#172652] font-semibold text-[11px] transition-colors cursor-pointer"
                            >
                              <Download size={13} className={downloadingId === `${inv.id}-pdf` ? "animate-bounce" : ""} />
                              <span>{locale.startsWith("fr") ? "Copie AVENQO" : "AVENQO copy"}</span>
                            </button>
                            {inv.hosted_invoice_url && <a href={inv.hosted_invoice_url} target="_blank" rel="noopener noreferrer" className="text-xs text-[#0076FF] underline">Stripe</a>}

                            {/* CSV Export */}
                            <button
                              onClick={() => handleDownloadInvoice(inv, "csv")}
                              disabled={downloadingId === `${inv.id}-csv`}
                              title={invoiceTranslations.downloadCsv}
                              className="flex items-center gap-1 px-2 py-1 rounded-lg hover:bg-slate-100 dark:hover:bg-white/[0.06] text-slate-500 dark:text-[#94A3B8] text-[11px] transition-colors cursor-pointer"
                            >
                              <FileText size={13} />
                              <span>CSV</span>
                            </button>

                            {/* XLSX Export */}
                            <button
                              onClick={() => handleDownloadInvoice(inv, "xlsx")}
                              disabled={downloadingId === `${inv.id}-xlsx`}
                              title={invoiceTranslations.downloadXlsx}
                              className="flex items-center gap-1 px-2 py-1 rounded-lg hover:bg-slate-100 dark:hover:bg-white/[0.06] text-slate-500 dark:text-[#94A3B8] text-[11px] transition-colors cursor-pointer"
                            >
                              <FileSpreadsheet size={13} />
                              <span>XLSX</span>
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : null}
          {testDocuments.length > 0 && (
            <div className="p-4 space-y-3 border-t border-slate-200 dark:border-white/10">
              <p className="text-xs font-semibold text-amber-700 dark:text-amber-300">
                {locale.startsWith("fr") ? "Factures de test — aucun débit réel" : "Test invoices — no real charge"}
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {locale.startsWith("fr") ? "Documents du paiement sandbox, exclus de la comptabilité et des totaux de production." : "Sandbox payment documents, excluded from production accounting and totals."}
              </p>
              {testDocuments.map((document) => (
                <div key={document.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-slate-50 dark:bg-white/5 p-3">
                  <div className="space-y-1 text-xs">
                    <p className="font-semibold text-slate-900 dark:text-white">{document.number} <span className="ml-2 text-amber-700 dark:text-amber-300">TEST</span></p>
                    <p className="text-slate-500 dark:text-slate-400">{document.issued_at?.slice(0, 10)} · {formatStripeInvoiceAmount(document.total, document.currency, locale)}</p>
                  </div>
                  <button type="button" onClick={() => handleDownloadInvoice(document, "pdf", true)} disabled={downloadingId === `${document.id}-pdf`}
                    className="inline-flex items-center gap-2 rounded-lg bg-[#0076FF] px-3 py-2 text-xs font-semibold text-white disabled:opacity-50">
                    <Download size={14} /> {locale.startsWith("fr") ? "Télécharger le PDF" : "Download PDF"}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* MODAL 1: BASE -> PROFESSIONAL UPGRADE */}
      {isUpgradeModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 animate-in fade-in">
          <div className="bg-white dark:bg-[#0B132B] rounded-3xl border border-slate-200 dark:border-white/[0.1] max-w-lg w-full p-6 sm:p-8 space-y-6 shadow-2xl relative">
            <button
              onClick={() => setIsUpgradeModalOpen(false)}
              className="absolute top-5 right-5 text-slate-400 hover:text-slate-700 dark:hover:text-white p-1 rounded-lg"
            >
              <X size={20} />
            </button>

            <div className="flex items-center gap-3">
              <div className="p-3 rounded-2xl bg-blue-50 dark:bg-[#111D3D] text-[#0076FF]">
                <Sparkles size={24} />
              </div>
              <div>
                <h3 className="text-xl font-bold text-slate-900 dark:text-white">
                  {companyTranslations.settingsPlanLabel}
                </h3>
                <p className="text-xs text-slate-500">
                  {locale.startsWith("fr") ? "Vos droits et capacités dépendent de votre abonnement." : "Your permissions and capacity depend on your subscription."}
                </p>
              </div>
            </div>

            <div className="p-4 rounded-2xl bg-slate-50 dark:bg-white/[0.02] border border-slate-200/60 dark:border-white/[0.06] space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-500 font-medium">{locale.startsWith("fr") ? "Prix de référence CAD" : "CAD reference price"}:</span>
                <span className="text-base font-extrabold text-slate-900 dark:text-white">{new Intl.NumberFormat(locale, { style: "currency", currency: "CAD" }).format(199.99)} / mois</span>
              </div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-500 font-medium">{billingTranslations.billingPeriod}:</span>
                <span className="font-semibold text-slate-800 dark:text-slate-200">{locale.startsWith("fr") ? "Mensuelle" : "Monthly"}</span>
              </div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-500 font-medium">{locale.startsWith("fr") ? "Modules inclus" : "Included modules"}:</span>
                <span className="font-semibold text-emerald-600 dark:text-emerald-400">{locale.startsWith("fr") ? "Exactement 5" : "Exactly 5"}</span>
              </div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-500 font-medium">{locale.startsWith("fr") ? "Crédits utilisés" : "Credits used"}:</span>
                <span className="font-semibold text-slate-800 dark:text-slate-200">{locale.startsWith("fr") ? "Selon votre allocation" : "According to your allocation"}</span>
              </div>
              <div className="flex items-center justify-between text-xs pt-2 border-t border-slate-200/60 dark:border-white/[0.06]">
                <span className="text-slate-500 font-medium">{locale.startsWith("fr") ? "Modules sélectionnés" : "Selected modules"}:</span>
                <span className="font-bold text-[#0076FF] dark:text-[#00D4FF]">{locale.startsWith("fr") ? "Modules sélectionnés" : "Selected modules"}</span>
              </div>
            </div>

            <div className="space-y-2 text-xs text-slate-600 dark:text-slate-400">
              <div className="flex items-center gap-2">
                <Check size={14} className="text-emerald-500 shrink-0" />
                <span>{companyTranslations.connectionsSynchronizedSource}</span>
              </div>
              <div className="flex items-center gap-2">
                <Check size={14} className="text-emerald-500 shrink-0" />
                <span>{companyTranslations.connectionsConnectedDataTitle}</span>
              </div>
              <div className="flex items-center gap-2">
                <Check size={14} className="text-emerald-500 shrink-0" />
                <span>{companyTranslations.billingPortalButton}</span>
              </div>
            </div>

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={() => setIsUpgradeModalOpen(false)}
                className="px-4 py-2.5 rounded-xl border border-slate-200 dark:border-white/[0.1] text-xs font-semibold text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-white/[0.04]"
              >
                {t.common.cancel}
              </button>
              <button
                type="button"
                onClick={handleConfirmUpgradeToProfessional}
                className="px-5 py-2.5 rounded-xl bg-[#0076FF] hover:bg-blue-600 text-white text-xs font-bold transition-colors shadow-xs flex items-center gap-2 cursor-pointer"
              >
                <span>{locale.startsWith("fr") ? "Gérer l’abonnement" : "Manage subscription"}</span>
                <ArrowRight size={14} />
              </button>
            </div>
          </div>
        </div>
      )}

      {/* MODAL 2: PROFESSIONAL -> ENTERPRISE QUOTE REQUEST */}
      {isEnterpriseModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 animate-in fade-in overflow-y-auto">
          <div className="bg-white dark:bg-[#0B132B] rounded-3xl border border-slate-200 dark:border-white/[0.1] max-w-lg w-full p-6 sm:p-8 space-y-5 shadow-2xl relative my-8">
            <button
              onClick={() => {
                setIsEnterpriseModalOpen(false);
                setQuoteSuccessMsg(null);
              }}
              className="absolute top-5 right-5 text-slate-400 hover:text-slate-700 dark:hover:text-white p-1 rounded-lg"
            >
              <X size={20} />
            </button>

            <div className="flex items-center gap-3">
              <div className="p-3 rounded-2xl bg-purple-50 dark:bg-purple-950/40 text-purple-600 dark:text-purple-400">
                <Shield size={24} />
              </div>
              <div>
                <h3 className="text-xl font-bold text-slate-900 dark:text-white">
                  {companyTranslations.billingTitle}
                </h3>
                <p className="text-xs text-slate-500">
                  {companyTranslations.billingUnavailable}
                </p>
              </div>
            </div>

            {quoteSuccessMsg ? (
              <div className="p-6 rounded-2xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-center space-y-3">
                <CheckCircle2 size={36} className="text-emerald-600 dark:text-emerald-400 mx-auto" />
                <h4 className="text-sm font-bold text-emerald-900 dark:text-emerald-200">
                  {companyTranslations.connectionsImportCompleteTitle}
                </h4>
                <p className="text-xs text-emerald-800 dark:text-emerald-300">
                  {quoteSuccessMsg}
                </p>
              </div>
            ) : (
              <form onSubmit={handleSubmitEnterpriseQuote} className="space-y-4 text-xs">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-500 dark:text-slate-400 mb-1">
                    {companyTranslations.settingsCompanySection}
                  </label>
                  <div className="p-3 rounded-xl bg-slate-50 dark:bg-white/[0.02] border border-slate-200/60 dark:border-white/[0.08] flex justify-between">
                    <span className="font-bold text-slate-900 dark:text-white">{subscription.company_name || "Votre Organisation"}</span>
                    <span className="text-slate-400">{userEmail}</span>
                  </div>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-500 dark:text-slate-400 mb-1">
                    {locale.startsWith("fr") ? "Modules sélectionnés" : "Selected modules"}
                  </label>
                  <div className="grid grid-cols-2 gap-2 p-3 rounded-xl bg-slate-50 dark:bg-white/[0.02] border border-slate-200/60 dark:border-white/[0.08]">
                    {([
                      ["retail", t.navigation.retailAi],
                      ["crm", t.navigation.crmAi],
                      ["accounting", t.navigation.accountingAi],
                      ["marketing", t.navigation.marketingAi],
                      ["voice", t.navigation.voiceAi],
                      ["ocr", t.navigation.ocrAi],
                      ["automations", t.navigation.automations],
                      ["agents", t.navigation.agentsAi],
                    ] as const).map(([mod, label]) => (
                      <label key={mod} className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={enterpriseForm.requested_modules.includes(mod)}
                          onChange={(e) => {
                            const checked = e.target.checked;
                            setEnterpriseForm((prev) => ({
                              ...prev,
                              requested_modules: checked
                                ? [...prev.requested_modules, mod]
                                : prev.requested_modules.filter((m) => m !== mod),
                            }));
                          }}
                          className="rounded border-slate-300 text-[#0076FF] focus:ring-[#0076FF]"
                        />
                        <span className="text-slate-700 dark:text-slate-300">{label}</span>
                      </label>
                    ))}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-500 dark:text-slate-400 mb-1">
                      {companyTranslations.employeesTitle}
                    </label>
                    <input
                      type="number"
                      min={1}
                      max={10000}
                      value={enterpriseForm.estimated_users}
                      onChange={(e) => setEnterpriseForm({ ...enterpriseForm, estimated_users: parseInt(e.target.value) || 1 })}
                      className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-white/[0.02] border border-slate-200/60 dark:border-white/[0.08] text-slate-900 dark:text-white font-medium"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-500 dark:text-slate-400 mb-1">
                      {billingTranslations.billingPeriod}
                    </label>
                    <select
                      value={enterpriseForm.monthly_volume}
                      onChange={(e) => setEnterpriseForm({ ...enterpriseForm, monthly_volume: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-white/[0.02] border border-slate-200/60 dark:border-white/[0.08] text-slate-900 dark:text-white font-medium"
                    >
                      <option value="10k à 50k transactions">{new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 0 }).format(10000)} - {new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 0 }).format(50000)} {companyTranslations.connectorHub.records}</option>
                      <option value="50k à 100k transactions">{new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 0 }).format(50000)} - {new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 0 }).format(100000)} {companyTranslations.connectorHub.records}</option>
                      <option value="Plus de 100k transactions">{String.fromCharCode(62)}{new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 0 }).format(100000)} {companyTranslations.connectorHub.records}</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-500 dark:text-slate-400 mb-1">
                    {companyTranslations.connectorHub.title}
                  </label>
                  <textarea
                    rows={2}
                    value={enterpriseForm.notes}
                    onChange={(e) => setEnterpriseForm({ ...enterpriseForm, notes: e.target.value })}
                    placeholder={companyTranslations.connectorHub.providerSearchHint}
                    className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-white/[0.02] border border-slate-200/60 dark:border-white/[0.08] text-slate-900 dark:text-white placeholder:text-slate-400 resize-none"
                  />
                </div>

                <div className="p-3 rounded-xl bg-blue-50/60 dark:bg-blue-950/30 border border-blue-200/60 dark:border-blue-900/40 text-[11px] text-slate-600 dark:text-slate-400 flex items-start gap-2">
                  <ShieldCheck size={16} className="text-[#0076FF] shrink-0 mt-0.5" />
                  <span>
                    {companyTranslations.billingUnavailable}
                  </span>
                </div>

                <div className="flex items-center justify-end gap-3 pt-2 border-t border-slate-100 dark:border-white/[0.06]">
                  <button
                    type="button"
                    onClick={() => setIsEnterpriseModalOpen(false)}
                    className="px-4 py-2.5 rounded-xl border border-slate-200 dark:border-white/[0.1] text-xs font-semibold text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-white/[0.04]"
                  >
                    {t.common.cancel}
                  </button>
                  <button
                    type="submit"
                    disabled={submittingQuote}
                    className="px-5 py-2.5 rounded-xl bg-purple-600 hover:bg-purple-700 text-white text-xs font-bold transition-colors shadow-xs flex items-center gap-2 cursor-pointer disabled:opacity-50"
                  >
                    <Send size={14} className={submittingQuote ? "animate-spin" : ""} />
                    <span>{submittingQuote ? "Envoi en cours..." : "Transmettre ma demande de devis"}</span>
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

