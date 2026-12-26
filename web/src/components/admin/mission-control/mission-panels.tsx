"use client";

import { useState, type KeyboardEvent, type ReactNode } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  CheckCircle2,
  Cpu,
  HeartPulse,
  History,
  Info,
  LineChart,
  RefreshCw,
  Sparkles,
  UserPlus,
  XOctagon,
} from "lucide-react";
import type { Company, CompanyScope, Overview, PlatformNotification, StatisticsView } from "../platform-types";
import { AvailabilityStrip, HorizontalBars, StackedBarChart } from "./mission-bars";
import { DonutChart, LineAreaChart, monthLabel, type ChartSeries } from "./mission-charts";
import { availabilitySummary, LOW_COVERAGE_PERCENT, mrrCurrenciesOf, mrrSeriesFor, mrrViewFor, type MetricState, type MetricsStats, type PmcMetrics } from "./pmc-metrics";
import {
  aiUsageRows,
  axisMoney,
  healthRows,
  missionAlerts,
  moneyCompact,
  planDisplayName,
  planSlices,
  recentActivity,
  relativeTime,
  statisticsViewFor,
  type AlertKind,
  type HealthRow,
  type MissionAlert,
  type MoneySeries,
  type Tone,
} from "./mission-model";

export type Translate = (french: string, english: string) => string;

const PLAN_COLORS: Record<string, string> = {
  base: "#38bdf8",
  professional: "#8b5cf6",
  enterprise: "#f59e0b",
  demo: "#22e58f",
  test: "#8aa0c8",
};
const FALLBACK_COLORS = ["#38bdf8", "#8b5cf6", "#f59e0b", "#22e58f", "#f472b6", "#8aa0c8"];

function plural(count: number, one: [string, string], many: [string, string], t: Translate) {
  return count === 1 ? t(one[0], one[1]) : t(many[0], many[1]);
}

export function Panel({
  title,
  subtitle,
  icon,
  action,
  children,
  testId,
  className = "",
  headerExtra,
}: {
  title: string;
  subtitle?: string;
  icon: ReactNode;
  action?: { label: string; onClick: () => void };
  children: ReactNode;
  testId?: string;
  className?: string;
  headerExtra?: ReactNode;
}) {
  return (
    <section className={`mc-panel ${className}`} data-testid={testId} aria-label={title} title={subtitle}>
      <header className="mc-panel-head">
        <span className="mc-panel-icon-wrap" aria-hidden="true">{icon}</span>
        <h2>{title}</h2>
        {headerExtra}
        {action && (
          <button type="button" className="mc-link" onClick={action.onClick}>
            {action.label}
            <ArrowRight size={14} aria-hidden="true" />
          </button>
        )}
      </header>
      {children}
    </section>
  );
}

export function EmptyNote({ title, body }: { title: string; body: string }) {
  return (
    <div className="mc-empty" role="status">
      <strong>{title}</strong>
      <span>{body}</span>
    </div>
  );
}

export type TrendRange = 3 | 6 | 12;
type TrendTab = "revenue" | "mrr" | "movements" | "payments";

function Segmented<T extends string | number>({ label, value, options, onChange }: {
  label: string;
  value: T;
  options: Array<{ value: T; label: string }>;
  onChange: (value: T) => void;
}) {
  return (
    <div className="mc-range" role="group" aria-label={label}>
      {options.map((option) => (
        <button key={String(option.value)} type="button" aria-pressed={value === option.value} onClick={() => onChange(option.value)}>
          {option.label}
        </button>
      ))}
    </div>
  );
}

