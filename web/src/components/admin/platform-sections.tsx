"use client";

import { useEffect, useState, type ReactNode } from "react";
import { ConnectorMatrixPanel } from "./connector-matrix-panel";
import { apiFetch } from "@/lib/api-request";
import {
  AlertTriangle,
  BarChart3,
  CircleDollarSign,
  CreditCard,
  Database,
  LifeBuoy,
  LockKeyhole,
  Server,
  Settings,
  ShieldCheck,
  Sparkles,
  Wallet,
} from "lucide-react";
import { amountLabel, compactNumber, formatStorageBytes, metricLabel, type CurrencyAmount, type Overview, type Period } from "./platform-types";
import { StatisticsPreferencesCard } from "./platform-statistics-preferences";
import { ThemeCatalogExplorer } from "@/components/settings/theme-catalog-explorer";

type Translate = (french: string, english: string) => string;

const surface = "rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:p-6";

function SectionHeader({ icon, kicker, title, body, badge }: { icon: ReactNode; kicker: string; title: string; body: string; badge?: ReactNode }) {
  return (
    <section className="flex flex-col justify-between gap-4 rounded-3xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:flex-row sm:items-end sm:p-8">
      <div className="min-w-0">
        <div className="mb-3 inline-flex items-center gap-2 text-xs font-bold uppercase tracking-[0.16em] text-blue-600 dark:text-cyan-300">{icon}{kicker}</div>
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">{title}</h1>
        <p className="mt-2 max-w-3xl text-sm text-slate-500 dark:text-slate-400">{body}</p>
      </div>
      {badge}
    </section>
  );
}

function ReadOnlyBadge({ t }: { t: Translate }) {
  return (
    <div className="flex w-fit items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-600 dark:border-white/10 dark:bg-white/[0.03] dark:text-slate-300">
      <LockKeyhole size={14} />
      {t("Lecture seule", "Read only")}
    </div>
  );
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <article className={surface}>
      <p className="text-xs font-medium text-slate-500 dark:text-slate-400">{label}</p>
      <p className="mt-3 break-words text-2xl font-bold tracking-tight sm:text-3xl">{value}</p>
      {sub && <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">{sub}</p>}
    </article>
  );
}

function Row({ label, value, tone = "neutral" }: { label: string; value: string; tone?: "neutral" | "positive" | "muted" }) {
  const color = tone === "positive" ? "text-emerald-700 dark:text-emerald-300" : tone === "muted" ? "text-slate-500 dark:text-slate-400" : "";
  return (
    <div className="flex items-start justify-between gap-4 border-t border-slate-100 py-3 text-sm first:border-0 dark:border-white/[0.05]">
      <span className="text-slate-500 dark:text-slate-400">{label}</span>
      <span className={`text-right font-semibold ${color}`}>{value}</span>
    </div>
  );
}

function Unavailable({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-4 dark:border-white/10 dark:bg-white/[0.02]">
      <p className="text-sm font-semibold">{title}</p>
      <p className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">{body}</p>
    </div>
  );
}

function Amounts({ values, locale, empty }: { values: CurrencyAmount[]; locale: string; empty: string }) {
  if (!values.length) return <p className="text-sm text-slate-500 dark:text-slate-400">{empty}</p>;
  return (
    <div className="space-y-1">
      {values.map((value) => <p key={value.currency} className="text-lg font-bold tabular-nums">{amountLabel(value, locale)}</p>)}
    </div>
  );
}

function CountList({ entries, empty, locale }: { entries: [string, number][]; empty: string; locale: string }) {
  if (!entries.length) return <p className="text-sm text-slate-500 dark:text-slate-400">{empty}</p>;
  const max = Math.max(...entries.map(([, count]) => count), 1);
  return (
    <ul className="space-y-3">
      {entries.map(([label, count]) => (
        <li key={label} className="text-sm">
          <div className="flex justify-between gap-3"><span className="truncate">{label || "—"}</span><span className="font-semibold tabular-nums">{compactNumber(count, locale)}</span></div>
          <div className="mt-1 h-1.5 rounded-full bg-slate-100 dark:bg-white/[0.06]"><div className="h-1.5 rounded-full bg-gradient-to-r from-blue-600 to-cyan-400" style={{ width: `${(count / max) * 100}%` }} /></div>
        </li>
      ))}
    </ul>
  );
}

function sortedEntries(record: Record<string, number>): [string, number][] {
  return Object.entries(record).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

function formatDate(value: string | null | undefined, locale: string) {
  return value ? new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(value)) : "—";
}

