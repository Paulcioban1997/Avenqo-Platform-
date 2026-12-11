"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import {
  DollarSign,
  ShoppingCart,
  Users,
  TrendingUp,
  Percent,
  Sparkles,
  Calendar,
  RefreshCw,
  ArrowRight,
  ShieldCheck,
  AlertCircle,
  MapPin,
  PieChart as PieIcon,
  SlidersHorizontal,
  BarChart3,
} from "lucide-react";
import { AvenqoCard, StatusBadge } from "@/components/ui/avenqo-card";
import { SectorEmptyGuidance, type SectorGuidance } from "@/components/dashboard/sector-empty-guidance";
import { KPISkeleton, ChartSkeleton, AIInsightSkeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/status-states";
import { useLocale } from "@/lib/i18n/locale-context";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { useSession } from "@/lib/session-context";
import { dashboardMatchesSelection } from "@/lib/dashboard-source-scope";
import { useWorkspacePreference, isPreferenceString } from "@/lib/use-workspace-preference";
import { RequestFailure } from "@/components/ui/request-failure";
import { HorizontalScroller } from "@/components/shell/horizontal-scroller";
import { DisplayAmount } from "@/components/common/display-amount";
import { LiveDashboardPanel } from "@/components/dashboard/live-dashboard-panel";
import { getLiveBiCopy } from "@/lib/i18n/live-bi-copy";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import {
  DynamicKpiTile,
  KpiLibraryDrawer,
  type DynamicKpiItem,
  type KpiPresetOption,
} from "@/components/common/kpi-library-drawer";
import { getAuthHeaders } from "@/lib/api-headers";

export interface DashboardViewProps {
  historicalOnly?: boolean;
  tenantName?: string;
  userName?: string;
}

interface DashboardKPI {
  key: string;
  value: number | null;
  previous_value?: number | null;
  change_percent?: number | null;
  currency?: string | null;
  available: boolean;
}

interface DashboardPriority {
  id: string;
  type?: string;
  title: string;
  explanation: string;
  suggested_action: string;
  severity: string;
  source_capability: string;
  evidence?: { product_name?: string; change_percent?: number };
}

interface DashboardTrendPoint {
  period: string;
  revenue: number;
  orders: number;
}

interface DashboardSplitItem {
  label: string;
  revenue: number;
  orders: number;
  share: number;
}

interface DashboardSplit {
  available: boolean;
  reason?: string | null;
  items: DashboardSplitItem[];
}

interface DashboardConversion {
  available: boolean;
  reason?: string | null;
  value: number | null;
  type?: string | null;
  basis?: string | null;
  label?: string | null;
}

type DateRangeMode = "all" | "7d" | "30d" | "quarter" | "dataset_30d" | "custom";
const isHistoricalPeriod = (value: unknown): value is DateRangeMode => typeof value === "string" && ["all", "7d", "30d", "quarter", "dataset_30d", "custom"].includes(value);

const RETAIL_KPI_KEYS = new Set([
  "revenue",
  "orders",
  "customers",
  "average_order_value",
  "aov",
  "revenue_growth",
  "active_customers",
  "profit_total",
  "profit_margin",
  "repeat_purchase_rate",
  "ecommerce_conversion_rate",
  "new_customers",
  "returning_customers",
  "clv_historical",
  "top_profitable_products",
  "loss_making_products",
  "revenue_concentration",
  "return_rate",
  "inventory_turnover",
  "goals_vs_actuals",
  "sales_forecast",
  "ai_opportunities",
  "sales_count",
  "products",
]);

const RETAIL_LABEL = /\b(sales?|orders?|products?|ventes?|commandes?|produits?|panier)\b/i;

function isRetailKpi(item: { key: string; label_fr?: string; label_en?: string }): boolean {
  if (RETAIL_KPI_KEYS.has(item.key)) return true;
  return RETAIL_LABEL.test(`${item.label_fr || ""} ${item.label_en || ""}`);
}

function resolveIntlLocale(locale: string): string {
  if (!locale) return "fr-CA";
  if (locale === "fr") return "fr-CA";
  if (locale === "en") return "en-CA";
  return locale;
}

function iconForKpi(key: string): React.ReactNode {
  if (key === "revenue" || key === "profit_total" || key === "average_order_value" || key === "clv_historical" || key === "sales_forecast") {
    return <DollarSign className="w-4 h-4" />;
  }
  if (key === "orders" || key === "top_profitable_products" || key === "loss_making_products") {
    return <ShoppingCart className="w-4 h-4" />;
  }
  if (key === "active_customers" || key === "new_customers" || key === "returning_customers") {
    return <Users className="w-4 h-4" />;
  }
  if (
    key === "profit_margin" ||
    key === "repeat_purchase_rate" ||
    key === "lead_conversion_rate" ||
    key === "ecommerce_conversion_rate" ||
    key === "revenue_concentration" ||
    key === "return_rate" ||
    key === "goals_vs_actuals"
  ) {
    return <Percent className="w-4 h-4" />;
  }
  if (key === "revenue_growth") {
    return <TrendingUp className="w-4 h-4" />;
  }
  return <BarChart3 className="w-4 h-4" />;
}

export function DashboardView({
  tenantName = "",
  userName = "",
  historicalOnly = false,
}: DashboardViewProps) {
  const { locale } = useLocale();
  const session = useSession();
  const preferenceKey = (filter: string) => session.identity ? `avenqo:history:${session.identity.company.id}:${session.identity.user.id}:${filter}` : null;
  const isFr = locale.toLowerCase().startsWith("fr");
  const intlLocale = resolveIntlLocale(locale);
  const t = getAppTranslations(locale);
  const application = getApplicationCatalog(locale);
  const company = application.company;
  const phase4d = application.phase4d;
  const dashboardHome = application.dashboardHome;
  const [greeting, setGreeting] = useState(t.dashboard.greetingMorning);

  // First visit covers all data; later visits restore this tenant/user history preference.
  const [viewMode, setViewMode] = useState<"classic" | "live">("classic");
  const liveCopy = getLiveBiCopy(locale);
  const [dateRange, setDateRange] = useWorkspacePreference(preferenceKey("period"), "all", isHistoricalPeriod);
  const [customFrom, setCustomFrom] = useWorkspacePreference(preferenceKey("from"), "", isPreferenceString);
  const [customTo, setCustomTo] = useWorkspacePreference(preferenceKey("to"), "", isPreferenceString);

  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<ApiRequestError | null>(null);
  const [kpis, setKpis] = useState<Record<string, DashboardKPI>>({});
  const [visibleDynamicKpis, setVisibleDynamicKpis] = useState<DynamicKpiItem[] | null>(null);
  const [kpiLibrary, setKpiLibrary] = useState<DynamicKpiItem[]>([]);
  const [kpiPresets, setKpiPresets] = useState<KpiPresetOption[]>([]);
  const [currentPreset, setCurrentPreset] = useState<string>("default");
  const [dataDateSpan, setDataDateSpan] = useState<{ min_date?: string | null; max_date?: string | null }>({});
  const [kpiDrawerOpen, setKpiDrawerOpen] = useState(false);

  const [priorities, setPriorities] = useState<DashboardPriority[]>([]);
  const [trendPoints, setTrendPoints] = useState<DashboardTrendPoint[]>([]);
  const [categorySplit, setCategorySplit] = useState<DashboardSplit>({ available: false, items: [] });
  const [regionalSplit, setRegionalSplit] = useState<DashboardSplit>({ available: false, items: [] });
  const [conversion, setConversion] = useState<DashboardConversion>({ available: false, value: null });
  const [currency, setCurrency] = useState("CAD");
  const [selectedTrendIdx, setSelectedTrendIdx] = useState<number | null>(null);
  const [calendarReconnectNeeded, setCalendarReconnectNeeded] = useState(false);
  const [retailMetrics, setRetailMetrics] = useState<boolean | null>(null);
  const [sectorGuidance, setSectorGuidance] = useState<SectorGuidance | null>(null);
  const [sourceScopeMode, setSourceScopeMode] = useState<string | null>(null);
  const [sourceScopeLabel, setSourceScopeLabel] = useState<string | null>(null);

  const loadRevision = useRef(0);
  const selectedSource = useRef(session.sourceContext);
  useEffect(() => {
    selectedSource.current = session.sourceContext;
  }, [session.sourceContext]);
  const userFirstName = session.identity?.user.first_name ?? userName;
  const currentTenant = session.identity?.company.name ?? tenantName;
  const canSaveOrgKpis = Boolean(
    session.identity?.user.is_platform_admin ||
    session.identity?.user.role === "owner" ||
    session.identity?.user.role === "admin" ||
    session.identity?.user.permissions?.includes("modules:manage")
  );

  useEffect(() => {
    const hour = new Date().getHours();
    setGreeting(
      hour < 12
        ? t.dashboard.greetingMorning
        : hour < 18
          ? t.dashboard.greetingAfternoon
          : t.dashboard.greetingEvening,
    );
  }, [t.dashboard.greetingAfternoon, t.dashboard.greetingEvening, t.dashboard.greetingMorning]);

  // Explicit navigation click to Dashboard resets period to "all" without resetting during in-page interaction
  useEffect(() => {
    const resetOnNav = () => {
      setDateRange((prev) => (prev === "all" ? prev : "all"));
    };
    window.addEventListener("avenqo:dashboard-nav-reset", resetOnNav);
    return () => window.removeEventListener("avenqo:dashboard-nav-reset", resetOnNav);
  }, []);

  const fetchDashboardData = useCallback(async () => {
    if (dateRange === "custom" && (!customFrom || !customTo || customFrom > customTo)) {
      return;
    }
    const revision = ++loadRevision.current;
    setIsLoading(true);
    setError(null);
    setKpis({});
    setVisibleDynamicKpis(null);
    setPriorities([]);
    setTrendPoints([]);
    setSelectedTrendIdx(null);
    setCategorySplit({ available: false, items: [] });
    setRegionalSplit({ available: false, items: [] });
    setConversion({ available: false, value: null });
    setRetailMetrics(null);
    setSourceScopeMode(null);
    try {
      const headers = getAuthHeaders();
      void apiFetch("/api/v1/crm/calendar/connection", { headers })
        .then(async (cRes) => {
          if (!cRes.ok) return;
          const cData = await cRes.json();
          const isStaleToken = Boolean(
            cData.requires_reconnect ||
            (!cData.connected && cData.provider === "google") ||
            cData.sync_status === "error" ||
            cData.sync_status === "revoked" ||
            (cData.last_synced_at && (Date.now() - new Date(cData.last_synced_at).getTime()) >= 6 * 86400000)
          );
          setCalendarReconnectNeeded(isStaleToken);
        })
        .catch(() => {});

      const periodKey = {
        all: "all",
        "7d": "last_7_days",
        "30d": "last_30_days",
        quarter: "current_quarter",
        dataset_30d: "dataset_last_30_days",
        custom: "custom",
      }[dateRange];

      const query =
        dateRange === "custom"
          ? `/api/v1/dashboard?period=custom&date_from=${encodeURIComponent(customFrom)}&date_to=${encodeURIComponent(customTo)}`
          : `/api/v1/dashboard?period=${periodKey}`;

      let res = await apiFetch(query, { headers });
      let data = res.ok ? await res.json() : null;
      if (revision !== loadRevision.current) return;
      if (data && !dashboardMatchesSelection(data.source_scope, selectedSource.current)) {
        res = await apiFetch(query, { headers });
        data = res.ok ? await res.json() : null;
        if (revision !== loadRevision.current) return;
      }

      if (res.ok && data) {
        setSourceScopeMode(typeof data.source_scope?.mode === "string" ? data.source_scope.mode : null);
        {
          const scope = data.source_scope;
          const label = isFr ? scope?.label_fr : scope?.label_en;
          setSourceScopeLabel(typeof label === "string" && label.trim() ? label : null);
        }
        setCurrency(data.company?.currency || "CAD");
        setRetailMetrics(data.sector?.retail_metrics !== false);
        setSectorGuidance(data.company_sector_profile && typeof data.company_sector_profile === "object" ? data.company_sector_profile : null);
        if (Array.isArray(data.kpis)) {
          const mapped: Record<string, DashboardKPI> = {};
          data.kpis.forEach((k: DashboardKPI) => {
            mapped[k.key === "average_order_value" ? "aov" : k.key] = k;
          });
          setKpis(mapped);
        }
        if (Array.isArray(data.visible_kpis)) {
          setVisibleDynamicKpis(data.visible_kpis);
        } else {
          setVisibleDynamicKpis(null);
        }
        setKpiLibrary(Array.isArray(data.kpi_library) ? data.kpi_library : []);
        setKpiPresets(Array.isArray(data.presets_available) ? data.presets_available : []);
        if (data.preferences?.preset) {
          setCurrentPreset(data.preferences.preset);
        }
        setDataDateSpan(data.data_date_span && typeof data.data_date_span === "object" ? data.data_date_span : {});
        if (Array.isArray(data.priorities)) {
          setPriorities(data.priorities);
        }
        const points = data.trend?.points;
        setTrendPoints(Array.isArray(points) ? points : []);
        setCategorySplit(data.category_split && Array.isArray(data.category_split.items)
          ? data.category_split
          : { available: false, items: [] });
        setRegionalSplit(data.regional_split && Array.isArray(data.regional_split.items)
          ? data.regional_split
          : { available: false, items: [] });
        setConversion(data.conversion && typeof data.conversion === "object"
          ? data.conversion
          : { available: false, value: null });
      }
    } catch (err) {
      if (revision === loadRevision.current) {
        setError(err instanceof ApiRequestError ? err : new ApiRequestError("backend_error"));
      }
    } finally {
      if (revision === loadRevision.current) setIsLoading(false);
    }
  }, [dateRange, customFrom, customTo, isFr]);

  const awaitSourceConfirmation = useCallback(() => {
    loadRevision.current++;
    setIsLoading(true);
    setKpis({});
    setVisibleDynamicKpis(null);
    setPriorities([]);
    setTrendPoints([]);
  }, []);

  useEffect(() => {
    // The previous source's figures must not stay on screen while a new selection is being saved.
    if (session.sourceSelectionState === "pending") {
      awaitSourceConfirmation();
      return;
    }
    void fetchDashboardData();
    return () => { loadRevision.current++; };
  }, [fetchDashboardData, awaitSourceConfirmation, session.sourceRevision, session.sourceSelectionState, session.identity?.company.id]);

  const trendSubtitle = sourceScopeLabel
    ?? (sourceScopeMode === "single" ? t.dashboard.trendSubtitleSingle : t.dashboard.trendSubtitle);

  const periodLabel = {
    all: t.dashboard.dateRangeAll,
    "7d": t.dashboard.dateRange7d,
    "30d": t.dashboard.dateRange30d,
    quarter: t.dashboard.dateRangeQuarter,
    dataset_30d: isFr ? "30 derniers j. du fichier" : "Last 30d of dataset",
    custom: customFrom && customTo ? `${customFrom} → ${customTo}` : (isFr ? "Dates personnalisées" : "Custom dates"),
  }[dateRange];

  // Build final visible KPI tiles (Dynamic KPI Visibility Engine: zero "N/A", "—", "À calculer", or artificial zeros)
  const effectiveTiles: DynamicKpiItem[] = React.useMemo(() => {
    if (visibleDynamicKpis !== null) {
      return visibleDynamicKpis.filter(
        (item) => item.calculable && item.visible && item.value !== null && item.value !== undefined
          && (retailMetrics !== false || !isRetailKpi(item))
      );
    }
    if (retailMetrics === false) return [];
    // Backwards-compatible fallback when unit-test mocks supply legacy `kpis` only
    const fallback: DynamicKpiItem[] = [];
    const legacyDefs: Array<{
      id: string;
      key: string;
      fr: string;
      en: string;
      unit: "currency" | "count" | "percent";
    }> = [
      { id: "revenue", key: "revenue", fr: t.dashboard.revenue, en: t.dashboard.revenue, unit: "currency" },
      { id: "orders", key: "orders", fr: t.dashboard.orders, en: t.dashboard.orders, unit: "count" },
      { id: "customers", key: "active_customers", fr: t.dashboard.customers, en: t.dashboard.customers, unit: "count" },
      { id: "aov", key: "average_order_value", fr: t.dashboard.aov, en: t.dashboard.aov, unit: "currency" },
    ];
    for (const def of legacyDefs) {
      const k = kpis[def.id];
      if (k && k.available && k.value !== null && k.value !== undefined) {
        if (def.id === "aov" && Number(kpis.orders?.value ?? 0) <= 0) continue;
        fallback.push({
          key: def.key,
          category: "commercial_growth",
          epistemological_tier: "operational_metric",
          label_fr: def.fr,
          label_en: def.en,
          unit: def.unit,
          calculable: true,
          visible: true,
          enabled_by_user: true,
          value: k.value,
          change_percent: k.change_percent ?? null,
          currency: def.unit === "currency" ? currency : null,
          currency_confirmed: true,
        });
      }
    }
    if (conversion.available && conversion.value !== null && conversion.value !== undefined) {
      const isRepeat = conversion.type === "repeat_customers";
      const isSessions = conversion.type === "sessions";
      fallback.push({
        key: isRepeat ? "repeat_purchase_rate" : isSessions ? "ecommerce_conversion_rate" : "lead_conversion_rate",
        category: "customer_intelligence",
        epistemological_tier: "operational_metric",
        label_fr: isRepeat ? "Taux de réachat" : isSessions ? "Taux de conversion e-commerce" : "Taux de conversion commerciale",
        label_en: isRepeat ? "Repeat Purchase Rate" : isSessions ? "E-Commerce Conversion Rate" : "CRM Lead Conversion Rate",
        unit: "percent",
        calculable: true,
        visible: true,
        enabled_by_user: true,
        value: conversion.value,
      });
    }
    return fallback;
  }, [visibleDynamicKpis, kpis, conversion, currency, t.dashboard, retailMetrics]);

  const hasData = effectiveTiles.length > 0 || trendPoints.length > 0;

  const formatMoney = (val: number | null | undefined) => {
    if (val === null || val === undefined) return "";
    return new Intl.NumberFormat(intlLocale, {
      style: "currency",
      currency: currency || "CAD",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(val);
  };

  if (error) return <RequestFailure error={error} retry={() => { void fetchDashboardData(); }} />;

  return (
    <div className="space-y-6 w-full animate-in fade-in duration-200">
      {/* Dynamic Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pb-3 border-b border-slate-200/80 dark:border-white/[0.08]">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-xl sm:text-2xl font-extrabold tracking-tight text-slate-900 dark:text-[#F4F7FB]">
              {greeting}{userFirstName ? `, ${userFirstName}` : ""}
            </h1>
            {currentTenant && (
              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-blue-50 text-blue-700 dark:bg-[#0076FF]/15 dark:text-[#00D4FF] border border-blue-200 dark:border-[#0076FF]/30">
                {currentTenant}
              </span>
            )}
          </div>
          <p className="mt-1 text-xs text-slate-500 dark:text-[#94A3B8]">
            {trendSubtitle}
            {dataDateSpan?.min_date && dataDateSpan?.max_date && (
              <span className="ml-2 font-medium text-slate-600 dark:text-slate-300">
                · {isFr ? "Couverture source :" : "Source span:"} {dataDateSpan.min_date} → {dataDateSpan.max_date}
              </span>
            )}
          </p>
        </div>

        {/* Date Range Picker, Classic/Live Mode Toggle & KPI Customization Controls */}
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          {!historicalOnly && <div className="inline-flex rounded-xl p-1 bg-slate-100 dark:bg-[#111D3D] border border-slate-200/80 dark:border-white/[0.08] text-xs">
            <button
              type="button"
              onClick={() => setViewMode("classic")}
              className={`px-3 py-1.5 rounded-lg font-semibold transition-colors cursor-pointer ${
                viewMode === "classic"
                  ? "bg-white dark:bg-[#172652] text-slate-900 dark:text-[#F4F7FB] shadow-2xs"
                  : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
              }`}
            >
              {liveCopy.classicModeBtn}
            </button>
            <button
              type="button"
              onClick={() => setViewMode("live")}
              className={`px-3 py-1.5 rounded-lg font-semibold transition-colors cursor-pointer inline-flex items-center gap-1.5 ${
                viewMode === "live"
                  ? "bg-emerald-600 text-white shadow-2xs"
                  : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
              }`}
            >
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
              <span>{liveCopy.liveModeBtn}</span>
            </button>
          </div>}
          <div className="order-first w-full min-w-0 sm:order-none sm:w-auto">
              <div role="group" aria-label={globalV3Text(locale, "Période", "Period")} data-testid="dashboard-period-selector" className="flex w-full flex-wrap gap-1 rounded-xl p-1 bg-slate-100 dark:bg-[#111D3D] border border-slate-200/80 dark:border-white/[0.08] text-xs sm:inline-flex sm:w-auto">
                <button
                  type="button"
                  aria-pressed={dateRange === "all"}
                  onClick={() => setDateRange("all")}
                  className={`min-h-9 flex-auto whitespace-nowrap px-3 py-1.5 rounded-lg font-semibold sm:flex-none transition-colors cursor-pointer ${
                    dateRange === "all"
                      ? "bg-white dark:bg-[#172652] text-slate-900 dark:text-[#F4F7FB] shadow-2xs"
                      : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
                  }`}
                >
                  {t.dashboard.dateRangeAll}
                </button>
                <button
                  type="button"
                  aria-pressed={dateRange === "7d"}
                  onClick={() => setDateRange("7d")}
                  className={`min-h-9 flex-auto whitespace-nowrap px-3 py-1.5 rounded-lg font-semibold sm:flex-none transition-colors cursor-pointer ${
                    dateRange === "7d"
                      ? "bg-white dark:bg-[#172652] text-slate-900 dark:text-[#F4F7FB] shadow-2xs"
                      : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
                  }`}
                >
                  {t.dashboard.dateRange7d}
                </button>
                <button
                  type="button"
                  aria-pressed={dateRange === "30d"}
                  onClick={() => setDateRange("30d")}
                  className={`min-h-9 flex-auto whitespace-nowrap px-3 py-1.5 rounded-lg font-semibold sm:flex-none transition-colors cursor-pointer ${
                    dateRange === "30d"
                      ? "bg-white dark:bg-[#172652] text-slate-900 dark:text-[#F4F7FB] shadow-2xs"
                      : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
                  }`}
                >
                  {t.dashboard.dateRange30d}
                </button>
                <button
                  type="button"
                  aria-pressed={dateRange === "quarter"}
                  onClick={() => setDateRange("quarter")}
                  className={`min-h-9 flex-auto whitespace-nowrap px-3 py-1.5 rounded-lg font-semibold sm:flex-none transition-colors cursor-pointer ${
                    dateRange === "quarter"
                      ? "bg-white dark:bg-[#172652] text-slate-900 dark:text-[#F4F7FB] shadow-2xs"
                      : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
                  }`}
                >
                  {t.dashboard.dateRangeQuarter}
                </button>
                {dataDateSpan?.max_date && (
                  <button
                    type="button"
                    aria-pressed={dateRange === "dataset_30d"}
                  onClick={() => setDateRange("dataset_30d")}
                    title={
                      isFr
                        ? `30 derniers jours relatifs à la dernière date du fichier (${dataDateSpan.max_date}), distinct des jours calendaires actuels.`
                        : `Last 30 days relative to the dataset's final date (${dataDateSpan.max_date}), distinct from current calendar days.`
                    }
                    className={`min-h-9 flex-auto whitespace-nowrap px-3 py-1.5 rounded-lg font-semibold sm:flex-none transition-colors cursor-pointer ${
                      dateRange === "dataset_30d"
                        ? "bg-white dark:bg-[#172652] text-slate-900 dark:text-[#F4F7FB] shadow-2xs"
                        : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
                    }`}
                  >
                    {isFr ? "30 j fin fichier" : "Dataset last 30d"}
                  </button>
                )}
                <button
                  type="button"
                  aria-pressed={dateRange === "custom"}
                  onClick={() => {
                    if (!customFrom && dataDateSpan?.min_date) setCustomFrom(dataDateSpan.min_date);
                    if (!customTo && dataDateSpan?.max_date) setCustomTo(dataDateSpan.max_date);
                    setDateRange("custom");
                  }}
                  className={`min-h-9 flex-auto whitespace-nowrap px-3 py-1.5 rounded-lg font-semibold sm:flex-none inline-flex items-center gap-1 transition-colors cursor-pointer ${
                    dateRange === "custom"
                      ? "bg-white dark:bg-[#172652] text-slate-900 dark:text-[#F4F7FB] shadow-2xs"
                      : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
                  }`}
                >
                  <Calendar className="w-3.5 h-3.5" />
                  <span>{isFr ? "Personnalisé" : t.dashboard.dateRangeCustom}</span>
                </button>
              </div>
          </div>

          {kpiLibrary.length > 0 && (
            <button
              type="button"
              onClick={() => setKpiDrawerOpen(true)}
              className="px-3 py-2 rounded-xl bg-white dark:bg-[#111D3D] border border-slate-200/80 dark:border-white/[0.08] hover:bg-slate-50 dark:hover:bg-[#172652] text-xs font-semibold text-slate-700 dark:text-[#F4F7FB] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              <SlidersHorizontal className="w-3.5 h-3.5 text-[#0076FF] dark:text-[#00D4FF]" />
              <span>{isFr ? "KPI" : "KPIs"}</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => void fetchDashboardData()}
            aria-label={company.employeesRefreshTooltip}
            className="p-2 rounded-xl bg-white dark:bg-[#111D3D] border border-slate-200/80 dark:border-white/[0.08] hover:bg-slate-50 dark:hover:bg-[#172652] text-slate-600 dark:text-[#94A3B8] transition-colors cursor-pointer"
            title={company.employeesRefreshTooltip}
          >
            <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Custom Date Range Inputs */}
      {dateRange === "custom" && (
        <div className="p-3.5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] flex flex-wrap items-center gap-3 text-xs">
          <span className="font-bold text-slate-700 dark:text-slate-200">
            {isFr ? "Plage personnalisée :" : "Custom date range:"}
          </span>
          <label className="inline-flex items-center gap-1.5 text-slate-600 dark:text-slate-300">
            <span>{isFr ? "Du" : "From"}</span>
            <input
              type="date"
              value={customFrom}
              onChange={(e) => setCustomFrom(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] text-slate-900 dark:text-white"
            />
          </label>
          <label className="inline-flex items-center gap-1.5 text-slate-600 dark:text-slate-300">
            <span>{isFr ? "Au" : "To"}</span>
            <input
              type="date"
              value={customTo}
              onChange={(e) => setCustomTo(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] text-slate-900 dark:text-white"
            />
          </label>
          {customFrom && customTo && customFrom > customTo && (
            <span className="text-rose-600 dark:text-rose-400 font-semibold">
              {isFr ? "La date de début doit précéder la date de fin." : "Start date must be on or before end date."}
            </span>
          )}
        </div>
      )}

      {viewMode === "live" ? (
        <LiveDashboardPanel locale={locale} />
      ) : (
        <>
          {calendarReconnectNeeded && (
        <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/30 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 animate-in fade-in shadow-xs">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-amber-500/20 text-amber-600 dark:text-amber-400 flex items-center justify-center shrink-0">
              <AlertCircle className="w-5 h-5" />
            </div>
            <div>
              <p className="text-sm font-bold text-amber-950 dark:text-amber-200">
                {isFr
                  ? "Reconnectez Google Calendar pour reprendre les réservations"
                  : "Reconnect Google Calendar to resume appointment booking"}
              </p>
              <p className="text-xs text-amber-800/90 dark:text-amber-300/80">
                {isFr
                  ? "Le jeton Google Calendar a expiré. Les disponibilités externes ne peuvent pas être vérifiées, suspendant la prise de rendez-vous."
                  : "Google Calendar token expired. External availability cannot be confirmed, pausing bookings."}
              </p>
            </div>
          </div>
          <a
            href="/crm?tab=connections"
            className="px-4 py-2 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold transition shrink-0 flex items-center gap-1.5 shadow-sm"
          >
            <span>{isFr ? "Reconnecter" : "Reconnect"}</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </a>
        </div>
      )}

      {/* Uniform-Height Dynamic KPI Grid — Auto-reflows with zero empty slots & zero N/A cards */}
      {isLoading ? (
        <div data-testid="dashboard-kpi-grid" className="grid grid-cols-1 min-[340px]:grid-cols-2 lg:grid-cols-4 gap-2.5 sm:gap-4 auto-rows-fr">
          <KPISkeleton />
          <KPISkeleton />
          <KPISkeleton />
          <KPISkeleton />
        </div>
      ) : effectiveTiles.length > 0 ? (
        <div data-testid="dashboard-kpi-grid" className="grid grid-cols-1 min-[340px]:grid-cols-2 lg:grid-cols-4 gap-2.5 sm:gap-4 auto-rows-fr">
          {effectiveTiles.map((tile) => (
            <DynamicKpiTile
              key={tile.key}
              item={tile}
              locale={locale}
              periodLabel={periodLabel}
              icon={iconForKpi(tile.key)}
            />
          ))}
        </div>
      ) : null}

      {!isLoading && effectiveTiles.length === 0 && <SectorEmptyGuidance profile={sectorGuidance} locale={locale} />}

      {retailMetrics === false && !isLoading && effectiveTiles.length === 0 && !sectorGuidance?.guidance && (
        <EmptyState
          title={t.dashboard.aiInsightEmpty}
          description={t.dashboard.aiInsightInsufficient}
        />
      )}

      {retailMetrics === true && !isLoading && dateRange !== "all" && (kpis.orders?.value ?? 0) === 0 && effectiveTiles.every((item) => item.key !== "orders" || item.value === 0) && (
        <div role="status" className="rounded-xl border-l-4 border-amber-500 bg-amber-50 dark:bg-amber-950/20 px-4 py-3 text-sm text-amber-900 dark:text-amber-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <span>{t.dashboard.noTransactionsForPeriod.replace("{period}", periodLabel)}</span>
          <button
            type="button"
            onClick={() => setDateRange("all")}
            className="text-xs font-bold underline text-amber-900 dark:text-amber-200 shrink-0 cursor-pointer"
          >
            {isFr ? "Afficher Toute la période" : "Show All time"}
          </button>
        </div>
      )}

      {/* Main Charts & Avenqo AI Insight Row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Sales and order charts stay on commerce sectors that already have this dashboard. */}
        {retailMetrics === true && <div className="lg:col-span-2 space-y-6 min-w-0">
          <AvenqoCard variant="default" className="p-5 sm:p-6 overflow-hidden">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-4 mb-4 border-b border-slate-100 dark:border-white/[0.06]">
              <div>
                <h2 className="text-base font-bold tracking-tight text-slate-900 dark:text-[#F4F7FB]">
                  {t.dashboard.trendTitle}
                </h2>
                <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
                  {trendSubtitle}
                </p>
              </div>
              <div className="flex items-center gap-4 text-xs shrink-0">
                <div className="flex items-center gap-1.5 font-medium text-slate-600 dark:text-[#94A3B8]">
                  <span className="w-3 h-1 rounded-full bg-[#0076FF]" />
                  <span>{t.dashboard.revenue}</span>
                </div>
                <div className="flex items-center gap-1.5 font-medium text-slate-600 dark:text-[#94A3B8]">
                  <span className="w-3 h-1 rounded-full bg-[#00D4FF]" />
                  <span>{t.dashboard.orders}</span>
                </div>
              </div>
            </div>

            {isLoading ? (
              <ChartSkeleton height={240} />
            ) : hasData && trendPoints.length > 0 ? (
              <>
                <p className="mb-3 text-[11px] text-slate-500 dark:text-[#94A3B8]">
                  {isFr
                    ? "Le graphique reste dans la devise d'origine. Le montant sélectionné est un cours du jour, pas le taux de chaque vente."
                    : "The chart stays in the original currency. The selected amount uses today's rate, not each sale's rate."}
                </p>
                {selectedTrendIdx !== null && trendPoints[selectedTrendIdx] ? (
                  <div
                    role="status"
                    className="mb-4 grid grid-cols-2 gap-3 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 dark:border-white/[0.08] dark:bg-white/[0.04]"
                  >
                    <p className="col-span-2 text-xs font-semibold text-slate-500 dark:text-[#94A3B8]">
                      {trendPoints[selectedTrendIdx].period}
                    </p>
                    <div>
                      <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-[#94A3B8]">
                        {t.dashboard.revenue}
                      </p>
                      <p className="text-lg font-bold tabular-nums text-slate-900 dark:text-[#F4F7FB]">
                        <DisplayAmount amount={trendPoints[selectedTrendIdx].revenue} currency={currency} locale={intlLocale} />
                      </p>
                    </div>
                    <div>
                      <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-[#94A3B8]">
                        {t.dashboard.orders}
                      </p>
                      <p className="text-lg font-bold tabular-nums text-slate-900 dark:text-[#F4F7FB]">
                        {trendPoints[selectedTrendIdx].orders.toLocaleString(intlLocale)}
                      </p>
                    </div>
                  </div>
                ) : (
                  <p className="mb-4 text-xs text-slate-500 dark:text-[#94A3B8]">
                    {t.dashboard.trendPointHint}
                  </p>
                )}
                {(() => {
                  const rawMaxRev = Math.max(...trendPoints.map((item) => item.revenue), 1);
                  const rawMaxOrd = Math.max(...trendPoints.map((item) => item.orders), 1);
                  const niceStep = (val: number) => {
                    if (val <= 10) return Math.ceil(val);
                    const mag = Math.pow(10, Math.floor(Math.log10(val)));
                    return Math.ceil(val / (mag / 2)) * (mag / 2);
                  };
                  const maxRevenue = niceStep(rawMaxRev);
                  const maxOrders = niceStep(rawMaxOrd);
                  const fmtCompactMoney = (val: number) =>
                    new Intl.NumberFormat(intlLocale, {
                      notation: "compact",
                      maximumFractionDigits: 1,
                    }).format(val);
                  return (
                    <div className="flex items-stretch gap-2">
                      {/* Left Y-Axis: Revenue Currency */}
                      <div className="hidden sm:flex flex-col justify-between items-end pr-2 pb-6 pt-2 text-[10px] font-semibold tabular-nums text-[#0076FF] dark:text-[#00D4FF] border-r border-slate-200/70 dark:border-white/[0.08] shrink-0">
                        <span>{fmtCompactMoney(maxRevenue)} {currency}</span>
                        <span>{fmtCompactMoney(maxRevenue / 2)} {currency}</span>
                        <span>0 {currency}</span>
                      </div>
                      <div className="flex-1 min-w-0">
                        <HorizontalScroller>
                          <div className="h-60 flex items-end gap-3 pt-4" style={{ minWidth: `${Math.max(trendPoints.length * 48, 300)}px` }}>
                            {trendPoints.map((point, idx) => {
                              const revenueHeight = (point.revenue / maxRevenue) * 100;
                              const ordersHeight = (point.orders / maxOrders) * 100;
                              const selected = selectedTrendIdx === idx;
                              return (
                                <button
                                  key={point.period}
                                  type="button"
                                  aria-pressed={selected}
                                  aria-label={`${point.period}. ${t.dashboard.revenue} ${formatMoney(point.revenue)}. ${t.dashboard.orders} ${point.orders.toLocaleString(intlLocale)}`}
                                  onClick={() => setSelectedTrendIdx(idx)}
                                  className={`flex-1 flex flex-col items-center h-full justify-end rounded-lg px-0.5 group cursor-pointer ${selected ? "ring-2 ring-[#0076FF]" : ""}`}
                                >
                                  <div className="w-full max-w-[28px] flex items-end gap-1 h-full justify-center">
                                    <div
                                      className="w-1/2 rounded-t-md bg-[#0076FF] group-hover:bg-[#158bff] transition-all duration-300"
                                      style={{ height: `${revenueHeight}%` }}
                                    />
                                    <div
                                      className="w-1/2 rounded-t-md bg-[#00D4FF] group-hover:bg-cyan-300 transition-all duration-300"
                                      style={{ height: `${ordersHeight}%` }}
                                    />
                                  </div>
                                  <span className={`mt-2 text-[11px] font-medium whitespace-nowrap ${selected ? "text-slate-900 dark:text-white" : "text-slate-400 group-hover:text-slate-700 dark:group-hover:text-white"}`}>
                                    {point.period}
                                  </span>
                                </button>
                              );
                            })}
                          </div>
                        </HorizontalScroller>
                      </div>
                      {/* Right Y-Axis: Orders Integer Count */}
                      <div className="hidden sm:flex flex-col justify-between items-start pl-2 pb-6 pt-2 text-[10px] font-semibold tabular-nums text-cyan-700 dark:text-[#00D4FF] border-l border-slate-200/70 dark:border-white/[0.08] shrink-0">
                        <span>{Math.round(maxOrders).toLocaleString(intlLocale)} {isFr ? "cmd" : "ord"}</span>
                        <span>{Math.round(maxOrders / 2).toLocaleString(intlLocale)} {isFr ? "cmd" : "ord"}</span>
                        <span>0</span>
                      </div>
                    </div>
                  );
                })()}
              </>
            ) : (
              <EmptyState
                title={t.dashboard.noTransactionsForPeriod.replace("{period}", periodLabel)}
                description={t.dashboard.aiInsightInsufficient}
                className="py-10"
              />
            )}
          </AvenqoCard>

          {/* Regional Sales & Category Breakdown — Dynamic Visibility (only render available splits!) */}
          {(isLoading ||
            (categorySplit.available && categorySplit.items.length > 0) ||
            (regionalSplit.available && regionalSplit.items.length > 0)) && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-6">
              {(isLoading || (categorySplit.available && categorySplit.items.length > 0)) && (
                <AvenqoCard variant="default" className="p-5">
                  <div className="flex items-center justify-between mb-4">
                    <div className="flex items-center gap-2">
                      <PieIcon className="w-4 h-4 text-[#0076FF]" />
                      <h3 className="text-sm font-bold text-slate-900 dark:text-[#F4F7FB]">
                        {t.dashboard.categorySplitTitle}
                      </h3>
                    </div>
                  </div>
                  {isLoading ? (
                    <ChartSkeleton height={120} />
                  ) : (
                    <DashboardSplitList items={categorySplit.items} currency={currency} locale={intlLocale} />
                  )}
                </AvenqoCard>
              )}

              {(isLoading || (regionalSplit.available && regionalSplit.items.length > 0)) && (
                <AvenqoCard variant="default" className="p-5">
                  <div className="flex items-center justify-between mb-4">
                    <div className="flex items-center gap-2">
                      <MapPin className="w-4 h-4 text-[#00D4FF]" />
                      <h3 className="text-sm font-bold text-slate-900 dark:text-[#F4F7FB]">
                        {t.dashboard.regionalSalesTitle}
                      </h3>
                    </div>
                  </div>
                  {isLoading ? (
                    <ChartSkeleton height={120} />
                  ) : (
                    <DashboardSplitList items={regionalSplit.items} currency={currency} locale={intlLocale} />
                  )}
                </AvenqoCard>
              )}
            </div>
          )}
        </div>}

        {/* Right Col: Synchronized Period-Aware "Avenqo AI Insight" */}
        <div className="space-y-6 min-w-0">
          <AvenqoCard
            variant="highlighted"
            className="p-5 sm:p-6 relative overflow-hidden flex flex-col justify-between min-h-[380px]"
          >
            <div>
              <div className="flex items-center justify-between pb-3 border-b border-blue-100 dark:border-white/[0.06]">
                <div className="flex items-center gap-2.5">
                  <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-[#0076FF] to-[#00D4FF] text-white flex items-center justify-center shadow-xs shrink-0">
                    <Sparkles className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-sm font-bold text-slate-900 dark:text-[#F4F7FB]">
                      {t.dashboard.aiInsightTitle}
                    </h3>
                    <span className="text-[10px] text-[#0076FF] dark:text-[#00D4FF] font-semibold">
                      {periodLabel}
                    </span>
                  </div>
                </div>
                <StatusBadge status={priorities.length > 0 ? "active" : "pending"} size="sm" />
              </div>

              {isLoading ? (
                <div className="py-6">
                  <AIInsightSkeleton />
                </div>
              ) : priorities.length > 0 ? (
                <div className="mt-4 space-y-3">
                  {priorities.map((p) => (
                    <div
                      key={p.id}
                      className="p-3.5 rounded-xl bg-white/80 dark:bg-[#111D3D]/80 border border-slate-200/80 dark:border-white/[0.08] shadow-2xs space-y-2"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-xs font-bold text-slate-900 dark:text-[#F4F7FB]">
                          {priorityTitle(p, dashboardHome, phase4d)}
                        </span>
                        <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-50 text-blue-700 dark:bg-[#0076FF]/20 dark:text-[#00D4FF] shrink-0">
                          {prioritySeverity(p.severity, phase4d)}
                        </span>
                      </div>
                      <p className="text-xs text-slate-600 dark:text-[#94A3B8] leading-relaxed">
                        {priorityExplanation(p, dashboardHome, phase4d)}
                      </p>
                      {p.suggested_action && (
                        <div className="pt-2 border-t border-slate-100 dark:border-white/[0.06] text-[11px] font-semibold text-[#0076FF] dark:text-[#00D4FF] flex items-center gap-1">
                          <ArrowRight className="w-3 h-3 shrink-0" />
                          <span>{priorityAction(p.suggested_action, phase4d, company)}</span>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="my-8 p-4 rounded-xl border border-dashed border-slate-200 dark:border-white/[0.08] text-center space-y-2 bg-slate-50/50 dark:bg-white/[0.02]">
                  <AlertCircle className="w-8 h-8 text-slate-400 mx-auto" />
                  <div className="text-xs font-bold text-slate-800 dark:text-[#F4F7FB]">
                    {hasData ? t.dashboard.aiInsightNoPriority : t.dashboard.aiInsightInsufficient}
                  </div>
                  <p className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                    {!hasData && t.dashboard.aiInsightEmpty}
                  </p>
                </div>
              )}
            </div>

            <div className="mt-4 pt-3 border-t border-blue-100 dark:border-white/[0.06] flex items-center justify-between text-xs text-slate-500 dark:text-[#94A3B8]">
              <div className="flex items-center gap-1.5 text-[11px]">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                <span>{t.dashboard.aiInsightConfidence}</span>
              </div>
              <span className="text-[11px] font-semibold text-slate-600 dark:text-[#F4F7FB]">
                {periodLabel}
              </span>
            </div>
          </AvenqoCard>
        </div>
      </div>

      <KpiLibraryDrawer
        open={kpiDrawerOpen}
        onClose={() => setKpiDrawerOpen(false)}
        moduleName="dashboard"
        locale={locale}
        library={kpiLibrary}
        currentPreset={currentPreset}
        presets={kpiPresets}
        canSaveOrgDefault={canSaveOrgKpis}
        onSaved={fetchDashboardData}
      />
        </>
      )}
    </div>
  );
}

function DashboardSplitList({
  items,
  currency,
  locale,
}: {
  items: DashboardSplitItem[];
  currency: string;
  locale: string;
}) {
  const max = Math.max(...items.map((item) => item.revenue), 1);
  return (
    <ul className="space-y-2.5">
      {items.map((item) => (
        <li key={item.label} className="space-y-1">
          <div className="flex items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-slate-800 dark:text-[#F4F7FB] truncate">{item.label}</span>
            <span className="shrink-0 text-slate-500 dark:text-[#94A3B8]">
              <DisplayAmount amount={item.revenue} currency={currency} locale={locale} align="end" />
              <span> · {item.share.toFixed(1)}%</span>
            </span>
          </div>
          <div className="h-1.5 rounded-full bg-slate-100 dark:bg-white/[0.06]">
            <div
              className="h-1.5 rounded-full bg-[#0076FF]"
              style={{ width: `${Math.max((item.revenue / max) * 100, 4)}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

function priorityTitle(
  priority: DashboardPriority,
  dashboardHome: { revenueDeclineTitle: string; revenueGrowthTitle: string },
  phase4d: {
    productDeclineTitle: string;
    productGrowthTitle: string;
    productConcentrationTitle: string;
    crossSellOpportunityTitle: string;
  },
) {
  const type = priority.type || priority.title;
  const productName = priority.evidence?.product_name;
  if (type === "revenue_decline") return dashboardHome.revenueDeclineTitle;
  if (type === "revenue_growth") return dashboardHome.revenueGrowthTitle;
  if (type === "product_decline") {
    return productName ? `${phase4d.productDeclineTitle} — ${productName}` : phase4d.productDeclineTitle;
  }
  if (type === "product_growth") {
    return productName ? `${phase4d.productGrowthTitle} — ${productName}` : phase4d.productGrowthTitle;
  }
  if (type === "product_concentration") {
    return productName ? `${phase4d.productConcentrationTitle} — ${productName}` : phase4d.productConcentrationTitle;
  }
  if (type === "cross_sell_opportunity") return phase4d.crossSellOpportunityTitle;
  return priority.title;
}

function priorityExplanation(
  priority: DashboardPriority,
  dashboardHome: { revenueChangedExplanation: string },
  phase4d: { productRevenueChangedExplanation: string; productConcentrationExplanation: string; crossSellOpportunityExplanation: string },
) {
  const type = priority.type || priority.title;
  if (type === "revenue_decline" || type === "revenue_growth") return dashboardHome.revenueChangedExplanation;
  if (type === "product_decline" || type === "product_growth") return phase4d.productRevenueChangedExplanation;
  if (type === "product_concentration") return phase4d.productConcentrationExplanation;
  if (type === "cross_sell_opportunity") return phase4d.crossSellOpportunityExplanation;
  return priority.explanation;
}

function priorityAction(
  action: string,
  phase4d: { reviewProductPerformance: string; reviewProductConcentration: string; reviewCrossSellOpportunities: string },
  company: { navSalesLabel: string; navRecommendationsLabel: string },
) {
  if (action === "review_product_performance") return phase4d.reviewProductPerformance;
  if (action === "review_product_concentration") return phase4d.reviewProductConcentration;
  if (action === "review_cross_sell_opportunities") return phase4d.reviewCrossSellOpportunities;
  if (action === "review_sales_performance") return company.navSalesLabel;
  if (action.includes("période") || action.includes("period")) return action;
  return company.navRecommendationsLabel;
}

function prioritySeverity(
  severity: string,
  phase4d: { severityHigh: string; severityMedium: string; severityLow: string; severityCritical: string; severityInformational: string },
) {
  if (severity === "critical") return phase4d.severityCritical;
  if (severity === "high") return phase4d.severityHigh;
  if (severity === "medium") return phase4d.severityMedium;
  if (severity === "low") return phase4d.severityLow;
  if (severity === "informational") return phase4d.severityInformational;
  return severity;
}
