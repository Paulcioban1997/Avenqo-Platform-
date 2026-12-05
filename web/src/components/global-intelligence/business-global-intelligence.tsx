"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Building2, Clock3, Globe2, MapPin, RefreshCw, SunMedium, Users } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { EarthGlobe, type EarthMarker } from "./earth-globe";
import {
  localTemporalContext,
  SEASON_COPY,
  solarPhaseAtLocation,
  SOLAR_PHASE_COPY,
} from "./solar-context";

interface TenantMarker extends EarthMarker {
  kind: "crm_client" | "live_event";
  client_id: string | null;
  company_name: string | null;
  status: string;
  city: string;
  country: string;
  total_revenue: number;
  event_type?: string;
  occurred_at?: string;
  location_role?: "origin" | "destination";
  provenance?: string | null;
  precision?: string | null;
}

interface MarkerResponse {
  scope: "tenant_business_only";
  generated_at: string;
  workspace: {
    industry: string | null;
    timezone: string;
    city: string | null;
    country: string;
    latitude: number | null;
    longitude: number | null;
  };
  markers: TenantMarker[];
}

function sectorMarkerColor(industry: string | null | undefined): string {
  const normalized = (industry ?? "").toLocaleLowerCase();
  if (/(health|santé|medical|pharma)/.test(normalized)) return "#34d399";
  if (/(construction|manufactur|industrial|engineering)/.test(normalized)) return "#f59e0b";
  if (/(finance|account|insurance|bank)/.test(normalized)) return "#a78bfa";
  if (/(retail|commerce|product|produit)/.test(normalized)) return "#fb7185";
  if (/(transport|logistic|automotive|travel)/.test(normalized)) return "#38bdf8";
  if (/(technology|software|digital|ai|intelligence)/.test(normalized)) return "#22d3ee";
  return "#60a5fa";
}

