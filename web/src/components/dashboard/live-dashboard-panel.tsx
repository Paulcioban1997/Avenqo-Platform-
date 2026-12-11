"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock3,
  Layers,
  Plus,
  Radio,
  RefreshCw,
  Send,
  ShieldCheck,
  WifiOff,
} from "lucide-react";
import { useSession } from "@/lib/session-context";
import { getAuthHeaders } from "@/lib/api-headers";
import { useWorkspacePreference, isPreferenceString, isLiveWindow } from "@/lib/use-workspace-preference";
import { getLiveBiCopy } from "@/lib/i18n/live-bi-copy";
import type { LocaleCode } from "@/lib/i18n/types";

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
  active_sectors: SectorOption[];
  primary_sector: SectorOption;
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
  recent_events: LiveEventItem[];
  sources: LiveSourceItem[];
  establishments: Array<{ id: string; label: string; subdivision_code?: string | null }>;
  triggered_alerts: Array<{ id: string; name: string; metric_key: string; current_value: number; threshold: number; severity: string }>;
  open_dead_letters_count: number;
  metrics: { avg_ingestion_latency_ms: number; duplicates_prevented: number; active_sse_connections: number };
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
}

const OFFLINE_STORAGE_KEY = "avenqo_live_offline_queue_v1";

function sourceLabeledLive(src: LiveSourceItem): boolean {
  if (src.mode === "file_import" || src.connection_status === "historical_import") return false;
  return src.is_live;
}

function eventIsHistorical(ev: LiveEventItem): boolean {
  if (ev.source_mode === "file_import") return true;
  const provenance = (ev.provenance || "").toLowerCase();
  return provenance.includes("historical_import") || provenance.startsWith("dataset:");
}

