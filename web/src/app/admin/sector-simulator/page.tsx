"use client";

import { useEffect, useState } from "react";
import { RotateCcw, Sparkles, Sliders, ShieldCheck, Globe2, Building2, Users } from "lucide-react";
import { AppShell } from "@/components/shell/app-shell";
import { useLocale } from "@/lib/i18n/locale-context";

interface CountryItem {
  iso2: string;
  label: string;
  classification_system: string;
  classification_name: string;
  coverage_type: string;
  flag: string;
}

interface ActivityItem {
  system: string;
  code: string;
  title: string;
  avenqo_sector: string;
}

interface PreviewResult {
  sector_code: string;
  departments: string[];
  roles: Array<{ title: string; department: string; missions: string[]; proposed_permissions: string[] }>;
  recommended_modules: string[];
  recommended_kpis: string[];
  recommended_tasks: string[];
  recommended_connectors: Array<{ id: string; label: string; status: string; category: string }>;
  ai_justifications: string[];
  missing_capabilities: string[];
  confidence_score: number;
  ai_used: boolean;
  ai_provider: string | null;
  ai_model: string | null;
  synthetic_demo: boolean;
}

const HEADCOUNT_BRACKETS = [
  "1", "2-5", "6-10", "11-20", "21-50", "51-100", "101-250", "251-500",
  "501-1000", "1001-5000", "5001-10000", "10001-50000", "50001-100000", "100001-500000", "500000+",
];

