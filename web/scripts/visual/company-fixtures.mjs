// Test-only API responses for visual validation of the company workspace.
// Every figure here is an explicit FIXTURE, never shipped to the product and never a real result.
export const COMPANY_ID = "c0000000-0000-4000-8000-000000000001";
export const USER_ID = "u0000000-0000-4000-8000-000000000001";
export const DATASET_ID = "d0000000-0000-4000-8000-000000000001";

const json = (body, status = 200) => ({ status, contentType: "application/json", body: JSON.stringify(body) });

function dailySeries(days = 30) {
  const start = new Date(Date.UTC(2026, 8, 1));
  return Array.from({ length: days }, (_, index) => {
    const day = new Date(start.getTime() + index * 86400000);
    const wave = Math.sin(index / 3.2) * 0.12 + Math.sin(index / 1.4) * 0.05;
    const growth = 0.55 + (index / days) * 0.95;
    return {
      period: day.toISOString().slice(0, 10),
      revenue: Math.round(210000 * growth * (1 + wave) / 30) * 4,
      orders: Math.round(260 * growth * (1 + wave * 0.8)),
      customers: Math.round(230 * growth * (1 + wave * 0.7)),
      conversion_rate: Number((3.1 + (index / days) * 0.9 + wave * 2).toFixed(1)),
      change_percent: null,
    };
  });
}

const kpi = (key, value, previous, currency = "CAD") => ({
  key,
  state: "AVAILABLE",
  value,
  previous_value: previous,
  change_percent: previous ? Number((((value - previous) / previous) * 100).toFixed(1)) : null,
  currency,
  available: true,
});

const tile = (key, value, previous, unit, labelFr, labelEn) => ({
  key,
  category: "commercial_growth",
  epistemological_tier: "operational_metric",
  label_fr: labelFr,
  label_en: labelEn,
  unit,
  calculable: true,
  visible: true,
  enabled_by_user: true,
  value,
  previous_value: previous,
  change_percent: previous ? Number((((value - previous) / previous) * 100).toFixed(1)) : null,
  currency: unit === "currency" ? "CAD" : null,
  currency_confirmed: true,
});

function clinicDashboard() {
  return {
    status: "ok", company: { currency: "CAD", plan_code: "base" }, sector: { retail_metrics: false },
    kpis: [],
    visible_kpis: [
      { ...tile("appointments_count", 412, 366, "count", "Rendez-vous", "Appointments"), category: "operations" },
      { ...tile("active_patients", 1284, 1190, "count", "Patients actifs", "Active patients"), category: "customers" },
      { ...tile("no_show_rate", 6.2, 8.1, "percent", "Taux d'absence", "No-show rate"), category: "operations" },
    ],
    kpi_library: [], presets_available: [], preferences: { preset: "default" }, priorities: [], trend: { points: [] },
    category_split: { available: false, items: [] }, regional_split: { available: false, items: [] }, conversion: { available: false, value: null },
    data_date_span: { min_date: "2026-09-01", max_date: "2026-09-30" }, recent_activity: [],
    source_scope: { mode: "single", label_fr: "Source : Agenda clinique (fixture)", label_en: "Source: Clinic schedule (fixture)", source_name: "Agenda clinique (fixture)" },
    company_sector_profile: null,
  };
}

