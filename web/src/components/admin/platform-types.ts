export type Classification = "commercial" | "test" | "demo" | "to_verify";
export type CompanyScope = "all" | "commercial" | "test" | "demo";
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
  billing_plan?: string | null;
  subscription_plan?: string | null;
  account_status?: string | null;
  classification: Classification;
  billing_status: string;
  current_period_end: string | null;
  trial_started_at: string | null;
  cancel_at_period_end: boolean;
  created_at: string;
  last_activity_at?: string | null;
  /** Null means no balance row for the period (unknown), not a verified zero. */
  ai_credits_used: number | null;
  enabled_modules?: string[];
}

export type CompanySortKey = "name" | "country" | "city" | "created_at" | "last_activity_at" | "ai_credits_used";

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
  infrastructure: {
    database: string;
    ai_providers: string;
    voice: string;
  };
  business_access: false;
  impersonation: false;
}

export interface PlatformNotification {
  id: string;
  event_type: "subscription_created";
  company_id: string;
  company_name: string;
  city: string | null;
  country: string;
  status: string | null;
  plan: string | null;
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
