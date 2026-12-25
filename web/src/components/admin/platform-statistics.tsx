"use client";

import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { BarChart3, Download, LockKeyhole, ShieldAlert } from "lucide-react";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import {
  amountLabel,
  compactNumber,
  type Company,
  type CurrencyAmount,
  type MonthlyMoneyRow,
  type Overview,
  type PlatformStatistics,
  type StatisticsView,
  type StatisticsViewKey,
} from "./platform-types";
import { loadStatisticsPreferences, saveStatisticsPreferences, type StatisticsPreferences } from "./platform-stats-settings";

type Translate = (french: string, english: string) => string;

const surface = "rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:p-6";
const VIEW_ORDER: StatisticsViewKey[] = ["commercial", "test", "consolidated"];

type SeriesKey = "revenue_commercial_live" | "cashed_live_non_commercial" | "stripe_test_mode" | "unknown_mode";

const SERIES: { key: SeriesKey; color: string; revenue: boolean; fr: string; en: string }[] = [
  { key: "revenue_commercial_live", color: "#2563eb", revenue: true, fr: "Revenu commercial (Stripe Live)", en: "Commercial revenue (Stripe Live)" },
  { key: "cashed_live_non_commercial", color: "#d97706", revenue: false, fr: "Encaissé Live — hors revenu (test/démo/à vérifier)", en: "Live cash — not revenue (test/demo/to verify)" },
  { key: "stripe_test_mode", color: "#7c3aed", revenue: false, fr: "Transactions Stripe test — hors revenu", en: "Stripe test transactions — not revenue" },
  { key: "unknown_mode", color: "#64748b", revenue: false, fr: "Mode Stripe inconnu — hors revenu", en: "Unknown Stripe mode — not revenue" },
];

const DIAGNOSTIC_LABELS: Record<string, [string, string]> = {
  unclassified_excluded_from_commercial: ["Non classée — exclue du commercial", "Unclassified — excluded from commercial"],
  no_billing_account: ["Aucun compte de facturation", "No billing account"],
  trial_only: ["Essai seulement", "Trial only"],
  billing_not_active: ["Facturation non active", "Billing not active"],
  no_cashed_payment: ["Aucun paiement encaissé", "No cashed payment"],
  no_live_cashed_payment: ["Aucun paiement Live encaissé", "No Live payment cashed"],
  stripe_test_mode_payments: ["Paiements Stripe en mode test", "Stripe test-mode payments"],
  payment_mode_unknown: ["Mode de paiement inconnu", "Payment mode unknown"],
  active_without_live_cash: ["Actif sans encaissement Live", "Active without Live cash"],
  commercial_without_live_revenue: ["Commercial sans revenu Live", "Commercial without Live revenue"],
  ai_balance_missing: ["Aucun solde IA", "No AI balance"],
  ai_balance_stale_period: ["Solde IA d’une période antérieure", "AI balance from an earlier period"],
  no_module_enabled: ["Aucun module activé", "No module enabled"],
};

export function diagnosticLabel(code: string, t: Translate): string {
  const entry = DIAGNOSTIC_LABELS[code];
  return entry ? t(entry[0], entry[1]) : code;
}

function currenciesOf(statistics: PlatformStatistics): string[] {
  const found = new Set<string>();
  for (const view of Object.values(statistics.views)) {
    for (const row of view.monthly) found.add(row.currency);
    for (const list of Object.values(view.money)) for (const amount of list) found.add(amount.currency);
  }
  for (const amount of [...statistics.recurring.mrr, ...statistics.historical_revenue.all_time]) found.add(amount.currency);
  return [...found].sort();
}

function Amounts({ values, locale, empty }: { values: CurrencyAmount[]; locale: string; empty: string }) {
  if (!values.length) return <p className="text-sm text-slate-500 dark:text-slate-400">{empty}</p>;
  return (
    <div className="space-y-1">
      {values.map((value) => (
        <p key={value.currency} className="text-xl font-bold tabular-nums">{amountLabel(value, locale)}</p>
      ))}
    </div>
  );
}

function Kpi({ label, tag, tone, children, testId }: { label: string; tag?: string; tone?: "revenue" | "excluded"; children: ReactNode; testId?: string }) {
  const border = tone === "revenue" ? "border-blue-200 dark:border-blue-400/30" : tone === "excluded" ? "border-dashed border-amber-300 dark:border-amber-400/30" : "border-slate-200 dark:border-white/[0.07]";
  return (
    <article data-testid={testId} className={`rounded-2xl border bg-white p-5 shadow-sm dark:bg-[#0b192a] ${border}`}>
      <p className="text-xs font-medium text-slate-500 dark:text-slate-400">{label}</p>
      <div className="mt-3">{children}</div>
      {tag && <p className="mt-3 text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">{tag}</p>}
    </article>
  );
}

function visibleMonths(statistics: PlatformStatistics, months: number): string[] {
  return statistics.months.slice(-months);
}

