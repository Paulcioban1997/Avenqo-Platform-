"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  Clock3,
  Filter,
  Globe2,
  History,
  Layers,
  Plus,
  Radio,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  WifiOff,
} from "lucide-react";
import { useSession } from "@/lib/session-context";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch } from "@/lib/api-request";
import { useWorkspacePreference, isPreferenceString, isLiveWindow } from "@/lib/use-workspace-preference";
import { getLiveBiCopy } from "@/lib/i18n/live-bi-copy";
import { officialSpaceLabel } from "@/lib/i18n/global-v3-copy";
import {
  liveEventLabel,
  liveModeLabel,
  liveRecommendationLabel,
  liveStatusLabel,
} from "@/lib/i18n/live-labels";
import { companySectorLabel } from "@/lib/sectors/company-sectors";
import { liveSectorChartSpec } from "@/lib/sectors/live-sector-charts";
import { fillTemplate, getLiveOpsCopy } from "@/lib/i18n/live-ops-copy";
import type { LocaleCode } from "@/lib/i18n/types";
import { LiveSetupAssistant } from "@/components/dashboard/live-setup-assistant";
import { LiveDemoWorkspace } from "@/components/dashboard/live-demo-workspace";
import { LiveDrilldownPanel, type LiveDrilldownRequest } from "@/components/dashboard/live-drilldown-panel";
import { EarthGlobe, type EarthMarker } from "@/components/global-intelligence/earth-globe";
import {
  LiveComparisonBars,
  LiveDistributionBars,
  LiveDonut,
  LiveDualAxisSeries,
  LiveHourlyHistogram,
} from "@/components/dashboard/live-charts";

interface LiveKpiItem {
  key: string;
  label_fr: string;
  label_en: string;
  unit: string;
  value: number;
  previous_value: number;
  delta_percent: number | null;
  currency?: string | null;
}

interface LiveEventItem {
  id: string;
  seq_id: number;
  event_type: string;
  sector_code: string;
  source_mode: string;
  product_or_service?: string | null;
  occurred_at: string;
  received_at?: string | null;
  amount?: number | null;
  currency: string;
  status: string;
  out_of_order: boolean;
  provenance: string;
}

interface LiveSourceItem {
  id: string;
  name: string;
  mode: string;
  provider: string;
  connection_status: string;
  is_live: boolean;
  freshness_label_fr: string;
  freshness_label_en: string;
  refresh_frequency_sec: number;
  last_sync_at?: string | null;
  events_processed_count: number;
  error_count: number;
  last_error?: string | null;
}

interface SectorOption {
  sector_code: string;
  name_fr: string;
  name_en: string;
  is_primary?: boolean;
  default_event_types?: string[];
}

interface ComparisonBucket {
  events: number;
  previous_events: number;
  events_delta_percent: number | null;
  revenue: number;
  previous_revenue: number;
  revenue_delta_percent: number | null;
}

interface LiveDashboardData {
  company_id: string;
  actor_user_id: string;
  company_name: string;
  currency: string;
  window_days: number;
  latest_seq_id: number;
  live_status: string;
  is_live: boolean;
  freshness_label_fr: string;
  freshness_label_en: string;
  last_sync_at?: string | null;
  seconds_since_last?: number | null;
  active_sectors: SectorOption[];
  primary_sector: SectorOption;
  company_sector_profile?: {
    primary: { code: string; label?: string; label_fr?: string; label_en?: string };
    secondary: Array<{ code: string; label?: string; label_fr?: string; label_en?: string }>;
    recommended_modules?: string[];
    needs_confirmation?: boolean;
  };
  kpis: LiveKpiItem[];
  financial_lifecycle: {
    operations_count: number;
    sales_recorded: number;
    invoices_issued: number;
    payment_authorized: number;
    payment_received: number;
    confirmed_bank_settlement: number;
    refunds: number;
    expenses: number;
  };
  series: Array<{ period: string; revenue: number; settled: number; events: number }>;
  hourly_activity?: Array<{ period: string; events: number }>;
  comparisons?: {
    hour: ComparisonBucket;
    day: ComparisonBucket;
    week: ComparisonBucket;
    month: ComparisonBucket;
  };
  distributions?: {
    by_product_or_service: Array<{ key: string; value: number }>;
    by_event_type: Array<{ key: string; value: number }>;
    by_site: Array<{ key: string; value: number }>;
    by_category: Array<{ key: string; value: number }>;
  };
  filter_options?: {
    products: Array<{ key: string; count: number }>;
    sources: Array<{ id: string; name: string; mode: string }>;
  };
  recent_events: LiveEventItem[];
  demo_events?: LiveEventItem[];
  sources: LiveSourceItem[];
  establishments: Array<{ id: string; label: string; subdivision_code?: string | null }>;
  triggered_alerts: Array<{ id: string; name: string; metric_key: string; current_value: number; threshold: number; severity: string }>;
  recommendations?: Array<{ id: string; severity: string; code: string; href?: string; observed?: Record<string, unknown> }>;
  module_links?: Array<{ module: string; href: string }>;
  setup_assistant?: { has_live_source?: boolean; has_real_ops?: boolean };
  demo_mode?: { enabled: boolean; isolated: boolean; affects_kpis: boolean; accounting_writes: boolean; demo_event_count: number };
  open_dead_letters_count: number;
  metrics: { avg_ingestion_latency_ms: number; duplicates_prevented: number; active_sse_connections: number };
  empty?: boolean;
}

interface OfflineQueuedOp {
  expected_company_id: string;
  expected_user_id: string;
  idempotency_key: string;
  event_type: string;
  sector_code: string;
  product_or_service: string;
  amount: number | null;
  occurred_at: string;
  is_demo?: boolean;
}

const OFFLINE_STORAGE_KEY = "avenqo_live_offline_queue_v1";
const DEMO_PREF_KEY = "demo";
const AUTO_REFRESH_SECONDS = 20;
const AUTO_REFRESH_SECONDS_STREAMING = 60;

const RETAIL_HIDE_SECTORS = new Set([
  "healthcare_services",
  "hair_barbershop",
  "wellness_beauty",
  "transport_logistics",
  "manufacturing_industry",
]);

function sourceLabeledLive(src: LiveSourceItem): boolean {
  if (src.mode === "file_import" || src.connection_status === "historical_import") return false;
  return src.is_live;
}

function eventIsHistorical(ev: LiveEventItem): boolean {
  if (ev.source_mode === "file_import") return true;
  const provenance = (ev.provenance || "").toLowerCase();
  return provenance.includes("historical_import") || provenance.startsWith("dataset:");
}

function eventIsDemo(ev: LiveEventItem): boolean {
  const provenance = (ev.provenance || "").toLowerCase();
  return provenance.includes("live_demo") || provenance.includes("demo_simulation");
}

function sectorName(sec: SectorOption | undefined, isFr: boolean): string {
  if (!sec) return "";
  return isFr ? sec.name_fr : sec.name_en;
}

function deltaClass(delta: number | null | undefined): string {
  if (delta == null) return "text-slate-500";
  return delta >= 0 ? "text-emerald-500" : "text-rose-500";
}

export interface LiveOtherMode {
  id: string;
  label: string;
}

function CountdownLabel({ nextAt, template, fallback }: { nextAt: number | null; template: string; fallback: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (nextAt === null) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [nextAt]);
  if (nextAt === null) return <>{fallback}</>;
  return <>{fillTemplate(template, { s: Math.max(0, Math.ceil((nextAt - now) / 1000)) })}</>;
}

