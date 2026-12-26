"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import {
  DollarSign,
  ShoppingCart,
  Users,
  TrendingUp,
  Percent,
  Calendar,
  RefreshCw,
  ArrowRight,
  ShieldCheck,
  AlertCircle,
  SlidersHorizontal,
  BarChart3,
} from "lucide-react";
import { trendSparkline } from "./trend-series";
import { SectorEmptyGuidance, type SectorGuidance } from "@/components/dashboard/sector-empty-guidance";
import { EmptyState } from "@/components/ui/status-states";
import { useLocale } from "@/lib/i18n/locale-context";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { useSession } from "@/lib/session-context";
import { dashboardMatchesSelection } from "@/lib/dashboard-source-scope";
import { useWorkspacePreference, isPreferenceString } from "@/lib/use-workspace-preference";
import { RequestFailure } from "@/components/ui/request-failure";
import { DisplayAmount } from "@/components/common/display-amount";
import { LiveDashboardPanel } from "@/components/dashboard/live-dashboard-panel";
import { getLiveBiCopy } from "@/lib/i18n/live-bi-copy";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import {
  KpiLibraryDrawer,
  type DynamicKpiItem,
  type KpiPresetOption,
} from "@/components/common/kpi-library-drawer";
import { getAuthHeaders } from "@/lib/api-headers";
import { createPortal } from "react-dom";
import { premiumCopy } from "@/components/premium/premium-copy";
import { PremiumKpiCard } from "@/components/premium/kpi-card";
import { ActivityPanel, DistributionPanel, ProductsPanel, QualityPanel, RegionPanel, StatusPanel, TrendPanel, buildActivity } from "@/components/premium/dashboard-panels";
import { useDatasetQuality, useProductSales, useQualitySources } from "@/components/premium/use-dashboard-extras";
import { useSyncHistory, useSystemStatus } from "@/components/premium/workspace-signals";
import { EnterpriseIntelligenceSummary } from "@/components/enterprise-intelligence/enterprise-intelligence-summary";
import { ProactiveIntelligencePanel } from "@/components/dashboard/proactive-intelligence-panel";

export interface DashboardViewProps {
  historicalOnly?: boolean;
  tenantName?: string;
  userName?: string;
  headerSlots?: { subtitle: HTMLElement | null; controls: HTMLElement | null };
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
  /** Distinct customers in the period; null/absent when the source has no customer identifier. */
  customers?: number | null;
  /** Orders per session (%) in the period; null/absent unless the source has real sessions. */
  conversion_rate?: number | null;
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
  headerSlots,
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

  const [recentActivity, setRecentActivity] = useState<Array<{ kind?: string; title?: string; occurred_at?: string }>>([]);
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
    setRecentActivity([]);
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

      const fetchWithTransientRetry = async () => {
        try {
          return await apiFetch(query, { headers });
        } catch (firstErr) {
          const transient =
            firstErr instanceof ApiRequestError
            && (firstErr.category === "timeout"
              || firstErr.status === 502
              || firstErr.status === 503
              || firstErr.status === 504
              || (firstErr.category === "backend_error" && firstErr.status === undefined));
          if (!transient) throw firstErr;
          await new Promise((resolve) => setTimeout(resolve, 650));
          if (revision !== loadRevision.current) return null;
          return apiFetch(query, { headers });
        }
      };

