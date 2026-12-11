"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Building2, Globe2, RefreshCw } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { dataModeLabel, globalV3Text } from "@/lib/i18n/global-v3-copy";
import { EarthGlobe, type EarthMarker } from "./earth-globe";
import { formatZonedDateTime } from "./solar-position";

interface CompanySiteMarker extends EarthMarker {
  city: string | null;
  country: string;
  timezone: string;
}

interface MarkerResponse {
  scope: "tenant_company_sites";
  generated_at: string;
  workspace: {
    industry: string | null;
    timezone: string;
    city: string | null;
    country: string;
  };
  markers: CompanySiteMarker[];
}

export function BusinessGlobalIntelligence() {
  const { locale } = useLocale();
  const t = useCallback(
    (french: string, english: string) => globalV3Text(locale, french, english),
    [locale],
  );
  const [data, setData] = useState<MarkerResponse | null>(null);
  const [selected, setSelected] = useState<CompanySiteMarker | null>(null);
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
      if (payload.scope !== "tenant_company_sites") throw new Error("invalid_scope");
      setData(payload);
      setSelected((current) => payload.markers.find((item) => item.id === current?.id) ?? null);
    } catch {
      setError(t(
        "La cartographie des sites enregistrés est indisponible.",
        "The stored-site map is unavailable.",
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
    const timer = window.setInterval(() => setClock(new Date()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const markers = useMemo(() => data?.markers ?? [], [data]);
  const countries = useMemo(
    () => new Set(data?.markers.flatMap((marker) => marker.country ? [marker.country] : []) ?? []).size,
    [data],
  );
  const generatedAt = data?.generated_at
    ? new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(data.generated_at))
    : "—";
  const selectedLocalTime = selected
    ? formatZonedDateTime(clock, selected.timezone, locale)
    : null;
  const selectedPlace = selected
    ? [selected.city, selected.country].filter(Boolean).join(", ")
    : "";

  return (
    <section className="space-y-5">
      <header className="flex flex-col gap-4 rounded-3xl border border-cyan-400/20 bg-gradient-to-r from-[#06152c] via-[#09295b] to-[#07152b] p-6 text-white shadow-2xl shadow-blue-950/30 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-cyan-300">
            AVENQO · {t("Espace client", "Client workspace")}
          </p>
          <h1 className="mt-2 text-3xl font-extrabold tracking-tight" title={dataModeLabel(locale, "global")}>{dataModeLabel(locale, "global")}</h1>
          <p className="mt-2 max-w-3xl text-sm text-blue-100/70">
            {t(
              "Sites de votre entreprise dont l’emplacement est déjà enregistré. Aucune coordonnée n’est inventée.",
              "Your company’s sites whose location is already stored. No coordinates are invented.",
            )}
          </p>
          <p className="mt-3 inline-flex rounded-full border border-cyan-300/20 bg-white/10 px-3 py-1 text-xs font-semibold text-cyan-100">
            {t("Secteur", "Industry")}: {data?.workspace.industry || t("non renseigné", "not provided")}
          </p>
        </div>
        <button type="button" onClick={() => void load()} disabled={loading} className="inline-flex items-center gap-2 rounded-xl border border-cyan-300/20 bg-white/10 px-4 py-2 text-sm font-semibold hover:bg-white/15 disabled:opacity-50">
          <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
          {t("Actualiser", "Refresh")}
        </button>
      </header>

      {error && <p role="alert" className="rounded-2xl border border-red-300 bg-red-50 p-4 text-sm text-red-800 dark:border-red-400/20 dark:bg-red-400/10 dark:text-red-200">{error}</p>}

      <div className="grid gap-4 sm:grid-cols-3">
        <RealMetric icon={<Building2 size={18} />} label={t("Sites enregistrés", "Stored sites")} value={data ? new Intl.NumberFormat(locale).format(markers.length) : "—"} />
        <RealMetric icon={<Globe2 size={18} />} label={t("Pays avec coordonnées", "Countries with coordinates")} value={data ? new Intl.NumberFormat(locale).format(countries) : "—"} />
        <RealMetric icon={<RefreshCw size={18} />} label={t("Dernière réconciliation", "Last reconciliation")} value={generatedAt} compact />
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.8fr)_minmax(280px,0.7fr)]">
        <EarthGlobe
          markers={markers}
          ariaLabel={t("Globe interactif des sites de votre entreprise", "Interactive globe of your company’s sites")}
          emptyMessage={t(
            "Aucune entreprise ne possède encore de coordonnées commerciales explicites. Aucun marqueur fictif n’est affiché.",
            "No company has explicit business coordinates yet. No fictional marker is displayed.",
          )}
          fallbackMessage={t(
            "Le rendu terrestre 3D n’est pas disponible sur cet appareil.",
            "3D Earth rendering is unavailable on this device.",
          )}
          onSelect={(marker) => setSelected(marker as CompanySiteMarker)}
        />
        <aside className="rounded-3xl border border-slate-200 bg-white p-5 dark:border-cyan-400/15 dark:bg-[#08172c]">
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
              <Detail label={t("Fuseau horaire", "Timezone")} value={selected.timezone} />
              <Detail
                label={t("Heure locale", "Local time")}
                value={selectedLocalTime ?? t("Fuseau horaire invalide", "Invalid timezone")}
              />
            </div>
          ) : (
            <div className="flex min-h-72 flex-col items-center justify-center text-center">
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
        </aside>
      </div>
    </section>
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
