"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Bell,
  Calendar,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  CreditCard,
  Database,
  Download,
  FileText,
  Globe2,
  History,
  List,
  MapPin,
  Moon,
  Package,
  Radio,
  Receipt,
  RefreshCw,
  Sun,
  Truck,
  Zap,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { formatOperationalAmount, formatOperationDate, normalizeOperationalCurrency } from "@/lib/operational-money";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { EarthGlobe, type EarthArc, type EarthFocusTarget, type EarthMarker, type EarthPulse } from "./earth-globe";
import { GeoArcLegend, GeoExplorerBreadcrumb, GlobalTransactionsKpiStrip } from "./explorer-overlays";
import { UrbanSatelliteView } from "./urban-satellite-view";
import { CompanyLocationModal, type CompanyLocationState } from "./company-location-modal";
import { formatZonedDateTime, isDaylightAt } from "./solar-position";
import type { DataMode } from "@/lib/intelligence-mode-context";

type ActiveTab = "history" | "live";
type PeriodKey = "all" | "30d" | "7d" | "24h" | "today";

interface DatasetOption {
  id: string;
  name: string;
  rows_count: number;
  columns_count?: number;
  uploaded_at?: string | null;
  status: string;
  dataset_kind?: "delivery" | "commerce" | "operations";
}

interface ConnectorOption {
  id: string;
  provider: string;
  display_name: string;
  status: string;
  connection_status: string;
  is_live: boolean;
  is_demo?: boolean;
  last_successful_sync?: string | null;
  records_processed?: number;
}

interface SummaryKpi {
  key: string;
  label: string;
  value: string | number | null;
  kind: "count" | "currency" | "text" | "timestamp";
  currency?: string;
}

interface OperationRow {
  id: string;
  reference: string;
  occurred_at: string | null;
  city: string | null;
  country: string;
  region?: string | null;
  timezone: string | null;
  status: string;
  operation_type: string;
  wave_kind?: NonNullable<EarthPulse["kind"]>;
  amount: number | null;
  currency: string | null;
  latitude: number | null;
  longitude: number | null;
  season?: string | null;
  has_receipt?: boolean;
  receipt_id?: string | null;
  source_name?: string | null;
}

interface CompanySiteMarker extends EarthMarker {
  city: string | null;
  country: string;
  country_code?: string | null;
  timezone: string | null;
  layer?: string;
  street?: string | null;
  precision?: string | null;
  amount?: string | null;
  region?: string | null;
  continent?: string | null;
  source_dataset?: string | null;
  operations_count?: number;
  distinct_orders?: number;
  revenue_total?: number | null;
  currency?: string | null;
  last_occurred_at?: string | null;
  wave_kind?: NonNullable<EarthPulse["kind"]>;
}

interface GlobalActivityNotification {
  id: string;
  event_type: string;
  wave_kind: NonNullable<EarthPulse["kind"]>;
  city: string | null;
  country: string | null;
  region?: string | null;
  timezone?: string | null;
  latitude: number | null;
  longitude: number | null;
  amount: number | null;
  currency: string | null;
  provenance: string;
  status: string;
  occurred_at: string;
  document_ref?: string | null;
}

interface SnapshotResponse {
  scope: "tenant_company_sites" | "tenant_authorized_geography";
  generated_at: string;
  mode?: "global" | "live" | "history";
  workspace: {
    company_name?: string;
    industry: string | null;
    timezone: string;
    city: string | null;
    country: string;
    latitude?: number | null;
    longitude?: number | null;
    geolocation_status?: string;
  };
  markers: CompanySiteMarker[];
  arcs?: EarthArc[];
  available_datasets?: DatasetOption[];
  selected_dataset?: {
    id: string;
    name: string;
    rows_count: number;
    valid_coords_count: number;
    distinct_orders?: number;
    total_revenue?: number | null;
    period_start?: string | null;
    period_end?: string | null;
    dataset_kind?: "delivery" | "commerce" | "operations";
  } | null;
  available_connectors?: ConnectorOption[];
  selected_connector_id?: string;
  summary_kpis?: SummaryKpi[];
  operations?: {
    items: OperationRow[];
    total: number;
    page: number;
    page_size: number;
    has_more: boolean;
  };
  source_state?: {
    state?: string | null;
    freshness?: string | null;
    is_live?: boolean;
    last_synchronized_at?: string | null;
  };
  kpis?: {
    marker_count: number;
    site_count: number;
    countries: number;
  };
}

const WAVE_BADGE: Record<NonNullable<EarthPulse["kind"]>, string> = {
  sale: "border-cyan-400/35 bg-cyan-500/15 text-cyan-200",
  payment: "border-emerald-400/35 bg-emerald-500/15 text-emerald-200",
  delivery: "border-purple-400/35 bg-purple-500/15 text-purple-200",
  warning: "border-amber-400/35 bg-amber-500/15 text-amber-200",
  error: "border-rose-400/35 bg-rose-500/15 text-rose-200",
};

function statusChipClass(status: string): string {
  const s = (status || "").toLowerCase();
  if (/(livr|deliver|paid|pay|confirm|complet|valid|settled|reçu)/.test(s)) {
    return "border-emerald-400/35 bg-emerald-500/15 text-emerald-700 dark:text-emerald-200";
  }
  if (/(transit|cours|ship|en_cours|progress)/.test(s)) {
    return "border-cyan-400/35 bg-cyan-500/15 text-cyan-700 dark:text-cyan-200";
  }
  if (/(fail|error|erreur|cancel|annul|reject)/.test(s)) {
    return "border-rose-400/35 bg-rose-500/15 text-rose-700 dark:text-rose-200";
  }
  return "border-slate-300/60 bg-slate-100 text-slate-700 dark:border-white/15 dark:bg-white/10 dark:text-slate-200";
}

function seasonLabel(date: Date, lat: number | null | undefined, t: (fr: string, en: string) => string): string {
  if (lat == null || !Number.isFinite(lat)) return "—";
  const md = (date.getUTCMonth() + 1) * 100 + date.getUTCDate();
  const north =
    md >= 320 && md < 621
      ? t("Printemps", "Spring")
      : md >= 621 && md < 922
        ? t("Été", "Summer")
        : md >= 922 && md < 1221
          ? t("Automne", "Autumn")
          : t("Hiver", "Winter");
  if (lat >= 0) return north;
  if (north === t("Hiver", "Winter")) return t("Été", "Summer");
  if (north === t("Été", "Summer")) return t("Hiver", "Winter");
  if (north === t("Printemps", "Spring")) return t("Automne", "Autumn");
  return t("Printemps", "Spring");
}

function formatKpiValue(kpi: SummaryKpi, locale: string): string {
  if (kpi.value === null || kpi.value === undefined || kpi.value === "") return "—";
  if (kpi.kind === "count" && typeof kpi.value === "number") {
    return new Intl.NumberFormat(locale).format(kpi.value);
  }
  if (kpi.kind === "currency" && typeof kpi.value === "number") {
    return formatOperationalAmount(kpi.value, kpi.currency, locale);
  }
  if (kpi.kind === "timestamp" && typeof kpi.value === "string") {
    try {
      return new Intl.DateTimeFormat(locale, { dateStyle: "short", timeStyle: "short" }).format(new Date(kpi.value));
    } catch {
      return kpi.value;
    }
  }
  return String(kpi.value);
}