export function BusinessGlobalIntelligence() {
  const { locale } = useLocale();
  const t = useCallback(
    (french: string, english: string) => globalV3Text(locale, french, english),
    [locale],
  );
  const [data, setData] = useState<MarkerResponse | null>(null);
  const [selected, setSelected] = useState<TenantMarker | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [clock, setClock] = useState(() => new Date());

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await apiFetch("/api/v1/crm/global-intelligence/markers", {
        cache: "no-store",
      });
      if (!response.ok) throw new Error("global_intelligence_unavailable");
      const payload = await response.json() as MarkerResponse;
      if (payload.scope !== "tenant_business_only") throw new Error("invalid_scope");
      setData(payload);
      setSelected((current) => payload.markers.find((item) => item.id === current?.id) ?? null);
    } catch {
      setError(t(
        "La cartographie CRM autorisée est indisponible.",
        "Authorized CRM mapping is unavailable.",
      ));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    const initialLoad = window.setTimeout(() => void load(), 0);
    const timer = window.setInterval(() => void load(), 60 * 60 * 1000);
    return () => {
      window.clearTimeout(initialLoad);
      window.clearInterval(timer);
    };
  }, [load]);

  useEffect(() => {
    const timer = window.setInterval(() => setClock(new Date()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  const countries = useMemo(
    () => new Set(data?.markers.flatMap((marker) => marker.country ? [marker.country] : []) ?? []).size,
    [data],
  );
  const uniqueClients = useMemo(
    () => new Set(data?.markers.flatMap((marker) => marker.client_id ? [marker.client_id] : []) ?? []).size,
    [data],
  );
  const liveEventCount = useMemo(
    () => data?.markers.filter((marker) => marker.kind === "live_event").length ?? 0,
    [data],
  );
  const sectorColor = sectorMarkerColor(data?.workspace.industry);
  const sectorMarkers = useMemo(
    () => (data?.markers ?? []).map((marker) => ({ ...marker, color: sectorColor })),
    [data?.markers, sectorColor],
  );
  const generatedAt = data?.generated_at
    ? new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(data.generated_at))
    : "—";
  const workspaceContext = useMemo(() => {
    if (!data) return null;
    try {
      return localTemporalContext({
        now: clock,
        timeZone: data.workspace.timezone,
        latitude: data.workspace.latitude,
        longitude: data.workspace.longitude,
        locale,
      });
    } catch (contextError) {
      if (contextError instanceof RangeError) return null;
      throw contextError;
    }
  }, [clock, data, locale]);
  const selectedSolarPhase = selected
    ? solarPhaseAtLocation(clock, selected.latitude, selected.longitude)
    : null;

  return (
    <section className="space-y-5">
      <header className="flex flex-col gap-4 rounded-3xl border border-cyan-400/20 bg-gradient-to-r from-[#06152c] via-[#09295b] to-[#07152b] p-6 text-white shadow-2xl shadow-blue-950/30 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-cyan-300">
            AVENQO · {t("Espace client", "Client workspace")}
          </p>
          <h1 className="mt-2 text-3xl font-extrabold tracking-tight">Business Global Intelligence</h1>
          <p className="mt-2 max-w-3xl text-sm text-blue-100/70">
            {t(
              "Clients CRM et opérations réelles possédant des coordonnées commerciales vérifiées dans votre environnement.",
              "Real CRM clients and operations with verified business coordinates in your environment.",
            )}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <ContextPill>{t("Secteur", "Industry")}: {data?.workspace.industry || t("non renseigné", "not provided")}</ContextPill>
            {data && <ContextPill><Clock3 size={13} /> {workspaceContext?.localDateTime ?? data.workspace.timezone}</ContextPill>}
            {workspaceContext && <ContextPill>{t(...SEASON_COPY[workspaceContext.season])}</ContextPill>}
            {workspaceContext?.solarPhase && <ContextPill><SunMedium size={13} /> {t(...SOLAR_PHASE_COPY[workspaceContext.solarPhase])}</ContextPill>}
          </div>
        </div>
        <button type="button" onClick={() => void load()} disabled={loading} className="inline-flex items-center gap-2 rounded-xl border border-cyan-300/20 bg-white/10 px-4 py-2 text-sm font-semibold hover:bg-white/15 disabled:opacity-50">
          <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
          {t("Actualiser", "Refresh")}
        </button>
      </header>

      {error && <p role="alert" className="rounded-2xl border border-red-300 bg-red-50 p-4 text-sm text-red-800 dark:border-red-400/20 dark:bg-red-400/10 dark:text-red-200">{error}</p>}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <RealMetric icon={<Users size={18} />} label={t("Clients cartographiés", "Mapped clients")} value={data ? new Intl.NumberFormat(locale).format(uniqueClients) : "—"} />
        <RealMetric icon={<MapPin size={18} />} label={t("Opérations géolocalisées", "Geolocated operations")} value={data ? new Intl.NumberFormat(locale).format(liveEventCount) : "—"} />
        <RealMetric icon={<Globe2 size={18} />} label={t("Pays avec coordonnées", "Countries with coordinates")} value={data ? new Intl.NumberFormat(locale).format(countries) : "—"} />
        <RealMetric icon={<RefreshCw size={18} />} label={t("Dernière réconciliation", "Last reconciliation")} value={generatedAt} compact />
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.8fr)_minmax(280px,0.7fr)]">
        <EarthGlobe
          markers={sectorMarkers}
          ariaLabel={t("Globe interactif des données métier autorisées", "Interactive globe of authorized business data")}
          emptyMessage={t(
            "Aucun client CRM ou événement réel ne possède encore de coordonnées commerciales vérifiées. Aucun marqueur fictif n’est affiché.",
            "No real CRM client or event has verified business coordinates yet. No fictional marker is displayed.",
          )}
          fallbackMessage={t(
            "Le rendu terrestre 3D n’est pas disponible sur cet appareil.",
            "3D Earth rendering is unavailable on this device.",
          )}
          onSelect={(marker) => setSelected(marker as TenantMarker)}
          focusLatitude={data?.workspace.latitude}
          focusLongitude={data?.workspace.longitude}
        />
        <aside className="rounded-3xl border border-slate-200 bg-white p-5 dark:border-cyan-400/15 dark:bg-[#08172c]">
          {selected ? (
            <div className="space-y-4">
              <div className="flex items-start gap-3">
                <div className="rounded-xl bg-cyan-400/10 p-2 text-cyan-500"><Building2 size={20} /></div>
                <div>
                  <h2 className="font-bold">{selected.kind === "live_event" ? selected.name : selected.company_name || selected.name}</h2>
                  <p className="text-sm text-slate-500">{selected.kind === "live_event" ? selected.event_type : selected.name}</p>
                </div>
              </div>
              <Detail label={t("Localisation", "Location")} value={`${selected.city}, ${selected.country}`} />
              {selectedSolarPhase && <Detail label={t("Éclairage local", "Local illumination")} value={t(...SOLAR_PHASE_COPY[selectedSolarPhase])} />}
              <Detail label={selected.kind === "live_event" ? t("Statut", "Status") : t("Statut CRM", "CRM status")} value={selected.status} />
              {selected.kind === "crm_client" ? <>
                <Detail label={t("Revenu CRM enregistré", "Recorded CRM revenue")} value={new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(selected.total_revenue)} />
                <Link href={`/crm?client=${encodeURIComponent(selected.client_id ?? "")}`} className="flex items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-3 text-sm font-bold text-white hover:bg-blue-500">
                  <MapPin size={16} />
                  {t("Ouvrir la fiche CRM", "Open CRM profile")}
                </Link>
              </> : <>
                <Detail label={t("Rôle géographique", "Geographic role")} value={selected.location_role === "origin" ? t("Origine", "Origin") : t("Destination", "Destination")} />
                <Detail label={t("Précision", "Precision")} value={selected.precision || "—"} />
                <Detail label={t("Provenance", "Provenance")} value={selected.provenance || "—"} />
                {selected.occurred_at && <Detail label={t("Date de l’opération", "Operation date")} value={new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(selected.occurred_at))} />}
              </>}
            </div>
          ) : (
            <div className="flex min-h-72 flex-col items-center justify-center text-center">
              <Globe2 size={34} className="text-cyan-500" />
              <h2 className="mt-4 font-bold">{t("Sélectionnez un marqueur", "Select a marker")}</h2>
              <p className="mt-2 text-sm text-slate-500">{t("Seules les données métier vérifiées de votre entreprise peuvent apparaître ici.", "Only your company’s verified business data can appear here.")}</p>
              {(data?.markers.length ?? 0) === 0 && (
                <Link href="/settings/legal-profile" className="mt-5 rounded-xl bg-blue-600 px-4 py-3 text-sm font-bold text-white hover:bg-blue-500">
                  {t("Renseigner la ville officielle", "Enter the official city")}
                </Link>
              )}
            </div>
          )}
        </aside>
      </div>
    </section>
  );
}

function ContextPill({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-300/20 bg-white/10 px-3 py-1 text-xs font-semibold text-cyan-100">
      {children}
    </span>
  );
}

function RealMetric({ icon, label, value, compact = false }: { icon: React.ReactNode; label: string; value: string; compact?: boolean }) {
  return <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/10 dark:bg-[#08172c]">
    <div className="flex items-center gap-2 text-xs font-semibold text-slate-500">{icon}{label}</div>
    <p className={`mt-2 font-extrabold ${compact ? "text-sm" : "text-2xl"}`}>{value}</p>
  </div>;
}

function Detail({ label, value }: { label: string; value: string }) {
  return <div className="border-b border-slate-200 pb-3 last:border-0 dark:border-white/10"><p className="text-xs text-slate-500">{label}</p><p className="mt-1 text-sm font-semibold">{value}</p></div>;
}
