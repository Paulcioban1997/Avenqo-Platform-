"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Megaphone,
  Sparkles,
  Users,
  TrendingUp,
  Target,
  Send,
  Plug,
  BarChart2,
  ShieldCheck,
  AlertCircle,
  Link2,
} from "lucide-react";
import { useLocale } from "@/lib/i18n/locale-context";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";
import { ApiRequestError, apiFetch } from "@/lib/api-request";
import { HorizontalScroller } from "@/components/shell/horizontal-scroller";
import { useSession } from "@/lib/session-context";
import { isAnyModuleActive } from "@/lib/modules/entitlements-check";
import { MARKETING_SURFACE_COPY } from "@/lib/i18n/marketing-surface-copy";

type CustomerAnalysis = { available: boolean; currency: string; source_context: { name?: string };
  summary: { total_customers: number; active_customers: number | null; new_customers?: number | null; purchase_frequency: number; average_customer_value: number | null } | null;
  segments: { label: string; count: number }[] };

type AdsProviderStatus = {
  provider: string;
  connected: boolean;
  configured: boolean;
  external_account_id: string | null;
  account_name: string | null;
  status: string;
  last_successful_sync: string | null;
  setup_instructions: string | null;
};

type AdsPerformance = {
  currency: string;
  period?: string;
  start_date?: string;
  end_date?: string;
  currency_aggregation_blocked?: boolean;
  total_spend_cad: number | null;
  total_impressions: number;
  total_clicks: number;
  total_conversions: number;
  average_ctr: number;
  average_cpc_cad: number | null;
  exchange_rates_applied?: Array<{
    from_currency: string;
    to_currency: string;
    rate: number;
    source: string;
    date: string;
  }>;
  errors?: Record<string, string>;
  campaigns_count: number;
  active_campaigns_count: number;
  providers_connected: string[];
  provider_summaries?: Record<string, {
    account_id: string | null;
    native_currency: string;
    total_spend_native: number;
    total_spend_converted_cad: number | null;
    impressions: number;
    clicks: number;
    conversions: number;
    ctr: number;
    cpc_native: number;
  }>;
  campaigns: Array<{
    id: string;
    name: string;
    status: string;
    provider: string;
    currency_native?: string;
    daily_budget_native?: number | null;
    spend_native?: number;
    spend_cad: number | null;
    impressions: number;
    clicks: number;
    conversions: number;
    ctr: number;
    cpc_native?: number;
    roas: number;
  }>;
};