export function SubscriptionsPanel({ data, locale, t }: { data: Overview; locale: string; t: Translate }) {
  const [subFilter, setSubFilter] = useState<"all" | "active" | "trialing" | "commercial" | "test" | "to_verify" | "inactive">("all");
  const [subSearch, setSubSearch] = useState("");
  const commercial = data.subscription_statuses.commercial ?? {};
  const atRisk = (commercial.past_due ?? 0) + (commercial.unpaid ?? 0);
  const cancelling = data.companies.filter((company) => company.classification === "commercial" && company.cancel_at_period_end).length;
  const totalActiveAllCohorts = data.companies.filter((company) => company.billing_status === "active").length;
  const totalTrialsAllCohorts = data.companies.filter((company) => company.billing_status === "trialing").length;
  const q = subSearch.trim().toLocaleLowerCase(locale);
  const rows = [...data.companies]
    .filter((company) => {
      if (subFilter === "active") return company.billing_status === "active";
      if (subFilter === "trialing") return company.billing_status === "trialing";
      if (subFilter === "commercial") return company.classification === "commercial";
      if (subFilter === "test") return company.classification === "test" || company.billing_mode === "test";
      if (subFilter === "to_verify") return company.classification === "to_verify";
      if (subFilter === "inactive") return ["canceled", "inactive", "suspended", "expired", "pending_card", "none"].includes(company.billing_status);
      return true;
    })
    .filter((company) => !q || [company.name, company.plan, company.classification, company.billing_status, company.country].some((v) => String(v ?? "").toLocaleLowerCase(locale).includes(q)))
    .sort((a, b) => a.name.localeCompare(b.name, locale));
  const statusKeys = [...new Set(Object.values(data.subscription_statuses).flatMap((statuses) => Object.keys(statuses)))].sort();
  const classes = ["commercial", "test", "demo", "internal", "to_verify"] as const;
  const filterTabs: Array<[typeof subFilter, string]> = [
    ["all", t("Toutes", "All")],
    ["active", t("Actifs", "Active")],
    ["trialing", t("Essais", "Trials")],
    ["commercial", t("Commerciaux", "Commercial")],
    ["test", t("Test", "Test")],
    ["to_verify", t("À vérifier", "To verify")],
    ["inactive", t("Inactifs / Annulés", "Inactive / Canceled")],
  ];
  return (
    <div className="space-y-6">
      <SectionHeader icon={<CreditCard size={14} />} kicker="Platform Admin" title={t("Abonnements", "Subscriptions")} body={t("États Stripe enregistrés par entreprise. Les essais et comptes test sont séparés des abonnements commerciaux payants; aucun MRR n’est déduit du catalogue.", "Stored Stripe states per company. Trials and test accounts stay separate from commercial paid subscriptions; no MRR is derived from the catalog.")} badge={<ReadOnlyBadge t={t} />} />
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label={t("Abonnements actifs (périmètre)", "Active subscriptions (scope)")} value={compactNumber(data.active_subscriptions, locale)} sub={t(`Toutes cohortes : ${compactNumber(totalActiveAllCohorts, locale)} actifs`, `All cohorts: ${compactNumber(totalActiveAllCohorts, locale)} active`)} />
        <Stat label={t("Essais actifs", "Active trials")} value={compactNumber(data.active_trials, locale)} sub={t(`Hors revenus encaissés (${compactNumber(totalTrialsAllCohorts, locale)} total)`, `Excluded from revenue (${compactNumber(totalTrialsAllCohorts, locale)} total)`)} />
        <Stat label={t("Paiements en retard", "Past due or unpaid")} value={compactNumber(atRisk, locale)} sub={t("Commerciaux", "Commercial")} />
        <Stat label={t("Résiliation programmée", "Scheduled cancellation")} value={compactNumber(cancelling, locale)} sub={t("Fin de période", "At period end")} />
      </section>
      <section className={surface}>
        <h2 className="font-semibold">{t("États par classification", "States by classification")}</h2>
        <div className="relative mt-4 overflow-x-auto">
          <table aria-label={t("États d’abonnement par classification", "Subscription states by classification")} className="w-full min-w-[520px] text-left text-sm">
            <thead className="text-[11px] uppercase tracking-wide text-slate-500 dark:text-slate-400">
              <tr><th scope="col" className="px-3 py-2">{t("État", "State")}</th>{classes.map((key) => <th key={key} scope="col" className="px-3 py-2">{key}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-white/[0.05]">
              {statusKeys.map((status) => (
                <tr key={status}><th scope="row" className="px-3 py-2 font-semibold">{status}</th>{classes.map((key) => <td key={key} className="px-3 py-2 tabular-nums">{compactNumber(data.subscription_statuses[key]?.[status] ?? 0, locale)}</td>)}</tr>
              ))}
              {!statusKeys.length && <tr><td colSpan={5} className="px-3 py-6 text-center text-slate-500">{t("Aucun état enregistré.", "No stored state.")}</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
      <section className={surface}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-semibold">{t("Abonnements par entreprise", "Subscriptions by company")}</h2>
          <input
            type="search"
            value={subSearch}
            onChange={(e) => setSubSearch(e.target.value)}
            placeholder={t("Filtrer par nom, plan…", "Filter by name, plan…")}
            className="h-9 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 text-xs outline-none focus:border-blue-400 dark:border-white/10 dark:bg-white/[0.03] sm:w-56"
          />
        </div>
        <div className="mt-3 flex flex-wrap gap-1.5" role="group" aria-label={t("Filtrer les abonnements", "Filter subscriptions")}>
          {filterTabs.map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={subFilter === key}
              onClick={() => setSubFilter(key)}
              className={`rounded-full px-3 py-1 text-xs font-semibold transition ${
                subFilter === key
                  ? "bg-blue-600 text-white"
                  : "border border-slate-200 bg-slate-50 text-slate-600 hover:border-blue-300 dark:border-white/10 dark:bg-white/[0.03] dark:text-slate-300"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="relative mt-4 overflow-x-auto">
          <table aria-label={t("Abonnements par entreprise", "Subscriptions by company")} className="w-full min-w-[1040px] text-left text-sm">
            <thead className="text-[11px] uppercase tracking-wide text-slate-500 dark:text-slate-400">
              <tr>
                <th scope="col" className="px-3 py-2">{t("Entreprise", "Company")}</th>
                <th scope="col" className="px-3 py-2">{t("Plan", "Plan")}</th>
                <th scope="col" className="px-3 py-2">{t("Mode", "Mode")}</th>
                <th scope="col" className="px-3 py-2">{t("Classification", "Classification")}</th>
                <th scope="col" className="px-3 py-2">{t("Facturation", "Billing")}</th>
                <th scope="col" className="px-3 py-2">{t("Employés", "Employees")}</th>
                <th scope="col" className="px-3 py-2">{t("Modules", "Modules")}</th>
                <th scope="col" className="px-3 py-2">{t("Crédits IA", "AI credits")}</th>
                <th scope="col" className="px-3 py-2">{t("Stockage", "Storage")}</th>
                <th scope="col" className="px-3 py-2">{t("Début d’essai", "Trial start")}</th>
                <th scope="col" className="px-3 py-2">{t("Fin de période", "Period end")}</th>
                <th scope="col" className="px-3 py-2">{t("Résiliation", "Cancellation")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-white/[0.05]">
              {rows.map((company) => (
                <tr key={company.id}>
                  <th scope="row" className="px-3 py-3 font-semibold">{company.name}</th>
                  <td className="px-3 py-3">{company.plan}</td>
                  <td className="px-3 py-3">
                    {company.billing_mode === "test" ? (
                      <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold uppercase text-amber-800 dark:bg-amber-400/15 dark:text-amber-200">TEST</span>
                    ) : company.billing_mode === "live" ? (
                      <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold uppercase text-emerald-800 dark:bg-emerald-400/15 dark:text-emerald-200">LIVE</span>
                    ) : "—"}
                  </td>
                  <td className="px-3 py-3">{company.classification}</td>
                  <td className="px-3 py-3">{company.billing_status}</td>
                  <td className="px-3 py-3 tabular-nums">{company.users_count == null ? "—" : compactNumber(company.users_count, locale)}</td>
                  <td className="px-3 py-3 tabular-nums">{compactNumber(company.enabled_modules?.length ?? 0, locale)}</td>
                  <td className="px-3 py-3 tabular-nums">{company.ai_credits_used == null ? "—" : compactNumber(company.ai_credits_used, locale)}</td>
                  <td className="px-3 py-3 text-xs tabular-nums">{formatStorageBytes(company.storage_bytes_used, locale)}</td>
                  <td className="px-3 py-3 text-xs text-slate-500">{formatDate(company.trial_started_at, locale)}</td>
                  <td className="px-3 py-3 text-xs text-slate-500">{formatDate(company.current_period_end || company.trial_ends_at, locale)}</td>
                  <td className="px-3 py-3 text-xs">{company.cancel_at_period_end ? t("Programmée", "Scheduled") : "—"}</td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={12} className="px-3 py-6 text-center text-slate-500">{t("Aucune entreprise pour ce filtre.", "No company matches this filter.")}</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

type AIFinancialProviderRow = {
  provider: string;
  attempts: number;
  succeeded?: number;
  failed?: number;
  error_rate_pct?: number;
  avg_latency_ms?: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens?: number;
  provider_cost_usd: number;
  credits_charged: number;
};

type AIFinancialModelRow = {
  effective_provider: string;
  raw_provider: string;
  model: string;
  reclassified_from_raw?: boolean;
  attempts: number;
  succeeded?: number;
  failed?: number;
  avg_latency_ms?: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens?: number;
  provider_cost_usd: number;
  credits_charged: number;
};

type AIFinancialBudgetRow = {
  environment: string;
  provider: string;
  monthly_usd_cap: number | null;
  monthly_usd_cap_cad_est?: number | null;
  utilization_pct?: number | null;
  hard_stop_enabled: boolean;
  alert_thresholds_enabled?: number[];
  active_alerts?: number[];
};

type AIFinancialSummary = {
  connected?: boolean;
  environment: string;
  time_window: string;
  total_provider_cost_usd: number;
  total_provider_cost_cad_est?: number;
  monthly_spend_usd?: number;
  monthly_spend_cad_est?: number;
  legacy_ai_monthly_budget_cad?: number | null;
  by_provider: AIFinancialProviderRow[];
  by_model?: AIFinancialModelRow[];
  budgets: AIFinancialBudgetRow[];
  historical_reclassifications?: { count: number; provider_cost_usd: number; raw_rows_preserved: boolean };
  credit_balances?: {
    monthly_used_total: number;
    included_reserved_total: number;
    purchased_remaining_total: number;
    purchased_reserved_total: number;
  };
};

export function CreditsPanel({ data, locale, t, catalog }: { data: Overview; locale: string; t: Translate; catalog: ReactNode }) {
  const [range, setRange] = useState<"7d" | "30d" | "90d">("30d");
  const [aiFin, setAiFin] = useState<AIFinancialSummary | null>(null);
  const [aiFinLoading, setAiFinLoading] = useState(true);
  const [aiFinError, setAiFinError] = useState("");
  const [budgetDraft, setBudgetDraft] = useState("");
  const [savingBudget, setSavingBudget] = useState(false);

  const loadAiFinance = async (windowKey: "7d" | "30d" | "90d") => {
    setAiFinLoading(true);
    setAiFinError("");
    try {
      const response = await apiFetch(`/api/v1/ceo/ai-financial-intelligence?range=${windowKey}`, { cache: "no-store" });
      const payload = (await response.json()) as Partial<AIFinancialSummary> | null;
      if (!payload || typeof payload.total_provider_cost_usd !== "number" || !Array.isArray(payload.by_provider)) {
        setAiFin(null);
        setAiFinError(t("Format de réponse du registre des coûts IA invalide.", "Invalid AI cost registry response format."));
        return;
      }
      setAiFin(payload as AIFinancialSummary);
      const envBudget = payload.budgets?.find((b) => b.environment === payload.environment && b.provider === "all");
      if (envBudget?.monthly_usd_cap != null) {
        setBudgetDraft(String(envBudget.monthly_usd_cap));
      }
    } catch (err) {
      setAiFin(null);
      setAiFinError(err instanceof Error ? err.message : t("API coût IA indisponible.", "AI cost API unavailable."));
    } finally {
      setAiFinLoading(false);
    }
  };

  useEffect(() => {
    void loadAiFinance(range);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [range]);

  const saveBudget = async () => {
    if (!aiFin) return;
    const cap = Number(budgetDraft);
    if (!Number.isFinite(cap) || cap <= 0) return;
    setSavingBudget(true);
    try {
      await apiFetch("/api/v1/ceo/ai-budgets", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          environment: aiFin.environment,
          provider: "all",
          monthly_usd_cap: cap,
          hard_stop_enabled: true,
          alert_50_enabled: true,
          alert_75_enabled: true,
          alert_90_enabled: true,
          alert_100_enabled: true,
          note: "Updated via Super Admin Crédits IA console",
        }),
      });
      await loadAiFinance(range);
    } finally {
      setSavingBudget(false);
    }
  };

  const usage = [...data.companies]
    .filter((company) => (company.ai_credits_used ?? 0) > 0)
    .sort((a, b) => (b.ai_credits_used ?? 0) - (a.ai_credits_used ?? 0));
  const observed = data.companies.filter((company) => company.ai_credits_used != null);
  const allUsage = observed.reduce((sum, company) => sum + (company.ai_credits_used ?? 0), 0);
  const scopedLabel = data.ai_credits_used == null
    ? t("Indisponible", "Unavailable")
    : compactNumber(data.ai_credits_used, locale);
  const activeBudget = aiFin?.budgets?.find((b) => b.environment === aiFin.environment && b.provider === "all");

  return (
    <div className="space-y-6">
      <SectionHeader icon={<Sparkles size={14} />} kicker="Platform Admin" title={t("Crédits IA", "AI credits")} body={t("Allocation mensuelle incluse consommée, coûts fournisseurs agrégés et ventes de packs. Les prompts et contenus IA des clients ne sont jamais chargés.", "Included monthly allocation used, aggregated provider costs, and credit-pack sales. Customer prompts and AI content are never loaded.")} badge={<ReadOnlyBadge t={t} />} />
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label={t("Crédits inclus — mois civil (filtre)", "Included credits — UTC month (filter)")} value={scopedLabel} sub={`${t("Période", "Period")} ${data.ai_credits_period} · ${data.ai_credits_status ?? "stored"}`} />
        <Stat label={t("Crédits inclus — mois civil (toutes)", "Included credits — UTC month (all)")} value={compactNumber(allUsage, locale)} sub={`${compactNumber(observed.length, locale)} ${t("soldes mensuels présents", "monthly balances present")}`} />
        <article className={surface}><p className="text-xs font-medium text-slate-500">{t("Ventes de packs (Stripe Live commercial)", "Pack sales (commercial Stripe Live)")}</p><div className="mt-3"><Amounts values={data.credit_pack_sales} locale={locale} empty={t("Zéro vérifié / aucune vente", "Verified zero / no sale")} /></div></article>
        <article className={surface}><p className="text-xs font-medium text-slate-500">{t("Remboursements de packs", "Pack refunds")}</p><div className="mt-3"><Amounts values={data.credit_pack_refunds} locale={locale} empty={t("Aucun remboursement", "No refund")} /></div></article>
      </section>
      <section className={surface}>
        <h2 className="font-semibold">{t("Consommation par entreprise", "Usage by company")}</h2>
        <p className="mt-1 text-xs text-slate-500">{t("Compteur mensuel uniquement. Null = aucun solde pour la période, pas un zéro inventé.", "Monthly counter only. Null = no balance for the period, not an invented zero.")}</p>
        <div className="mt-4">
          <CountList entries={usage.map((company) => [`${company.name} · ${company.plan}`, company.ai_credits_used ?? 0])} empty={t("Aucune consommation enregistrée sur la période.", "No usage recorded for the period.")} locale={locale} />
        </div>
      </section>
      <section className={surface} data-testid="ai-financial-intelligence-panel">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-semibold">{t("Coût des modèles IA", "AI model cost")}</h2>
            <p className="mt-1 text-xs text-slate-500">
              {t("Données mesurées depuis le registre agrégé SECURITY DEFINER (USD réels · CAD estimé FX 1,4426). Aucun prompt client exposé.", "Measured from SECURITY DEFINER aggregate registry (real USD · estimated CAD FX 1.4426). Zero customer prompts exposed.")}
            </p>
          </div>
          <div className="flex items-center gap-1 rounded-xl border border-slate-200 p-1 text-xs dark:border-white/10">
            {(["7d", "30d", "90d"] as const).map((win) => (
              <button key={win} type="button" onClick={() => setRange(win)} className={`rounded-lg px-2.5 py-1 font-semibold ${range === win ? "bg-blue-600 text-white" : "text-slate-600 dark:text-slate-300"}`}>
                {win}
              </button>
            ))}
          </div>
        </div>
        {aiFinLoading && <p className="mt-4 text-sm text-slate-500">{t("Chargement des coûts IA…", "Loading AI costs…")}</p>}
        {!aiFinLoading && (aiFinError || !aiFin) && (
          <div className="mt-3"><Unavailable title={t("Non connecté", "Not connected")} body={aiFinError || t("Impossible de joindre le registre des coûts IA.", "Unable to reach the AI cost registry.")} /></div>
        )}
        {!aiFinLoading && aiFin && (
          <div className="mt-4 space-y-4">
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-xl border border-slate-200/80 p-4 dark:border-white/10">
                <p className="text-[11px] font-medium text-slate-500">{t(`Coût réel (${range}, USD)`, `Real cost (${range}, USD)`)}</p>
                <p className="mt-1 text-xl font-bold tabular-nums">${Number(aiFin.total_provider_cost_usd ?? 0).toFixed(4)} USD</p>
                <p className="mt-1 text-[11px] text-slate-500">≈ ${(aiFin.total_provider_cost_cad_est ?? 0).toFixed(4)} CAD ({t("estimé", "est.")})</p>
              </div>
              <div className="rounded-xl border border-slate-200/80 p-4 dark:border-white/10">
                <p className="text-[11px] font-medium text-slate-500">{t("Dépense mois UTC (USD)", "UTC month spend (USD)")}</p>
                <p className="mt-1 text-xl font-bold tabular-nums">${(aiFin.monthly_spend_usd ?? 0).toFixed(4)} USD</p>
                <p className="mt-1 text-[11px] text-slate-500">≈ ${(aiFin.monthly_spend_cad_est ?? 0).toFixed(4)} CAD ({t("estimé", "est.")})</p>
              </div>
              <div className="rounded-xl border border-slate-200/80 p-4 dark:border-white/10">
                <p className="text-[11px] font-medium text-slate-500">{t(`Budget plateforme (${aiFin.environment})`, `Platform budget (${aiFin.environment})`)}</p>
                <p className="mt-1 text-xl font-bold tabular-nums">{activeBudget?.monthly_usd_cap != null ? `$${activeBudget.monthly_usd_cap.toFixed(2)} USD` : t("Non défini", "Not set")}</p>
                <p className="mt-1 text-[11px] text-slate-500">
                  {activeBudget?.utilization_pct != null ? `${activeBudget.utilization_pct.toFixed(2)} % · ` : ""}
                  {activeBudget?.hard_stop_enabled ? t("Arrêt strict actif", "Hard stop on") : t("Alerte seulement", "Alert only")}
                  {activeBudget?.active_alerts && activeBudget.active_alerts.length > 0 ? ` · ⚠ ${activeBudget.active_alerts.join("/")}%` : ""}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200/80 p-4 dark:border-white/10">
                <p className="text-[11px] font-medium text-slate-500">{t("Modifier plafond USD", "Update USD cap")}</p>
                <div className="mt-1.5 flex items-center gap-2">
                  <input type="number" step="0.5" min="1" value={budgetDraft} onChange={(e) => setBudgetDraft(e.target.value)} placeholder="15" className="w-24 rounded-lg border border-slate-200 bg-transparent px-2 py-1 text-sm dark:border-white/15" />
                  <button type="button" onClick={() => void saveBudget()} disabled={savingBudget} className="rounded-lg bg-blue-600 px-3 py-1 text-xs font-semibold text-white disabled:opacity-50">
                    {savingBudget ? "…" : t("Enregistrer", "Save")}
                  </button>
                </div>
                {aiFin.legacy_ai_monthly_budget_cad != null && (
                  <p className="mt-1 text-[10px] text-slate-400">{t("Info env CAD (non bloquant) :", "Info env CAD (non-blocking):")} {aiFin.legacy_ai_monthly_budget_cad} CAD</p>
                )}
              </div>
            </div>
            {aiFin.by_provider.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[680px] text-left text-xs">
                  <thead className="text-[11px] uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="px-2 py-2">{t("Fournisseur", "Provider")}</th>
                      <th className="px-2 py-2">{t("Appels", "Calls")}</th>
                      <th className="px-2 py-2">{t("Erreurs", "Errors")}</th>
                      <th className="px-2 py-2">{t("Latence moy.", "Avg latency")}</th>
                      <th className="px-2 py-2">{t("Tokens in / out / réf.", "Tokens in / out / reason.")}</th>
                      <th className="px-2 py-2">{t("Coût USD", "Cost USD")}</th>
                      <th className="px-2 py-2">{t("Crédits", "Credits")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-white/[0.06]">
                    {aiFin.by_provider.map((row) => (
                      <tr key={row.provider}>
                        <td className="px-2 py-2 font-semibold">
                          {row.provider.toLowerCase() === "openai"
                            ? "OpenAI"
                            : row.provider.toLowerCase() === "anthropic"
                              ? "Anthropic"
                              : row.provider.toLowerCase() === "gemini"
                                ? "Google Gemini"
                                : row.provider.toLowerCase() === "xai"
                                  ? "xAI (Grok)"
                                  : row.provider}
                        </td>
                        <td className="px-2 py-2 tabular-nums">{row.attempts.toLocaleString(locale)}</td>
                        <td className="px-2 py-2 tabular-nums">{row.failed ?? 0} ({(row.error_rate_pct ?? 0).toFixed(1)}%)</td>
                        <td className="px-2 py-2 tabular-nums">{(row.avg_latency_ms ?? 0).toFixed(0)} ms</td>
                        <td className="px-2 py-2 tabular-nums">{row.input_tokens.toLocaleString(locale)} / {row.output_tokens.toLocaleString(locale)} / {(row.reasoning_tokens ?? 0).toLocaleString(locale)}</td>
                        <td className="px-2 py-2 tabular-nums">${Number(row.provider_cost_usd).toFixed(4)}</td>
                        <td className="px-2 py-2 tabular-nums">{row.credits_charged.toLocaleString(locale)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {aiFin.historical_reclassifications && aiFin.historical_reclassifications.count > 0 && (
              <p className="text-[11px] text-slate-500">
                {t(
                  `Audit : ${aiFin.historical_reclassifications.count} tentatives historiques gemini-* enregistrées sous openai ($${Number(aiFin.historical_reclassifications.provider_cost_usd).toFixed(4)} USD) sont reclassées en lecture sous gemini. Données brutes préservées.`,
                  `Audit: ${aiFin.historical_reclassifications.count} historical gemini-* attempts logged under openai ($${Number(aiFin.historical_reclassifications.provider_cost_usd).toFixed(4)} USD) are displayed under gemini. Raw rows preserved.`,
                )}
              </p>
            )}
          </div>
        )}
      </section>
      <ProviderGovernanceCard t={t} />
      {catalog}
    </div>
  );
}

type ProviderControlRow = {
  provider: string;
  label: string;
  configured: boolean;
  default_model: string;
  enabled: boolean;
  priority_rank: number;
  approved_models: string[];
  monthly_usd_cap: number | null;
  note: string | null;
  updated_at: string | null;
  circuit_status: "open" | "closed";
  consecutive_failures: number;
  last_error_category: string | null;
};

type ProviderDraft = { enabled: boolean; priority_rank: string; approved_models: string; monthly_usd_cap: string };

function ProviderGovernanceCard({ t }: { t: Translate }) {
  const [rows, setRows] = useState<ProviderControlRow[] | null>(null);
  const [error, setError] = useState("");
  const [drafts, setDrafts] = useState<Record<string, ProviderDraft>>({});
  const [saving, setSaving] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState("");

  const load = async () => {
    setError("");
    try {
      const response = await apiFetch("/api/v1/ceo/ai-provider-controls", { cache: "no-store" });
      const payload = (await response.json()) as { providers?: ProviderControlRow[] } | null;
      if (!payload || !Array.isArray(payload.providers)) {
        setRows(null);
        setError(t("Réponse de gouvernance IA invalide.", "Invalid AI governance response."));
        return;
      }
      setRows(payload.providers);
      setDrafts(Object.fromEntries(payload.providers.map((p) => [p.provider, {
        enabled: p.enabled,
        priority_rank: String(p.priority_rank),
        approved_models: (p.approved_models ?? []).join(", "),
        monthly_usd_cap: p.monthly_usd_cap != null ? String(p.monthly_usd_cap) : "",
      }])));
    } catch (err) {
      setRows(null);
      setError(err instanceof Error ? err.message : t("Gouvernance IA indisponible.", "AI governance unavailable."));
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const save = async (provider: string) => {
    const draft = drafts[provider];
    if (!draft) return;
    setSaving(provider);
    setSavedMsg("");
    try {
      const cap = draft.monthly_usd_cap.trim();
      await apiFetch(`/api/v1/ceo/ai-provider-controls/${provider}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: draft.enabled,
          priority_rank: Number(draft.priority_rank) || 100,
          approved_models: draft.approved_models.split(",").map((m) => m.trim()).filter(Boolean),
          monthly_usd_cap: cap ? Number(cap) : null,
        }),
      });
      setSavedMsg(t("Paramètres enregistrés et appliqués à tous les serveurs (≤ 5 s).", "Settings saved and applied to all servers (≤ 5 s)."));
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Échec de l’enregistrement.", "Save failed."));
    } finally {
      setSaving(null);
    }
  };

  const update = (provider: string, patch: Partial<ProviderDraft>) =>
    setDrafts((prev) => ({ ...prev, [provider]: { ...prev[provider], ...patch } }));

  return (
    <section className={surface} data-testid="ai-provider-governance-panel">
      <h2 className="font-semibold">{t("Gouvernance des 4 fournisseurs IA", "4-provider AI governance")}</h2>
      <p className="mt-1 text-xs text-slate-500">
        {t(
          "Activez ou désactivez un fournisseur, ajustez sa priorité de basculement, ses modèles approuvés et son plafond. Les utilisateurs ne voient qu’Avenqo IA. Aucune clé API n’est affichée.",
          "Enable or disable a provider, adjust failover priority, approved models and cap. Users only see Avenqo AI. No API key is ever displayed.",
        )}
      </p>
      {error && <div className="mt-3"><Unavailable title={t("Non connecté", "Not connected")} body={error} /></div>}
      {savedMsg && <p className="mt-3 text-xs font-medium text-emerald-600 dark:text-emerald-400">{savedMsg}</p>}
      {rows && (
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          {rows.map((row) => {
            const draft = drafts[row.provider];
            if (!draft) return null;
            return (
              <article key={row.provider} className="rounded-xl border border-slate-200/80 p-4 dark:border-white/10" data-testid={`ai-provider-${row.provider}`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-semibold">{row.label}</p>
                  <div className="flex flex-wrap gap-1.5 text-[11px] font-semibold">
                    <span className={`rounded-full px-2 py-0.5 ${row.configured ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : "bg-amber-500/15 text-amber-700 dark:text-amber-300"}`}>
                      {row.configured ? t("Clé configurée", "Key configured") : t("Clé absente", "Key missing")}
                    </span>
                    <span className={`rounded-full px-2 py-0.5 ${row.circuit_status === "open" ? "bg-rose-500/15 text-rose-700 dark:text-rose-300" : "bg-slate-500/10 text-slate-600 dark:text-slate-300"}`}>
                      {row.circuit_status === "open" ? t("Circuit ouvert", "Circuit open") : t("Circuit fermé", "Circuit closed")}
                    </span>
                  </div>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">
                  {t("Modèle par défaut", "Default model")} : {row.default_model}
                  {row.last_error_category ? ` · ${t("Dernière erreur", "Last error")} : ${row.last_error_category}` : ""}
                </p>
                <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                  <label className="col-span-2 flex items-center gap-2 font-medium">
                    <input type="checkbox" checked={draft.enabled} onChange={(e) => update(row.provider, { enabled: e.target.checked })} />
                    {draft.enabled ? t("Actif dans le routage", "Active in routing") : t("Désactivé", "Disabled")}
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="text-slate-500">{t("Priorité (1 = premier)", "Priority (1 = first)")}</span>
                    <input type="number" min="1" max="1000" value={draft.priority_rank} onChange={(e) => update(row.provider, { priority_rank: e.target.value })} className="rounded-lg border border-slate-200 bg-transparent px-2 py-1 dark:border-white/15" />
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="text-slate-500">{t("Plafond mensuel USD", "Monthly USD cap")}</span>
                    <input type="number" min="0" step="0.5" value={draft.monthly_usd_cap} placeholder={t("Aucun", "None")} onChange={(e) => update(row.provider, { monthly_usd_cap: e.target.value })} className="rounded-lg border border-slate-200 bg-transparent px-2 py-1 dark:border-white/15" />
                  </label>
                  <label className="col-span-2 flex flex-col gap-1">
                    <span className="text-slate-500">{t("Modèles approuvés (vide = tous)", "Approved models (empty = all)")}</span>
                    <input type="text" value={draft.approved_models} onChange={(e) => update(row.provider, { approved_models: e.target.value })} className="rounded-lg border border-slate-200 bg-transparent px-2 py-1 dark:border-white/15" />
                  </label>
                </div>
                <button type="button" onClick={() => void save(row.provider)} disabled={saving === row.provider} className="mt-3 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50">
                  {saving === row.provider ? "…" : t("Enregistrer", "Save")}
                </button>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

const PERIODS: Period[] = ["today", "week", "month", "quarter", "year"];

export function BillingPanel({ data, locale, t, catalog }: { data: Overview; locale: string; t: Translate; catalog: ReactNode }) {
  const labels: Record<Period, string> = {
    today: t("Aujourd’hui", "Today"),
    week: t("Cette semaine", "This week"),
    month: t("Ce mois", "This month"),
    quarter: t("Ce trimestre", "This quarter"),
    year: t("Cette année", "This year"),
  };
  const connected = data.commercial_data_status === "connected";
  const testCollected = data.collections_by_classification?.test?.collected ?? [];
  const demoCollected = data.collections_by_classification?.demo?.collected ?? [];
  const internalCollected = data.collections_by_classification?.internal;
  return (
    <div className="space-y-6">
      <SectionHeader icon={<Wallet size={14} />} kicker="Platform Admin" title={t("Facturation et paiements", "Billing and payments")} body={t("Encaissements Stripe Live des entreprises classées commerciales, par devise. Aucune conversion. Les paiements test/démo/internes sont listés à part.", "Stripe Live collections from companies classified commercial, per currency. No conversion. Test/demo/internal payments are listed separately.")} badge={<ReadOnlyBadge t={t} />} />
      {!connected && <Unavailable title={t("Aucune entreprise commerciale classée", "No classified commercial company")} body={t("Sans cohorte commerciale, le revenu reste indisponible (pas un zéro inventé).", "Without a commercial cohort, revenue stays unavailable (not an invented zero).")} />}
      <section className={surface}>
        <h2 className="font-semibold">{t("Encaissements commerciaux par période", "Commercial collections by period")}</h2>
        <div className="relative mt-4 overflow-x-auto">
          <table aria-label={t("Encaissements par période", "Collections by period")} className="w-full text-left text-sm">
            <tbody className="divide-y divide-slate-100 dark:divide-white/[0.05]">
              {PERIODS.map((period) => (
                <tr key={period}>
                  <th scope="row" className="px-3 py-3 font-medium text-slate-600 dark:text-slate-300">{labels[period]}</th>
                  <td className="px-3 py-3 text-right font-semibold tabular-nums">{(data.collected_by_period[period] ?? []).length ? data.collected_by_period[period].map((amount) => amountLabel(amount, locale)).join(" · ") : (connected ? t("Zéro vérifié", "Verified zero") : t("Indisponible", "Unavailable"))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <article className={surface}><p className="text-xs font-medium text-slate-500">{t("Abonnements encaissés", "Subscription collections")}</p><div className="mt-3"><Amounts values={data.subscription_collections} locale={locale} empty={connected ? t("Zéro vérifié", "Verified zero") : "—"} /></div></article>
        <article className={surface}><p className="text-xs font-medium text-slate-500">{t("Packs de crédits", "Credit packs")}</p><div className="mt-3"><Amounts values={data.credit_pack_sales} locale={locale} empty={connected ? t("Zéro vérifié", "Verified zero") : "—"} /></div></article>
        <article className={surface}><p className="text-xs font-medium text-slate-500">{t("Paiements test (hors revenu)", "Test payments (ex-revenue)")}</p><div className="mt-3"><Amounts values={testCollected} locale={locale} empty={t("Aucun / indisponible", "None / unavailable")} /></div></article>
        <article className={surface}><p className="text-xs font-medium text-slate-500">{t("Paiements démo (hors revenu)", "Demo payments (ex-revenue)")}</p><div className="mt-3"><Amounts values={demoCollected} locale={locale} empty={t("Aucun / indisponible", "None / unavailable")} /></div></article>
        {internalCollected && <article className={surface}><p className="text-xs font-medium text-slate-500">{t("Paiements internes (hors revenu)", "Internal payments (ex-revenue)")}</p><div className="mt-3"><Amounts values={internalCollected.collected} locale={locale} empty={metricLabel(internalCollected.status, t, t("Aucun", "None"))} /></div></article>}
      </section>
      <section className="grid gap-4 sm:grid-cols-2">
        <article className={surface}><p className="text-xs font-medium text-slate-500">{t("Remboursements d’abonnements", "Subscription refunds")}</p><div className="mt-3"><Unavailable title={t("Non rapprochés", "Not reconciled")} body={t("Présentés séparément une fois rapprochés.", "Shown separately once reconciled.")} /></div></article>
        <article className={surface}><p className="text-xs font-medium text-slate-500">{t("Conversion de devises", "Currency conversion")}</p><div className="mt-3"><Unavailable title={t("Non effectuée", "Not performed")} body={t("Les devises restent séparées.", "Currencies stay separate.")} /></div></article>
      </section>
      <ProfitabilitySection locale={locale} t={t} />
      {catalog}
    </div>
  );
}

type ProfitabilityPayload = {
  revenue?: { mrr_status?: string };
  pnl?: Record<string, { status?: string; note?: string }>;
  cost_centers?: Array<{ product: string; status: string; note: string }>;
  vendor_invoice_checklist?: Array<{ vendor: string; scope: string; status: string; label: string }>;
  infrastructure_costs?: { status?: string };
  ai?: {
    credits_used?: number | null;
    estimated_provider_cost_usd?: string;
    invoice_status?: string;
    trial_ai_cost_usd_30d?: number | null;
    by_provider_30d?: Array<{ provider: string; provider_cost_usd?: number }>;
  };
  fx?: { usd_to_cad?: string };
  gross_margin?: { status?: string };
  break_even?: { status?: string };
  usage_alerts?: unknown[];
  deficit_companies?: { status?: string };
  candidate_policy?: { applied?: boolean };
  storage?: { status?: string; total_bytes_observed?: number };
  telephony?: { status?: string };
  companies?: Array<{
    company_id: string;
    company_name: string;
    plan: string;
    billing_status?: string;
    active_users?: number | null;
    ai_credits_used: number | null;
    included_monthly_credits: number | null;
    estimated_ai_provider_cost_usd: string | null;
    measured_ai_cost_usd_30d?: number | null;
    ai_cost_per_active_user_usd_30d?: number | null;
    storage_bytes: number | null;
  }>;
};

function statusLabel(value: string | undefined, t: Translate) {
  if (!value || value === "unavailable" || value === "unavailable_invoice_required") return t("Indisponible / facture requise", "Unavailable / invoice required");
  if (value === "stored" || value === "recorded") return t("Enregistré", "Stored");
  if (value === "metadata_observed") return t("Métadonnées observées", "Metadata observed");
  if (value === "zero") return t("Zéro vérifié", "Verified zero");
  if (value === "partial") return t("Partiel", "Partial");
  return value;
}

const SIM_PLANS = {
  base: { label: "Base", monthlyCad: 69.99, annualCad: 749.99, credits: 15_000, storageTb: 0.25, defaultOther: 5 },
  professional: { label: "Professional", monthlyCad: 199.99, annualCad: 2149.99, credits: 45_000, storageTb: 0.75, defaultOther: 15 },
  enterprise: { label: "Enterprise", monthlyCad: 449.99, annualCad: 4799.99, credits: 100_000, storageTb: 2.0, defaultOther: 30 },
} as const;

const SIM_STORAGE_PROVIDERS = {
  backblaze_b2: { label: "Backblaze B2 (6,95 USD/To)", usdPerTb: 6.95 },
  cloudflare_r2: { label: "Cloudflare R2 (18,50 USD/To)", usdPerTb: 18.5 },
  tigris: { label: "Tigris (20,00 USD/To)", usdPerTb: 20.0 },
} as const;

function EconomicSimulator2027({ locale, t }: { locale: string; t: Translate }) {
  const [planKey, setPlanKey] = useState<keyof typeof SIM_PLANS>("professional");
  const [interval, setInterval] = useState<"month" | "year">("year");
  const [storageProvider, setStorageProvider] = useState<keyof typeof SIM_STORAGE_PROVIDERS>("backblaze_b2");
  const [creditPct, setCreditPct] = useState(100);
  const [storagePct, setStoragePct] = useState(100);
  const [otherDirect, setOtherDirect] = useState<number>(SIM_PLANS.professional.defaultOther);
  const [shockPct, setShockPct] = useState(0);

  const plan = SIM_PLANS[planKey];
  const provider = SIM_STORAGE_PROVIDERS[storageProvider];
  const fxUsdCad = 1.4426;
  const costPerCreditUsd = 0.0003;
  const months = interval === "year" ? 12 : 1;
  const priceCad = interval === "year" ? plan.annualCad : plan.monthlyCad;
  const revEquiv = priceCad / months;
  const mult = 1 + shockPct / 100;
  const aiCad = plan.credits * (creditPct / 100) * costPerCreditUsd * fxUsdCad * mult;
  const storageCad = plan.storageTb * (storagePct / 100) * provider.usdPerTb * fxUsdCad * mult;
  const stripeEquivCad = (priceCad * 0.029 + 0.3) / months;
  const totalDirectCad = aiCad + storageCad + otherDirect * mult + stripeEquivCad;
  const marginCad = revEquiv - totalDirectCad;
  const marginPct = revEquiv > 0 ? (marginCad / revEquiv) * 100 : 0;
  const meets70 = marginPct >= 70;
  const meets80 = marginPct >= 80;
  const fmt = (n: number) =>
    new Intl.NumberFormat(locale.startsWith("fr") ? "fr-CA" : "en-CA", {
      style: "currency",
      currency: "CAD",
    }).format(n);

  return (
    <section
      className="mt-6 rounded-2xl border border-cyan-500/25 bg-[#081221] p-5 text-white shadow-lg sm:p-6"
      aria-label={t("Simulateur économique AVENQO 2027", "AVENQO 2027 Economic Simulator")}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-bold tracking-tight">
          {t("Simulateur économique AVENQO 2027", "AVENQO 2027 Economic Simulator")}
        </h3>
        <span className="rounded-full border border-amber-400/35 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-amber-200">
          {t("Simulation — hors factures vérifiées", "Simulation — not verified invoices")}
        </span>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        {(Object.keys(SIM_PLANS) as Array<keyof typeof SIM_PLANS>).map((k) => (
          <button
            key={k}
            type="button"
            onClick={() => {
              setPlanKey(k);
              setOtherDirect(SIM_PLANS[k].defaultOther);
            }}
            className={`rounded-full px-3 py-1 text-xs font-semibold transition ${
              planKey === k ? "bg-blue-600 text-white" : "border border-white/15 bg-white/5 text-slate-300"
            }`}
          >
            {SIM_PLANS[k].label}
          </button>
        ))}
        <div className="ml-auto flex gap-1 rounded-full border border-white/10 bg-white/5 p-0.5">
          {(["month", "year"] as const).map((i) => (
            <button
              key={i}
              type="button"
              onClick={() => setInterval(i)}
              className={`rounded-full px-3 py-1 text-xs font-semibold ${interval === i ? "bg-cyan-500/25 text-cyan-200" : "text-slate-400"}`}
            >
              {i === "month" ? t("Mensuel", "Monthly") : t("Annuel", "Annual")}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap gap-2">
        {(Object.keys(SIM_STORAGE_PROVIDERS) as Array<keyof typeof SIM_STORAGE_PROVIDERS>).map((sp) => (
          <button
            key={sp}
            type="button"
            onClick={() => setStorageProvider(sp)}
            className={`rounded-lg px-2.5 py-1 text-[11px] font-medium transition ${
              storageProvider === sp ? "border border-cyan-400/50 bg-cyan-500/20 text-cyan-100" : "border border-white/10 bg-white/[0.03] text-slate-300"
            }`}
          >
            {SIM_STORAGE_PROVIDERS[sp].label}
          </button>
        ))}
      </div>

      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <label className="text-xs">
          <div className="flex justify-between"><span>{t("Consommation des crédits IA", "AI credit utilization")}</span><span className="font-mono font-bold">{creditPct} %</span></div>
          <input type="range" min={0} max={100} value={creditPct} onChange={(e) => setCreditPct(Number(e.target.value))} className="mt-1 w-full accent-cyan-400" />
        </label>
        <label className="text-xs">
          <div className="flex justify-between"><span>{t("Utilisation du stockage", "Storage utilization")}</span><span className="font-mono font-bold">{storagePct} %</span></div>
          <input type="range" min={0} max={100} value={storagePct} onChange={(e) => setStoragePct(Number(e.target.value))} className="mt-1 w-full accent-cyan-400" />
        </label>
        <label className="text-xs">
          <div className="flex justify-between"><span>{t("Autres coûts directs par entreprise", "Other direct costs per company")}</span><span className="font-mono font-bold">{otherDirect} $/mois</span></div>
          <input type="range" min={0} max={100} value={otherDirect} onChange={(e) => setOtherDirect(Number(e.target.value))} className="mt-1 w-full accent-cyan-400" />
        </label>
        <label className="text-xs">
          <div className="flex justify-between"><span>{t("Augmentation des coûts fournisseurs", "Provider cost shock")}</span><span className="font-mono font-bold">+{shockPct} %</span></div>
          <input type="range" min={0} max={50} value={shockPct} onChange={(e) => setShockPct(Number(e.target.value))} className="mt-1 w-full accent-cyan-400" />
        </label>
      </div>

      <div className="mt-5 grid grid-cols-2 gap-4 border-t border-white/10 pt-4 sm:grid-cols-4">
        <div><p className="text-[11px] text-slate-400">{t("Revenu mensuel équivalent", "Monthly equiv. revenue")}</p><p className="mt-1 text-lg font-bold tabular-nums">{fmt(revEquiv)}</p></div>
        <div><p className="text-[11px] text-slate-400">{t("Coût direct total", "Total direct cost")}</p><p className="mt-1 text-lg font-bold tabular-nums text-amber-200">{fmt(totalDirectCad)}</p></div>
        <div><p className="text-[11px] text-slate-400">{t("Marge brute ($)", "Gross margin ($)")}</p><p className={`mt-1 text-lg font-bold tabular-nums ${meets70 ? "text-emerald-300" : "text-rose-300"}`}>{fmt(marginCad)}</p></div>
        <div><p className="text-[11px] text-slate-400">{t("Taux de marge brute", "Gross margin %")}</p><p className={`mt-1 text-lg font-bold tabular-nums ${meets70 ? "text-emerald-300" : "text-rose-300"}`}>{marginPct.toFixed(1)} %</p></div>
      </div>

      <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-white/15">
        <div
          className={`h-full transition-all ${meets80 ? "bg-emerald-400" : meets70 ? "bg-emerald-500" : "bg-rose-500"}`}
          style={{ width: `${Math.max(0, Math.min(100, marginPct))}%` }}
        />
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <span className={`rounded-full px-2.5 py-0.5 font-semibold ${meets80 ? "bg-emerald-500/20 text-emerald-200" : meets70 ? "bg-emerald-500/15 text-emerald-300" : "bg-rose-500/20 text-rose-200"}`}>
          {meets80
            ? t("Cible optimale 80–85 % atteinte dans cette simulation", "Optimal 80–85% target met in this simulation")
            : meets70
              ? t("Objectif minimal de 70 % atteint dans cette simulation", "Minimum 70% target met in this simulation")
              : t("Sous le seuil minimal de 70 % dans cette simulation", "Below the 70% minimum threshold in this simulation")}
        </span>
        <span className="text-slate-400">
          {t("Hypothèses : 0,00030 USD/crédit · 1,4426 CAD/USD · Stripe 2,9 % + 0,30 $. Pas des factures vérifiées.", "Assumptions: 0.00030 USD/credit · 1.4426 CAD/USD · Stripe 2.9% + $0.30. Not verified invoices.")}
        </span>
      </div>
    </section>
  );
}

function InvoiceImportPanel({ t, onImported }: { t: Translate; onImported: () => void }) {
  const [period, setPeriod] = useState(() => new Date().toISOString().slice(0, 7));
  const [provider, setProvider] = useState("OpenAI");
  const [productCenter, setProductCenter] = useState("AVENQO");
  const [currency, setCurrency] = useState("USD");
  const [amountMajor, setAmountMajor] = useState("");
  const [invoiceRef, setInvoiceRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const vendors = [
    "OpenAI", "Anthropic", "Google Gemini", "xAI", "Railway", "Render",
    "Vercel", "Stripe", "Resend", "Telnyx", "Retell AI", "GitHub", "Backblaze B2 / Tigris",
  ];
  const centers = ["AVENQO", "FISQORA", "JAVENO", "PMC AI ENGINEERING"];

  const submitSingle = async () => {
    const parsed = Number(amountMajor.replace(",", "."));
    if (!Number.isFinite(parsed) || parsed < 0) {
      setErr(t("Montant invalide.", "Invalid amount."));
      return;
    }
    setBusy(true);
    setMsg(null);
    setErr(null);
    try {
      const res = await apiFetch("/api/v1/platform/infrastructure-costs/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          entries: [{
            period,
            provider,
            category: "vendor_invoice",
            currency,
            amount_minor: Math.round(parsed * 100),
            product_center: productCenter,
            invoice_reference: invoiceRef || null,
            note: null,
          }],
        }),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        throw new Error(typeof d.detail === "string" ? d.detail : t("Import refusé (rôle FINANCE requis).", "Import refused (FINANCE role required)."));
      }
      setMsg(t("Facture enregistrée avec traçabilité.", "Invoice recorded with audit trail."));
      setAmountMajor("");
      setInvoiceRef("");
      onImported();
    } catch (e) {
      setErr(e instanceof Error ? e.message : t("Erreur d'import.", "Import error."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-5 rounded-xl border border-slate-200 bg-slate-50/70 p-4 dark:border-white/10 dark:bg-white/[0.02]" data-testid="vendor-invoice-import-panel">
      <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300">
        {t("Importer une facture fournisseur réelle (13 fournisseurs)", "Import verified vendor invoice (13 vendors)")}
      </h3>
      <div className="mt-3 grid gap-2 sm:grid-cols-6 text-xs">
        <input type="month" value={period} onChange={(e) => setPeriod(e.target.value)} className="rounded-lg border border-slate-200 bg-transparent px-2 py-1.5 dark:border-white/15" />
        <select value={provider} onChange={(e) => setProvider(e.target.value)} className="rounded-lg border border-slate-200 bg-slate-900/0 px-2 py-1.5 dark:border-white/15 dark:bg-slate-900">
          {vendors.map((v) => <option key={v} value={v}>{v}</option>)}
        </select>
        <select value={productCenter} onChange={(e) => setProductCenter(e.target.value)} className="rounded-lg border border-slate-200 bg-slate-900/0 px-2 py-1.5 dark:border-white/15 dark:bg-slate-900">
          {centers.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <select value={currency} onChange={(e) => setCurrency(e.target.value)} className="rounded-lg border border-slate-200 bg-slate-900/0 px-2 py-1.5 dark:border-white/15 dark:bg-slate-900">
          <option value="USD">USD</option>
          <option value="CAD">CAD</option>
        </select>
        <input type="text" placeholder={t("Montant (ex. 42.50)", "Amount (e.g. 42.50)")} value={amountMajor} onChange={(e) => setAmountMajor(e.target.value)} className="rounded-lg border border-slate-200 bg-transparent px-2 py-1.5 dark:border-white/15" />
        <input type="text" placeholder={t("Réf. facture", "Invoice ref.")} value={invoiceRef} onChange={(e) => setInvoiceRef(e.target.value)} className="rounded-lg border border-slate-200 bg-transparent px-2 py-1.5 dark:border-white/15" />
      </div>
      <div className="mt-2 flex items-center gap-3">
        <button type="button" disabled={busy} onClick={() => void submitSingle()} className="rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50">
          {busy ? "…" : t("Enregistrer la facture", "Record invoice")}
        </button>
        {msg && <span className="text-xs text-emerald-600 dark:text-emerald-400">{msg}</span>}
        {err && <span className="text-xs text-rose-600 dark:text-rose-400">{err}</span>}
      </div>
    </div>
  );
}

function ProfitabilitySection({ locale, t }: { locale: string; t: Translate }) {
  const [payload, setPayload] = useState<ProfitabilityPayload | null>(null);
  const [error, setError] = useState("");
  const [reloadTick, setReloadTick] = useState(0);
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const response = await apiFetch("/api/v1/platform/profitability", { cache: "no-store" });
        if (!response.ok) throw new Error("profitability_unavailable");
        const body = await response.json() as ProfitabilityPayload;
        if (!cancelled) setPayload(body);
      } catch {
        if (!cancelled) setError(t("La rentabilité mesurée est indisponible.", "Measured profitability is unavailable."));
      }
    })();
    return () => { cancelled = true; };
  }, [locale, t, reloadTick]);

  return (
    <section className={surface} aria-label={t("Rentabilité SaaS", "SaaS profitability")}>
      <h2 className="font-semibold">{t("Rentabilité SaaS & Intelligence Financière", "SaaS Profitability & Financial Intelligence")}</h2>
      <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">
        {t("Agrégats plateforme uniquement. Aucun document, conversation ou donnée métier d’entreprise n’est lu. Un coût absent reste indisponible, jamais un zéro inventé.", "Platform aggregates only. No company document, conversation, or business record is read. A missing cost stays unavailable, never an invented zero.")}
      </p>
      {error && <p className="mt-3 text-sm text-amber-700 dark:text-amber-300">{error}</p>}
      {payload && (
        <>
          <div className="mt-4 space-y-1">
            <Row label={t("MRR Live", "Live MRR")} value={statusLabel(payload.revenue?.mrr_status, t)} />
            <Row label={t("Coûts directs (COGS)", "Direct COGS")} value={statusLabel(payload.pnl?.direct_cogs?.status, t)} />
            <Row label={t("Marge brute", "Gross margin")} value={statusLabel(payload.pnl?.gross_margin?.status ?? payload.gross_margin?.status, t)} />
            <Row label={t("Charges d’exploitation (OPEX)", "Operating expenses (OPEX)")} value={statusLabel(payload.pnl?.opex?.status, t)} />
            <Row label={t("Résultat d’exploitation (EBIT)", "Operating income (EBIT)")} value={statusLabel(payload.pnl?.operating_income_ebit?.status, t)} />
            <Row label={t("Résultat net", "Net income")} value={statusLabel(payload.pnl?.net_income?.status, t)} />
            <Row label={t("Crédits IA consommés", "AI credits used")} value={payload.ai?.credits_used == null ? t("Indisponible", "Unavailable") : String(payload.ai.credits_used)} />
            <Row label={t("Coût IA estimé (conversion configurée)", "Estimated AI cost (configured conversion)")} value={payload.ai?.estimated_provider_cost_usd ?? t("Indisponible", "Unavailable")} />
            <Row label={t("Facture fournisseur IA", "AI provider invoice")} value={statusLabel(payload.ai?.invoice_status, t)} />
            <Row label={t("Stockage observé (métadonnées)", "Observed storage (metadata)")} value={payload.storage?.total_bytes_observed ? formatStorageBytes(payload.storage.total_bytes_observed, locale) : statusLabel(payload.storage?.status, t)} />
            <Row label={t("Téléphonie", "Telephony")} value={statusLabel(payload.telephony?.status, t)} />
            <Row label={t("Seuil de rentabilité", "Break-even")} value={statusLabel(payload.break_even?.status, t)} />
            <Row label={t("Alertes de consommation (≥ 70 %)", "Usage alerts (≥ 70%)")} value={String(payload.usage_alerts?.length ?? 0)} />
          </div>

          {payload.cost_centers && payload.cost_centers.length > 0 && (
            <div className="mt-5 border-t border-slate-200 pt-4 dark:border-white/[0.06]">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">{t("Centres de coûts par produit", "Product cost centers")}</h3>
              <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {payload.cost_centers.map((cc) => (
                  <div key={cc.product} className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs dark:border-white/10 dark:bg-white/[0.02]">
                    <p className="font-bold">{cc.product}</p>
                    <p className="mt-1 text-slate-500 dark:text-slate-400">{statusLabel(cc.status, t)}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
          <InvoiceImportPanel t={t} onImported={() => setReloadTick((n) => n + 1)} />
        </>
      )}
      <EconomicSimulator2027 locale={locale} t={t} />
    </section>
  );
}

export function UnavailableSection({ view, t }: { view: "support" | "incidents"; t: Translate }) {
  const config = view === "support"
    ? {
        icon: <LifeBuoy size={14} />,
        title: t("Support", "Support"),
        body: t("Demandes de support des entreprises clientes.", "Support requests from client companies."),
        reason: t("Aucune source de tickets n’a encore passé la revue de confidentialité plateforme. Les conversations clients ne sont pas lues depuis cet espace.", "No ticket source has passed the platform privacy review yet. Customer conversations are not read from this space."),
      }
    : {
        icon: <AlertTriangle size={14} />,
        title: t("Incidents", "Incidents"),
        body: t("Incidents de disponibilité et de sécurité de la plateforme.", "Platform availability and security incidents."),
        reason: t("Aucun registre d’incidents n’est connecté. Aucun incident n’est simulé.", "No incident register is connected. No incident is simulated."),
      };
  return (
    <div className="space-y-6">
      <SectionHeader icon={config.icon} kicker={t("Opérations", "Operations")} title={config.title} body={config.body} />
      <section className={surface}>
        <Unavailable title={t("Source non connectée", "Source not connected")} body={config.reason} />
      </section>
    </div>
  );
}

export function InfrastructurePanel({ data, locale, t }: { data: Overview; locale: string; t: Translate }) {
  const dateTime = (value: string | null) => value ? new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value)) : t("Non enregistrée", "Not recorded");
  return (
    <div className="space-y-6">
      <SectionHeader icon={<Server size={14} />} kicker={t("Opérations", "Operations")} title={t("Infrastructure", "Infrastructure")} body={t("Mesures réellement disponibles côté plateforme. Les mesures absentes restent marquées comme non mesurées.", "Measurements actually available to the platform. Missing measurements stay marked as not measured.")} />
      <section className="grid gap-4 lg:grid-cols-2">
        <article className={surface}>
          <div className="mb-2 flex items-center gap-2 font-semibold"><Database size={16} />{t("Santé", "Health")}</div>
          <Row label={t("Base de données", "Database")} value={data.infrastructure.database === "reachable" ? t("Accessible", "Reachable") : t("Indisponible", "Unavailable")} tone={data.infrastructure.database === "reachable" ? "positive" : "muted"} />
          <Row label={t("Fournisseurs IA", "AI providers")} value={t("Non mesurés", "Not measured")} tone="muted" />
          <Row label="Voice" value={t("Non mesuré", "Not measured")} tone="muted" />
        </article>
        <article className={surface}>
          <div className="mb-2 flex items-center gap-2 font-semibold"><Settings size={16} />{t("Synchronisation", "Synchronization")}</div>
          <Row label={t("Données générées", "Data generated")} value={dateTime(data.generated_at)} />
          <Row label={t("Dernière réconciliation horaire", "Last hourly reconciliation")} value={dateTime(data.last_reconciliation_at)} />
          <Row label={t("Entreprises inventoriées", "Companies inventoried")} value={compactNumber(data.companies_count, locale)} />
        </article>
      </section>
      <section className={surface}>
        <h2 className="font-semibold">{t("Coûts d’infrastructure", "Infrastructure costs")}</h2>
        {data.statistics?.infrastructure_costs.status === "stored" ? (
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <div><p className="text-xs text-slate-500">{t("Mois courant", "Current month")}</p><Amounts values={data.statistics.infrastructure_costs.current_month ?? []} locale={locale} empty={t("Aucune entrée ce mois", "No entry this month")} /></div>
            <div><p className="text-xs text-slate-500">{t("12 derniers mois", "Trailing 12 months")}</p><Amounts values={data.statistics.infrastructure_costs.trailing_12_months ?? []} locale={locale} empty="—" /></div>
            <p className="text-xs text-slate-500 sm:col-span-2">{t("Saisis par la Finance (append-only, audités). Aucun coût n’est estimé.", "Recorded by Finance (append-only, audited). No cost is estimated.")}</p>
          </div>
        ) : (
          <div className="mt-3"><Unavailable title={t("Aucun coût saisi", "No cost recorded")} body={t("Ajoutez une facture fournisseur ci-dessous (Railway, Render, S3, Vercel) pour calculer les marges réelles.", "Add a vendor invoice below (Railway, Render, S3, Vercel) to compute real margins.")} /></div>
        )}
        <InfraCostEntryForm locale={locale} t={t} />
      </section>
      <ConnectorMatrixPanel />
    </div>
  );
}

function InfraCostEntryForm({ locale, t }: { locale: string; t: Translate }) {
  const now = new Date();
  const defaultPeriod = `${now.getUTCFullYear()}-${String(now.getUTCMonth() + 1).padStart(2, "0")}`;
  const [period, setPeriod] = useState(defaultPeriod);
  const [provider, setProvider] = useState("Railway");
  const [category, setCategory] = useState("Hosting");
  const [currency, setCurrency] = useState("USD");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; msg: string } | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const num = Number(String(amount).replace(",", "."));
    if (!Number.isFinite(num) || num < 0) {
      setFeedback({ ok: false, msg: t("Montant invalide.", "Invalid amount.") });
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      const res = await apiFetch("/api/v1/platform/infrastructure-costs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          period,
          provider: provider.trim(),
          category: category.trim(),
          currency: currency.trim().toUpperCase(),
          amount_minor: Math.round(num * 100),
          note: note.trim() || null,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => null);
        setFeedback({ ok: false, msg: err?.detail || t("Échec de l’enregistrement (rôle Finance requis).", "Save failed (Finance role required).") });
        return;
      }
      setAmount("");
      setNote("");
      setFeedback({ ok: true, msg: t(`Coût ${provider} enregistré pour ${period}. Actualisez pour voir les totaux.`, `Recorded ${provider} cost for ${period}. Refresh to update totals.`) });
    } catch {
      setFeedback({ ok: false, msg: t("Erreur réseau.", "Network error.") });
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="mt-5 grid gap-3 border-t border-slate-200 pt-4 dark:border-white/[0.06] sm:grid-cols-2 lg:grid-cols-6">
      <input value={period} onChange={(e) => setPeriod(e.target.value)} placeholder="YYYY-MM" aria-label={t("Période", "Period")} className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-xs dark:border-white/10" required pattern="\d{4}-(0[1-9]|1[0-2])" />
      <input value={provider} onChange={(e) => setProvider(e.target.value)} placeholder="Fournisseur" aria-label={t("Fournisseur", "Provider")} className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-xs dark:border-white/10" required />
      <input value={category} onChange={(e) => setCategory(e.target.value)} placeholder="Catégorie" aria-label={t("Catégorie", "Category")} className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-xs dark:border-white/10" required />
      <select value={currency} onChange={(e) => setCurrency(e.target.value)} aria-label={t("Devise", "Currency")} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-white/10 dark:bg-[#0b192a]">
        <option value="USD">USD</option>
        <option value="CAD">CAD</option>
        <option value="EUR">EUR</option>
      </select>
      <input value={amount} onChange={(e) => setAmount(e.target.value)} placeholder={locale.startsWith("fr") ? "Montant (ex: 24,50)" : "Amount (e.g. 24.50)"} aria-label={t("Montant", "Amount")} className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-xs dark:border-white/10" required />
      <button type="submit" disabled={busy} className="rounded-xl bg-[#0076FF] px-3 py-2 text-xs font-bold text-white transition hover:bg-blue-500 disabled:opacity-60">
        {busy ? t("Enregistrement…", "Saving…") : t("Ajouter un coût", "Record cost")}
      </button>
      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("Référence facture (facultatif)", "Invoice note (optional)")} className="rounded-xl border border-slate-200 bg-transparent px-3 py-2 text-xs dark:border-white/10 sm:col-span-2 lg:col-span-6" maxLength={240} />
      {feedback && (
        <p className={`text-xs font-semibold sm:col-span-2 lg:col-span-6 ${feedback.ok ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"}`}>
          {feedback.msg}
        </p>
      )}
    </form>
  );
}

export function SecurityPanel({ data, t }: { data: Overview; t: Translate }) {
  const [events, setEvents] = useState<Array<{ id?: string; action?: string; created_at?: string; actor_user_id?: string | null; company_id?: string | null; details?: Record<string, unknown> | null }>>([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  useEffect(() => {
    let active = true;
    apiFetch("/api/v1/ceo/security-audit")
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const json = await res.json();
        if (active) setEvents(Array.isArray(json?.events) ? json.events : []);
      })
      .catch((e) => {
        if (active) setErr(String(e?.message || "unavailable"));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, []);

  return (
    <div className="space-y-6">
      <SectionHeader icon={<ShieldCheck size={14} />} kicker={t("Opérations", "Operations")} title={t("Sécurité", "Security")} body={t("Garanties appliquées par le serveur à cet espace Super Admin.", "Guarantees the server enforces for this Super Admin space.")} />
      <section className="grid gap-4 lg:grid-cols-2">
        <article className={surface}>
          <h2 className="mb-2 font-semibold">{t("Périmètre des données", "Data scope")}</h2>
          <Row label={t("Portée de la réponse", "Response scope")} value={data.scope === "platform_metadata_only" ? t("Métadonnées SaaS uniquement", "SaaS metadata only") : "—"} tone="positive" />
          <Row label={t("Accès aux données métier", "Business data access")} value={data.business_access ? t("Ouvert", "Open") : t("Refusé", "Denied")} tone="positive" />
          <Row label={t("Usurpation d’identité client", "Customer impersonation")} value={data.impersonation ? t("Possible", "Possible") : t("Impossible", "Impossible")} tone="positive" />
          <Row label={t("Suppression d’entreprise", "Company deletion")} value={t("Refusée par le serveur", "Refused by the server")} tone="positive" />
        </article>
        <article className={surface}>
          <h2 className="mb-2 font-semibold">{t("Contrôles", "Controls")}</h2>
          <p className="text-sm leading-6 text-slate-600 dark:text-slate-300">{t("Rôle PostgreSQL dédié sans contournement RLS, liste fermée de routes plateforme, aucun accès aux courriels, documents, comptabilité, CRM ou contenus IA des clients.", "Dedicated PostgreSQL role without RLS bypass, closed list of platform routes, no access to customer emails, documents, accounting, CRM or AI content.")}</p>
          <p className="mt-3 text-xs text-slate-500">{t("CrowdStrike Falcon : en attente de licence (FALCON_CLIENT_ID).", "CrowdStrike Falcon: awaiting license (FALCON_CLIENT_ID).")}</p>
        </article>
      </section>
      <section className={surface}>
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="font-semibold">{t("Journal d’audit plateforme", "Platform audit log")}</h2>
          <span className="rounded-full bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-bold text-emerald-700 dark:text-emerald-300">
            {loading ? "…" : `${events.length} ${t("événements récents", "recent events")}`}
          </span>
        </div>
        {loading && <p className="text-sm text-slate-500">{t("Chargement du journal d’audit…", "Loading audit log…")}</p>}
        {!loading && err && <Unavailable title={t("Journal indisponible", "Audit log unavailable")} body={err} />}
        {!loading && !err && events.length === 0 && <p className="text-sm text-slate-500">{t("Aucun événement enregistré.", "No events recorded.")}</p>}
        {!loading && !err && events.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-xs">
              <thead className="text-[11px] uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-3 py-2">{t("Date (UTC)", "Date (UTC)")}</th>
                  <th className="px-3 py-2">{t("Action", "Action")}</th>
                  <th className="px-3 py-2">{t("Organisation", "Organization")}</th>
                  <th className="px-3 py-2">{t("Acteur", "Actor")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-white/[0.05]">
                {events.slice(0, 25).map((ev, idx) => (
                  <tr key={ev.id ?? idx}>
                    <td className="px-3 py-2 font-mono text-slate-500">{ev.created_at ? ev.created_at.replace("T", " ").slice(0, 19) : "—"}</td>
                    <td className="px-3 py-2 font-semibold">{ev.action || "—"}</td>
                    <td className="px-3 py-2 font-mono text-slate-500">{ev.company_id ? String(ev.company_id).slice(0, 8) : "—"}</td>
                    <td className="px-3 py-2 font-mono text-slate-500">{ev.actor_user_id ? String(ev.actor_user_id).slice(0, 8) : "system"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export function ReportsPanel({ data, locale, t, statistics }: { data: Overview; locale: string; t: Translate; statistics?: ReactNode }) {
  return (
    <div className="space-y-6">
      <SectionHeader icon={<BarChart3 size={14} />} kicker={t("Opérations", "Operations")} title={t("Rapports", "Reports")} body={t("Agrégats SaaS calculés sur les entreprises classées commerciales.", "SaaS aggregates computed over companies classified commercial.")} badge={<ReadOnlyBadge t={t} />} />
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {(["commercial", "test", "demo", "internal", "to_verify"] as const).map((key) => (
          <Stat key={key} label={key} value={compactNumber(data.company_classifications[key] ?? 0, locale)} sub={t("Entreprises", "Companies")} />
        ))}
      </section>
      <section className="grid gap-4 lg:grid-cols-3">
        <article className={surface}><h2 className="mb-4 font-semibold">{t("Plans", "Plans")}</h2><CountList entries={sortedEntries(data.commercial_plans)} empty={t("Aucune entreprise commerciale", "No commercial company")} locale={locale} /></article>
        <article className={surface}><h2 className="mb-4 font-semibold">{t("Pays", "Countries")}</h2><CountList entries={sortedEntries(data.commercial_countries)} empty={t("Aucune entreprise commerciale", "No commercial company")} locale={locale} /></article>
        <article className={surface}><h2 className="mb-4 font-semibold">{t("Secteurs", "Sectors")}</h2><CountList entries={sortedEntries(data.commercial_sectors)} empty={t("Aucune entreprise commerciale", "No commercial company")} locale={locale} /></article>
      </section>
      {statistics ?? (
        <section className={surface}>
          <h2 className="font-semibold">{t("Rapports exportables", "Exportable reports")}</h2>
          <div className="mt-3"><Unavailable title={t("Non connectés", "Not connected")} body={t("Les statistiques détaillées sont indisponibles.", "Detailed statistics are unavailable.")} /></div>
        </section>
      )}
    </div>
  );
}

export function SettingsPanel({ locale, t, themeControl }: { locale: string; t: Translate; themeControl: ReactNode }) {
  return (
    <div className="space-y-6">
      <SectionHeader icon={<Settings size={14} />} kicker={t("Opérations", "Operations")} title={t("Paramètres admin", "Admin settings")} body={t("Réglages de cet espace. Les forfaits, prix et crédits ne sont pas modifiables ici.", "Settings for this space. Plans, prices and credits cannot be changed here.")} />
      <section className="grid gap-4 lg:grid-cols-2">
        <article className={surface}>
          <h2 className="mb-2 font-semibold">{t("Affichage", "Display")}</h2>
          <Row label={t("Langue", "Language")} value={locale} />
          <div className="flex items-center justify-between gap-4 border-t border-slate-100 py-3 text-sm dark:border-white/[0.05]"><span className="text-slate-500 dark:text-slate-400">{t("Mode clair/sombre", "Light/dark mode")}</span>{themeControl}</div>
          <p className="pt-2 text-xs text-slate-500 dark:text-slate-400">{t("Le catalogue premium (30 thèmes) est ci-dessous — ce n’est pas un simple basculeur.", "The premium catalog (30 themes) is below — this is not a simple toggle.")}</p>
        </article>
        <article className={surface}>
          <h2 className="mb-2 font-semibold">{t("Règles plateforme", "Platform rules")}</h2>
          <Row label={t("Catalogue commercial", "Commercial catalog")} value={t("Verrouillé (payments/plans.py)", "Locked (payments/plans.py)")} />
          <Row label={t("Actualisation des métriques", "Metrics refresh")} value={t("Horaire", "Hourly")} />
          <Row label={t("Notifications d’abonnement", "Subscription notifications")} value={t("Toutes les 15 s", "Every 15 s")} />
          <Row label={t("Classification des entreprises", "Company classification")} value={t("Explicite, auditée", "Explicit, audited")} />
        </article>
      </section>
      <StatisticsPreferencesCard t={t} />
      <section className={surface}>
        <ThemeCatalogExplorer />
      </section>
      <p className="flex items-center gap-2 text-xs text-slate-500"><CircleDollarSign size={14} />{t("Aucun prix n’est modifié depuis cet espace.", "No price is changed from this space.")}</p>
    </div>
  );
}
