/**
 * Synthetic API payloads for the PMC Mission Control visual checks.
 *
 * Every figure here is a TEST FIXTURE used by Playwright captures and local
 * visual review. It is never shipped to the application and never represents
 * a real company, a real payment or a real Stripe object.
 */

const FIXTURE_NOW = new Date("2026-12-12T09:30:00Z");

function monthKeys(count = 12) {
  const keys = [];
  for (let offset = count - 1; offset >= 0; offset -= 1) {
    const date = new Date(Date.UTC(FIXTURE_NOW.getUTCFullYear(), FIXTURE_NOW.getUTCMonth() - offset, 1));
    keys.push(`${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}`);
  }
  return keys;
}

const emptyMoney = () => ({
  revenue_commercial_live: [], revenue_subscriptions: [], revenue_credit_packs: [], credit_pack_refunds: [],
  cashed_live_non_commercial: [], stripe_test_mode: [], unknown_mode: [],
});
const money = (amount) => [{ currency: "CAD", amount_minor: amount }];
const periods = (amount) => ({ today: [], week: [], month: money(amount), quarter: money(amount * 3), year: money(amount * 12) });

function companyRows() {
  const plans = ["professional", "base", "professional", "enterprise", "base", "professional", "base", "demo", "professional", "base", "test", "base"];
  const countries = ["CA", "CA", "FR", "US", "CA", "BE", "CH", "CA", "DE", "CA", "FR", "CA"];
  const cities = ["Montréal", "Québec", "Paris", "Boston", "Laval", "Bruxelles", "Genève", "Gatineau", "Berlin", "Sherbrooke", "Lyon", "Trois-Rivières"];
  const coords = [[45.5, -73.57], [46.81, -71.2], [48.85, 2.35], [42.36, -71.06], [45.6, -73.7], [50.85, 4.35], [46.2, 6.14], [45.42, -75.7], [52.52, 13.4], [45.4, -71.9], [45.76, 4.83], [46.34, -72.54]];
  const status = ["active", "active", "active", "active", "trialing", "active", "past_due", "trialing", "active", "active", "active", "canceled"];
  const klass = ["commercial", "commercial", "commercial", "commercial", "commercial", "commercial", "commercial", "demo", "commercial", "to_verify", "test", "commercial"];
  const used = [11200, 5200, 14800, 52000, null, 9300, 6100, 800, 17900, null, 400, 0];
  return plans.map((plan, index) => ({
    id: `00000000-0000-4000-8000-0000000000${String(index + 10)}`,
    name: `Fixture Entreprise ${String(index + 1).padStart(2, "0")}`,
    country: countries[index], city: cities[index], latitude: coords[index][0], longitude: coords[index][1],
    timezone: "America/Toronto", sector: "Services", sector_code: "professional_services",
    website: null, public_description: null, logo_url: null, globe_visible: true,
    plan, account_status: status[index] === "canceled" ? "suspended" : "active", classification: klass[index],
    billing_status: status[index], current_period_end: "2027-01-10T00:00:00Z", trial_started_at: null,
    cancel_at_period_end: index === 11,
    created_at: new Date(Date.UTC(2026, 11 - Math.floor(index * 0.9), 3 + index)).toISOString(),
    last_activity_at: "2026-12-11T10:00:00Z",
    ai_credits_used: used[index], enabled_modules: ["crm", "accounting"],
    payment_profile: { live: 3, test_mode: 0, unknown: 0 }, diagnostics: [],
  }));
}