export function MarketingView() {
  const { locale } = useLocale();
  const t = getAppTranslations(locale);
  const company = getApplicationCatalog(locale).company;
  const marketing = MARKETING_SURFACE_COPY[locale];
  const session = useSession();
  const tenant = session.identity?.company.id;
  const [period, setPeriod] = useState("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [segmentFilter, setSegmentFilter] = useState("");
  const revision = `${session.sourceRevision}:${period}:${dateFrom}:${dateTo}`;
  const invalidRange = period === "custom" && (!dateFrom || !dateTo || dateFrom > dateTo);
  const contextRef = useRef({ tenant, revision });
  useEffect(() => {
    contextRef.current = { tenant, revision };
    setGeneratedCampaign(null); setGenerationError(""); setGenerating(false);
  }, [tenant, revision]);
  const [analysis, setAnalysis] = useState<{ tenant: string; revision: string; data: CustomerAnalysis } | null>(null);
  const [analysisError, setAnalysisError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    setAnalysis(null); setAnalysisError("");
    if (invalidRange) return;
    const query = new URLSearchParams({ period, page_size: "1" });
    if (period === "custom") { query.set("date_from", dateFrom); query.set("date_to", dateTo); }
    if (tenant) void apiFetch(`/api/v1/customers/summary?${query}`, { signal: abort.signal })
      .then(r => r.json()).then(data => {
        if (abort.signal.aborted) return;
        if (!data || typeof data.available !== "boolean" || !Array.isArray(data.segments) ||
          (data.summary && typeof data.summary.total_customers !== "number")) throw new Error("Invalid analysis");
        setAnalysis({ tenant, revision, data });
      }).catch(() => { if (!abort.signal.aborted) setAnalysisError(locale.startsWith("fr")
        ? "L’analyse de la source sélectionnée n’a pas pu être chargée." : "Could not load the selected source analysis."); });
    return () => abort.abort();
  }, [tenant, revision, locale, period, dateFrom, dateTo, invalidRange]);
  const data = analysis?.tenant === tenant && analysis?.revision === revision ? analysis.data : null;
  const number = (value: number | null | undefined) => typeof value === "number" && Number.isFinite(value) ? new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(value) : "—";

  const [campaignPrompt, setCampaignPrompt] = useState("");
  const [generating, setGenerating] = useState(false);
  const [generatedCampaign, setGeneratedCampaign] = useState<{ content: string; provider: string } | null>(null);

  const [generationError, setGenerationError] = useState("");
  const [showAdsConnectors, setShowAdsConnectors] = useState(false);
  const [adsPeriod, setAdsPeriod] = useState<"7d" | "30d" | "90d">("30d");
  const [adsStatus, setAdsStatus] = useState<Record<string, AdsProviderStatus> | null>(null);
  const [adsPerformance, setAdsPerformance] = useState<AdsPerformance | null>(null);
  const [connectingProvider, setConnectingProvider] = useState<string | null>(null);

  useEffect(() => {
    if (!tenant || !showAdsConnectors) return;
    const abort = new AbortController();
    void isAnyModuleActive(["marketing"]).then((active) => {
      if (!active || abort.signal.aborted) return;
      void apiFetch("/api/v1/ads/status", { signal: abort.signal })
        .then(r => r.ok ? r.json() : null)
        .then(d => { if (d && !abort.signal.aborted) setAdsStatus(d); })
        .catch(() => {});

      void apiFetch(`/api/v1/ads/performance/summary?period=${adsPeriod}`, { signal: abort.signal })
        .then(r => r.ok ? r.json() : null)
        .then(d => { if (d && !abort.signal.aborted) setAdsPerformance(d); })
        .catch(() => {});
    });

    return () => abort.abort();
  }, [tenant, showAdsConnectors, adsPeriod]);

  const handleConnect = async (provider: "google" | "meta") => {
    setConnectingProvider(provider);
    try {
      const endpoint = provider === "google" ? "/api/v1/ads/google/auth-url" : "/api/v1/ads/meta/auth-url";
      const resp = await apiFetch(endpoint);
      const res = await resp.json();
      if (res?.auth_url) {
        window.location.href = res.auth_url;
      }
    } catch {
      void apiFetch("/api/v1/ads/status").then(r => r.json()).then(setAdsStatus).catch(() => {});
    } finally {
      setConnectingProvider(null);
    }
  };

  const handleDisconnect = async (provider: "google" | "meta") => {
    try {
      const endpoint = provider === "google" ? "/api/v1/ads/google/disconnect" : "/api/v1/ads/meta/disconnect";
      await apiFetch(endpoint, { method: "POST" });
      const statusResp = await apiFetch("/api/v1/ads/status");
      setAdsStatus(await statusResp.json());
      const perfResp = await apiFetch("/api/v1/ads/performance/summary");
      setAdsPerformance(await perfResp.json());
    } catch {
      // ignore
    }
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!campaignPrompt.trim() || invalidRange) return;
    const requestContext = contextRef.current;
    setGenerating(true);
    setGenerationError("");
    setGeneratedCampaign(null);
    try {
      const response = await apiFetch("/api/v1/media/generations?module=marketing", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: campaignPrompt, kind: "marketing_text", period, ...(period === "custom" ? { date_from: dateFrom, date_to: dateTo } : {}) }),
      });
      const payload: unknown = await response.json();
      if (!payload || typeof payload !== "object" ||
          !("output_text" in payload) || typeof payload.output_text !== "string" ||
          !payload.output_text.trim()) throw new Error("Invalid generation response");
      if (contextRef.current !== requestContext) return;
      window.dispatchEvent(new Event("avenqo:ai-credits-updated"));
      setGeneratedCampaign({ content: payload.output_text,
        provider: "provider" in payload && typeof payload.provider === "string" ? payload.provider : "" });
    } catch (error) {
      if (contextRef.current !== requestContext) return;
      const fr = locale.startsWith("fr");
      setGenerationError(error instanceof ApiRequestError && error.status === 403
        ? (fr ? "Accès refusé. Vérifiez les permissions et l’activation de Marketing IA dans Mes modules." : "Access denied. Check permissions and Marketing AI activation in My modules.")
        : error instanceof ApiRequestError && error.status === 401
        ? (fr ? "Votre session a expiré. Reconnectez-vous." : "Your session expired. Sign in again.")
        : error instanceof ApiRequestError && error.status === 402
        ? (fr ? "Vérifiez votre abonnement et votre solde de crédits IA." : "Check your subscription and AI credit balance.")
        : (fr ? "La génération a échoué. Réessayez ou vérifiez la disponibilité du service IA." : "Generation failed. Retry or check AI service availability."));
    } finally {
      if (contextRef.current === requestContext) setGenerating(false);
    }
  };

  const formatSegmentLabel = (raw: string) => {
    if (!locale.startsWith("fr")) {
      const enMap: Record<string, string> = {
        high_value: "VIP / High Value",
        vip: "VIP / High Value",
        new: "New Customers",
        loyal: "Loyal Customers",
        dormant: "Inactive / Dormant",
        regular: "Regular Customers",
      };
      return enMap[raw] || raw;
    }
    const frMap: Record<string, string> = {
      high_value: "Clients VIP / Valeur élevée",
      vip: "Clients VIP / Valeur élevée",
      new: "Nouveaux clients",
      loyal: "Clients fidèles",
      dormant: "Inactifs",
      regular: "Clients réguliers",
    };
    return frMap[raw] || raw;
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-200/80 dark:border-white/[0.08]">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-xl bg-purple-50 dark:bg-purple-950/40 text-purple-600 dark:text-purple-400">
            <Megaphone size={22} />
          </div>
          <div>
            <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900 dark:text-[#F4F7FB]">
              {t.navigation.marketingAi}
            </h1>
            <p className="mt-0.5 text-xs text-slate-500 dark:text-[#94A3B8]">
              {company.businessRecommendationsDescription}
            </p>
          </div>
        </div>

        <Link
          href="/connections"
          className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] text-white text-xs font-semibold shadow-xs transition-colors self-start sm:self-auto"
        >
          <Plug size={14} />
          <span>{company.connectionsSynchronizedSource}</span>
        </Link>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm">{locale.startsWith("fr") ? "Période des indicateurs" : "Metrics period"}
          <select aria-label={locale.startsWith("fr") ? "Période des indicateurs" : "Metrics period"} value={period} onChange={e => setPeriod(e.target.value)} className="ml-2 rounded-lg border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-white">
            <option value="all">{locale.startsWith("fr") ? "Tout l’historique" : "All history"}</option>
            <option value="last_30_days">{locale.startsWith("fr") ? "30 derniers jours" : "Last 30 days"}</option>
            <option value="custom">{locale.startsWith("fr") ? "Dates personnalisées" : "Custom dates"}</option>
          </select>
        </label>
        {period === "custom" && <><label className="text-sm">{locale.startsWith("fr") ? "Du" : "From"}<input aria-label="Date de début" type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)} className="ml-2 rounded-lg border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-white" /></label>
          <label className="text-sm">{locale.startsWith("fr") ? "Au" : "To"}<input aria-label="Date de fin" type="date" value={dateTo} onChange={e => setDateTo(e.target.value)} className="ml-2 rounded-lg border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-white" /></label></>}
      </div>
      {invalidRange && <p role="alert" className="text-sm text-rose-600">{locale.startsWith("fr") ? "Choisissez une période valide." : "Choose a valid date range."}</p>}
      {analysisError && <p role="alert" className="text-sm text-rose-600">{analysisError}</p>}
      <p role="status" className="text-xs text-slate-500">{data ? (data.available
        ? `${data.source_context?.name || (locale.startsWith("fr") ? "Source sélectionnée" : "Selected source")} · ${locale.startsWith("fr") ? "Données de la période sélectionnée" : "Selected period data"}`
        : company.analyticsUnavailable) : (analysisError || (locale.startsWith("fr") ? "Chargement de l’analyse…" : "Loading analysis…"))}</p>
      {data?.available && (
        <p className="rounded-xl border border-purple-200 bg-purple-50 px-3 py-2 text-xs text-purple-900 dark:border-purple-900 dark:bg-purple-950/40 dark:text-purple-100">
          {locale.startsWith("fr")
            ? `Ces chiffres viennent du fichier « ${data.source_context?.name || "source sélectionnée"} ». Ils ne sont pas les clients du CRM.`
            : `These figures come from “${data.source_context?.name || "the selected source"}”. They are not the CRM clients.`}
        </p>
      )}
      {/* KPI Cards */}
      <HorizontalScroller>
      <div className="flex w-max gap-4">
        <div className="w-[260px] shrink-0 p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500 dark:text-[#94A3B8]">
            <span>{locale.startsWith("fr") ? "Clients identifiés (historique)" : "Identified customers (history)"}</span>
            <Users size={16} className="text-blue-500" />
          </div>
          <div className="text-2xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-2">
            {number(data?.summary?.total_customers)}
          </div>
          <div className="text-[11px] text-slate-400 dark:text-slate-500 mt-1">
            {data?.available ? (locale.startsWith("fr") ? `Fichier « ${data.source_context?.name || "source sélectionnée"} », pas les clients du CRM` : `File “${data.source_context?.name || "selected source"}”, not the CRM clients`) : company.analyticsUnavailable}
          </div>
        </div>

        <div className="w-[260px] shrink-0 p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500 dark:text-[#94A3B8]">
            <span>{locale.startsWith("fr") ? "Nouveaux clients sur la période" : "New customers in period"}</span>
            <Megaphone size={16} className="text-purple-500" />
          </div>
          <div className="text-2xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-2">
            {number(data?.summary?.new_customers)}
          </div>
          <div className="text-[11px] text-slate-400 dark:text-slate-500 mt-1">
            {data?.available ? (locale.startsWith("fr") ? `Fichier « ${data.source_context?.name || "source sélectionnée"} », pas les clients du CRM` : `File “${data.source_context?.name || "selected source"}”, not the CRM clients`) : company.analyticsUnavailable}
          </div>
        </div>

        <div className="w-[260px] shrink-0 p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500 dark:text-[#94A3B8]">
            <span>{company.customersFrequency} · {locale.startsWith("fr") ? "historique" : "history"}</span>
            <Target size={16} className="text-emerald-500" />
          </div>
          <div className="text-2xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-2">
            {number(data?.summary?.purchase_frequency)}
          </div>
          <div className="text-[11px] text-slate-400 dark:text-slate-500 mt-1">
            {data?.available ? (locale.startsWith("fr") ? `Fichier « ${data.source_context?.name || "source sélectionnée"} », pas les clients du CRM` : `File “${data.source_context?.name || "selected source"}”, not the CRM clients`) : company.analyticsUnavailable}
          </div>
        </div>

        <div className="w-[260px] shrink-0 p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500 dark:text-[#94A3B8]">
            <span>{company.customersAverageValue} · {locale.startsWith("fr") ? "historique" : "history"}</span>
            <TrendingUp size={16} className="text-amber-500" />
          </div>
          <div className="text-2xl font-extrabold text-slate-900 dark:text-[#F4F7FB] mt-2">
            {number(data?.summary?.average_customer_value)} {data?.summary?.average_customer_value != null ? data.currency : ""}
          </div>
          <div className="text-[11px] text-slate-400 dark:text-slate-500 mt-1">
            {data?.available ? (locale.startsWith("fr") ? `Fichier « ${data.source_context?.name || "source sélectionnée"} », pas les clients du CRM` : `File “${data.source_context?.name || "selected source"}”, not the CRM clients`) : company.analyticsUnavailable}
          </div>
        </div>
      </div>
      </HorizontalScroller>

      {/* AI Campaign Generator */}
      <div className="p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-4">
        <div className="flex items-center gap-2">
          <Sparkles className="text-[#0076FF] dark:text-[#00D4FF]" size={18} />
          <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
            {t.copilot.title}
          </h2>
        </div>
        <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
          {t.copilot.subtitle}
        </p>

        <form onSubmit={handleGenerate} className="space-y-3">
          <div className="relative">
            <textarea
              value={campaignPrompt}
              onChange={(e) => setCampaignPrompt(e.target.value)}
              placeholder={t.copilot.inputPlaceholder}
              className="w-full p-3.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200 dark:border-white/[0.08] text-xs text-slate-800 dark:text-white placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-[#0076FF] min-h-[90px]"
            />
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={generating || !campaignPrompt.trim() || invalidRange}
              className="flex items-center gap-2 px-4 py-2 rounded-xl bg-[#0076FF] hover:bg-[#005bd3] disabled:opacity-50 text-white text-xs font-semibold shadow-xs transition-colors cursor-pointer"
            >
              <Send size={13} className={generating ? "animate-spin" : ""} />
              <span>{generating ? t.copilot.statusThinking : t.copilot.sendButton}</span>
            </button>
          </div>
        </form>

        {generationError && <div role="alert" className="rounded-xl border border-rose-300 p-3 text-sm text-rose-700 dark:text-rose-300">
          <p>{generationError}</p><Link href="/workspace/modules" className="underline">{locale.startsWith("fr") ? "Mes modules" : "My modules"}</Link>
        </div>}
        {generatedCampaign && (
          <div className="mt-4 p-4 rounded-xl bg-blue-50/50 dark:bg-[#111D3D]/60 border border-blue-100 dark:border-blue-900/40 space-y-3 animate-in fade-in">
            <p className="text-xs font-bold text-slate-900 dark:text-white">
              {generatedCampaign.provider === "prompt_draft"
                ? (locale.startsWith("fr") ? "Brouillon basé sur votre consigne" : "Draft based on your prompt")
                : (locale.startsWith("fr") ? "Brouillon" : "Draft")}
            </p>
            <div className="p-3 rounded-lg bg-white dark:bg-[#0B132B] border border-slate-200/60 dark:border-white/[0.08] text-xs font-mono whitespace-pre-line text-slate-700 dark:text-slate-300">
              {generatedCampaign.content}
            </div>
            <p className="text-[11px] text-slate-500">{marketing.activationHint}</p>
            <button type="button" className="text-[11px] font-semibold underline">
              {marketing.activate}
            </button>
          </div>
        )}
      </div>

      {/* Segments Overview */}
      <div className="p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-4">
        <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
          {company.customersSegment}
        </h2>
        <p className="text-xs text-slate-500">{locale.startsWith("fr") ? `Segments du fichier « ${data?.source_context?.name || "source sélectionnée"} », pas des clients du CRM.` : `Segments from “${data?.source_context?.name || "the selected source"}”, not the CRM clients.`}</p>
        <label className="text-sm">{locale.startsWith("fr") ? "Afficher un segment" : "Show a segment"}
          <select aria-label="Afficher un segment" value={segmentFilter} onChange={e => setSegmentFilter(e.target.value)} className="ml-2 rounded-lg border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-white">
            <option value="">{locale.startsWith("fr") ? "Tous les segments" : "All segments"}</option>
            {data?.segments.map(segment => (
              <option key={segment.label} value={segment.label}>
                {formatSegmentLabel(segment.label)}
              </option>
            ))}
          </select>
        </label>
        {data?.available && data.segments.length ? (
          <HorizontalScroller>
          <ul className="flex w-max gap-3">
            {data.segments.filter(segment => !segmentFilter || segment.label === segmentFilter).map(segment => (
              <li key={segment.label} className="w-[240px] shrink-0 rounded-xl border p-4">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-800 dark:text-slate-200">{formatSegmentLabel(segment.label)}</span>
                  <strong>{number(segment.count)}</strong>
                </div>
                <div role="img" aria-label={`${segment.label}: ${segment.count} / ${data.segments.reduce((total, item) => total + item.count, 0)}`} className="mt-3 h-3 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                  <div className="h-full rounded-full bg-blue-500" style={{ width: `${Math.min(100, Math.max(0, segment.count / Math.max(1, data.segments.reduce((total, item) => total + item.count, 0)) * 100))}%` }} />
                </div>
              </li>
            ))}
          </ul>
          </HorizontalScroller>
        )
          : <p className="text-sm text-slate-500">{company.analyticsUnavailable}</p>}
      </div>

      {/* Advertising Connectors (Google Ads & Meta Ads) */}
      <div className="p-6 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] shadow-xs space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/40 text-[#0076FF] dark:text-[#00D4FF]">
              <BarChart2 size={20} />
            </div>
            <div>
              <h2 className="text-base font-extrabold text-slate-900 dark:text-[#F4F7FB]">
                {locale.startsWith("fr") ? "Connecteurs Publicitaires (Google Ads & Meta Ads)" : "Advertising Connectors (Google Ads & Meta Ads)"}
              </h2>
              <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
                {locale.startsWith("fr")
                  ? "Lecture sécurisée des dépenses, campagnes, impressions, clics et ROAS. Aucune modification payante automatique."
                  : "Secure read-only tracking of spend, campaigns, impressions, clicks and ROAS. Zero automated paid mutations."}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <div className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-50 dark:bg-emerald-950/40 text-emerald-600 dark:text-emerald-400 text-xs font-semibold">
              <ShieldCheck size={14} />
              <span>{locale.startsWith("fr") ? "Lecture Seule Garantie" : "Guaranteed Read-Only"}</span>
            </div>
            <button
              type="button"
              onClick={() => setShowAdsConnectors(prev => !prev)}
              className="px-3 py-1.5 rounded-xl border border-slate-300 dark:border-white/10 hover:bg-slate-100 dark:hover:bg-white/5 text-xs font-semibold text-slate-700 dark:text-slate-200 cursor-pointer"
            >
              {showAdsConnectors
                ? (locale.startsWith("fr") ? "Masquer les canaux" : "Hide channels")
                : (locale.startsWith("fr") ? "Afficher les canaux" : "Show channels")}
            </button>
          </div>
        </div>

        {/* Connectors Status Cards */}
        {showAdsConnectors && (
          <>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {/* Google Ads Card */}
          <div className="p-4 rounded-xl border border-slate-200 dark:border-white/[0.08] bg-slate-50/50 dark:bg-[#111D3D]/50 flex flex-col justify-between space-y-3">
            <div className="flex items-start justify-between">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <span>Google Ads</span>
                  {adsStatus?.google_ads?.connected ? (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-100 text-emerald-800 dark:bg-emerald-900/60 dark:text-emerald-200">
                      {locale.startsWith("fr") ? "Connecté" : "Connected"}
                    </span>
                  ) : adsStatus?.google_ads?.configured ? (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-100 text-amber-800 dark:bg-amber-900/60 dark:text-amber-200">
                      {locale.startsWith("fr") ? "Prêt à connecter" : "Ready to connect"}
                    </span>
                  ) : (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                      {locale.startsWith("fr") ? "Non configuré (BLOCKED)" : "Not configured (BLOCKED)"}
                    </span>
                  )}
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  {adsStatus?.google_ads?.connected
                    ? `${locale.startsWith("fr") ? "Compte" : "Account"}: ${adsStatus.google_ads.external_account_id}`
                    : adsStatus?.google_ads?.setup_instructions || (locale.startsWith("fr") ? "Synchronisation des campagnes de recherche et display." : "Search and display campaigns synchronization.")}
                </p>
              </div>
            </div>

            <div className="pt-2 border-t border-slate-200/60 dark:border-white/[0.05] flex justify-end">
              {adsStatus?.google_ads?.connected ? (
                <button
                  type="button"
                  onClick={() => handleDisconnect("google")}
                  className="px-3 py-1.5 rounded-lg border border-rose-300 text-rose-600 hover:bg-rose-50 dark:border-rose-900/60 dark:text-rose-400 text-xs font-semibold cursor-pointer"
                >
                  {locale.startsWith("fr") ? "Déconnecter" : "Disconnect"}
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!adsStatus?.google_ads?.configured || connectingProvider === "google"}
                  onClick={() => handleConnect("google")}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#0076FF] hover:bg-[#005bd3] disabled:opacity-40 text-white text-xs font-semibold cursor-pointer"
                >
                  <Link2 size={13} />
                  <span>{connectingProvider === "google" ? (locale.startsWith("fr") ? "Connexion…" : "Connecting…") : (locale.startsWith("fr") ? "Connecter Google Ads" : "Connect Google Ads")}</span>
                </button>
              )}
            </div>
          </div>

          {/* Meta Ads Card */}
          <div className="p-4 rounded-xl border border-slate-200 dark:border-white/[0.08] bg-slate-50/50 dark:bg-[#111D3D]/50 flex flex-col justify-between space-y-3">
            <div className="flex items-start justify-between">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <span>Meta Ads (Facebook & Instagram)</span>
                  {adsStatus?.meta_ads?.connected ? (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-100 text-emerald-800 dark:bg-emerald-900/60 dark:text-emerald-200">
                      {locale.startsWith("fr") ? "Connecté" : "Connected"}
                    </span>
                  ) : adsStatus?.meta_ads?.configured ? (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-100 text-amber-800 dark:bg-amber-900/60 dark:text-amber-200">
                      {locale.startsWith("fr") ? "Prêt à connecter" : "Ready to connect"}
                    </span>
                  ) : (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                      {locale.startsWith("fr") ? "Non configuré (BLOCKED)" : "Not configured (BLOCKED)"}
                    </span>
                  )}
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  {adsStatus?.meta_ads?.connected
                    ? `${locale.startsWith("fr") ? "Compte" : "Account"}: ${adsStatus.meta_ads.external_account_id}`
                    : adsStatus?.meta_ads?.setup_instructions || (locale.startsWith("fr") ? "Synchronisation des campagnes et insights Instagram / Facebook." : "Instagram / Facebook campaigns and insights synchronization.")}
                </p>
              </div>
            </div>

            <div className="pt-2 border-t border-slate-200/60 dark:border-white/[0.05] flex justify-end">
              {adsStatus?.meta_ads?.connected ? (
                <button
                  type="button"
                  onClick={() => handleDisconnect("meta")}
                  className="px-3 py-1.5 rounded-lg border border-rose-300 text-rose-600 hover:bg-rose-50 dark:border-rose-900/60 dark:text-rose-400 text-xs font-semibold cursor-pointer"
                >
                  {locale.startsWith("fr") ? "Déconnecter" : "Disconnect"}
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!adsStatus?.meta_ads?.configured || connectingProvider === "meta"}
                  onClick={() => handleConnect("meta")}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#0076FF] hover:bg-[#005bd3] disabled:opacity-40 text-white text-xs font-semibold cursor-pointer"
                >
                  <Link2 size={13} />
                  <span>{connectingProvider === "meta" ? (locale.startsWith("fr") ? "Connexion…" : "Connecting…") : (locale.startsWith("fr") ? "Connecter Meta Ads" : "Connect Meta Ads")}</span>
                </button>
              )}
            </div>
          </div>
        </div>

        {/* Live Ads Performance Summary if available */}
        {adsPerformance && adsPerformance.campaigns_count > 0 && (
          <div className="pt-4 border-t border-slate-200/60 dark:border-white/[0.08] space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                {locale.startsWith("fr") ? "Performance Publicitaire Consolidée" : "Consolidated Ads Performance"}
              </h3>
              <div className="flex items-center gap-1.5 p-1 rounded-xl bg-slate-100 dark:bg-white/5 border border-slate-200 dark:border-white/10 text-xs">
                {(["7d", "30d", "90d"] as const).map(p => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setAdsPeriod(p)}
                    className={`px-2.5 py-1 rounded-lg font-semibold transition-colors cursor-pointer ${
                      adsPeriod === p
                        ? "bg-white dark:bg-[#0076FF] text-slate-900 dark:text-white shadow-xs"
                        : "text-slate-500 hover:text-slate-900 dark:hover:text-white"
                    }`}
                  >
                    {p === "7d" ? "7j" : p === "30d" ? "30j" : "90j"}
                  </button>
                ))}
              </div>
            </div>

            {adsPerformance.currency_aggregation_blocked && (
              <div className="p-3 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-900/60 flex items-start gap-2.5 text-xs text-amber-800 dark:text-amber-200">
                <AlertCircle size={16} className="shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
                <div>
                  <span className="font-bold">{locale.startsWith("fr") ? "Devises multiples détectées :" : "Multiple currencies detected:"} </span>
                  {locale.startsWith("fr")
                    ? "Les comptes publicitaires utilisent des devises distinctes sans conversion certifiée. Les totaux monétaires sont ventilés par plateforme pour garantir l'exactitude financière."
                    : "Ad accounts use distinct currencies without certified conversion. Monetary totals are split per platform to guarantee financial accuracy."}
                </div>
              </div>
            )}

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200 dark:border-white/[0.08]">
                <div className="text-[11px] text-slate-500">{locale.startsWith("fr") ? "Dépenses (CAD)" : "Spend (CAD)"}</div>
                <div className="text-lg font-extrabold text-slate-900 dark:text-white mt-1">
                  {adsPerformance.total_spend_cad !== null ? `${number(adsPerformance.total_spend_cad)} CAD` : "N/A (Multi)"}
                </div>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200 dark:border-white/[0.08]">
                <div className="text-[11px] text-slate-500">{locale.startsWith("fr") ? "Impressions" : "Impressions"}</div>
                <div className="text-lg font-extrabold text-slate-900 dark:text-white mt-1">
                  {number(adsPerformance.total_impressions)}
                </div>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200 dark:border-white/[0.08]">
                <div className="text-[11px] text-slate-500">{locale.startsWith("fr") ? "Clics" : "Clicks"}</div>
                <div className="text-lg font-extrabold text-slate-900 dark:text-white mt-1">
                  {number(adsPerformance.total_clicks)} ({adsPerformance.average_ctr}%)
                </div>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D] border border-slate-200 dark:border-white/[0.08]">
                <div className="text-[11px] text-slate-500">{locale.startsWith("fr") ? "Conversions" : "Conversions"}</div>
                <div className="text-lg font-extrabold text-slate-900 dark:text-white mt-1">
                  {number(adsPerformance.total_conversions)}
                </div>
              </div>
            </div>

            {adsPerformance.exchange_rates_applied && adsPerformance.exchange_rates_applied.length > 0 && (
              <div className="text-[11px] text-slate-400 italic">
                {locale.startsWith("fr") ? "Conversion de change : " : "Foreign exchange: "}
                {adsPerformance.exchange_rates_applied.map(fx => `1 ${fx.from_currency} = ${fx.rate} ${fx.to_currency} (${fx.source}, ${fx.date})`).join(" ; ")}
              </div>
            )}
          </div>
        )}
        </>
        )}
      </div>

      {/* Plateformes Médias & Marketing — statuts honnêtes sans aucune dépense ni publication automatique */}
      <section className="rounded-2xl border border-cyan-400/20 bg-white p-5 dark:bg-[#08172c] space-y-3" aria-label={locale.startsWith("fr") ? "Plateformes médias et marketing" : "Media and marketing platforms"}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">
              {locale.startsWith("fr") ? "Plateformes Médias & Marketing" : "Media & Marketing Platforms"}
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {locale.startsWith("fr")
                ? "ROAS et CPA calculés uniquement si l’attribution est démontrée. Aucune publication ni dépense sans votre autorisation."
                : "ROAS and CPA are computed only with proven attribution. No posting or ad spend without your approval."}
            </p>
          </div>
          <Link href="/integrations" className="text-xs font-semibold text-cyan-600 hover:underline dark:text-cyan-300">
            {locale.startsWith("fr") ? "Voir les connecteurs" : "View connectors"}
          </Link>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2 text-xs">
          {[
            ["Meta (FB / IG)", locale.startsWith("fr") ? "Configurable" : "Configurable"],
            ["Google Ads", locale.startsWith("fr") ? "Configurable" : "Configurable"],
            ["Google Analytics", locale.startsWith("fr") ? "En développement" : "In development"],
            ["YouTube", locale.startsWith("fr") ? "En développement" : "In development"],
            ["TikTok", locale.startsWith("fr") ? "En développement" : "In development"],
            ["LinkedIn", locale.startsWith("fr") ? "En développement" : "In development"],
            ["Pinterest", locale.startsWith("fr") ? "En développement" : "In development"],
            ["Snapchat", locale.startsWith("fr") ? "Partenaire requis" : "Partner required"],
            ["X", locale.startsWith("fr") ? "Partenaire requis" : "Partner required"],
          ].map(([name, statusLabel]) => (
            <div key={name} className="rounded-xl border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-slate-950/70 px-3 py-2 flex items-center justify-between gap-2">
              <span className="font-semibold text-slate-900 dark:text-white truncate">{name}</span>
              <span className="text-[10px] text-slate-500 dark:text-slate-400 shrink-0">{statusLabel}</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