export function LiveDashboardPanel({
  locale,
  otherModes = [],
  onOpenMode,
}: {
  locale: LocaleCode | string;
  otherModes?: LiveOtherMode[];
  onOpenMode?: (mode: string) => void;
}) {
  const isFr = String(locale || "fr").toLowerCase().startsWith("fr");
  const copy = getLiveBiCopy(locale);
  const ops = getLiveOpsCopy(locale);
  const { identity } = useSession();
  const companyId = identity?.company.id;
  const userId = identity?.user.id;
  const permissions = identity?.user.permissions;
  const canManageLive = permissions ? permissions.includes("live:manage") : true;
  const canEnterOps = permissions ? permissions.includes("live:write_ops") || permissions.includes("live:manage") : true;
  const queueKey = companyId && userId ? `${OFFLINE_STORAGE_KEY}:${companyId}:${userId}` : null;
  const preferenceKey = (filter: string) => (companyId && userId ? `avenqo:live:${companyId}:${userId}:${filter}` : null);

  const [data, setData] = useState<LiveDashboardData | null>(null);
  const [catalogSectors, setCatalogSectors] = useState<SectorOption[]>([]);
  const [sseState, setSseState] = useState<"connecting" | "connected" | "reconnecting">("connecting");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<Date | null>(null);
  const [refreshDurationMs, setRefreshDurationMs] = useState<number | null>(null);
  const [lastAttemptAt, setLastAttemptAt] = useState<number | null>(null);
  const requestIdRef = useRef(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [comparePeriod, setComparePeriod] = useState<"hour" | "day" | "week" | "month">("day");
  const [eventTypeFilter, setEventTypeFilter] = useState("");

  const [windowDays, setWindowDays] = useWorkspacePreference(preferenceKey("days"), 30, isLiveWindow);
  const [selectedSector, setSelectedSector] = useWorkspacePreference(preferenceKey("sector"), "", isPreferenceString);
  const [selectedEst, setSelectedEst] = useWorkspacePreference(preferenceKey("establishment"), "", isPreferenceString);
  const [productFilter, setProductFilter] = useWorkspacePreference(preferenceKey("product"), "", isPreferenceString);
  const [sourceFilter, setSourceFilter] = useWorkspacePreference(preferenceKey("source"), "", isPreferenceString);
  const [autoRefreshPref, setAutoRefreshPref] = useWorkspacePreference(preferenceKey("autorefresh"), "1", isPreferenceString);
  const [demoMode, setDemoMode] = useWorkspacePreference(preferenceKey(DEMO_PREF_KEY), "0", isPreferenceString);
  const demoEnabled = demoMode === "1";
  const autoRefresh = autoRefreshPref !== "0";
  const [drill, setDrill] = useState<LiveDrilldownRequest | null>(null);
  const [tabVisible, setTabVisible] = useState(true);

  const [showSectorsCfg, setShowSectorsCfg] = useState(false);
  const [pickedSectors, setPickedSectors] = useState<string[]>([]);

  const [opType, setOpType] = useState("SaleCreated");
  const [opItem, setOpItem] = useState("");
  const [opAmount, setOpAmount] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [offlineQueue, setOfflineQueue] = useState<OfflineQueuedOp[]>([]);
  const lastSeqRef = useRef<number>(0);
  const activeQueueKey = useRef(queueKey);
  activeQueueKey.current = queueKey;

  useEffect(() => {
    lastSeqRef.current = 0;
    setData(null);
    setLastUpdatedAt(null);
    setLastAttemptAt(null);
    setDrill(null);
    setRefreshDurationMs(null);
    setRefreshing(false);
    setErrorMsg(null);
    try {
      const saved: OfflineQueuedOp[] = queueKey ? JSON.parse(localStorage.getItem(queueKey) || "[]") : [];
      setOfflineQueue(saved.filter((op) => op.expected_company_id === companyId && op.expected_user_id === userId));
    } catch {
      setOfflineQueue([]);
    }
  }, [queueKey, companyId, userId]);

  const persistQueue = useCallback(
    (next: OfflineQueuedOp[]) => {
      if (!queueKey || activeQueueKey.current !== queueKey) return;
      window.localStorage.setItem(queueKey, JSON.stringify(next));
      setOfflineQueue(next);
    },
    [queueKey],
  );

  const fetchLive = useCallback(
    async (manual = false) => {
      const requestId = ++requestIdRef.current;
      const startedAt = performance.now();
      if (manual) setRefreshing(true);
      try {
        const params = new URLSearchParams({ window_days: String(windowDays) });
        if (selectedSector) params.set("sector_code", selectedSector);
        if (selectedEst) params.set("establishment_id", selectedEst);
        if (productFilter.trim()) params.set("product_or_service", productFilter.trim());
        if (sourceFilter) params.set("source_id", sourceFilter);
        const resp = await fetch(`/api/v1/live/dashboard?${params.toString()}`, {
          headers: getAuthHeaders(),
          cache: "no-store",
        });
        if (!resp.ok) {
          const err = await resp.json().catch(() => ({}));
          throw new Error(err.detail || `HTTP ${resp.status}`);
        }
        const json: LiveDashboardData = await resp.json();
        if (requestId !== requestIdRef.current || activeQueueKey.current !== queueKey) return;
        if (json.company_id !== companyId || json.actor_user_id !== userId) throw new Error("Live session mismatch");
        setData(json);
        setLastUpdatedAt(new Date());
        setRefreshDurationMs(Math.max(1, Math.round(performance.now() - startedAt)));
        lastSeqRef.current = Math.max(lastSeqRef.current, json.latest_seq_id || 0);
        if (pickedSectors.length === 0 && json.active_sectors?.length) {
          setPickedSectors(json.active_sectors.map((s) => s.sector_code));
        }
        setErrorMsg(null);
      } catch (err) {
        if (requestId === requestIdRef.current && activeQueueKey.current === queueKey) {
          setErrorMsg(err instanceof Error ? err.message : "Live fetch error");
        }
      } finally {
        if (requestId === requestIdRef.current && activeQueueKey.current === queueKey) {
          setLoading(false);
          setRefreshing(false);
          setLastAttemptAt(Date.now());
        }
      }
    },
    [windowDays, selectedSector, selectedEst, productFilter, sourceFilter, pickedSectors.length, queueKey, companyId, userId],
  );

  useEffect(() => {
    void fetchLive();
  }, [fetchLive, queueKey]);

  useEffect(() => {
    void fetch("/api/v1/live/sectors", { headers: getAuthHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => {
        if (j?.catalog) setCatalogSectors(j.catalog);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    let cancelled = false;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    const ctrl = new AbortController();

    async function connectSse() {
      if (cancelled) return;
      setSseState("connecting");
      try {
        const resp = await fetch(`/api/v1/live/stream?after_seq_id=${lastSeqRef.current}`, {
          headers: getAuthHeaders(),
          signal: ctrl.signal,
        });
        if (!resp.ok || !resp.body) throw new Error("SSE stream unavailable");
        setSseState("connected");
        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        while (!cancelled) {
          const { value, done } = await reader.read();
          if (done) throw new Error("SSE stream closed");
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() || "";
          for (const frame of frames) {
            if (frame.includes("event: business_event") || frame.includes("event: heartbeat")) {
              void fetchLive();
            }
          }
        }
      } catch {
        if (!cancelled) {
          setSseState("reconnecting");
          retryTimer = setTimeout(() => void connectSse(), 3000);
        }
      }
    }

    if (typeof ReadableStream !== "undefined") void connectSse();
    return () => {
      cancelled = true;
      ctrl.abort();
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, [fetchLive, queueKey]);

  useEffect(() => {
    const onVisibility = () => setTabVisible(document.visibilityState !== "hidden");
    onVisibility();
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  const refreshSeconds = sseState === "connected" ? AUTO_REFRESH_SECONDS_STREAMING : AUTO_REFRESH_SECONDS;
  const nextRefreshAt = autoRefresh && tabVisible && lastAttemptAt !== null ? lastAttemptAt + refreshSeconds * 1000 : null;
  useEffect(() => {
    if (nextRefreshAt === null) return;
    const timer = setTimeout(() => void fetchLive(), Math.max(1000, nextRefreshAt - Date.now()));
    return () => clearTimeout(timer);
  }, [nextRefreshAt, fetchLive]);

  const scopeQuery = useMemo(() => {
    const params = new URLSearchParams({ window_days: String(windowDays) });
    if (selectedSector) params.set("sector_code", selectedSector);
    if (selectedEst) params.set("establishment_id", selectedEst);
    if (productFilter.trim()) params.set("product_or_service", productFilter.trim());
    if (sourceFilter) params.set("source_id", sourceFilter);
    return params.toString();
  }, [windowDays, selectedSector, selectedEst, productFilter, sourceFilter]);

  const submitOperation = async (op: OfflineQueuedOp, removeIdx?: number) => {
    if (!queueKey || op.expected_company_id !== companyId || op.expected_user_id !== userId) {
      setErrorMsg(isFr ? "Cette opération appartient à une autre session." : "This operation belongs to another session.");
      return;
    }
    setSubmitting(true);
    try {
      const resp = await fetch("/api/v1/live/events", {
        method: "POST",
        headers: { ...getAuthHeaders(), "Content-Type": "application/json", "X-Idempotency-Key": op.idempotency_key },
        body: JSON.stringify({
          expected_company_id: op.expected_company_id,
          expected_user_id: op.expected_user_id,
          event_type: op.event_type,
          sector_code: op.sector_code || undefined,
          source_mode: "direct_entry",
          idempotency_key: op.idempotency_key,
          product_or_service: op.product_or_service || undefined,
          amount: op.amount,
          occurred_at: op.occurred_at,
          provenance: op.is_demo ? "web_direct_ops|live_demo" : "web_direct_ops",
          is_demo: Boolean(op.is_demo),
          payload: op.is_demo ? { is_demo: true } : {},
        }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      if (removeIdx !== undefined) persistQueue(offlineQueue.filter((_, i) => i !== removeIdx));
      setOpItem("");
      setOpAmount("");
      await fetchLive();
    } catch {
      if (removeIdx === undefined) {
        try {
          persistQueue([...offlineQueue, op]);
        } catch {
          setErrorMsg(isFr ? "Stockage indisponible : opération non enregistrée." : "Storage unavailable: operation was not saved.");
        }
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleDirectSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const sec = selectedSector || data?.primary_sector?.sector_code || "";
    const parsedAmt = opAmount.trim() ? Number(opAmount) : null;
    if (!companyId || !userId || !sec) return;
    const op: OfflineQueuedOp = {
      expected_company_id: companyId,
      expected_user_id: userId,
      idempotency_key: `web-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      event_type: opType,
      sector_code: sec,
      product_or_service: opItem.trim() || opType,
      amount: parsedAmt !== null && Number.isFinite(parsedAmt) ? parsedAmt : null,
      occurred_at: new Date().toISOString(),
      is_demo: demoEnabled,
    };
    void submitOperation(op);
  };

  const saveSectors = async () => {
    if (pickedSectors.length === 0) return;
    await fetch("/api/v1/live/sectors", {
      method: "PUT",
      headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify({
        sectors: pickedSectors.map((code, idx) => ({ sector_code: code, is_primary: idx === 0 })),
      }),
    });
    setShowSectorsCfg(false);
    await fetchLive();
  };

  const availableOps = useMemo(() => {
    const defaults = data?.primary_sector?.default_event_types || [];
    return Array.from(
      new Set([
        ...defaults,
        "SaleCreated",
        "DeliveryCompleted",
        "AppointmentCompleted",
        "PaymentAuthorized",
        "PaymentReceived",
        "PaymentSettled",
        "PaymentRefunded",
        "InvoiceCreated",
        "ExpenseRecorded",
        "CustomBusinessEvent",
      ]),
    );
  }, [data]);

  const statusPill = () => {
    if (!data) return { cls: "bg-slate-200 text-slate-700", text: copy.statusIdle };
    if (errorMsg || data.open_dead_letters_count > 0 || data.live_status === "error") {
      return { cls: "bg-rose-500/15 text-rose-700 dark:text-rose-300", text: copy.statusError };
    }
    if (sseState === "reconnecting") {
      return { cls: "bg-rose-500/15 text-rose-700 dark:text-rose-300", text: copy.statusDisconnected };
    }
    if (data.is_live && sseState === "connected") {
      return { cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300", text: copy.statusConnected };
    }
    if (data.live_status === "delayed") {
      return { cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300", text: copy.statusDelayed };
    }
    return { cls: "bg-slate-200 dark:bg-white/10 text-slate-700 dark:text-slate-300", text: copy.statusIdle };
  };

  const connection = (() => {
    if (!data) return { cls: "bg-slate-200 text-slate-700 dark:bg-white/10 dark:text-slate-300", dot: "bg-slate-400", text: ops.noSyncYet };
    if (errorMsg) return { cls: "bg-rose-500/15 text-rose-700 dark:text-rose-300", dot: "bg-rose-500", text: ops.connOffline };
    if (sseState === "connected" && data.is_live) {
      return { cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300", dot: "bg-emerald-500", text: ops.connStream };
    }
    if (sseState === "connected") {
      return { cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300", dot: "bg-amber-500", text: copy.statusDelayed };
    }
    return { cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300", dot: "bg-amber-500", text: ops.connPolling };
  })();

  const pill = statusPill();
  const realEvents = (data?.recent_events || []).filter((ev) => !eventIsHistorical(ev) && !eventIsDemo(ev));
  const demoEvents = (data?.demo_events || []).filter((ev) => !eventIsHistorical(ev));
  const visibleEvents = demoEnabled ? demoEvents.slice(0, 40) : realEvents;
  const filteredEvents = eventTypeFilter
    ? visibleEvents.filter((ev) => ev.event_type === eventTypeFilter)
    : visibleEvents;

  const liveSources = (data?.sources || []).filter(
    (src) => src.mode !== "file_import" && src.connection_status !== "historical_import",
  );
  const historicalSources = (data?.sources || []).filter(
    (src) => src.mode === "file_import" || src.connection_status === "historical_import",
  );

  const sectorCode = data?.primary_sector?.sector_code || "";
  const retailLive = Boolean(data?.is_live) && sectorCode === "retail";
  const [siteMarkers, setSiteMarkers] = useState<EarthMarker[]>([]);
  useEffect(() => {
    if (!retailLive) {
      setSiteMarkers([]);
      return;
    }
    let active = true;
    void apiFetch("/api/v1/global-intelligence/snapshot?mode=live&layers=sites", { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) return;
        const payload = await response.json() as { markers?: EarthMarker[]; source_state?: { freshness?: string | null } };
        const freshness = String(payload.source_state?.freshness || "").toUpperCase();
        const liveFresh = ["LIVE", "NEAR_REALTIME", "SYNCED"].includes(freshness);
        if (active) setSiteMarkers(liveFresh && Array.isArray(payload.markers) ? payload.markers : []);
      })
      .catch(() => {
        if (active) setSiteMarkers([]);
      });
    return () => { active = false; };
  }, [retailLive]);
  const hideRetail = RETAIL_HIDE_SECTORS.has(sectorCode);
  const suppliedKpis = (data?.kpis || []).filter((k) => {
    if (
      hideRetail &&
      (["sales_count", "revenue", "orders", "average_order_value", "products", "top_profitable_products", "loss_making_products"].includes(k.key) ||
        /\b(sales?|orders?|products?|ventes?|commandes?|produits?)\b/i.test(`${k.label_fr} ${k.label_en}`))
    ) {
      return false;
    }
    return Number(k.value) !== 0 || Number(k.previous_value || 0) !== 0;
  });

  const comparison = data?.comparisons?.[comparePeriod];
  const profile = data?.company_sector_profile;
  const sectorSpec = liveSectorChartSpec(profile?.primary.code);
  const isEmpty = Boolean(data?.empty) && suppliedKpis.length === 0 && realEvents.length === 0;

  const localeTag = String(locale);

  return (
    <div className="space-y-4 sm:space-y-5" data-testid="live-dashboard-panel" dir="auto">
      {/* Header */}
      <div className="space-y-3 rounded-2xl border border-cyan-400/20 bg-gradient-to-r from-white via-slate-50 to-cyan-50/40 p-4 sm:p-5 dark:border-cyan-400/20 dark:bg-gradient-to-r dark:from-[#06152c] dark:via-[#09295b]/80 dark:to-[#07152b] shadow-lg shadow-blue-950/10">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <Radio size={17} className={`shrink-0 ${data?.is_live ? "text-emerald-500" : "text-slate-400"}`} aria-hidden />
              <h2 className="text-base font-extrabold text-slate-900 dark:text-white sm:text-lg">{copy.liveHeaderTitle}</h2>
              <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${pill.cls}`}>{pill.text}</span>
            </div>
            <p className="text-xs text-slate-500 dark:text-[#94A3B8]">{copy.liveHeaderSubtitle}</p>
            <p role="status" className="text-xs text-slate-500 dark:text-[#94A3B8]">
              {refreshing
                ? copy.refreshing
                : lastUpdatedAt &&
                  `${copy.refreshedAt} ${lastUpdatedAt.toLocaleTimeString(localeTag)}`}
            </p>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11px]" data-testid="live-connection-indicator">
              <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 font-bold ${connection.cls}`}>
                <span className={`h-1.5 w-1.5 rounded-full ${connection.dot}`} aria-hidden />
                {connection.text}
              </span>
              <span className="text-slate-500 dark:text-[#94A3B8]">
                {data?.last_sync_at
                  ? `${copy.lastSync} ${new Date(data.last_sync_at).toLocaleString(localeTag)}`
                  : ops.noSyncYet}
              </span>
              <button
                type="button"
                aria-pressed={autoRefresh}
                onClick={() => setAutoRefreshPref(autoRefresh ? "0" : "1")}
                className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-slate-200 px-2.5 py-0.5 font-semibold dark:border-white/10"
              >
                <RefreshCw size={11} aria-hidden />
                {ops.autoRefresh}:{" "}
                {!autoRefresh ? (
                  ops.autoOff
                ) : !tabVisible ? (
                  ops.autoPaused
                ) : (
                  <CountdownLabel nextAt={nextRefreshAt} template={ops.nextIn} fallback="…" />
                )}
              </button>
            </div>
            {profile && (
              <div className="flex flex-wrap gap-1.5 pt-1 text-[11px]">
                <span className="rounded-full bg-[#0076FF]/10 px-2 py-0.5 font-semibold text-[#0076FF]">
                  {copy.sectorPrimary}: {companySectorLabel(profile.primary.code, localeTag) || profile.primary.label || profile.primary.code}
                </span>
                {profile.secondary?.map((sec) => (
                  <span key={sec.code} className="rounded-full bg-slate-100 px-2 py-0.5 font-medium text-slate-600 dark:bg-white/10 dark:text-slate-300">
                    {companySectorLabel(sec.code, localeTag) || sec.label || sec.code}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Link
              href="/accounting#transactions-receipts"
              className="inline-flex items-center gap-1.5 rounded-xl border border-cyan-400/35 bg-cyan-500/10 px-3 py-1.5 font-semibold text-cyan-800 hover:bg-cyan-500/20 dark:text-cyan-100"
            >
              {localeTag.startsWith("fr") ? "Transactions & Reçus" : "Transactions & Receipts"}
            </Link>
            <button
              type="button"
              onClick={() => setDemoMode(demoEnabled ? "0" : "1")}
              aria-pressed={demoEnabled}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 font-semibold ${
                demoEnabled
                  ? "border-amber-400/50 bg-amber-500/15 text-amber-800 dark:text-amber-200"
                  : "border-slate-200 dark:border-white/10"
              }`}
            >
              <Sparkles size={13} />
              {demoEnabled ? copy.demoModeOn : copy.demoModeLabel}
            </button>
            <button
              type="button"
              onClick={() => setShowSectorsCfg((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-1.5 font-semibold hover:bg-slate-100 dark:border-white/10 dark:hover:bg-white/5"
            >
              <Layers size={13} />
              {copy.multiSectorBtn} ({data?.active_sectors?.length || 1})
            </button>
            <button
              type="button"
              onClick={() => void fetchLive(true)}
              disabled={loading || refreshing}
              aria-busy={loading || refreshing}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#0076FF] px-3 py-1.5 font-bold text-white"
            >
              <RefreshCw size={13} className={loading || refreshing ? "animate-spin" : ""} />
              {copy.refreshBtn}
            </button>
          </div>
        </div>

        {demoEnabled && (
          <div
            data-testid="live-demo-banner"
            className="rounded-xl border border-amber-400/40 bg-amber-500/10 px-3 py-2 text-xs font-semibold text-amber-900 dark:text-amber-100"
          >
            {copy.demoBanner}
            <span className="ms-2 rounded bg-amber-500/25 px-1.5 py-0.5 text-[10px] font-extrabold">{ops.demoBadge}</span>
          </div>
        )}

        {/* Filters — stack on mobile */}
        {!demoEnabled && (
          <div className="space-y-2 border-t border-slate-100 pt-3 text-xs dark:border-white/[0.06]" data-testid="live-filters">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
              <select
                aria-label={copy.sectorsLabel}
                value={selectedSector}
                onChange={(e) => setSelectedSector(e.target.value)}
                className="min-h-10 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 font-semibold dark:border-white/10 dark:bg-[#111D3D]"
              >
                <option value="">{data?.primary_sector ? sectorName(data.primary_sector, isFr) : copy.sectorsLabel}</option>
                {(data?.active_sectors || []).map((s) => (
                  <option key={s.sector_code} value={s.sector_code}>
                    {sectorName(s, isFr)}
                  </option>
                ))}
              </select>
              <select
                aria-label={copy.establishmentFilterAll}
                value={selectedEst}
                onChange={(e) => setSelectedEst(e.target.value)}
                className="min-h-10 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 font-semibold dark:border-white/10 dark:bg-[#111D3D]"
              >
                <option value="">{copy.establishmentFilterAll}</option>
                {(data?.establishments || []).map((est) => (
                  <option key={est.id} value={est.id}>
                    {est.label}
                  </option>
                ))}
              </select>
              <select
                aria-label="Window"
                value={windowDays}
                onChange={(e) => setWindowDays(Number(e.target.value))}
                className="min-h-10 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 font-semibold dark:border-white/10 dark:bg-[#111D3D]"
              >
                <option value={1}>{copy.windowToday}</option>
                <option value={7}>{copy.window7d}</option>
                <option value={30}>{copy.window30d}</option>
              </select>
              <select
                aria-label={copy.byProduct}
                value={(data?.filter_options?.products || []).some((p) => p.key === productFilter) ? productFilter : ""}
                onChange={(e) => setProductFilter(e.target.value)}
                className="min-h-10 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 font-semibold dark:border-white/10 dark:bg-[#111D3D]"
              >
                <option value="">{ops.allProducts}</option>
                {(data?.filter_options?.products || []).map((prod) => (
                  <option key={prod.key} value={prod.key}>
                    {prod.key} ({prod.count})
                  </option>
                ))}
              </select>
              <select
                aria-label={copy.dataHubTitle}
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
                className="min-h-10 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 font-semibold dark:border-white/10 dark:bg-[#111D3D]"
              >
                <option value="">{ops.allSources}</option>
                {(data?.filter_options?.sources || []).map((src) => (
                  <option key={src.id} value={src.id}>
                    {src.name}
                  </option>
                ))}
              </select>
              <input
                type="search"
                value={productFilter}
                onChange={(e) => setProductFilter(e.target.value)}
                placeholder={copy.productFilterPlaceholder}
                className="min-h-10 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 dark:border-white/10 dark:bg-[#111D3D]"
              />
            </div>
            {(selectedSector || selectedEst || productFilter.trim() || sourceFilter) && (
              <button
                type="button"
                onClick={() => {
                  setSelectedSector("");
                  setSelectedEst("");
                  setProductFilter("");
                  setSourceFilter("");
                }}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 font-semibold dark:border-white/10"
              >
                <Filter size={12} aria-hidden />
                {ops.clearFilters}
              </button>
            )}
          </div>
        )}

        {showSectorsCfg && catalogSectors.length > 0 && (
          <div className="space-y-2 rounded-xl bg-slate-50 p-3 text-xs dark:bg-[#111D3D]">
            <div className="font-bold">{copy.sectorsLabel}</div>
            <div className="flex flex-wrap gap-1.5">
              {catalogSectors.map((sec) => {
                const checked = pickedSectors.includes(sec.sector_code);
                return (
                  <button
                    key={sec.sector_code}
                    type="button"
                    onClick={() =>
                      setPickedSectors((prev) =>
                        prev.includes(sec.sector_code) ? prev.filter((x) => x !== sec.sector_code) : [...prev, sec.sector_code],
                      )
                    }
                    className={`rounded-full border px-2.5 py-1 font-semibold ${
                      checked
                        ? "border-[#0076FF] bg-[#0076FF] text-white"
                        : "border-slate-200 bg-white dark:border-white/10 dark:bg-[#0B132B]"
                    }`}
                  >
                    {sectorName(sec, isFr)}
                  </button>
                );
              })}
            </div>
            <button type="button" onClick={() => void saveSectors()} className="rounded-lg bg-emerald-600 px-3 py-1.5 font-bold text-white">
              {isFr ? "Enregistrer" : "Save"}
            </button>
          </div>
        )}
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-rose-500/25 bg-rose-500/10 p-3 text-xs font-semibold text-rose-700 dark:text-rose-300">
          {errorMsg}
        </div>
      )}

      {isEmpty && !demoEnabled && (
        <section
          data-testid="live-empty-state"
          className="space-y-3 rounded-2xl border border-dashed border-slate-300 bg-slate-50/80 p-5 dark:border-white/15 dark:bg-[#111D3D]/60"
        >
          <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">{copy.emptyTitle}</h3>
          <p className="text-xs text-slate-500">{copy.emptySubtitle}</p>
          <p className="text-xs text-slate-600 dark:text-slate-300">{ops.waitingFirstOp}</p>
          <div className="flex flex-wrap gap-2">
            <Link
              href="/connections"
              className="inline-flex min-h-10 items-center gap-1.5 rounded-xl bg-[#0076FF] px-3 py-2 text-xs font-bold text-white"
            >
              {copy.emptyConfigureCta}
            </Link>
            <button
              type="button"
              onClick={() => setDemoMode("1")}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-xl border border-amber-400/50 px-3 py-2 text-xs font-bold text-amber-800 dark:text-amber-200"
            >
              <Sparkles size={13} aria-hidden />
              {ops.tryDemo}
            </button>
          </div>
        </section>
      )}

      {!demoEnabled && (
        <LiveSetupAssistant
          copy={copy}
          ops={ops}
          hasLiveSource={data?.setup_assistant?.has_live_source}
          hasRealOps={data?.setup_assistant?.has_real_ops}
          isLive={data?.is_live === true}
          canManage={canManageLive}
          canEnter={canEnterOps}
          onRefresh={() => void fetchLive(true)}
          onTryDemo={() => setDemoMode("1")}
        />
      )}

      {demoEnabled && (
        <LiveDemoWorkspace copy={copy} ops={ops} locale={localeTag} sectorCode={profile?.primary.code} />
      )}

      {!demoEnabled && (
        <>

      {retailLive && data && (
        <section className="space-y-4 rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/[0.08] dark:bg-[#0B132B]" data-testid="live-retail-view">
          <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">{isFr ? "Ventes en direct" : "Live sales"}</h3>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl bg-slate-50 p-3 dark:bg-[#111D3D]">
              <div className="text-[11px] text-slate-500">{isFr ? "Ventes brutes" : "Gross sales"}</div>
              <div className="text-lg font-extrabold">{data.financial_lifecycle.sales_recorded.toLocaleString(localeTag)} {data.currency}</div>
            </div>
            <div className="rounded-xl bg-slate-50 p-3 dark:bg-[#111D3D]">
              <div className="text-[11px] text-slate-500">{isFr ? "Remboursements" : "Refunds"}</div>
              <div className="text-lg font-extrabold">{data.financial_lifecycle.refunds.toLocaleString(localeTag)} {data.currency}</div>
            </div>
            <div className="rounded-xl bg-slate-50 p-3 dark:bg-[#111D3D]">
              <div className="text-[11px] text-slate-500">{isFr ? "Ventes nettes" : "Net sales"}</div>
              <div className="text-lg font-extrabold">{(data.financial_lifecycle.sales_recorded - data.financial_lifecycle.refunds).toLocaleString(localeTag)} {data.currency}</div>
            </div>
            <div className="rounded-xl bg-slate-50 p-3 dark:bg-[#111D3D]">
              <div className="text-[11px] text-slate-500">{isFr ? "Transactions" : "Transactions"}</div>
              <div className="text-lg font-extrabold">{data.financial_lifecycle.operations_count.toLocaleString(localeTag)}</div>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="text-slate-500">
                  <th className="py-2">{isFr ? "Transaction" : "Transaction"}</th>
                  <th className="py-2">{isFr ? "Produit" : "Product"}</th>
                  <th className="py-2 text-right">{isFr ? "Montant" : "Amount"}</th>
                </tr>
              </thead>
              <tbody>
                {realEvents.map((event) => (
                  <tr key={event.id} className="border-t border-slate-100 dark:border-white/10">
                    <td className="py-2">{liveEventLabel(event.event_type, locale)}</td>
                    <td className="py-2">{event.product_or_service || "—"}</td>
                    <td className="py-2 text-right">{event.amount != null ? `${event.amount.toLocaleString(localeTag)} ${event.currency || data.currency}` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {realEvents.length === 0 && <p className="text-xs text-slate-500">{copy.noEventsYet}</p>}
          </div>
          <EarthGlobe
            markers={siteMarkers}
            ariaLabel={isFr ? "Globe des établissements enregistrés" : "Globe of stored establishments"}
            emptyMessage={isFr ? "Aucun établissement n’a de coordonnées enregistrées." : "No establishment has stored coordinates."}
            fallbackMessage={isFr ? "Le rendu terrestre 3D n’est pas disponible sur cet appareil." : "3D Earth rendering is unavailable on this device."}
          />
        </section>
      )}

      {/* Comparisons */}
      {data?.comparisons && (
        <section className="rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/[0.08] dark:bg-[#0B132B]">
          <h2 className="mb-3 text-sm font-bold">{officialSpaceLabel(String(locale), "comparative")}</h2>
          <div className="flex flex-wrap gap-1.5" role="tablist" aria-label={officialSpaceLabel(String(locale), "comparative")}>
            {(["hour", "day", "week", "month"] as const).map((period) => (
              <button
                key={period}
                type="button"
                role="tab"
                aria-selected={comparePeriod === period}
                onClick={() => setComparePeriod(period)}
                className={`rounded-full px-3 py-1 text-[11px] font-bold ${
                  comparePeriod === period
                    ? "bg-[#0076FF] text-white"
                    : "bg-slate-100 text-slate-600 dark:bg-white/10 dark:text-slate-300"
                }`}
              >
                {period === "hour"
                  ? copy.compareHour
                  : period === "day"
                    ? copy.compareDay
                    : period === "week"
                      ? copy.compareWeek
                      : copy.compareMonth}
              </button>
            ))}
          </div>
          {comparison && (
            <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
              <div className="rounded-xl bg-slate-50 p-3 dark:bg-[#111D3D]">
                <div className="text-[11px] text-slate-500">{copy.eventsCount}</div>
                <div className="text-lg font-extrabold">{comparison.events}</div>
                <div className={`text-[11px] font-bold ${deltaClass(comparison.events_delta_percent)}`}>
                  {comparison.events_delta_percent != null
                    ? `${comparison.events_delta_percent >= 0 ? "+" : ""}${comparison.events_delta_percent}% ${copy.vsPrior}`
                    : "—"}
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 p-3 dark:bg-[#111D3D]">
                <div className="text-[11px] text-slate-500">{copy.revenueLabel}</div>
                <div className="text-lg font-extrabold">
                  {comparison.revenue.toLocaleString(isFr ? "fr-CA" : "en-US")} {data.currency}
                </div>
                <div className={`text-[11px] font-bold ${deltaClass(comparison.revenue_delta_percent)}`}>
                  {comparison.revenue_delta_percent != null
                    ? `${comparison.revenue_delta_percent >= 0 ? "+" : ""}${comparison.revenue_delta_percent}% ${copy.vsPrior}`
                    : "—"}
                </div>
              </div>
            </div>
          )}
          {comparison && (
            <div className="mt-3">
              <LiveComparisonBars
                title={ops.compareChart}
                currentLabel={ops.current}
                previousLabel={ops.previous}
                rows={[
                  { label: copy.eventsCount, current: comparison.events, previous: comparison.previous_events },
                  {
                    label: copy.revenueLabel,
                    current: comparison.revenue,
                    previous: comparison.previous_revenue,
                    format: (value) => `${value.toLocaleString(localeTag)} ${data.currency}`,
                  },
                ]}
              />
            </div>
          )}
        </section>
      )}

      {/* Recommendations */}
      {((data?.recommendations || []).length > 0 || (data?.triggered_alerts || []).length > 0) && (
        <section className="space-y-2 rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs">
          <div className="flex items-center gap-1.5 font-bold text-amber-800 dark:text-amber-200">
            <AlertTriangle size={14} />
            <span>{copy.recommendationsTitle}</span>
          </div>
          {(data?.recommendations || []).map((rec) => (
            <div key={rec.id} className="flex flex-wrap items-center justify-between gap-2">
              <span>{liveRecommendationLabel(rec.code, locale)}</span>
              {rec.href && (
                <Link href={rec.href} className="font-bold text-[#0076FF] underline-offset-2 hover:underline">
                  {copy.openModule}
                </Link>
              )}
            </div>
          ))}
          {(data?.triggered_alerts || []).map((al) => (
            <div key={al.id}>
              • {al.name}: <strong>{al.current_value}</strong> ({al.threshold})
            </div>
          ))}
        </section>
      )}

      {/* Sector KPIs */}
      {suppliedKpis.length > 0 ? (
        <div className="grid grid-cols-1 gap-3 xs:grid-cols-2 sm:grid-cols-2 lg:grid-cols-4">
          {suppliedKpis.map((k) => (
            <div key={k.key} className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/[0.08] dark:bg-[#0B132B]">
              <div className="text-xs text-slate-500 dark:text-[#94A3B8]">{isFr ? k.label_fr : k.label_en}</div>
              <div className="mt-1 text-2xl font-extrabold text-slate-900 dark:text-white">
                {k.value.toLocaleString(isFr ? "fr-CA" : "en-US")} {k.currency ? k.currency : ""}
              </div>
              {k.delta_percent !== null && (
                <div className={`mt-1 text-[11px] font-bold ${deltaClass(k.delta_percent)}`}>
                  {k.delta_percent >= 0 ? "+" : ""}
                  {k.delta_percent}% {copy.vsPrior}
                </div>
              )}
            </div>
          ))}
        </div>
      ) : (
        !isEmpty && <p role="status" className="text-sm text-slate-500">{copy.noEventsYet}</p>
      )}

      {/* Charts */}
      {data && (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          <section
            className={`rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/10 dark:bg-[#0B132B] ${
              sectorSpec.peak === "daily" ? "xl:order-2" : ""
            }`}
          >
            <h3 className="font-bold">{copy.hourlyTitle}</h3>
            {(data.hourly_activity || []).length === 0 ? (
              <p className="mt-4 text-sm text-slate-500">{copy.noEventsYet}</p>
            ) : (
              <LiveHourlyHistogram
                points={data.hourly_activity || []}
                locale={localeTag}
                ariaLabel={copy.hourlyTitle}
                selectedPeriod={drill?.dimension === "hour" ? drill.value : null}
                onSelect={(period) =>
                  setDrill({
                    dimension: "hour",
                    value: period,
                    label: new Date(period).toLocaleString(localeTag, { month: "short", day: "numeric", hour: "2-digit" }),
                  })
                }
              />
            )}
          </section>
          <section className="rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/10 dark:bg-[#0B132B]">
            <h3 className="font-bold">{copy.seriesTitle}</h3>
            {(data.series || []).length === 0 ? (
              <p className="mt-4 text-sm text-slate-500">{copy.noEventsYet}</p>
            ) : (
              <LiveDualAxisSeries
                series={data.series}
                locale={localeTag}
                revenueLabel={copy.revenueLabel}
                eventsLabel={copy.eventsCount}
                settledLabel={ops.settled}
                hint={copy.dualAxisHint}
                selectedPeriod={drill?.dimension === "day" ? drill.value : null}
                onSelectPeriod={(period) => setDrill({ dimension: "day", value: period, label: period })}
              />
            )}
          </section>
        </div>
      )}

      {data && drill && (
        <LiveDrilldownPanel request={drill} scopeQuery={scopeQuery} ops={ops} locale={localeTag} onClose={() => setDrill(null)} />
      )}

      {data && (
        <section data-testid="live-sector-view" className="space-y-3 rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/[0.08] dark:bg-[#0B132B]">
          <h3 className="text-sm font-extrabold">
            {ops.sectorViewTitle}
            {profile ? ` · ${companySectorLabel(profile.primary.code, localeTag) || profile.primary.label || profile.primary.code}` : ""}
          </h3>
          <LiveDonut
            title={ops.operationMix}
            items={data.distributions?.by_event_type || []}
            labelForKey={(key) => liveEventLabel(key, locale)}
            highlightKeys={sectorSpec.emphasis}
            selectedKey={drill?.dimension === "event_type" ? drill.value : null}
            onSelect={(key) => setDrill({ dimension: "event_type", value: key, label: liveEventLabel(key, locale) })}
          />
        </section>
      )}

      {/* Distributions */}
      {data?.distributions && (
        <section className="space-y-3 rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/[0.08] dark:bg-[#0B132B]">
          <h3 className="text-sm font-extrabold">{copy.distributionsTitle}</h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <LiveDistributionBars
              title={copy.byProduct}
              items={data.distributions.by_product_or_service}
              selectedKey={drill?.dimension === "product" ? drill.value : null}
              onSelect={(key) => setDrill({ dimension: "product", value: key, label: key })}
            />
            <LiveDistributionBars
              title={copy.byEventType}
              items={data.distributions.by_event_type}
              labelForKey={(key) => liveEventLabel(key, locale)}
              selectedKey={drill?.dimension === "event_type" ? drill.value : null}
              onSelect={(key) => setDrill({ dimension: "event_type", value: key, label: liveEventLabel(key, locale) })}
            />
            <LiveDistributionBars
              title={copy.bySite}
              items={data.distributions.by_site}
              selectedKey={drill?.dimension === "site" ? drill.value : null}
              onSelect={(key) => setDrill({ dimension: "site", value: key, label: key })}
            />
            <LiveDistributionBars
              title={copy.byCategory}
              items={data.distributions.by_category}
              selectedKey={drill?.dimension === "category" ? drill.value : null}
              onSelect={(key) => setDrill({ dimension: "category", value: key, label: key })}
            />
          </div>
        </section>
      )}

      {/* Financial funnel */}
      {data && (
        <div className="space-y-3 rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/[0.08] dark:bg-[#0B132B]">
          <h3 className="flex items-center gap-2 text-sm font-extrabold text-slate-900 dark:text-white">
            <ShieldCheck size={15} className="text-emerald-500" />
            <span>{copy.funnelTitle}</span>
          </h3>
          <div className="grid grid-cols-2 gap-2.5 text-xs md:grid-cols-3 lg:grid-cols-6">
            {[
              { label: isFr ? "Opérations" : "Operations", val: data.financial_lifecycle.operations_count, cur: "" },
              { label: isFr ? "Ventes enregistrées" : "Recorded Sales", val: data.financial_lifecycle.sales_recorded, cur: data.currency, retail: true },
              { label: isFr ? "Factures émises" : "Invoices Issued", val: data.financial_lifecycle.invoices_issued, cur: data.currency },
              { label: isFr ? "Paiements autorisés" : "Authorized", val: data.financial_lifecycle.payment_authorized, cur: data.currency },
              { label: isFr ? "Encaisse confirmée" : "Confirmed Cash", val: data.financial_lifecycle.confirmed_bank_settlement, cur: data.currency, hi: true },
              { label: isFr ? "Remboursements" : "Refunds", val: data.financial_lifecycle.refunds, cur: data.currency },
            ]
              .filter((step) => !(hideRetail && step.retail))
              .map((step) => (
                <div
                  key={step.label}
                  className={`rounded-xl border p-3 ${
                    step.hi
                      ? "border-emerald-500/30 bg-emerald-500/10"
                      : "border-slate-200/60 bg-slate-50 dark:border-white/[0.06] dark:bg-[#111D3D]"
                  }`}
                >
                  <div className="text-[11px] text-slate-500">{step.label}</div>
                  <div className="mt-0.5 text-sm font-extrabold">
                    {step.val.toLocaleString(isFr ? "fr-CA" : "en-US")} {step.cur}
                  </div>
                </div>
              ))}
          </div>
        </div>
      )}

        </>
      )}

      {/* Manual entry + sources — stack on mobile */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <form
          id="live-manual-entry"
          onSubmit={handleDirectSubmit}
          className="space-y-3 rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/[0.08] dark:bg-[#0B132B]"
        >
          <div className="flex items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 text-sm font-extrabold text-slate-900 dark:text-white">
              <Plus size={15} className="text-[#0076FF]" />
              <span>{copy.quickOpTitle}</span>
            </h3>
            {offlineQueue.length > 0 && (
              <button
                type="button"
                onClick={() => void submitOperation(offlineQueue[0], 0)}
                className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-1 text-[11px] font-bold text-amber-700"
              >
                <WifiOff size={11} />
                {copy.offlineQueueBadge} ({offlineQueue.length}) · {copy.syncOfflineBtn}
              </button>
            )}
          </div>
          <div className="grid grid-cols-1 gap-2 text-xs sm:grid-cols-3">
            <select
              aria-label="Event type"
              value={opType}
              onChange={(e) => setOpType(e.target.value)}
              className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 font-semibold dark:border-white/10 dark:bg-[#111D3D]"
            >
              {availableOps.map((ev) => (
                <option key={ev} value={ev}>
                  {liveEventLabel(ev, locale)}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={opItem}
              onChange={(e) => setOpItem(e.target.value)}
              placeholder={isFr ? "Service / Livraison / SKU…" : "Service / Delivery / SKU…"}
              className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 dark:border-white/10 dark:bg-[#111D3D]"
            />
            <input
              type="number"
              step="0.01"
              value={opAmount}
              onChange={(e) => setOpAmount(e.target.value)}
              placeholder={isFr ? "Montant (optionnel)" : "Amount (optional)"}
              className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 dark:border-white/10 dark:bg-[#111D3D]"
            />
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#0076FF] px-4 py-2 text-xs font-bold text-white hover:bg-[#0062D6]"
          >
            <Send size={13} />
            {copy.submitOpBtn}
          </button>
        </form>

        {!demoEnabled && (
        <div className="space-y-2.5 rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/[0.08] dark:bg-[#0B132B]">
          <h3 className="flex items-center gap-2 text-sm font-extrabold text-slate-900 dark:text-white">
            <Activity size={15} className="text-[#00D4FF]" />
            <span>{copy.dataHubTitle}</span>
          </h3>
          {liveSources.length === 0 ? (
            <div className="text-xs text-slate-500">{copy.statusIdle}</div>
          ) : (
            <div className="max-h-48 space-y-2 overflow-y-auto text-xs">
              {liveSources.map((src) => (
                <div key={src.id} className="flex items-center justify-between gap-2 rounded-xl bg-slate-50 p-2.5 dark:bg-[#111D3D]">
                  <button
                    type="button"
                    aria-pressed={sourceFilter === src.id}
                    onClick={() => setSourceFilter(sourceFilter === src.id ? "" : src.id)}
                    className="min-h-10 min-w-0 text-start"
                  >
                    <div className="truncate font-bold text-slate-900 dark:text-white">{src.name}</div>
                    <div className="text-[11px] text-slate-500">
                      {liveModeLabel(src.mode, locale)} · {src.events_processed_count} ·{" "}
                      {isFr ? src.freshness_label_fr : src.freshness_label_en}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {src.last_sync_at ? `${copy.lastSync} ${new Date(src.last_sync_at).toLocaleString(localeTag)}` : ops.noSyncYet}
                    </div>
                  </button>
                  <span
                    className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                      sourceLabeledLive(src) ? "bg-emerald-500/15 text-emerald-600" : "bg-slate-200 text-slate-600 dark:bg-white/10 dark:text-slate-300"
                    }`}
                  >
                    {sourceLabeledLive(src) ? liveStatusLabel("LIVE", locale) : liveStatusLabel(src.connection_status, locale)}
                  </span>
                </div>
              ))}
            </div>
          )}
          {historicalSources.length > 0 && (
            <details className="text-xs">
              <summary className="cursor-pointer font-semibold text-slate-500">{copy.showHistoricalSources}</summary>
              <div className="mt-2 space-y-2">
                {historicalSources.map((src) => (
                  <div key={src.id} className="flex items-center justify-between gap-2 rounded-xl bg-slate-50 p-2.5 dark:bg-[#111D3D]">
                    <div>
                      <div className="font-bold">{src.name}</div>
                      <div className="text-[11px] text-slate-500">{copy.neverLiveHistorical}</div>
                    </div>
                    <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-bold text-slate-600 dark:bg-white/10 dark:text-slate-300">
                      {liveStatusLabel("historical_import", locale)}
                    </span>
                  </div>
                ))}
              </div>
            </details>
          )}
        </div>
        )}
      </div>

      {otherModes.length > 0 && onOpenMode && (
        <nav
          aria-label={ops.otherViews}
          data-testid="live-other-views"
          className="flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200/80 bg-white p-3 text-xs dark:border-white/[0.08] dark:bg-[#0B132B]"
        >
          <span className="font-bold text-slate-500">{ops.otherViews}</span>
          {otherModes.map((mode) => (
            <button
              key={mode.id}
              type="button"
              data-mode-target={mode.id}
              onClick={() => onOpenMode(mode.id)}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-full border border-slate-200 px-3 py-1.5 font-semibold hover:border-[#0076FF]/40 dark:border-white/10"
            >
              {mode.id === "global" ? <Globe2 size={13} aria-hidden /> : <History size={13} aria-hidden />}
              {mode.label}
            </button>
          ))}
        </nav>
      )}

      {/* Module deep links */}
      {!demoEnabled && (data?.module_links || []).length > 0 && (
        <section className="rounded-2xl border border-slate-200/80 bg-white p-4 dark:border-white/[0.08] dark:bg-[#0B132B]">
          <h3 className="mb-2 text-sm font-extrabold">{copy.deepLinksTitle}</h3>
          <div className="flex flex-wrap gap-2">
            {data!.module_links!.map((link) => (
              <Link
                key={link.module}
                href={link.href}
                className="rounded-full border border-slate-200 px-3 py-1 text-xs font-semibold hover:border-[#0076FF]/40 dark:border-white/10"
              >
                {link.module === "settings_live" ? copy.multiSectorBtn : link.module}
              </Link>
            ))}
          </div>
        </section>
      )}

      {/* Event feed */}
      <div className="space-y-3 rounded-2xl border border-slate-200/80 bg-white p-4 sm:p-5 dark:border-white/[0.08] dark:bg-[#0B132B]">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <h3 className="flex items-center gap-2 text-sm font-extrabold text-slate-900 dark:text-white">
            <Clock3 size={15} className="text-[#0076FF]" />
            <span>{copy.eventsStreamTitle}</span>
          </h3>
          <select
            aria-label={copy.byEventType}
            value={eventTypeFilter}
            onChange={(e) => setEventTypeFilter(e.target.value)}
            className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-1.5 text-xs dark:border-white/10 dark:bg-[#111D3D]"
          >
            <option value="">{copy.categoryFilterAll}</option>
            {availableOps.map((ev) => (
              <option key={ev} value={ev}>
                {liveEventLabel(ev, locale)}
              </option>
            ))}
          </select>
        </div>
        {filteredEvents.length === 0 ? (
          <div className="text-xs text-slate-500">{copy.noEventsYet}</div>
        ) : (
          <div className="max-h-72 space-y-1.5 overflow-y-auto text-xs">
            {filteredEvents.map((ev) => {
              const demo = eventIsDemo(ev) || demoEnabled && demoEvents.some((d) => d.id === ev.id);
              return (
                <div
                  key={ev.id}
                  className="flex flex-col gap-1 rounded-xl bg-slate-50 p-2.5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between dark:bg-[#111D3D]"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <CheckCircle2 size={13} className={demo ? "text-amber-500" : "text-emerald-500"} />
                    <span className="font-bold text-slate-900 dark:text-white">{liveEventLabel(ev.event_type, locale)}</span>
                    <span className="text-slate-500">{ev.product_or_service || ev.sector_code}</span>
                    {ev.out_of_order && (
                      <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-bold text-amber-600">
                        {liveStatusLabel("out-of-order", locale)}
                      </span>
                    )}
                    {demo && (
                      <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-bold text-amber-700">
                        {liveStatusLabel("DEMO", locale)}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-3 font-mono text-[11px]">
                    {ev.amount !== null && ev.amount !== undefined && (
                      <span className="font-bold">
                        {ev.amount} {ev.currency}
                      </span>
                    )}
                    <time dateTime={ev.occurred_at} className="text-slate-500">
                      {new Date(ev.occurred_at).toLocaleString(localeTag)}
                    </time>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Diagnostics — secondary */}
      <details
        className="rounded-2xl border border-slate-200/60 bg-slate-50/50 p-3 text-xs dark:border-white/10 dark:bg-[#0B132B]/50"
        open={showDiagnostics}
        onToggle={(e) => setShowDiagnostics((e.target as HTMLDetailsElement).open)}
      >
        <summary className="flex cursor-pointer list-none items-center gap-2 font-semibold text-slate-600 dark:text-slate-300">
          <ChevronDown size={14} className={`transition ${showDiagnostics ? "rotate-180" : ""}`} />
          {copy.diagnosticsTitle}
        </summary>
        <p className="mt-2 text-slate-500">{copy.diagnosticsHint}</p>
        <dl className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
          <div>
            <dt className="text-slate-400">SSE</dt>
            <dd className="font-mono font-semibold">{sseState}</dd>
          </div>
          <div>
            <dt className="text-slate-400">seq</dt>
            <dd className="font-mono font-semibold">#{data?.latest_seq_id ?? 0}</dd>
          </div>
          <div>
            <dt className="text-slate-400">ms</dt>
            <dd className="font-mono font-semibold">{refreshDurationMs ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-slate-400">latency</dt>
            <dd className="font-mono font-semibold">{data?.metrics?.avg_ingestion_latency_ms ?? "—"}</dd>
          </div>
        </dl>
      </details>
    </div>
  );
}