export function buildOverview() {
  const months = monthKeys(12);
  const base = [310, 420, 560, 700, 880, 1120, 1390, 1650, 1940, 2310, 2680, 3120];
  const subscriptions = base.map((value) => Math.round(value * 0.82));
  const commercialMonthly = months.map((month, index) => ({
    month, currency: "CAD",
    revenue_commercial_live: base[index] * 100,
    revenue_subscriptions: subscriptions[index] * 100,
    revenue_credit_packs: (base[index] - subscriptions[index]) * 100,
    cashed_live_non_commercial: 0, stripe_test_mode: index > 8 ? 2999 : 0, unknown_mode: 0,
    paid_invoices_commercial_live: Math.max(1, Math.round(subscriptions[index] / 31)),
  }));
  const ai = {
    period: "2026-12", status: "stored", used: 117700, companies_with_current_balance: 10, companies_with_stale_balance: 0,
    companies_without_balance: 2, last_recorded_stale_total: null, included_allowance_observed: 188500,
    allowance_unknown_companies: 1, utilization_percent: 62.4, purchased_balance_total: 25000, purchased_balance_companies: 2,
    ai_model_cost: "not_connected",
  };
  const subscriptionsStats = {
    paid_active_cashed: 7, active_test_payments: 0, active_no_payment: 1, trialing: 2, at_risk: 1,
    canceled: 1, inactive: 0, scheduled_cancellation: 1,
  };
  const modules = { status: "stored", basis: "enabled_modules", usage_events: "not_granted", companies_with_modules: 12, average_modules_per_company: 2, by_module: [{ code: "crm", name: "CRM", companies: 12 }, { code: "accounting", name: "Comptabilité", companies: 9 }, { code: "inventory", name: "Inventaire", companies: 4 }] };
  const view = (key, label, classes, total, plans) => ({
    key, label_fr: label, label_en: label, description_fr: label, description_en: label, classes,
    counts_as_commercial_revenue: classes.includes("commercial"),
    companies: { total, by_classification: {} }, subscriptions: subscriptionsStats, plans,
    money: { ...emptyMoney(), revenue_commercial_live: money(base[11] * 100), revenue_subscriptions: money(subscriptions[11] * 100), stripe_test_mode: money(8997) },
    monthly: commercialMonthly, ai_credits: ai, modules, diagnostics: {},
  });
  const plansMap = { professional: 4, base: 5, enterprise: 1, demo: 1, test: 1 };
  const statistics = {
    schema: "platform_statistics_v2", months, revenue_rule: "classification=commercial AND stripe_livemode=true",
    views: {
      commercial: view("commercial", "Commercial — réel", ["commercial"], 9, { professional: 4, base: 4, enterprise: 1 }),
      test: view("test", "Test et démo — hors revenu", ["test", "demo"], 2, { demo: 1, test: 1 }),
      consolidated: view("consolidated", "Consolidé — toutes les entreprises", ["commercial", "test", "demo", "to_verify"], 12, plansMap),
    },
    recurring: {
      status: "stored", basis: "latest_live_paid_invoice_net_of_tax", mrr: money(3120 * 100), arr: money(3120 * 1200),
      subscriptions_counted: 7, excluded: { trialing: 2 },
    },
    historical_revenue: { all_time: money(base.reduce((a, b) => a + b, 0) * 100), trailing_12_months: money(base.reduce((a, b) => a + b, 0) * 100), first_cash_month: months[0], rule: "x" },
    infrastructure_costs: { status: "unavailable", source: "manual_finance_entry", entries_count: 0, reason: "no_entry_recorded" },
  };
  const trendCollections = {
    status: "stored", subscription_collections: money(subscriptions[11] * 100), credit_pack_sales: money(5000),
    credit_pack_refunds: [], collected: money(base[11] * 100), collected_by_period: periods(base[11] * 100),
    revenue_trend: [], live_collections: money(base[11] * 100), test_mode_collections: [],
  };
  const emptyCollections = { ...trendCollections, status: "zero", collected: [], collected_by_period: periods(0), subscription_collections: [], credit_pack_sales: [], live_collections: [] };
  return {
    scope: "platform_metadata_only", company_scope: "all", generated_at: FIXTURE_NOW.toISOString(),
    last_reconciliation_at: "2026-12-12T08:45:00Z", companies_count: 12, scoped_companies_count: 12,
    company_classifications: { commercial: 9, test: 1, demo: 1, to_verify: 1 },
    active_subscriptions: 9, active_trials: 2,
    subscription_statuses: { commercial: { active: 7, trialing: 1, past_due: 1 }, test: {}, demo: { trialing: 1 }, to_verify: { active: 1 } },
    plans: plansMap, commercial_plans: { professional: 4, base: 4, enterprise: 1 },
    commercial_countries: { CA: 5, FR: 1, US: 1, BE: 1, CH: 1 }, commercial_sectors: { Services: 9 },
    ai_credits_period: "2026-12", ai_credits_used: 117700, ai_credits_status: "stored", ai_credits_companies_with_balance: 10,
    subscription_collections: money(subscriptions[11] * 100), credit_pack_sales: money(5000), credit_pack_refunds: [],
    avenqo_collected_revenue: money(base[11] * 100), collected_by_period: periods(base[11] * 100), revenue_trend: [],
    scoped_collections: trendCollections,
    collections_by_classification: { commercial: trendCollections, test: emptyCollections, demo: emptyCollections },
    commercial_data_status: "connected",
    metric_availability: { mrr: "stored", arr: "stored", commercial_collections: "stored" },
    financial_data_limits: { mrr_arr: "stored", infrastructure_costs: "not_connected", ai_model_costs: "not_connected", subscription_refunds: "not_reconciled", currency_conversion: "not_performed" },
    companies: companyRows(), mrr: money(3120 * 100), arr: money(3120 * 1200), statistics,
    infrastructure: { database: "reachable", ai_providers: "not_measured", voice: "not_measured" },
    business_access: false, impersonation: false,
  };
}