      let res = await fetchWithTransientRetry();
      if (!res || revision !== loadRevision.current) return;
      let data = res.ok ? await res.json() : null;
      if (revision !== loadRevision.current) return;
      if (data && !dashboardMatchesSelection(data.source_scope, selectedSource.current)) {
        const retryRes = await fetchWithTransientRetry();
        if (!retryRes || revision !== loadRevision.current) return;
        res = retryRes;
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
        setRecentActivity(Array.isArray(data.recent_activity) ? data.recent_activity : []);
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

  const premium = premiumCopy(locale);
  const periodLabel = {
    all: t.dashboard.dateRangeAll,
    "7d": t.dashboard.dateRange7d,
    "30d": t.dashboard.dateRange30d,
    quarter: t.dashboard.dateRangeQuarter,
    dataset_30d: premium.periodDataset30dLabel,
    custom: customFrom && customTo ? `${customFrom} → ${customTo}` : premium.periodCustomLabel,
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

  const syncHistory = useSyncHistory(true, session.sourceRevision);
  const systemStatus = useSystemStatus(true, syncHistory);
  const qualitySources = useQualitySources();
  const [pickedQualityId, setPickedQualityId] = useState<string | null>(null);
  const qualityDatasetId = qualitySources.find((source) => source.dataset_id === pickedQualityId)?.dataset_id ?? qualitySources[0]?.dataset_id ?? null;
  const qualityState = useDatasetQuality(qualityDatasetId, (session.sourceChoices?.length ?? 0) > 0, session.sourceRevision);
  const productSales = useProductSales(`${session.sourceRevision}:${dateRange}`, retailMetrics === true);
  const activityEntries = React.useMemo(() => buildActivity(recentActivity, syncHistory), [recentActivity, syncHistory]);
  const sparklineFor = (key: string): number[] | undefined => trendSparkline(key, trendPoints, conversion.type);
  const accents = ["var(--pw-kpi-1)", "var(--pw-kpi-2)", "var(--pw-kpi-3)", "var(--pw-kpi-4)", "var(--pw-kpi-5)"];

  if (error) return <RequestFailure error={error} retry={() => { void fetchDashboardData(); }} />;

  const periodOptions: Array<[DateRangeMode, string]> = [
    ["all", t.dashboard.dateRangeAll],
    ["7d", t.dashboard.dateRange7d],
    ["30d", t.dashboard.dateRange30d],
    ["quarter", t.dashboard.dateRangeQuarter],
    ...(dataDateSpan?.max_date ? [["dataset_30d", premium.periodDataset30d] as [DateRangeMode, string]] : []),
    ["custom", premium.periodCustom],
  ];
  const periodSegment = (
    <label className="pw-pill relative min-h-8 cursor-pointer gap-1.5 ps-2.5 pe-1.5 focus-within:outline-2 focus-within:outline-(--pw-accent)" title={premium.periodMenuHint}>
      <Calendar className="size-3.5 shrink-0 text-(--pw-accent)" aria-hidden="true" />
      <select
        aria-label={premium.periodLabel}
        data-testid="dashboard-period-selector"
        value={dateRange}
        onChange={(event) => {
          const next = event.target.value as DateRangeMode;
          if (next === "custom") {
            if (!customFrom && dataDateSpan?.min_date) setCustomFrom(dataDateSpan.min_date);
            if (!customTo && dataDateSpan?.max_date) setCustomTo(dataDateSpan.max_date);
          }
          setDateRange(next);
        }}
        className="pw-select"
      >
        {periodOptions.map(([value, label]) => (
          <option key={value} value={value} title={value === "dataset_30d" && dataDateSpan?.max_date ? premium.periodDataset30dTitle(dataDateSpan.max_date) : undefined}>{label}</option>
        ))}
      </select>
    </label>
  );

  const controls = (
    <div className="flex min-w-0 flex-wrap items-center justify-end gap-2">
      {periodSegment}
      {kpiLibrary.length > 0 && (
        <button type="button" onClick={() => setKpiDrawerOpen(true)} className="pw-pill min-h-8 cursor-pointer px-2.5">
          <SlidersHorizontal className="size-3.5 text-(--pw-accent)" aria-hidden="true" />
          <span>{premium.kpiButton}</span>
        </button>
      )}
      <button
        type="button"
        onClick={() => void fetchDashboardData()}
        aria-label={company.employeesRefreshTooltip}
        title={company.employeesRefreshTooltip}
        className="pw-pill min-h-8 cursor-pointer px-2"
      >
        <RefreshCw className={`size-3.5 ${isLoading ? "animate-spin" : ""}`} aria-hidden="true" />
      </button>
    </div>
  );

  const sourceLine = (
    <>
      {trendSubtitle}
      {dataDateSpan?.min_date && dataDateSpan?.max_date && (
        <span className="ms-2 font-medium">· {premium.datasetCoverage(dataDateSpan.min_date, dataDateSpan.max_date)}</span>
      )}
    </>
  );

  const slotted = Boolean(headerSlots?.controls && headerSlots?.subtitle);

  const retail = retailMetrics === true;
  const visiblePriorities = priorities.slice(0, 3);

  return (
    <div className="w-full min-w-0 space-y-3.5">
      {slotted ? (
        <>
          {createPortal(controls, headerSlots!.controls as HTMLElement)}
          {createPortal(sourceLine, headerSlots!.subtitle as HTMLElement)}
        </>
      ) : (
        <div className="flex flex-col justify-between gap-3 lg:flex-row lg:items-center">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-extrabold tracking-tight text-(--pw-text) sm:text-2xl">
                {greeting}{userFirstName ? `, ${userFirstName}` : ""}
              </h1>
              {currentTenant && <span className="pw-pill px-2 py-0.5 text-[11px] font-semibold">{currentTenant}</span>}
            </div>
            <p className="mt-1 text-xs text-(--pw-muted)">{sourceLine}</p>
          </div>
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            {!historicalOnly && (
              <div className="pw-segment">
                <button type="button" aria-pressed={viewMode === "classic"} onClick={() => setViewMode("classic")}>{liveCopy.classicModeBtn}</button>
                <button type="button" aria-pressed={viewMode === "live"} onClick={() => setViewMode("live")}>
                  <span className="size-1.5 animate-pulse rounded-full bg-emerald-400" />
                  <span>{liveCopy.liveModeBtn}</span>
                </button>
              </div>
            )}
            {controls}
          </div>
        </div>
      )}

      {dateRange === "custom" && (
        <div className="pw-card flex flex-wrap items-center gap-3 p-3 text-xs">
          <span className="font-bold text-(--pw-text)">{premium.customRangeTitle}</span>
          <label className="inline-flex items-center gap-1.5 text-(--pw-muted)">
            <span>{premium.dateFrom}</span>
            <input type="date" value={customFrom} onChange={(e) => setCustomFrom(e.target.value)} className="rounded-lg border border-(--pw-border) bg-(--pw-surface) px-2.5 py-1.5 text-(--pw-text)" />
          </label>
          <label className="inline-flex items-center gap-1.5 text-(--pw-muted)">
            <span>{premium.dateTo}</span>
            <input type="date" value={customTo} onChange={(e) => setCustomTo(e.target.value)} className="rounded-lg border border-(--pw-border) bg-(--pw-surface) px-2.5 py-1.5 text-(--pw-text)" />
          </label>
          {customFrom && customTo && customFrom > customTo && (
            <span className="font-semibold text-(--pw-negative)">{premium.rangeInvalid}</span>
          )}
        </div>
      )}

      {viewMode === "live" ? (
        <LiveDashboardPanel locale={locale} />
      ) : (
        <>
          <ProactiveIntelligencePanel compact revision={session.sourceRevision} />

          {calendarReconnectNeeded && (
            <div className="pw-card flex flex-col items-start justify-between gap-3 border-amber-500/40 p-3.5 sm:flex-row sm:items-center">
              <div className="flex items-center gap-3">
                <div className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-amber-500/20 text-amber-500">
                  <AlertCircle className="size-5" />
                </div>
                <div>
                  <p className="text-sm font-bold text-(--pw-text)">
                    {premium.calendarReconnectTitle}
                  </p>
                  <p className="text-xs text-(--pw-muted)">
                    {premium.calendarReconnectBody}
                  </p>
                </div>
              </div>
              <a href="/crm?tab=connections" className="flex shrink-0 items-center gap-1.5 rounded-xl bg-amber-600 px-4 py-2 text-xs font-bold text-white shadow-sm transition hover:bg-amber-700">
                <span>{premium.calendarReconnectButton}</span>
                <ArrowRight className="size-3.5" />
              </a>
            </div>
          )}

          {isLoading ? (
            <div data-testid="dashboard-kpi-grid" className="pw-kpis grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-5">
              {[0, 1, 2, 3, 4].map((index) => <div key={index} aria-hidden="true" className="pw-card h-[5.6rem] animate-pulse" />)}
            </div>
          ) : effectiveTiles.length > 0 ? (
            <div data-testid="dashboard-kpi-grid" className="pw-kpis grid auto-rows-fr grid-cols-1 gap-2.5 min-[420px]:grid-cols-2 md:grid-cols-3 xl:grid-cols-5">
              {effectiveTiles.map((tile, index) => (
                <PremiumKpiCard
                  key={tile.key}
                  item={tile}
                  locale={locale}
                  periodLabel={periodLabel}
                  icon={iconForKpi(tile.key)}
                  accent={accents[index % accents.length]}
                  sparkline={sparklineFor(tile.key)}
                  sparklineAria={sparklineFor(tile.key) ? `${isFr ? tile.label_fr : (premium.kpiLabels[tile.key] ?? tile.label_en)} — ${periodLabel}` : undefined}
                />
              ))}
            </div>
          ) : null}

          {!isLoading && effectiveTiles.length === 0 && <SectorEmptyGuidance profile={sectorGuidance} locale={locale} />}

          {retailMetrics === false && !isLoading && effectiveTiles.length === 0 && !sectorGuidance?.guidance && (
            <EmptyState title={t.dashboard.aiInsightEmpty} description={t.dashboard.aiInsightInsufficient} />
          )}

          {retailMetrics === true && !isLoading && dateRange !== "all" && (kpis.orders?.value ?? 0) === 0 && effectiveTiles.every((item) => item.key !== "orders" || item.value === 0) && (
            <div role="status" className="flex flex-col justify-between gap-2 rounded-xl border-l-4 border-amber-500 bg-amber-500/10 px-4 py-3 text-sm text-(--pw-text) sm:flex-row sm:items-center">
              <span>{t.dashboard.noTransactionsForPeriod.replace("{period}", periodLabel)}</span>
              <button type="button" onClick={() => setDateRange("all")} className="shrink-0 cursor-pointer text-xs font-bold underline">
                {premium.showAllPeriod}
              </button>
            </div>
          )}

          <div className="space-y-3.5">
          <div className={`grid grid-cols-1 gap-3.5 ${retail || retailMetrics === null ? "xl:grid-cols-[minmax(0,1fr)_17.5rem]" : ""}`}>
            {(retail || retailMetrics === null) && (
              <TrendPanel
                copy={premium}
                title={premium.chartTitle}
                points={trendPoints}
                currency={currency}
                intlLocale={intlLocale}
                revenueLabel={t.dashboard.revenue}
                ordersLabel={t.dashboard.orders}
                selectedIdx={selectedTrendIdx}
                onSelect={setSelectedTrendIdx}
                loading={isLoading}
                emptyText={t.dashboard.noTransactionsForPeriod.replace("{period}", periodLabel)}
                renderSelectedAmount={(point) => <DisplayAmount amount={point.revenue} currency={currency} locale={intlLocale} />}
              />
            )}
            <QualityPanel copy={premium} state={qualityState} sources={qualitySources} selectedId={qualityDatasetId} onSelect={setPickedQualityId} intlLocale={intlLocale} locale={locale} />
          </div>

          {(retail || retailMetrics === null) && (
            <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)_minmax(0,1.1fr)]">
              <ProductsPanel copy={premium} sales={productSales} intlLocale={intlLocale} />
              <DistributionPanel copy={premium} items={categorySplit.available ? categorySplit.items : []} currency={currency} intlLocale={intlLocale} loading={isLoading} />
              <div className="md:col-span-2 xl:col-span-1">
                <RegionPanel copy={premium} items={regionalSplit.available ? regionalSplit.items : []} currency={currency} intlLocale={intlLocale} loading={isLoading} />
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,0.85fr)]">
            <div className="md:col-span-2 xl:col-span-1">
              <div className="flex h-full min-h-0 flex-col gap-2" data-testid="intelligence-panel">
                <EnterpriseIntelligenceSummary />
                {isLoading ? null : visiblePriorities.length > 0 ? (
                  <ul className="pw-card space-y-2 p-2.5" aria-label={t.dashboard.aiInsightTitle}>
                    {visiblePriorities.map((p) => (
                      <li key={p.id} className="space-y-1 rounded-lg bg-(--pw-chip) p-2.5">
                        <div className="flex items-start justify-between gap-2">
                          <span className="text-[12px] font-bold text-(--pw-text)">{priorityTitle(p, dashboardHome, phase4d)}</span>
                          <span className="shrink-0 rounded bg-(--pw-chip) px-1.5 py-0.5 text-[11px] font-bold text-(--pw-accent)">{prioritySeverity(p.severity, phase4d)}</span>
                        </div>
                        <p className="text-[12px] leading-relaxed text-(--pw-muted)">{priorityExplanation(p, dashboardHome, phase4d)}</p>
                        {p.suggested_action && (
                          <div className="flex items-center gap-1 text-[12px] font-semibold text-(--pw-accent)">
                            <ArrowRight className="size-3 shrink-0" aria-hidden="true" />
                            <span>{priorityAction(p.suggested_action, phase4d, company)}</span>
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="pw-card flex items-center gap-1.5 p-2.5 text-[12px] text-(--pw-muted)">
                    <ShieldCheck className="size-3.5 shrink-0 text-(--pw-positive)" aria-hidden="true" />
                    {hasData ? t.dashboard.aiInsightNoPriority : t.dashboard.aiInsightInsufficient}
                  </p>
                )}
              </div>
            </div>
            <ActivityPanel copy={premium} entries={activityEntries} intlLocale={intlLocale} loading={isLoading && syncHistory === null} />
            <StatusPanel copy={premium} status={systemStatus} />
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
