"use client";

import type { ReactNode } from "react";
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
import { DonutChart, LineAreaChart, type ChartSeries } from "./mission-charts";
import {
  aiUsageRows,
  healthRows,
  missionAlerts,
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

export function RevenuePanel({
  money,
  scope,
  locale,
  months,
  onMonthsChange,
  t,
}: {
  money: MoneySeries | null;
  scope: CompanyScope;
  locale: string;
  months: 6 | 12;
  onMonthsChange: (value: 6 | 12) => void;
  t: Translate;
}) {
  const view = statisticsViewFor(scope);
  const series: ChartSeries[] = [];
  if (money) {
    if (view !== "test") {
      series.push({ key: "revenue", label: t("Revenus Live", "Live revenue"), values: money.revenue, color: "#22d3ee" });
      series.push({ key: "subscriptions", label: t("Abonnements", "Subscriptions"), values: money.subscriptions, color: "#8b5cf6" });
    }
    if (view !== "commercial") {
      series.push({ key: "test", label: t("Paiements test", "Test payments"), values: money.testMode, color: "#f5a524", dashed: true });
    }
  }
  const hasData = series.some((entry) => entry.values.some((value) => value > 0));
  return (
    <Panel
      title={t("Évolution des revenus SaaS", "SaaS revenue trend")}
      icon={<LineChart className="mc-panel-icon" size={22} />}
      testId="mission-revenue"
      headerExtra={(
        <select
          className="mc-select"
          aria-label={t("Période du graphique", "Chart period")}
          value={months}
          onChange={(event) => onMonthsChange(event.target.value === "6" ? 6 : 12)}
        >
          <option value="12">{t("12 mois", "12 months")}</option>
          <option value="6">{t("6 mois", "6 months")}</option>
        </select>
      )}
    >
      {money && hasData ? (
        <div className="mc-chart-wrap">
          <div className="mc-legend" aria-hidden="true">
            {series.map((entry) => <span key={entry.key}><i style={{ background: entry.color }} />{entry.label}</span>)}
          </div>
          <LineAreaChart
          months={money.months}
          series={series}
          currency={money.currency}
          locale={locale}
          ariaLabel={t("Revenus mensuels en", "Monthly revenue in") + ` ${money.currency}`}
          />
        </div>
      ) : (
        <EmptyNote
          title={money
            ? t("Aucun encaissement enregistré sur la période", "No payment recorded in this period")
            : t("Statistiques de revenus non évaluées", "Revenue statistics not evaluated")}
          body={t(
            "Seuls les paiements Live d’entreprises commerciales comptent comme revenus. Les paiements Stripe test ne sont jamais comptés.",
            "Only Live payments from commercial companies count as revenue. Stripe test payments are never counted.",
          )}
        />
      )}
      {money && money.otherCurrencies.length > 0 && (
        <p className="mc-note">
          {t("Autres devises non converties, non affichées :", "Other currencies, not converted and not shown:")} {money.otherCurrencies.join(", ")}
        </p>
      )}
    </Panel>
  );
}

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
  return (
    <Panel title={t("Répartition des abonnements", "Subscription mix")} icon={<Sparkles className="mc-panel-icon" size={22} />} testId="mission-plan-mix">
      {total === 0 ? (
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
            />
            <ul className="mc-legend-list">
              {slices.map((slice, index) => (
                <li key={slice.code}>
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

export function HealthPanel({ data, apiLatencyMs, now, t, action }: {
  data: Overview;
  apiLatencyMs: number | null;
  now: Date;
  t: Translate;
  action?: { label: string; onClick: () => void };
}) {
  const rows = healthRows(data, { apiLatencyMs, now });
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
      </ul>
    </Panel>
  );
}

export function AiCreditsPanel({
  companies,
  allowances,
  period,
  locale,
  t,
  onDetails,
}: {
  companies: Company[];
  allowances: Record<string, number | null>;
  period: string;
  locale: string;
  t: Translate;
  onDetails: () => void;
}) {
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
    >
      {rows.length === 0 ? (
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
              ? t(`Nouvel abonnement — ${item.label}${plan ? ` (${plan})` : ""}`, `New subscription — ${item.label}${plan ? ` (${plan})` : ""}`)
              : item.kind === "company"
                ? t(`Nouvelle entreprise inscrite — ${item.label}${plan ? ` (${plan})` : ""}`, `New company registered — ${item.label}${plan ? ` (${plan})` : ""}`)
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
        sub: t(`Usage de crédits IA > 80 % (${n} ${n === 1 ? "client" : "clients"})`, `AI credit usage > 80% (${n} ${n === 1 ? "client" : "clients"})`),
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
