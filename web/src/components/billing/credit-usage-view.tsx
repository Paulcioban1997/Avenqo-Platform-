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

function friendlyLabel(raw: string, fr: boolean): string {
  const key = raw.trim().toLowerCase().replace(/\s+/g, "_");
  const map: Record<string, readonly [string, string]> = {
    generate: ["Assistant IA", "AI Assistant"],
    generate_with_tools: ["Analyse avec outils", "Tool-assisted analysis"],
    stream: ["Réponse IA en direct", "Live AI response"],
    ledger_settlement: ["Règlement de crédits", "Credit settlement"],
    règlement_de_crédits: ["Règlement de crédits", "Credit settlement"],
    unassigned: ["Système / Automatique", "System / Automatic"],
    tenant_capabilities: ["Capacités entreprise", "Company capabilities"],
    cross_agent: ["Coordination multi-modules", "Cross-module orchestration"],
    chat: ["Conversation IA", "AI conversation"],
  };
  const found = map[key];
  return found ? (fr ? found[0] : found[1]) : raw;
}

function remapLabels(rows: Record<string, number> | undefined, fr: boolean): Record<string, number> {
  const out: Record<string, number> = {};
  for (const [k, v] of Object.entries(rows ?? {})) {
    const label = friendlyLabel(k, fr);
    out[label] = (out[label] ?? 0) + v;
  }
  return out;
}

