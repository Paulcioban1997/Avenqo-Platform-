"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Bell,
  Building2,
  ChartNoAxesCombined,
  Download,
  Globe2,
  Moon,
  Pause,
  Play,
  Radio,
  Receipt,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sun,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { dataModeLabel, globalV3Text } from "@/lib/i18n/global-v3-copy";
import { EarthGlobe, type EarthArc, type EarthMarker, type EarthPulse } from "./earth-globe";
import { formatZonedDateTime, isDaylightAt } from "./solar-position";
import { TenantActivityMap } from "./tenant-activity-map";
import { dataModeHref, type DataMode } from "@/lib/intelligence-mode-context";
import { continentForStoredCountry } from "@/lib/geo/country-continent";

type MapLayer = "sites" | "clients" | "prospects" | "appointments" | "orders" | "deliveries" | "branches" | "employees" | "warehouses" | "suppliers";
type OverlayLayer = "revenue" | "sales" | "zones";
type MapMode = "global" | "live" | "history";
type DrillLevel = "world" | "country" | "city" | "establishment";
type WatchMode = "world" | "local" | "auto_follow";

interface GlobalActivityNotification {
  id: string;
  event_type: string;
  wave_kind: NonNullable<EarthPulse["kind"]>;
  city: string | null;
  country: string | null;
  region?: string | null;
  latitude: number | null;
  longitude: number | null;
  amount: number | null;
  currency: string;
  provenance: string;
  status: string;
  occurred_at: string;
  document_ref?: string | null;
}

interface CompanySiteMarker extends EarthMarker {
  city: string | null;
  country: string;
  timezone: string;
  layer?: string;
  street?: string | null;
  precision?: string | null;
  amount?: string | null;
  region?: string | null;
}

interface MarkerResponse {
  scope: "tenant_company_sites" | "tenant_authorized_geography";
  generated_at: string;
  mode?: MapMode;
  workspace: {
    industry: string | null;
    timezone: string;
    city: string | null;
    country: string;
  };
  markers: CompanySiteMarker[];
  arcs?: EarthArc[];
  unavailable_layers?: Record<string, string>;
  overlays?: {
    revenue?: CompanySiteMarker[];
    sales?: CompanySiteMarker[];
    zones?: CompanySiteMarker[];
    unavailable?: Record<string, string>;
  };
  source_state?: {
    state?: string | null;
    source_type?: string | null;
    source_id?: string | null;
    freshness?: string | null;
    last_synchronized_at?: string | null;
  };
  kpis?: {
    marker_count: number;
    site_count: number;
    client_count: number;
    prospect_count: number;
    appointment_count: number;
    countries: number;
  };
  view?: { scale: string };
}

const LAYERS: MapLayer[] = ["sites", "clients", "prospects", "appointments", "orders", "deliveries", "branches", "employees", "warehouses", "suppliers"];

const LAYER_COPY: Record<MapLayer, readonly [string, string]> = {
  sites: ["Sites", "Sites"],
  clients: ["Clients", "Clients"],
  prospects: ["Prospects", "Prospects"],
  appointments: ["Rendez-vous", "Appointments"],
  orders: ["Commandes", "Orders"],
  deliveries: ["Livraisons", "Deliveries"],
  branches: ["Succursales", "Branches"],
  employees: ["Employés", "Employees"],
  warehouses: ["Entrepôts", "Warehouses"],
  suppliers: ["Fournisseurs", "Suppliers"],
};

const OVERLAY_COPY: Record<OverlayLayer, readonly [string, string]> = {
  revenue: ["Revenus", "Revenue"],
  sales: ["Ventes", "Sales"],
  zones: ["Zones", "Zones"],
};

const WAVE_BADGE: Record<NonNullable<EarthPulse["kind"]>, string> = {
  sale: "bg-cyan-500/20 text-cyan-200 border-cyan-400/40",
  payment: "bg-emerald-500/20 text-emerald-200 border-emerald-400/40",
  delivery: "bg-purple-500/20 text-purple-200 border-purple-400/40",
  warning: "bg-amber-500/20 text-amber-200 border-amber-400/40",
  error: "bg-rose-500/20 text-rose-200 border-rose-400/40",
};