function TabList<T extends string>({ label, value, options, onChange }: {
  label: string;
  value: T;
  options: Array<{ value: T; label: string }>;
  onChange: (value: T) => void;
}) {
  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = options.findIndex((option) => option.value === value);
    const delta = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!delta) return;
    event.preventDefault();
    const next = options[(index + delta + options.length) % options.length];
    onChange(next.value);
    event.currentTarget.querySelector<HTMLButtonElement>(`[data-tab="${next.value}"]`)?.focus();
  };
  return (
    <div className="mc-tabs" role="tablist" aria-label={label} onKeyDown={move}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="tab"
          data-tab={option.value}
          aria-selected={value === option.value}
          tabIndex={value === option.value ? 0 : -1}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function RevenuePanel({
  money,
  scope,
  locale,
  range,
  onRangeChange,
  metrics,
  t,
}: {
  money: MoneySeries | null;
  scope: CompanyScope;
  locale: string;
  range: TrendRange;
  onRangeChange: (value: TrendRange) => void;
  metrics: PmcMetrics;
  t: Translate;
}) {
  const [tab, setTab] = useState<TrendTab>("revenue");
  const [currencyPick, setCurrencyPick] = useState<string | null>(null);
  const view = statisticsViewFor(scope);
  const live = view !== "test" && scope !== "internal";
  const withTest = view !== "commercial";
  const currency = money?.currency ?? "CAD";
  const nonCommercialLabel = scope === "internal" ? t("Paiements internes (hors revenu)", "Internal payments (ex-revenue)") : t("Paiements test", "Test payments");

  const revenueSeries: ChartSeries[] = [];
  if (money) {
    if (live) {
      revenueSeries.push({ key: "revenue", label: t("Revenus Live", "Live revenue"), values: money.revenue, color: "#22d3ee" });
      revenueSeries.push({ key: "subscriptions", label: t("Abonnements", "Subscriptions"), values: money.subscriptions, color: "#8b5cf6" });
    }
    if (withTest) {
      revenueSeries.push({ key: "test", label: nonCommercialLabel, values: money.testMode, color: "#f5a524", dashed: true });
    }
  }
  const paymentSeries: ChartSeries[] = [];
  if (money) {
    if (live) {
      paymentSeries.push({ key: "subscriptions", label: t("Abonnements", "Subscriptions"), values: money.subscriptions, color: "#8b5cf6" });
      paymentSeries.push({ key: "packs", label: t("Packs de crédits", "Credit packs"), values: money.creditPacks, color: "#22d3ee" });
    }
    if (withTest) {
      paymentSeries.push({ key: "test", label: nonCommercialLabel, values: money.testMode, color: "#f5a524" });
    }
  }
  const hasRevenue = revenueSeries.some((entry) => entry.values.some((value) => value > 0));

  const mrrScope = view === "test" ? "test" : "commercial";
  const mrrView = scope !== "internal" && metrics.mrr.state === "ready" ? mrrViewFor(metrics.mrr.data, mrrScope) : null;
  const currencies = mrrCurrenciesOf(mrrView);
  const mrrCurrency = currencyPick && currencies.includes(currencyPick)
    ? currencyPick
    : currencies.includes(currency) ? currency : currencies[0] ?? currency;
  const points = mrrSeriesFor(mrrView, mrrCurrency, range);
  const mrrMonths = points.map((point) => point.month);
  const mrrChartSeries: ChartSeries[] = [
    { key: "mrr", label: "MRR", values: points.map((point) => point.closingMinor), color: "#22d3ee" },
    { key: "arr", label: "ARR", values: points.map((point) => point.arrMinor), color: "#8b5cf6", dashed: true },
  ];
  const movementSeries: ChartSeries[] = [
    { key: "new", label: t("Nouveau", "New"), values: points.map((point) => point.newMinor + point.reactivationMinor), color: "#22e58f" },
    { key: "expansion", label: "Expansion", values: points.map((point) => point.expansionMinor), color: "#38bdf8" },
    { key: "contraction", label: t("Contraction", "Contraction"), values: points.map((point) => point.contractionMinor), color: "#f5a524" },
    { key: "churn", label: t("Résiliation", "Churn"), values: points.map((point) => point.churnMinor), color: "#ff5d73" },
  ];
  const mrrEmptyTitle = scope === "internal"
    ? t("MRR commercial hors périmètre", "Commercial MRR outside this scope")
    : metrics.mrr.state === "loading"
    ? t("Chargement de l’historique MRR…", "Loading MRR history…")
    : mrrView?.status === "zero"
      ? t("Aucune facture récurrente enregistrée sur la période", "No recurring invoice recorded in this period")
      : points.length === 1
        ? t("Historique MRR en cours de constitution", "MRR history is being built")
        : t("Historique MRR non enregistré", "MRR history not recorded");
  const mrrEmptyBody = scope === "internal" ? t("Les comptes internes ne sont pas des revenus commerciaux.", "Internal accounts are not commercial revenue.") : t(
    "Le MRR est calculé à partir des abonnements récurrents actifs, jamais à partir des revenus mensuels encaissés. Il apparaît ici dès que deux mois sont enregistrés.",
    "MRR is computed from active recurring subscriptions, never from monthly cash-in revenue. It appears here once two months are recorded.",
  );
  const mrrMoney = (value: number) => moneyCompact(value, mrrCurrency, locale);

  const rangeOptions: Array<{ value: TrendRange; label: string }> = [
    { value: 3, label: t("3 mois", "3 months") },
    { value: 6, label: t("6 mois", "6 months") },
    { value: 12, label: t("12 mois", "12 months") },
  ];
  const emptyBody = t(
    "Seuls les paiements Live d’entreprises commerciales comptent comme revenus. Les paiements Stripe test ne sont jamais comptés.",
    "Only Live payments from commercial companies count as revenue. Stripe test payments are never counted.",
  );
  const money$ = (value: number) => moneyCompact(value, currency, locale);
  return (
    <Panel
      title={scope === "internal" ? t("Encaissements internes (hors revenu)", "Internal collections (ex-revenue)") : t("Évolution des revenus SaaS", "SaaS revenue trend")}
      icon={<LineChart className="mc-panel-icon" size={22} />}
      testId="mission-revenue"
      headerExtra={(
        <div className="mc-panel-tools">
          <TabList
            label={t("Type de graphique", "Chart type")}
            value={tab}
            options={[
              { value: "revenue", label: t("Encaissements", "Cash-in") },
              { value: "payments", label: t("Histogramme", "Histogram") },
              { value: "mrr", label: "MRR · ARR" },
              { value: "movements", label: t("Mouvements MRR", "MRR movements") },
            ]}
            onChange={setTab}
          />
          <Segmented label={t("Période du graphique", "Chart period")} value={range} options={rangeOptions} onChange={onRangeChange} />
        </div>
      )}
    >
      {tab === "revenue" && (money && hasRevenue ? (
        <LineAreaChart
          months={money.months}
          series={revenueSeries}
          currency={currency}
          locale={locale}
          ariaLabel={`${t("Revenus mensuels encaissés en", "Monthly cash-in revenue in")} ${currency}`}
          legendLabel={t("Séries affichées", "Displayed series")}
        />
      ) : (
        <EmptyNote
          title={money
            ? t("Aucun encaissement enregistré sur la période", "No payment recorded in this period")
            : t("Statistiques de revenus non évaluées", "Revenue statistics not evaluated")}
          body={emptyBody}
        />
      ))}
      {tab === "payments" && (money && hasRevenue ? (
        <StackedBarChart
          testId="mission-payments-chart"
          categories={money.months.map((month) => ({ key: month, label: monthLabel(month, locale, false), title: monthLabel(month, locale, true) }))}
          series={paymentSeries}
          ariaLabel={`${t("Encaissements mensuels par origine en", "Monthly cash-in by origin in")} ${currency}`}
          legendLabel={t("Séries affichées", "Displayed series")}
          formatValue={money$}
          formatAxis={(value) => axisMoney(value, currency, locale)}
        />
      ) : (
        <EmptyNote
          title={money
            ? t("Aucun encaissement enregistré sur la période", "No payment recorded in this period")
            : t("Statistiques de revenus non évaluées", "Revenue statistics not evaluated")}
          body={emptyBody}
        />
      ))}
      {(tab === "mrr" || tab === "movements") && (
        <>
          {(currencies.length > 1 || mrrScope === "test") && (
            <div className="mc-chart-meta">
              {mrrScope === "test" && <span className="mc-badge" data-tone="warn">{t("Test — hors revenu", "Test — excluded from revenue")}</span>}
              {currencies.length > 1 && (
                <Segmented
                  label={t("Devise", "Currency")}
                  value={mrrCurrency}
                  options={currencies.map((code) => ({ value: code, label: code }))}
                  onChange={setCurrencyPick}
                />
              )}
            </div>
          )}
          {points.length >= 2 && tab === "mrr" && (
            <LineAreaChart
              testId="mission-mrr-chart"
              months={mrrMonths}
              series={mrrChartSeries}
              currency={mrrCurrency}
              locale={locale}
              ariaLabel={`${t("Historique MRR et ARR en", "MRR and ARR history in")} ${mrrCurrency}`}
              legendLabel={t("Séries affichées", "Displayed series")}
              initiallyHidden={["arr"]}
            />
          )}
          {points.length >= 2 && tab === "movements" && (
            <StackedBarChart
              testId="mission-mrr-movements-chart"
              categories={points.map((point) => ({ key: point.month, label: monthLabel(point.month, locale, false), title: monthLabel(point.month, locale, true) }))}
              series={movementSeries}
              ariaLabel={`${t("Mouvements MRR mensuels en", "Monthly MRR movements in")} ${mrrCurrency}`}
              legendLabel={t("Séries affichées", "Displayed series")}
              formatValue={mrrMoney}
              formatAxis={(value) => axisMoney(value, mrrCurrency, locale)}
            />
          )}
          {points.length < 2 && <EmptyNote title={mrrEmptyTitle} body={mrrEmptyBody} />}
        </>
      )}
      {money && money.otherCurrencies.length > 0 && tab !== "mrr" && (
        <p className="mc-note">
          {t("Autres devises non converties, non affichées :", "Other currencies, not converted and not shown:")} {money.otherCurrencies.join(", ")}
        </p>
      )}
    </Panel>
  );
}

type PlanTab = "plans" | "modules";

export function PlanMixPanel({
  view,
  plans,
  locale,
  t,
}: {
  view: StatisticsView | null;
  plans: Record<string, number> | undefined;
  locale: string;
  t: Translate;
}) {
  const [tab, setTab] = useState<PlanTab>("plans");
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const slices = planSlices(view?.plans ?? plans);
  const total = slices.reduce((sum, slice) => sum + slice.count, 0);
  const formatter = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  const donut = slices.map((slice, index) => ({
    key: slice.code,
    label: planDisplayName(slice.code, t),
    value: slice.count,
    color: PLAN_COLORS[slice.code.toLowerCase()] ?? FALLBACK_COLORS[index % FALLBACK_COLORS.length],
  }));
  const subscriptions = view?.subscriptions;
  const modules = view?.modules;
  const moduleRows = (modules?.by_module ?? [])
    .filter((entry) => entry.companies > 0)
    .sort((a, b) => b.companies - a.companies)
    .map((entry) => ({
      key: entry.code,
      label: entry.name || entry.code,
      value: entry.companies,
      detail: `${formatter.format(entry.companies)} ${entry.companies === 1 ? t("entreprise", "company") : t("entreprises", "companies")}`,
    }));
  const modulesKnown = modules && modules.status !== "unavailable";
  return (
    <Panel
      title={t("Répartition des abonnements", "Subscription mix")}
      icon={<Sparkles className="mc-panel-icon" size={22} />}
      testId="mission-plan-mix"
      headerExtra={(
        <TabList
          label={t("Vue de la répartition", "Mix view")}
          value={tab}
          options={[{ value: "plans", label: t("Plans", "Plans") }, { value: "modules", label: t("Modules", "Modules") }]}
          onChange={setTab}
        />
      )}
    >
      {tab === "modules" ? (
        modulesKnown && moduleRows.length > 0 ? (
          <>
            <HorizontalBars rows={moduleRows} testId="mission-modules-histogram" ariaLabel={t("Entreprises par module activé", "Companies per enabled module")} />
            <p className="mc-note">
              {t("Moyenne de modules par entreprise :", "Average modules per company:")} {formatter.format(modules.average_modules_per_company)}
            </p>
          </>
        ) : (
          <EmptyNote
            title={t("Aucun module activé enregistré", "No enabled module recorded")}
            body={t(
              "Le décompte compte les modules activés par entreprise, sans lire aucune donnée métier. Il apparaît dès qu’un module est activé.",
              "The count covers modules enabled per company, without reading any business data. It appears as soon as a module is enabled.",
            )}
          />
        )
      ) : total === 0 ? (
        <EmptyNote
          title={t("Aucune entreprise dans ce périmètre", "No company in this scope")}
          body={t("La répartition par plan apparaît dès qu’une entreprise est rattachée à un plan.", "The plan mix appears as soon as a company is attached to a plan.")}
        />
      ) : (
        <>
          <div className="mc-donut-wrap">
            <DonutChart
              slices={donut}
              centerValue={new Intl.NumberFormat(locale).format(total)}
              centerLabel={t("entreprises", "companies")}
              ariaLabel={t("Répartition des entreprises par plan", "Companies by plan")}
              activeKey={activeKey}
              onActiveChange={setActiveKey}
              formatValue={(slice, share) => `${formatter.format(share)} %`}
            />
            <ul className="mc-legend-list">
              {slices.map((slice, index) => (
                <li
                  key={slice.code}
                  tabIndex={0}
                  data-active={activeKey === slice.code ? "true" : undefined}
                  onPointerEnter={() => setActiveKey(slice.code)}
                  onPointerLeave={() => setActiveKey(null)}
                  onFocus={() => setActiveKey(slice.code)}
                  onBlur={() => setActiveKey(null)}
                >
                  <i style={{ background: donut[index].color }} />
                  <span>{donut[index].label}</span>
                  <b>{formatter.format(slice.percent)} % · {slice.count}</b>
                </li>
              ))}
            </ul>
          </div>
          {subscriptions && (
            <div className="mc-minirow">
              <span>{t("Essais", "Trials")}<b>{subscriptions.trialing}</b></span>
              <span>{t("À risque", "At risk")}<b>{subscriptions.at_risk}</b></span>
              <span>{t("Annulations prévues", "Scheduled cancellations")}<b>{subscriptions.scheduled_cancellation}</b></span>
            </div>
          )}
        </>
      )}
    </Panel>
  );
}

function healthLabel(row: HealthRow, t: Translate): string {
  switch (row.id) {
    case "api": return t("API plateforme", "Platform API");
    case "database": return t("Base de données", "Database");
    case "reconciliation": return t("Rapprochement Stripe", "Stripe reconciliation");
    case "ai": return t("Fournisseurs IA", "AI providers");
    case "voice": return t("Services vocaux", "Voice services");
  }
}

function healthDisplay(row: HealthRow, t: Translate): { text: string; tone: Tone } {
  if (row.state === "ok") return { text: row.detail ? `${t("Opérationnel", "Operational")} · ${row.detail}` : t("Opérationnel", "Operational"), tone: "ok" };
  if (row.state === "late") return { text: row.detail ? `${t("En retard", "Late")} · ${row.detail}` : t("Jamais effectué", "Never run"), tone: "warn" };
  if (row.state === "down") return { text: t("Injoignable", "Unreachable"), tone: "bad" };
  return { text: t("Non évalué", "Not evaluated"), tone: "muted" };
}

export function overallHealthTone(rows: HealthRow[]): "ok" | "warn" | "bad" | "muted" {
  if (rows.some((row) => row.state === "down")) return "bad";
  if (rows.some((row) => row.state === "late")) return "warn";
  return rows.every((row) => row.state === "not_evaluated") ? "muted" : "ok";
}

function componentLabel(component: { labelFr: string; labelEn: string }, locale: string) {
  return locale.toLowerCase().startsWith("fr") ? component.labelFr : component.labelEn;
}

function availabilityCells(metrics: PmcMetrics, locale: string, t: Translate, percent: Intl.NumberFormat) {
  if (metrics.availability.state !== "ready") return [];
  const { components, windowDays, generatedAt } = metrics.availability.data;
  const source = ["api", "database", "artifact_storage"]
    .map((key) => components.find((component) => component.key === key && component.measured && component.daily.length > 0))
    .find(Boolean) ?? components.find((component) => component.measured && component.daily.length > 0);
  if (!source) return [];
  const byDate = new Map(source.daily.map((day) => [day.date, day]));
  const end = new Date(generatedAt);
  const formatter = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });
  return Array.from({ length: windowDays }, (_, offset) => {
    const date = new Date(end.getTime() - (windowDays - 1 - offset) * 86_400_000);
    const key = date.toISOString().slice(0, 10);
    const day = byDate.get(key);
    return {
      key,
      title: `${componentLabel(source, locale)} · ${formatter.format(date)}`,
      percent: day?.uptimePercent ?? null,
      detail: day && day.uptimePercent !== null
        ? `${percent.format(day.uptimePercent)} % · ${day.probes} ${t("contrôles", "checks")}`
        : t("Aucune mesure", "No measurement"),
    };
  });
}