export function LiveDashboardPanel({ locale }: { locale: LocaleCode | string }) {
  const isFr = String(locale || "fr").toLowerCase().startsWith("fr");
  const copy = getLiveBiCopy(locale);
  const { identity } = useSession();
  const companyId = identity?.company.id;
  const userId = identity?.user.id;
  const queueKey = companyId && userId ? `${OFFLINE_STORAGE_KEY}:${companyId}:${userId}` : null;
  const preferenceKey = (filter: string) => companyId && userId ? `avenqo:live:${companyId}:${userId}:${filter}` : null;

  const [data, setData] = useState<LiveDashboardData | null>(null);
  const [catalogSectors, setCatalogSectors] = useState<SectorOption[]>([]);
  const [sseState, setSseState] = useState<"connecting" | "connected" | "reconnecting">("connecting");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<Date | null>(null);
  const [refreshDurationMs, setRefreshDurationMs] = useState<number | null>(null);
  const requestIdRef = useRef(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Filters
  const [windowDays, setWindowDays] = useWorkspacePreference(preferenceKey("days"), 30, isLiveWindow);
  const [selectedSector, setSelectedSector] = useWorkspacePreference(preferenceKey("sector"), "", isPreferenceString);
  const [selectedEst, setSelectedEst] = useWorkspacePreference(preferenceKey("establishment"), "", isPreferenceString);
  const [productFilter, setProductFilter] = useWorkspacePreference(preferenceKey("product"), "", isPreferenceString);

  // Multi-sector editor modal toggle
  const [showSectorsCfg, setShowSectorsCfg] = useState(false);
  const [pickedSectors, setPickedSectors] = useState<string[]>([]);

  // Direct operational submission (Mode C) + offline queue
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
    setRefreshDurationMs(null);
    setRefreshing(false);
    setErrorMsg(null);
    try {
      const saved: OfflineQueuedOp[] = queueKey ? JSON.parse(localStorage.getItem(queueKey) || "[]") : [];
      setOfflineQueue(saved.filter(op => op.expected_company_id === companyId && op.expected_user_id === userId));
    } catch {
      setOfflineQueue([]);
    }
  }, [queueKey, companyId, userId]);

  const persistQueue = useCallback((next: OfflineQueuedOp[]) => {
    if (!queueKey || activeQueueKey.current !== queueKey) return;
    // Persist before acknowledging capture; never silently swallow quota failures.
    window.localStorage.setItem(queueKey, JSON.stringify(next));
    setOfflineQueue(next);
  }, [queueKey]);

  const fetchLive = useCallback(async (manual = false) => {
    const requestId = ++requestIdRef.current;
    const startedAt = performance.now();
    if (manual) setRefreshing(true);
    try {
      const params = new URLSearchParams({ window_days: String(windowDays) });
      if (selectedSector) params.set("sector_code", selectedSector);
      if (selectedEst) params.set("establishment_id", selectedEst);
      if (productFilter.trim()) params.set("product_or_service", productFilter.trim());
      const resp = await fetch(`/api/v1/live/dashboard?${params.toString()}`, { headers: getAuthHeaders(), cache: "no-store" });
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
      }
    }
  }, [windowDays, selectedSector, selectedEst, productFilter, pickedSectors.length, queueKey, companyId, userId]);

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

  // Authenticated SSE subscription via fetch stream with auto-reconnect + after_seq_id replay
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
        if (!resp.ok || !resp.body) {
          throw new Error("SSE stream unavailable");
        }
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

    if (typeof ReadableStream !== "undefined") {
      void connectSse();
    }
    return () => {
      cancelled = true;
      ctrl.abort();
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, [fetchLive, queueKey]);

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
          provenance: "web_direct_ops",
        }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      if (removeIdx !== undefined) {
        persistQueue(offlineQueue.filter((_, i) => i !== removeIdx));
      }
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

  const pill = statusPill();
  const visibleEvents = (data?.recent_events || []).filter((ev) => !eventIsHistorical(ev));

  return (
    <div className="space-y-5">
      {/* Live Header + Status Badge + Multi-Sector Filter Bar */}
      <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Radio size={17} className="text-emerald-500" />
              <h2 className="text-base font-extrabold text-slate-900 dark:text-white">{copy.liveHeaderTitle}</h2>
              <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${pill.cls}`}>{pill.text}</span>
              {data && (
                <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-[#0076FF]/10 text-[#0076FF]">
                  seq #{data.latest_seq_id}
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 dark:text-[#94A3B8] mt-1">{copy.liveHeaderSubtitle}</p>
            <p role="status" className="text-xs text-slate-500 dark:text-[#94A3B8] mt-1">
              {refreshing
                ? (isFr ? "Actualisation en cours…" : "Refreshing…")
                : lastUpdatedAt && `${isFr ? "Données actualisées à" : "Data refreshed at"} ${lastUpdatedAt.toLocaleTimeString(locale)} · ${isFr ? "Requête" : "Request"} ${refreshDurationMs} ms`}
            </p>
            <p className="text-xs text-slate-500 dark:text-[#94A3B8] mt-1">
              {isFr
                ? "Actualiser relit les opérations enregistrées avec ces filtres. Sans nouvelle opération, les chiffres restent identiques. Un fichier importé est un instantané ; il ne crée pas un flux continu."
                : "Refresh reloads recorded operations with these filters. Without new operations, figures stay unchanged. An imported file is a snapshot; it does not create a continuous stream."}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <button
              type="button"
              onClick={() => setShowSectorsCfg((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-white/10 font-semibold cursor-pointer hover:bg-slate-100 dark:hover:bg-white/5"
            >
              <Layers size={13} />
              <span>{copy.multiSectorBtn} ({data?.active_sectors?.length || 1})</span>
            </button>
            <button
              type="button"
              onClick={() => void fetchLive(true)}
              disabled={loading || refreshing}
              aria-busy={loading || refreshing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#0076FF] text-white font-bold cursor-pointer"
            >
              <RefreshCw size={13} className={loading || refreshing ? "animate-spin" : ""} />
              <span>{isFr ? "Actualiser" : "Refresh"}</span>
            </button>
          </div>
        </div>

        {/* Filter Controls */}
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5 text-xs pt-2 border-t border-slate-100 dark:border-white/[0.06]">
          <select
            aria-label={copy.sectorsLabel}
            value={selectedSector}
            onChange={(e) => setSelectedSector(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] font-semibold"
          >
            <option value="">{data?.primary_sector ? (isFr ? data.primary_sector.name_fr : data.primary_sector.name_en) : copy.sectorsLabel}</option>
            {(data?.active_sectors || []).map((s) => (
              <option key={s.sector_code} value={s.sector_code}>
                {isFr ? s.name_fr : s.name_en}
              </option>
            ))}
          </select>

          <select
            aria-label={copy.establishmentFilterAll}
            value={selectedEst}
            onChange={(e) => setSelectedEst(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] font-semibold"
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
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] font-semibold"
          >
            <option value={1}>{isFr ? "Aujourd'hui (24 h)" : "Today (24h)"}</option>
            <option value={7}>{isFr ? "7 derniers jours" : "Last 7 days"}</option>
            <option value={30}>{isFr ? "30 derniers jours" : "Last 30 days"}</option>
          </select>

          <input
            type="search"
            value={productFilter}
            onChange={(e) => setProductFilter(e.target.value)}
            placeholder={copy.productFilterPlaceholder}
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D]"
          />
        </div>

        {showSectorsCfg && catalogSectors.length > 0 && (
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-[#111D3D] space-y-2 text-xs">
            <div className="font-bold">{isFr ? "Sélectionner un ou plusieurs secteurs d'activité :" : "Select one or more business sectors:"}</div>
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
                    className={`px-2.5 py-1 rounded-full font-semibold cursor-pointer border ${
                      checked
                        ? "bg-[#0076FF] text-white border-[#0076FF]"
                        : "bg-white dark:bg-[#0B132B] border-slate-200 dark:border-white/10"
                    }`}
                  >
                    {isFr ? sec.name_fr : sec.name_en}
                  </button>
                );
              })}
            </div>
            <button
              type="button"
              onClick={() => void saveSectors()}
              className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white font-bold cursor-pointer"
            >
              {isFr ? "Enregistrer les secteurs" : "Save sectors"}
            </button>
          </div>
        )}
      </div>

      {errorMsg && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/25 text-xs font-semibold text-rose-700 dark:text-rose-300">
          {errorMsg}
        </div>
      )}

      {/* Alerts */}
      {(data?.triggered_alerts || []).length > 0 && (
        <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-1 text-xs">
          <div className="font-bold flex items-center gap-1.5 text-amber-700 dark:text-amber-300">
            <AlertTriangle size={14} />
            <span>{copy.alertsTitle}</span>
          </div>
          {data?.triggered_alerts.map((al) => (
            <div key={al.id}>
              • {al.name}: <strong>{al.current_value}</strong> (seuil {al.threshold})
            </div>
          ))}
        </div>
      )}

      {/* Sector Contextual KPIs — only values the company query actually returned. */}
      {(() => {
        const sectorCode = data?.primary_sector?.sector_code || "";
        const hideRetail = ["healthcare_services", "hair_barbershop", "wellness_beauty", "transport_logistics", "manufacturing_industry"].includes(sectorCode);
        const supplied = (data?.kpis || []).filter((k) => {
          if (hideRetail && (["sales_count", "revenue", "orders", "average_order_value", "products", "top_profitable_products", "loss_making_products"].includes(k.key) || /\b(sales?|orders?|products?|ventes?|commandes?|produits?)\b/i.test(`${k.label_fr} ${k.label_en}`))) {
            return false;
          }
          return Number(k.value) !== 0 || Number(k.previous_value || 0) !== 0;
        });
        if (supplied.length === 0) {
          return <p role="status" className="text-sm text-slate-500">{copy.noEventsYet}</p>;
        }
        return (
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {supplied.map((k) => (
          <div key={k.key} className="p-4 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08]">
            <div className="text-xs text-slate-500 dark:text-[#94A3B8]">{isFr ? k.label_fr : k.label_en}</div>
            <div className="text-2xl font-extrabold text-slate-900 dark:text-white mt-1">
              {k.value.toLocaleString(isFr ? "fr-CA" : "en-US")} {k.currency ? k.currency : ""}
            </div>
            {k.delta_percent !== null && (
              <div className={`text-[11px] font-bold mt-1 ${k.delta_percent >= 0 ? "text-emerald-500" : "text-rose-500"}`}>
                {k.delta_percent >= 0 ? "+" : ""}{k.delta_percent}% vs N-1
              </div>
            )}
          </div>
        ))}
      </div>
        );
      })()}

      {data && <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-[#0B132B]">
        <h3 className="font-bold">{isFr ? "Activité horaire — opérations reçues" : "Hourly activity — received operations"}</h3>
        <p className="mt-1 text-xs text-slate-500">{isFr ? "Période et filtres sélectionnés. Heures affichées dans le fuseau de votre appareil." : "Selected period and filters. Times displayed in your device’s time zone."}</p>
        {(data.hourly_activity || []).length === 0 ? <p className="mt-4 text-sm text-slate-500">{copy.noEventsYet}</p> : <div className="mt-5 flex h-48 items-end gap-3 overflow-x-auto pb-9" role="list" aria-label={isFr ? "Opérations par heure" : "Operations per hour"}>
          {(data.hourly_activity || []).map(point => <div role="listitem" key={point.period} className="relative flex h-full min-w-14 flex-1 items-end" title={`${new Date(point.period).toLocaleString(String(locale))}: ${point.events}`}>
            <div className="w-full rounded-t-lg bg-blue-500 dark:bg-blue-400" style={{ height: `${Math.max(2, point.events / Math.max(1, ...data.hourly_activity!.map(row => row.events)) * 100)}%` }}>
              <span className="block text-center text-xs font-bold text-white">{point.events}</span>
            </div>
            <time dateTime={point.period} className="absolute -bottom-8 left-0 w-full text-center text-[10px] text-slate-500">{new Date(point.period).toLocaleString(String(locale), { month: "numeric", day: "numeric", hour: "2-digit" })}</time>
          </div>)}
        </div>}
      </section>}

      {/* Financial Truth Pipeline */}
      {data && (
        <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] space-y-3">
          <h3 className="text-sm font-extrabold flex items-center gap-2 text-slate-900 dark:text-white">
            <ShieldCheck size={15} className="text-emerald-500" />
            <span>{copy.funnelTitle}</span>
          </h3>
          <div className="grid grid-cols-2 md:grid-cols-6 gap-2.5 text-xs">
            {[
              { label: isFr ? "Opérations" : "Operations", val: data.financial_lifecycle.operations_count, cur: "" },
              { label: isFr ? "Ventes enregistrées" : "Recorded Sales", val: data.financial_lifecycle.sales_recorded, cur: data.currency, retail: true },
              { label: isFr ? "Factures émises" : "Invoices Issued", val: data.financial_lifecycle.invoices_issued, cur: data.currency },
              { label: isFr ? "Paiements autorisés" : "Authorized", val: data.financial_lifecycle.payment_authorized, cur: data.currency },
              { label: isFr ? "Encaisse confirmée" : "Confirmed Cash", val: data.financial_lifecycle.confirmed_bank_settlement, cur: data.currency, hi: true },
              { label: isFr ? "Remboursements" : "Refunds", val: data.financial_lifecycle.refunds, cur: data.currency },
            ].filter((step) => {
              const sectorCode = data.primary_sector?.sector_code || "";
              const hideRetail = ["healthcare_services", "hair_barbershop", "wellness_beauty", "transport_logistics", "manufacturing_industry"].includes(sectorCode);
              return !(hideRetail && step.retail);
            }).map((step) => (
              <div
                key={step.label}
                className={`p-3 rounded-xl border ${
                  step.hi
                    ? "bg-emerald-500/10 border-emerald-500/30"
                    : "bg-slate-50 dark:bg-[#111D3D] border-slate-200/60 dark:border-white/[0.06]"
                }`}
              >
                <div className="text-[11px] text-slate-500">{step.label}</div>
                <div className="text-sm font-extrabold mt-0.5">
                  {step.val.toLocaleString(isFr ? "fr-CA" : "en-US")} {step.cur}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Mode C Direct Operational Entry + Offline Sync + Live Data Hub */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <form
          onSubmit={handleDirectSubmit}
          className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] space-y-3"
        >
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-extrabold flex items-center gap-2 text-slate-900 dark:text-white">
              <Plus size={15} className="text-[#0076FF]" />
              <span>{copy.quickOpTitle}</span>
            </h3>
            {offlineQueue.length > 0 && (
              <button
                type="button"
                onClick={() => void submitOperation(offlineQueue[0], 0)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-amber-500/15 text-amber-700 text-[11px] font-bold cursor-pointer"
              >
                <WifiOff size={11} />
                <span>{copy.offlineQueueBadge} ({offlineQueue.length}) · {copy.syncOfflineBtn}</span>
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
            <select
              aria-label="Event type"
              value={opType}
              onChange={(e) => setOpType(e.target.value)}
              className="px-2.5 py-2 rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D] font-semibold"
            >
              {availableOps.map((ev) => (
                <option key={ev} value={ev}>
                  {ev}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={opItem}
              onChange={(e) => setOpItem(e.target.value)}
              placeholder={isFr ? "Service / Livraison / SKU…" : "Service / Delivery / SKU…"}
              className="px-2.5 py-2 rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D]"
            />
            <input
              type="number"
              step="0.01"
              value={opAmount}
              onChange={(e) => setOpAmount(e.target.value)}
              placeholder={isFr ? "Montant (optionnel)" : "Amount (optional)"}
              className="px-2.5 py-2 rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-[#111D3D]"
            />
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#0076FF] hover:bg-[#0062D6] text-white text-xs font-bold cursor-pointer"
          >
            <Send size={13} />
            <span>{copy.submitOpBtn}</span>
          </button>
        </form>

        {/* Live Data Hub (4 Modes + Honest Freshness) */}
        <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] space-y-2.5">
          <h3 className="text-sm font-extrabold flex items-center gap-2 text-slate-900 dark:text-white">
            <Activity size={15} className="text-[#00D4FF]" />
            <span>{copy.dataHubTitle}</span>
          </h3>
          {(data?.sources || []).length === 0 ? (
            <div className="text-xs text-slate-500">{copy.statusIdle}</div>
          ) : (
            <div className="space-y-2 max-h-48 overflow-y-auto text-xs">
              {(data?.sources || []).map((src) => (
                <div key={src.id} className="p-2.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] flex items-center justify-between gap-2">
                  <div>
                    <div className="font-bold text-slate-900 dark:text-white">{src.name}</div>
                    <div className="text-[11px] text-slate-500">
                      {src.mode} · {src.events_processed_count} evt · {isFr ? src.freshness_label_fr : src.freshness_label_en}
                    </div>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                      sourceLabeledLive(src) ? "bg-emerald-500/15 text-emerald-600" : "bg-slate-200 dark:bg-white/10 text-slate-600 dark:text-slate-300"
                    }`}
                  >
                    {sourceLabeledLive(src) ? "LIVE" : src.connection_status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Live Events Stream */}
      <div className="p-5 rounded-2xl bg-white dark:bg-[#0B132B] border border-slate-200/80 dark:border-white/[0.08] space-y-3">
        <h3 className="text-sm font-extrabold flex items-center gap-2 text-slate-900 dark:text-white">
          <Clock3 size={15} className="text-[#0076FF]" />
          <span>{copy.eventsStreamTitle}</span>
        </h3>
        {visibleEvents.length === 0 ? (
          <div className="text-xs text-slate-500">{copy.noEventsYet}</div>
        ) : (
          <div className="space-y-1.5 max-h-64 overflow-y-auto text-xs">
            {visibleEvents.map((ev) => (
              <div key={ev.id} className="p-2.5 rounded-xl bg-slate-50 dark:bg-[#111D3D] flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <CheckCircle2 size={13} className="text-emerald-500" />
                  <span className="font-bold text-slate-900 dark:text-white">{ev.event_type}</span>
                  <span className="text-slate-500">{ev.product_or_service || ev.sector_code}</span>
                  {ev.out_of_order && (
                    <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-600 text-[10px] font-bold">
                      out-of-order
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-3 font-mono text-[11px]">
                  {ev.amount !== null && ev.amount !== undefined && (
                    <span className="font-bold">
                      {ev.amount} {ev.currency}
                    </span>
                  )}
                  <span className="text-slate-400">#{ev.seq_id}</span>
                  <time dateTime={ev.occurred_at} className="text-slate-500">{new Date(ev.occurred_at).toLocaleString(String(locale))}</time>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
