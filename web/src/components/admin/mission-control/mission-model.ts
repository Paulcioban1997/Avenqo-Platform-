import type {
  CatalogPlan,
  Company,
  CompanyScope,
  CurrencyAmount,
  Overview,
  PlatformNotification,
  PlatformStatistics,
  StatisticsView,
  StatisticsViewKey,
} from "../platform-types";

/**
 * Pure view-model for the PMC Mission Control. It only reads SaaS metadata that the
 * platform allowlist already exposes (overview, statistics, notifications, catalog).
 * Nothing here invents a figure: missing data stays null / "unavailable" so the UI can
 * say "non évalué" instead of showing a reassuring placeholder.
 */

export type Tone = "ok" | "warn" | "bad" | "info" | "muted";

export function statisticsViewFor(scope: CompanyScope): StatisticsViewKey {
  if (scope === "commercial") return "commercial";
  if (scope === "test" || scope === "demo") return "test";
  return "consolidated";
}

export function activeStatisticsView(data: Overview, scope: CompanyScope): StatisticsView | null {
  if (scope === "internal") return data.statistics?.internal_view ?? null;
  return data.statistics?.views?.[statisticsViewFor(scope)] ?? null;
}

export interface MoneySeries {
  currency: string;
  months: string[];
  revenue: number[];
  subscriptions: number[];
  creditPacks: number[];
  testMode: number[];
  invoices: number[];
  /** True when other currencies exist: amounts are never converted or added. */
  otherCurrencies: string[];
}

export function monthlyMoneySeries(
  statistics: PlatformStatistics | undefined,
  view: StatisticsViewKey | "internal",
  windowSize: number,
): MoneySeries | null {
  const source = view === "internal" ? statistics?.internal_view : statistics?.views?.[view];
  if (!statistics || !source || (view === "internal" && source.companies.total === 0)) return null;
  const months = statistics.months.slice(-Math.max(1, windowSize));
  const totals = new Map<string, number>();
  for (const row of source.monthly) {
    totals.set(
      row.currency,
      (totals.get(row.currency) ?? 0)
        + row.revenue_commercial_live
        + row.stripe_test_mode
        + row.cashed_live_non_commercial,
    );
  }
  const ranked = [...totals.entries()].sort((a, b) => b[1] - a[1]);
  const currency = ranked[0]?.[0]
    ?? source.money.revenue_commercial_live[0]?.currency
    ?? statistics.recurring.mrr[0]?.currency
    ?? "CAD";
  const byMonth = new Map(source.monthly.filter((row) => row.currency === currency).map((row) => [row.month, row]));
  const pick = (field: (row: NonNullable<ReturnType<typeof byMonth.get>>) => number) =>
    months.map((month) => {
      const row = byMonth.get(month);
      return row ? field(row) : 0;
    });
  return {
    currency,
    months,
    revenue: pick((row) => row.revenue_commercial_live),
    subscriptions: pick((row) => row.revenue_subscriptions),
    creditPacks: pick((row) => row.revenue_credit_packs),
    testMode: pick((row) => row.stripe_test_mode + row.cashed_live_non_commercial),
    invoices: pick((row) => row.paid_invoices_commercial_live ?? 0),
    otherCurrencies: ranked.slice(1).map(([code]) => code),
  };
}

/**
 * Latest complete month against the one before it. The current month is partial, so
 * comparing it to a full month would always look like a collapse.
 */
export function monthOverMonth(values: number[], months: string[], current: string): {
  percent: number;
  month: string;
  previousMonth: string;
} | null {
  const complete = months.map((month, index) => ({ month, value: values[index] ?? 0 })).filter((entry) => entry.month < current);
  if (complete.length < 2) return null;
  const last = complete[complete.length - 1];
  const previous = complete[complete.length - 2];
  if (previous.value <= 0) return null;
  return {
    percent: ((last.value - previous.value) / previous.value) * 100,
    month: last.month,
    previousMonth: previous.month,
  };
}