export function BusinessGlobalIntelligence({ onOpenMode }: { onOpenMode?: (mode: Exclude<DataMode, "global">) => void } = {}) {
  const { locale } = useLocale();
  const t = useCallback(
    (french: string, english: string) => globalV3Text(locale, french, english),
    [locale],
  );
  const [data, setData] = useState<MarkerResponse | null>(null);
  const [selected, setSelected] = useState<CompanySiteMarker | null>(null);
  const [previousFocus, setPreviousFocus] = useState<CompanySiteMarker | null>(null);
  const [activeNotification, setActiveNotification] = useState<GlobalActivityNotification | null>(null);
  const [notifications, setNotifications] = useState<GlobalActivityNotification[]>([]);
  const [pulses, setPulses] = useState<EarthPulse[]>([]);
  const [liveCountDelta, setLiveCountDelta] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [clock, setClock] = useState(() => new Date());
  const [mode, setMode] = useState<MapMode>("global");
  const [drillLevel, setDrillLevel] = useState<DrillLevel>("world");
  const [watchMode, setWatchMode] = useState<WatchMode>("world");
  const [animationsPaused, setAnimationsPaused] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [showFilters, setShowFilters] = useState(false);
  const [layers, setLayers] = useState<MapLayer[]>(["sites", "clients", "prospects", "appointments", "orders", "deliveries", "branches"]);
  const [heatmap, setHeatmap] = useState(false);
  const [overlays, setOverlays] = useState<OverlayLayer[]>([]);
  const [streamConnected, setStreamConnected] = useState(false);
  const [continentFocus, setContinentFocus] = useState<string | null>(null);
  const [countryFocus, setCountryFocus] = useState<string | null>(null);
  const [regionFocus, setRegionFocus] = useState<string | null>(null);
  const [cityFocus, setCityFocus] = useState<string | null>(null);
  const [establishmentFocus, setEstablishmentFocus] = useState<string | null>(null);
  const [zoomTarget, setZoomTarget] = useState<number | undefined>(undefined);
  const watchModeRef = useRef<WatchMode>(watchMode);
  const selectedRef = useRef<CompanySiteMarker | null>(selected);
  const lastSeqIdRef = useRef<number | null>(null);

  useEffect(() => { watchModeRef.current = watchMode; }, [watchMode]);
  useEffect(() => { selectedRef.current = selected; }, [selected]);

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
      latitude: lat,
      longitude: lng,
      amount: typeof raw.amount === "number" ? raw.amount : null,
      currency: typeof raw.currency === "string" ? raw.currency : "CAD",
      provenance: String(raw.provenance || "live"),
      status: String(raw.status || "received"),
      occurred_at: String(raw.occurred_at || new Date().toISOString()),
      document_ref: typeof raw.document_ref === "string" ? raw.document_ref : null,
    };
    setNotifications((prev) => [notif, ...prev.filter((n) => n.id !== notif.id)].slice(0, 25));
    setLiveCountDelta((c) => c + 1);
    if (lat !== null && lng !== null) {
      setPulses((prev) => [
        { id: notif.id, latitude: lat, longitude: lng, kind: wave_kind, label: notif.city || notif.event_type, createdAt: Date.now() },
        ...prev.filter((p) => p.id !== notif.id),
      ].slice(0, 16));
      if (watchModeRef.current === "auto_follow") {
        setPreviousFocus((cur) => cur ?? selectedRef.current);
        setActiveNotification(notif);
        setZoomTarget(0.86);
        setSelected({
          id: `evt-${notif.id}`,
          name: notif.city || notif.event_type,
          city: notif.city,
          country: notif.country || "",
          region: notif.region ?? null,
          timezone: "UTC",
          latitude: lat,
          longitude: lng,
          amount: notif.amount !== null ? `${notif.amount.toFixed(2)} ${notif.currency}` : null,
          layer: "orders",
        });
      }
    }
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const query = new URLSearchParams({ mode, layers: layers.join(","), once: "true" });
      const stream = await apiFetch(`/api/v1/global-intelligence/stream?${query.toString()}`, {
        cache: "no-store",
      });
      let payload: MarkerResponse | null = null;
      if (stream.ok && typeof stream.text === "function") {
        const body = await stream.text();
        const dataLine = body.split("\n").find((line) => line.startsWith("data: "));
        if (dataLine) {
          payload = JSON.parse(dataLine.slice(6)) as MarkerResponse;
          setStreamConnected(true);
        }
      }
      if (!payload) {
        const snapshot = await apiFetch(`/api/v1/global-intelligence/snapshot?${query.toString()}`, {
          cache: "no-store",
        });
        if (!snapshot.ok) throw new Error("global_intelligence_unavailable");
        payload = await snapshot.json() as MarkerResponse;
        setStreamConnected(false);
      }
      if (payload.scope !== "tenant_company_sites" && payload.scope !== "tenant_authorized_geography") {
        throw new Error("invalid_scope");
      }
      setData(payload);
      setSelected((current) => payload.markers.find((item) => item.id === current?.id) ?? payload.markers[0] ?? null);
    } catch {
      setStreamConnected(false);
      setError(t(
        "La cartographie des sites enregistrés est indisponible.",
        "The stored-site map is unavailable.",
      ));
    } finally {
      setLoading(false);
    }
  }, [layers, mode, t]);

  useEffect(() => {
    const initialLoad = window.setTimeout(() => void load(), 0);
    const timer = window.setInterval(() => void load(), 60 * 60 * 1000);
    return () => {
      window.clearTimeout(initialLoad);
      window.clearInterval(timer);
    };
  }, [load]);

  // Persistent real-time SSE subscription with auto-reconnect & cursor catch-up
  useEffect(() => {
    if (mode === "history") return;
    if (typeof ReadableStream === "undefined") return;
    const controller = new AbortController();
    let active = true;
    const connect = async () => {
      let delayMs = 1000;
      while (active && !controller.signal.aborted) {
        const query = new URLSearchParams({ mode, layers: layers.join(","), once: "false" });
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
  }, [handleIncomingActivity, layers, mode]);

  useEffect(() => {
    const timer = window.setInterval(() => setClock(new Date()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const liveFresh = ["LIVE", "NEAR_REALTIME", "SYNCED"].includes(data?.source_state?.freshness || "");

  useEffect(() => {
    if (mode === "live" && !liveFresh) setSelected(null);
  }, [liveFresh, mode]);

  const normalizedSearch = searchQuery.trim().toLowerCase();
  const markers = useMemo(() => {
    if (mode === "live" && !liveFresh) return [];
    const base = data?.markers ?? [];
    const extra = overlays.flatMap((layer) => data?.overlays?.[layer] ?? []);
    return [...base, ...extra].filter((marker) => {
      if (continentFocus && continentForStoredCountry(marker.country) !== continentFocus) return false;
      if (countryFocus && marker.country !== countryFocus) return false;
      if (regionFocus && marker.region !== regionFocus) return false;
      if (cityFocus && marker.city !== cityFocus) return false;
      if (establishmentFocus && marker.id !== establishmentFocus) return false;
      if (normalizedSearch) {
        const hay = `${marker.name} ${marker.city ?? ""} ${marker.region ?? ""} ${marker.country ?? ""}`.toLowerCase();
        if (!hay.includes(normalizedSearch)) return false;
      }
      return true;
    });
  }, [cityFocus, continentFocus, countryFocus, data, establishmentFocus, liveFresh, mode, normalizedSearch, overlays, regionFocus]);

  const continentsInScope = useMemo(
    () => [...new Set((data?.markers ?? []).map((marker) => continentForStoredCountry(marker.country)).filter((item): item is string => Boolean(item)))].sort(),
    [data],
  );
  const countriesInScope = useMemo(
    () => [...new Set((data?.markers ?? []).filter((marker) => !continentFocus || continentForStoredCountry(marker.country) === continentFocus).map((marker) => marker.country).filter(Boolean))].sort(),
    [continentFocus, data],
  );
  const regionsInScope = useMemo(
    () => [...new Set((data?.markers ?? []).filter((marker) => (!continentFocus || continentForStoredCountry(marker.country) === continentFocus) && (!countryFocus || marker.country === countryFocus)).map((marker) => marker.region).filter((region): region is string => Boolean(region)))].sort(),
    [continentFocus, countryFocus, data],
  );
  const citiesInScope = useMemo(
    () => [...new Set((data?.markers ?? []).filter((marker) => (!countryFocus || marker.country === countryFocus) && (!regionFocus || marker.region === regionFocus)).map((marker) => marker.city).filter((city): city is string => Boolean(city)))].sort(),
    [countryFocus, data, regionFocus],
  );
  const establishmentsInScope = useMemo(
    () => (data?.markers ?? []).filter((marker) => (!cityFocus || marker.city === cityFocus) && (!countryFocus || marker.country === countryFocus)),
    [cityFocus, countryFocus, data],
  );
  const countries = useMemo(
    () => data?.kpis?.countries ?? new Set(markers.flatMap((marker) => marker.country ? [marker.country] : [])).size,
    [data, markers],
  );
  const generatedAt = data?.generated_at
    ? new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(data.generated_at))
    : "—";
  const selectedLocalTime = selected?.timezone
    ? formatZonedDateTime(clock, selected.timezone, locale)
    : null;
  const selectedPlace = selected
    ? [selected.street, selected.city, selected.country].filter(Boolean).join(", ")
    : "";
  const selectedDaylight = selected ? isDaylightAt(clock, selected.latitude, selected.longitude) : null;
  const openMode = (next: Exclude<DataMode, "global">) => {
    if (onOpenMode) onOpenMode(next);
    else window.location.assign(dataModeHref("/dashboard", next));
  };

  const focusNotification = (notif: GlobalActivityNotification) => {
    if (notif.latitude === null || notif.longitude === null) return;
    setPreviousFocus((cur) => cur ?? selected);
    setActiveNotification(notif);
    setZoomTarget(0.84);
    setSelected({
      id: `evt-${notif.id}`,
      name: notif.city || notif.event_type,
      city: notif.city,
      country: notif.country || "",
      region: notif.region ?? null,
      timezone: "UTC",
      latitude: notif.latitude,
      longitude: notif.longitude,
      amount: notif.amount !== null ? `${notif.amount.toFixed(2)} ${notif.currency}` : null,
      layer: "orders",
    });
    setPulses((prev) => [
      { id: notif.id, latitude: notif.latitude!, longitude: notif.longitude!, kind: notif.wave_kind, label: notif.city || notif.event_type, createdAt: Date.now() },
      ...prev.filter((p) => p.id !== notif.id),
    ].slice(0, 16));
  };

  const returnToPrevious = () => {
    if (!previousFocus) return;
    setSelected(previousFocus);
    setActiveNotification(null);
    setZoomTarget(1.0);
    setPreviousFocus(null);
  };

  const exportCsv = async () => {
    const query = new URLSearchParams({ mode, layers: layers.join(",") });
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

  const toggleLayer = (layer: MapLayer) => {
    setLayers((current) => current.includes(layer) ? current.filter((item) => item !== layer) : [...current, layer]);
  };

  return (
    <section className="space-y-3">
      <div className="flex flex-col gap-2.5 rounded-2xl border border-cyan-400/20 bg-gradient-to-r from-[#06152c] via-[#09295b] to-[#07152b] px-4 py-3 text-white shadow-xl shadow-blue-950/25 lg:flex-row lg:items-center lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-extrabold tracking-tight sm:text-2xl" title={dataModeLabel(locale, "global")}>{dataModeLabel(locale, "global")}</h1>
            <p className="inline-flex rounded-full border border-cyan-300/20 bg-white/10 px-2.5 py-0.5 text-[11px] font-semibold text-cyan-100">
              {t("Secteur", "Industry")}: {data?.workspace.industry || t("non renseigné", "not provided")}
            </p>
            <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${liveFresh ? "border-emerald-400/40 bg-emerald-500/20 text-emerald-200" : "border-amber-300/30 bg-amber-500/15 text-amber-100"}`}>
              <span className={`size-1.5 rounded-full ${liveFresh ? "bg-emerald-400 animate-pulse" : "bg-amber-300"}`} />
              {liveFresh ? t("Flux temps réel vérifié", "Verified real-time stream") : t("En attente de fraîcheur Live", "Awaiting Live freshness")}
            </span>
          </div>
          <p className="mt-1 truncate text-xs text-blue-100/75">
            {t(
              "Sites de votre entreprise dont l’emplacement est déjà enregistré.",
              "Your company’s sites whose location is already stored.",
            )} {t("Aucune coordonnée n’est inventée.", "No coordinates are invented.")}
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap gap-1.5">
          <button type="button" onClick={() => setAnimationsPaused((p) => !p)} className="inline-flex min-h-9 items-center justify-center gap-1.5 rounded-xl border border-cyan-300/20 bg-white/10 px-2.5 py-1.5 text-xs font-semibold hover:bg-white/15">
            {animationsPaused ? <Play size={14} /> : <Pause size={14} />}
            {animationsPaused ? t("Reprendre", "Resume") : t("Pause", "Pause")}
          </button>
          <button type="button" onClick={() => void exportCsv()} className="inline-flex min-h-9 items-center justify-center gap-1.5 rounded-xl border border-cyan-300/20 bg-white/10 px-3 py-1.5 text-xs font-semibold hover:bg-white/15">
            <Download size={14} />
            {t("Exporter", "Export")}
          </button>
          <button type="button" onClick={() => void load()} disabled={loading} className="inline-flex min-h-9 items-center justify-center gap-1.5 rounded-xl border border-cyan-300/20 bg-white/10 px-3 py-1.5 text-xs font-semibold hover:bg-white/15 disabled:opacity-50">
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            {t("Actualiser", "Refresh")}
          </button>
        </div>
      </div>

      {/* Compact single-row controls: drill level + mode + search + watch mode + collapsible filters */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white p-2.5 dark:border-cyan-400/15 dark:bg-[#08172c]">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={t("Niveau d’exploration", "Drill level")}>
          {([
            ["world", t("Vue mondiale", "World view")],
            ["country", t("Par pays", "By country")],
            ["city", t("Par ville", "By city")],
            ["establishment", t("Par établissement", "By site")],
          ] as const).map(([lvl, label]) => (
            <button
              key={lvl}
              type="button"
              onClick={() => {
                setDrillLevel(lvl);
                if (lvl === "world") {
                  setContinentFocus(null); setCountryFocus(null); setRegionFocus(null); setCityFocus(null); setEstablishmentFocus(null);
                  setZoomTarget(1.0);
                }
              }}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                drillLevel === lvl
                  ? "bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-white shadow-sm"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-white/10 dark:text-slate-200 dark:hover:bg-white/15"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1" role="group" aria-label={t("Mode de données", "Data mode")}>
          {(["global", "live", "history"] as MapMode[]).map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setMode(item)}
              className={`rounded-full px-2.5 py-1 text-xs font-semibold transition ${mode === item ? "bg-cyan-500 text-slate-950" : "bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-white/10 dark:text-cyan-50 dark:hover:bg-white/15"}`}
            >
              {item === "global" ? dataModeLabel(locale, "global") : item === "live" ? dataModeLabel(locale, "live") : dataModeLabel(locale, "history")}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 dark:border-white/10 dark:bg-slate-950/70">
            <Search size={13} className="text-slate-400" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t("Rechercher ville, pays, site...", "Search city, country, site...")}
              aria-label={t("Rechercher une localisation autorisée", "Search authorized location")}
              className="w-36 bg-transparent text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none dark:text-white xl:w-44"
            />
          </div>

          <select
            value={watchMode}
            onChange={(e) => setWatchMode(e.target.value as WatchMode)}
            aria-label={t("Mode de surveillance", "Monitoring mode")}
            className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 text-xs font-semibold text-slate-700 dark:border-white/10 dark:bg-slate-950/70 dark:text-cyan-100"
          >
            <option value="world">{t("Surveillance : Mondiale", "Watch: World")}</option>
            <option value="local">{t("Surveillance : Suivi local", "Watch: Local focus")}</option>
            <option value="auto_follow">{t("Surveillance : Suivi auto (opt-in)", "Watch: Auto-follow (opt-in)")}</option>
          </select>

          <button
            type="button"
            aria-expanded={showFilters}
            onClick={() => setShowFilters((open) => !open)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
              showFilters
                ? "border-cyan-400/50 bg-cyan-500/20 text-cyan-800 dark:text-cyan-100"
                : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100 dark:border-white/10 dark:bg-white/10 dark:text-slate-200 dark:hover:bg-white/15"
            }`}
          >
            <SlidersHorizontal size={13} />
            {t("Filtres", "Filters")} ({layers.length + overlays.length})
          </button>
        </div>
      </div>

      {showFilters && (
        <div className="space-y-2 rounded-2xl border border-slate-200 bg-white p-3 dark:border-cyan-400/15 dark:bg-[#08172c]">
          <div className="flex flex-wrap gap-1.5">
            {LAYERS.map((layer) => (
              <button
                key={layer}
                type="button"
                onClick={() => toggleLayer(layer)}
                className={`rounded-full px-2.5 py-1 text-xs font-semibold ${layers.includes(layer) ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-600 dark:bg-white/10 dark:text-slate-200"}`}
              >
                {globalV3Text(locale, LAYER_COPY[layer][0], LAYER_COPY[layer][1])}
              </button>
            ))}
            <button type="button" onClick={() => setHeatmap((value) => !value)} className={`rounded-full px-2.5 py-1 text-xs font-semibold ${heatmap ? "bg-purple-600 text-white" : "bg-slate-100 text-slate-700 dark:bg-white/10 dark:text-slate-200"}`}>
              {heatmap ? t("Masquer la densité", "Hide density") : t("Afficher la densité", "Show density")}
            </button>
            {(Object.keys(OVERLAY_COPY) as OverlayLayer[]).map((layer) => (
              <button
                key={layer}
                type="button"
                onClick={() => setOverlays((current) => current.includes(layer) ? current.filter((item) => item !== layer) : [...current, layer])}
                className={`rounded-full px-2.5 py-1 text-xs font-semibold ${overlays.includes(layer) ? "bg-emerald-700 text-white" : "bg-slate-100 text-slate-600 dark:bg-white/10 dark:text-slate-200"}`}
              >
                {globalV3Text(locale, OVERLAY_COPY[layer][0], OVERLAY_COPY[layer][1])}
              </button>
            ))}
          </div>
          {(data?.unavailable_layers && Object.keys(data.unavailable_layers).length > 0) && (
            <p role="status" className="text-[11px] text-slate-500">
              {t("Couches sans coordonnées enregistrées :", "Layers without stored coordinates:")} {Object.keys(data.unavailable_layers).join(", ")}
            </p>
          )}
          {(data?.overlays?.unavailable && Object.keys(data.overlays.unavailable).length > 0) && (
            <p role="status" className="text-[11px] text-slate-500">
              {t("Superpositions sans coordonnées ou montants enregistrés :", "Overlays without stored coordinates or amounts:")} {Object.keys(data.overlays.unavailable).join(", ")}
            </p>
          )}
          {streamConnected && (
            <p role="status" className="text-[11px] text-emerald-600 dark:text-emerald-300">{t("Flux cartographique connecté", "Map stream connected")}</p>
          )}
        </div>
      )}

      {error && <p role="alert" className="rounded-xl border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-800 dark:border-red-400/20 dark:bg-red-400/10 dark:text-red-200">{error}</p>}
      {data?.source_state?.state && data.source_state.state !== "READY" && (
        <p role="status" className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs text-amber-900 dark:border-amber-400/20 dark:bg-amber-400/10 dark:text-amber-100">
          {data.source_state.state === "SOURCE_DISCONNECTED"
            ? t("La source sélectionnée est déconnectée. Les marqueurs restent limités aux coordonnées déjà enregistrées.", "The selected source is disconnected. Markers stay limited to coordinates already stored.")
            : data.source_state.state === "SOURCE_ERROR"
              ? t("La source sélectionnée est en erreur. Aucune position n’est inventée.", "The selected source is in error. No position is invented.")
              : data.source_state.state === "NO_SELECTION" || data.source_state.state === "NO_SOURCES"
                ? t("Aucune source active n’est sélectionnée.", "No active source is selected.")
                : t("La source sélectionnée n’est pas prête.", "The selected source is not ready.")}
        </p>
      )}
      {data?.source_state?.state === "READY" && data.source_state.freshness === "STALE" && (
        <p role="status" className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs text-amber-900 dark:border-amber-400/20 dark:bg-amber-400/10 dark:text-amber-100">
          {t(
            "La source sélectionnée est périmée. Les marqueurs restent limités aux coordonnées déjà enregistrées.",
            "The selected source is stale. Markers stay limited to coordinates already stored.",
          )}
        </p>
      )}
      {mode === "live" && !liveFresh && (
        <p role="status" className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs text-amber-900 dark:border-amber-400/20 dark:bg-amber-400/10 dark:text-amber-100">
          {t(
            "Les données en temps réel ne sont pas affichées : aucune connexion fraîche n’est prouvée.",
            "Real-time data is not shown: no fresh connection is proven.",
          )}
        </p>
      )}

      {(markers.length > 0 || continentFocus || countryFocus || regionFocus || cityFocus || establishmentFocus) && (
        <nav aria-label={t("Exploration géographique", "Geographic exploration")} className="flex flex-wrap items-center gap-1.5 text-xs">
          <button type="button" className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold dark:bg-white/10" onClick={() => { setContinentFocus(null); setCountryFocus(null); setRegionFocus(null); setCityFocus(null); setEstablishmentFocus(null); }}>
            {t("Monde", "World")}
          </button>
          {continentsInScope.map((continent) => (
            <button key={continent} type="button" className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${continentFocus === continent ? "bg-blue-700 text-white" : "bg-slate-100 dark:bg-white/10"}`} onClick={() => { setContinentFocus(continent); setCountryFocus(null); setRegionFocus(null); setCityFocus(null); setEstablishmentFocus(null); }}>
              {continent}
            </button>
          ))}
          {(continentFocus || countriesInScope.length > 0) && countriesInScope.map((country) => (
            <button key={country} type="button" className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${countryFocus === country ? "bg-blue-600 text-white" : "bg-slate-100 dark:bg-white/10"}`} onClick={() => { setCountryFocus(country); setRegionFocus(null); setCityFocus(null); setEstablishmentFocus(null); setDrillLevel("country"); }}>
              {country}
            </button>
          ))}
          {countryFocus && regionsInScope.map((region) => (
            <button key={region} type="button" className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${regionFocus === region ? "bg-indigo-600 text-white" : "bg-slate-100 dark:bg-white/10"}`} onClick={() => { setRegionFocus(region); setCityFocus(null); setEstablishmentFocus(null); }}>
              {region}
            </button>
          ))}
          {(countryFocus || regionFocus) && citiesInScope.map((city) => (
            <button key={city} type="button" className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${cityFocus === city ? "bg-cyan-600 text-white" : "bg-slate-100 dark:bg-white/10"}`} onClick={() => { setCityFocus(city); setEstablishmentFocus(null); setDrillLevel("city"); }}>
              {city}
            </button>
          ))}
          {cityFocus && establishmentsInScope.map((marker) => (
            <button key={marker.id} type="button" className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${establishmentFocus === marker.id ? "bg-emerald-700 text-white" : "bg-slate-100 dark:bg-white/10"}`} onClick={() => { setEstablishmentFocus(marker.id); setSelected(marker); setDrillLevel("establishment"); }}>
              {marker.name}
            </button>
          ))}
        </nav>
      )}

      {/* Return to previous location banner after clicking a global notification */}
      {previousFocus && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-cyan-400/35 bg-cyan-500/10 px-3 py-2 text-xs text-cyan-950 dark:text-cyan-100">
          <span>
            {t("Événement mondial affiché :", "Viewing global event:")}{" "}
            <strong>{activeNotification?.city || selected?.name}</strong>
          </span>
          <button
            type="button"
            onClick={returnToPrevious}
            className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-3 py-1 font-semibold text-white shadow-sm"
          >
            <ArrowLeft size={13} />
            {t(`Retour à ${previousFocus.city || previousFocus.name}`, `Back to ${previousFocus.city || previousFocus.name}`)}
          </button>
        </div>
      )}

      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        <RealMetric icon={<Building2 size={15} />} label={t("Sites enregistrés", "Stored sites")} value={data ? new Intl.NumberFormat(locale).format(data.kpis?.site_count ?? markers.filter((item) => !item.layer || item.layer === "sites").length) : "—"} />
        <RealMetric icon={<Globe2 size={15} />} label={t("Pays avec coordonnées", "Countries with coordinates")} value={data ? new Intl.NumberFormat(locale).format(countries) : "—"} />
        <RealMetric icon={<Bell size={15} />} label={t("Événements reçus (session)", "Events received (session)")} value={new Intl.NumberFormat(locale).format(liveCountDelta)} compact />
        <RealMetric icon={<RefreshCw size={15} />} label={t("Dernière réconciliation", "Last reconciliation")} value={generatedAt} compact wide />
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.8fr)_minmax(290px,0.75fr)]">
        <EarthGlobe
          markers={markers}
          arcs={data?.arcs ?? []}
          pulses={pulses}
          paused={animationsPaused}
          focusTarget={selected ? { latitude: selected.latitude, longitude: selected.longitude, zoom: zoomTarget } : null}
          showLegend
          ariaLabel={t("Globe interactif des sites de votre entreprise", "Interactive globe of your company’s sites")}
          emptyMessage={t(
            "Aucun site de votre entreprise n’a encore de coordonnées enregistrées. Aucun marqueur fictif n’est affiché.",
            "No company site has stored coordinates yet. No fictional marker is displayed.",
          )}
          fallbackMessage={t(
            "Le rendu terrestre 3D n’est pas disponible sur cet appareil.",
            "3D Earth rendering is unavailable on this device.",
          )}
          onSelect={(marker) => {
            setZoomTarget(undefined);
            setSelected(marker as CompanySiteMarker);
          }}
        />
        <aside aria-live="polite" className="space-y-4 rounded-3xl border border-slate-200 bg-white p-4 sm:p-5 dark:border-cyan-400/15 dark:bg-[#08172c]">
          {selected ? (
            <div className="space-y-4">
              <div className="flex items-start gap-3">
                <div className="rounded-xl bg-cyan-400/10 p-2 text-cyan-500"><Building2 size={20} /></div>
                <div>
                  <h2 className="font-bold">{selected.name}</h2>
                  <p className="text-sm text-slate-500">{selectedPlace}</p>
                </div>
              </div>
              <Detail label={t("Pays", "Country")} value={selected.country} />
              <Detail label={t("Ville", "City")} value={selected.city || t("non renseigné", "not provided")} />
              {selected.street ? <Detail label={t("Adresse", "Address")} value={selected.street} /> : null}
              {selected.amount ? <Detail label={t("Montant enregistré", "Stored amount")} value={selected.amount} /> : null}
              <Detail label={t("Fuseau horaire", "Timezone")} value={selected.timezone} />
              <Detail
                label={t("Heure locale", "Local time")}
                value={selectedLocalTime ?? t("Fuseau horaire invalide", "Invalid timezone")}
              />
              <div className="border-b border-slate-200 pb-3 dark:border-white/10">
                <p className="text-xs text-slate-500">{t("Jour / nuit", "Day / night")}</p>
                <p className="mt-1 inline-flex items-center gap-1.5 text-sm font-semibold">
                  {selectedDaylight
                    ? <Sun aria-hidden size={15} className="text-amber-500" />
                    : <Moon aria-hidden size={15} className="text-indigo-400" />}
                  {selectedDaylight ? t("Jour", "Daytime") : t("Nuit", "Night-time")}
                </p>
              </div>
              <nav aria-label={t("Données de ce site", "Data for this site")} className="space-y-2 pt-1">
                <p className="text-xs font-bold uppercase tracking-wider text-slate-500">{t("Données de ce site", "Data for this site")}</p>
                {liveFresh ? (
                  <button type="button" onClick={() => openMode("live")} className="flex min-h-11 w-full items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2.5 text-start text-sm font-bold text-white hover:bg-emerald-600 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-400">
                    <Radio aria-hidden size={16} className="shrink-0" />
                    <span>{t("Ouvrir les données en temps réel", "Open real-time data")}</span>
                  </button>
                ) : (
                  <p className="text-xs text-slate-500">{t("Les données en temps réel restent fermées sans connexion fraîche.", "Real-time data stays closed without a fresh connection.")}</p>
                )}
                <button type="button" onClick={() => openMode("history")} className="flex min-h-11 w-full items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-start text-sm font-bold text-white hover:bg-blue-500 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-400">
                  <ChartNoAxesCombined aria-hidden size={16} className="shrink-0" />
                  <span>{t("Ouvrir les données historiques", "Open historical data")}</span>
                </button>
                <Link href="/accounting#transactions-receipts" className="flex min-h-11 w-full items-center gap-2 rounded-xl border border-cyan-400/30 bg-cyan-500/10 px-4 py-2.5 text-start text-sm font-semibold text-cyan-800 hover:bg-cyan-500/20 dark:text-cyan-100">
                  <Receipt aria-hidden size={16} className="shrink-0" />
                  <span>{t("Transactions & Reçus", "Transactions & Receipts")}</span>
                </Link>
              </nav>
            </div>
          ) : (
            <div className="flex min-h-56 flex-col items-center justify-center text-center sm:min-h-72">
              <Globe2 size={34} className="text-cyan-500" />
              <h2 className="mt-4 font-bold">{t("Sélectionnez un marqueur", "Select a marker")}</h2>
              <p className="mt-2 text-sm text-slate-500">{t("Seuls les sites de votre entreprise dont l’emplacement est enregistré peuvent apparaître ici.", "Only your company’s sites with a stored location can appear here.")}</p>
              {markers.length === 0 && (
                <Link href="/settings/legal-profile" className="mt-5 rounded-xl bg-blue-600 px-4 py-3 text-sm font-bold text-white hover:bg-blue-500">
                  {t("Renseigner la ville officielle", "Enter the official city")}
                </Link>
              )}
            </div>
          )}

          {/* Global Event Notifications Center */}
          {notifications.length > 0 && (
            <div className="border-t border-slate-200 pt-4 dark:border-white/10" aria-label={t("Notifications mondiales", "Global notifications")}>
              <h3 className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-cyan-600 dark:text-cyan-300">
                <Bell size={13} />
                {t("Notifications mondiales", "Global notifications")}
              </h3>
              <ul className="max-h-56 space-y-2 overflow-y-auto">
                {notifications.slice(0, 8).map((n) => (
                  <li key={n.id} className={`rounded-xl border p-2.5 text-xs ${WAVE_BADGE[n.wave_kind]}`}>
                    <div className="flex items-center justify-between gap-2 font-semibold">
                      <span>{n.event_type}</span>
                      {n.amount !== null && <span>{n.amount.toFixed(2)} {n.currency}</span>}
                    </div>
                    <p className="mt-0.5 text-[11px] opacity-85">
                      {[n.city, n.country].filter(Boolean).join(", ") || t("Sans localisation", "No location")} · {n.provenance}
                    </p>
                    {n.latitude !== null && n.longitude !== null && (
                      <button
                        type="button"
                        onClick={() => focusNotification(n)}
                        className="mt-1.5 rounded-lg bg-slate-950/60 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-slate-950"
                      >
                        {t("Voir la transaction", "View transaction")}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </aside>
      </div>

      <TenantActivityMap
        markers={markers.map((marker) => ({
          id: marker.id,
          name: marker.name,
          latitude: marker.latitude,
          longitude: marker.longitude,
          layer: marker.layer ?? "sites",
        }))}
        selectedId={selected?.id}
        heatmap={heatmap}
        ariaLabel={t("Carte interactive des activités autorisées", "Interactive map of authorized activity")}
        emptyMessage={t(
          "Aucune coordonnée enregistrée n’est disponible. Aucun marqueur fictif n’est affiché.",
          "No stored coordinates are available. No fictional marker is displayed.",
        )}
        onSelect={(marker) => setSelected(markers.find((item) => item.id === marker.id) ?? null)}
      />
    </section>
  );
}

function RealMetric({ icon, label, value, compact = false, wide = false }: { icon: React.ReactNode; label: string; value: string; compact?: boolean; wide?: boolean }) {
  return <div className={`min-w-0 rounded-2xl border border-slate-200 bg-white px-3 py-2 dark:border-cyan-400/10 dark:bg-[#08172c] ${wide ? "col-span-2 sm:col-span-1" : ""}`}>
    <div className="flex min-w-0 items-center gap-1.5 text-[11px] font-semibold text-slate-500"><span className="shrink-0">{icon}</span><span className="min-w-0 [overflow-wrap:anywhere]">{label}</span></div>
    <p className={`mt-1 font-extrabold ${compact ? "text-xs sm:text-sm" : "text-lg sm:text-xl"}`}>{value}</p>
  </div>;
}

function Detail({ label, value }: { label: string; value: string }) {
  return <div className="border-b border-slate-200 pb-3 last:border-0 dark:border-white/10"><p className="text-xs text-slate-500">{label}</p><p className="mt-1 text-sm font-semibold">{value}</p></div>;
}
