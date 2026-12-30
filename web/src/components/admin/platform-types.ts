export type Classification = "commercial" | "test" | "demo" | "internal" | "to_verify";
export type CompanyScope = "all" | "commercial" | "test" | "demo" | "internal";
export type Period = "today" | "week" | "month" | "quarter" | "year";
export type CurrencyAmount = { currency: string; amount_minor: number };
export type TrendPoint = { date: string; currency: string; amount_minor: number };
export type MetricAvailability =
  | "stored"
  | "zero"
  | "unavailable"
  | "not_reconciled"
  | "not_performed";

export interface Company {
  id: string;
  name: string;
  country: string;
  city: string | null;
  latitude: number | null;
  longitude: number | null;
  timezone: string;
  sector: string;
  sector_code?: string | null;
  website: string | null;
  public_description: string | null;
  logo_url: string | null;
  globe_visible: boolean;
  plan: string;
  account_status?: string | null;
  classification: Classification;
  billing_status: string;
  billing_mode?: "live" | "test" | null;
  current_period_end: string | null;
  trial_started_at: string | null;
  trial_ends_at?: string | null;
  cancel_at_period_end: boolean;
  created_at: string;
  last_activity_at?: string | null;
  users_count?: number | null;
  storage_bytes_used?: number | null;
  /** Null means no balance row for the period (unknown), not a verified zero. */
  ai_credits_used: number | null;
  enabled_modules?: string[];
  ai_credits_balance_period?: string | null;
  /** Counter of an older period: never this month's usage. */
  ai_credits_last_recorded?: number | null;
  purchased_credits_balance?: number | null;
  payment_profile?: { live: number; test_mode: number; unknown: number };
  diagnostics?: string[];
}

export type CompanySortKey = "name" | "country" | "city" | "created_at" | "last_activity_at" | "ai_credits_used";

export function formatStorageBytes(bytes: number | null | undefined, locale: string): string {
  if (bytes == null || !Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes === 0) return "0 o";
  const units = locale.startsWith("fr") ? ["o", "Ko", "Mo", "Go", "To"] : ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let unitIdx = 0;
  while (value >= 1024 && unitIdx < units.length - 1) {
    value /= 1024;
    unitIdx += 1;
  }
  const formatted = new Intl.NumberFormat(locale, {
    maximumFractionDigits: unitIdx === 0 ? 0 : value >= 100 ? 0 : 1,
  }).format(value);
  return `${formatted} ${units[unitIdx]}`;
}

export interface ClassificationCollections {
  status: MetricAvailability;
  subscription_collections: CurrencyAmount[];
  credit_pack_sales: CurrencyAmount[];
  credit_pack_refunds: CurrencyAmount[];
  collected: CurrencyAmount[];
  collected_by_period: Record<Period, CurrencyAmount[]>;
  revenue_trend: TrendPoint[];
  live_collections?: CurrencyAmount[];
  test_mode_collections?: CurrencyAmount[];
}

export interface Overview {
  scope: "platform_metadata_only";
  company_scope?: CompanyScope;
  generated_at: string;
  last_reconciliation_at: string | null;
  companies_count: number;
  scoped_companies_count?: number;
  company_classifications: Record<Classification, number>;
  active_subscriptions: number;
  active_trials: number;
  subscription_statuses: Record<Classification, Record<string, number>>;
  plans?: Record<string, number>;
  commercial_plans: Record<string, number>;
  commercial_countries: Record<string, number>;
  commercial_sectors: Record<string, number>;
  ai_credits_period: string;
  ai_credits_used: number | null;
  ai_credits_status?: MetricAvailability;
  ai_credits_companies_with_balance?: number;
  subscription_collections: CurrencyAmount[];
  credit_pack_sales: CurrencyAmount[];
  credit_pack_refunds: CurrencyAmount[];
  avenqo_collected_revenue: CurrencyAmount[];
  collected_by_period: Record<Period, CurrencyAmount[]>;
  revenue_trend: TrendPoint[];
  scoped_collections?: ClassificationCollections;
  collections_by_classification?: {
    commercial: ClassificationCollections;
    test: ClassificationCollections;
    demo: ClassificationCollections;
    internal?: ClassificationCollections;
  };
  excluded_provenance?: Record<string, number>;
  commercial_data_status: "connected" | "not_connected";
  metric_availability?: Record<string, MetricAvailability | string>;
  financial_data_limits: {
    mrr_arr: string;
    infrastructure_costs: string;
    ai_model_costs: string;
    subscription_refunds: string;
    currency_conversion: string;
    last_activity?: string;
    account_status?: string;
    sector_code?: string;
  };
  companies: Company[];
  mrr?: CurrencyAmount[];
  arr?: CurrencyAmount[];
  statistics?: PlatformStatistics;
  infrastructure: {
    database: string;
    ai_providers: string;
    voice: string;
  };
  business_access: false;
  impersonation: false;
}

export type StatisticsViewKey = "commercial" | "test" | "consolidated";

export interface MonthlyMoneyRow {
  month: string;
  currency: string;
  revenue_commercial_live: number;
  revenue_subscriptions: number;
  revenue_credit_packs: number;
  cashed_live_non_commercial: number;
  stripe_test_mode: number;
  unknown_mode: number;
  /** Count of paid Live invoices on commercial companies (absent on older API builds). */
  paid_invoices_commercial_live?: number;
}

