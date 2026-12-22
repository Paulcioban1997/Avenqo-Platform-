"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import Link from "next/link";
import {
  ShoppingBag,
  TrendingUp,
  Package,
  Users,
  Warehouse,
  Sparkles,
  AlertTriangle,
  Lightbulb,
  ArrowRight,
  CheckCircle2,
  AlertCircle,
  Database,
  ArrowDownUp,
  RefreshCw,
  Layers,
  Filter,
  Percent,
  Search,
  ExternalLink,
  Store,
} from "lucide-react";
import { AvenqoCard, MetricCard, StatusBadge } from "@/components/ui/avenqo-card";
import { TableSkeleton, KPISkeleton, ChartSkeleton } from "@/components/ui/skeleton";
import { RequestFailure } from "@/components/ui/request-failure";
import { EmptyState } from "@/components/ui/status-states";
import { useLocale } from "@/lib/i18n/locale-context";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";
import { SOURCE_SELECTOR_COPY } from "@/lib/i18n/source-selector-copy";
import { RETAIL_ANOMALY_COPY } from "@/lib/i18n/retail-anomaly-copy";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { EarthGlobe, type EarthMarker } from "@/components/global-intelligence/earth-globe";
import { HorizontalScroller } from "@/components/shell/horizontal-scroller";
import { DisplayAmount } from "@/components/common/display-amount";
import { formatMoney } from "@/lib/money";

export type RetailSubTab =
  | "overview"
  | "sales"
  | "products"
  | "customers"
  | "inventory"
  | "forecasts"
  | "anomalies"
  | "recommendations";

export interface RetailIntelligenceViewProps {
  tenantName?: string;
  defaultTab?: RetailSubTab;
}

interface ProductItem {
  id: string;
  source_record_id: string;
  provider: string;
  product_name: string;
  sku: string;
  product_category: string;
  unit_price: number;
  stock_quantity: number;
  stock_status: string;
  store_url?: string | null;
}

interface OrderItem {
  id: string;
  source_record_id: string;
  order_number: string;
  customer_name: string;
  total_amount: number;
  currency: string;
  status: string;
  created_at: string | null;
}

interface CustomerItem {
  id: string;
  source_record_id: string;
  name: string;
  email: string;
  total_spent: number;
  orders_count: number;
}

interface InventoryItem {
  id: string;
  product_name: string;
  sku: string;
  stock_quantity: number | null;
  unit_price: number;
  status: "critical" | "warning" | "normal" | "unknown";
}

interface RetailInventoryAnomaly {
  id: string;
  type?: string;
  product: string;
  sku: string;
  metric?: string;
  explanation?: string;
  expected_range: { lower: number; upper: number | null };
  observed_value: number;
  delta: number;
  severity: string;
  source: { selection?: string | null; provider?: string | null; name?: string | null };
}

interface RetailSalesSummary {
  currency: string;
  summary: { revenue: number; orders: number } | null;
  forecast: {
    method: string | null;
    granularity: string;
    forecasted_total: number;
    forecasted_orders?: number | null;
    historical_context?: string | null;
    points: Array<{
      period: string;
      value: number;
      orders_volume?: number | null;
      lower_bound?: number | null;
      upper_bound?: number | null;
    }>;
  } | null;
  forecast_unavailable_reason?: string | null;
}

interface RetailRecommendation {
  id: string;
  type: string;
  severity: string;
  title: string;
  description: string;
  metric: string;
  period: string | null;
  source: { selection: string | null; provider: string | null; name: string | null };
  evidence: Record<string, unknown>;
  affected_product: { name?: string | null } | null;
  action_route: string | null;
}

interface RetailStatus {
  is_connected: boolean;
  provider: string | null;
  store_url: string | null;
  status: string;
  last_synced_at: string | null;
  records_count: number;
  product_count: number;
  order_count: number;
  customer_count: number;
  module_compatibility?: {
    known: boolean;
    compatible: boolean;
    sector_code: string | null;
    source_names: string[];
  };
  source_context?: {
    state: string;
    selection: string | null;
    name: string | null;
    provider: string | null;
    dataset_id: string | null;
  };
  data_freshness?: {
    freshness_status: string;
    source?: string | null;
    last_updated_at?: string | null;
    age_seconds?: number | null;
  };
}

