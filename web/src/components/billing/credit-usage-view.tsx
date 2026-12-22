"use client";

import { useEffect, useMemo, useState } from "react";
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
  by_week?: Record<string, number>;
};

type HistoryItem = {
  id: string;
  date: string;
  module: string;
  operation: string;
  credits_used: number;
  user: string;
};

type InternalLimit = {
  scope_type: string;
  scope_key: string;
  monthly_cap: number;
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
  const { creditBalance, identity } = useSession();
  const canManage = Boolean(identity?.user.permissions?.includes("billing:manage") || identity?.user.role === "owner" || identity?.user.role === "admin");
  const [period, setPeriod] = useState("billing_period");
  const [moduleFilter, setModuleFilter] = useState("");
  const [usage, setUsage] = useState<UsagePayload | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [limits, setLimits] = useState<InternalLimit[]>([]);
  const [thresholds, setThresholds] = useState<number[]>([50, 75, 90, 100]);
  const [scopeType, setScopeType] = useState("employee");
  const [scopeKey, setScopeKey] = useState("");
  const [monthlyCap, setMonthlyCap] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const params = new URLSearchParams({ period });
    if (moduleFilter) params.set("module", moduleFilter);
    void Promise.all([
      apiFetch(`/api/v1/billing/ai-credits/usage?${params.toString()}`).then((response) => response.json()),
      apiFetch(`/api/v1/billing/ai-credits/history?period=${encodeURIComponent(period)}&limit=20`).then((response) => response.json()),
      apiFetch("/api/v1/billing/ai-credits/alert-settings").then((response) => response.json()),
      canManage
        ? apiFetch("/api/v1/billing/ai-credits/internal-limits").then((response) => response.json())
        : Promise.resolve([]),
    ])
      .then(([usagePayload, historyPayload, alertPayload, limitPayload]) => {
        if (cancelled) return;
        setUsage(usagePayload);
        setHistory(Array.isArray(historyPayload?.items) ? historyPayload.items : []);
        setThresholds(Array.isArray(alertPayload?.thresholds) ? alertPayload.thresholds : [50, 75, 90, 100]);
        setLimits(Array.isArray(limitPayload) ? limitPayload : []);
        setError(null);
      })
      .catch(() => {
        if (!cancelled) setError(fr ? "Utilisation indisponible." : "Usage unavailable.");
      });
    return () => { cancelled = true; };
  }, [period, moduleFilter, creditBalance, fr, canManage]);

  const moduleOptions = useMemo(() => Object.keys(usage?.by_module ?? {}), [usage]);

  const exportCsv = () => {
    if (!usage) return;
    const rows = [
      ["dimension", "key", "credits"],
      ...Object.entries(usage.by_module).map(([key, value]) => ["module", key, String(value)]),
      ...Object.entries(usage.by_employee).map(([key, value]) => ["employee", key, String(value)]),
      ...Object.entries(usage.by_agent).map(([key, value]) => ["agent", key, String(value)]),
      ...Object.entries(usage.by_operation).map(([key, value]) => ["operation", key, String(value)]),
      ...Object.entries(usage.by_day).map(([key, value]) => ["day", key, String(value)]),
      ...Object.entries(usage.by_week ?? {}).map(([key, value]) => ["week", key, String(value)]),
    ];
    const blob = new Blob([rows.map((row) => row.join(",")).join("\n")], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "avenqo-ai-credit-usage.csv";
    link.click();
    URL.revokeObjectURL(url);
  };

  const saveLimit = async () => {
    setNotice(null);
    try {
      const response = await apiFetch("/api/v1/billing/ai-credits/internal-limits", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scope_type: scopeType,
          scope_key: scopeKey,
          monthly_cap: Number(monthlyCap),
        }),
      });
      const payload = await response.json();
      setLimits((current) => {
        const next = current.filter((row) => !(row.scope_type === payload.scope_type && row.scope_key === payload.scope_key));
        return [...next, payload];
      });
      setNotice(fr ? "Limite interne enregistrée." : "Internal limit saved.");
    } catch {
      setError(fr ? "La limite interne n'a pas pu être enregistrée." : "The internal limit could not be saved.");
    }
  };

  const saveThresholds = async () => {
    setNotice(null);
    try {
      const response = await apiFetch("/api/v1/billing/ai-credits/alert-settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ thresholds }),
      });
      const payload = await response.json();
      setThresholds(payload.thresholds ?? thresholds);
      setNotice(fr ? "Seuils d'alerte enregistrés." : "Alert thresholds saved.");
    } catch {
      setError(fr ? "Les seuils d'alerte n'ont pas pu être enregistrés." : "Alert thresholds could not be saved.");
    }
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
        <div className="flex flex-wrap gap-2">
          <select value={period} onChange={(event) => setPeriod(event.target.value)} className="rounded-lg border px-3 py-2 text-sm">
            {PERIODS.map(([value, frLabel, enLabel]) => (
              <option key={value} value={value}>{fr ? frLabel : enLabel}</option>
            ))}
          </select>
          <select value={moduleFilter} onChange={(event) => setModuleFilter(event.target.value)} className="rounded-lg border px-3 py-2 text-sm">
            <option value="">{fr ? "Tous les modules" : "All modules"}</option>
            {moduleOptions.map((label) => <option key={label} value={label}>{label}</option>)}
          </select>
          <button type="button" onClick={exportCsv} className="rounded-lg bg-[#0076FF] px-3 py-2 text-sm font-semibold text-white">
            {fr ? "Exporter" : "Export"}
          </button>
        </div>
      </div>

      {error && <p role="alert">{error}</p>}
      {notice && <p className="text-sm text-emerald-600">{notice}</p>}

      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <Metric label={fr ? "Inclus" : "Included"} value={creditBalance?.monthly_included} />
        <Metric label={fr ? "Consommés" : "Used"} value={creditBalance?.monthly_used} />
        <Metric label={fr ? "Réservés" : "Reserved"} value={creditBalance?.reserved_credits} />
        <Metric label={fr ? "Supplémentaires" : "Extra authorized"} value={creditBalance?.purchased_remaining} />
        <Metric label={fr ? "Disponibles" : "Available"} value={creditBalance?.available_credits ?? creditBalance?.total_available} />
        <Metric label={fr ? "Alerte" : "Alert"} value={creditBalance?.alert_level} suffix="%" />
      </div>

      <p className="text-sm text-slate-600 dark:text-slate-300">
        {fr ? "Consommé" : "Used"}: {creditBalance?.consumed_percent ?? "—"} %
        {" · "}
        {fr ? "Restant" : "Remaining"}: {creditBalance?.remaining_percent ?? "—"} %
        {" · "}
        {fr ? "Renouvellement" : "Renewal"}: {creditBalance?.billing_period_end ? new Date(creditBalance.billing_period_end).toLocaleDateString(locale) : "—"}
        {" · "}
        {fr ? "Seuils" : "Thresholds"}: {thresholds.join(" / ")}
      </p>

      <UsageTable title={fr ? "Par module" : "By module"} rows={usage?.by_module} />
      <UsageTable title={fr ? "Par employé" : "By employee"} rows={usage?.by_employee} />
      <UsageTable title={fr ? "Par agent" : "By agent"} rows={usage?.by_agent} />
      <UsageTable title={fr ? "Par opération" : "By operation"} rows={usage?.by_operation} />
      <UsageTable title={fr ? "Par journée" : "By day"} rows={usage?.by_day} />
      <UsageTable title={fr ? "Par semaine" : "By week"} rows={usage?.by_week} />
      <p className="text-sm font-semibold">{fr ? "Total filtré" : "Filtered total"}: {usage?.total_used ?? "—"}</p>

      <section className="rounded-2xl border border-slate-200 p-4 dark:border-white/10">
        <h2 className="mb-3 text-sm font-bold">{fr ? "Historique de consommation" : "Consumption history"}</h2>
        {history.length === 0 ? <p className="text-sm text-slate-500">—</p> : (
          <ul className="space-y-2 text-sm">
            {history.map((item) => (
              <li key={item.id} className="flex flex-wrap justify-between gap-2">
                <span>{item.date} · {item.module} · {item.operation} · {item.user}</span>
                <span className="font-semibold">{item.credits_used}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {canManage && (
        <section className="space-y-4 rounded-2xl border border-slate-200 p-4 dark:border-white/10">
          <h2 className="text-sm font-bold">{fr ? "Limites internes" : "Internal limits"}</h2>
          <p className="text-sm text-slate-500">
            {fr
              ? "Une limite interne ne peut pas dépasser les droits mensuels de l'entreprise."
              : "An internal limit cannot exceed the company monthly rights."}
          </p>
          <div className="flex flex-wrap gap-2">
            <select value={scopeType} onChange={(event) => setScopeType(event.target.value)} className="rounded-lg border px-3 py-2 text-sm">
              <option value="employee">{fr ? "Employé" : "Employee"}</option>
              <option value="department">{fr ? "Département" : "Department"}</option>
            </select>
            <input value={scopeKey} onChange={(event) => setScopeKey(event.target.value)} placeholder={scopeType === "employee" ? (fr ? "Identifiant employé" : "Employee id") : (fr ? "Département" : "Department")} className="rounded-lg border px-3 py-2 text-sm" />
            <input value={monthlyCap} onChange={(event) => setMonthlyCap(event.target.value)} placeholder={fr ? "Plafond mensuel" : "Monthly cap"} className="rounded-lg border px-3 py-2 text-sm" />
            <button type="button" onClick={() => void saveLimit()} className="rounded-lg bg-[#0076FF] px-3 py-2 text-sm font-semibold text-white">
              {fr ? "Enregistrer" : "Save"}
            </button>
          </div>
          <ul className="space-y-1 text-sm">
            {limits.map((row) => (
              <li key={`${row.scope_type}:${row.scope_key}`}>{row.scope_type} · {row.scope_key} · {row.monthly_cap}</li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={thresholds.join(",")}
              onChange={(event) => setThresholds(event.target.value.split(",").map((value) => Number(value.trim())).filter((value) => Number.isFinite(value)))}
              className="rounded-lg border px-3 py-2 text-sm"
            />
            <button type="button" onClick={() => void saveThresholds()} className="rounded-lg border px-3 py-2 text-sm font-semibold">
              {fr ? "Enregistrer les seuils" : "Save thresholds"}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}

function Metric({ label, value, suffix = "" }: { label: string; value?: number | null; suffix?: string }) {
  return (
    <div className="rounded-xl border border-slate-200 p-4 dark:border-white/10">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="mt-1 text-xl font-extrabold">{value === null || value === undefined ? "—" : `${value.toLocaleString()}${suffix}`}</div>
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
