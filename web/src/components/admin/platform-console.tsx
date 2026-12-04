"use client";

import { useCallback, useEffect, useState } from "react";
import { ShieldCheck, Building2, CreditCard, Globe, Sparkles, LockKeyhole, RefreshCw } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { ThemeToggle } from "@/components/theme-toggle";

interface Overview {
  companies_count: number; active_subscriptions: number; ai_credits_used: number; ai_credits_period: string;
  countries: Record<string, number>; sectors: Record<string, number>;
  avenqo_collected_revenue: { currency: string; amount_minor: number }[];
  companies: { id: string; name: string; country: string; sector: string; plan: string }[];
}

export function PlatformConsole() {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const t = (a: string, b: string) => fr ? a : b;
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(true);
  const reload = useCallback(async () => {
    setLoading(true); setError(false);
    try {
      const response = await apiFetch("/api/v1/platform/overview", { cache: "no-store" });
      setData(await response.json());
    } catch { setData(null); setError(true); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void reload(); }, [reload]);
  const number = (value: number) => new Intl.NumberFormat(fr ? "fr-CA" : "en-CA").format(value);
  const money = (currency: string, minor: number) => {
    const format = new Intl.NumberFormat(fr ? "fr-CA" : "en-CA", { style: "currency", currency });
    return format.format(minor / 10 ** (format.resolvedOptions().maximumFractionDigits ?? 2));
  };
  const cards = data ? [
    { label: t("Entreprises abonnées", "Subscriber companies"), value: data.companies_count, Icon: Building2 },
    { label: t("Abonnements actifs et essais", "Active subscriptions and trials"), value: data.active_subscriptions, Icon: CreditCard },
    { label: t("Pays représentés", "Countries represented"), value: Object.keys(data.countries).length, Icon: Globe },
    { label: t("Crédits IA consommés", "AI credits consumed"), value: data.ai_credits_used, Icon: Sparkles },
  ] : [];
  return <main className="min-h-screen bg-slate-50 text-slate-950 dark:bg-slate-950 dark:text-slate-100">
    <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 bg-white/95 px-6 py-4 backdrop-blur dark:border-slate-800 dark:bg-slate-950/95">
      <div className="flex items-center gap-3"><ShieldCheck className="text-blue-500" size={32}/><div><p className="text-xl font-bold">AVENQO · Platform Admin</p><p className="text-sm text-slate-500">PMC Solutions AI Inc.</p></div></div>
      <div className="flex items-center gap-4"><ThemeToggle/><button disabled={loading} onClick={() => void reload()} className="rounded-xl border border-slate-300 p-3 dark:border-slate-700" aria-label={t("Actualiser", "Refresh")}><RefreshCw size={18}/></button><button className="text-sm underline" onClick={async () => { try { await apiFetch("/api/v1/auth/logout", { method: "POST" }); window.location.assign("/login"); } catch { setError(true); } }}>{t("Déconnexion", "Sign out")}</button></div>
    </header>
    <div className="mx-auto max-w-7xl space-y-8 px-5 py-10 sm:px-8">
      <div><p className="mb-2 text-sm font-semibold uppercase tracking-widest text-blue-600 dark:text-blue-400">{t("Administration SaaS", "SaaS administration")}</p><h1 className="text-3xl font-bold sm:text-4xl">{t("Votre plateforme, en toute confidentialité", "Your platform, with tenant privacy")}</h1><p className="mt-3 text-slate-600 dark:text-slate-400">{t("Abonnements AVENQO et métadonnées administratives des entreprises.", "AVENQO subscriptions and administrative company metadata.")}</p></div>
      <section className="flex gap-3 rounded-2xl border border-emerald-300 bg-emerald-50 p-5 dark:border-emerald-900 dark:bg-emerald-950/30"><LockKeyhole className="shrink-0 text-emerald-600"/><p>{t("Les données métier des clients sont privées. Cet espace ne permet ni de les consulter ni de prendre leur identité.", "Customer business data is private. This space cannot access it or impersonate a customer.")}</p></section>
      {loading && <p role="status">{t("Chargement des données administratives…", "Loading administrative data…")}</p>}
      {error && <p role="alert" className="rounded-xl border border-red-300 p-4">{t("Les données sont indisponibles. Réessayez avec Actualiser.", "Data is unavailable. Please try Refresh.")}</p>}
      {data && <>
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{cards.map(({ label, value, Icon }) => <article key={label} className="rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900"><Icon className="mb-5 text-blue-500"/><p className="text-sm text-slate-500 dark:text-slate-400">{label}</p><p className="mt-2 text-3xl font-bold">{number(value)}</p></article>)}</section>
        <p className="text-sm text-slate-500">{t("Période des crédits IA", "AI credit period")} : {data.ai_credits_period}</p>
        <section className="rounded-2xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900"><h2 className="text-xl font-semibold">{t("Revenus encaissés par AVENQO", "Revenue collected by AVENQO")}</h2>{data.avenqo_collected_revenue.length ? data.avenqo_collected_revenue.map(row => <p className="mt-3 text-2xl" key={row.currency}>{money(row.currency, row.amount_minor)}</p>) : <p className="mt-3 text-slate-500">{t("Aucun paiement d’abonnement enregistré.", "No subscription payments recorded.")}</p>}</section>
        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900"><h2 className="p-6 text-xl font-semibold">{t("Comptes entreprises", "Company accounts")}</h2><div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="bg-slate-100 dark:bg-slate-800"><tr>{[t("Entreprise", "Company"), t("Pays", "Country"), t("Secteur", "Sector"), t("Plan", "Plan")].map(label => <th key={label} className="px-6 py-3">{label}</th>)}</tr></thead><tbody>{data.companies.map(company => <tr key={company.id} className="border-t border-slate-200 dark:border-slate-800"><td className="px-6 py-4 font-medium">{company.name}</td><td className="px-6 py-4">{company.country}</td><td className="px-6 py-4">{company.sector}</td><td className="px-6 py-4">{company.plan}</td></tr>)}</tbody></table></div></section>
        <section className="rounded-2xl border border-slate-200 p-6 dark:border-slate-800"><h2 className="text-xl font-semibold">{t("Disponibilité technique", "Technical availability")}</h2><p className="mt-3">{t("Base de données : réponse reçue pour cette requête.", "Database: response received for this request.")}</p><p className="mt-2 text-slate-500">{t("Fournisseurs IA et Voice : non mesurés par cet écran.", "AI and Voice providers: not measured by this screen.")}</p></section>
      </>}
    </div>
  </main>;
}