export function currentMonthKey(data: Overview): string {
  return (data.generated_at || new Date().toISOString()).slice(0, 7);
}

const INACTIVE_ACCOUNT = new Set(["suspended", "inactive", "closed", "deleted", "canceled"]);

export function isActiveCompany(company: Company): boolean {
  if (company.account_status) return !INACTIVE_ACCOUNT.has(company.account_status);
  return company.billing_status === "active" || company.billing_status === "trialing";
}

export function activeCompanyCount(companies: Company[]): number {
  return companies.filter(isActiveCompany).length;
}

export function cumulativeCompaniesByMonth(companies: Company[], months: string[]): number[] {
  return months.map((month) => {
    const end = `${month}-31T23:59:59Z`;
    return companies.filter((company) => company.created_at <= end).length;
  });
}

export function companyGrowth(companies: Company[], now: Date): {
  recent: number;
  previous: number;
  percent: number | null;
} {
  const day = 86_400_000;
  const recentStart = now.getTime() - 30 * day;
  const previousStart = now.getTime() - 60 * day;
  let recent = 0;
  let previous = 0;
  for (const company of companies) {
    const created = Date.parse(company.created_at);
    if (Number.isNaN(created)) continue;
    if (created >= recentStart && created <= now.getTime()) recent += 1;
    else if (created >= previousStart && created < recentStart) previous += 1;
  }
  return { recent, previous, percent: previous > 0 ? ((recent - previous) / previous) * 100 : null };
}

export interface PlanSlice {
  code: string;
  count: number;
  percent: number;
}

export function planSlices(plans: Record<string, number> | undefined): PlanSlice[] {
  const entries = Object.entries(plans ?? {}).filter(([, count]) => count > 0).sort((a, b) => b[1] - a[1]);
  const total = entries.reduce((sum, [, count]) => sum + count, 0);
  return entries.map(([code, count]) => ({ code, count, percent: total ? (count / total) * 100 : 0 }));
}

export function planDisplayName(code: string, t: (fr: string, en: string) => string): string {
  const key = code.toLowerCase();
  if (key === "professional") return "Professional";
  if (key === "base") return "Base";
  if (key === "enterprise") return "Enterprise";
  if (key === "demo") return t("Démo / Essai", "Demo / Trial");
  if (key === "test") return t("Test", "Test");
  return code;
}

export interface AiUsageRow {
  id: string;
  name: string;
  plan: string;
  used: number;
  allowance: number | null;
  ratio: number | null;
}

export function planAllowances(catalogPlans: CatalogPlan[] | undefined): Record<string, number | null> {
  const result: Record<string, number | null> = {};
  for (const plan of catalogPlans ?? []) result[plan.code] = plan.included_monthly_credits;
  return result;
}

export function aiUsageRows(companies: Company[], allowances: Record<string, number | null>): AiUsageRow[] {
  return companies
    .filter((company) => company.ai_credits_used != null)
    .map((company) => {
      const allowance = allowances[company.plan] ?? null;
      const used = company.ai_credits_used as number;
      return {
        id: company.id,
        name: company.name,
        plan: company.plan,
        used,
        allowance,
        ratio: allowance ? used / allowance : null,
      };
    })
    .sort((a, b) => b.used - a.used);
}

export interface SecurityCheck {
  id: string;
  passed: boolean;
}

/** Fields the closed platform allowlist may carry for a company. Anything else is a privacy regression. */
export const COMPANY_METADATA_FIELDS: ReadonlySet<string> = new Set([
  "id", "name", "country", "city", "latitude", "longitude", "timezone", "sector", "sector_code", "website",
  "public_description", "logo_url", "globe_visible", "plan", "account_status", "classification",
  "billing_status", "billing_mode", "current_period_end", "trial_started_at", "trial_ends_at",
  "cancel_at_period_end", "created_at", "last_activity_at", "users_count", "storage_bytes_used",
  "ai_credits_used", "enabled_modules", "ai_credits_balance_period",
  "ai_credits_last_recorded", "purchased_credits_balance", "payment_profile", "diagnostics",
]);