export function MonthlyChart({
  rows,
  months,
  currency,
  view,
  locale,
  t,
}: {
  rows: MonthlyMoneyRow[];
  months: string[];
  currency: string;
  view: StatisticsView;
  locale: string;
  t: Translate;
}) {
  const [hidden, setHidden] = useState<SeriesKey[]>([]);
  const [active, setActive] = useState<string | null>(null);
  const byMonth = useMemo(() => {
    const map = new Map<string, MonthlyMoneyRow>();
    for (const row of rows) if (row.currency === currency) map.set(row.month, row);
    return map;
  }, [rows, currency]);
  const present = SERIES.filter(
    (series) => series.revenue || months.some((month) => (byMonth.get(month)?.[series.key] ?? 0) > 0),
  );
  const shown = present.filter((series) => !hidden.includes(series.key));
  const totals = months.map((month) => shown.reduce((sum, series) => sum + (byMonth.get(month)?.[series.key] ?? 0), 0));
  const max = Math.max(...totals, 1);
  const width = 720;
  const height = 240;
  const left = 8;
  const bottom = 28;
  const slot = (width - left) / Math.max(months.length, 1);
  const barWidth = Math.min(44, slot * 0.62);
  const selected = active && months.includes(active) ? active : months[months.length - 1];
  const detail = byMonth.get(selected);
  const toggle = (key: SeriesKey) => setHidden((current) => (current.includes(key) ? current.filter((item) => item !== key) : [...current, key]));
  const formatMonth = (month: string) => {
    const [year, number] = month.split("-").map(Number);
    return new Intl.DateTimeFormat(locale, { month: "short", year: "2-digit", timeZone: "UTC" }).format(new Date(Date.UTC(year, number - 1, 1)));
  };
  const hasAnyValue = totals.some((value) => value > 0);

  return (
    <div>
      <div className="flex flex-wrap gap-2" role="group" aria-label={t("Séries du graphique", "Chart series")}>
        {present.map((series) => {
          const off = hidden.includes(series.key);
          return (
            <button
              key={series.key}
              type="button"
              aria-pressed={!off}
              onClick={() => toggle(series.key)}
              className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-semibold ${off ? "border-slate-200 text-slate-400 line-through dark:border-white/10" : "border-slate-300 dark:border-white/20"}`}
            >
              <span aria-hidden="true" className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: series.color, opacity: series.revenue ? 1 : 0.6 }} />
              {t(series.fr, series.en)}
            </button>
          );
        })}
      </div>
      <div className="mt-4 overflow-x-auto">
        <svg
          role="img"
          aria-label={t(`Encaissements mensuels (${currency}) — vue ${view.label_fr}`, `Monthly collections (${currency}) — ${view.label_en} view`)}
          viewBox={`0 0 ${width} ${height}`}
          className="h-60 w-full min-w-[520px]"
        >
          <defs>
            <pattern id="stats-excluded-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="6" height="6" fill="transparent" />
              <line x1="0" y1="0" x2="0" y2="6" stroke="#ffffff" strokeWidth="2.5" opacity="0.7" />
            </pattern>
          </defs>
          <line x1={left} x2={width} y1={height - bottom} y2={height - bottom} stroke="currentColor" opacity="0.15" />
          {months.map((month, index) => {
            const x = left + index * slot + (slot - barWidth) / 2;
            let offset = 0;
            const isActive = month === selected;
            return (
              <g
                key={month}
                data-testid={`bar-${month}`}
                role="button"
                tabIndex={0}
                aria-pressed={isActive}
                aria-label={`${formatMonth(month)}: ${shown.map((series) => `${t(series.fr, series.en)} ${compactNumber((byMonth.get(month)?.[series.key] ?? 0) / 100, locale)}`).join(", ")}`}
                onMouseEnter={() => setActive(month)}
                onFocus={() => setActive(month)}
                onClick={() => setActive(month)}
                onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setActive(month); } }}
                className="cursor-pointer outline-none"
              >
                <rect x={left + index * slot} y={0} width={slot} height={height - bottom} fill={isActive ? "currentColor" : "transparent"} opacity={isActive ? 0.05 : 0} />
                {shown.map((series) => {
                  const value = byMonth.get(month)?.[series.key] ?? 0;
                  const barHeight = (value / max) * (height - bottom - 12);
                  const y = height - bottom - offset - barHeight;
                  offset += barHeight;
                  if (barHeight <= 0) return null;
                  return (
                    <g key={series.key}>
                      <rect x={x} y={y} width={barWidth} height={barHeight} rx={2} fill={series.color} opacity={series.revenue ? 1 : 0.65} />
                      {!series.revenue && <rect x={x} y={y} width={barWidth} height={barHeight} rx={2} fill="url(#stats-excluded-hatch)" />}
                    </g>
                  );
                })}
                <text x={left + index * slot + slot / 2} y={height - 10} textAnchor="middle" fontSize="11" fill="currentColor" opacity={isActive ? 0.95 : 0.55}>{formatMonth(month)}</text>
              </g>
            );
          })}
        </svg>
      </div>
      {!hasAnyValue && (
        <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
          {t("Aucun montant sur la fenêtre sélectionnée : zéro vérifié, pas une donnée manquante.", "No amount in the selected window: verified zero, not missing data.")}
        </p>
      )}
      <div data-testid="month-detail" className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm dark:border-white/10 dark:bg-white/[0.03]">
        <p className="font-semibold">{formatMonth(selected)}</p>
        <ul className="mt-2 grid gap-x-8 gap-y-1 sm:grid-cols-2">
          {SERIES.map((series) => (
            <li key={series.key} className="flex justify-between gap-3">
              <span className={series.revenue ? "font-semibold" : "text-slate-500 dark:text-slate-400"}>{t(series.fr, series.en)}</span>
              <span className="tabular-nums">{amountLabel({ currency, amount_minor: detail?.[series.key] ?? 0 }, locale)}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

const SUBSCRIPTION_BUCKETS: { key: keyof StatisticsView["subscriptions"]; color: string; fr: string; en: string }[] = [
  { key: "paid_active_cashed", color: "#16a34a", fr: "Payant actif — encaissement Live", en: "Paid active — Live cash" },
  { key: "active_test_payments", color: "#7c3aed", fr: "Actif — paiements test seulement", en: "Active — test payments only" },
  { key: "active_no_payment", color: "#f59e0b", fr: "Actif — aucun paiement (gratuit)", en: "Active — no payment (free)" },
  { key: "trialing", color: "#0ea5e9", fr: "Essai", en: "Trial" },
  { key: "at_risk", color: "#ef4444", fr: "Paiement en retard", en: "Past due / unpaid" },
  { key: "canceled", color: "#64748b", fr: "Résilié", en: "Canceled" },
  { key: "inactive", color: "#cbd5e1", fr: "Inactif / aucun abonnement", en: "Inactive / none" },
];

export function SubscriptionDonut({ view, locale, t }: { view: StatisticsView; locale: string; t: Translate }) {
  const [focus, setFocus] = useState<string | null>(null);
  const buckets = SUBSCRIPTION_BUCKETS.map((bucket) => ({ ...bucket, value: view.subscriptions[bucket.key] ?? 0 }));
  const total = buckets.reduce((sum, bucket) => sum + bucket.value, 0);
  const radius = 54;
  const circumference = 2 * Math.PI * radius;
  const segments = buckets
    .filter((bucket) => bucket.value > 0)
    .map((bucket, index, list) => ({
      ...bucket,
      length: (bucket.value / total) * circumference,
      start: list.slice(0, index).reduce((sum, previous) => sum + (previous.value / total) * circumference, 0),
    }));
  const current = buckets.find((bucket) => bucket.key === focus);
  return (
    <div className="flex flex-col items-center gap-5 sm:flex-row">
      <svg role="img" aria-label={t("Répartition des abonnements", "Subscription breakdown")} viewBox="0 0 140 140" className="h-40 w-40 shrink-0">
        <g transform="rotate(-90 70 70)">
          {total === 0 && <circle cx="70" cy="70" r={radius} fill="none" stroke="currentColor" opacity="0.1" strokeWidth="18" />}
          {segments.map((bucket) => {
            const length = bucket.length;
            const offset = -bucket.start;
            return (
              <circle
                key={bucket.key}
                data-testid={`donut-${bucket.key}`}
                cx="70" cy="70" r={radius} fill="none" stroke={bucket.color}
                strokeWidth={focus === bucket.key ? 22 : 18}
                strokeDasharray={`${length} ${circumference - length}`} strokeDashoffset={offset}
                onMouseEnter={() => setFocus(bucket.key)} onMouseLeave={() => setFocus(null)}
                onClick={() => setFocus(bucket.key)}
              />
            );
          })}
        </g>
        <text x="70" y="66" textAnchor="middle" fontSize="20" fontWeight="700" fill="currentColor">{current ? current.value : total}</text>
        <text x="70" y="84" textAnchor="middle" fontSize="9" fill="currentColor" opacity="0.6">{current ? t("sélection", "selected") : t("entreprises", "companies")}</text>
      </svg>
      <ul className="w-full space-y-2 text-sm">
        {buckets.map((bucket) => (
          <li
            key={bucket.key}
            onMouseEnter={() => setFocus(bucket.key)} onMouseLeave={() => setFocus(null)}
            className={`flex items-center justify-between gap-3 rounded-lg px-2 py-1 ${focus === bucket.key ? "bg-slate-100 dark:bg-white/[0.06]" : ""}`}
          >
            <span className="flex items-center gap-2"><span aria-hidden="true" className="h-2.5 w-2.5 rounded-sm" style={{ background: bucket.color }} />{t(bucket.fr, bucket.en)}</span>
            <span className="font-semibold tabular-nums">{compactNumber(bucket.value, locale)}</span>
          </li>
        ))}
        {view.subscriptions.scheduled_cancellation > 0 && (
          <li className="px-2 text-xs text-slate-500 dark:text-slate-400">
            {t("Résiliation programmée", "Scheduled cancellation")}: {view.subscriptions.scheduled_cancellation}
          </li>
        )}
      </ul>
    </div>
  );
}

function HorizontalBars({ entries, locale, empty }: { entries: [string, number][]; locale: string; empty: string }) {
  const [selected, setSelected] = useState<string | null>(null);
  if (!entries.length) return <p className="text-sm text-slate-500 dark:text-slate-400">{empty}</p>;
  const max = Math.max(...entries.map(([, value]) => value), 1);
  return (
    <ul className="space-y-3">
      {entries.map(([label, value]) => (
        <li key={label} className="text-sm">
          <button type="button" onClick={() => setSelected(label)} aria-pressed={selected === label} className="block w-full text-left">
            <span className="flex justify-between gap-3"><span className="truncate">{label}</span><span className="font-semibold tabular-nums">{compactNumber(value, locale)}</span></span>
            <span className="mt-1 block h-1.5 rounded-full bg-slate-100 dark:bg-white/[0.06]">
              <span className={`block h-1.5 rounded-full ${selected === label ? "bg-cyan-400" : "bg-gradient-to-r from-blue-600 to-cyan-400"}`} style={{ width: `${(value / max) * 100}%` }} />
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function AiCreditsCard({ view, locale, t }: { view: StatisticsView; locale: string; t: Translate }) {
  const ai = view.ai_credits;
  const percent = ai.utilization_percent;
  const gauge = percent == null ? 0 : Math.min(percent, 100);
  return (
    <div>
      <div className="flex items-baseline gap-3">
        <p className="text-3xl font-bold tabular-nums">{ai.used == null ? t("Indisponible", "Unavailable") : compactNumber(ai.used, locale)}</p>
        <p className="text-xs text-slate-500 dark:text-slate-400">{t("crédits inclus consommés", "included credits used")} · {ai.period}</p>
      </div>
      <div className="mt-3" role="meter" aria-label={t("Utilisation de l’allocation incluse", "Included allocation utilisation")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent ?? undefined}>
        <div className="h-2 rounded-full bg-slate-100 dark:bg-white/[0.06]"><div className="h-2 rounded-full bg-gradient-to-r from-blue-600 to-cyan-400" style={{ width: `${gauge}%` }} /></div>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          {percent == null
            ? t("Taux d’utilisation non calculable (aucune allocation observée).", "Utilisation not computable (no allocation observed).")
            : `${percent.toFixed(1)} % ${t("de l’allocation observée", "of the observed allocation")} (${compactNumber(ai.included_allowance_observed ?? 0, locale)})`}
        </p>
      </div>
      <dl className="mt-3 grid grid-cols-3 gap-2 text-xs">
        <div><dt className="text-slate-500 dark:text-slate-400">{t("Solde courant", "Current balance")}</dt><dd className="font-semibold tabular-nums">{ai.companies_with_current_balance}</dd></div>
        <div><dt className="text-slate-500 dark:text-slate-400">{t("Période antérieure", "Earlier period")}</dt><dd className="font-semibold tabular-nums">{ai.companies_with_stale_balance}</dd></div>
        <div><dt className="text-slate-500 dark:text-slate-400">{t("Sans solde", "No balance")}</dt><dd className="font-semibold tabular-nums">{ai.companies_without_balance}</dd></div>
      </dl>
      {ai.last_recorded_stale_total != null && (
        <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
          {t("Dernier compteur enregistré (période antérieure, non compté ce mois)", "Last recorded counter (earlier period, not counted this month)")}: {compactNumber(ai.last_recorded_stale_total, locale)}
        </p>
      )}
      <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">{t("Coût des modèles IA : disponible dans l’onglet Crédits IA.", "AI model cost: available in the AI Credits tab.")}</p>
    </div>
  );
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function ExportButtons({ view, t }: { view: StatisticsViewKey; t: Translate }) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const kinds: { kind: "summary" | "monthly" | "companies"; fr: string; en: string }[] = [
    { kind: "summary", fr: "Synthèse", en: "Summary" },
    { kind: "monthly", fr: "Mensuel", en: "Monthly" },
    { kind: "companies", fr: "Entreprises", en: "Companies" },
  ];
  const run = async (kind: string) => {
    setBusy(kind);
    setError("");
    try {
      const response = await apiFetch(`/api/v1/platform/reports/export?view=${view}&kind=${kind}`, { cache: "no-store" });
      downloadBlob(await response.blob(), `avenqo-${view}-${kind}.csv`);
    } catch {
      setError(t("Export impossible. Réessayez.", "Export failed. Try again."));
    } finally {
      setBusy("");
    }
  };
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t("Exports CSV", "CSV exports")}>
      {kinds.map((item) => (
        <button key={item.kind} type="button" disabled={busy !== ""} onClick={() => void run(item.kind)} className="inline-flex items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold hover:bg-slate-50 disabled:opacity-60 dark:border-white/10 dark:hover:bg-white/[0.04]">
          <Download size={13} aria-hidden="true" />CSV · {t(item.fr, item.en)}
        </button>
      ))}
      {error && <span role="alert" className="text-xs text-red-600">{error}</span>}
    </div>
  );
}

export function InfrastructureCostForm({ onRecorded, t }: { onRecorded: () => void; t: Translate }) {
  const now = new Date();
  const [period, setPeriod] = useState(`${now.getUTCFullYear()}-${String(now.getUTCMonth() + 1).padStart(2, "0")}`);
  const [provider, setProvider] = useState("");
  const [category, setCategory] = useState("");
  const [currency, setCurrency] = useState("CAD");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [saving, setSaving] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const major = Number(amount.replace(",", "."));
    if (!Number.isFinite(major) || major < 0) {
      setMessage({ tone: "error", text: t("Montant invalide.", "Invalid amount.") });
      return;
    }
    setSaving(true);
    setMessage(null);
    try {
      await apiFetch("/api/v1/platform/infrastructure-costs", {
        method: "POST",
        body: JSON.stringify({
          period, provider: provider.trim(), category: category.trim(), currency: currency.trim().toUpperCase(),
          amount_minor: Math.round(major * 100), note: note.trim() || null,
        }),
      });
      setMessage({ tone: "ok", text: t("Coût enregistré. Une correction se fait en ajoutant une nouvelle entrée.", "Cost recorded. Correct it by adding a new entry.") });
      setAmount("");
      setNote("");
      onRecorded();
    } catch (error) {
      const forbidden = error instanceof ApiRequestError && error.status === 403;
      setMessage({
        tone: "error",
        text: forbidden
          ? t("Réservé au rôle Finance de la plateforme.", "Reserved to the platform Finance role.")
          : t("Enregistrement impossible. Vérifiez les champs.", "Could not record. Check the fields."),
      });
    } finally {
      setSaving(false);
    }
  };

  const field = "w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-white/[0.04]";
  return (
    <form onSubmit={submit} aria-label={t("Saisir un coût d’infrastructure", "Record an infrastructure cost")} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <label className="text-xs font-medium">{t("Période (AAAA-MM)", "Period (YYYY-MM)")}<input required pattern="\d{4}-(0[1-9]|1[0-2])" value={period} onChange={(event) => setPeriod(event.target.value)} className={field} /></label>
      <label className="text-xs font-medium">{t("Fournisseur", "Provider")}<input required maxLength={80} value={provider} onChange={(event) => setProvider(event.target.value)} className={field} /></label>
      <label className="text-xs font-medium">{t("Catégorie", "Category")}<input required maxLength={80} value={category} onChange={(event) => setCategory(event.target.value)} className={field} /></label>
      <label className="text-xs font-medium">{t("Devise", "Currency")}<input required minLength={3} maxLength={3} value={currency} onChange={(event) => setCurrency(event.target.value)} className={field} /></label>
      <label className="text-xs font-medium">{t("Montant", "Amount")}<input required inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} className={field} /></label>
      <label className="text-xs font-medium">{t("Note interne (facultative)", "Internal note (optional)")}<input maxLength={240} value={note} onChange={(event) => setNote(event.target.value)} className={field} /></label>
      <div className="flex items-center gap-3 sm:col-span-2 lg:col-span-3">
        <button type="submit" disabled={saving} className="rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">{t("Enregistrer", "Record")}</button>
        {message && <p role={message.tone === "error" ? "alert" : "status"} className={`text-xs ${message.tone === "error" ? "text-red-600" : "text-emerald-700 dark:text-emerald-300"}`}>{message.text}</p>}
      </div>
    </form>
  );
}

function InfrastructureCard({ statistics, locale, t, onReload }: { statistics: PlatformStatistics; locale: string; t: Translate; onReload: () => void }) {
  const infra = statistics.infrastructure_costs;
  return (
    <section className={surface} aria-labelledby="stats-infra-title">
      <h2 id="stats-infra-title" className="font-semibold">{t("Coûts d’infrastructure (saisis par la Finance)", "Infrastructure costs (typed by Finance)")}</h2>
      {infra.status === "stored" ? (
        <div className="mt-3 grid gap-4 sm:grid-cols-2">
          <div><p className="text-xs text-slate-500">{t("Mois courant", "Current month")}</p><Amounts values={infra.current_month ?? []} locale={locale} empty={t("Aucune entrée ce mois", "No entry this month")} /></div>
          <div><p className="text-xs text-slate-500">{t("12 derniers mois", "Trailing 12 months")}</p><Amounts values={infra.trailing_12_months ?? []} locale={locale} empty="—" /></div>
          {!!infra.by_provider?.length && (
            <ul className="text-sm sm:col-span-2">
              {infra.by_provider.map((row) => <li key={`${row.provider}-${row.currency}`} className="flex justify-between border-t border-slate-100 py-2 first:border-0 dark:border-white/[0.05]"><span>{row.provider}</span><span className="tabular-nums">{amountLabel({ currency: row.currency, amount_minor: row.amount_minor }, locale)}</span></li>)}
            </ul>
          )}
        </div>
      ) : (
        <p className="mt-3 rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-3 text-xs text-slate-600 dark:border-white/10 dark:bg-white/[0.02] dark:text-slate-300">
          {infra.status === "not_granted"
            ? t("Indisponible : la migration 0108 n’est pas encore appliquée à cette base.", "Unavailable: migration 0108 is not yet applied to this database.")
            : t("Indisponible : aucun coût n’a encore été saisi. Aucun coût n’est estimé ni inventé.", "Unavailable: no cost has been entered yet. No cost is estimated or invented.")}
        </p>
      )}
      <details className="mt-4">
        <summary className="cursor-pointer text-sm font-semibold">{t("Saisir un coût", "Record a cost")}</summary>
        <div className="mt-3"><InfrastructureCostForm onRecorded={onReload} t={t} /></div>
      </details>
    </section>
  );
}

function CompaniesDiagnostics({ companies, view, locale, t }: { companies: Company[]; view: StatisticsView; locale: string; t: Translate }) {
  const [search, setSearch] = useState("");
  const [plan, setPlan] = useState("all");
  const [code, setCode] = useState("all");
  const [limit, setLimit] = useState(15);
  const scoped = useMemo(() => companies.filter((company) => view.classes.includes(company.classification)), [companies, view.classes]);
  const plans = useMemo(() => [...new Set(scoped.map((company) => company.plan))].sort(), [scoped]);
  const codes = useMemo(() => [...new Set(scoped.flatMap((company) => company.diagnostics ?? []))].sort(), [scoped]);
  const rows = scoped
    .filter((company) => (plan === "all" || company.plan === plan) && (code === "all" || (company.diagnostics ?? []).includes(code)) && company.name.toLowerCase().includes(search.trim().toLowerCase()))
    .sort((a, b) => a.name.localeCompare(b.name, locale));
  const select = "rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-white/[0.04]";
  return (
    <section className={surface} aria-labelledby="stats-companies-title">
      <h2 id="stats-companies-title" className="font-semibold">{t("Diagnostic par entreprise", "Per-company diagnostic")}</h2>
      <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{t("Explique chaque zéro ou valeur indisponible. La classification n’est jamais déduite du nom.", "Explains every zero or unavailable value. Classification is never inferred from the name.")}</p>
      <div className="mt-4 flex flex-wrap gap-3">
        <input aria-label={t("Rechercher une entreprise", "Search a company")} placeholder={t("Rechercher", "Search")} value={search} onChange={(event) => { setSearch(event.target.value); setLimit(15); }} className={select} />
        <select aria-label={t("Filtrer par forfait", "Filter by plan")} value={plan} onChange={(event) => setPlan(event.target.value)} className={select}>
          <option value="all">{t("Tous les forfaits", "All plans")}</option>
          {plans.map((item) => <option key={item} value={item}>{item}</option>)}
        </select>
        <select aria-label={t("Filtrer par diagnostic", "Filter by diagnostic")} value={code} onChange={(event) => setCode(event.target.value)} className={select}>
          <option value="all">{t("Tous les diagnostics", "All diagnostics")}</option>
          {codes.map((item) => <option key={item} value={item}>{diagnosticLabel(item, t)}</option>)}
        </select>
      </div>
      <div className="mt-4 overflow-x-auto">
        <table aria-label={t("Diagnostic des entreprises", "Company diagnostics")} className="w-full min-w-[760px] text-left text-sm">
          <thead className="text-[11px] uppercase tracking-wide text-slate-500 dark:text-slate-400">
            <tr>
              <th scope="col" className="px-3 py-2">{t("Entreprise", "Company")}</th>
              <th scope="col" className="px-3 py-2">{t("Classe", "Class")}</th>
              <th scope="col" className="px-3 py-2">{t("Forfait · état", "Plan · state")}</th>
              <th scope="col" className="px-3 py-2">{t("Paiements Live / test", "Live / test payments")}</th>
              <th scope="col" className="px-3 py-2">{t("Crédits IA", "AI credits")}</th>
              <th scope="col" className="px-3 py-2">{t("Diagnostic", "Diagnostic")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 align-top dark:divide-white/[0.05]">
            {rows.slice(0, limit).map((company) => (
              <tr key={company.id}>
                <th scope="row" className="px-3 py-2 font-semibold">{company.name}</th>
                <td className="px-3 py-2">{company.classification}</td>
                <td className="px-3 py-2">{company.plan} · {company.billing_status}</td>
                <td className="px-3 py-2 tabular-nums">{company.payment_profile?.live ?? 0} / {company.payment_profile?.test_mode ?? 0}{(company.payment_profile?.unknown ?? 0) > 0 ? ` (+${company.payment_profile?.unknown} ${t("inconnu", "unknown")})` : ""}</td>
                <td className="px-3 py-2 tabular-nums">
                  {company.ai_credits_used != null ? compactNumber(company.ai_credits_used, locale) : company.ai_credits_last_recorded != null ? `${t("Antérieur", "Earlier")}: ${compactNumber(company.ai_credits_last_recorded, locale)}` : t("Indisponible", "Unavailable")}
                </td>
                <td className="px-3 py-2">
                  <ul className="flex flex-wrap gap-1">
                    {(company.diagnostics ?? []).map((item) => <li key={item} className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] dark:bg-white/[0.07]">{diagnosticLabel(item, t)}</li>)}
                    {!(company.diagnostics ?? []).length && <li className="text-xs text-slate-500">—</li>}
                  </ul>
                </td>
              </tr>
            ))}
            {!rows.length && <tr><td colSpan={6} className="px-3 py-6 text-center text-slate-500">{t("Aucune entreprise pour ces filtres.", "No company for these filters.")}</td></tr>}
          </tbody>
        </table>
      </div>
      {rows.length > limit && <button type="button" onClick={() => setLimit(limit + 15)} className="mt-3 text-sm font-semibold text-blue-600 dark:text-cyan-300">{t("Afficher plus", "Show more")} ({rows.length - limit})</button>}
    </section>
  );
}

export function StatisticsPanel({ data, locale, t, onReload }: { data: Overview; locale: string; t: Translate; onReload: () => void }) {
  const statistics = data.statistics;
  const [preferences, setPreferences] = useState<StatisticsPreferences>(() => loadStatisticsPreferences());
  const [currencyChoice, setCurrencyChoice] = useState("");

  useEffect(() => {
    const refresh = () => setPreferences(loadStatisticsPreferences());
    window.addEventListener("avenqo:statistics-preferences", refresh);
    return () => window.removeEventListener("avenqo:statistics-preferences", refresh);
  }, []);

  if (!statistics) {
    return (
      <section className={surface}>
        <h2 className="text-sm font-semibold">{t("Statistiques détaillées indisponibles", "Detailed statistics unavailable")}</h2>
        <p className="mt-1 text-xs text-slate-500">{t("Le serveur n’a pas fourni la section statistiques. Aucune valeur n’est inventée.", "The server did not provide the statistics section. No value is invented.")}</p>
      </section>
    );
  }

  const view = statistics.views[preferences.view];
  const currencies = currenciesOf(statistics);
  const currency = currencies.includes(currencyChoice) ? currencyChoice : currencies[0] ?? "CAD";
  const months = visibleMonths(statistics, preferences.months);
  const update = (next: Partial<StatisticsPreferences>) => {
    const merged = { ...preferences, ...next };
    setPreferences(merged);
    saveStatisticsPreferences(merged);
  };
  const label = t(view.label_fr, view.label_en);
  const revenueView = view.counts_as_commercial_revenue;
  const nonRevenueTotal = (list: CurrencyAmount[]) => list.length > 0;
  const hasExcluded = nonRevenueTotal(view.money.stripe_test_mode) || nonRevenueTotal(view.money.cashed_live_non_commercial) || nonRevenueTotal(view.money.unknown_mode);
  const windowRevenue = months.reduce((sum, month) => sum + (view.monthly.find((row) => row.month === month && row.currency === currency)?.revenue_commercial_live ?? 0), 0);

  return (
    <div className="space-y-6" data-testid="platform-statistics">
      <section className="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm dark:border-white/[0.07] dark:bg-[#0b192a] sm:p-8">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
          <div className="min-w-0">
            <div className="mb-3 inline-flex items-center gap-2 text-xs font-bold uppercase tracking-[0.16em] text-blue-600 dark:text-cyan-300"><BarChart3 size={14} />{t("Statistiques", "Statistics")}</div>
            <h2 className="text-2xl font-bold tracking-tight">{t("Test, commercial et consolidé", "Test, commercial and consolidated")}</h2>
            <p className="mt-2 max-w-3xl text-sm text-slate-500 dark:text-slate-400">{t("Un paiement fictif (Stripe test, entreprise test/démo/à vérifier) n’est jamais un revenu commercial. Chaque vue porte une étiquette explicite.", "A fictitious payment (Stripe test, test/demo/to-verify company) is never commercial revenue. Every view carries an explicit label.")}</p>
          </div>
          <div className="flex w-fit items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-600 dark:border-white/10 dark:bg-white/[0.03] dark:text-slate-300"><LockKeyhole size={14} />{t("Métadonnées SaaS seulement", "SaaS metadata only")}</div>
        </div>
        <div role="tablist" aria-label={t("Vue statistique", "Statistics view")} className="mt-6 flex flex-wrap gap-2">
          {VIEW_ORDER.map((key) => {
            const item = statistics.views[key];
            const selected = key === preferences.view;
            return (
              <button key={key} role="tab" type="button" aria-selected={selected} onClick={() => update({ view: key })} className={`rounded-xl border px-4 py-2 text-sm font-semibold ${selected ? "border-blue-600 bg-blue-600 text-white" : "border-slate-200 hover:bg-slate-50 dark:border-white/10 dark:hover:bg-white/[0.04]"}`}>
                {t(item.label_fr, item.label_en)}
              </button>
            );
          })}
        </div>
        <div data-testid="view-banner" role="status" className={`mt-4 flex items-start gap-3 rounded-xl border px-4 py-3 text-sm ${revenueView ? "border-blue-200 bg-blue-50 text-blue-900 dark:border-blue-400/30 dark:bg-blue-400/10 dark:text-blue-100" : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-400/30 dark:bg-amber-400/10 dark:text-amber-100"}`}>
          <ShieldAlert size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          <div>
            <p className="font-semibold">{label}</p>
            <p className="text-xs">{t(view.description_fr, view.description_en)}</p>
            <p className="mt-1 text-xs font-semibold">{revenueView ? t("Cette vue contient le revenu commercial réel (Stripe Live, entreprises commerciales).", "This view contains real commercial revenue (Stripe Live, commercial companies).") : t("Aucun montant de cette vue n’est un revenu commercial.", "No amount in this view is commercial revenue.")}</p>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <label className="text-xs font-medium">{t("Fenêtre", "Window")}
            <select value={preferences.months} onChange={(event) => update({ months: Number(event.target.value) as StatisticsPreferences["months"] })} className="ml-2 rounded-lg border border-slate-200 bg-white px-2 py-1 text-sm dark:border-white/10 dark:bg-white/[0.04]">
              <option value={3}>3 {t("mois", "months")}</option>
              <option value={6}>6 {t("mois", "months")}</option>
              <option value={12}>12 {t("mois", "months")}</option>
            </select>
          </label>
          <label className="text-xs font-medium">{t("Devise", "Currency")}
            <select value={currency} onChange={(event) => setCurrencyChoice(event.target.value)} className="ml-2 rounded-lg border border-slate-200 bg-white px-2 py-1 text-sm dark:border-white/10 dark:bg-white/[0.04]">
              {(currencies.length ? currencies : ["CAD"]).map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
          <ExportButtons view={preferences.view} t={t} />
        </div>
      </section>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label={t("Indicateurs", "Indicators")}>
        <Kpi testId="kpi-revenue" tone={revenueView ? "revenue" : "excluded"} label={revenueView ? t("Revenu commercial réel (Stripe Live)", "Real commercial revenue (Stripe Live)") : t("Revenu commercial", "Commercial revenue")} tag={revenueView ? t("Compte comme revenu", "Counts as revenue") : t("Non applicable à cette vue", "Not applicable to this view")}>
          {revenueView ? <Amounts values={view.money.revenue_commercial_live} locale={locale} empty={t("Zéro vérifié", "Verified zero")} /> : <p className="text-xl font-bold">—</p>}
        </Kpi>
        {revenueView && (
          <>
          <Kpi testId="kpi-mrr" tone="revenue" label={t("MRR commercial (factures Live)", "Commercial MRR (Live invoices)")} tag={t("Jamais dérivé du catalogue", "Never derived from the catalog")}>
            <Amounts values={statistics.recurring.mrr} locale={locale} empty={t("Aucun abonnement commercial facturé en Live", "No commercial subscription billed in Live")} />
          </Kpi>
          <Kpi testId="kpi-arr" tone="revenue" label={t("ARR commercial", "Commercial ARR")} tag={`${statistics.recurring.subscriptions_counted} ${t("abonnement(s) comptés", "subscription(s) counted")}`}>
            <Amounts values={statistics.recurring.arr} locale={locale} empty={t("Aucun ARR calculable", "No ARR computable")} />
          </Kpi>
          <Kpi testId="kpi-history" label={t("Revenu historique commercial Live", "Historical commercial Live revenue")} tag={statistics.historical_revenue.first_cash_month ? `${t("Premier encaissement", "First cash")}: ${statistics.historical_revenue.first_cash_month}` : t("Aucun encaissement Live commercial", "No commercial Live cash")}>
            <Amounts values={statistics.historical_revenue.all_time} locale={locale} empty={t("Zéro vérifié", "Verified zero")} />
          </Kpi>
          </>
        )}
        {hasExcluded && (
          <>
            <Kpi testId="kpi-test-mode" tone="excluded" label={t("Transactions Stripe test", "Stripe test transactions")} tag={t("Hors revenu", "Not revenue")}>
              <Amounts values={view.money.stripe_test_mode} locale={locale} empty={t("Aucune", "None")} />
            </Kpi>
            <Kpi testId="kpi-live-non-commercial" tone="excluded" label={t("Encaissé Live — entreprises non commerciales", "Live cash — non-commercial companies")} tag={t("Hors revenu", "Not revenue")}>
              <Amounts values={view.money.cashed_live_non_commercial} locale={locale} empty={t("Aucun", "None")} />
            </Kpi>
          </>
        )}
        <Kpi label={t("Entreprises", "Companies")} tag={Object.entries(view.companies.by_classification).map(([name, count]) => `${name}: ${count}`).join(" · ")}>
          <p className="text-3xl font-bold tabular-nums">{compactNumber(view.companies.total, locale)}</p>
        </Kpi>
        <Kpi label={t("Abonnements payants actifs (encaissement Live)", "Active paid subscriptions (Live cash)")} tag={`${view.subscriptions.active_no_payment} ${t("actifs sans paiement", "active without payment")} · ${view.subscriptions.trialing} ${t("essais", "trials")}`}>
          <p className="text-3xl font-bold tabular-nums">{compactNumber(view.subscriptions.paid_active_cashed, locale)}</p>
        </Kpi>
      </section>

      <section className={surface} aria-labelledby="stats-monthly-title">
        <h2 id="stats-monthly-title" className="font-semibold">{t("Encaissements mensuels", "Monthly collections")}</h2>
        <p className="mb-4 mt-1 text-xs text-slate-500 dark:text-slate-400">
          {t("Barres pleines = revenu commercial. Barres hachurées = argent hors revenu. Survolez ou cliquez un mois.", "Solid bars = commercial revenue. Hatched bars = money that is not revenue. Hover or click a month.")}
          {revenueView && ` ${t("Total fenêtre", "Window total")}: ${amountLabel({ currency, amount_minor: windowRevenue }, locale)}`}
        </p>
        <MonthlyChart key={`${preferences.view}-${currency}`} rows={view.monthly} months={months} currency={currency} view={view} locale={locale} t={t} />
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <article className={surface}>
          <h2 className="mb-4 font-semibold">{t("Abonnements : actif ≠ payé", "Subscriptions: active ≠ paid")}</h2>
          <SubscriptionDonut view={view} locale={locale} t={t} />
        </article>
        <article className={surface}>
          <h2 className="mb-4 font-semibold">{t("Crédits IA", "AI credits")}</h2>
          <AiCreditsCard view={view} locale={locale} t={t} />
          {view.money.revenue_credit_packs.length > 0 && revenueView && (
            <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">{t("Packs de crédits (Live commercial)", "Credit packs (commercial Live)")}: {view.money.revenue_credit_packs.map((amount) => amountLabel(amount, locale)).join(" · ")}</p>
          )}
        </article>
        <article className={surface}>
          <h2 className="mb-4 font-semibold">{t("Forfaits", "Plans")}</h2>
          <HorizontalBars entries={Object.entries(view.plans).sort((a, b) => b[1] - a[1])} locale={locale} empty={t("Aucune entreprise", "No company")} />
        </article>
        <article className={surface}>
          <h2 className="mb-1 font-semibold">{t("Modules activés", "Enabled modules")}</h2>
          <p className="mb-4 text-xs text-slate-500 dark:text-slate-400">
            {t("Base : modules activés (pas d’événements d’usage). Moyenne", "Basis: enabled modules (no usage events). Average")}: {view.modules.average_modules_per_company}
          </p>
          <HorizontalBars entries={view.modules.by_module.map((item) => [item.name || item.code, item.companies] as [string, number])} locale={locale} empty={t("Aucun module activé", "No module enabled")} />
        </article>
      </section>

      <InfrastructureCard statistics={statistics} locale={locale} t={t} onReload={onReload} />
      <CompaniesDiagnostics companies={data.companies} view={view} locale={locale} t={t} />
    </div>
  );
}
