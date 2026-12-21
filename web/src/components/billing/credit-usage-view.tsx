"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { useSession } from "@/lib/session-context";

type UsagePayload = {
  total_used: number;
  company_wide: boolean;
  by_module: Record<string, number>;
  by_employee: Record<string, number>;
  by_agent: Record<string, number>;
  by_operation: Record<string, number>;
  by_day: Record<string, number>;
};

const PERIODS = [
  ["today", "Journée", "Day"],
  ["7d", "Semaine", "Week"],
  ["30d", "Mois", "Month"],
  ["billing_period", "Cycle d'abonnement", "Billing cycle"],
] as const;

export function CreditUsageView() {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const { creditBalance } = useSession();
  const [period, setPeriod] = useState("billing_period");
  const [usage, setUsage] = useState<UsagePayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void apiFetch(`/api/v1/billing/ai-credits/usage?period=${encodeURIComponent(period)}`)
      .then(async (response) => {
        const payload = await response.json();
        if (!cancelled) {
          setUsage(payload);
          setError(null);
        }
      })
      .catch(() => {
        if (!cancelled) setError(fr ? "Utilisation indisponible." : "Usage unavailable.");
      });
    return () => { cancelled = true; };
  }, [period, creditBalance, fr]);

  const exportCsv = () => {
    if (!usage) return;
    const rows = [["dimension", "key", "credits"], ...Object.entries(usage.by_module).map(([key, value]) => ["module", key, String(value)])];
    const blob = new Blob([rows.map((row) => row.join(",")).join("\n")], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "avenqo-ai-credit-usage.csv";
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-extrabold text-slate-900 dark:text-white">
            {fr ? "Utilisation des crédits IA" : "AI credit usage"}
          </h1>
          <p className="text-sm text-slate-500">
            {fr ? "Les chiffres viennent du registre de l'entreprise, pas d'une valeur d'interface." : "Figures come from the company ledger, not from an interface default."}
          </p>
        </div>
        <div className="flex gap-2">
          <select value={period} onChange={(event) => setPeriod(event.target.value)} className="rounded-lg border px-3 py-2 text-sm">
            {PERIODS.map(([value, frLabel, enLabel]) => (
              <option key={value} value={value}>{fr ? frLabel : enLabel}</option>
            ))}
          </select>
          <button type="button" onClick={exportCsv} className="rounded-lg bg-[#0076FF] px-3 py-2 text-sm font-semibold text-white">
            {fr ? "Exporter" : "Export"}
          </button>
        </div>
      </div>

      {error && <p role="alert">{error}</p>}

      <div className="grid gap-3 sm:grid-cols-4">
        <Metric label={fr ? "Inclus" : "Included"} value={creditBalance?.monthly_included} />
        <Metric label={fr ? "Consommés" : "Used"} value={creditBalance?.monthly_used} />
        <Metric label={fr ? "Réservés" : "Reserved"} value={creditBalance?.reserved_credits} />
        <Metric label={fr ? "Disponibles" : "Available"} value={creditBalance?.available_credits ?? creditBalance?.total_available} />
      </div>

      <p className="text-sm text-slate-600 dark:text-slate-300">
        {fr ? "Consommé" : "Used"}: {creditBalance?.consumed_percent ?? "—"} %
        {" · "}
        {fr ? "Restant" : "Remaining"}: {creditBalance?.remaining_percent ?? "—"} %
        {" · "}
        {fr ? "Renouvellement" : "Renewal"}: {creditBalance?.billing_period_end ? new Date(creditBalance.billing_period_end).toLocaleDateString(locale) : "—"}
      </p>

      <UsageTable title={fr ? "Par module" : "By module"} rows={usage?.by_module} />
      <UsageTable title={fr ? "Par employé" : "By employee"} rows={usage?.by_employee} />
      <UsageTable title={fr ? "Par agent" : "By agent"} rows={usage?.by_agent} />
      <UsageTable title={fr ? "Par opération" : "By operation"} rows={usage?.by_operation} />
      <UsageTable title={fr ? "Par journée" : "By day"} rows={usage?.by_day} />
      <p className="text-sm font-semibold">{fr ? "Total filtré" : "Filtered total"}: {usage?.total_used ?? "—"}</p>
    </div>
  );
}

function Metric({ label, value }: { label: string; value?: number | null }) {
  return (
    <div className="rounded-xl border border-slate-200 p-4 dark:border-white/10">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="mt-1 text-xl font-extrabold">{value === null || value === undefined ? "—" : value.toLocaleString()}</div>
    </div>
  );
}

function UsageTable({ title, rows }: { title: string; rows?: Record<string, number> }) {
  const entries = Object.entries(rows ?? {});
  const max = Math.max(1, ...entries.map(([, value]) => value));
  return (
    <section className="rounded-2xl border border-slate-200 p-4 dark:border-white/10">
      <h2 className="mb-3 text-sm font-bold">{title}</h2>
      {entries.length === 0 ? <p className="text-sm text-slate-500">—</p> : (
        <ul className="space-y-2">
          {entries.map(([key, value]) => (
            <li key={key}>
              <div className="flex justify-between text-xs"><span>{key}</span><span>{value}</span></div>
              <div className="mt-1 h-1.5 rounded-full bg-slate-100 dark:bg-white/10">
                <div className="h-full rounded-full bg-[#0076FF]" style={{ width: `${(value / max) * 100}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