export function IncidentList({ metrics, locale, now, limit, t }: {
  metrics: PmcMetrics;
  locale: string;
  now: Date;
  limit?: number;
  t: Translate;
}) {
  if (metrics.incidents.state !== "ready" || metrics.incidents.data.incidents.length === 0) return null;
  const labels = new Map(metrics.availability.state === "ready"
    ? metrics.availability.data.components.map((component) => [component.key, componentLabel(component, locale)])
    : []);
  const items = metrics.incidents.data.incidents.slice(0, limit);
  return (
    <ul className="mc-incidents" data-testid="mission-incident-history" aria-label={t("Historique des incidents", "Incident history")}>
      {items.map((incident) => (
        <li key={incident.id}>
          <span>{labels.get(incident.component) ?? incident.component} · {incident.ongoing ? t("en cours", "ongoing") : t("résolu", "resolved")}</span>
          <time dateTime={incident.startedAt}>{relativeTime(incident.startedAt, now, locale)}</time>
        </li>
      ))}
    </ul>
  );
}

const GAPS_SHOWN = 3;

function formatSpan(seconds: number, locale: string): string {
  const unit = seconds >= 86_400 ? "day" : seconds >= 3_600 ? "hour" : "minute";
  const value = seconds / (unit === "day" ? 86_400 : unit === "hour" ? 3_600 : 60);
  return new Intl.NumberFormat(locale, { style: "unit", unit, unitDisplay: "short", maximumFractionDigits: value >= 10 ? 0 : 1 }).format(value);
}