export function dashboardPayload({ empty = false, sector = "retail" } = {}) {
  if (sector === "clinic" && !empty) return clinicDashboard();
  if (empty) {
    return {
      status: "ok", company: { currency: "CAD" }, sector: { retail_metrics: true }, kpis: [], visible_kpis: [],
      priorities: [], trend: { points: [] }, category_split: { available: false, items: [] },
      regional_split: { available: false, items: [] }, conversion: { available: false, value: null },
      data_date_span: {}, recent_activity: [], source_scope: { mode: "none" },
    };
  }
  const points = dailySeries().map((point) => {
    if (sector !== "retail_noseries") return point;
    const { customers, conversion_rate, ...rest } = point;
    return rest;
  });
  const revenue = points.reduce((sum, p) => sum + p.revenue, 0);
  const orders = points.reduce((sum, p) => sum + p.orders, 0);
  return {
    status: "ok",
    company: { currency: "CAD", plan_code: "professional" },
    sector: { retail_metrics: true },
    kpis: [kpi("revenue", revenue, revenue * 0.82), kpi("orders", orders, orders * 0.85), kpi("active_customers", 8736, 7530, null), kpi("average_order_value", revenue / orders, (revenue * 0.82) / (orders * 0.85))],
    visible_kpis: [
      tile("revenue", revenue, revenue * 0.82, "currency", "Revenus", "Revenue"),
      tile("orders", orders, orders * 0.85, "count", "Commandes", "Orders"),
      tile("active_customers", 8736, 7530, "count", "Clients", "Customers"),
      tile("average_order_value", revenue / orders, (revenue * 0.82) / (orders * 0.85), "currency", "Panier moyen", "Average order value"),
      tile("ecommerce_conversion_rate", 3.9, 3.1, "percent", "Taux de conversion", "Conversion rate"),
    ],
    kpi_library: [], presets_available: [], preferences: { preset: "default" },
    priorities: [],
    trend: { points },
    category_split: {
      available: true,
      items: [
        { label: "Électronique", revenue: revenue * 0.38, orders: Math.round(orders * 0.3), share: 38 },
        { label: "Mode", revenue: revenue * 0.24, orders: Math.round(orders * 0.27), share: 24 },
        { label: "Maison", revenue: revenue * 0.18, orders: Math.round(orders * 0.2), share: 18 },
        { label: "Sport", revenue: revenue * 0.12, orders: Math.round(orders * 0.13), share: 12 },
        { label: "Autres", revenue: revenue * 0.08, orders: Math.round(orders * 0.1), share: 8 },
      ],
    },
    regional_split: {
      available: true,
      items: [
        { label: "Canada", revenue: revenue * 0.34, orders: 1, share: 34 },
        { label: "United States", revenue: revenue * 0.28, orders: 1, share: 28 },
        { label: "France", revenue: revenue * 0.15, orders: 1, share: 15 },
        { label: "United Kingdom", revenue: revenue * 0.08, orders: 1, share: 8 },
        { label: "Germany", revenue: revenue * 0.07, orders: 1, share: 7 },
        { label: "Brazil", revenue: revenue * 0.05, orders: 1, share: 5 },
        { label: "Australia", revenue: revenue * 0.03, orders: 1, share: 3 },
      ],
    },
    conversion: { available: true, value: 3.9, type: "sessions" },
    data_date_span: { min_date: "2026-09-01", max_date: "2026-09-30" },
    recent_activity: [
      { kind: "dataset_imported", title: "boutique-septembre-fixture.csv", occurred_at: new Date(Date.now() - 2 * 3600e3).toISOString() },
      { kind: "model_activated", title: "Modèle de prévision (fixture)", occurred_at: new Date(Date.now() - 26 * 3600e3).toISOString() },
    ],
    source_scope: { mode: "single", label_fr: "Source : Boutique en ligne (fixture)", label_en: "Source: Online store (fixture)", source_name: "Boutique en ligne (fixture)" },
    company_sector_profile: null,
  };
}

export function qualityEnvelope() {
  const score = (key, value, extra = {}) => ({ key, value, level: value >= 90 ? "excellent" : "good", applicable: true, affects_headline: key === "quality" || key === "completeness", components: [], reasons: [{ code: "no_issue" }], ...extra });
  return {
    dataset_id: DATASET_ID, source: "persisted", stored_score: 92.3, recompute_recommended: false,
    explanation: {
      engine_version: "quality-v2", headline: 92.3, historical: false,
      scores: {
        quality: score("quality", 93.1, { components: [["validity", 95.2], ["consistency", 93.8], ["uniqueness", 99.1], ["type_accuracy", 91.4], ["id_integrity", 100]].map(([code, value]) => ({ code, value })), reasons: [{ code: "invalid_values", params: { n: 42 } }, { code: "exact_duplicates", params: { n: 7 } }] }),
        completeness: score("completeness", 94.4, { reasons: [{ code: "optional_missing", params: { n: 318 } }] }),
        coverage: score("coverage", 96.2, { components: [["schema_coverage", 97], ["mapping_confidence", 95.5], ["business_readiness", 96]].map(([code, value]) => ({ code, value })), reasons: [{ code: "required_mapped", params: { mapped: 5, total: 5 } }] }),
        freshness: score("freshness", 90.5, { reasons: [{ code: "age_days", params: { date: "2026-09-30", days: 3 } }] }),
      },
    },
  };
}

function liveDashboard(withData) {
  const sector = { sector_code: "retail", name_fr: "Commerce de détail", name_en: "Retail", is_primary: true };
  return {
    company_id: COMPANY_ID, actor_user_id: USER_ID, company_name: "Entreprise Fixture", currency: "CAD", window_days: 1,
    latest_seq_id: withData ? 412 : 0, live_status: withData ? "live" : "no_live_source", is_live: withData,
    freshness_label_fr: withData ? "À jour" : "Aucune source en temps réel", freshness_label_en: withData ? "Up to date" : "No real-time source",
    active_sectors: [sector], primary_sector: sector, kpis: [],
    financial_lifecycle: { operations_count: 0, sales_recorded: 0, invoices_issued: 0, payment_authorized: 0, payment_received: 0, confirmed_bank_settlement: 0, refunds: 0, expenses: 0 },
    series: [], hourly_activity: [], recent_events: [], sources: [], establishments: [], triggered_alerts: [],
    open_dead_letters_count: 0, metrics: { avg_ingestion_latency_ms: 0, duplicates_prevented: 0, active_sse_connections: 0 },
  };
}

import { makeApi as eiApi } from "../lib/ei-fixtures.mjs";