export const notifications = {
  scope: "platform_metadata_only",
  notifications: [
    { id: "n1", event_type: "subscription_created", company_id: "00000000-0000-4000-8000-000000000010", company_name: "Fixture Entreprise 01", city: "Montréal", country: "CA", status: "active", plan: "professional", created_at: "2026-12-12T09:18:00Z" },
    { id: "n2", event_type: "subscription_created", company_id: "00000000-0000-4000-8000-000000000011", company_name: "Fixture Entreprise 02", city: "Québec", country: "CA", status: "trialing", plan: "base", created_at: "2026-12-12T08:02:00Z" },
    { id: "n3", event_type: "subscription_created", company_id: "00000000-0000-4000-8000-000000000012", company_name: "Fixture Entreprise 03", city: "Paris", country: "FR", status: "active", plan: "professional", created_at: "2026-12-11T15:40:00Z" },
  ],
};

export const catalog = {
  scope: "platform_metadata_only", currency: "CAD", read_only: true, business_access: false,
  plans: [
    { code: "base", name: "Base", monthly_price_cad: 39.99, included_monthly_credits: 6500, max_selectable_modules: 2, max_users: null, max_sites: 1, max_voice_agents: 1, max_concurrent_calls: 1, requires_sales_contact: false },
    { code: "professional", name: "Professional", monthly_price_cad: 89.99, included_monthly_credits: 25000, max_selectable_modules: 5, max_users: null, max_sites: 3, max_voice_agents: 3, max_concurrent_calls: 2, requires_sales_contact: false },
    { code: "enterprise", name: "Enterprise", monthly_price_cad: 249.99, included_monthly_credits: null, max_selectable_modules: null, max_users: null, max_sites: null, max_voice_agents: null, max_concurrent_calls: null, requires_sales_contact: true },
  ],
  credit_add_ons: [], credit_add_on_aliases: [],
};

export const adminIdentity = {
  user: { id: "u0000000-0000-4000-8000-0000000000aa", first_name: "Fixture", last_name: "Operator", job_title: "Super Admin", role: "platform_admin", permissions: [], is_platform_admin: true },
  company: { id: "c0000000-0000-4000-8000-0000000000aa", name: "PMC Solutions AI Inc.", subscription_plan: "enterprise", preferred_language: "fr" },
  organizations: [],
};

const SCOPE = { scope: "platform_metadata_only", business_access: false, impersonation: false };

/** MRR history in the shape of GET /api/v1/platform/metrics/mrr-history (contract v1). */
export function metricsMrrHistory({ empty = false } = {}) {
  const months = monthKeys(12);
  const generated_at = FIXTURE_NOW.toISOString();
  const emptyView = (provenance, counts) => ({
    provenance, counts_as_commercial_revenue: counts, label_fr: "x", label_en: "x",
    status: "unavailable", reason: null, companies_in_cohort: 0, currencies: [], series: [], current: [], excluded: {},
  });
  if (empty) {
    return { ...SCOPE, generated_at, months, views: { commercial: emptyView("commercial", true), test: emptyView("test", false) } };
  }
  const closing = [0, 0, 2999, 2999, 7998, 7998, 12997, 17996, 17996, 22995, 27994, 32993];
  const series = months.map((month, index) => {
    const opening = index === 0 ? 0 : closing[index - 1];
    const delta = closing[index] - opening;
    return {
      month, currency: "CAD",
      opening_mrr_minor: opening, new_mrr_minor: Math.max(0, delta), reactivation_mrr_minor: 0, expansion_mrr_minor: 0,
      contraction_mrr_minor: 0, churn_mrr_minor: Math.max(0, -delta), closing_mrr_minor: closing[index], mrr_minor: closing[index],
      arr_minor: closing[index] * 12, active_subscriptions: Math.round(closing[index] / 4999),
      counts: { new: delta > 0 ? 1 : 0, reactivation: 0, expansion: 0, contraction: 0, churn: 0 }, by_plan: [],
      is_partial: index === months.length - 1, source: index === months.length - 1 ? "derived" : "snapshot",
    };
  }).filter((point) => point.closing_mrr_minor > 0 || point.opening_mrr_minor > 0);
  const last = closing[closing.length - 1];
  return {
    ...SCOPE, generated_at, months,
    views: {
      commercial: {
        provenance: "commercial", counts_as_commercial_revenue: true, label_fr: "MRR commercial réel", label_en: "Real commercial MRR",
        status: "stored", reason: null, companies_in_cohort: 9, currencies: ["CAD"], series,
        current: [{ currency: "CAD", mrr_minor: last, arr_minor: last * 12, active_subscriptions: 7 }], excluded: {},
      },
      test: emptyView("test", false),
    },
  };
}

