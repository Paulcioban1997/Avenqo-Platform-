"use client";

import { useEffect, useState } from "react";
import { ExternalLink, Plug, Search, Zap } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { GuidedConnectorWizard } from "@/components/connections/guided-connector-wizard";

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
  setup_mode?: "oauth_1click" | "api_key_guided" | "universal_webhook";
  guided_steps_fr?: string[];
  guided_steps_en?: string[];
}

const STATUS_META: Record<UniversalConnectorItem["status"], { fr: string; en: string; cls: string }> = {
  operational: { fr: "Connecté / Opérationnel", en: "Operational", cls: "border-emerald-400/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-200" },
  configurable: { fr: "Configuration requise", en: "Setup required", cls: "border-cyan-400/40 bg-cyan-500/15 text-cyan-800 dark:text-cyan-200" },
  in_development: { fr: "À vérifier", en: "In development", cls: "border-amber-400/40 bg-amber-500/15 text-amber-800 dark:text-amber-200" },
  partner_blocked: { fr: "Accès partenaire requis", en: "Partner required", cls: "border-slate-400/40 bg-slate-500/15 text-slate-700 dark:text-slate-300" },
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
  const [search, setSearch] = useState("");
  const [wizardItem, setWizardItem] = useState<UniversalConnectorItem | null>(null);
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

  const filtered = items.filter((it) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return `${it.name} ${it.category_label} ${it.auth_method}`.toLowerCase().includes(q);
  });

  return (
    <section
      className="space-y-4 rounded-2xl border border-cyan-400/20 bg-white p-5 dark:bg-[#08172c]"
      aria-label={fr ? "Catalogue universel des connecteurs" : "Universal connector catalog"}
    >
      <header className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="flex items-center gap-2 text-base font-extrabold text-slate-900 dark:text-white">
            <Plug className="h-4 w-4 text-cyan-500" />
            <span>{fr ? "Connecteurs Universels — Connexion guidée en 2 minutes" : "Universal Connectors — 2-Minute Guided Setup"}</span>
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {fr
              ? "OAuth 1 clic, clé API assistée ou Pont Universel sans code. Aucun connecteur non certifié n’est affiché comme opérationnel."
              : "1-click OAuth, guided API key, or no-code Universal Bridge. Uncertified connectors are never labeled operational."}
          </p>
        </div>
        <span className="font-mono text-xs text-cyan-700 dark:text-cyan-300">
          {filtered.length} {fr ? "connecteurs" : "connectors"}
        </span>
      </header>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[200px] flex-1">
          <Search size={13} className="absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={fr ? "Rechercher Shopify, Samsara, QuickBooks…" : "Search Shopify, Samsara, QuickBooks…"}
            className="w-full rounded-xl border border-slate-200 bg-slate-50 py-1.5 pe-3 ps-8 text-xs dark:border-white/10 dark:bg-slate-950/70"
          />
        </div>
      </div>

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
          {filtered.map((item) => {
            const st = STATUS_META[item.status] ?? STATUS_META.partner_blocked;
            const isUrl = item.official_api.startsWith("http");
            return (
              <article
                key={item.key}
                className="flex flex-col space-y-2 rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs dark:border-white/10 dark:bg-slate-950/70"
              >
                <div className="flex items-start justify-between gap-2">
                  <h3 className="font-bold text-slate-900 dark:text-white">{item.name}</h3>
                  <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-bold ${st.cls}`}>
                    {fr ? st.fr : st.en}
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  {item.category_label} · {item.auth_method}
                </p>
                <p className="text-[11px] text-slate-600 dark:text-slate-300">
                  {fr ? "Latence :" : "Latency:"} {item.typical_latency}
                </p>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">{item.partner_restrictions}</p>
                <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setWizardItem(item)}
                    className="inline-flex items-center gap-1 rounded-lg bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-2.5 py-1.5 text-[11px] font-bold text-white"
                  >
                    <Zap size={12} /> {fr ? "Connecter (2 min)" : "Connect (2 min)"}
                  </button>
                  {isUrl && (
                    <a
                      href={item.official_api}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-cyan-600 hover:underline dark:text-cyan-300"
                    >
                      Docs <ExternalLink size={10} />
                    </a>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {wizardItem && (
        <GuidedConnectorWizard
          connector={wizardItem}
          locale={locale}
          onClose={() => setWizardItem(null)}
        />
      )}
    </section>
  );
}