export function securityChecks(data: Overview): SecurityCheck[] {
  const unexpected = data.companies.some((company) =>
    Object.keys(company).some((field) => !COMPANY_METADATA_FIELDS.has(field)));
  return [
    { id: "scope", passed: data.scope === "platform_metadata_only" },
    { id: "business_access", passed: data.business_access === false },
    { id: "impersonation", passed: data.impersonation === false },
    { id: "company_fields", passed: !unexpected },
  ];
}

export type HealthState = "ok" | "late" | "down" | "not_evaluated";

export interface HealthRow {
  id: "api" | "database" | "reconciliation" | "ai" | "voice";
  state: HealthState;
  detail?: string;
}

const RECONCILIATION_MAX_AGE_HOURS = 26;

export function healthRows(
  data: Overview,
  options: { apiLatencyMs: number | null; now: Date },
): HealthRow[] {
  const reconciliation = (() => {
    if (!data.last_reconciliation_at) return { state: "late" as HealthState, detail: undefined };
    const age = (options.now.getTime() - Date.parse(data.last_reconciliation_at)) / 3_600_000;
    if (Number.isNaN(age)) return { state: "late" as HealthState, detail: undefined };
    return {
      state: (age <= RECONCILIATION_MAX_AGE_HOURS ? "ok" : "late") as HealthState,
      detail: `${Math.max(0, Math.round(age))} h`,
    };
  })();
  return [
    {
      id: "api",
      state: "ok",
      detail: options.apiLatencyMs == null ? undefined : `${Math.round(options.apiLatencyMs)} ms`,
    },
    { id: "database", state: data.infrastructure.database === "reachable" ? "ok" : "down" },
    { id: "reconciliation", state: reconciliation.state, detail: reconciliation.detail },
    { id: "ai", state: data.infrastructure.ai_providers === "reachable" ? "ok" : "not_evaluated" },
    { id: "voice", state: data.infrastructure.voice === "reachable" ? "ok" : "not_evaluated" },
  ];
}

export type AlertKind =
  | "database_down"
  | "reconciliation_late"
  | "payment_overdue"
  | "unclassified"
  | "ai_quota_high"
  | "scheduled_cancellation"
  | "ai_balance_stale";

export interface MissionAlert {
  kind: AlertKind;
  tone: Tone;
  count: number;
}

export function missionAlerts(
  data: Overview,
  options: { allowances: Record<string, number | null>; now: Date },
): MissionAlert[] {
  const alerts: MissionAlert[] = [];
  if (data.infrastructure.database !== "reachable") alerts.push({ kind: "database_down", tone: "bad", count: 1 });
  const reconciliationAge = data.last_reconciliation_at
    ? (options.now.getTime() - Date.parse(data.last_reconciliation_at)) / 3_600_000
    : Number.POSITIVE_INFINITY;
  if (!(reconciliationAge <= RECONCILIATION_MAX_AGE_HOURS)) {
    alerts.push({ kind: "reconciliation_late", tone: "warn", count: 1 });
  }
  const overdue = data.companies.filter((company) => ["past_due", "unpaid"].includes(company.billing_status)).length;
  if (overdue) alerts.push({ kind: "payment_overdue", tone: "warn", count: overdue });
  const high = aiUsageRows(data.companies, options.allowances).filter((row) => (row.ratio ?? 0) > 0.8).length;
  if (high) alerts.push({ kind: "ai_quota_high", tone: "info", count: high });
  const unclassified = data.companies.filter((company) => company.classification === "to_verify").length;
  if (unclassified) alerts.push({ kind: "unclassified", tone: "info", count: unclassified });
  const cancelling = data.companies.filter((company) => company.cancel_at_period_end).length;
  if (cancelling) alerts.push({ kind: "scheduled_cancellation", tone: "info", count: cancelling });
  const stale = data.companies.filter((company) => company.ai_credits_used == null && company.ai_credits_last_recorded != null).length;
  if (stale) alerts.push({ kind: "ai_balance_stale", tone: "info", count: stale });
  return alerts;
}