function kpiIcon(key: string) {
  switch (key) {
    case "rows_imported":
      return <FileText size={16} className="text-cyan-400" />;
    case "valid_coords":
      return <CheckCircle2 size={16} className="text-emerald-400" />;
    case "source_type":
      return <Database size={16} className="text-sky-400" />;
    case "period_span":
      return <Calendar size={16} className="text-indigo-400" />;
    case "distinct_orders":
    case "orders":
      return <Package size={16} className="text-cyan-400" />;
    case "deliveries":
      return <Truck size={16} className="text-purple-400" />;
    case "payments":
      return <CreditCard size={16} className="text-emerald-400" />;
    case "last_event":
      return <Zap size={16} className="text-amber-400" />;
    default:
      return <Globe2 size={16} className="text-cyan-400" />;
  }
}

export function BusinessGlobalIntelligence({ onOpenMode }: { onOpenMode?: (mode: Exclude<DataMode, "global">) => void } = {}) {
  const { locale } = useLocale();
  const t = useCallback((fr: string, en: string) => globalV3Text(locale, fr, en), [locale]);
  const [activeTab, setActiveTab] = useState<ActiveTab>("history");
  const [selectedDatasetId, setSelectedDatasetId] = useState<string>("");
  const [selectedConnectorId, setSelectedConnectorId] = useState<string>("all");
  const [period, setPeriod] = useState<PeriodKey>("all");
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [data, setData] = useState<SnapshotResponse | null>(null);
  const [selected, setSelected] = useState<CompanySiteMarker | null>(null);
  const [selectedOp, setSelectedOp] = useState<OperationRow | null>(null);
  const [previousFocus, setPreviousFocus] = useState<CompanySiteMarker | null>(null);
  const [urbanMode, setUrbanMode] = useState(false);
  const [locationModalOpen, setLocationModalOpen] = useState(false);
  const [notifications, setNotifications] = useState<GlobalActivityNotification[]>([]);
  const [pulses, setPulses] = useState<EarthPulse[]>([]);
  const [focusRequest, setFocusRequest] = useState<EarthFocusTarget | null>(null);
  const focusSeqRef = useRef(0);
  const lastInitialFocusSourceRef = useRef<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [clock, setClock] = useState(() => new Date());
  const [streamConnected, setStreamConnected] = useState(false);
  const lastSeqIdRef = useRef<number | null>(null);
  const tableRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);

  const issueFocus = useCallback((latitude: number, longitude: number, zoom?: number) => {
    focusSeqRef.current += 1;
    setFocusRequest({ latitude, longitude, zoom, requestId: focusSeqRef.current });
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => setClock(new Date()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const load = useCallback(
    async (opts?: { datasetId?: string; connectorId?: string; tab?: ActiveTab; nextPage?: number; nextPeriod?: PeriodKey }) => {
      const tab = opts?.tab ?? activeTab;
      const dsId = opts?.datasetId !== undefined ? opts.datasetId : selectedDatasetId;
      const connId = opts?.connectorId !== undefined ? opts.connectorId : selectedConnectorId;
      const p = opts?.nextPeriod ?? period;
      const pg = opts?.nextPage ?? page;

      setLoading(true);
      setError("");
      try {
        const query = new URLSearchParams({
          mode: tab,
          period: tab === "live" && p === "all" ? "today" : p,
          page: String(pg),
          page_size: String(pageSize),
        });
        if (tab === "history" && dsId) query.set("dataset_id", dsId);
        if (tab === "live" && connId) query.set("connector_id", connId);

        const res = await apiFetch(`/api/v1/global-intelligence/snapshot?${query.toString()}`, {
          cache: "no-store",
        });
        if (!res.ok) throw new Error("global_intelligence_unavailable");
        const payload = (await res.json()) as SnapshotResponse;
        setData(payload);

        // Sync dataset selector cleanly when backend chose default single dataset
        if (tab === "history" && !dsId && payload.selected_dataset?.id) {
          setSelectedDatasetId(payload.selected_dataset.id);
        }

        const nextMarkers = payload.markers ?? [];
        const sourceFocusKey =
          tab === "history"
            ? `history:${payload.selected_dataset?.id || dsId || "none"}`
            : `live:${connId || "all"}`;
        const shouldFocusFirstMarker =
          nextMarkers.length > 0 && lastInitialFocusSourceRef.current !== sourceFocusKey;
        setSelected((current) => {
          if (current && nextMarkers.some((m) => m.id === current.id)) {
            return nextMarkers.find((m) => m.id === current.id) ?? nextMarkers[0] ?? null;
          }
          return nextMarkers[0] ?? null;
        });
        if (shouldFocusFirstMarker && tab === "history") {
          lastInitialFocusSourceRef.current = sourceFocusKey;
          issueFocus(nextMarkers[0].latitude, nextMarkers[0].longitude, 1);
        } else if (shouldFocusFirstMarker && tab === "live") {
          // Record key without hijacking continuous free rotation on the Live globe
          lastInitialFocusSourceRef.current = sourceFocusKey;
        }
      } catch {
        setError(
          t(
            "Impossible de charger les données géographiques autorisées.",
            "Unable to load authorized geographic data.",
          ),
        );
      } finally {
        setLoading(false);
      }
    },
    [activeTab, issueFocus, page, period, selectedConnectorId, selectedDatasetId, t],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const handleIncomingActivity = useCallback((raw: Record<string, unknown>) => {
    const geo = raw.geo && typeof raw.geo === "object" ? (raw.geo as Record<string, unknown>) : null;
    const lat = geo && typeof geo.latitude === "number" ? geo.latitude : null;
    const lng = geo && typeof geo.longitude === "number" ? geo.longitude : null;
    const kindRaw = String(raw.wave_kind || "sale");
    const wave_kind: NonNullable<EarthPulse["kind"]> =
      kindRaw === "payment" || kindRaw === "delivery" || kindRaw === "warning" || kindRaw === "error"
        ? kindRaw
        : "sale";
    const notif: GlobalActivityNotification = {
      id: String(raw.id || `${Date.now()}`),
      event_type: String(raw.event_type || "Activity"),
      wave_kind,
      city: geo && typeof geo.city === "string" ? geo.city : null,
      country: geo && typeof geo.country === "string" ? geo.country : null,
      region: geo && typeof geo.region === "string" ? geo.region : null,
      timezone: geo && typeof geo.timezone === "string" ? geo.timezone : null,
      latitude: lat,
      longitude: lng,
      amount: typeof raw.amount === "number" ? raw.amount : null,
      currency: normalizeOperationalCurrency(raw.currency),
      provenance: String(raw.provenance || "live"),
      status: String(raw.status || "received"),
      occurred_at: String(raw.occurred_at || new Date().toISOString()),
      document_ref: typeof raw.document_ref === "string" ? raw.document_ref : null,
    };
    setNotifications((prev) => [notif, ...prev.filter((n) => n.id !== notif.id)].slice(0, 25));
    if (lat !== null && lng !== null) {
      setPulses((prev) =>
        [
          {
            id: notif.id,
            latitude: lat,
            longitude: lng,
            kind: wave_kind,
            label: notif.city || notif.event_type,
            createdAt: Date.now(),
          },
          ...prev.filter((p) => p.id !== notif.id),
        ].slice(0, 16),
      );
    }

    const payloadObj = raw.payload && typeof raw.payload === "object" ? (raw.payload as Record<string, unknown>) : null;
    const reference =
      (payloadObj && typeof payloadObj.reference === "string" && payloadObj.reference.trim()) ||
      (payloadObj && typeof payloadObj.order_id === "string" && payloadObj.order_id.trim()) ||
      (typeof raw.idempotency_key === "string" && raw.idempotency_key.trim()) ||
      notif.id.slice(0, 10);

    const newOp: OperationRow = {
      id: notif.id,
      reference,
      occurred_at: notif.occurred_at,
      city: notif.city,
      country: notif.country || t("Localisation non déterminée", "Undetermined location"),
      region: notif.region ?? null,
      timezone: notif.timezone ?? null,
      status: notif.status,
      operation_type: notif.event_type,
      wave_kind,
      amount: notif.amount,
      currency: notif.currency,
      latitude: lat,
      longitude: lng,
      has_receipt: Boolean(notif.document_ref),
      receipt_id: notif.document_ref ?? null,
      source_name: notif.provenance,
    };

    const lowType = notif.event_type.toLowerCase();
    const isOrder = /(order|sale|commande|vente)/.test(lowType);
    const isDelivery = /(delivery|livraison|ship|transit)/.test(lowType);
    const isPayment = /(payment|paiement|settled)/.test(lowType);

    setData((prev) => {
      if (!prev) return prev;
      const existingOps = prev.operations?.items ?? [];
      const isDuplicateOp = existingOps.some((op) => op.id === newOp.id);
      const nextOpsItems = isDuplicateOp ? existingOps : [newOp, ...existingOps].slice(0, pageSize);
      const nextOpsTotal = isDuplicateOp ? (prev.operations?.total ?? existingOps.length) : (prev.operations?.total ?? existingOps.length) + 1;

      let nextMarkers = prev.markers;
      if (lat !== null && lng !== null && !isDuplicateOp) {
        const already = prev.markers.some((m) => m.city && notif.city && m.city.toLowerCase() === notif.city.toLowerCase());
        nextMarkers = already
          ? prev.markers.map((m) =>
              m.city && notif.city && m.city.toLowerCase() === notif.city.toLowerCase()
                ? { ...m, operations_count: (m.operations_count ?? 1) + 1, wave_kind }
                : m,
            )
          : [
              ...prev.markers,
              {
                id: `sse-${notif.id}`,
                layer: wave_kind === "delivery" ? "deliveries" : "orders",
                name: notif.city || notif.event_type,
                city: notif.city,
                country: notif.country || t("Localisation non déterminée", "Undetermined location"),
                region: notif.region ?? null,
                timezone: notif.timezone ?? null,
                latitude: lat,
                longitude: lng,
                operations_count: 1,
                wave_kind,
              },
            ];
      }

      const baseKpis: SummaryKpi[] =
        prev.summary_kpis && prev.summary_kpis.length > 0
          ? prev.summary_kpis
          : [
              { key: "orders", label: t("Commandes", "Orders"), value: 0, kind: "count" },
              { key: "deliveries", label: t("Livraisons en cours", "Active deliveries"), value: 0, kind: "count" },
              { key: "payments", label: t("Paiements confirmés", "Confirmed payments"), value: 0, kind: "count" },
              { key: "last_event", label: t("Dernier événement", "Last event"), value: null, kind: "timestamp" },
            ];

      const nextKpis = isDuplicateOp
        ? baseKpis
        : baseKpis.map((kpi) => {
            if (kpi.key === "orders" && isOrder) {
              return { ...kpi, value: (typeof kpi.value === "number" ? kpi.value : 0) + 1 };
            }
            if (kpi.key === "deliveries" && isDelivery) {
              return { ...kpi, value: (typeof kpi.value === "number" ? kpi.value : 0) + 1 };
            }
            if (kpi.key === "payments" && isPayment) {
              return { ...kpi, value: (typeof kpi.value === "number" ? kpi.value : 0) + 1 };
            }
            if (kpi.key === "last_event") {
              return { ...kpi, value: notif.occurred_at, kind: "timestamp" as const };
            }
            return kpi;
          });

      return {
        ...prev,
        source_state: { ...(prev.source_state ?? {}), is_live: true },
        markers: nextMarkers,
        summary_kpis: nextKpis,
        operations: {
          items: nextOpsItems,
          total: nextOpsTotal,
          page: prev.operations?.page ?? 1,
          page_size: prev.operations?.page_size ?? pageSize,
          has_more: nextOpsTotal > nextOpsItems.length,
        },
      };
    });
  }, [pageSize, t]);

  // Persistent SSE stream in Live tab — updates pulses/markers in-place WITHOUT tearing down WebGL!
  useEffect(() => {
    if (activeTab !== "live") {
      setStreamConnected(false);
      return;
    }
    if (typeof ReadableStream === "undefined") return;
    const controller = new AbortController();
    let active = true;
    const connect = async () => {
      let delayMs = 1000;
      while (active && !controller.signal.aborted) {
        const query = new URLSearchParams({ mode: "live", once: "false" });
        if (selectedConnectorId && selectedConnectorId !== "all") {
          query.set("connector_id", selectedConnectorId);
        }
        if (lastSeqIdRef.current !== null) {
          query.set("after_seq_id", String(lastSeqIdRef.current));
        }
        try {
          const res = await apiFetch(`/api/v1/global-intelligence/stream?${query.toString()}`, {
            cache: "no-store",
            signal: controller.signal,
            headers: { Accept: "text/event-stream" },
          });
          if (!res || !res.ok || !res.body || typeof res.body.getReader !== "function") {
            setStreamConnected(false);
            break;
          }
          setStreamConnected(true);
          delayMs = 1000;
          const reader = res.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          while (active && !controller.signal.aborted) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const blocks = buffer.split(/\r?\n\r?\n/);
            buffer = blocks.pop() ?? "";
            for (const block of blocks) {
              const lines = block.split(/\r?\n/);
              let currentEvent = "message";
              let dataPayload = "";
              for (const line of lines) {
                if (line.startsWith("id:")) {
                  const parsedId = Number(line.slice(3).trim());
                  if (Number.isFinite(parsedId) && parsedId >= 0) {
                    lastSeqIdRef.current = Math.max(lastSeqIdRef.current ?? 0, parsedId);
                  }
                } else if (line.startsWith("event:")) {
                  currentEvent = line.slice(6).trim();
                } else if (line.startsWith("data:")) {
                  dataPayload += line.slice(5).trim();
                }
              }
              if (!dataPayload) continue;
              try {
                const parsed = JSON.parse(dataPayload) as Record<string, unknown>;
                if (currentEvent === "snapshot" && typeof parsed.latest_seq_id === "number") {
                  lastSeqIdRef.current = Math.max(lastSeqIdRef.current ?? 0, parsed.latest_seq_id);
                } else if (currentEvent === "activity" && active) {
                  if (typeof parsed.seq_id === "number") {
                    lastSeqIdRef.current = Math.max(lastSeqIdRef.current ?? 0, parsed.seq_id);
                  }
                  handleIncomingActivity(parsed);
                }
              } catch {
                // Ignore malformed SSE chunk
              }
            }
          }
        } catch {
          if (!active || controller.signal.aborted) break;
          setStreamConnected(false);
        }
        if (!active || controller.signal.aborted) break;
        await new Promise((resolve) => window.setTimeout(resolve, delayMs));
        delayMs = Math.min(delayMs * 2, 5000);
      }
    };
    void connect();
    return () => {
      active = false;
      controller.abort();
    };
  }, [activeTab, handleIncomingActivity, selectedConnectorId]);

  const isLiveConnected = useMemo(() => {
    if (activeTab !== "live") return false;
    return (data?.operations?.items?.length ?? 0) > 0 || notifications.length > 0;
  }, [activeTab, data?.operations?.items?.length, notifications.length]);

  const markers = data?.markers ?? [];
  const operations = data?.operations?.items ?? [];
  const totalOps = data?.operations?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalOps / pageSize));
  const summaryKpis: SummaryKpi[] = useMemo(() => {
    if (data?.summary_kpis && data.summary_kpis.length > 0) return data.summary_kpis;
    if (activeTab === "history") {
      return [
        { key: "rows_imported", label: t("Lignes importées", "Imported rows"), value: 0, kind: "count" },
        { key: "valid_coords", label: t("Coordonnées valides", "Valid coordinates"), value: 0, kind: "count" },
        { key: "source_type", label: t("Source", "Source"), value: t("Fichier importé", "Imported file"), kind: "text" },
        { key: "period_span", label: t("Période", "Period"), value: t("À confirmer", "Pending"), kind: "text" },
      ];
    }
    return [
      { key: "orders", label: t("Commandes", "Orders"), value: 0, kind: "count" },
      { key: "deliveries", label: t("Livraisons en cours", "Active deliveries"), value: 0, kind: "count" },
      { key: "payments", label: t("Paiements confirmés", "Confirmed payments"), value: 0, kind: "count" },
      { key: "last_event", label: t("Dernier événement", "Last event"), value: t("En attente", "Waiting"), kind: "text" },
    ];
  }, [activeTab, data?.summary_kpis, t]);

  const selectedLocalTime = selected?.timezone ? formatZonedDateTime(clock, selected.timezone, locale) : null;
  const selectedDaylight = selected ? isDaylightAt(clock, selected.latitude, selected.longitude) : null;

  const focusNotification = (notif: GlobalActivityNotification) => {
    if (notif.latitude === null || notif.longitude === null) return;
    setPreviousFocus((cur) => cur ?? selected);
    const target: CompanySiteMarker = {
      id: `evt-${notif.id}`,
      name: notif.city || notif.event_type,
      city: notif.city,
      country: notif.country || t("Localisation non déterminée", "Undetermined location"),
      region: notif.region ?? null,
      timezone: notif.timezone ?? null,
      latitude: notif.latitude,
      longitude: notif.longitude,
      layer: notif.wave_kind === "delivery" ? "deliveries" : "orders",
      wave_kind: notif.wave_kind,
      amount: notif.amount !== null ? formatOperationalAmount(notif.amount, notif.currency, locale) : null,
    };
    setSelected(target);
    issueFocus(notif.latitude, notif.longitude, 0.84);
    setPulses((prev) =>
      [
        {
          id: notif.id,
          latitude: notif.latitude!,
          longitude: notif.longitude!,
          kind: notif.wave_kind,
          label: notif.city || notif.event_type,
          createdAt: Date.now(),
        },
        ...prev.filter((p) => p.id !== notif.id),
      ].slice(0, 16),
    );
  };

  const handleMarkerSelect = (marker: EarthMarker) => {
    const full = markers.find((m) => m.id === marker.id) ?? (marker as CompanySiteMarker);
    setPreviousFocus((cur) => (cur && cur.id !== full.id ? cur : selected && selected.id !== full.id ? selected : null));
    setSelected(full);
    setUrbanMode(true);
    issueFocus(full.latitude, full.longitude, 0.82);
  };

  const handleLocationSaved = (saved: CompanyLocationState) => {
    if (saved.latitude !== null && saved.longitude !== null) {
      const marker: CompanySiteMarker = {
        id: "company-hq",
        name: saved.company_name,
        city: saved.city,
        country: saved.country,
        region: saved.province_state,
        timezone: saved.timezone,
        latitude: saved.latitude,
        longitude: saved.longitude,
        layer: "sites",
      };
      setSelected(marker);
      issueFocus(saved.latitude, saved.longitude, 0.82);
    }
    void load({ nextPage: 1 });
  };

  const exportCsv = async () => {
    const query = new URLSearchParams({ mode: activeTab });
    if (activeTab === "history" && selectedDatasetId) query.set("dataset_id", selectedDatasetId);
    if (activeTab === "live" && selectedConnectorId) query.set("connector_id", selectedConnectorId);
    const response = await apiFetch(`/api/v1/global-intelligence/export?${query.toString()}`, { cache: "no-store" });
    if (!response.ok) return;
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "avenqo-global-data.csv";
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="space-y-4" data-testid="global-intelligence-page">
      {/* Header matching Maquettes A & B */}
      <div className="flex flex-col gap-3 rounded-3xl border border-cyan-400/20 bg-gradient-to-r from-[#041226] via-[#072149] to-[#051226] px-5 py-4 text-white shadow-xl shadow-blue-950/30 lg:flex-row lg:items-center lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex size-9 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-300 ring-1 ring-cyan-400/30">
              <Globe2 size={20} />
            </span>
            <h1 className="text-xl font-extrabold tracking-tight sm:text-2xl">
              {t("Données globales", "Global Data")}
            </h1>
            {data?.selected_dataset?.period_start && data?.selected_dataset?.period_end && activeTab === "history" && (
              <span className="rounded-full border border-cyan-300/25 bg-white/10 px-3 py-0.5 text-[11px] font-semibold text-cyan-100">
                {new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(data.selected_dataset.period_start))}
                {" — "}
                {new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(data.selected_dataset.period_end))}
              </span>
            )}
          </div>
          <p className="mt-1 text-xs text-blue-100/75">
            {activeTab === "history"
              ? t(
                  "Analyse exclusive de la source importée sélectionnée. Aucune donnée n'est mélangée ni inventée.",
                  "Exclusive analysis of the selected imported source. No data is mixed or invented.",
                )
              : t(
                  "Suivi opérationnel mondial de vos connecteurs autorisés. Aucun import historique n'est présenté comme Live.",
                  "Global operational monitoring of your authorized connectors. Historical imports are never shown as Live.",
                )}
          </p>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setLocationModalOpen(true)}
            data-testid="open-company-location-btn"
            className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-cyan-300/30 bg-cyan-500/15 px-3 py-1.5 text-xs font-semibold text-cyan-100 hover:bg-cyan-500/25"
          >
            <MapPin size={14} />
            {t("Localisation entreprise", "Company location")}
          </button>
          <button
            type="button"
            onClick={() => void exportCsv()}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-white/15 bg-white/10 px-3 py-1.5 text-xs font-semibold hover:bg-white/15"
          >
            <Download size={14} />
            {t("Exporter", "Export")}
          </button>
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-white/15 bg-white/10 px-3 py-1.5 text-xs font-semibold hover:bg-white/15 disabled:opacity-50"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            {t("Actualiser", "Refresh")}
          </button>
        </div>
      </div>

      {/* EXACTLY TWO TABS: Données historiques | Données en temps réel */}
      <div className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-3 dark:border-cyan-400/15 dark:bg-[#07152a]">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-2xl border border-slate-200 bg-slate-100 p-1 dark:border-cyan-400/20 dark:bg-[#040d1b]" role="group" aria-label={t("Mode des données globales", "Global data mode")}>
            <button
              type="button"
              data-testid="global-tab-history"
              aria-pressed={activeTab === "history"}
              onClick={() => {
                setActiveTab("history");
                setUrbanMode(false);
                setPage(1);
                setPeriod("all");
              }}
              className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition ${
                activeTab === "history"
                  ? "bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
              }`}
            >
              <History size={14} />
              {t("Données historiques", "Historical data")}
            </button>
            <button
              type="button"
              data-testid="global-tab-live"
              aria-pressed={activeTab === "live"}
              onClick={() => {
                setActiveTab("live");
                setUrbanMode(false);
                setPage(1);
                setPeriod("today");
              }}
              className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition ${
                activeTab === "live"
                  ? "bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
              }`}
            >
              <Radio size={14} />
              {t("Données en temps réel", "Real-time data")}
            </button>
          </div>

          {/* Single-source selector matching Maquette A (dataset) or Maquette B (connector) */}
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {activeTab === "history" ? (
              <label className="flex items-center gap-2">
                <span className="font-semibold text-slate-500 dark:text-slate-300">{t("Source", "Source")}</span>
                <select
                  aria-label={t("Dataset importé", "Imported dataset")}
                  value={selectedDatasetId}
                  onChange={(e) => {
                    const nextId = e.target.value;
                    setSelectedDatasetId(nextId);
                    setUrbanMode(false);
                    setPage(1);
                  }}
                  className="min-h-9 min-w-[200px] rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 font-semibold text-slate-900 dark:border-cyan-400/25 dark:bg-[#0c1d38] dark:text-white"
                >
                  {(data?.available_datasets ?? []).length === 0 ? (
                    <option value="">{t("Aucun dataset importé", "No imported dataset")}</option>
                  ) : (
                    (data?.available_datasets ?? []).map((ds) => (
                      <option key={ds.id} value={ds.id}>
                        {ds.name} ({new Intl.NumberFormat(locale).format(ds.rows_count)})
                      </option>
                    ))
                  )}
                </select>
              </label>
            ) : (
              <label className="flex items-center gap-2">
                <span className="font-semibold text-slate-500 dark:text-slate-300">{t("Connecteur", "Connector")}</span>
                <select
                  aria-label={t("Connecteur autorisé", "Authorized connector")}
                  value={selectedConnectorId}
                  onChange={(e) => {
                    setSelectedConnectorId(e.target.value);
                    setUrbanMode(false);
                    setPage(1);
                  }}
                  className="min-h-9 min-w-[220px] rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 font-semibold text-slate-900 dark:border-cyan-400/25 dark:bg-[#0c1d38] dark:text-white"
                >
                  <option value="all">{t("Tous les connecteurs autorisés", "All authorized connectors")}</option>
                  {(data?.available_connectors ?? []).map((conn) => (
                    <option key={conn.id} value={conn.id}>
                      {conn.display_name} ({conn.provider})
                    </option>
                  ))}
                </select>
              </label>
            )}

            <label className="flex items-center gap-2">
              <span className="font-semibold text-slate-500 dark:text-slate-300">{t("Période", "Period")}</span>
              <select
                aria-label={t("Période", "Period")}
                value={period}
                onChange={(e) => {
                  setPeriod(e.target.value as PeriodKey);
                  setPage(1);
                }}
                className="min-h-9 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 font-semibold text-slate-900 dark:border-cyan-400/25 dark:bg-[#0c1d38] dark:text-white"
              >
                {activeTab === "history" && <option value="all">{t("Toute la période", "All time")}</option>}
                <option value="today">{t("Aujourd'hui", "Today")}</option>
                <option value="24h">{t("24 dernières heures", "Last 24 hours")}</option>
                <option value="7d">{t("7 derniers jours", "Last 7 days")}</option>
                <option value="30d">{t("30 derniers jours", "Last 30 days")}</option>
              </select>
            </label>
          </div>
        </div>

        {/* Honest non-live banner in Real-time tab matching Maquette B */}
        {activeTab === "live" && !isLiveConnected && (
          <div
            role="status"
            data-testid="live-honest-banner"
            className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-cyan-400/25 bg-cyan-500/10 px-3.5 py-2 text-xs text-cyan-900 dark:text-cyan-100"
          >
            <span className="font-semibold">
              {t(
                "Aucun flux temps réel connecté — aucune opération simulée n'est affichée.",
                "No real-time stream connected — no simulated operation is displayed.",
              )}
            </span>
            <Link
              href="/connections"
              className="rounded-lg border border-cyan-400/40 bg-cyan-500/15 px-2.5 py-1 text-[11px] font-bold hover:bg-cyan-500/25"
            >
              {t("Configurer un connecteur", "Configure a connector")}
            </Link>
          </div>
        )}
      </div>

      {error && (
        <p role="alert" className="rounded-xl border border-rose-400/35 bg-rose-500/10 px-3.5 py-2 text-xs text-rose-700 dark:text-rose-200">
          {error}
        </p>
      )}

      {/* Return banner when jumped via notification */}
      {previousFocus && !urbanMode && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-cyan-400/35 bg-cyan-500/10 px-3.5 py-2 text-xs text-cyan-950 dark:text-cyan-100">
          <span>
            {t("Localisation active :", "Active location:")} <strong>{selected?.city || selected?.name}</strong>
          </span>
          <button
            type="button"
            onClick={() => {
              setSelected(previousFocus);
              setPreviousFocus(null);
              issueFocus(previousFocus.latitude, previousFocus.longitude, 1);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-3 py-1 font-bold text-white"
          >
            <ArrowLeft size={13} />
            {t(`Retour à ${previousFocus.city || previousFocus.name}`, `Back to ${previousFocus.city || previousFocus.name}`)}
          </button>
        </div>
      )}

      {/* Maquette 1 & 2: Explorer Breadcrumb, Arc Legend & Floating Sparkline KPIs (real data only) */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-cyan-400/15 bg-[#040d1b]/90 px-4 py-2.5 text-slate-100">
        <GeoExplorerBreadcrumb
          country={selected?.country ?? null}
          region={selected?.region ?? null}
          city={selected?.city ?? null}
          worldLabel={t("Monde", "World")}
          onSelectLevel={(level) => {
            if (level === "world") {
              setUrbanMode(false);
              setSelected(null);
            }
          }}
        />
        <GeoArcLegend isFr={locale.startsWith("fr")} />
      </div>

      <GlobalTransactionsKpiStrip
        transactionsCount={Number(data?.operations?.total ?? data?.operations?.items?.length ?? 0)}
        revenueLabel={
          summaryKpis.find((k) => k.kind === "currency")
            ? formatKpiValue(summaryKpis.find((k) => k.kind === "currency")!, locale)
            : "—"
        }
        activeCountries={new Set(markers.map((m) => m.country).filter(Boolean)).size}
        currencyNote={summaryKpis.find((k) => k.kind === "currency")?.currency ?? t("Devises séparées", "Separate currencies")}
        isFr={locale.startsWith("fr")}
      />

      {/* 4 Cosmic Premium KPI Cards matching Maquettes A & B */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {summaryKpis.slice(0, 4).map((kpi) => (
          <div
            key={kpi.key}
            className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-cyan-400/20 dark:bg-gradient-to-br dark:from-[#081b36] dark:to-[#061326]"
          >
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-500 dark:text-slate-300">
              {kpiIcon(kpi.key)}
              <span>{kpi.label}</span>
            </div>
            <p className="mt-2 text-base font-extrabold leading-tight tabular-nums text-slate-900 dark:text-white sm:text-lg xl:text-xl">
              {formatKpiValue(kpi, locale)}
            </p>
          </div>
        ))}
      </div>

      {/* Main 2-column Stage: Single Interactive Globe / Urban Satellite Zoom + Right Panel */}
      <div ref={stageRef} className="grid gap-4 xl:grid-cols-[minmax(0,1.9fr)_minmax(310px,0.85fr)]">
        {urbanMode && selected ? (
          <UrbanSatelliteView
            locale={locale}
            center={{ latitude: selected.latitude, longitude: selected.longitude }}
            city={selected.city}
            region={selected.region}
            country={selected.country}
            markers={markers}
            arcs={data?.arcs ?? []}
            selectedMarkerId={selected.id}
            onSelectMarker={handleMarkerSelect}
            onBackToWorld={() => setUrbanMode(false)}
          />
        ) : (
          <EarthGlobe
            markers={markers}
            arcs={data?.arcs ?? []}
            pulses={activeTab === "live" ? pulses : []}
            focusTarget={focusRequest}
            showLegend
            ariaLabel={t("Planète interactive 3D AVENQO", "AVENQO 3D interactive planet")}
            emptyMessage={
              activeTab === "history"
                ? t(
                    "Aucune coordonnée vérifiée dans cette source. Configurez votre localisation ou importez un fichier géolocalisé.",
                    "No verified coordinates in this source. Set your company location or import a geolocated file.",
                  )
                : t(
                    "Aucun événement temps réel géolocalisé reçu pour le moment.",
                    "No geolocated real-time event received yet.",
                  )
            }
            fallbackMessage={t(
              "Le rendu 3D n'est pas disponible sur cet appareil.",
              "3D rendering is unavailable on this device.",
            )}
            onSelect={handleMarkerSelect}
          />
        )}

        {/* Right Inspector Panel matching Maquettes A, B, and C */}
        <aside
          aria-live="polite"
          className="flex flex-col gap-4 rounded-3xl border border-slate-200 bg-white p-5 dark:border-cyan-400/20 dark:bg-[#07152a]"
        >
          {activeTab === "live" && !urbanMode ? (
            <>
              <div className="flex items-center justify-between border-b border-slate-200 pb-3 dark:border-white/10">
                <h2 className="flex items-center gap-2 text-sm font-extrabold text-slate-900 dark:text-white">
                  <Bell size={15} className="text-cyan-400" />
                  {t("Activité mondiale", "Global activity")}
                </h2>
                <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                  {streamConnected ? t("Flux SSE actif", "SSE stream ready") : t("Hors ligne", "Offline")}
                </span>
              </div>

              {notifications.length === 0 ? (
                <div className="flex flex-1 flex-col items-center justify-center rounded-2xl border border-dashed border-slate-200 p-6 text-center dark:border-white/10">
                  <Radio size={26} className="text-cyan-400/70" />
                  <p className="mt-3 text-xs font-semibold text-slate-700 dark:text-slate-200">
                    {t("En attente d'opérations réelles", "Waiting for real operations")}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
                    {t(
                      "Dès qu'un connecteur transmet un événement géolocalisé, il apparaît ici avec une onde sur la planète.",
                      "As soon as a connector sends a geolocated event, it appears here with a wave on the globe.",
                    )}
                  </p>
                </div>
              ) : (
                <ul className="max-h-64 space-y-2 overflow-y-auto">
                  {notifications.slice(0, 8).map((n) => (
                    <li key={n.id}>
                      <button
                        type="button"
                        onClick={() => focusNotification(n)}
                        className={`w-full rounded-xl border p-2.5 text-start text-xs transition hover:brightness-110 ${WAVE_BADGE[n.wave_kind]}`}
                      >
                        <div className="flex items-center justify-between gap-2 font-bold">
                          <span>
                            {n.city || t("Sans ville", "No city")} — {n.event_type}
                          </span>
                          {n.amount !== null && (
                            <span className="font-mono">
                              {formatOperationalAmount(n.amount, n.currency, locale)}
                            </span>
                          )}
                        </div>
                        <p className="mt-0.5 text-[11px] opacity-80">
                          {[n.country, n.timezone].filter(Boolean).join(" · ")} · {n.provenance}
                        </p>
                      </button>
                    </li>
                  ))}
                </ul>
              )}

              {selected && (
                <div className="rounded-2xl border border-cyan-400/25 bg-cyan-500/5 p-3.5 text-xs dark:bg-slate-950/50">
                  <p className="font-bold text-slate-900 dark:text-white">
                    {selected.city || selected.name} — {selected.country}
                  </p>
                  <p className="mt-1 font-mono text-[11px] text-slate-500 dark:text-cyan-200/80">
                    {selected.timezone || t("Fuseau non déterminé", "Timezone undetermined")}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => setUrbanMode(true)}
                      className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-3 py-2 font-bold text-white"
                    >
                      <MapPin size={13} />
                      {t("Voir sur la carte", "View on map")}
                    </button>
                    <Link
                      href={(() => {
                        const qs = new URLSearchParams({
                          tab: "sales",
                          mode: "live",
                        });
                        const ref = selectedOp?.reference || "";
                        const src = data?.selected_dataset?.id || selected.source_dataset || "";
                        if (ref) qs.set("order", ref);
                        if (src) qs.set("source", src);
                        if (selected.city) qs.set("city", selected.city);
                        return `/accounting?${qs.toString()}`;
                      })()}
                      className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-cyan-400/35 px-3 py-2 font-semibold text-cyan-800 hover:bg-cyan-500/10 dark:text-cyan-100"
                    >
                      <Receipt size={13} />
                      {t("Ventes et reçus", "Sales & Receipts")}
                    </Link>
                  </div>
                </div>
              )}
            </>
          ) : selected ? (
            <div className="flex flex-1 flex-col gap-3.5">
              <div className="flex items-start gap-3 border-b border-slate-200 pb-3 dark:border-white/10">
                <div className="rounded-xl bg-cyan-500/15 p-2 text-cyan-500">
                  <MapPin size={20} />
                </div>
                <div className="min-w-0">
                  <h2 className="truncate text-base font-extrabold text-slate-900 dark:text-white">
                    {[selected.city || selected.name, selected.country].filter(Boolean).join(" · ")}
                  </h2>
                  <p className="font-mono text-xs text-slate-500 dark:text-cyan-200/80">
                    {selected.timezone || t("Fuseau non déterminé", "Timezone undetermined")}
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-xl bg-slate-50 p-3 dark:bg-slate-950/50">
                  <p className="flex items-center gap-1 text-[11px] text-slate-500 dark:text-slate-400">
                    <Clock size={12} />
                    {t("Heure locale", "Local time")}
                  </p>
                  <p className="mt-1 font-bold text-slate-900 dark:text-white">
                    {selectedLocalTime ?? "—"}
                  </p>
                </div>
                <div className="rounded-xl bg-slate-50 p-3 dark:bg-slate-950/50">
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    {urbanMode ? t("Saison", "Season") : t("Jour / nuit", "Day / night")}
                  </p>
                  <p className="mt-1 inline-flex items-center gap-1 font-bold text-slate-900 dark:text-white">
                    {urbanMode ? (
                      seasonLabel(clock, selected.latitude, t)
                    ) : selectedDaylight ? (
                      <>
                        <Sun size={13} className="text-amber-400" />
                        {t("Jour", "Daytime")}
                      </>
                    ) : (
                      <>
                        <Moon size={13} className="text-indigo-400" />
                        {t("Nuit", "Night-time")}
                      </>
                    )}
                  </p>
                </div>
              </div>

              <Detail
                label={
                  data?.selected_dataset?.dataset_kind === "delivery"
                    ? t("Livraisons (historique)", "Deliveries (historical)")
                    : t("Opérations enregistrées", "Stored operations")
                }
                value={new Intl.NumberFormat(locale).format(selected.operations_count ?? selected.marker_count ?? 1)}
              />
              {selected.revenue_total != null && (
                <Detail
                  label={t("Chiffre d'affaires", "Revenue")}
                  value={formatOperationalAmount(selected.revenue_total, selected.currency, locale)}
                />
              )}
              {selected.source_dataset && (
                <Detail label={t("Source sélectionnée", "Selected source")} value={selected.source_dataset} />
              )}

              {/* Maquette C timeline section when in urban zoom */}
              {urbanMode && (
                <div className="rounded-2xl border border-cyan-400/20 bg-slate-50 p-3 dark:bg-slate-950/50">
                  <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-cyan-700 dark:text-cyan-300">
                    {t("Chronologie de l'opération", "Operation timeline")}
                  </p>
                  {selectedOp ? (
                    <ol className="space-y-1.5 text-xs">
                      <li className="flex items-center gap-2">
                        <span className="size-2 rounded-full bg-emerald-400" />
                        <span>{selectedOp.operation_type} — {selectedOp.reference}</span>
                      </li>
                      <li className="flex items-center gap-2">
                        <span className="size-2 rounded-full bg-cyan-400" />
                        <span>
                          {selectedOp.occurred_at
                            ? formatOperationDate(selectedOp.occurred_at, selectedOp.timezone, locale)
                            : t("Date non précisée", "Date unspecified")}
                        </span>
                      </li>
                      <li className="flex items-center gap-2">
                        <span className="size-2 rounded-full bg-purple-400" />
                        <span>{selectedOp.status}</span>
                      </li>
                      <li className="flex items-center gap-2 text-[10px] text-slate-500 dark:text-slate-400">
                        <span className="size-2 rounded-full bg-cyan-400/70" />
                        <span>
                          {t("Localisation : ", "Location type: ")}
                          {selected.source_dataset || activeTab === "history"
                            ? t("Adresse d'expédition (source importée)", "Shipping address (imported source)")
                            : t("Lieu de vente / établissement autorisé", "Point of sale / authorized site")}
                        </span>
                      </li>
                    </ol>
                  ) : (
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      {t(
                        "Sélectionnez une ligne dans le tableau ci-dessous pour afficher sa chronologie détaillée.",
                        "Select a row in the table below to display its detailed timeline.",
                      )}
                    </p>
                  )}
                </div>
              )}

              <div className="mt-auto space-y-2 pt-2">
                {urbanMode ? (
                  <>
                    <Link
                      href={(() => {
                        const qs = new URLSearchParams({
                          tab: "sales",
                          mode: activeTab === "history" ? "history" : "live",
                        });
                        const ref = selectedOp?.reference || "";
                        const src = data?.selected_dataset?.id || selected.source_dataset || "";
                        if (ref) qs.set("order", ref);
                        if (src) qs.set("source", src);
                        if (selected.city) qs.set("city", selected.city);
                        return `/accounting?${qs.toString()}`;
                      })()}
                      className="flex min-h-10 w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white"
                    >
                      <Receipt size={14} />
                      {t("Voir la facture", "View invoice")}
                    </Link>
                    <Link
                      href={(() => {
                        const qs = new URLSearchParams({
                          mode: activeTab === "history" ? "historical" : "realtime",
                        });
                        if (selectedOp?.reference) qs.set("order", selectedOp.reference);
                        const src = data?.selected_dataset?.id || selected.source_dataset || "";
                        if (src) qs.set("source", src);
                        return `/accounting?${qs.toString()}`;
                      })()}
                      className="flex min-h-10 w-full items-center justify-center gap-2 rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100 dark:border-white/15 dark:text-slate-200 dark:hover:bg-white/10"
                    >
                      <FileText size={14} />
                      {t("Voir le reçu si disponible", "View receipt if available")}
                    </Link>
                  </>
                ) : (
                  <button
                    type="button"
                    onClick={() => tableRef.current?.scrollIntoView({ behavior: "smooth" })}
                    className="flex min-h-10 w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white shadow-sm hover:opacity-95"
                  >
                    <List size={14} />
                    {t("Consulter les opérations", "View operations")}
                    <ArrowRight size={14} />
                  </button>
                )}
                {onOpenMode && (
                  <button
                    type="button"
                    onClick={() => onOpenMode(activeTab === "history" ? "history" : "live")}
                    className="flex min-h-9 w-full items-center justify-center gap-1.5 rounded-xl border border-cyan-400/25 px-3 py-1.5 text-[11px] font-semibold text-cyan-800 hover:bg-cyan-500/10 dark:text-cyan-200"
                  >
                    {t("Ouvrir l'espace dédié", "Open dedicated view")}
                  </button>
                )}
              </div>
            </div>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center py-10 text-center">
              <Globe2 size={32} className="text-cyan-400" />
              <h2 className="mt-3 text-sm font-bold text-slate-900 dark:text-white">
                {t("Aucune localisation confirmée", "No confirmed location")}
              </h2>
              <p className="mt-1.5 text-xs text-slate-500 dark:text-slate-400">
                {t(
                  "Configurez l'adresse de votre entreprise pour l'afficher sur la planète interactive.",
                  "Configure your company address to display it on the interactive planet.",
                )}
              </p>
              <button
                type="button"
                onClick={() => setLocationModalOpen(true)}
                className="mt-4 inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white shadow-sm"
              >
                <MapPin size={14} />
                {t("Configurer la localisation", "Configure location")}
              </button>
            </div>
          )}
        </aside>
      </div>

      {/* Bottom Operations Table matching Maquette A (Livraisons / Transactions) & Maquette B (Flux des opérations) */}
      <div
        ref={tableRef}
        className="overflow-hidden rounded-3xl border border-slate-200 bg-white dark:border-cyan-400/20 dark:bg-[#07152a]"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3.5 dark:border-white/10">
          <h2 className="flex items-center gap-2 text-sm font-extrabold text-slate-900 dark:text-white">
            {activeTab === "history" ? <Package size={16} className="text-cyan-400" /> : <List size={16} className="text-cyan-400" />}
            {activeTab === "history"
              ? data?.selected_dataset?.dataset_kind === "delivery"
                ? t("Livraisons (extrait)", "Deliveries (excerpt)")
                : t("Transactions (extrait)", "Transactions (excerpt)")
              : t("Flux des opérations", "Operations feed")}
          </h2>
          <span className="font-mono text-xs font-semibold text-slate-500 dark:text-cyan-200/80">
            {new Intl.NumberFormat(locale).format(totalOps)} {t("lignes", "rows")}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:border-white/10 dark:bg-[#040e1d] dark:text-slate-300">
              <tr>
                <th className="px-4 py-2.5">{t("Référence", "Reference")}</th>
                <th className="px-4 py-2.5">{t("Date", "Date")}</th>
                <th className="px-4 py-2.5">{t("Ville", "City")}</th>
                <th className="px-4 py-2.5">{t("Pays", "Country")}</th>
                <th className="px-4 py-2.5">{t("Fuseau horaire", "Timezone")}</th>
                {activeTab === "live" && <th className="px-4 py-2.5">{t("Type", "Type")}</th>}
                <th className="px-4 py-2.5">{t("Statut", "Status")}</th>
                <th className="px-4 py-2.5 text-right">{t("Facture", "Invoice")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-white/5">
              {operations.length === 0 ? (
                <tr>
                  <td colSpan={activeTab === "live" ? 8 : 7} className="px-4 py-8 text-center text-slate-500 dark:text-slate-400">
                    {activeTab === "history"
                      ? t("Aucune opération disponible pour cette source.", "No operations available for this source.")
                      : t("Aucune opération temps réel reçue pour la période sélectionnée.", "No real-time operation received for the selected period.")}
                  </td>
                </tr>
              ) : (
                operations.map((op) => (
                  <tr
                    key={op.id}
                    onClick={() => {
                      setSelectedOp(op);
                      if (op.latitude !== null && op.longitude !== null) {
                        setSelected({
                          id: op.id,
                          name: op.city || op.reference,
                          city: op.city,
                          country: op.country,
                          region: op.region,
                          timezone: op.timezone,
                          latitude: op.latitude,
                          longitude: op.longitude,
                        });
                        setUrbanMode(true);
                        stageRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
                      }
                    }}
                    className="cursor-pointer transition hover:bg-cyan-50/60 dark:hover:bg-cyan-500/10"
                  >
                    <td className="px-4 py-2.5 font-mono font-semibold text-slate-900 dark:text-white">
                      {op.reference}
                    </td>
                    <td className="px-4 py-2.5 text-slate-600 dark:text-slate-300">
                      {op.occurred_at
                        ? formatOperationDate(op.occurred_at, op.timezone, locale)
                        : "—"}
                    </td>
                    <td className="px-4 py-2.5 text-slate-700 dark:text-slate-200">{op.city || "—"}</td>
                    <td className="px-4 py-2.5 text-slate-700 dark:text-slate-200">{op.country}</td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500 dark:text-cyan-200/80">
                      {op.timezone || "—"}
                    </td>
                    {activeTab === "live" && (
                      <td className="px-4 py-2.5 text-slate-600 dark:text-slate-300">{op.operation_type}</td>
                    )}
                    <td className="px-4 py-2.5">
                      <span className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-bold ${statusChipClass(op.status)}`}>
                        {op.status}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <Link
                        href={`/accounting?${new URLSearchParams({
                          tab: "sales",
                          order: op.reference,
                          mode: activeTab === "history" ? "history" : "live",
                          ...(data?.selected_dataset?.id ? { source: data.selected_dataset.id } : {}),
                        }).toString()}`}
                        onClick={(e) => e.stopPropagation()}
                        className="inline-flex items-center gap-1 rounded-lg border border-cyan-400/35 px-2 py-1 text-[10px] font-bold text-cyan-700 hover:bg-cyan-500/15 dark:text-cyan-200"
                      >
                        <Receipt size={11} />
                        {t("Voir", "View")}
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Server pagination */}
        {totalPages > 1 && (
          <div className="flex items-center justify-between border-t border-slate-200 px-5 py-3 text-xs dark:border-white/10">
            <span className="text-slate-500 dark:text-slate-400 font-mono">
              {page} / {totalPages}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1 || loading}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1 font-semibold hover:bg-slate-100 disabled:opacity-40 dark:border-white/15 dark:hover:bg-white/10"
              >
                <ChevronLeft size={14} />
                {t("Précédent", "Previous")}
              </button>
              <button
                type="button"
                disabled={page >= totalPages || loading}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1 font-semibold hover:bg-slate-100 disabled:opacity-40 dark:border-white/15 dark:hover:bg-white/10"
              >
                {t("Suivant", "Next")}
                <ChevronRight size={14} />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* P0 In-Place Company Geolocation Modal */}
      <CompanyLocationModal
        open={locationModalOpen}
        locale={locale}
        onClose={() => setLocationModalOpen(false)}
        onSaved={handleLocationSaved}
      />
    </section>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div className="border-b border-slate-200 pb-2.5 last:border-0 dark:border-white/10">
      <p className="text-[11px] text-slate-500 dark:text-slate-400">{label}</p>
      <p className="mt-0.5 text-sm font-bold text-slate-900 dark:text-white">{value}</p>
    </div>
  );
}