export function CreditUsageView() {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const { creditBalance, identity } = useSession();
  const canManage = Boolean(
    identity?.user.permissions?.includes("billing:manage") ||
      identity?.user.role === "owner" ||
      identity?.user.role === "admin",
  );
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
      apiFetch(`/api/v1/billing/ai-credits/history?period=${encodeURIComponent(period)}&limit=20`).then((response) =>
        response.json(),
      ),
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
    return () => {
      cancelled = true;
    };
  }, [period, moduleFilter, creditBalance, fr, canManage]);

  const moduleOptions = useMemo(() => Object.keys(usage?.by_module ?? {}), [usage]);

  const exportCsv = () => {
    if (!usage) return;
    const rows = [
      ["dimension", "key", "credits"],
      ...Object.entries(usage.by_module).map(([key, value]) => ["module", key, String(value)]),
      ...Object.entries(usage.by_employee).map(([key, value]) => ["employee", key, String(value)]),
      ...Object.entries(remapLabels(usage.by_agent, fr)).map(([key, value]) => ["agent", key, String(value)]),
      ...Object.entries(remapLabels(usage.by_operation, fr)).map(([key, value]) => ["operation", key, String(value)]),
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
        const next = current.filter(
          (row) => !(row.scope_type === payload.scope_type && row.scope_key === payload.scope_key),
        );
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
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
      <div className="flex flex-col gap-4 rounded-3xl border border-cyan-400/20 bg-gradient-to-r from-[#06152c] via-[#09295b] to-[#07152b] p-6 text-white shadow-xl sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-cyan-300">
            AVENQO · {fr ? "Registre vérifié" : "Verified Ledger"}
          </p>
          <h1 className="mt-1 text-2xl font-extrabold sm:text-3xl">
            {fr ? "Crédits IA & utilisation" : "AI Credits & Usage"}
          </h1>
          <p className="mt-1 text-sm text-blue-100/80">
            {fr
              ? "Chiffres issus directement du registre de votre entreprise. Les opérations non IA (synchronisation, globe 3D, KPI descriptifs) ne consomment aucun crédit."
              : "Figures come straight from your company ledger. Non-AI operations (sync, 3D globe, descriptive KPIs) consume zero credits."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <select
            value={period}
            onChange={(event) => setPeriod(event.target.value)}
            className="rounded-xl border border-white/20 bg-slate-950/60 px-3 py-2 text-xs font-semibold text-white"
          >
            {PERIODS.map(([value, frLabel, enLabel]) => (
              <option key={value} value={value}>
                {fr ? frLabel : enLabel}
              </option>
            ))}
          </select>
          <select
            value={moduleFilter}
            onChange={(event) => setModuleFilter(event.target.value)}
            className="rounded-xl border border-white/20 bg-slate-950/60 px-3 py-2 text-xs font-semibold text-white"
          >
            <option value="">{fr ? "Tous les modules" : "All modules"}</option>
            {moduleOptions.map((label) => (
              <option key={label} value={label}>
                {label}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={exportCsv}
            className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white shadow-sm hover:opacity-95"
          >
            {fr ? "Exporter CSV" : "Export CSV"}
          </button>
        </div>
      </div>

      {error && (
        <p role="alert" className="rounded-xl border border-rose-400/50 bg-rose-50 px-4 py-2 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-200">
          {error}
        </p>
      )}
      {notice && <p className="text-sm font-semibold text-emerald-600 dark:text-emerald-300">{notice}</p>}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Metric label={fr ? "Crédits inclus" : "Included credits"} value={creditBalance?.monthly_included} accent="cyan" />
        <Metric label={fr ? "Crédits supplémentaires" : "Extra credits"} value={creditBalance?.purchased_remaining} accent="purple" />
        <Metric label={fr ? "Crédits consommés" : "Used credits"} value={creditBalance?.monthly_used} accent="blue" />
        <Metric label={fr ? "Solde disponible" : "Available balance"} value={creditBalance?.available_credits ?? creditBalance?.total_available} accent="emerald" />
        <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-cyan-400/15 dark:bg-[#0B132B]">
          <div className="text-xs font-semibold text-slate-500 dark:text-slate-400">
            {fr ? "Date de renouvellement" : "Renewal date"}
          </div>
          <div className="mt-1.5 text-lg font-extrabold text-slate-900 dark:text-white">
            {creditBalance?.billing_period_end
              ? new Date(creditBalance.billing_period_end).toLocaleDateString(locale)
              : "—"}
          </div>
          <div className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
            {fr ? "Alertes" : "Alerts"}: {thresholds.join(" / ")} %
          </div>
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <UsageTable title={fr ? "Répartition par module" : "By module"} rows={remapLabels(usage?.by_module, fr)} />
        <UsageTable title={fr ? "Par fonctionnalité" : "By feature"} rows={remapLabels(usage?.by_operation, fr)} />
        <UsageTable title={fr ? "Par assistant" : "By assistant"} rows={remapLabels(usage?.by_agent, fr)} />
        <UsageTable title={fr ? "Par collaborateur" : "By team member"} rows={remapLabels(usage?.by_employee, fr)} />
        <UsageTable title={fr ? "Par journée" : "By day"} rows={usage?.by_day} />
        <UsageTable title={fr ? "Par semaine" : "By week"} rows={usage?.by_week} />
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/15 dark:bg-[#0B132B]">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-900 dark:text-white">
            {fr ? "Historique de consommation" : "Consumption history"}
          </h2>
          <span className="text-xs font-semibold text-slate-500">
            {fr ? "Total filtré" : "Filtered total"}: {usage?.total_used ?? "—"}
          </span>
        </div>
        {history.length === 0 ? (
          <p className="text-sm text-slate-500">—</p>
        ) : (
          <ul className="divide-y divide-slate-100 text-sm dark:divide-white/10">
            {history.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span className="text-slate-700 dark:text-slate-200">
                  {new Date(item.date).toLocaleString(locale)} · <strong>{item.module}</strong> · {friendlyLabel(item.operation, fr)} · {friendlyLabel(item.user, fr)}
                </span>
                <span className="rounded-full bg-cyan-500/15 px-2.5 py-0.5 text-xs font-bold text-cyan-700 dark:text-cyan-200">
                  {item.credits_used} {fr ? "cr." : "cr."}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {canManage && (
        <section className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/15 dark:bg-[#0B132B]">
          <h2 className="text-sm font-bold text-slate-900 dark:text-white">{fr ? "Limites internes" : "Internal limits"}</h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {fr
              ? "Une limite interne ne peut pas dépasser les droits mensuels de l'entreprise."
              : "An internal limit cannot exceed the company monthly rights."}
          </p>
          <div className="flex flex-wrap gap-2">
            <select
              value={scopeType}
              onChange={(event) => setScopeType(event.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-white/10 dark:bg-[#071124] dark:text-white"
            >
              <option value="employee">{fr ? "Employé" : "Employee"}</option>
              <option value="department">{fr ? "Département" : "Department"}</option>
            </select>
            <input
              value={scopeKey}
              onChange={(event) => setScopeKey(event.target.value)}
              placeholder={scopeType === "employee" ? (fr ? "Identifiant employé" : "Employee id") : fr ? "Département" : "Department"}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-white/10 dark:bg-[#071124] dark:text-white"
            />
            <input
              value={monthlyCap}
              onChange={(event) => setMonthlyCap(event.target.value)}
              placeholder={fr ? "Plafond mensuel" : "Monthly cap"}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-white/10 dark:bg-[#071124] dark:text-white"
            />
            <button
              type="button"
              onClick={() => void saveLimit()}
              className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white shadow-sm hover:opacity-95"
            >
              {fr ? "Enregistrer" : "Save"}
            </button>
          </div>
          <ul className="space-y-1 text-sm text-slate-700 dark:text-slate-200">
            {limits.map((row) => (
              <li key={`${row.scope_type}:${row.scope_key}`}>
                {row.scope_type} · {row.scope_key} · {row.monthly_cap}
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-2 pt-2">
            <input
              value={thresholds.join(",")}
              onChange={(event) =>
                setThresholds(
                  event.target.value
                    .split(",")
                    .map((value) => Number(value.trim()))
                    .filter((value) => Number.isFinite(value)),
                )
              }
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-white/10 dark:bg-[#071124] dark:text-white"
            />
            <button
              type="button"
              onClick={() => void saveThresholds()}
              className="rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-2 text-xs font-bold text-cyan-700 hover:bg-cyan-500/20 dark:text-cyan-200"
            >
              {fr ? "Enregistrer les seuils" : "Save thresholds"}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}

function Metric({
  label,
  value,
  accent,
}: {
  label: string;
  value?: number | null;
  accent: "cyan" | "purple" | "blue" | "emerald";
}) {
  const ring = {
    cyan: "border-cyan-400/30",
    purple: "border-purple-400/30",
    blue: "border-blue-400/30",
    emerald: "border-emerald-400/30",
  }[accent];
  return (
    <div className={`rounded-2xl border ${ring} bg-white p-4 shadow-sm dark:bg-[#0B132B]`}>
      <div className="text-xs font-semibold text-slate-500 dark:text-slate-400">{label}</div>
      <div className="mt-1.5 text-2xl font-extrabold text-slate-900 dark:text-white">
        {value === null || value === undefined ? "—" : value.toLocaleString()}
      </div>
    </div>
  );
}

function UsageTable({ title, rows }: { title: string; rows?: Record<string, number> }) {
  const entries = Object.entries(rows ?? {});
  const max = Math.max(1, ...entries.map(([, value]) => value));
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/15 dark:bg-[#0B132B]">
      <h2 className="mb-3 text-sm font-bold text-slate-900 dark:text-white">{title}</h2>
      {entries.length === 0 ? (
        <p className="text-sm text-slate-500">—</p>
      ) : (
        <ul className="space-y-2.5">
          {entries.map(([key, value]) => (
            <li key={key}>
              <div className="flex justify-between text-xs font-medium text-slate-700 dark:text-slate-200">
                <span>{key}</span>
                <span className="font-bold">{value.toLocaleString()}</span>
              </div>
              <div className="mt-1 h-2 rounded-full bg-slate-100 dark:bg-white/10">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-[#0076FF] to-[#00D4FF]"
                  style={{ width: `${(value / max) * 100}%` }}
                />
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