/** Availability in the shape of GET /api/v1/platform/metrics/availability. */
export function metricsAvailability({ empty = false, partial = false } = {}) {
  const generated_at = FIXTURE_NOW.toISOString();
  const notEvaluated = [
    { key: "ai_providers", label_fr: "Fournisseurs IA", label_en: "AI providers", status: "not_evaluated", reason: "no_probe_implemented" },
    { key: "voice", label_fr: "Voix", label_en: "Voice", status: "not_evaluated", reason: "no_probe_implemented" },
    { key: "stripe", label_fr: "Stripe", label_en: "Stripe", status: "not_evaluated", reason: "no_probe_implemented" },
  ];
  const base = { ...SCOPE, generated_at, basis: "sampled_probes", window: { days: 30, since: "2026-11-12T09:30:00Z" }, probe_interval_seconds: 300, not_evaluated: notEvaluated };
  if (empty) {
    const component = (key, label_fr, label_en) => ({ key, label_fr, label_en, measurement: "probe", status: "not_evaluated", reason: "no_probe_recorded_in_window", current: null, window: null, daily: [] });
    return { ...base, evaluated: false, components: [component("api", "API", "API"), component("database", "Base de données", "Database"), component("artifact_storage", "Stockage", "Storage")] };
  }
  const daily = Array.from({ length: 24 }, (_, index) => {
    const date = new Date(Date.UTC(2026, 11, 12 - index)).toISOString().slice(0, 10);
    const failing = index === 9;
    return { date, probes: 288, ok: failing ? 283 : 288, degraded: 0, down: failing ? 5 : 0, uptime_percent: failing ? 98.26 : 100, healthy_percent: failing ? 98.26 : 100, avg_latency_ms: 120, p95_latency_ms: 240 };
  }).reverse();
  const component = (key, label_fr, label_en, uptime) => ({
    key, label_fr, label_en, measurement: "probe", status: "measured", reason: null,
    current: { status: "ok", latency_ms: 118, probed_at: generated_at, age_seconds: 60, stale: false },
    window: {
      probes: partial ? 3110 : 6912, ok: partial ? 3105 : 6907, degraded: 0, down: 5, uptime_percent: uptime, healthy_percent: uptime, avg_latency_ms: 120, p95_latency_ms: 240,
      first_probe_at: "2026-11-12T09:30:00Z", last_probe_at: generated_at,
      expected_probes: partial ? 8641 : 6950, coverage_percent: partial ? 36 : 99.5, gap_threshold_seconds: 900,
      gaps: partial ? [{ from: "2026-11-20T02:00:00Z", to: "2026-11-24T08:00:00Z", duration_seconds: 367200 }, { from: "2026-12-01T10:00:00Z", to: "2026-12-02T01:30:00Z", duration_seconds: 55800 }] : [],
    },
    daily,
  });
  return {
    ...base, evaluated: true,
    components: [component("api", "API", "API", 99.93), component("database", "Base de données", "Database", 99.98), component("artifact_storage", "Stockage", "Storage", 100)],
  };
}

export function metricsIncidents({ empty = false } = {}) {
  const incidents = empty ? [] : [{
    id: "00000000-0000-4000-8000-0000000000a1", component: "api", severity: "major", status: "resolved",
    started_at: "2026-12-03T04:10:00Z", last_failure_at: "2026-12-03T04:30:00Z", resolved_at: "2026-12-03T04:45:00Z",
    duration_seconds: 2100, ongoing: false, failed_probes: 5, last_error_code: "timeout", derived_from: "failed_probes",
  }];
  return { ...SCOPE, generated_at: FIXTURE_NOW.toISOString(), derived_from: "failed_health_probes", window: { days: 90, since: "2026-09-13T09:30:00Z" }, open_count: 0, total: incidents.length, incidents };
}

export function metricsStats(view = "commercial", { empty = false } = {}) {
  return {
    ...SCOPE, generated_at: FIXTURE_NOW.toISOString(), view, status: empty ? "unavailable" : "stored",
    ai_credits: {
      period: "2026-12", status: empty ? "unavailable" : "stored", used: empty ? null : 12000,
      history: empty ? [] : [
        { period: "2026-10", companies_with_balance: 4, credits_used: 8400, source: "snapshot" },
        { period: "2026-11", companies_with_balance: 6, credits_used: 15200, source: "snapshot" },
        { period: "2026-12", companies_with_balance: 7, credits_used: 12000, source: "derived" },
      ],
    },
  };
}