export default function SectorSimulatorPage() {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");

  const [countries, setCountries] = useState<CountryItem[]>([]);
  const [countryCode, setCountryCode] = useState("CA");
  const [activityQuery, setActivityQuery] = useState("");
  const [activities, setActivities] = useState<ActivityItem[]>([]);
  const [selectedActivity, setSelectedActivity] = useState<ActivityItem | null>(null);
  const [headcount, setHeadcount] = useState("51-100");
  const [siteCount, setSiteCount] = useState(3);
  const [description, setDescription] = useState("Entreprise de transport frigorifique avec 60 chauffeurs, 5 répartiteurs et 4 mécaniciens.");
  const [useAi, setUseAi] = useState(true);
  const [roleView, setRoleView] = useState("Propriétaire");
  const [loading, setLoading] = useState(false);
  const [preview, setPreview] = useState<PreviewResult | null>(null);
  const [manifestCounts, setManifestCounts] = useState<Record<string, number> | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        const [cRes, mRes] = await Promise.all([
          fetch(`/api/v1/sector-engine/worldwide/countries?locale=${encodeURIComponent(locale)}&limit=300`),
          fetch("/api/v1/sector-engine/worldwide/manifest"),
        ]);
        if (cRes.ok) {
          const data = await cRes.json();
          setCountries(data.countries || []);
        }
        if (mRes.ok) {
          const m = await mRes.json();
          setManifestCounts(m.counts || null);
        }
      } catch {
        // ignore
      }
    })();
  }, [locale]);

  useEffect(() => {
    const timer = setTimeout(() => {
      void (async () => {
        try {
          const res = await fetch(
            `/api/v1/sector-engine/worldwide/activities?q=${encodeURIComponent(activityQuery)}&country=${encodeURIComponent(countryCode)}&locale=${encodeURIComponent(locale)}&limit=20`,
          );
          if (res.ok) {
            const data = await res.json();
            setActivities(data.activities || []);
          }
        } catch {
          // ignore
        }
      })();
    }, 200);
    return () => clearTimeout(timer);
  }, [activityQuery, countryCode, locale]);

  const runPreview = async () => {
    setLoading(true);
    try {
      const res = await fetch("/api/v1/sector-engine/simulator/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          description,
          country_code: countryCode,
          headcount_bracket: headcount,
          site_count: siteCount,
          org_geography: siteCount > 1 ? "multi_site" : "single_site",
          sector_code: selectedActivity?.avenqo_sector || "transport",
          economic_activity_code: selectedActivity?.code || null,
          classification_system: selectedActivity?.system || null,
          locale,
          allow_ai: useAi,
        }),
      });
      if (res.ok) {
        setPreview((await res.json()) as PreviewResult);
      }
    } finally {
      setLoading(false);
    }
  };

  const reset = () => {
    setCountryCode("CA");
    setActivityQuery("");
    setSelectedActivity(null);
    setHeadcount("51-100");
    setSiteCount(3);
    setDescription("");
    setRoleView("Propriétaire");
    setPreview(null);
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-cyan-500/20 bg-gradient-to-r from-[#071528] via-[#0B1C38] to-[#081226] p-5 text-white">
          <div>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-amber-500/20 px-2.5 py-0.5 text-[11px] font-bold text-amber-300">
                {isFr ? "Démonstration isolée — aucune donnée réelle modifiée" : "Isolated demo — zero real tenant mutation"}
              </span>
              <span className="rounded-full bg-cyan-500/20 px-2.5 py-0.5 text-[11px] font-bold text-cyan-200">
                Super Admin Sandbox
              </span>
            </div>
            <h1 className="mt-2 text-2xl font-bold">{isFr ? "Simulateur sectoriel mondial" : "Worldwide Sector Simulator"}</h1>
            {manifestCounts && (
              <p className="mt-1 text-xs text-slate-300">
                {manifestCounts.countries_m49} {isFr ? "pays M49" : "M49 countries"} · {manifestCounts.economic_activities_total} {isFr ? "activités officielles" : "official activities"} · {manifestCounts.occupations_total} {isFr ? "professions" : "occupations"} (+{manifestCounts.onet_alternate_titles_indexed})
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={reset}
            className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/[0.05] px-4 py-2 text-xs font-semibold text-white hover:bg-white/10"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            {isFr ? "Réinitialiser" : "Reset"}
          </button>
        </div>

        <div className="grid grid-cols-1 gap-4 rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-cyan-400/15 dark:bg-[#0B132B]/90 md:grid-cols-4">
          <label className="text-xs font-semibold text-slate-600 dark:text-slate-300">
            <span className="mb-1 flex items-center gap-1.5"><Globe2 className="h-3.5 w-3.5" />{isFr ? "Pays" : "Country"}</span>
            <select
              value={countryCode}
              onChange={(e) => setCountryCode(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-white/10 dark:bg-slate-950 dark:text-white"
            >
              {countries.map((c) => (
                <option key={c.iso2} value={c.iso2}>
                  {c.flag} {c.label} ({c.classification_system})
                </option>
              ))}
            </select>
          </label>

          <label className="text-xs font-semibold text-slate-600 dark:text-slate-300">
            <span className="mb-1 flex items-center gap-1.5"><Building2 className="h-3.5 w-3.5" />{isFr ? "Taille" : "Size"}</span>
            <select
              value={headcount}
              onChange={(e) => setHeadcount(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-white/10 dark:bg-slate-950 dark:text-white"
            >
              {HEADCOUNT_BRACKETS.map((b) => (
                <option key={b} value={b}>{b} {isFr ? "personne(s)" : "person(s)"}</option>
              ))}
            </select>
          </label>

          <label className="text-xs font-semibold text-slate-600 dark:text-slate-300">
            <span className="mb-1 flex items-center gap-1.5"><Users className="h-3.5 w-3.5" />{isFr ? "Aperçu rôle" : "Role preview"}</span>
            <select
              value={roleView}
              onChange={(e) => setRoleView(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-white/10 dark:bg-slate-950 dark:text-white"
            >
              {["Propriétaire", "Gérant", "Comptable", "Chauffeur", "Répartiteur", "Employé"].map((r) => (
                <option key={r} value={r}>{r}</option>
              ))}
            </select>
          </label>

          <div className="flex items-end gap-2">
            <button
              type="button"
              onClick={() => setUseAi((v) => !v)}
              className={`inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold ${
                useAi ? "border-cyan-400 bg-cyan-500/15 text-cyan-700 dark:text-cyan-200" : "border-slate-300 text-slate-600 dark:border-white/15 dark:text-slate-300"
              }`}
            >
              {useAi ? <Sparkles className="h-3.5 w-3.5" /> : <Sliders className="h-3.5 w-3.5" />}
              {useAi ? "IA OpenAI" : (isFr ? "Manuel" : "Manual")}
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => void runPreview()}
              className="rounded-xl bg-[#0076FF] px-4 py-2 text-xs font-bold text-white hover:bg-[#1a84ff] disabled:opacity-50"
            >
              {loading ? "..." : (isFr ? "Simuler" : "Simulate")}
            </button>
          </div>

          <div className="md:col-span-2">
            <label className="mb-1 block text-xs font-semibold text-slate-600 dark:text-slate-300">
              {isFr ? "Rechercher une activité économique officielle" : "Search official economic activity"}
            </label>
            <input
              type="text"
              value={activityQuery}
              onChange={(e) => setActivityQuery(e.target.value)}
              placeholder={isFr ? "Ex. frigorifique, pharmacie, coiffure, restaurant..." : "e.g. refrigerated, pharmacy, hair, restaurant..."}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-white/10 dark:bg-slate-950 dark:text-white"
            />
            {activities.length > 0 && (
              <div className="mt-2 flex max-h-28 flex-wrap gap-1.5 overflow-y-auto">
                {activities.slice(0, 8).map((a) => (
                  <button
                    key={`${a.system}:${a.code}`}
                    type="button"
                    onClick={() => setSelectedActivity(a)}
                    className={`rounded-lg border px-2 py-1 text-[11px] font-medium ${
                      selectedActivity?.code === a.code
                        ? "border-cyan-400 bg-cyan-500/20 text-cyan-800 dark:text-cyan-200"
                        : "border-slate-200 bg-slate-100 text-slate-700 dark:border-white/10 dark:bg-white/[0.04] dark:text-slate-300"
                    }`}
                  >
                    {a.system} {a.code} · {a.title.slice(0, 42)}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="md:col-span-2">
            <label className="mb-1 block text-xs font-semibold text-slate-600 dark:text-slate-300">
              {isFr ? "Description libre de l'entreprise" : "Free-text business description"}
            </label>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-white/10 dark:bg-slate-950 dark:text-white"
            />
          </div>
        </div>

        {preview && (
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
            <div className="rounded-2xl border border-cyan-500/20 bg-[#0B132B] p-5 text-white">
              <h2 className="text-sm font-bold text-cyan-300">
                {isFr ? "Modules recommandés" : "Recommended modules"} ({preview.recommended_modules.length})
              </h2>
              <ul className="mt-3 space-y-1.5 text-sm">
                {preview.recommended_modules.map((m) => (
                  <li key={m} className="rounded-lg bg-white/[0.05] px-3 py-1.5 font-medium">{m}</li>
                ))}
              </ul>
              <h3 className="mt-5 text-sm font-bold text-cyan-300">{isFr ? "Départements" : "Departments"}</h3>
              <p className="mt-1 text-xs text-slate-300">
                {preview.departments.length ? preview.departments.join(" · ") : (isFr ? "Aucun (travailleur autonome)" : "None (solo worker)")}
              </p>
              <div className="mt-4 flex items-center gap-2 text-[11px] text-emerald-300">
                <ShieldCheck className="h-4 w-4" />
                {preview.ai_used ? `OpenAI (${preview.ai_model})` : (isFr ? "Moteur déterministe (repli)" : "Deterministic fallback")}
                · {Math.round(preview.confidence_score * 100)}%
              </div>
            </div>

            <div className="rounded-2xl border border-cyan-500/20 bg-[#0B132B] p-5 text-white">
              <h2 className="text-sm font-bold text-cyan-300">
                {isFr ? "Rôles & aperçu" : "Roles & preview"} ({roleView})
              </h2>
              <div className="mt-3 space-y-2">
                {preview.roles.map((r) => (
                  <div key={r.title} className="rounded-xl border border-white/10 bg-white/[0.04] p-3 text-xs">
                    <div className="font-bold text-white">{r.title}</div>
                    <div className="text-slate-400">{r.department} · {r.proposed_permissions.join(", ") || "read"}</div>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-2xl border border-cyan-500/20 bg-[#0B132B] p-5 text-white">
              <h2 className="text-sm font-bold text-cyan-300">{isFr ? "KPI & Connecteurs (Démo)" : "KPIs & Connectors (Demo)"}</h2>
              <ul className="mt-3 space-y-1 text-xs text-slate-200">
                {preview.recommended_kpis.map((k) => (
                  <li key={k}>• {k}</li>
                ))}
              </ul>
              <h3 className="mt-4 text-xs font-bold text-slate-400">{isFr ? "Connecteurs compatibles" : "Compatible connectors"}</h3>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {preview.recommended_connectors.map((c) => (
                  <span key={c.id} className="rounded-lg border border-white/10 bg-white/[0.05] px-2 py-1 text-[11px]">
                    {c.label} · {c.status}
                  </span>
                ))}
              </div>
              {preview.ai_justifications.length > 0 && (
                <div className="mt-4 rounded-xl bg-cyan-500/10 p-3 text-[11px] text-cyan-100">
                  {preview.ai_justifications[0]}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