export function apiResponse(path, options = {}) {
  const { theme = "avenqo_obsidian", plan = "professional", empty = false, role = "owner", sector = "retail", modules = null } = options;
  const THEMES = {
    avenqo_obsidian: { primary_color: "#0076FF", secondary_color: "#0B132B", accent_color: "#00D4FF", mode: "dark" },
    aurora_light: { primary_color: "#3B82F6", secondary_color: "#F8FAFC", accent_color: "#8B5CF6", mode: "light" },
  };
  if (path === "/api/v1/auth/me") {
    return json({
      user: { id: USER_ID, first_name: "Alex", last_name: "Fixture", job_title: "Direction", role, permissions: ["data:read", "data:manage", "retail:read", "crm:clients:read", "accounting:read", "ai:use", "company:manage", "billing:manage", "modules:manage", "marketing:read"], is_platform_admin: false },
      company: { id: COMPANY_ID, name: "Entreprise Fixture", subscription_plan: plan, preferred_language: "fr", display_currency: "CAD", industry: "retail" },
      organizations: [{ id: COMPANY_ID, name: "Entreprise Fixture", slug: "entreprise-fixture", subscription_plan: plan, role, is_current: true }],
    });
  }
  if (path === "/api/v1/modules/entitlements") return json({ active_modules: modules ?? ["retail", "crm", "accounting", "marketing", "voice", "ocr", "chatbots", "workflow"] });
  if (path === "/api/v1/onboarding/branding") return json({ ...((globalThis.__VISUAL_THEMES__ ?? {})[theme] ?? THEMES[theme] ?? THEMES.avenqo_obsidian) });
  if (path === "/api/v1/theme-preferences") return json({ theme_id: theme, favorite_theme_ids: [], has_explicit_theme: false });
  if (path === "/api/v1/onboarding/workspace-access") return json({ workspace_open: true });
  if (path === "/api/v1/billing/ai-credits") return json({ monthly_included: 8500, monthly_remaining: 6500, monthly_used: 2000, total_remaining: 6500, purchased_remaining: 0 });
  const source = { source_type: "dataset", source_id: DATASET_ID, dataset_id: DATASET_ID, connection_id: null, display_name: "Boutique en ligne (fixture)", provider: "csv", status: "ready", last_synchronized_at: new Date().toISOString(), active: true, enabled: true };
  if (path === "/api/v1/datasets/sources") return json(empty ? [] : [source]);
  if (path === "/api/v1/datasets/sources/context") return json(empty ? { state: "NO_SOURCE", source_type: null, source_id: null, sources: [] } : { state: "READY", source_type: "dataset", source_id: DATASET_ID, sources: [source] });
  if (path === "/api/v1/workspace/sources/selection") return json({ selected_source_ids: [], sources: [] });
  if (path === `/api/v1/datasets/${DATASET_ID}/quality`) return json(qualityEnvelope());
  if (path === "/api/v1/dashboard") return json(dashboardPayload({ empty, sector }));
  if (path === "/api/v1/live/dashboard") return json(liveDashboard(false));
  if (path === "/api/v1/live/sectors") return json([]);
  if (path === "/api/v1/global-intelligence/snapshot" || path === "/api/v1/crm/global-intelligence/markers") {
    return json({
      scope: "tenant_company_sites", generated_at: new Date().toISOString(),
      workspace: { industry: "Retail", timezone: "America/Toronto", city: "Montréal", country: "Canada" },
      markers: [{ id: COMPANY_ID, name: "Entreprise Fixture", city: "Montréal", country: "Canada", timezone: "America/Toronto", latitude: 45.5017, longitude: -73.5673 }],
    });
  }
  if (path === "/api/v1/ai/chat/conversations") return json([]);
  if (path === "/api/v1/crm/calendar/connection") return json({ connected: false });
  if (path === "/api/v1/connectors/connections") return json([]);
  if (path === "/api/v1/connectors/sync/history") return json(empty ? [] : [{ id: "s1", provider: "csv", status: "success", timestamp: new Date(Date.now() - 45 * 60e3).toISOString(), records_synced: 8055, records_failed: 0 }]);
  if (path === "/api/v1/health") return json({ status: "ok" });
  if (path === "/api/v1/ready") return json({ status: "ready", database: "ok", artifact_storage: "ok", migrations: "ok", ai_providers: { primary: "healthy" } });
  if (path === "/api/v1/products/summary") {
    if (empty) return json({ status: "empty", available: false, currency: "CAD", categories: [], items: [], summary: null });
    const rows = [["Produit A (fixture)", 48320, 32], ["Produit B (fixture)", 32450, 24], ["Produit C (fixture)", 28930, 18], ["Produit D (fixture)", 22150, 12], ["Produit E (fixture)", 18420, 8]];
    return json({ status: "ok", available: true, currency: "CAD", categories: [], items: rows.map(([name, revenue, change], i) => ({ product_id: `p${i}`, name, category: "Fixture", revenue, change_percent: change, orders: 10 })) });
  }
  if (["/api/v1/recommendations", "/api/v1/sales/summary", "/api/v1/retail/inventory", "/api/v1/company/sector-profile"].includes(path)) {
    return eiApi({ scenario: empty ? "empty" : "full" })(path, new URL(`http://fixture.local${path}`));
  }
  return json({ detail: "fixture_not_found" }, 404);
}

export { json };