export type ActivityKind = "subscription" | "company" | "reconciliation";

export interface ActivityItem {
  id: string;
  kind: ActivityKind;
  at: string;
  label: string;
  plan?: string | null;
}

export function recentActivity(
  data: Overview,
  notifications: PlatformNotification[],
  limit = 5,
): ActivityItem[] {
  const items: ActivityItem[] = notifications.map((notification) => ({
    id: `subscription-${notification.id}`,
    kind: "subscription" as const,
    at: notification.created_at,
    label: notification.company_name,
    plan: notification.plan,
  }));
  const subscribed = new Set(notifications.map((notification) => notification.company_id));
  for (const company of data.companies) {
    if (subscribed.has(company.id)) continue;
    items.push({ id: `company-${company.id}`, kind: "company", at: company.created_at, label: company.name, plan: company.plan });
  }
  if (data.last_reconciliation_at) {
    items.push({ id: "reconciliation", kind: "reconciliation", at: data.last_reconciliation_at, label: "" });
  }
  return items
    .filter((item) => !Number.isNaN(Date.parse(item.at)))
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
    .slice(0, limit);
}

export function sumByCurrency(amounts: CurrencyAmount[] | undefined, currency: string): number {
  return (amounts ?? []).filter((amount) => amount.currency === currency).reduce((sum, amount) => sum + amount.amount_minor, 0);
}

export function relativeTime(iso: string, now: Date, locale: string): string {
  const seconds = Math.round((Date.parse(iso) - now.getTime()) / 1000);
  const formatter = new Intl.RelativeTimeFormat(locale, { numeric: "auto", style: "short" });
  const abs = Math.abs(seconds);
  if (abs < 60) return formatter.format(Math.min(0, seconds), "second");
  if (abs < 3600) return formatter.format(Math.round(seconds / 60), "minute");
  if (abs < 86_400) return formatter.format(Math.round(seconds / 3600), "hour");
  if (abs < 86_400 * 45) return formatter.format(Math.round(seconds / 86_400), "day");
  return formatter.format(Math.round(seconds / (86_400 * 30)), "month");
}

export type Environment = "production" | "sandbox" | "local";

export function detectEnvironment(hostname: string): Environment {
  const host = hostname.toLowerCase();
  if (host === "avenqo.ca" || host === "www.avenqo.ca" || host === "app.avenqo.ca") return "production";
  if (host === "localhost" || host === "127.0.0.1" || host.endsWith(".local")) return "local";
  return "sandbox";
}

export function moneyCompact(amountMinor: number, currency: string, locale: string): string {
  const major = amountMinor / 100;
  const digits = Math.abs(major) >= 1000 ? 0 : 2;
  try {
    return `${new Intl.NumberFormat(locale, { minimumFractionDigits: digits === 0 ? 0 : 0, maximumFractionDigits: digits }).format(major)} ${currency}`;
  } catch {
    return `${major} ${currency}`;
  }
}

export function axisMoney(value: number, currency: string, locale: string): string {
  try {
    return `${new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 }).format(value / 100)} ${currency}`;
  } catch {
    return `${Math.round(value / 100)} ${currency}`;
  }
}

export function niceCeil(value: number): number {
  if (value <= 0) return 1;
  const exponent = Math.floor(Math.log10(value));
  const base = 10 ** exponent;
  const fraction = value / base;
  const nice = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 2.5 ? 2.5 : fraction <= 5 ? 5 : 10;
  return nice * base;
}
