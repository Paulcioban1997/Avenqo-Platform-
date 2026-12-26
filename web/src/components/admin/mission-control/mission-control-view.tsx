"use client";

import { useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import {
  ArrowRight,
  ArrowUp,
  ArrowDown,
  BarChart3,
  Building2,
  CheckCircle2,
  Crown,
  Layers,
  ReceiptText,
  ShieldCheck,
  Sparkles,
  Users,
  Wallet,
  Cpu,
  CreditCard,
  Server,
} from "lucide-react";
import type { CommercialCatalog, CompanyScope, Overview, PlatformNotification } from "../platform-types";
import type { PlatformView } from "../platform-navigation";
import { BrandMark } from "./brand-mark";
import { SparkBars } from "./mission-charts";
import {
  activeCompanyCount,
  activeStatisticsView,
  companyGrowth,
  cumulativeCompaniesByMonth,
  currentMonthKey,
  detectEnvironment,
  healthRows,
  moneyCompact,
  monthlyMoneySeries,
  planAllowances,
  securityChecks,
  sumByCurrency,
  type Environment,
} from "./mission-model";
import {
  ActivityPanel,
  AiCreditsPanel,
  AlertsPanel,
  HealthPanel,
  PlanMixPanel,
  RevenuePanel,
  type TrendRange,
  overallHealthTone,
  type Translate,
} from "./mission-panels";
import { mrrSeriesFor, mrrViewFor, type PmcMetrics } from "./pmc-metrics";

type KpiTone = "teal" | "blue" | "violet" | "cyan" | "indigo" | "green";

function Kpi({
  tone,
  icon,
  label,
  value,
  unit,
  unavailable,
  children,
  testId,
}: {
  tone: KpiTone;
  icon: ReactNode;
  label: string;
  value: string;
  unit?: string;
  unavailable?: boolean;
  children?: ReactNode;
  testId: string;
}) {
  return (
    <article className="mc-panel mc-kpi" data-tone={tone} data-testid={testId} aria-label={label}>
      <span className="mc-kpi-icon" aria-hidden="true">{icon}</span>
      <p className="mc-kpi-label">{label}</p>
      <p className="mc-kpi-value" data-state={unavailable ? "na" : "ok"}>
        {value}
        {unit && <small>{unit}</small>}
      </p>
      {children}
    </article>
  );
}

function Delta({ percent, suffix, t, locale }: { percent: number | null; suffix: string; t: Translate; locale: string }) {
  if (percent === null) return <span className="mc-delta" data-tone="muted">{t("Variation non disponible", "Change not available")}</span>;
  const rounded = new Intl.NumberFormat(locale, { maximumFractionDigits: 1, signDisplay: "exceptZero" }).format(percent);
  const down = percent < 0;
  return (
    <span className="mc-delta" data-tone={down ? "bad" : "ok"}>
      {down ? <ArrowDown size={13} aria-hidden="true" /> : <ArrowUp size={13} aria-hidden="true" />}
      {rounded} %
      <em>{suffix}</em>
    </span>
  );
}

function ActionCard({ icon, title, sub, onClick }: { icon: ReactNode; title: string; sub: string; onClick: () => void }) {
  return (
    <button type="button" className="mc-action" onClick={onClick}>
      <span className="mc-action-icon" aria-hidden="true" style={{ display: "contents" }}>{icon}</span>
      <span className="mc-action-title">{title}</span>
      <span className="mc-action-sub">{sub}</span>
      <ArrowRight className="mc-action-arrow" aria-hidden="true" />
    </button>
  );
}

const subscribeNever = () => () => undefined;

const SCOPES: CompanyScope[] = ["all", "commercial", "test", "demo", "internal"];

export function MissionControlView({
  data,
  notifications,
  catalog,
  scope,
  onScopeChange,
  onNavigate,
  apiLatencyMs,
  metrics,
  locale,
  t,
}: {
  data: Overview;
  notifications: PlatformNotification[];
  catalog: CommercialCatalog | null;
  scope: CompanyScope;
  onScopeChange: (scope: CompanyScope) => void;
  onNavigate: (view: PlatformView) => void;
  apiLatencyMs: number | null;
  metrics: PmcMetrics;
  locale: string;
  t: Translate;
}) {
  const [range, setRange] = useState<TrendRange>(12);
  const [now, setNow] = useState(() => new Date());
  const hostname = useSyncExternalStore(subscribeNever, () => window.location.hostname, () => "");
  const environment: Environment | null = hostname ? detectEnvironment(hostname) : null;
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  const statistics = data.statistics;
  const view = activeStatisticsView(data, scope);
  const allowances = useMemo(() => planAllowances(catalog?.plans), [catalog]);
  const chartMoney = useMemo(() => monthlyMoneySeries(statistics, scope === "internal" ? "internal" : scope === "all" ? "consolidated" : scope === "commercial" ? "commercial" : "test", range), [statistics, scope, range]);
  const commercialMoney = useMemo(() => monthlyMoneySeries(statistics, "commercial", 12), [statistics]);
  const numbers = new Intl.NumberFormat(locale);
  const current = currentMonthKey(data);

  const recurring = statistics?.recurring;
  const currency = commercialMoney?.currency ?? recurring?.mrr[0]?.currency ?? "CAD";
  const mrrMinor = recurring ? sumByCurrency(recurring.mrr, currency) : 0;
  const mrrKnown = !!recurring && (recurring.status === "stored" || recurring.status === "zero") && (recurring.mrr.length > 0 || recurring.status === "zero");
  const mrrCommercial = metrics.mrr.state === "ready" ? mrrViewFor(metrics.mrr.data, "commercial") : null;
  const mrrCurrent = mrrCommercial?.current.find((entry) => entry.currency === currency) ?? mrrCommercial?.current[0] ?? null;
  const mrrPoints = mrrCommercial && mrrCurrent ? mrrSeriesFor(mrrCommercial, mrrCurrent.currency, 7) : [];
  const lastPoint = mrrPoints[mrrPoints.length - 1];
  const mrrDeltaPercent = lastPoint && lastPoint.openingMinor > 0
    ? ((lastPoint.closingMinor - lastPoint.openingMinor) / lastPoint.openingMinor) * 100
    : null;
  const mrrBars = mrrPoints.map((point) => point.closingMinor);
  const mrrValue = mrrCurrent ?? (mrrKnown ? { currency, mrrMinor } : null);

  const scopedCompanies = scope === "internal" ? data.companies.filter((company) => company.classification === "internal") : data.companies;
  const activeCompanies = activeCompanyCount(scopedCompanies);
  const growth = companyGrowth(scopedCompanies, now);
  const companyBars = cumulativeCompaniesByMonth(scopedCompanies, (statistics?.months ?? []).slice(-7));

  const aiUsed = scope === "internal" ? (view?.ai_credits.used ?? null) : (view?.ai_credits.used ?? data.ai_credits_used);
  const utilization = view?.ai_credits.utilization_percent ?? null;

  const invoiceRows = commercialMoney ? statistics?.views.commercial.monthly.filter((row) => row.currency === commercialMoney.currency) ?? [] : [];
  const invoicesReported = invoiceRows.some((row) => row.paid_invoices_commercial_live !== undefined);
  const invoicesTotal = invoiceRows.reduce((sum, row) => sum + (row.paid_invoices_commercial_live ?? 0), 0);
  const invoicesNow = invoiceRows.filter((row) => row.month === current).reduce((sum, row) => sum + (row.paid_invoices_commercial_live ?? 0), 0);

  const checks = securityChecks(data);
  const passed = checks.filter((check) => check.passed).length;
  const healthTone = overallHealthTone(healthRows(data, { apiLatencyMs, now }));
  const envLabel = environment === "production" ? "Production" : environment === "local" ? t("Local", "Local") : "Sandbox";
  const envStatus = healthTone === "ok" ? t("Opérationnel", "Operational") : healthTone === "muted" ? t("Non évalué", "Not evaluated") : t("Attention requise", "Attention needed");

  const scopeLabels: Record<CompanyScope, string> = {
    all: t("Toutes", "All"),
    commercial: t("Commerciales", "Commercial"),
    test: t("Test", "Test"),
    demo: t("Démo", "Demo"),
    internal: t("Interne", "Internal"),
  };

  return (
    <div className="mc-dashboard">
      <div className="mc-titlebar">
        <div className="mc-title">
          <BrandMark />
          <div>
            <h1>AVENQO Mission Control</h1>
            <p>{t("Pilotage SaaS • Plateforme • Sécurité • IA • Opérations", "SaaS • Platform • Security • AI • Operations")}</p>
          </div>
        </div>
        <div className="mc-title-tools">
          <div className="mc-scope" role="group" aria-label={t("Périmètre des entreprises", "Company scope")}>
            {SCOPES.map((item) => (
              <button key={item} type="button" aria-pressed={scope === item} onClick={() => onScopeChange(item)}>{scopeLabels[item]}</button>
            ))}
          </div>
          <div className="mc-env" data-tone={healthTone === "bad" ? "bad" : healthTone === "warn" ? "warn" : "ok"} data-testid="mission-environment">
            <Server aria-hidden="true" />
            <div>
              <p className="mc-env-title">{environment ? envLabel : "…"}</p>
              <p className="mc-env-sub"><span className="mc-dot" data-tone={healthTone === "muted" ? "muted" : healthTone} />{envStatus}</p>
            </div>
          </div>
        </div>
      </div>

      <div className="mc-dash">
        <div className="mc-kpis" data-testid="mission-kpis">
          <Kpi
            testId="kpi-mrr"
            tone="teal"
            icon={<Layers />}
            label={scope === "internal" ? t("MRR commercial (global)", "Commercial MRR (global)") : t("Revenus mensuels (MRR)", "Monthly revenue (MRR)")}
            value={mrrValue ? moneyCompact(mrrValue.mrrMinor, mrrValue.currency, locale) : t("Non évalué", "Not evaluated")}
            unavailable={!mrrValue}
          >
            <div className="mc-kpi-foot">
              <Delta percent={mrrDeltaPercent} suffix={t("vs mois préc.", "vs prev. month")} t={t} locale={locale} />
              {mrrBars.some((value) => value > 0) && <SparkBars values={mrrBars} />}
            </div>
          </Kpi>
          <Kpi
            testId="kpi-companies"
            tone="blue"
            icon={<Users />}
            label={t("Entreprises actives", "Active companies")}
            value={numbers.format(activeCompanies)}
          >
            <div className="mc-kpi-foot">
              <span className="mc-delta" data-tone={growth.recent > 0 ? "ok" : "muted"}>
                {growth.recent > 0 && <ArrowUp size={13} aria-hidden="true" />}
                {growth.recent > 0 ? `+${growth.recent}` : "0"}
                <em>{t("sur 30 j", "in 30 d")}</em>
              </span>
              {companyBars.some((value) => value > 0) && <SparkBars values={companyBars} />}
            </div>
          </Kpi>
          <Kpi
            testId="kpi-subscriptions"
            tone="violet"
            icon={<Crown />}
            label={t("Abonnements actifs", "Active subscriptions")}
            value={numbers.format(data.active_subscriptions)}
          >
            <div className="mc-kpi-foot">
              <span className="mc-delta" data-tone="muted">
                {numbers.format(data.active_trials)} <em>{t("en essai", "on trial")}</em>
              </span>
            </div>
          </Kpi>
          <Kpi
            testId="kpi-ai-credits"
            tone="cyan"
            icon={<Cpu />}
            label={t("Crédits IA utilisés", "AI credits used")}
            value={aiUsed == null ? t("Non évalué", "Not evaluated") : new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 }).format(aiUsed)}
            unavailable={aiUsed == null}
          >
            {utilization != null ? (
              <div className="mc-progress">
                <span className="mc-progress-track" role="img" aria-label={`${utilization} %`}>
                  <span className="mc-progress-fill" style={{ width: `${Math.min(100, utilization)}%`, display: "block" }} />
                </span>
                <span className="mc-progress-text">{new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(utilization)} %</span>
              </div>
            ) : (
              <div className="mc-kpi-foot">
                <span className="mc-delta" data-tone="muted">{aiUsed == null ? t("Aucun solde de la période", "No balance for the period") : t("Quota inclus non évalué", "Included quota not evaluated")}</span>
              </div>
            )}
          </Kpi>
          <Kpi
            testId="kpi-invoices"
            tone="indigo"
            icon={<ReceiptText />}
            label={scope === "internal" ? t("Factures commerciales (global)", "Commercial invoices (global)") : t("Factures d’abonnement payées", "Paid subscription invoices")}
            value={invoicesReported ? numbers.format(invoicesTotal) : t("Non évalué", "Not evaluated")}
            unavailable={!invoicesReported}
          >
            <div className="mc-kpi-foot">
              <span className="mc-check" data-tone={invoicesReported ? "ok" : "muted"}>
                {invoicesReported && <CheckCircle2 aria-hidden="true" />}
                {invoicesReported ? <>{numbers.format(invoicesNow)} <em style={{ fontStyle: "normal", opacity: 0.75 }}>{t("ce mois · 12 mois Live", "this month · 12 mo Live")}</em></> : t("Compteur indisponible", "Counter unavailable")}
              </span>
            </div>
          </Kpi>
          <Kpi
            testId="kpi-security"
            tone="green"
            icon={<ShieldCheck />}
            label={t("Sécurité et conformité", "Security and compliance")}
            value={`${passed}/${checks.length}`}
            unit={t("contrôles", "checks")}
          >
            <div className="mc-kpi-foot">
              <span className="mc-check" data-tone={passed === checks.length ? "ok" : "bad"}>
                <CheckCircle2 aria-hidden="true" />
                {passed === checks.length ? t("Périmètre métadonnées vérifié", "Metadata scope verified") : t("Contrôle en échec", "Check failing")}
              </span>
            </div>
          </Kpi>
        </div>

        <div className="mc-row mc-row-a">
          <RevenuePanel money={chartMoney} scope={scope} locale={locale} range={range} onRangeChange={setRange} metrics={metrics} t={t} />
          <PlanMixPanel view={view} plans={data.plans ?? data.commercial_plans} locale={locale} t={t} />
          <HealthPanel data={data} apiLatencyMs={apiLatencyMs} now={now} metrics={metrics} locale={locale} t={t} action={{ label: t("Détails", "Details"), onClick: () => onNavigate("infrastructure") }} />
        </div>

        <div className="mc-row mc-row-b">
          <AiCreditsPanel companies={data.companies} allowances={allowances} period={data.ai_credits_period} locale={locale} stats={metrics.stats} t={t} onDetails={() => onNavigate("credits")} />
          <ActivityPanel data={data} notifications={notifications} now={now} locale={locale} t={t} onAll={() => onNavigate("subscriptions")} />
          <AlertsPanel data={data} allowances={allowances} now={now} locale={locale} t={t} limit={3} onAll={() => onNavigate("incidents")} />
        </div>

        <nav className="mc-actions" aria-label={t("Actions rapides", "Quick actions")} data-testid="mission-actions">
          <ActionCard icon={<Building2 className="mc-action-icon" />} title={t("Entreprises", "Companies")} sub={t("Annuaire et classification", "Directory and classification")} onClick={() => onNavigate("management")} />
          <ActionCard icon={<CreditCard className="mc-action-icon" />} title={t("Plans et abonnements", "Plans and subscriptions")} sub={t("Catalogue et abonnés", "Catalog and subscribers")} onClick={() => onNavigate("subscriptions")} />
          <ActionCard icon={<Sparkles className="mc-action-icon" />} title={t("Crédits IA", "AI credits")} sub={t("Par entreprise ou par plan", "By company or by plan")} onClick={() => onNavigate("credits")} />
          <ActionCard icon={<ShieldCheck className="mc-action-icon" />} title={t("Contrôles sécurité", "Security checks")} sub={t("Périmètre et accès", "Scope and access")} onClick={() => onNavigate("security")} />
          <ActionCard icon={<BarChart3 className="mc-action-icon" />} title={t("Rapports et exports", "Reports and exports")} sub={t("Financier et usage", "Financial and usage")} onClick={() => onNavigate("reports")} />
          <ActionCard icon={<Wallet className="mc-action-icon" />} title={t("Facturation", "Billing")} sub={t("Paiements et encaissements", "Payments and collections")} onClick={() => onNavigate("billing")} />
        </nav>
      </div>
    </div>
  );
}