export function AvailabilityComponents({ metrics, locale, t }: { metrics: PmcMetrics; locale: string; t: Translate }) {
  const percent = new Intl.NumberFormat(locale, { maximumFractionDigits: 2, minimumFractionDigits: 0 });
  const stamp = new Intl.DateTimeFormat(locale, { dateStyle: "short", timeStyle: "short", timeZone: "UTC" });
  const measured = metrics.availability.state === "ready" ? metrics.availability.data.components.filter((component) => component.measured) : [];
  if (measured.length === 0) return null;
  return (
    <div data-testid="mission-availability-components">
      <p className="mc-note">
        {t(
          "La disponibilité porte uniquement sur les contrôles enregistrés ; les lacunes ne comptent jamais comme disponibles.",
          "Availability covers recorded checks only; gaps never count as available.",
        )}
      </p>
      <ul className="mc-incidents" aria-label={t("Disponibilité par composant", "Availability by component")}>
        {measured.map((component) => {
          const partial = component.coveragePercent !== null && component.coveragePercent < LOW_COVERAGE_PERCENT;
          return (
            <li key={component.key} data-testid={`mission-availability-${component.key}`}>
              <span>
                {componentLabel(component, locale)}{component.uptimePercent !== null ? ` · ${percent.format(component.uptimePercent)} %` : ""}
                {component.coveragePercent !== null && (
                  <small data-tone={partial ? "warn" : undefined}>
                    {" · "}{t("Couverture", "Coverage")} {percent.format(component.coveragePercent)} %
                    {component.expectedProbes !== null ? ` (${component.probes}/${component.expectedProbes} ${t("contrôles", "checks")})` : ""}
                  </small>
                )}
              </span>
              <span>
                {component.current
                  ? component.current.stale
                    ? t("Mesure obsolète", "Stale measurement")
                    : component.current.status === "ok"
                      ? t("Opérationnel", "Operational")
                      : component.current.status === "degraded"
                        ? t("Dégradé", "Degraded")
                        : t("Injoignable", "Unreachable")
                  : t("Non évalué", "Not evaluated")}
              </span>
              {component.coveragePercent !== null && (
                <ul className="mc-gaps" aria-label={`${t("Lacunes de mesure", "Measurement gaps")} · ${componentLabel(component, locale)}`}>
                  {component.gaps.length === 0 ? (
                    <li>{t("Aucune lacune de mesure détectée.", "No measurement gap detected.")}</li>
                  ) : (
                    component.gaps.slice(0, GAPS_SHOWN).map((gap) => (
                      <li key={`${gap.from}-${gap.to}`}>
                        <time dateTime={gap.from}>{stamp.format(new Date(gap.from))}</time> → <time dateTime={gap.to}>{stamp.format(new Date(gap.to))}</time>
                        {" · "}{formatSpan(gap.durationSeconds, locale)}
                      </li>
                    ))
                  )}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function HealthPanel({ data, apiLatencyMs, now, metrics, locale, t, action }: {
  data: Overview;
  apiLatencyMs: number | null;
  now: Date;
  metrics: PmcMetrics;
  locale: string;
  t: Translate;
  action?: { label: string; onClick: () => void };
}) {
  const rows = healthRows(data, { apiLatencyMs, now });
  const summary = availabilitySummary(metrics.availability);
  const percent = new Intl.NumberFormat(locale, { maximumFractionDigits: 2, minimumFractionDigits: 0 });
  const cells = availabilityCells(metrics, locale, t, percent);
  const known = summary?.percent != null;
  return (
    <Panel title={t("Santé de la plateforme", "Platform health")} icon={<HeartPulse className="mc-panel-icon" size={22} />} testId="mission-health" action={action}>
      <ul className="mc-health">
        {rows.map((row) => {
          const display = healthDisplay(row, t);
          return (
            <li key={row.id} data-state={row.state}>
              <span className="mc-health-icon" data-tone={display.tone} aria-hidden="true">
                {display.tone === "ok" ? <CheckCircle2 size={14} /> : display.tone === "muted" ? <Info size={14} /> : <AlertTriangle size={14} />}
              </span>
              <span>{healthLabel(row, t)}</span>
              <span className="mc-health-val" data-tone={display.tone}>{display.text}</span>
            </li>
          );
        })}
        <li data-state={known ? (summary?.partial ? "late" : "ok") : "not_evaluated"} data-testid="mission-availability">
          <span className="mc-health-icon" data-tone={known ? (summary?.partial ? "warn" : "ok") : "muted"} aria-hidden="true">
            {known ? (summary?.partial ? <AlertTriangle size={14} /> : <CheckCircle2 size={14} />) : <Info size={14} />}
          </span>
          <span>{t("Disponibilité mesurée", "Measured availability")}</span>
          <span className="mc-health-val" data-tone={known ? (summary?.partial ? "warn" : "ok") : "muted"}>
            {known ? `${percent.format(summary.percent as number)} % · ${summary.windowDays} ${t("jours", "days")}` : t("Non évalué", "Not evaluated")}
          </span>
        </li>
      </ul>
      {summary?.partial && summary.coveragePercent !== null && (
        <p className="mc-note" data-tone="warn" data-testid="mission-availability-coverage">
          {t(
            "Couverture partielle : la disponibilité ne reflète qu’une partie de la période.",
            "Partial coverage: availability only reflects part of the period.",
          )} {t("Couverture", "Coverage")} {percent.format(summary.coveragePercent)} %
        </p>
      )}
      {cells.length > 0 && <AvailabilityStrip ariaLabel={t("Disponibilité par jour", "Daily availability")} cells={cells} />}
      <IncidentList metrics={metrics} locale={locale} now={now} limit={1} t={t} />
    </Panel>
  );
}

export function AiCreditsPanel({
  companies,
  allowances,
  period,
  locale,
  stats,
  t,
  onDetails,
}: {
  companies: Company[];
  allowances: Record<string, number | null>;
  period: string;
  locale: string;
  stats: MetricState<MetricsStats>;
  t: Translate;
  onDetails: () => void;
}) {
  const [tab, setTab] = useState<"companies" | "history">("companies");
  const history = stats.state === "ready" ? stats.data.aiHistory : [];
  const rows = aiUsageRows(companies, allowances).slice(0, 5);
  const numbers = new Intl.NumberFormat(locale);
  const peak = Math.max(1, ...rows.map((row) => row.allowance ?? row.used));
  return (
    <Panel
      title={t("Utilisation des crédits IA", "AI credit usage")}
      subtitle={`${t("Période", "Period")} ${period || "—"} · ${t("soldes de crédits uniquement", "credit balances only")}`}
      icon={<Cpu className="mc-panel-icon" size={22} />}
      testId="mission-ai-credits"
      action={{ label: t("Détails", "Details"), onClick: onDetails }}
      headerExtra={(
        <TabList
          label={t("Vue des crédits IA", "AI credits view")}
          value={tab}
          options={[{ value: "companies", label: t("Par entreprise", "By company") }, { value: "history", label: t("Historique", "History") }]}
          onChange={setTab}
        />
      )}
    >
      {tab === "history" ? (
        history.length > 0 ? (
          <StackedBarChart
            testId="mission-ai-history-chart"
            categories={history.map((entry) => ({ key: entry.period, label: monthLabel(entry.period, locale, false), title: monthLabel(entry.period, locale, true) }))}
            series={[{ key: "used", label: t("Crédits utilisés", "Credits used"), values: history.map((entry) => entry.creditsUsed), color: "#8b5cf6" }]}
            ariaLabel={t("Crédits IA utilisés par mois", "AI credits used per month")}
            legendLabel={t("Séries affichées", "Displayed series")}
            formatValue={(value) => numbers.format(value)}
            formatAxis={(value) => numbers.format(value)}
          />
        ) : (
          <EmptyNote
            title={stats.state === "loading" ? t("Chargement…", "Loading…") : t("Aucun historique de crédits IA enregistré", "No AI credit history recorded yet")}
            body={t("L’historique ne contient que les mois réellement enregistrés ; rien n’est reconstitué.", "History only contains months that were actually recorded; nothing is back-filled.")}
          />
        )
      ) : rows.length === 0 ? (
        <EmptyNote
          title={t("Aucun solde de crédits IA enregistré ce mois-ci", "No AI credit balance recorded this month")}
          body={t(
            "L’usage par entreprise apparaît dès qu’un solde de la période courante existe. Un solde absent n’est jamais affiché comme zéro.",
            "Per-company usage appears once a balance exists for the current period. A missing balance is never shown as zero.",
          )}
        />
      ) : (
        <ul className="mc-bar-list">
          {rows.map((row) => (
            <li key={row.id}>
              <span className="mc-bar-name" title={row.name}>{row.name}</span>
              <span className="mc-bar-track" role="img" aria-label={`${row.name}: ${numbers.format(row.used)}`}>
                <i style={{ width: `${Math.min(100, (row.used / peak) * 100)}%` }} data-high={row.ratio != null && row.ratio > 0.8 ? "true" : "false"} />
              </span>
              <span className="mc-bar-val">
                {numbers.format(row.used)}{row.allowance ? ` / ${numbers.format(row.allowance)}` : ""}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export function ActivityPanel({
  data,
  notifications,
  now,
  locale,
  t,
  onAll,
}: {
  data: Overview;
  notifications: PlatformNotification[];
  now: Date;
  locale: string;
  t: Translate;
  onAll: () => void;
}) {
  const items = recentActivity(data, notifications, 5);
  return (
    <Panel
      title={t("Activité récente (plateforme)", "Recent activity (platform)")}
      icon={<History className="mc-panel-icon" size={22} />}
      testId="mission-activity"
      action={{ label: t("Voir tout", "See all"), onClick: onAll }}
    >
      {items.length === 0 ? (
        <EmptyNote
          title={t("Aucune activité plateforme enregistrée", "No platform activity recorded")}
          body={t("Les nouveaux abonnements, inscriptions d’entreprises et rapprochements apparaîtront ici.", "New subscriptions, company sign-ups and reconciliations will appear here.")}
        />
      ) : (
        <ul className="mc-feed">
          {items.map((item) => {
            const plan = item.plan ? planDisplayName(item.plan, t) : null;
            const text = item.kind === "subscription"
              ? `${t("Nouvel abonnement", "New subscription")} — ${item.label}${plan ? ` (${plan})` : ""}`
              : item.kind === "company"
                ? `${t("Nouvelle entreprise inscrite", "New company registered")} — ${item.label}${plan ? ` (${plan})` : ""}`
                : t("Rapprochement Stripe effectué", "Stripe reconciliation completed");
            return (
              <li key={item.id}>
                <span className="mc-feed-icon" aria-hidden="true">
                  {item.kind === "subscription" ? <UserPlus size={18} /> : item.kind === "company" ? <Building2 size={18} /> : <RefreshCw size={18} />}
                </span>
                <span className="mc-feed-text" title={text}>{text}</span>
                <time className="mc-feed-time" dateTime={item.at}>{relativeTime(item.at, now, locale)}</time>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

function alertCopy(alert: MissionAlert, data: Overview, now: Date, locale: string, t: Translate): { title: string; sub: string } {
  const n = alert.count;
  switch (alert.kind as AlertKind) {
    case "database_down":
      return { title: t("Base de données injoignable", "Database unreachable"), sub: t("Le contrôle de santé n’a pas répondu.", "The health check did not respond.") };
    case "reconciliation_late":
      return {
        title: t("Rapprochement Stripe en retard", "Stripe reconciliation is late"),
        sub: data.last_reconciliation_at
          ? `${t("Dernier rapprochement :", "Last reconciliation:")} ${relativeTime(data.last_reconciliation_at, now, locale)}`
          : t("Aucun rapprochement enregistré.", "No reconciliation recorded."),
      };
    case "payment_overdue":
      return {
        title: `${n} ${plural(n, ["paiement en retard", "late payment"], ["paiements en retard", "late payments"], t)}`,
        sub: t("Entreprises en retard de paiement ou impayées", "Companies with late or unpaid billing"),
      };
    case "ai_quota_high":
      return {
        title: `${n} ${plural(n, ["alerte mineure", "minor alert"], ["alertes mineures", "minor alerts"], t)}`,
        sub: `${t("Usage de crédits IA > 80 %", "AI credit usage > 80%")} (${n})`,
      };
    case "unclassified":
      return {
        title: `${n} ${plural(n, ["entreprise à classer", "company to classify"], ["entreprises à classer", "companies to classify"], t)}`,
        sub: t("Classification commerciale à vérifier", "Commercial classification to verify"),
      };
    case "scheduled_cancellation":
      return {
        title: `${n} ${plural(n, ["annulation planifiée", "scheduled cancellation"], ["annulations planifiées", "scheduled cancellations"], t)}`,
        sub: t("Résiliation à la fin de la période en cours", "Cancels at the end of the current period"),
      };
    case "ai_balance_stale":
      return {
        title: `${n} ${plural(n, ["solde IA non à jour", "stale AI balance"], ["soldes IA non à jour", "stale AI balances"], t)}`,
        sub: t("Compteur d’une période antérieure, non affiché comme usage courant", "Counter from an earlier period, not shown as current usage"),
      };
  }
}

export function AlertsPanel({
  data,
  allowances,
  now,
  locale,
  t,
  onAll,
  limit,
}: {
  data: Overview;
  allowances: Record<string, number | null>;
  now: Date;
  locale: string;
  t: Translate;
  onAll?: () => void;
  limit?: number;
}) {
  const alerts = missionAlerts(data, { allowances, now });
  const shown = limit ? alerts.slice(0, limit) : alerts;
  const critical = alerts.some((alert) => alert.tone === "bad" || alert.tone === "warn");
  return (
    <Panel
      title={t("Incidents et alertes", "Incidents and alerts")}
      icon={<AlertTriangle className="mc-panel-icon" size={22} style={{ color: "#ff5470" }} />}
      testId="mission-alerts"
      action={onAll ? { label: t("Voir tout", "See all"), onClick: onAll } : undefined}
    >
      <ul className="mc-feed mc-alerts">
        {!critical && (
          <li>
            <span className="mc-alert-icon" data-tone="ok" aria-hidden="true"><CheckCircle2 size={18} /></span>
            <span>
              <span className="mc-alert-title">{t("Aucun incident détecté", "No incident detected")}</span>
              <br />
              <span className="mc-alert-sub">{t("Base de données, rapprochement et paiements contrôlés", "Database, reconciliation and payments checked")}</span>
            </span>
          </li>
        )}
        {shown.map((alert) => {
          const copy = alertCopy(alert, data, now, locale, t);
          return (
            <li key={alert.kind}>
              <span className="mc-alert-icon" data-tone={alert.tone} aria-hidden="true">
                {alert.tone === "bad" ? <XOctagon size={18} /> : alert.tone === "warn" ? <AlertTriangle size={18} /> : <Info size={18} />}
              </span>
              <span>
                <span className="mc-alert-title">{copy.title}</span>
                <br />
                <span className="mc-alert-sub">{copy.sub}</span>
              </span>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