export interface StatisticsView {
  key: StatisticsViewKey | "internal";
  label_fr: string;
  label_en: string;
  description_fr: string;
  description_en: string;
  classes: Classification[];
  counts_as_commercial_revenue: boolean;
  companies: { total: number; by_classification: Partial<Record<Classification, number>> };
  subscriptions: {
    paid_active_cashed: number;
    active_test_payments: number;
    active_no_payment: number;
    trialing: number;
    at_risk: number;
    canceled: number;
    inactive: number;
    scheduled_cancellation: number;
  };
  plans: Record<string, number>;
  money: {
    revenue_commercial_live: CurrencyAmount[];
    revenue_subscriptions: CurrencyAmount[];
    revenue_credit_packs: CurrencyAmount[];
    credit_pack_refunds: CurrencyAmount[];
    cashed_live_non_commercial: CurrencyAmount[];
    stripe_test_mode: CurrencyAmount[];
    unknown_mode: CurrencyAmount[];
  };
  monthly: MonthlyMoneyRow[];
  ai_credits: {
    period: string;
    status: MetricAvailability;
    used: number | null;
    companies_with_current_balance: number;
    companies_with_stale_balance: number;
    companies_without_balance: number;
    last_recorded_stale_total: number | null;
    included_allowance_observed: number | null;
    allowance_unknown_companies: number;
    utilization_percent: number | null;
    purchased_balance_total: number;
    purchased_balance_companies: number;
    ai_model_cost: string;
  };
  modules: {
    status: MetricAvailability;
    basis: string;
    usage_events: string;
    companies_with_modules: number;
    average_modules_per_company: number;
    by_module: { code: string; name: string; companies: number }[];
  };
  diagnostics: Record<string, number>;
}

export interface InfrastructureCosts {
  status: MetricAvailability | "not_granted";
  source: string;
  entries_count?: number;
  reason?: string;
  latest_period?: string;
  current_month?: CurrencyAmount[];
  trailing_12_months?: CurrencyAmount[];
  by_month?: { month: string; currency: string; amount_minor: number }[];
  by_provider?: { provider: string; currency: string; amount_minor: number }[];
}

export interface PlatformStatistics {
  schema: "platform_statistics_v2";
  months: string[];
  revenue_rule: string;
  views: Record<StatisticsViewKey, StatisticsView>;
  internal_view?: StatisticsView;
  recurring: {
    status: MetricAvailability | "not_stored";
    basis: string;
    mrr: CurrencyAmount[];
    arr: CurrencyAmount[];
    subscriptions_counted: number;
    excluded: Record<string, number>;
  };
  historical_revenue: {
    all_time: CurrencyAmount[];
    trailing_12_months: CurrencyAmount[];
    first_cash_month: string | null;
    rule: string;
  };
  infrastructure_costs: InfrastructureCosts;
}

export interface PlatformNotification {
  id: string;
  event_type: "subscription_created" | "company_registered" | "trial_activated" | "trial_expired" | "payment_succeeded" | "payment_failed" | "subscription_renewed" | "subscription_cancelled" | "subscription_changed";
  company_id: string;
  company_name: string;
  city: string | null;
  country: string;
  status: string | null;
  plan: string | null;
  reference?: string | null;
  interval?: "month" | "year" | null;
  amount_cents?: number | null;
  currency?: string | null;
  livemode?: boolean | null;
  effective_at?: string | null;
  ends_at?: string | null;
  created_at: string;
}

export interface CatalogPlan {
  code: string;
  name: string;
  monthly_price_cad: number | null;
  included_monthly_credits: number | null;
  max_selectable_modules: number | null;
  max_users: number | null;
  max_sites: number | null;
  max_voice_agents: number | null;
  max_concurrent_calls: number | null;
  requires_sales_contact: boolean;
}

export interface CreditAddOn {
  code: string;
  kind: "add_on";
  credits: number;
  price_cad: number;
  plan_code: string;
  included_in_monthly_plan: false;
}

export interface CreditAddOnAlias {
  code: string;
  canonical_code: string;
  kind: "add_on";
  included_in_monthly_plan: false;
}

export interface CommercialCatalog {
  scope: "platform_metadata_only";
  currency: "CAD";
  read_only: true;
  business_access: false;
  plans: CatalogPlan[];
  credit_add_ons: CreditAddOn[];
  credit_add_on_aliases: CreditAddOnAlias[];
}

export function amountLabel(amount: CurrencyAmount, locale: string) {
  try {
    const number = new Intl.NumberFormat(locale, {
      style: "currency",
      currency: amount.currency,
    });
    const decimals = number.resolvedOptions().maximumFractionDigits ?? 2;
    return number.format(amount.amount_minor / 10 ** decimals);
  } catch (error) {
    if (error instanceof RangeError) return `Devise invalide (${amount.currency})`;
    throw error;
  }
}

export function compactNumber(value: number, locale: string) {
  return new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(value);
}

export function metricLabel(
  status: string | undefined,
  t: (french: string, english: string) => string,
  storedLabel: string,
) {
  if (status === "unavailable" || status === "not_connected" || status === "not_granted") {
    return t("Indisponible", "Unavailable");
  }
  if (status === "zero" || status === "not_stored") {
    return t("Zéro vérifié", "Verified zero");
  }
  if (status === "not_reconciled") return t("Non rapproché", "Not reconciled");
  if (status === "not_performed") return t("Non effectuée", "Not performed");
  return storedLabel;
}