export function RetailIntelligenceView({
  tenantName = "",
  defaultTab = "overview",
}: RetailIntelligenceViewProps) {
  const { locale } = useLocale();
  const t = getAppTranslations(locale);
  const retail = t.retail;
  const integrations = t.integrations;
  const company = getApplicationCatalog(locale).company;
  const connector = company.connectorHub;

  const [activeTab, setActiveTab] = useState<RetailSubTab>(defaultTab === "forecasts" ? "overview" : defaultTab);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<ApiRequestError | null>(null);
  const loadRevision = useRef(0);

  // Live retail data
  const [retailStatus, setRetailStatus] = useState<RetailStatus | null>(null);
  const [products, setProducts] = useState<ProductItem[]>([]);
  const [orders, setOrders] = useState<OrderItem[]>([]);
  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [inventory, setInventory] = useState<InventoryItem[]>([]);
  const [stockAnomalies, setStockAnomalies] = useState<RetailInventoryAnomaly[]>([]);
  const [anomalyState, setAnomalyState] = useState("insufficient_data");
  const [salesSummary, setSalesSummary] = useState<RetailSalesSummary | null>(null);
  const [recommendations, setRecommendations] = useState<RetailRecommendation[]>([]);
  const [recommendationsCurrency, setRecommendationsCurrency] = useState<string | null>(null);
  const [recommendationState, setRecommendationState] = useState<string | null>(null);
  const [forecastHorizon, setForecastHorizon] = useState<"7d" | "30d" | "90d">("30d");
  const [siteMarkers, setSiteMarkers] = useState<EarthMarker[]>([]);

  // Search filter
  const [searchFilter, setSearchFilter] = useState("");

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const tabParam = params.get("tab");
    if (
      tabParam &&
      [
        "overview",
        "sales",
        "products",
        "customers",
        "inventory",
        "anomalies",
        "recommendations",
      ].includes(tabParam)
    ) {
      setActiveTab(tabParam as RetailSubTab);
    }
    const productId = params.get("product_id") || params.get("search");
    if (productId) {
      setSearchFilter(productId);
    }
  }, []);

  const loadData = useCallback(async () => {
    const revision = ++loadRevision.current;
    setIsLoading(true);
    setLoadError(null);
    setRetailStatus(null);
    setProducts([]);
    setOrders([]);
    setCustomers([]);
    setInventory([]);
    setStockAnomalies([]);
    setSalesSummary(null);
    setRecommendations([]);
    try {
      const headers = getAuthHeaders();
      const loadResource = async (url: string) => {
        try {
          return await apiFetch(url, { headers });
        } catch (error) {
          if (error instanceof ApiRequestError && error.category === "session_expired") throw error;
          return null;
        }
      };
      const salesPeriodKey = forecastHorizon === "7d" ? "last_7_days" : forecastHorizon === "90d" ? "last_90_days" : "last_30_days";
      const [statusRes, prodRes, ordRes, custRes, invRes, salesRes, recommendationsRes] = await Promise.all([
        loadResource("/api/v1/retail/status"),
        loadResource("/api/v1/retail/products?limit=100"),
        loadResource("/api/v1/retail/orders?limit=100"),
        loadResource("/api/v1/retail/customers?limit=100"),
        loadResource("/api/v1/retail/inventory?limit=500"),
        loadResource(`/api/v1/sales/summary?period=${salesPeriodKey}`),
        loadResource("/api/v1/recommendations"),
      ]);
      if (!statusRes && !prodRes && !ordRes && !custRes && !invRes && !salesRes && !recommendationsRes) {
        setRetailStatus({
          is_connected: false,
          provider: null,
          store_url: null,
          status: "DISCONNECTED",
          last_synced_at: null,
          source_context: { state: "NO_SOURCES", selection: "all", name: null, provider: null, dataset_id: null },
          data_freshness: { freshness_status: "DISCONNECTED", source: null, last_updated_at: null, age_seconds: null },
          records_count: 0,
          product_count: 0,
          order_count: 0,
          customer_count: 0,
        });
        return;
      }
      if (revision !== loadRevision.current) return;

      if (statusRes && statusRes.ok) {
        const sData = await statusRes.json();
        if (revision !== loadRevision.current) return;
        setRetailStatus(sData);
      }

      if (prodRes && prodRes.ok) {
        const pData = await prodRes.json();
        if (revision !== loadRevision.current) return;
        setProducts(pData.products || []);
      }

      if (ordRes && ordRes.ok) {
        const oData = await ordRes.json();
        if (revision !== loadRevision.current) return;
        setOrders(oData.orders || []);
      }

      if (custRes && custRes.ok) {
        const cData = await custRes.json();
        if (revision !== loadRevision.current) return;
        setCustomers(cData.customers || []);
      }

      if (invRes && invRes.ok) {
        const iData = await invRes.json();
        if (revision !== loadRevision.current) return;
        setInventory(iData.inventory || []);
        setStockAnomalies(iData.anomalies || []);
        setAnomalyState(iData.anomaly_state || (iData.anomalies?.length ? "detected" : "insufficient_data"));
      }

      if (salesRes && salesRes.ok) {
        const summary = await salesRes.json();
        if (revision !== loadRevision.current) return;
        setSalesSummary(summary);
      } else {
        setSalesSummary(null);
      }

      if (recommendationsRes && recommendationsRes.ok) {
        const rData = await recommendationsRes.json();
        if (revision !== loadRevision.current) return;
        setRecommendations(rData.recommendations || []);
        setRecommendationsCurrency(typeof rData.currency === "string" ? rData.currency : null);
        setRecommendationState(typeof rData.recommendation_state === "string" ? rData.recommendation_state : null);
      } else {
        setRecommendations([]);
        setRecommendationsCurrency(null);
        setRecommendationState(null);
      }
    } catch (error) {
      if (revision === loadRevision.current) setLoadError(error instanceof ApiRequestError ? error : new ApiRequestError("backend_error"));
    } finally {
      if (revision === loadRevision.current) setIsLoading(false);
    }
  }, [forecastHorizon]);

  useEffect(() => {
    let disposed = false;
    queueMicrotask(() => { if (!disposed) void loadData(); });
    const changed = () => { void loadData(); };
    window.addEventListener("avenqo:sources-changed", changed);
    return () => { disposed = true; loadRevision.current++; window.removeEventListener("avenqo:sources-changed", changed); };
  }, [loadData, tenantName, forecastHorizon]);

  useEffect(() => {
    let active = true;
    void apiFetch("/api/v1/global-intelligence/snapshot?mode=global&layers=sites", { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) return;
        const payload = await response.json() as { markers?: EarthMarker[] };
        if (active) setSiteMarkers(Array.isArray(payload.markers) ? payload.markers : []);
      })
      .catch(() => {
        if (active) setSiteMarkers([]);
      });
    return () => { active = false; };
  }, []);

  const navTabs = [
    { id: "overview", label: t.retail.overview, icon: ShoppingBag },
    { id: "sales", label: t.retail.sales, icon: TrendingUp },
    { id: "products", label: t.retail.products, icon: Package },
    { id: "customers", label: t.retail.customers, icon: Users },
    { id: "inventory", label: t.retail.inventory, icon: Warehouse },
    { id: "anomalies", label: t.retail.anomalies, icon: AlertTriangle },
    { id: "recommendations", label: t.retail.recommendations, icon: Lightbulb },
  ];

  // Helper to open the client's store safely
  const handleOpenStore = () => {
    const url = retailStatus?.store_url;
    if (url) {
      const fullUrl = url.startsWith("http://") || url.startsWith("https://") ? url : `https://${url}`;
      window.open(fullUrl, "_blank", "noopener,noreferrer");
    }
  };

  const filteredProducts = products.filter(
    (p) =>
      !searchFilter.trim() ||
      p.product_name.toLowerCase().includes(searchFilter.toLowerCase()) ||
      p.sku.toLowerCase().includes(searchFilter.toLowerCase()) ||
      p.product_category.toLowerCase().includes(searchFilter.toLowerCase()) ||
      p.id.toLowerCase().includes(searchFilter.toLowerCase()) ||
      p.source_record_id.toLowerCase().includes(searchFilter.toLowerCase())
  );

  const handleActionRoute = (e: React.MouseEvent<HTMLAnchorElement>, route: string) => {
    e.preventDefault();
    try {
      const url = new URL(route, window.location.origin);
      const productId = url.searchParams.get("product_id") || url.searchParams.get("search");
      if (productId) {
        setSearchFilter(productId);
      }
      if (url.pathname.includes("/products") || url.searchParams.get("tab") === "products") {
        setActiveTab("products");
      } else if (url.pathname.includes("/customers") || url.searchParams.get("tab") === "customers") {
        setActiveTab("customers");
      } else if (url.pathname.includes("/sales") || url.searchParams.get("tab") === "sales") {
        setActiveTab("sales");
      } else if (url.pathname.includes("/inventory") || url.searchParams.get("tab") === "inventory") {
        setActiveTab("inventory");
      } else if (url.pathname.includes("/forecasts") || url.searchParams.get("tab") === "forecasts") {
        setActiveTab("overview");
      } else if (url.pathname.includes("/anomalies") || url.searchParams.get("tab") === "anomalies") {
        setActiveTab("anomalies");
      } else if (url.pathname.includes("/recommendations") || url.searchParams.get("tab") === "recommendations") {
        setActiveTab("recommendations");
      }
      window.history.pushState({}, "", route);
    } catch {
      if (route.includes("products")) setActiveTab("products");
    }
  };
  const forecast = salesSummary?.forecast ?? null;
  const forecastPoints = forecast?.points ?? [];
  const catalog = getApplicationCatalog(locale);
  const anomalyCopy = RETAIL_ANOMALY_COPY[locale];

  const recommendationTitle = (recommendation: RetailRecommendation) => {
    const phase4d = catalog.phase4d;
    const productName = recommendation.affected_product?.name;
    if (recommendation.type === "revenue_decline") return catalog.dashboardHome.revenueDeclineTitle;
    if (recommendation.type === "revenue_growth") return catalog.dashboardHome.revenueGrowthTitle;
    if (recommendation.type === "product_decline") {
      return productName ? `${phase4d.productDeclineTitle} — ${productName}` : phase4d.productDeclineTitle;
    }
    if (recommendation.type === "product_growth") {
      return productName ? `${phase4d.productGrowthTitle} — ${productName}` : phase4d.productGrowthTitle;
    }
    if (recommendation.type === "product_concentration") {
      return productName ? `${phase4d.productConcentrationTitle} — ${productName}` : phase4d.productConcentrationTitle;
    }
    return productName ? `${retail.products}: ${productName}` : retail.recommendations;
  };
  const recommendationDescription = (recommendation: RetailRecommendation) => {
    const phase4d = catalog.phase4d;
    if (recommendation.type === "revenue_decline" || recommendation.type === "revenue_growth") {
      return catalog.dashboardHome.revenueChangedExplanation;
    }
    if (recommendation.type === "product_decline" || recommendation.type === "product_growth") {
      return phase4d.productRevenueChangedExplanation;
    }
    if (recommendation.type === "product_concentration") return phase4d.productConcentrationExplanation;
    return retail.recommendationsDescription;
  };
  const recommendationSource = (recommendation: RetailRecommendation) => {
    if (recommendation.source?.selection === "all") return SOURCE_SELECTOR_COPY[locale][1];
    const provider = recommendation.source?.provider === "shopify" ? "Shopify"
      : recommendation.source?.provider === "woocommerce" ? "WooCommerce"
      : null;
    return [provider, recommendation.source?.name].filter(Boolean).join(" · ");
  };
  const recommendationEvidence = (recommendation: RetailRecommendation) => {
    const current = recommendation.evidence?.current;
    if (typeof current !== "number" || !Number.isFinite(current)) return null;
    const isRevenue = recommendation.metric === "revenue" || recommendation.metric === "product_revenue";
    const formatted = isRevenue && recommendationsCurrency
      ? new Intl.NumberFormat(locale, { style: "currency", currency: recommendationsCurrency, maximumFractionDigits: 2 }).format(current)
      : recommendation.metric === "revenue_share"
        ? `${new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(current)}%`
        : new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(current);
    const metricLabel = recommendation.metric === "revenue_share"
      ? ""
      : isRevenue ? t.dashboard.revenue : retail.products;
    const change = recommendation.evidence?.change_percent;
    const changeLabel = typeof change === "number" && Number.isFinite(change)
      ? ` · ${new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(change)}%`
      : "";
    return `${metricLabel ? `${metricLabel}: ` : ""}${formatted}${changeLabel}`;
  };
  const sourceLabel = (source: RetailInventoryAnomaly["source"]) => {
    if (source?.selection === "all") return SOURCE_SELECTOR_COPY[locale][1];
    const provider = source?.provider === "shopify" ? "Shopify"
      : source?.provider === "woocommerce" ? "WooCommerce"
      : null;
    return [provider, source?.name].filter(Boolean).join(" · ");
  };
  const selectedSourceName = retailStatus?.source_context?.selection === "all"
    ? SOURCE_SELECTOR_COPY[locale][1]
    : [
        retailStatus?.source_context?.provider === "shopify" ? "Shopify"
          : retailStatus?.source_context?.provider === "woocommerce" ? "WooCommerce" : null,
        retailStatus?.source_context?.name,
      ].filter(Boolean).join(" · ");
  const sourceFileName = (retailStatus?.source_context?.name || "").toLowerCase();
  const historicalFile = retailStatus?.source_context?.selection === "dataset"
    || sourceFileName.endsWith(".csv")
    || sourceFileName.includes("superstore");
  const formatStock = (value: number) =>
    new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(value);
  const formatAnomalyValue = (value: number | null | undefined, metric?: string) => {
    if (value == null || !Number.isFinite(value)) return "—";
    if (metric === "product_revenue") {
      const code = salesSummary?.currency || recommendationsCurrency;
      if (!code) return new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(value);
      return formatMoney(value, code, locale, 0);
    }
    return `${formatStock(value)}${metric === "inventory_stock_quantity" ? ` ${retail.unit}` : ""}`;
  };
  const anomalyExplanation = (anom: RetailInventoryAnomaly) => {
    if (anom.type === "stockout" || anom.explanation === "inventory_stockout") return retail.stockoutRiskAlert;
    if (anom.type === "sales_drop" || anom.type === "sales_decline" || anom.explanation === "product_sales_dropped_to_zero" || anom.explanation === "product_revenue_declined") {
      return catalog.phase4d.productDeclineTitle;
    }
    return anomalyCopy.explanation;
  };
  const maxForecastValue = Math.max(1, ...forecastPoints.map((point) => Math.abs(point.value)));
  const forecastMethodLabel = forecast?.method === "trained_model"
    ? retail.forecastMethodModel
    : forecast?.method === "historical_weekly_mean"
      ? retail.forecastMethodHistorical
      : forecast?.method === "historical_chronological_forecast"
        ? (locale.startsWith("fr") ? "Projection chronologique (historique importé)" : "Chronological projection (historical dataset)")
        : retail.forecasts;
  const sourceCurrency = salesSummary?.currency || recommendationsCurrency || "";
  const formatSourceMoney = (value: number) => sourceCurrency
    ? formatMoney(value, sourceCurrency, locale, 0)
    : value.toLocaleString(locale, { maximumFractionDigits: 0 });
  const retailCounts: Array<{ label: string; value: number }> = [
    { label: retail.products, value: retailStatus?.product_count ?? products.length },
    { label: retail.sales, value: retailStatus?.order_count ?? orders.length },
    { label: retail.customers, value: retailStatus?.customer_count ?? customers.length },
    { label: retail.inventory, value: inventory.length },
  ];

  if (loadError) return <RequestFailure error={loadError} retry={() => { void loadData(); }} />;
  if (isLoading && !retailStatus) return <div role="status">{company.connectionsLoading}</div>;

  return (
    <div className="space-y-6 max-w-7xl mx-auto animate-in fade-in duration-200">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200/80 dark:border-white/[0.08]">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl sm:text-2xl font-extrabold tracking-tight text-slate-900 dark:text-[#F4F7FB]">
              {t.navigation.retailAi}
            </h1>
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-900/60">
              {t.retail.overview}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500 dark:text-[#94A3B8]">
            {t.retail.forecastDescription}
          </p>
          {retailStatus?.source_context?.state === "READY" && selectedSourceName && (
            <p className="mt-1 text-[11px] font-medium text-slate-600 dark:text-slate-300">
              {SOURCE_SELECTOR_COPY[locale][0]}: {selectedSourceName}
            </p>
          )}
          {retailStatus?.module_compatibility?.known && !retailStatus.module_compatibility.compatible && (
            <p
              role="status"
              data-testid="retail-source-incompatible"
              className="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200"
            >
              {locale === "fr"
                ? "La source sélectionnée n’est pas une source de commerce de détail : les chiffres ci-dessous reprennent ses lignes brutes et ne sont pas des ventes Retail fiables. Choisissez une source commerce pour des indicateurs pertinents."
                : "The selected source is not a retail source: the figures below reflect its raw rows and are not reliable Retail sales. Select a retail source for relevant indicators."}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {/* 5-State Clear Data Freshness & Connection Status Indicator */}
          {(() => {
            const freshnessStatus = retailStatus?.data_freshness?.freshness_status?.toUpperCase() || (retailStatus?.is_connected ? "LIVE" : "DISCONNECTED");

            if (historicalFile) {
              return (
                <div className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-900/60">
                  <Database size={13} className="text-amber-600" />
                  <span>{locale.startsWith("fr") ? `Fichier historique : ${selectedSourceName || "CSV sélectionné"}` : `Historical file: ${selectedSourceName || "selected CSV"}`}</span>
                </div>
              );
            }

            if (freshnessStatus === "ERROR" || freshnessStatus === "FAILED") {
              return (
                <div className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-rose-50 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-900/60">
                  <AlertCircle size={13} className="text-rose-600" />
                  <span>{locale.startsWith("fr") ? "Erreur de synchronisation" : "Sync Error"}</span>
                </div>
              );
            }

            if (freshnessStatus === "SYNCING" || freshnessStatus === "IN_PROGRESS") {
              return (
                <div className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-blue-50 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-900/60">
                  <RefreshCw size={13} className="animate-spin text-[#0076FF]" />
                  <span>{locale.startsWith("fr") ? "Synchronisation en cours" : "Sync In Progress"}</span>
                </div>
              );
            }

            if (freshnessStatus === "STALE") {
              return (
                <div className="flex items-center gap-2">
                  <div className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-900/60">
                    <AlertTriangle size={13} className="text-amber-600" />
                    <span>{locale.startsWith("fr") ? "Données périmées (Historique CSV)" : "Stale Data (Historical CSV)"}</span>
                  </div>
                  <Link
                    href="/integrations"
                    className="text-xs font-bold text-[#0076FF] hover:underline flex items-center gap-1"
                    title={locale.startsWith("fr") ? "Connecter Shopify pour des données temps réel" : "Connect Shopify for live real-time sync"}
                  >
                    <span>{locale.startsWith("fr") ? "Connecter boutique live" : "Connect live store"}</span>
                    <ArrowRight size={11} />
                  </Link>
                </div>
              );
            }

            if (retailStatus?.is_connected) {
              return (
                <div className="flex items-center gap-2">
                  <div className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-900/60">
                    <CheckCircle2 size={13} className="text-emerald-600" />
                    <span>{locale.startsWith("fr") ? "Connecté et synchronisé" : "Connected & Synchronized"}</span>
                  </div>
                  {retailStatus.store_url && (
                    <button
                      onClick={handleOpenStore}
                      className="flex items-center gap-1 text-xs font-semibold text-[#0076FF] hover:underline cursor-pointer"
                    >
                      <Store size={13} />
                      <span className="max-w-[140px] truncate">{retailStatus.store_url}</span>
                      <ExternalLink size={11} />
                    </button>
                  )}
                </div>
              );
            }

            return (
              <div className="flex items-center gap-2">
                <div className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                  <Database size={13} className="text-slate-500" />
                  <span>{locale.startsWith("fr") ? "Connexion requise" : "Connection Required"}</span>
                </div>
                <Link
                  href="/integrations"
                  className="text-xs font-semibold text-[#0076FF] hover:underline flex items-center gap-1"
                >
                  <span>{locale.startsWith("fr") ? "Connecter une boutique" : "Connect store"}</span>
                  <ArrowRight size={11} />
                </Link>
              </div>
            );
          })()}

        </div>
      </div>

      {/* 8-Tab Subnavigation Bar */}
      <HorizontalScroller>
        <nav className="flex w-max items-center gap-1 p-1 rounded-2xl bg-slate-100 dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08]">
          {navTabs.map((tab) => {
            const isActive = activeTab === tab.id;
            const Icon = tab.icon;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id as RetailSubTab)}
                className={`flex items-center gap-2 whitespace-nowrap px-3.5 py-2 rounded-xl text-xs font-semibold transition-all cursor-pointer ${
                  isActive
                    ? "bg-white dark:bg-[#172652] text-[#0076FF] dark:text-[#00D4FF] shadow-xs"
                    : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-[#F4F7FB] hover:bg-white/50 dark:hover:bg-white/[0.04]"
                }`}
              >
                <Icon
                  className={`w-4 h-4 ${
                    isActive ? "text-[#0076FF] dark:text-[#00D4FF]" : "text-slate-400"
                  }`}
                />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>
      </HorizontalScroller>

      {/* Tab 1: Overview backed by tenant source data */}
      {activeTab === "overview" && (
        <div className="space-y-6">
          <AvenqoCard variant="elevated" className="p-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-100 dark:border-white/[0.06]">
              <div>
                <h2 className="text-base font-bold text-slate-900 dark:text-[#F4F7FB]">
                  {retail.overview}
                </h2>
                <p className="mt-1 text-xs text-slate-500 dark:text-[#94A3B8]">
                  {isLoading
                    ? "—"
                    : historicalFile
                      ? (locale.startsWith("fr")
                        ? `${(retailStatus?.records_count ?? 0).toLocaleString(locale)} enregistrements du fichier ${selectedSourceName || "sélectionné"}. Ce n’est pas une boutique en direct.`
                        : `${(retailStatus?.records_count ?? 0).toLocaleString(locale)} records from ${selectedSourceName || "the selected file"}. This is not a live store.`)
                      : retailStatus?.is_connected
                      ? `${(retailStatus.records_count ?? 0).toLocaleString(locale)} ${connector.records}`
                      : t.common.insufficientData}
                </p>
              </div>
              {retailStatus?.last_synced_at && (
                <time
                  className="text-xs text-slate-500 dark:text-[#94A3B8]"
                  dateTime={retailStatus.last_synced_at}
                >
                  {new Date(retailStatus.last_synced_at).toLocaleString(locale)}
                </time>
              )}
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 pt-4">
              {retailCounts.map((metric) => (
                <div key={metric.label} className="rounded-lg border border-slate-200/80 dark:border-white/[0.08] p-4">
                  <div className="text-xs font-medium text-slate-500 dark:text-[#94A3B8]">
                    {metric.label}
                  </div>
                  <div className="mt-1 text-xl font-bold text-slate-900 dark:text-[#F4F7FB]">
                    {isLoading ? "—" : metric.value.toLocaleString(locale)}
                  </div>
                </div>
              ))}
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 pt-4">
              <div className="rounded-lg border border-slate-200/80 dark:border-white/[0.08] p-4">
                <div className="text-xs font-medium text-slate-500">{locale.startsWith("fr") ? "Ventes brutes" : "Gross sales"}</div>
                <div className="mt-1 text-xl font-bold">{salesSummary?.summary ? formatSourceMoney(salesSummary.summary.revenue) : "—"}</div>
              </div>
              <div className="rounded-lg border border-slate-200/80 dark:border-white/[0.08] p-4">
                <div className="text-xs font-medium text-slate-500">{locale.startsWith("fr") ? "Remboursements" : "Refunds"}</div>
                <div className="mt-1 text-sm font-semibold">{locale.startsWith("fr") ? "Non fournis par la source" : "Not provided by the source"}</div>
              </div>
              <div className="rounded-lg border border-slate-200/80 dark:border-white/[0.08] p-4">
                <div className="text-xs font-medium text-slate-500">{locale.startsWith("fr") ? "Ventes nettes" : "Net sales"}</div>
                <div className="mt-1 text-sm font-semibold">{locale.startsWith("fr") ? "Indisponibles sans remboursements" : "Unavailable without refunds"}</div>
              </div>
              <div className="rounded-lg border border-slate-200/80 dark:border-white/[0.08] p-4">
                <div className="text-xs font-medium text-slate-500">{locale.startsWith("fr") ? "Transactions" : "Transactions"}</div>
                <div className="mt-1 text-xl font-bold">{salesSummary?.summary ? salesSummary.summary.orders.toLocaleString(locale) : "—"}</div>
              </div>
            </div>
            <div className="pt-4">
              <EarthGlobe
                markers={siteMarkers}
                ariaLabel={locale.startsWith("fr") ? "Globe des établissements enregistrés" : "Globe of stored establishments"}
                emptyMessage={locale.startsWith("fr") ? "Aucun établissement n’a de coordonnées enregistrées." : "No establishment has stored coordinates."}
                fallbackMessage={locale.startsWith("fr") ? "Le rendu terrestre 3D n’est pas disponible sur cet appareil." : "3D Earth rendering is unavailable on this device."}
              />
            </div>
          </AvenqoCard>
        </div>
      )}

      {/* Tab 3: Products (PRODUITS) — Real synchronized products from database */}
      {activeTab === "products" && (
        <div className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="relative flex-1 max-w-md">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={searchFilter}
                onChange={(e) => setSearchFilter(e.target.value)}
                placeholder={t.shell.searchPlaceholder}
                className="w-full bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] rounded-xl pl-9 pr-3 py-2 text-xs text-slate-900 dark:text-[#F4F7FB] placeholder-slate-400 outline-none focus:border-[#0076FF]"
              />
            </div>

            <div className="flex items-center gap-2">
              <span className="text-xs text-slate-500 font-medium">
                {products.length.toLocaleString(locale)} {connector.records}
              </span>
              <button
                onClick={loadData}
                disabled={isLoading}
                className="p-2 rounded-xl border border-slate-200 dark:border-white/[0.08] hover:bg-slate-100 dark:hover:bg-white/[0.04] text-slate-600 dark:text-slate-300"
              >
                <RefreshCw size={14} className={isLoading ? "animate-spin text-[#0076FF]" : ""} />
              </button>
            </div>
          </div>

          {isLoading ? (
            <TableSkeleton rows={6} columns={5} />
          ) : products.length > 0 ? (
            <AvenqoCard variant="default" className="overflow-hidden p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="bg-slate-50/80 dark:bg-[#060B13]/60 border-b border-slate-200/80 dark:border-white/[0.08] text-slate-500 dark:text-slate-400 font-semibold">
                      <th className="py-3 px-4">{retail.products}</th>
                      <th className="py-3 px-4">SKU</th>
                      <th className="py-3 px-4">{retail.overview}</th>
                      <th className="py-3 px-4 text-right">{retail.sales}</th>
                      <th className="py-3 px-4 text-center">{retail.inventory}</th>
                      <th className="py-3 px-4 text-center">{integrations.statusConnected}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-white/[0.04]">
                    {filteredProducts.map((p) => (
                      <tr
                        key={p.id}
                        className="hover:bg-slate-50/60 dark:hover:bg-white/[0.02] transition-colors"
                      >
                        <td className="py-3 px-4">
                          <div className="font-semibold text-slate-900 dark:text-[#F4F7FB]">
                            {p.product_name}
                          </div>
                          <div className="text-[10px] text-slate-400 uppercase">
                            {connector.connection} : {p.provider}
                          </div>
                        </td>
                        <td className="py-3 px-4 font-mono text-[11px] text-slate-600 dark:text-slate-300">
                          {p.sku}
                        </td>
                        <td className="py-3 px-4 text-slate-600 dark:text-slate-400">
                          {p.product_category}
                        </td>
                        <td className="py-3 px-4 text-right font-bold text-slate-900 dark:text-[#F4F7FB]">
                          {sourceCurrency
                            ? <DisplayAmount amount={p.unit_price} currency={sourceCurrency} locale={locale} align="end" />
                            : p.unit_price.toLocaleString(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                        </td>
                        <td className="py-3 px-4 text-center">
                          <span
                            className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold ${
                              p.stock_quantity <= 5
                                ? "bg-rose-100 text-rose-700 dark:bg-rose-950/40 dark:text-rose-400"
                                : p.stock_quantity <= 15
                                ? "bg-amber-100 text-amber-700 dark:bg-amber-950/40 dark:text-amber-400"
                                : "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400"
                            }`}
                          >
                            {p.stock_quantity} u
                          </span>
                        </td>
                        <td className="py-3 px-4 text-center">
                          <StatusBadge
                            status={p.stock_quantity > 0 ? "connected" : "needs_attention"}
                            label={p.stock_quantity > 0 ? "En stock" : "Rupture"}
                            size="sm"
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </AvenqoCard>
          ) : (
            <AvenqoCard variant="default" className="p-8">
              <EmptyState
                title={retail.noData}
                description="Connectez votre boutique en ligne (WooCommerce, Shopify...) ou importez vos données pour charger vos produits réels dans Avenqo."
                actionLabel="Connecter ou importer ma boutique"
                onAction={() => {
                  window.location.href = "/integrations";
                }}
              />
            </AvenqoCard>
          )}
        </div>
      )}

      {/* Tab 2: Sales (VENTES) — Real orders */}
      {activeTab === "sales" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <span className="text-xs text-slate-500 font-medium">
              {orders.length.toLocaleString(locale)} {connector.records}
            </span>
          </div>

          {isLoading ? (
            <TableSkeleton rows={6} columns={5} />
          ) : orders.length > 0 ? (
            <AvenqoCard variant="default" className="overflow-hidden p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="bg-slate-50/80 dark:bg-[#060B13]/60 border-b border-slate-200/80 dark:border-white/[0.08] text-slate-500 dark:text-slate-400 font-semibold">
                      <th className="py-3 px-4">{t.crm.tabs.appointments}</th>
                      <th className="py-3 px-4">{retail.customers}</th>
                      <th className="py-3 px-4 text-right">{retail.sales}</th>
                      <th className="py-3 px-4 text-center">{integrations.statusConnected}</th>
                      <th className="py-3 px-4 text-right">{t.crm.calendar.today}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-white/[0.04]">
                    {orders.map((o) => (
                      <tr key={o.id} className="hover:bg-slate-50/60 dark:hover:bg-white/[0.02]">
                        <td className="py-3 px-4 font-mono font-bold text-slate-900 dark:text-[#F4F7FB]">
                          #{o.order_number}
                        </td>
                        <td className="py-3 px-4 text-slate-700 dark:text-slate-300">
                          {o.customer_name}
                        </td>
                        <td className="py-3 px-4 text-right font-bold text-slate-900 dark:text-[#F4F7FB]">
                          <DisplayAmount amount={o.total_amount} currency={o.currency} locale={locale} onDate={o.created_at ? o.created_at.slice(0, 10) : null} align="end" />
                        </td>
                        <td className="py-3 px-4 text-center">
                          <StatusBadge status="connected" label={o.status} size="sm" />
                        </td>
                        <td className="py-3 px-4 text-right text-slate-400 text-[11px]">
                          {o.created_at ? new Date(o.created_at).toLocaleDateString() : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </AvenqoCard>
          ) : (
            <AvenqoCard variant="default" className="p-8">
              <EmptyState
                title={retail.noData}
                description="Connectez votre boutique en ligne pour importer vos ventes et calculer vos prévisions d'encaissements."
                actionLabel="Connecter ma boutique"
                onAction={() => {
                  window.location.href = "/integrations";
                }}
              />
            </AvenqoCard>
          )}
        </div>
      )}

      {/* Tab 4: Customers (CLIENTS) */}
      {activeTab === "customers" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <span className="text-xs text-slate-500 font-medium">
              {customers.length.toLocaleString(locale)} {connector.records}
            </span>
          </div>

          {isLoading ? (
            <TableSkeleton rows={6} columns={4} />
          ) : customers.length > 0 ? (
            <AvenqoCard variant="default" className="overflow-hidden p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="bg-slate-50/80 dark:bg-[#060B13]/60 border-b border-slate-200/80 dark:border-white/[0.08] text-slate-500 dark:text-slate-400 font-semibold">
                      <th className="py-3 px-4">{retail.customers}</th>
                      <th className="py-3 px-4">{retail.email}</th>
                      <th className="py-3 px-4 text-right">{retail.customers}</th>
                      <th className="py-3 px-4 text-center">{retail.sales}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-white/[0.04]">
                    {customers.map((c) => (
                      <tr key={c.id} className="hover:bg-slate-50/60 dark:hover:bg-white/[0.02]">
                        <td className="py-3 px-4 font-semibold text-slate-900 dark:text-[#F4F7FB]">
                          {c.name}
                        </td>
                        <td className="py-3 px-4 font-mono text-slate-500">{c.email}</td>
                        <td className="py-3 px-4 text-right font-bold text-slate-900 dark:text-[#F4F7FB]">
                          {sourceCurrency
                            ? <DisplayAmount amount={c.total_spent} currency={sourceCurrency} locale={locale} align="end" />
                            : c.total_spent.toLocaleString(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                        </td>
                        <td className="py-3 px-4 text-center font-semibold text-slate-700 dark:text-slate-300">
                          {c.orders_count}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </AvenqoCard>
          ) : (
            <AvenqoCard variant="default" className="p-8">
              <EmptyState
                title={retail.noData}
                description="Connectez vos flux e-commerce pour générer la vue 360° et la segmentation RFM prédictive."
                actionLabel="Connecter ma boutique"
                onAction={() => {
                  window.location.href = "/integrations";
                }}
              />
            </AvenqoCard>
          )}
        </div>
      )}

      {/* Tab 5: Inventory (INVENTAIRE) */}
      {activeTab === "inventory" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <span className="text-xs text-slate-500 font-medium">
              {retail.inventoryCount.replace("{count}", inventory.length.toLocaleString(locale))}
            </span>
          </div>

          {isLoading ? (
            <TableSkeleton rows={6} columns={4} />
          ) : inventory.length > 0 ? (
            <AvenqoCard variant="default" className="overflow-hidden p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="bg-slate-50/80 dark:bg-[#060B13]/60 border-b border-slate-200/80 dark:border-white/[0.08] text-slate-500 dark:text-slate-400 font-semibold">
                      <th className="py-3 px-4">{retail.products}</th>
                      <th className="py-3 px-4">SKU</th>
                      <th className="py-3 px-4 text-center">{retail.inventory}</th>
                      <th className="py-3 px-4 text-center">{retail.anomalies}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-white/[0.04]">
                    {inventory.map((item) => (
                      <tr key={item.id} className="hover:bg-slate-50/60 dark:hover:bg-white/[0.02]">
                        <td className="py-3 px-4 font-semibold text-slate-900 dark:text-[#F4F7FB]">
                          {item.product_name}
                        </td>
                        <td className="py-3 px-4 font-mono text-slate-500">{item.sku}</td>
                        <td className="py-3 px-4 text-center font-bold">
                          <span
                            className={`px-2.5 py-1 rounded-full text-xs ${
                              item.status === "critical"
                                ? "bg-rose-100 text-rose-700 dark:bg-rose-950/50 dark:text-rose-400"
                                : item.status === "warning"
                                ? "bg-amber-100 text-amber-700 dark:bg-amber-950/50 dark:text-amber-400"
                                : "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-400"
                            }`}
                          >
                            {item.stock_quantity === null
                              ? "—"
                              : `${item.stock_quantity.toLocaleString(locale)} ${retail.unit}`}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-center">
                          {item.status === "critical" ? (
                            <span className="text-xs font-bold text-rose-600 flex items-center justify-center gap-1">
                              <AlertTriangle size={13} />
                              <span>{retail.stockoutRiskAlert}</span>
                            </span>
                          ) : item.status === "warning" ? (
                            <span className="text-xs font-semibold text-amber-600">{retail.overstockAlert}</span>
                          ) : (
                            <span className="text-xs text-emerald-600 font-medium">{integrations.statusConnected}</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </AvenqoCard>
          ) : (
            <AvenqoCard variant="default" className="p-8">
              <EmptyState
                title={retail.noData}
                description="Synchronisez votre boutique WooCommerce ou Shopify pour activer le suivi en direct des stocks."
                actionLabel="Connecter ma boutique"
                onAction={() => {
                  window.location.href = "/integrations";
                }}
              />
            </AvenqoCard>
          )}
        </div>
      )}

      {/* Tab 6: Demand Forecast Module */}
      {activeTab === "forecasts" && (
        isLoading ? (
          <ChartSkeleton />
        ) : forecast ? (
          <AvenqoCard variant="default" className="space-y-5 p-6">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-slate-100 dark:border-white/[0.06] pb-4">
              <div>
                <h2 className="text-base font-bold text-slate-900 dark:text-[#F4F7FB]">
                  {retail.forecasts}
                </h2>
                <p className="mt-1 text-xs text-slate-500 dark:text-[#94A3B8]">
                  {forecastMethodLabel}
                </p>
              </div>

              {/* Horizon Switcher (7j, 30j, 90j) */}
              <div className="flex items-center gap-2">
                <div className="inline-flex rounded-xl p-1 bg-slate-100 dark:bg-[#111D3D] border border-slate-200/80 dark:border-white/[0.08] text-xs">
                  <button
                    onClick={() => setForecastHorizon("7d")}
                    className={`px-3 py-1.5 rounded-lg font-semibold transition-colors ${
                      forecastHorizon === "7d"
                        ? "bg-white dark:bg-[#172652] text-slate-900 dark:text-[#F4F7FB] shadow-2xs"
                        : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
                    }`}
                  >
                    7 {locale.startsWith("fr") ? "jours" : "days"}
                  </button>
                  <button
                    onClick={() => setForecastHorizon("30d")}
                    className={`px-3 py-1.5 rounded-lg font-semibold transition-colors ${
                      forecastHorizon === "30d"
                        ? "bg-white dark:bg-[#172652] text-slate-900 dark:text-[#F4F7FB] shadow-2xs"
                        : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
                    }`}
                  >
                    30 {locale.startsWith("fr") ? "jours" : "days"}
                  </button>
                  <button
                    onClick={() => setForecastHorizon("90d")}
                    className={`px-3 py-1.5 rounded-lg font-semibold transition-colors ${
                      forecastHorizon === "90d"
                        ? "bg-white dark:bg-[#172652] text-slate-900 dark:text-[#F4F7FB] shadow-2xs"
                        : "text-slate-600 dark:text-[#94A3B8] hover:text-slate-900 dark:hover:text-white"
                    }`}
                  >
                    90 {locale.startsWith("fr") ? "jours" : "days"}
                  </button>
                </div>
              </div>

              {/* Forecast Totals (Revenue + Orders) */}
              <div className="flex items-center gap-6">
                <div className="text-right">
                  <div className="text-xl font-bold text-slate-900 dark:text-[#F4F7FB]">
                    {sourceCurrency
                      ? <DisplayAmount amount={forecast.forecasted_total} currency={sourceCurrency} locale={locale} align="end" />
                      : formatSourceMoney(forecast.forecasted_total)}
                  </div>
                  <div className="text-xs text-slate-500 dark:text-[#94A3B8]">
                    {retail.sales}
                  </div>
                </div>
                {forecast.forecasted_orders != null && (
                  <div className="text-right pl-4 border-l border-slate-200 dark:border-white/[0.08]">
                    <div className="text-xl font-bold text-[#0076FF] dark:text-[#00D4FF]">
                      {forecast.forecasted_orders.toLocaleString(locale)}
                    </div>
                    <div className="text-xs text-slate-500 dark:text-[#94A3B8]">
                      {locale.startsWith("fr") ? "Commandes prévues" : "Projected orders"}
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Historical Context Badge / Alert */}
            {forecast.historical_context && (
              <div className="flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl bg-blue-50/80 dark:bg-blue-950/40 border border-blue-200/60 dark:border-blue-900/40 text-blue-800 dark:text-blue-300 text-xs">
                <Sparkles className="w-4 h-4 text-[#0076FF] shrink-0" />
                <span className="font-medium">{forecast.historical_context}</span>
              </div>
            )}

            {forecastPoints.length > 0 ? (
              <div className="space-y-4">
                <div className="flex h-56 items-end gap-3 pt-6">
                  {forecastPoints.map((point) => {
                    const hasBounds = point.lower_bound != null && point.upper_bound != null;
                    const isNumericPeriod = /^\d+$/.test(point.period);
                    const isWeekGranularity = forecast?.granularity === "week";
                    const periodLabel = isWeekGranularity && isNumericPeriod
                      ? (locale.startsWith("fr") ? `Semaine ${point.period}` : `Week ${point.period}`)
                      : point.period;
                    const tooltipText = [
                      periodLabel,
                      `${locale.startsWith("fr") ? "Chiffre d'affaires prévu, devise d'origine" : "Forecast sales, original currency"}: ${formatSourceMoney(point.value)}`,
                      hasBounds ? `${locale.startsWith("fr") ? "Intervalle estimé (±1.96 σ), devise d'origine" : "Estimated interval (±1.96 σ), original currency"}: [${formatSourceMoney(point.lower_bound!)} – ${formatSourceMoney(point.upper_bound!)}]` : null,
                      point.orders_volume != null ? `Volume: ${point.orders_volume} commandes` : null,
                    ].filter(Boolean).join("\n");

                    return (
                      <div key={point.period} className="flex h-full flex-1 flex-col items-center justify-end gap-2 group relative">
                        <div
                          className="w-full max-w-14 rounded-t bg-gradient-to-t from-[#0076FF] to-[#00D4FF] hover:opacity-90 transition-all cursor-pointer relative"
                          style={{ height: `${Math.max(8, Math.abs(point.value) / maxForecastValue * 100)}%` }}
                          title={tooltipText}
                        >
                          {point.orders_volume != null && (
                            <span className="absolute -top-5 left-1/2 -translate-x-1/2 text-[10px] font-mono font-semibold text-slate-600 dark:text-slate-300 whitespace-nowrap">
                              {point.orders_volume} cmd
                            </span>
                          )}
                        </div>
                        <span className="text-xs font-medium text-slate-600 dark:text-[#94A3B8] text-center whitespace-nowrap">
                          {periodLabel}
                        </span>
                        {hasBounds && (
                          <span className="text-[9px] text-slate-400 font-mono -mt-1 hidden sm:inline">
                            ±{formatSourceMoney(Math.round((point.upper_bound! - point.lower_bound!) / 2))}
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : (
              <p className="text-sm text-slate-500 dark:text-[#94A3B8]">
                {retail.forecastUnavailable}
              </p>
            )}
          </AvenqoCard>
        ) : (
          <EmptyState
            title={retail.forecasts}
            description={
              salesSummary?.forecast_unavailable_reason === "insufficient_weekly_history"
                ? retail.forecastNeedHistory
                : retail.forecastUnavailable
            }
          />
        )
      )}

      {/* Tab 7: Anomalies & Stock Alerts */}
      {activeTab === "anomalies" && (
        <div className="space-y-6">
          <AvenqoCard variant="default" className="p-6">
            <div className="pb-4 mb-4 border-b border-slate-100 dark:border-white/[0.06]">
              <h3 className="text-base font-bold text-slate-900 dark:text-[#F4F7FB]">
                {retail.anomalies}
              </h3>
              <p className="mt-1 text-xs text-slate-500 dark:text-[#94A3B8]">
                {retail.anomalyDescription}
              </p>
            </div>

            <div className="space-y-4">
              {stockAnomalies.length > 0 ? (
                stockAnomalies.map((anom) => (
                  <div
                    key={anom.id}
                    className={`p-4 rounded-2xl border flex flex-col sm:flex-row sm:items-center justify-between gap-4 ${
                      anom.severity === "critical"
                        ? "bg-rose-50/40 dark:bg-rose-950/20 border-rose-200 dark:border-rose-900/50"
                        : "bg-amber-50/40 dark:bg-amber-950/20 border-amber-200 dark:border-amber-900/50"
                    }`}
                  >
                    <div className="flex items-start gap-3">
                      <div
                        className={`p-2 rounded-xl text-white ${
                          anom.severity === "critical" ? "bg-rose-600" : "bg-amber-600"
                        }`}
                      >
                        <AlertTriangle className="w-5 h-5" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-bold text-slate-900 dark:text-[#F4F7FB]">
                            {anom.product}
                          </span>
                          <span className="text-[10px] font-mono text-slate-400">({anom.sku})</span>
                        </div>
                        <p className="text-xs text-slate-600 dark:text-[#94A3B8] mt-1">
                          {anomalyExplanation(anom)}
                        </p>
                        {sourceLabel(anom.source) && (
                          <p className="text-[10px] text-slate-500 dark:text-slate-400 mt-1">
                            {sourceLabel(anom.source)}
                          </p>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-4 text-xs">
                      <div className="text-right">
                        <div className="font-bold text-slate-900 dark:text-[#F4F7FB]">
                          {anomalyCopy.observed}: {anom.metric === "product_revenue" && sourceCurrency && Number.isFinite(anom.observed_value)
                            ? <DisplayAmount amount={anom.observed_value} currency={sourceCurrency} locale={locale} />
                            : formatAnomalyValue(anom.observed_value, anom.metric)}
                        </div>
                        <div className="text-[10px] text-slate-400">
                          {anomalyCopy.expectedRange}: {anom.metric === "product_revenue" && sourceCurrency
                            ? <><DisplayAmount amount={anom.expected_range.lower} currency={sourceCurrency} locale={locale} />{anom.expected_range.upper == null ? "+" : <>–<DisplayAmount amount={anom.expected_range.upper} currency={sourceCurrency} locale={locale} /></>}</>
                            : <>{formatAnomalyValue(anom.expected_range.lower, anom.metric)}{anom.expected_range.upper == null ? "+" : `–${formatAnomalyValue(anom.expected_range.upper, anom.metric)}`}</>}
                        </div>
                        <div className="text-[10px] text-slate-400">
                          {anomalyCopy.difference}: {anom.metric === "product_revenue" && sourceCurrency && Number.isFinite(anom.delta)
                            ? <DisplayAmount amount={anom.delta} currency={sourceCurrency} locale={locale} />
                            : formatAnomalyValue(anom.delta, anom.metric)}
                        </div>
                      </div>
                      <button
                        onClick={() => setActiveTab("products")}
                        className="px-3 py-1.5 rounded-xl bg-white dark:bg-[#111D3D] border border-slate-200 dark:border-white/[0.1] font-semibold text-xs text-slate-800 dark:text-[#F4F7FB] hover:bg-slate-50 dark:hover:bg-[#172652] transition-colors"
                      >
                        {retail.products}
                      </button>
                    </div>
                  </div>
                ))
              ) : (
                <div className="p-6 text-center text-slate-400 text-xs">
                  {anomalyState === "insufficient_data" ? t.common.insufficientData : anomalyCopy.none}
                </div>
              )}
            </div>
          </AvenqoCard>
        </div>
      )}

      {/* Tab 8: Recommendations */}
      {activeTab === "recommendations" && (
        <AvenqoCard variant="default" className="p-6 space-y-4">
          <div className="pb-3 border-b border-slate-100 dark:border-white/[0.06]">
            <h3 className="text-base font-bold text-slate-900 dark:text-[#F4F7FB]">
              {retail.recommendations}
            </h3>
          </div>

          <div className="space-y-3">
            {isLoading ? (
              <TableSkeleton rows={3} columns={2} />
            ) : recommendations.length > 0 ? (
              recommendations.map((recommendation) => (
                <div key={recommendation.id} className="flex items-start gap-3 rounded-lg border border-slate-200/80 dark:border-white/[0.08] p-4">
                  <Lightbulb className="mt-0.5 h-5 w-5 shrink-0 text-[#0076FF]" />
                  <div>
                    <h4 className="text-xs font-bold text-slate-900 dark:text-[#F4F7FB]">
                      {recommendationTitle(recommendation)}
                    </h4>
                    <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
                      {recommendationDescription(recommendation)}
                    </p>
                    {recommendationSource(recommendation) && (
                      <p className="mt-2 text-[11px] text-slate-500 dark:text-slate-400">
                        {recommendationSource(recommendation)}
                      </p>
                    )}
                    {(recommendation.metric === "revenue" || recommendation.metric === "product_revenue") && sourceCurrency && typeof recommendation.evidence?.current === "number" ? (
                      <p className="mt-1 text-[11px] font-medium text-slate-600 dark:text-slate-300">
                        <DisplayAmount amount={recommendation.evidence.current} currency={sourceCurrency} locale={locale} />
                      </p>
                    ) : recommendationEvidence(recommendation) && (
                      <p className="mt-1 text-[11px] font-medium text-slate-600 dark:text-slate-300">
                        {recommendationEvidence(recommendation)}
                      </p>
                    )}
                    {recommendation.action_route?.startsWith("/") && (
                      <Link
                        href={recommendation.action_route}
                        onClick={(e) => handleActionRoute(e, recommendation.action_route!)}
                        className="mt-2.5 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-500/10 hover:bg-blue-500/20 text-xs font-semibold text-[#0076FF] transition-colors"
                      >
                        {recommendation.action_route.includes("products")
                          ? (locale.startsWith("fr") ? "Consulter les produits" : "View products")
                          : recommendation.action_route.includes("customers")
                          ? (locale.startsWith("fr") ? "Consulter les clients" : "View customers")
                          : recommendation.action_route.includes("sales")
                          ? (locale.startsWith("fr") ? "Consulter les ventes" : "View sales")
                          : retail.products}
                        <ArrowRight size={12} />
                      </Link>
                    )}
                  </div>
                </div>
              ))
            ) : recommendationState === "INSUFFICIENT_DATA" ? (
              <EmptyState title={retail.recommendations} description={retail.recommendationsNeedOrders} />
            ) : (
              <EmptyState title={retail.recommendations} description={retail.recommendationsUnavailable} />
            )}
          </div>
        </AvenqoCard>
      )}
    </div>
  );
}
