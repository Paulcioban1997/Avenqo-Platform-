"use client";

import { useEffect, useState } from "react";
import { ExternalLink, Plug } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";

export interface UniversalConnectorItem {
  key: string;
  name: string;
  category: string;
  category_label: string;
  status: "operational" | "configurable" | "in_development" | "partner_blocked";
  official_api: string;
  auth_method: string;
  typical_latency: string;
  partner_restrictions: string;
}

const STATUS_META: Record<UniversalConnectorItem["status"], { fr: string; en: string; cls: string }> = {
  operational: { fr: "Opérationnel", en: "Operational", cls: "border-emerald-400/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-200" },
  configurable: { fr: "Configurable", en: "Configurable", cls: "border-cyan-400/40 bg-cyan-500/15 text-cyan-800 dark:text-cyan-200" },
  in_development: { fr: "En développement", en: "In development", cls: "border-amber-400/40 bg-amber-500/15 text-amber-800 dark:text-amber-200" },
  partner_blocked: { fr: "Partenaire requis", en: "Partner required", cls: "border-slate-400/40 bg-slate-500/15 text-slate-700 dark:text-slate-300" },
};

const CATEGORIES = [
  ["all", "Tous", "All"],
  ["pos_retail", "POS & Retail", "POS & Retail"],
  ["enterprise_pos", "Enterprise POS", "Enterprise POS"],
  ["payments", "Paiements", "Payments"],
  ["ecommerce", "E-commerce", "E-commerce"],
  ["logistics", "Logistique", "Logistics"],
  ["accounting", "Comptabilité", "Accounting"],
  ["hr", "RH & Paie", "HR & Payroll"],
  ["marketing", "Médias & Marketing", "Media & Marketing"],
  ["universal", "Universels", "Universal"],
] as const;

export function UniversalConnectorCatalogPanel({ initialCategory = "all" }: { initialCategory?: string }) {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const [items, setItems] = useState<UniversalConnectorItem[]>([]);
  const [category, setCategory] = useState(initialCategory);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const qs = category === "all" ? "" : `?category=${encodeURIComponent(category)}`;
    void apiFetch(`/api/v1/live/universal-connectors${qs}`, { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) return;
        const data = (await res.json()) as { connectors?: UniversalConnectorItem[] };
        if (active && Array.isArray(data.connectors)) setItems(data.connectors);
      })
      .catch(() => {
        if (active) setItems([]);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [category]);

  return (
    <section className="space-y-4 rounded-2xl border border-cyan-400/20 bg-white p-5 dark:bg-[#08172c]" aria-label={fr ? "Catalogue universel des connecteurs" : "Universal connector catalog"}>
      <header className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="flex items-center gap-2 text-base font-extrabold text-slate-900 dark:text-white">
            <Plug className="h-4 w-4 text-cyan-500" />
            <span>{fr ? "Universal POS & Multi-Sector Connect" : "Universal POS & Multi-Sector Connect"}</span>
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {fr
              ? "Statut réel et transparent de chaque intégration. Aucun connecteur non certifié n’est affiché comme opérationnel."
              : "Honest real status for every integration. Uncertified connectors are never labeled operational."}
          </p>
        </div>
        <span className="text-xs font-mono text-cyan-700 dark:text-cyan-300">{items.length} {fr ? "connecteurs" : "connectors"}</span>
      </header>

      <div className="flex flex-wrap gap-1.5">
        {CATEGORIES.map(([key, labelFr, labelEn]) => (
          <button
            key={key}
            type="button"
            onClick={() => setCategory(key)}
            className={`rounded-full px-3 py-1 text-xs font-semibold transition ${
              category === key
                ? "bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-white"
                : "bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-white/10 dark:text-slate-200"
            }`}
          >
            {fr ? labelFr : labelEn}
          </button>
        ))}
      </div>

      {loading ? (
        <p className="text-xs text-slate-500">{fr ? "Chargement du catalogue…" : "Loading catalog…"}</p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((item) => {
            const st = STATUS_META[item.status] ?? STATUS_META.partner_blocked;
            const isUrl = item.official_api.startsWith("http");
            return (
              <article key={item.key} className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs dark:border-white/10 dark:bg-slate-950/70 space-y-1.5">
                <div className="flex items-start justify-between gap-2">
                  <h3 className="font-bold text-slate-900 dark:text-white">{item.name}</h3>
                  <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-bold ${st.cls}`}>
                    {fr ? st.fr : st.en}
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">{item.category_label} · {item.auth_method}</p>
                <p className="text-[11px] text-slate-600 dark:text-slate-300">{fr ? "Latence :" : "Latency:"} {item.typical_latency}</p>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">{item.partner_restrictions}</p>
                {isUrl && (
                  <a href={item.official_api} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 pt-1 text-[11px] font-semibold text-cyan-600 hover:underline dark:text-cyan-300">
                    <span>{fr ? "API officielle" : "Official API"}</span>
                    <ExternalLink className="h-3 w-3" />
                  </a>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
